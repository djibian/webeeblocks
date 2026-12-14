#!/usr/bin/env python3
"""Non-Gate #637: compare grounded reset after matched no-contact / contact history / enabled-step diagnostic intervention. No pupil Runtime or motor commands."""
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
OUT = ROOT / 'ci-artifacts/experiment-reset-ground'
INDICES = (5, 11)
ARMS = ('free', 'normal', 'drain')
COMBINED = 'experiment_reset_ground'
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


def instrument_source(source, arm):
    # Execute the existing L producer's first two arms, then stop BEFORE the
    # third free phase. This is diagnostic acquisition, not its science verdict.
    if arm not in ARMS:
        raise RuntimeError('unknown experiment arm')
    source = replace_once(source, '    robot = Supervisor()\n', '    robot = shared_robot\n')
    source = replace_once(source, '    def capture(position, phase):\n',
        '    origin = list(translation.getSFVec3f())\n'
        '    origin_rotation = list(rotation.getSFRotation())\n'
        '    def capture(position, phase):\n'
        '        if experiment_arm == "free" and phase == "collision":\n'
        '            position = (0., 0., HEIGHT / 2)\n')
    seam = ('        observed.append(dict(target=target.name, target_node_id=target_id,\n'
            '                             free=free, collision=collision))\n')
    return replace_once(source, seam, seam +
        '        if len(observed) == 2:\n'
        '            ground_experiment(robot, vehicle, translation, rotation, contacts,\n'
        '                              observed, origin, origin_rotation, experiment_arm, directory)\n'
        '            return\n')


def ground_experiment(robot, vehicle, translation, rotation, contacts,
                      observed, origin, origin_rotation, arm, directory):
    if (len(origin) != 3 or math.dist(origin, (0., 0., .015)) > 1e-9 or
            len(origin_rotation) != 4 or abs(origin_rotation[3]) > 1e-9):
        raise RuntimeError('static start pose is not the expected grounded origin')

    def sample():
        return dict(time_ms=round(robot.getTime() * 1000),
                    position=list(vehicle.getPosition()),
                    velocity=list(vehicle.getVelocity()),
                    orientation=list(vehicle.getOrientation()),
                    contacts=contacts(vehicle, True))

    drain = None
    if arm == 'drain':
        translation.setSFVec3f([0., 0., .65])
        rotation.setSFRotation(origin_rotation)
        vehicle.setVelocity([0.] * 6)
        before = round(robot.getTime() * 1000)
        if robot.step(8) == -1:
            raise RuntimeError('interrupted diagnostic enabled step')
        drain = sample()
        drain['before_ms'] = before
    translation.setSFVec3f(origin)
    rotation.setSFRotation(origin_rotation)
    vehicle.resetPhysics()
    records = [sample()]
    for _ in range(626):
        if robot.step(8) == -1:
            raise RuntimeError('interrupted grounded observation')
        records.append(sample())
    record = dict(arm=arm, origin=origin, origin_rotation=origin_rotation,
                  prehistory=observed, drain=drain, samples=records)
    path = directory / 'ground.pending.json'
    dump(path, record)
    print('EXPERIMENT_GROUND_SHA256 ' + sha(path), flush=True)


def controller_main():
    from controller import Supervisor
    robot = Supervisor()
    directory = Path(os.environ['GP_EXPERIMENT_CASE'])
    try:
        index = int(os.environ['GP_EXPERIMENT_INDEX'])
        arm = os.environ['GP_EXPERIMENT_ARM']
        if index not in INDICES or arm not in ARMS or int(robot.getBasicTimeStep()) != 8:
            raise RuntimeError('unexpected experiment subject')
        original = ROOT / 'controllers' / PROBE / (PROBE + '.py')
        source = instrument_source(original.read_text(), arm)
        os.environ['GP_V2_CONTACT_INDEX'] = str(index)
        os.environ['GP_V2_CONTACT_OUT'] = str(directory / 'unexpected-canonical-proof.json')
        namespace = {'__name__': 'reset_ground_experiment_probe',
                     '__file__': str(original), 'shared_robot': robot,
                     'experiment_arm': arm, 'directory': directory,
                     'ground_experiment': ground_experiment}
        exec(compile(source, str(original), 'exec'), namespace)
        namespace['witness']()
        pending = directory / 'ground.pending.json'
        if not pending.is_file():
            raise RuntimeError('ground observation missing')
        print('EXPERIMENT_COMPLETE ' + arm, flush=True)
        if robot.step(8) == -1:
            raise RuntimeError('interrupted final grace')
        pending.replace(directory / 'ground.json')
        robot.simulationQuit(0)
    except Exception:
        (directory / 'failure.log').write_text(traceback.format_exc())
        traceback.print_exc()
        robot.simulationQuit(1)
        raise


def validate(record, arm, lines):
    if record['arm'] != arm or len(record['prehistory']) != 2:
        raise RuntimeError('wrong prehistory identity')
    stamps = []
    for case in record['prehistory']:
        for phase in ('free', 'collision'):
            samples = case[phase]
            if len(samples) != 3:
                raise RuntimeError('wrong prehistory inventory')
            for obs in samples:
                stamps.append(obs['time_ms'])
                left, right = obs['contacts'], obs['target_contacts']
                if phase == 'free' or arm == 'free':
                    if left or right:
                        raise RuntimeError('contact in matched free prehistory')
                elif not any(p['node_id'] == case['target_node_id'] and
                             math.dist(p['point'], q['point']) <= 1e-6
                             for p in right for q in left):
                    raise RuntimeError('missing reciprocal prehistory contact')
    if stamps != list(range(stamps[0], stamps[0] + 96, 8)):
        raise RuntimeError('incorrect prehistory chronology')
    diagnostics = [json.loads(x[len('GP_V2_CONTACT_DIAG '):]) for x in lines
                   if x.startswith('GP_V2_CONTACT_DIAG ')]
    if len(diagnostics) != 16:
        raise RuntimeError('wrong raw prehistory diagnostic inventory')
    rows = record['samples']
    if len(rows) != 627:
        raise RuntimeError('incomplete grounded observation')
    first = stamps[-1] + (8 if arm == 'drain' else 0)
    if [x['time_ms'] for x in rows] != list(range(first, first + 5016, 8)):
        raise RuntimeError('wrong grounded observation clock')
    for row in rows:
        for key, size in (('position', 3), ('velocity', 6), ('orientation', 9)):
            if len(row[key]) != size or any(not math.isfinite(v) for v in row[key]):
                raise RuntimeError('invalid native state')
    drain = record['drain']
    if arm == 'drain':
        if (drain is None or drain['before_ms'] != stamps[-1] or
                drain['time_ms'] != first or drain['contacts']):
            raise RuntimeError('invalid diagnostic enabled-step record')
    elif drain is not None:
        raise RuntimeError('unexpected enabled-step record')
    return dict(first_samples=rows[:5], last_sample=rows[-1],
                max_horizontal_displacement=max(math.hypot(*x['position'][:2]) for x in rows[1:]),
                max_horizontal_velocity=max(math.hypot(*x['velocity'][:2]) for x in rows[1:]),
                max_angular_velocity=max(math.hypot(*x['velocity'][3:]) for x in rows[1:]),
                drain=drain)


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
                                             prefix='experiment_reset_ground_', dir=ROOT / 'worlds',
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
    dump(OUT / 'result.json', dict(claim='grounded-unpowered-static-not-runtime-reset-or-Gate',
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
                              'from tools.ci.experiment_reset_ground import controller_main\n'
                              'controller_main()\n')
        dump(OUT / 'subject.json', dict(manifest, webots_image=IMAGE, webots_assets=SOURCE,
                                       experiment_sha256=sha(SELF),
                                       fatal_veto_sha256=sha(ROOT / 'tools/ci/grand_prix_u_log_capture.py')))
        mount_out = project / 'ci-artifacts/experiment-reset-ground'
        mount_out.mkdir(parents=True)
        cid = tmp / 'container.cid'
        args = ['docker', 'run', '--rm', '--init', '--network', 'none',
                '--cidfile', str(cid), '--entrypoint', '/bin/bash',
                '-e', 'WEBOTS_HOME=/usr/local/webots', '-e', 'PYTHONDONTWRITEBYTECODE=1',
                '-v', f'{project}:/workspace:ro',
                '-v', f'{project / "worlds"}:/workspace/worlds',
                '-v', f'{project / "worlds/crazyflie_runtime_v2.wbt"}:/workspace/worlds/crazyflie_runtime_v2.wbt:ro',
                '-v', f'{assets / "projects"}:/usr/local/webots/projects:ro',
                '-v', f'{OUT}:/workspace/ci-artifacts/experiment-reset-ground',
                '-w', '/workspace', IMAGE, '-lc',
                'timeout -k 5s 600s xvfb-run -a python3 -u tools/ci/experiment_reset_ground.py --native']
        try:
            with (OUT / 'docker.log').open('w') as stream:
                subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT,
                               check=True, timeout=650)
        finally:
            retire_container(cid)
            verify_matrix_project(project, manifest)
    if not (OUT / 'result.json').is_file():
        raise RuntimeError('experiment did not produce completed contact-drain observations')
    print((OUT / 'result.json').read_text())


if __name__ == '__main__':
    if sys.argv[1:] == ['--native']:
        native_main()
    elif not sys.argv[1:]:
        host_main()
    else:
        raise RuntimeError('unexpected experiment arguments')
