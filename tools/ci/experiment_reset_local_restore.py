#!/usr/bin/env python3
"""Non-Gate #637: compare local restore versus resetPhysics on deep ground-contact history. No pupil Runtime or motor commands."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SELF = Path(__file__).resolve()
OUT = ROOT / 'ci-artifacts/experiment-reset-local-restore'
INDICES = (5,)
# Same exact contact excitations as the previous deep-ground contrast.
# The treatment is a public local robot restore, never an added physics tick.
CASES = {
    'free': (.65, 0., 0., False),
    'free-restore': (.65, 0., 0., True),
    'deep-tilt': (-.036638, -.632121, 0., False),
    'deep-tilt-restore': (-.036638, -.632121, 0., True),
    'deep-tilt-spin': (-.036638, -.632121, -40.36, False),
    'deep-tilt-spin-restore': (-.036638, -.632121, -40.36, True),
}
ARMS = tuple(CASES)
COMBINED = 'experiment_reset_local_restore'
PROBE = 'grand_prix_v2_contact_probe'


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError('unexpected exact-source seam: ' + repr(old))
    return source.replace(old, new, 1)


def controller_main():
    from controller import Supervisor
    from tools.grand_prix.route_courses_v2 import reference_course
    from tools.grand_prix.native_collider_contract_v2 import canonical_native_boxes, verify_native_boxes
    robot = Supervisor()
    directory = Path(os.environ['GP_EXPERIMENT_CASE'])
    try:
        index = int(os.environ['GP_EXPERIMENT_INDEX'])
        arm = os.environ['GP_EXPERIMENT_ARM']
        if index not in INDICES or arm not in CASES or int(robot.getBasicTimeStep()) != 8:
            raise RuntimeError('unexpected subject')
        course = reference_course(index)
        verify_native_boxes(robot, course, canonical_native_boxes(course))
        vehicle = robot.getSelf()
        if vehicle.getTypeName() != 'Crazyflie':
            raise RuntimeError('unexpected robot')
        translation, rotation = (vehicle.getField(k) for k in ('translation','rotation'))
        origin, origin_rotation = list(translation.getSFVec3f()), list(rotation.getSFRotation())
        if math.dist(origin, (0.,0.,.015)) > 1e-9 or abs(origin_rotation[3]) > 1e-9:
            raise RuntimeError('unexpected origin')
        gps, imu, gyro = [robot.getDevice(n) for n in ('gps','inertial_unit','gyro')]
        for dev in (gps,imu,gyro):
            dev.enable(8)
            if dev.getSamplingPeriod() != 8:
                raise RuntimeError('sensor period')
        # Match commanded zero thrust, never power the motors.
        motors = [robot.getDevice(n) for n in ('m1_motor','m2_motor','m3_motor','m4_motor')]
        def zero_motors():
            for motor in motors:
                motor.setPosition(float('inf'))
                motor.setVelocity(0.)
        zero_motors()
        # Save in ALL arms at the same origin before advancing physics.
        vehicle.saveState('wbb-reset-origin')
        def step():
            if robot.step(8) == -1:
                raise RuntimeError('interrupted native observation')
        def sensor(values):
            return [float(v) if math.isfinite(v) else None for v in values]
        def sample():
            raw = vehicle.getContactPoints(includeDescendants=True)
            return dict(time_ms=round(robot.getTime()*1000),
                        position=list(vehicle.getPosition()), velocity=list(vehicle.getVelocity()),
                        orientation=list(vehicle.getOrientation()),
                        gps=sensor(gps.getValues()), rpy=sensor(imu.getRollPitchYaw()), gyro=sensor(gyro.getValues()),
                        sampling_periods=[dev.getSamplingPeriod() for dev in (gps,imu,gyro)],
                        contacts=[dict(point=list(p.point),node_id=p.node_id) for p in raw])
        def teleport(z, roll=0., reset=True):
            translation.setSFVec3f([0.,0.,z])
            rotation.setSFRotation([1.,0.,0.,roll])
            if reset: vehicle.resetPhysics()
            else: vehicle.setVelocity([0.]*6)
        step()
        reference = sample()
        teleport(.65)
        for _ in range(3): step()
        free = sample()
        if free['contacts']:
            raise RuntimeError('free baseline has contacts')
        z, roll, spin, restore = CASES[arm]
        teleport(z, roll)
        step()  # reset disables body during this tick
        placed = sample()
        vehicle.setVelocity([0.,0.,0.,spin,0.,0.])
        step()  # enabled tick creates native contacts; no inference from intended penetration
        incoming = sample()
        if restore:
            # No resetPhysics appended: loadState has its own native reset.
            vehicle.loadState('wbb-reset-origin')
            # WbMotor::reset alters mode and targets: restore zero-velocity mode.
            zero_motors()
        else:
            translation.setSFVec3f(origin)
            rotation.setSFRotation(origin_rotation)
            vehicle.resetPhysics()
        records = [incoming]
        for _ in range(626):
            step()
            records.append(sample())
        record = dict(arm=arm, origin=origin, origin_rotation=origin_rotation,
                      excitation=[z,roll,spin,restore], reference=reference, free=free,
                      placed=placed, incoming=incoming, restore=restore, samples=records)
        pending = directory / 'ground.pending.json'
        dump(pending, record)
        print('EXPERIMENT_GROUND_SHA256 ' + sha(pending), flush=True)
        print('EXPERIMENT_COMPLETE ' + arm, flush=True)
        step()
        pending.replace(directory / 'ground.json')
        robot.simulationQuit(0)
    except Exception:
        (directory / 'failure.log').write_text(traceback.format_exc())
        traceback.print_exc()
        robot.simulationQuit(1)
        raise


def validate(record, arm, lines):
    if record['arm'] != arm or record['excitation'] != list(CASES[arm]):
        raise RuntimeError('arm mismatch')
    rows = record['samples']
    if len(rows) != 627:
        raise RuntimeError('sample count')
    t0 = rows[0]['time_ms']
    if [x['time_ms'] for x in rows] != list(range(t0,t0+5016,8)):
        raise RuntimeError('clock')
    pre = [record[k] for k in ('reference','free','placed','incoming')]
    if [x['time_ms'] for x in pre] != [8,32,40,48]:
        raise RuntimeError('prehistory clock')
    if record['restore'] != CASES[arm][3] or t0 != 48 or rows[0] != record['incoming']:
        raise RuntimeError('matched clock')
    for row in pre+rows:
        for key,size in (('position',3),('velocity',6),('orientation',9),
                         ('gps',3),('rpy',3),('gyro',3)):
            if len(row[key]) != size or any(v is not None and not math.isfinite(v) for v in row[key]):
                raise RuntimeError('malformed native state '+key)
            if key in ('position','velocity','orientation') and any(v is None for v in row[key]):
                raise RuntimeError('missing physical state '+key)
        if len(row['sampling_periods']) != 3:
            raise RuntimeError('sensor period inventory')
        if len(row['contacts']) > 2048 or any(
            len(p['point'])!=3 or not all(math.isfinite(v) for v in p['point'])
            or type(p['node_id']) is not int for p in row['contacts']):
            raise RuntimeError('contact sample')
    if record['free']['contacts'] or (arm.startswith('free') and record['incoming']['contacts']):
        raise RuntimeError('free control contact')
    # A missing contact in a treatment is reported as unexercised, never a PASS.
    origin = record['origin']
    r0 = record['reference']['rpy']
    start, first, last = None,None,None
    counts = {}
    for i,row in enumerate(rows[1:],1):
        p, r, g = (row[k] for k in ('gps','rpy','gyro'))
        t = i*8
        if any(v is None for v in p+r+g+rows[i-1]['gps']+r0):
            start=None
            last=t
            counts['missing_sensor_or_previous_gps']=counts.get('missing_sensor_or_previous_gps',0)+1
            continue
        v = [(x-y)/.008 for x,y in zip(p,rows[i-1]['gps'])]
        tests = dict(periods=row['sampling_periods']==[8,8,8],
                     x=abs(p[0]-origin[0])<.03, y=abs(p[1]-origin[1])<.03,
                     z=abs(p[2]-origin[2])<.05, xy=math.hypot(*v[:2])<.12,
                     vz=abs(v[2])<.15, roll=abs(r[0]-r0[0])<math.pi/90,
                     pitch=abs(r[1]-r0[1])<math.pi/90,
                     yaw=abs(math.atan2(math.sin(r[2]-r0[2]),math.cos(r[2]-r0[2])))<math.pi/90,
                     gx=abs(g[0])<.1,gy=abs(g[1])<.1,gz=abs(g[2])<.1)
        if not all(tests.values()):
            start=None
            last=t
            for k,ok in tests.items():
                if not ok: counts[k]=counts.get(k,0)+1
        else:
            if start is None: start=t
            if first is None and t-start>=500: first=t
    return dict(incoming=record['incoming'], restore=record['restore'],
                contact_exercised=bool(record['incoming']['contacts']),
                first_samples=rows[:5], last_sample=rows[-1],
                max_horizontal_displacement=max(math.hypot(*x['position'][:2]) for x in rows[1:]),
                max_angular_velocity=max(math.hypot(*x['velocity'][3:]) for x in rows[1:]),
                sensor_window_end_ms=first,last_sensor_failure_ms=last,sensor_failures=counts)


def native_main():
    from tools.ci import run_grand_prix_v2_contact_native as contact
    from tools.ci.grand_prix_u_log_capture import require_no_terminal_crash
    from tools.grand_prix.route_courses_v2 import reference_course
    home = Path(os.environ['WEBOTS_HOME'])
    if (home / 'resources/version.txt').read_text().strip() != 'R2025a':
        raise RuntimeError('wrong Webots version')
    observations = []
    for index in INDICES:
        course = reference_course(index)
        scene = replace_once(contact.probe_scene(index), 'controller "' + PROBE + '"',
                             'controller "' + COMBINED + '"')
        for arm in ARMS:
            case = OUT / course.identifier / arm
            case.mkdir(parents=True)
            (case / 'world.wbt').write_text(scene)
            with tempfile.NamedTemporaryFile(mode='w', suffix='.wbt',
                                             prefix='experiment_reset_local_restore_', dir=ROOT / 'worlds',
                                             delete=False) as target:
                target.write(scene)
                world = Path(target.name)
            env = dict(os.environ, GP_EXPERIMENT_CASE=str(case),
                       GP_EXPERIMENT_INDEX=str(index), GP_EXPERIMENT_ARM=arm,
                       LIBGL_ALWAYS_SOFTWARE='true',
                       WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true')
            process = None
            before = time.monotonic()
            try:
                log = case / 'native.log'
                with log.open('w') as stream:
                    process = subprocess.Popen([str(home / 'webots'), '--stdout', '--stderr',
                                                '--batch', '--mode=fast', '--minimize', str(world)],
                                               cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
                    status = process.wait(timeout=120)
                if status != 0 or (case / 'failure.log').exists():
                    raise RuntimeError('native experiment failed: ' + str(case))
                require_no_terminal_crash(log)
                lines = log.read_text(errors='replace').splitlines()
                if any(line.startswith('ERROR:') or 'Traceback (most recent call last)' in line for line in lines):
                    raise RuntimeError('native error: ' + str(log))
                proof = case / 'ground.json'
                if ((case / 'unexpected-canonical-proof.json').exists() or
                        (case / 'ground.pending.json').exists() or
                        lines.count('EXPERIMENT_COMPLETE ' + arm) != 1 or
                        lines.count('EXPERIMENT_GROUND_SHA256 ' + sha(proof)) != 1):
                    raise RuntimeError('incomplete or contradictory experiment evidence')
                record = json.loads(proof.read_bytes())
                metrics = validate(record, arm, lines)
                item = dict(configuration=course.identifier, arm=arm,
                            world_sha256=sha(case / 'world.wbt'), proof_sha256=sha(proof),
                            seconds=time.monotonic() - before, **metrics)
                dump(case / 'case.json', item)
                observations.append(item)
            finally:
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait()
                world.unlink(missing_ok=True)
                world.with_name('.' + world.stem + '.wbproj').unlink(missing_ok=True)
    if len(observations) != len(INDICES) * len(ARMS):
        raise RuntimeError('incomplete bounded experiment')
    dump(OUT / 'result.json', dict(claim='local-native-restore-unpowered-native-sensors-not-runtime-ack-or-Gate',
                                  indices=INDICES, arms=ARMS, native_starts=len(observations),
                                  observations=observations,
                                  engine_sha256=sha(home / 'bin/webots-bin')))


def host_main():
    from tools.ci.run_grand_prix_v2_matrix_native import materialize_matrix_project, verify_matrix_project
    from tools.ci.run_grand_prix_u_geometry import IMAGE, SOURCE, retire_container
    OUT.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='wbb-static-shared-') as tmp:
        tmp = Path(tmp)
        assets = tmp / 'assets'
        subprocess.run(['git', 'clone', '--depth=1', '--filter=blob:none', '--sparse',
                        '--branch', 'R2025a', 'https://github.com/cyberbotics/webots.git',
                        str(assets)], check=True)
        subprocess.run(['git', '-C', str(assets), 'sparse-checkout', 'set',
                        'projects/robots/bitcraze/crazyflie', 'projects/objects/backgrounds',
                        'projects/objects/floors', 'projects/appearances', 'projects/default'], check=True)
        def git(*args):
            return subprocess.check_output(['git', '-C', str(assets), *args], text=True).strip()
        if git('rev-parse', 'HEAD') != SOURCE or git('status', '--porcelain', '--untracked-files=all'):
            raise RuntimeError('unexpected asset source')
        subprocess.run(['docker', 'pull', IMAGE], check=True)
        project = tmp / 'project'
        manifest = materialize_matrix_project(ROOT, project)
        for original in (SELF, ROOT / 'tools/ci/grand_prix_u_log_capture.py'):
            destination = project / original.relative_to(ROOT)
            shutil.copyfile(original, destination)
        controller = project / 'controllers' / COMBINED / (COMBINED + '.py')
        controller.parent.mkdir()
        controller.write_text('from pathlib import Path\nimport sys\n'
                              'sys.path.insert(0, str(Path(__file__).resolve().parents[2]))\n'
                              'from tools.ci.experiment_reset_local_restore import controller_main\n'
                              'controller_main()\n')
        dump(OUT / 'subject.json', dict(manifest, webots_image=IMAGE, webots_assets=SOURCE,
                                       experiment_sha256=sha(SELF),
                                       fatal_veto_sha256=sha(ROOT / 'tools/ci/grand_prix_u_log_capture.py')))
        mount_out = project / 'ci-artifacts/experiment-reset-local-restore'
        mount_out.mkdir(parents=True)
        cid = tmp / 'container.cid'
        args = ['docker', 'run', '--rm', '--init', '--network', 'none',
                '--cidfile', str(cid), '--entrypoint', '/bin/bash',
                '-e', 'WEBOTS_HOME=/usr/local/webots', '-e', 'PYTHONDONTWRITEBYTECODE=1',
                '-v', f'{project}:/workspace:ro',
                '-v', f'{project / "worlds"}:/workspace/worlds',
                '-v', f'{project / "worlds/crazyflie_runtime_v2.wbt"}:/workspace/worlds/crazyflie_runtime_v2.wbt:ro',
                '-v', f'{assets / "projects"}:/usr/local/webots/projects:ro',
                '-v', f'{OUT}:/workspace/ci-artifacts/experiment-reset-local-restore',
                '-w', '/workspace', IMAGE, '-lc',
                'timeout -k 5s 600s xvfb-run -a python3 -u tools/ci/experiment_reset_local_restore.py --native']
        try:
            with (OUT / 'docker.log').open('w') as stream:
                subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT,
                               check=True, timeout=650)
        finally:
            retire_container(cid)
            verify_matrix_project(project, manifest)
    if not (OUT / 'result.json').is_file():
        raise RuntimeError('experiment did not produce completed local-restore observations')
    print((OUT / 'result.json').read_text())


if __name__ == '__main__':
    if sys.argv[1:] == ['--native']:
        native_main()
    elif not sys.argv[1:]:
        host_main()
    else:
        raise RuntimeError('unexpected experiment arguments')
