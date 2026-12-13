#!/usr/bin/env python3
"""Non-decision experiment: can three static probes share one native incarnation?

No product, oracle, Gate or checkpoint change. Original validators and native
probe bodies remain the scientific authorities. Two opposite orderings expose
carry-over; success is NOT permission to replace independent startup sampling.
"""
import hashlib
import json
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
INDICES = (0, 5, 6, 11)
PROBES = {
    'l': ('grand_prix_v2_l_probe', 'GP_V2_L_NATIVE', 'GP_V2_L_NATIVE'),
    'h': ('grand_prix_v2_h_probe', 'GP_V2_H_NATIVE', 'GP_V2_H_NATIVE'),
    'contact': ('grand_prix_v2_contact_probe', 'GP_V2_CONTACT', 'GP_V2_CONTACT_NATIVE'),
}
ORDERS = (('l', 'h', 'contact'), ('contact', 'h', 'l'))
COMBINED = 'experiment_shared_static_probe'


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
                            ('    robot.simulationQuit(0)\n', '    return\n')]
            for old, new in replacements:
                if source.count(old) != 1:
                    raise RuntimeError('unexpected experiment seam: ' + str(original))
                source = source.replace(old, new, 1)
            os.environ[env + '_INDEX'] = str(index)
            os.environ[env + '_OUT'] = str(directory / (key + '.json'))
            namespace = {'__name__': 'static_probe_experiment',
                         '__file__': str(original), 'shared_robot': robot}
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

    baseline = {}
    timings = {}
    start = time.monotonic()
    for key in ('contact', 'h', 'l'):
        dest = OUT / 'baseline' / key
        before = time.monotonic()
        if key == 'contact':
            contact.OUT = dest
            contact.native_run(home, INDICES)
        else:
            modules[key].native_run(home, INDICES, output_root=dest)
        timings['baseline_' + key] = time.monotonic() - before
        folders = list(dest.glob('invocation-*'))
        if len(folders) != 1:
            raise RuntimeError('ambiguous baseline directory')
        summary = json.loads((folders[0] / 'summary.json').read_text())
        if len(summary['results']) != len(INDICES):
            raise RuntimeError('incomplete baseline')
        for position, index in enumerate(INDICES):
            course = reference_course(index)
            case = folders[0] / f'{position:02d}-{course.identifier}'
            proof = case / 'native.json'
            rec = summary['results'][position]
            if (rec['configuration'] != course.identifier or
                    rec['evidence_file'] != proof.relative_to(folders[0]).as_posix() or
                    rec['evidence_sha256'] != sha(proof)):
                raise RuntimeError('baseline evidence identity mismatch')
            baseline[index, key] = check(key, proof, case / 'native.log', course)
    timings['baseline_total'] = time.monotonic() - start

    # Compare every numeric ray reading, not only a selected successful value.
    # No equality of ODE contact cardinality, absolute clocks or IDs is assumed.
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
                for key in order:
                    proof = case / (key + '.json')
                    record = check(key, proof, log, course)
                    old, new = rays(baseline[index, key]), rays(record)
                    if old.keys() != new.keys():
                        raise RuntimeError('ray observation inventory differs')
                    observations.append(dict(order=arm, configuration=course.identifier,
                                             probe=key, sha256=sha(proof), rays=len(old),
                                             max_abs_ray_delta_m=max((abs(old[k] - new[k])
                                                                      for k in old), default=0.0)))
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
    if len(observations) != 24:
        raise RuntimeError('incomplete paired experiment')
    dump(OUT / 'result.json', dict(claim='experimental-static-observations-not-CI-Gate',
                                  indices=INDICES, baseline_native_starts=12,
                                  each_shared_order_native_starts=4,
                                  observations=observations, seconds=timings,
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
