#!/usr/bin/env python3
"""Non-Gate #637: separate zero velocity from the resetPhysics pause.
Use canonical L-contact phase 3, six fresh starts, no motor or pupil Runtime.
An extra enabled step is a diagnostic intervention, not product recovery.
"""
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
OUT = ROOT / 'ci-artifacts/experiment-reset-contact-drain'
INDICES = (5, 11)
ARMS = ('normal', 'zero', 'drain')
COMBINED = 'experiment_reset_contact_drain'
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
    # Only phase 3 is treated; the actual canonical science and validators remain.
    source = replace_once(source, '    robot = Supervisor()\n', '    robot = shared_robot\n')
    source = replace_once(source, '    robot.simulationQuit(0)\n', '    return\n')
    if arm not in ARMS:
        raise RuntimeError('unknown experiment arm')
    if arm != 'normal':
        source = replace_once(
            source, '    def capture(position, phase):\n',
            '    free_count = 0\n\n'
            '    def capture(position, phase):\n'
            '        nonlocal free_count\n'
            '        if phase == "free":\n'
            '            free_count += 1\n')
    if arm == 'zero':
        seam = '                                     target_contacts=contacts(collider, False)))\n'
        source = replace_once(
            source, seam, seam +
            '            if phase == "free" and free_count == 3 and tick == 0:\n'
            '                vehicle.setVelocity([0.0] * 6)\n'
            '                print("EXPERIMENT_ZERO " + str(ms), flush=True)\n')
    elif arm == 'drain':
        source = replace_once(
            source, '        vehicle.resetPhysics()\n',
            '        if phase == "free" and free_count == 3:\n'
            '            # Allow one normal solver step with the body not paused\n'
            '            # at the requested free pose. Retain the actual impulse.\n'
            '            vehicle.setVelocity([0.0] * 6)\n'
            '            before = round(robot.getTime() * 1000)\n'
            '            if robot.step(step) == -1:\n'
            '                raise RuntimeError("interrupted enabled drain step")\n'
            '            sample = dict(before_ms=before, time_ms=round(robot.getTime() * 1000),\n'
            '                          vehicle_position=list(vehicle.getPosition()),\n'
            '                          vehicle_velocity=list(vehicle.getVelocity()),\n'
            '                          contacts=contacts(vehicle, True),\n'
            '                          target_contacts=contacts(collider, False))\n'
            '            print("EXPERIMENT_DRAIN " + json.dumps(sample, sort_keys=True, allow_nan=False), flush=True)\n'
            '            translation.setSFVec3f(list(position))\n'
            '            rotation.setSFRotation([0, 0, 1, 0])\n'
            '        vehicle.resetPhysics()\n')
    return source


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
        os.environ['GP_V2_CONTACT_OUT'] = str(directory / 'contact.json')
        namespace = {'__name__': 'reset_drain_experiment_probe',
                     '__file__': str(original), 'shared_robot': robot}
        exec(compile(source, str(original), 'exec'), namespace)
        namespace['witness']()
        print('EXPERIMENT_COMPLETE ' + arm, flush=True)
        if robot.step(8) == -1:
            raise RuntimeError('experiment interrupted before final grace')
        robot.simulationQuit(0)
    except Exception:
        (directory / 'failure.log').write_text(traceback.format_exc())
        traceback.print_exc()
        robot.simulationQuit(1)
        raise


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
                                             prefix='experiment_reset_drain_', dir=ROOT / 'worlds',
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
                if any(line.startswith('ERROR:') for line in lines):
                    raise RuntimeError('native ERROR: ' + str(log))
                if lines.count('EXPERIMENT_COMPLETE ' + arm) != 1:
                    raise RuntimeError('incomplete experiment arm')
                proof = case / 'contact.json'
                record = json.loads(proof.read_bytes())
                contact.check_native(record, course)
                marker = 'GP_V2_CONTACT_NATIVE ' + json.dumps(record, sort_keys=True, allow_nan=False)
                if lines.count(marker) != 1:
                    raise RuntimeError('missing exact scientific witness')
                prefix = 'GP_V2_CONTACT_DIAG '
                all_trace = [json.loads(x[len(prefix):]) for x in lines if x.startswith(prefix)]
                if len(all_trace) != 32:
                    raise RuntimeError('wrong contact diagnostic inventory')
                trace = all_trace[16:20]  # Third free phase.
                if ([(t['phase'], t['event'], t['tick']) for t in trace] !=
                        [('free', 'after_reset', 0)] +
                        [('free', 'after_step', k) for k in (1, 2, 3)] or
                        [t['time_ms'] - trace[0]['time_ms'] for t in trace] != [0, 8, 16, 24]):
                    raise RuntimeError('wrong third free phase clock/inventory')
                zero_lines = [x for x in lines if x.startswith('EXPERIMENT_ZERO ')]
                if zero_lines != (['EXPERIMENT_ZERO ' + str(trace[1]['time_ms'])]
                                    if arm == 'zero' else []):
                    raise RuntimeError('wrong zero-velocity boundary')
                drains = [json.loads(x[len('EXPERIMENT_DRAIN '):]) for x in lines
                          if x.startswith('EXPERIMENT_DRAIN ')]
                if len(drains) != (1 if arm == 'drain' else 0):
                    raise RuntimeError('wrong enabled-step inventory')
                if drains and (drains[0]['time_ms'] - drains[0]['before_ms'] != 8 or
                               drains[0]['before_ms'] != all_trace[15]['time_ms'] or
                               drains[0]['time_ms'] != trace[0]['time_ms']):
                    raise RuntimeError('wrong enabled-step clock')
                item = dict(configuration=course.identifier, arm=arm,
                            world_sha256=sha(case / 'world.wbt'), proof_sha256=sha(proof),
                            seconds=time.monotonic() - before, third_free_trace=trace,
                            drain=drains,
                            angular_norms=[math.hypot(*t['vehicle_velocity'][3:]) for t in trace],
                            horizontal_norms=[math.hypot(*t['vehicle_velocity'][:2]) for t in trace])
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
    dump(OUT / 'result.json', dict(claim='unpowered-static-drain-not-runtime-reset-or-Gate',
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
                              'from tools.ci.experiment_reset_contact_drain import controller_main\n'
                              'controller_main()\n')
        dump(OUT / 'subject.json', dict(manifest, webots_image=IMAGE, webots_assets=SOURCE,
                                       experiment_sha256=sha(SELF),
                                       fatal_veto_sha256=sha(ROOT / 'tools/ci/grand_prix_u_log_capture.py')))
        mount_out = project / 'ci-artifacts/experiment-reset-contact-drain'
        mount_out.mkdir(parents=True)
        cid = tmp / 'container.cid'
        args = ['docker', 'run', '--rm', '--init', '--network', 'none',
                '--cidfile', str(cid), '--entrypoint', '/bin/bash',
                '-e', 'WEBOTS_HOME=/usr/local/webots', '-e', 'PYTHONDONTWRITEBYTECODE=1',
                '-v', f'{project}:/workspace:ro',
                '-v', f'{project / "worlds"}:/workspace/worlds',
                '-v', f'{project / "worlds/crazyflie_runtime_v2.wbt"}:/workspace/worlds/crazyflie_runtime_v2.wbt:ro',
                '-v', f'{assets / "projects"}:/usr/local/webots/projects:ro',
                '-v', f'{OUT}:/workspace/ci-artifacts/experiment-reset-contact-drain',
                '-w', '/workspace', IMAGE, '-lc',
                'timeout -k 5s 600s xvfb-run -a python3 -u tools/ci/experiment_reset_contact_drain.py --native']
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
