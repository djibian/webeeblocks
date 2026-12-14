#!/usr/bin/env python3
"""Non-Gate #637 contrast: is one unpowered H contact sufficient for reset history?
Two known courses, five isolated fresh-process arms; no pupil or motor commands.
A repeat reset at +8ms is diagnostic only, never a proposed Runtime recovery.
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
OUT = ROOT / 'ci-artifacts/experiment-reset-contact-history'
INDICES = (5, 11)
ARMS = ('fresh', 'free', 'contact', 'h', 'h-repeat')
COMBINED = 'experiment_reset_contact_history'
PROBES = {
    'h': ('grand_prix_v2_h_probe', 'GP_V2_H_NATIVE', 'GP_V2_H_NATIVE'),
    'contact': ('grand_prix_v2_contact_probe', 'GP_V2_CONTACT', 'GP_V2_CONTACT_NATIVE'),
}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError('unexpected exact-source seam: ' + repr(old))
    return source.replace(old, new, 1)


def run_probe(robot, index, directory, key, repeat=False):
    name, env, _ = PROBES[key]
    original = ROOT / 'controllers' / name / (name + '.py')
    source = original.read_text()
    source = replace_once(source, '    robot = Supervisor()\n', '    robot = shared_robot\n')
    source = replace_once(source, '    robot.simulationQuit(0)\n', '    return\n')
    if repeat:
        if key != 'contact':
            raise RuntimeError('repeat is restricted to first L free phase')
        source = replace_once(
            source, '    def capture(position, phase):\n',
            '    repeat_pending = True\n\n'
            '    def capture(position, phase):\n        nonlocal repeat_pending\n')
        seam = '                                     target_contacts=contacts(collider, False)))\n'
        source = replace_once(
            source, seam, seam +
            '            if repeat_pending and phase == "free" and tick == 0:\n'
            '                vehicle.resetPhysics()\n'
            '                repeat_pending = False\n'
            '                print("EXPERIMENT_REPEAT_RESET " + str(ms), flush=True)\n')
    os.environ.pop('GP_V2_H_NATIVE_ACTIVITY', None)
    os.environ[env + '_INDEX'] = str(index)
    os.environ[env + '_OUT'] = str(directory / (key + '.json'))
    namespace = {'__name__': 'reset_history_experiment_probe',
                 '__file__': str(original), 'shared_robot': robot}
    print('EXPERIMENT_PROBE_BEGIN ' + key, flush=True)
    exec(compile(source, str(original), 'exec'), namespace)
    namespace['witness']()
    print('EXPERIMENT_PROBE_END ' + key, flush=True)


def isolated_prehistory(robot, course, directory, overlap):
    # Reuse the exact final RIGHT H post and its original free/overlap poses.
    # This is not a substitute for the full H scientific qualification.
    from tools.grand_prix.route_open_h_v2 import open_h_boxes
    from tools.grand_prix.native_collider_contract_v2 import (
        canonical_native_boxes, verify_native_boxes,
    )
    verify_native_boxes(robot, course, canonical_native_boxes(course))
    gate = course.gates[-1]
    leg = course.route.legs[gate.leg_index]
    centre = leg.at(gate.along)
    name = f"GP_V2_H_{gate.leg_index}_RIGHT"
    post = next(box for box in open_h_boxes(course) if box.name == name)
    target = robot.getFromDef(name)
    vehicle = robot.getSelf()
    if target is None or target.getTypeName() != 'Solid' or vehicle.getTypeName() != 'Crazyflie':
        raise RuntimeError('wrong physical excitation nodes')
    bound = vehicle.getBaseNodeField('boundingObject').getSFNode()
    radius = bound.getField('radius').getSFFloat()
    if bound.getTypeName() != 'Cylinder' or not math.isclose(radius, .05, rel_tol=0, abs_tol=1e-9):
        raise RuntimeError('unexpected physical excitation cylinder')
    inset = (post.sy if leg.direction % 2 == 0 else post.sx) / 2 + radius - .015
    if leg.direction % 2 == 0:
        side = 1 if post.y > centre[1] else -1
        hit = [post.x, post.y - side * inset, .40]
    else:
        side = 1 if post.x > centre[0] else -1
        hit = [post.x - side * inset, post.y, .40]
    position = hit if overlap else [*centre, .40]
    vehicle.getField('translation').setSFVec3f(position)
    vehicle.getField('rotation').setSFRotation([0, 0, 1, 0])
    vehicle.resetPhysics()

    def contacts(node, descendants):
        points = [dict(point=list(p.point), node_id=p.node_id)
                  for p in node.getContactPoints(includeDescendants=descendants)]
        if len(points) > 2048 or any(
                type(p['node_id']) is not int or len(p['point']) != 3 or
                any(not math.isfinite(v) for v in p['point']) for p in points):
            raise RuntimeError('invalid physical excitation contact array')
        return points

    samples = []
    for _ in range(3):
        if robot.step(8) == -1:
            raise RuntimeError('interrupted physical excitation')
        samples.append(dict(time_ms=round(robot.getTime() * 1000),
                            contacts=contacts(vehicle, True),
                            target_contacts=contacts(target, False)))
    reciprocal = any(
        p['node_id'] == target.getId() and
        any(math.dist(p['point'], own['point']) <= 1e-6 for own in s['contacts'])
        for s in samples for p in s['target_contacts'])
    if overlap and not reciprocal:
        raise RuntimeError('single actual reciprocal contact not observed')
    if not overlap and any(s['contacts'] or s['target_contacts'] for s in samples):
        raise RuntimeError('free matched control has a contact')
    record = dict(target=name, target_id=target.getId(), position=position,
                  overlap=overlap, reciprocal=reciprocal, samples=samples)
    dump(directory / 'prehistory.json', record)
    print('EXPERIMENT_PREHISTORY ' + json.dumps(record, sort_keys=True, allow_nan=False),
          flush=True)
    # Same duration as the original H final stdout grace step.
    if robot.step(8) == -1:
        raise RuntimeError('interrupted physical excitation grace')


def controller_main():
    from controller import Supervisor
    from tools.grand_prix.route_courses_v2 import reference_course
    robot = Supervisor()
    directory = Path(os.environ['GP_EXPERIMENT_CASE'])
    try:
        index = int(os.environ['GP_EXPERIMENT_INDEX'])
        arm = os.environ['GP_EXPERIMENT_ARM']
        if index not in INDICES or arm not in ARMS or int(robot.getBasicTimeStep()) != 8:
            raise RuntimeError('unexpected experiment subject')
        if arm in ('free', 'contact'):
            isolated_prehistory(robot, reference_course(index), directory, arm == 'contact')
        elif arm in ('h', 'h-repeat'):
            run_probe(robot, index, directory, 'h')
        run_probe(robot, index, directory, 'contact', repeat=arm == 'h-repeat')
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
    from tools.ci import run_grand_prix_v2_h_native as h
    from tools.ci import run_grand_prix_v2_l_native as l
    from tools.ci.grand_prix_u_log_capture import require_no_terminal_crash
    from tools.grand_prix.route_courses_v2 import reference_course
    home = Path(os.environ['WEBOTS_HOME'])
    if (home / 'resources/version.txt').read_text().strip() != 'R2025a':
        raise RuntimeError('wrong Webots version')
    modules = {'contact': contact, 'h': h, 'l': l}
    observations = []
    for index in INDICES:
        course = reference_course(index)
        scenes = []
        for key, module in modules.items():
            name = 'grand_prix_v2_l_probe' if key == 'l' else PROBES[key][0]
            scenes.append(replace_once(module.probe_scene(index),
                                       'controller "' + name + '"',
                                       'controller "' + COMBINED + '"'))
        if len(set(scenes)) != 1:
            raise RuntimeError('original static scenes differ except controller')
        scene = scenes[0]
        for arm in ARMS:
            case = OUT / course.identifier / arm
            case.mkdir(parents=True)
            (case / 'world.wbt').write_text(scene)
            with tempfile.NamedTemporaryFile(mode='w', suffix='.wbt',
                                             prefix='experiment_reset_history_', dir=ROOT / 'worlds',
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
                keys = ('h', 'contact') if arm in ('h', 'h-repeat') else ('contact',)
                expected = [prefix + key for key in keys for prefix in
                            ('EXPERIMENT_PROBE_BEGIN ', 'EXPERIMENT_PROBE_END ')]
                if [x for x in lines if x.startswith('EXPERIMENT_PROBE_')] != expected:
                    raise RuntimeError('incomplete or reordered actual proof')
                if lines.count('EXPERIMENT_COMPLETE ' + arm) != 1:
                    raise RuntimeError('incomplete experiment arm')
                digests = {}
                for key in keys:
                    proof = case / (key + '.json')
                    record = json.loads(proof.read_bytes())
                    modules[key].check_native(record, course)
                    if key == 'h':
                        h.check_contacts(record, course)
                    marker = PROBES[key][2] + ' ' + json.dumps(record, sort_keys=True, allow_nan=False)
                    if lines.count(marker) != 1:
                        raise RuntimeError('missing exact scientific witness')
                    digests[key] = sha(proof)
                if arm in ('free', 'contact'):
                    pre = json.loads((case / 'prehistory.json').read_bytes())
                    if pre['overlap'] != (arm == 'contact') or pre['reciprocal'] != (arm == 'contact'):
                        raise RuntimeError('wrong isolated prehistory result')
                    if lines.count('EXPERIMENT_PREHISTORY ' + json.dumps(pre, sort_keys=True, allow_nan=False)) != 1:
                        raise RuntimeError('prehistory identity mismatch')
                    digests['prehistory'] = sha(case / 'prehistory.json')
                prefix = 'GP_V2_CONTACT_DIAG '
                all_trace = [json.loads(x[len(prefix):]) for x in lines if x.startswith(prefix)]
                if len(all_trace) != 32:
                    raise RuntimeError('wrong contact diagnostic inventory')
                trace = all_trace[:4]
                if ([(t['phase'], t['event'], t['tick']) for t in trace] !=
                        [('free', 'after_reset', 0)] +
                        [('free', 'after_step', k) for k in (1, 2, 3)] or
                        [t['time_ms'] - trace[0]['time_ms'] for t in trace] != [0, 8, 16, 24]):
                    raise RuntimeError('wrong first free phase clock/inventory')
                repeat_lines = [x for x in lines if x.startswith('EXPERIMENT_REPEAT_RESET ')]
                if repeat_lines != (['EXPERIMENT_REPEAT_RESET ' + str(trace[1]['time_ms'])]
                                    if arm == 'h-repeat' else []):
                    raise RuntimeError('wrong extra reset boundary')
                item = dict(configuration=course.identifier, arm=arm,
                            world_sha256=sha(case / 'world.wbt'), proof_sha256=digests,
                            seconds=time.monotonic() - before, first_free_trace=trace,
                            angular_norms=[math.hypot(*t['vehicle_velocity'][3:]) for t in trace])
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
    dump(OUT / 'result.json', dict(claim='unpowered-static-history-not-runtime-reset-or-Gate',
                                  indices=INDICES, arms=ARMS, native_starts=len(observations),
                                  observations=observations,
                                  engine_sha256=sha(home / 'bin/webots-bin')))
    print('EXPERIMENT_ALL_NATIVE_ORACLES_PASSED', flush=True)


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
                              'from tools.ci.experiment_reset_contact_history import controller_main\n'
                              'controller_main()\n')
        dump(OUT / 'subject.json', dict(manifest, webots_image=IMAGE, webots_assets=SOURCE,
                                       experiment_sha256=sha(SELF),
                                       fatal_veto_sha256=sha(ROOT / 'tools/ci/grand_prix_u_log_capture.py')))
        mount_out = project / 'ci-artifacts/experiment-reset-contact-history'
        mount_out.mkdir(parents=True)
        cid = tmp / 'container.cid'
        args = ['docker', 'run', '--rm', '--init', '--network', 'none',
                '--cidfile', str(cid), '--entrypoint', '/bin/bash',
                '-e', 'WEBOTS_HOME=/usr/local/webots', '-e', 'PYTHONDONTWRITEBYTECODE=1',
                '-v', f'{project}:/workspace:ro',
                '-v', f'{project / "worlds"}:/workspace/worlds',
                '-v', f'{project / "worlds/crazyflie_runtime_v2.wbt"}:/workspace/worlds/crazyflie_runtime_v2.wbt:ro',
                '-v', f'{assets / "projects"}:/usr/local/webots/projects:ro',
                '-v', f'{OUT}:/workspace/ci-artifacts/experiment-reset-contact-history',
                '-w', '/workspace', IMAGE, '-lc',
                'timeout -k 5s 600s xvfb-run -a python3 -u tools/ci/experiment_reset_contact_history.py --native']
        try:
            with (OUT / 'docker.log').open('w') as stream:
                subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT,
                               check=True, timeout=650)
        finally:
            retire_container(cid)
            verify_matrix_project(project, manifest)
    if not (OUT / 'result.json').is_file():
        raise RuntimeError('experiment did not produce completed contact-history observations')
    print((OUT / 'result.json').read_text())


if __name__ == '__main__':
    if sys.argv[1:] == ['--native']:
        native_main()
    elif not sys.argv[1:]:
        host_main()
    else:
        raise RuntimeError('unexpected experiment arguments')
