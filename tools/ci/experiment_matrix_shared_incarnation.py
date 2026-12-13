#!/usr/bin/env python3
"""Non-decision paired native experiment: physical history at the L-to-H boundary.

Fresh H versus L-then-H on all 12 reference courses. Observe actual pose,
velocity and orientation after existing steps; also read L body contact points.
No extra physics step, product change, oracle replacement or startup waiver.
Prior archives establish the separate L-contact baseline; do not repeat it.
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
OUT = ROOT / 'ci-artifacts/experiment-shared-incarnation'
INDICES = tuple(range(12))
PROBES = {
    'l': ('grand_prix_v2_l_probe', 'GP_V2_L_NATIVE', 'GP_V2_L_NATIVE'),
    'h': ('grand_prix_v2_h_probe', 'GP_V2_H_NATIVE', 'GP_V2_H_NATIVE'),
    'contact': ('grand_prix_v2_contact_probe', 'GP_V2_CONTACT', 'GP_V2_CONTACT_NATIVE'),
}
ORDERS = (('h',), ('l', 'h'))
COMBINED = 'experiment_shared_static_probe'


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trace_step(robot, probe, phase, tick):
    vehicle = robot.getSelf()
    if vehicle is None:
        raise RuntimeError('missing native vehicle for physical contrast')
    state = {}
    for key, values, size in (
            ('position', vehicle.getPosition(), 3),
            ('orientation', vehicle.getOrientation(), 9),
            ('velocity', vehicle.getVelocity(), 6)):
        if (not isinstance(values, (list, tuple)) or len(values) != size or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in values)):
            raise RuntimeError('invalid native state readback: ' + key)
        state[key] = list(values)
    contacts = None
    if probe == 'l':
        raw = vehicle.getContactPoints(includeDescendants=True)
        if not isinstance(raw, (list, tuple)) or len(raw) > 2048:
            raise RuntimeError('invalid L native body contact inventory')
        contacts = []
        for hit in raw:
            point, identity = hit.point, hit.node_id
            if (not isinstance(point, (list, tuple)) or len(point) != 3 or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in point) or
                    type(identity) is not int):
                raise RuntimeError('invalid L native body contact point')
            contacts.append(dict(point=list(point), node_id=identity))
    ms = round(robot.getTime() * 1000)
    if ms % 8:
        raise RuntimeError('native diagnostic clock outside 8-ms grid')
    print('EXPERIMENT_STATE ' + json.dumps(
        dict(probe=probe, phase=phase, tick=tick, time_ms=ms,
             contacts=contacts, **state), sort_keys=True, allow_nan=False), flush=True)


def controller_main():
    from controller import Supervisor
    robot = Supervisor()
    directory = Path(os.environ['GP_EXPERIMENT_CASE'])
    try:
        index = int(os.environ['GP_EXPERIMENT_INDEX'])
        order = tuple(os.environ['GP_EXPERIMENT_ORDER'].split(','))
        if index not in INDICES or order not in ORDERS:
            raise RuntimeError('invalid experiment subject')
        os.environ.pop('GP_V2_H_NATIVE_ACTIVITY', None)
        for key in order:
            name, env, _ = PROBES[key]
            original = ROOT / 'controllers' / name / (name + '.py')
            source = original.read_text()
            replacements = [('    robot = Supervisor()\n', '    robot = shared_robot\n'),
                            ('    robot.step(step)\n',
                             '    if robot.step(step) == -1:\n'
                             '        raise RuntimeError("experiment grace step interrupted")\n'),
                            ('    robot.simulationQuit(0)\n', '    return\n')]
            if key == 'l':
                line = "                raise RuntimeError('Webots ended before native sample')\n"
                replacements.append((line, line + "            trace_step(robot, 'l', 'ray', _ + 1)\n"))
            elif key == 'h':
                line = '                raise RuntimeError("Webots quit before native ray measurement")\n'
                replacements.append((line, line + "            trace_step(robot, 'h', 'ray', _ + 1)\n"))
                line = '                raise RuntimeError("native H contact acquisition interrupted")\n'
                replacements.append((line, line + "            trace_step(robot, 'h', 'contact', _ + 1)\n"))
            else:
                raise RuntimeError('unexpected probe in physical contrast')
            for old, new in replacements:
                if source.count(old) != 1:
                    raise RuntimeError('unexpected experiment seam: ' + str(original))
                source = source.replace(old, new, 1)
            os.environ[env + '_INDEX'] = str(index)
            os.environ[env + '_OUT'] = str(directory / (key + '.json'))
            namespace = {'__name__': 'static_probe_experiment',
                         '__file__': str(original), 'shared_robot': robot,
                         'trace_step': trace_step}
            print('EXPERIMENT_PROBE_BEGIN ' + key, flush=True)
            exec(compile(source, str(original), 'exec'), namespace)
            namespace['witness']()
            print('EXPERIMENT_PROBE_END ' + key, flush=True)
        if robot.step(8) == -1:
            raise RuntimeError('native experiment terminated before final grace step')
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
    def check(key, proof, log, course):
        record = json.loads(proof.read_bytes())
        modules[key].check_native(record, course)
        if key == 'h':
            h.check_contacts(record, course)
        require_no_terminal_crash(log)
        output = log.read_text(errors='replace').splitlines()
        if any(line.startswith('ERROR:') for line in output):
            raise RuntimeError('native ERROR: ' + str(log))
        marker = PROBES[key][2] + ' ' + json.dumps(record, sort_keys=True, allow_nan=False)
        if output.count(marker) != 1:
            raise RuntimeError('missing or duplicate exact native witness: ' + str(proof))
        return record

    timings = {}

    # Inventory all four-direction readings for independent offline comparison.
    # Native validators still execute on every observation.
    def rays(record, prefix=()):
        result = {}
        if isinstance(record, dict):
            if all(type(record.get(k)) in (int, float) for k in ('front', 'back', 'left', 'right')):
                for k in ('front', 'back', 'left', 'right'):
                    result[prefix + (k,)] = record[k]
            for k, v in record.items():
                result.update(rays(v, prefix + (k,)))
        elif isinstance(record, list):
            for i, v in enumerate(record):
                result.update(rays(v, prefix + (str(i),)))
        return result

    observations = []
    states = {}
    h_records = {}
    for order in ORDERS:
        arm = '-'.join(order)
        before = time.monotonic()
        for index in INDICES:
            course = reference_course(index)
            case = OUT / arm / course.identifier
            case.mkdir(parents=True)
            # All three original scene generators must agree byte-for-byte once
            # only their controller identifier is substituted.
            scenes = []
            for key, module in modules.items():
                scene = module.probe_scene(index)
                old = 'controller "' + PROBES[key][0] + '"'
                if scene.count(old) != 1:
                    raise RuntimeError('ambiguous native scene controller')
                scenes.append(scene.replace(old, 'controller "' + COMBINED + '"', 1))
            if len(set(scenes)) != 1:
                raise RuntimeError('probe scenes not identical except controller')
            scene = scenes[0]
            (case / 'world.wbt').write_text(scene)
            with tempfile.NamedTemporaryFile(mode='w', suffix='.wbt',
                                             prefix='experiment_shared_', dir=ROOT / 'worlds',
                                             delete=False) as target:
                target.write(scene)
                world = Path(target.name)
            env = dict(os.environ, GP_EXPERIMENT_CASE=str(case),
                       GP_EXPERIMENT_INDEX=str(index), GP_EXPERIMENT_ORDER=','.join(order),
                       LIBGL_ALWAYS_SOFTWARE='true',
                       WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true')
            process = None
            case_start = time.monotonic()
            try:
                with (case / 'native.log').open('w') as stream:
                    process = subprocess.Popen([str(home / 'webots'), '--stdout', '--stderr',
                                                '--batch', '--mode=fast', '--minimize', str(world)],
                                               cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
                    status = process.wait(timeout=120)
                if status != 0 or (case / 'failure.log').exists():
                    raise RuntimeError('combined native process failed: ' + str(case))
                log = case / 'native.log'
                lines = [line for line in log.read_text(errors='replace').splitlines()
                         if line.startswith('EXPERIMENT_PROBE_')]
                expected = [marker + key for key in order for marker in
                            ('EXPERIMENT_PROBE_BEGIN ', 'EXPERIMENT_PROBE_END ')]
                if lines != expected:
                    raise RuntimeError('missing or reordered native probe execution')
                traces = [json.loads(line[len('EXPERIMENT_STATE '):])
                          for line in log.read_text(errors='replace').splitlines()
                          if line.startswith('EXPERIMENT_STATE ')]
                gates = len(course.gates)
                expected_traces = []
                for key in order:
                    phases = [('ray', 8)] if key == 'l' else [
                        ('ray', 2 * gates + 2), ('contact', 7 * gates + 2)]
                    for phase, samples in phases:
                        expected_traces.extend((key, phase, tick)
                                               for _ in range(samples) for tick in (1, 2, 3))
                if [(t['probe'], t['phase'], t['tick']) for t in traces] != expected_traces:
                    raise RuntimeError('missing or reordered physical diagnostic steps')
                for t in traces:
                    if (t['probe'] == 'l' and type(t['contacts']) is not list or
                            t['probe'] == 'h' and t['contacts'] is not None):
                        raise RuntimeError('wrong physical diagnostic contact subject')
                dump(case / 'states.json', traces)
                states[(arm, course.identifier)] = traces
                for key in order:
                    proof = case / (key + '.json')
                    record = check(key, proof, log, course)
                    if key == 'h':
                        h_records[(arm, course.identifier)] = record
                    observations.append(dict(order=arm, configuration=course.identifier,
                                             probe=key, sha256=sha(proof), rays=len(rays(record))))
                dump(case / 'case.json', dict(world_sha256=sha(case / 'world.wbt'),
                                              seconds=time.monotonic() - case_start,
                                              order=order))
            finally:
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait()
                world.unlink(missing_ok=True)
                world.with_name('.' + world.stem + '.wbproj').unlink(missing_ok=True)
        timings[arm] = time.monotonic() - before
    if len(observations) != 36 or len(states) != 24 or len(h_records) != 24:
        raise RuntimeError('incomplete paired physical contrast')

    def shifted(value, offset):
        if isinstance(value, dict):
            return {k: v - offset if k == 'time_ms' else shifted(v, offset)
                    for k, v in value.items()}
        if isinstance(value, list):
            return [shifted(v, offset) for v in value]
        return value

    comparisons = []
    for index in INDICES:
        identifier = reference_course(index).identifier
        fresh = states[('h', identifier)]
        shared = [t for t in states[('l-h', identifier)] if t['probe'] == 'h']
        l_states = [t for t in states[('l-h', identifier)] if t['probe'] == 'l']
        if not fresh or len(fresh) != len(shared) or len(l_states) != 24:
            raise RuntimeError('incomplete paired state trace')
        offset = shared[0]['time_ms'] - fresh[0]['time_ms']
        mismatches = [i for i, (a, c) in enumerate(zip(fresh, shared))
                      if a != shifted(c, offset)]
        state_fields = ('position', 'orientation', 'velocity')
        maxima = {field: max(abs(x - y) for a, c in zip(fresh, shared)
                            for x, y in zip(a[field], c[field])) for field in state_fields}
        comparisons.append(dict(
            configuration=identifier, h_steps=len(fresh), time_offset_ms=offset,
            all_h_clocks_shift_equally=all(c['time_ms'] - a['time_ms'] == offset
                                           for a, c in zip(fresh, shared)),
            h_science_equal_after_clock_shift=(
                h_records[('h', identifier)] == shifted(h_records[('l-h', identifier)], offset)),
            h_state_difference_indices=mismatches, max_absolute_deltas=maxima,
            l_native_contact_steps=[i for i, t in enumerate(l_states) if t['contacts']]))
    dump(OUT / 'result.json', dict(claim='experimental-L-to-H-physical-history-not-CI-Gate',
                                  indices=INDICES, fresh_h_native_starts=12,
                                  shared_l_h_native_starts=12,
                                  archived_baseline_run=49167709642,
                                  archived_baseline_artifact=16699410260,
                                  observations=observations, seconds=timings,
                                  comparisons=comparisons,
                                  engine_sha256=sha(home / 'bin/webots-bin')))
    print('EXPERIMENT_ALL_NATIVE_ORACLES_PASSED ' + json.dumps(timings), flush=True)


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
                              'from tools.ci.experiment_matrix_shared_incarnation import controller_main\n'
                              'controller_main()\n')
        dump(OUT / 'subject.json', dict(manifest, webots_image=IMAGE, webots_assets=SOURCE,
                                       experiment_sha256=sha(SELF),
                                       fatal_veto_sha256=sha(ROOT / 'tools/ci/grand_prix_u_log_capture.py')))
        mount_out = project / 'ci-artifacts/experiment-shared-incarnation'
        mount_out.mkdir(parents=True)
        cid = tmp / 'container.cid'
        args = ['docker', 'run', '--rm', '--init', '--network', 'none',
                '--cidfile', str(cid), '--entrypoint', '/bin/bash',
                '-e', 'WEBOTS_HOME=/usr/local/webots', '-e', 'PYTHONDONTWRITEBYTECODE=1',
                '-v', f'{project}:/workspace:ro',
                '-v', f'{project / "worlds"}:/workspace/worlds',
                '-v', f'{project / "worlds/crazyflie_runtime_v2.wbt"}:/workspace/worlds/crazyflie_runtime_v2.wbt:ro',
                '-v', f'{assets / "projects"}:/usr/local/webots/projects:ro',
                '-v', f'{OUT}:/workspace/ci-artifacts/experiment-shared-incarnation',
                '-w', '/workspace', IMAGE, '-lc',
                'timeout -k 5s 1100s xvfb-run -a python3 -u tools/ci/experiment_matrix_shared_incarnation.py --native']
        try:
            with (OUT / 'docker.log').open('w') as stream:
                subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT,
                               check=True, timeout=1150)
        finally:
            retire_container(cid)
            verify_matrix_project(project, manifest)
    if not (OUT / 'result.json').is_file():
        raise RuntimeError('experiment did not produce completed paired observations')
    print((OUT / 'result.json').read_text())


if __name__ == '__main__':
    if sys.argv[1:] == ['--native']:
        native_main()
    elif not sys.argv[1:]:
        host_main()
    else:
        raise RuntimeError('unexpected experiment arguments')
