"""R1a diagnostic: compare observation predicates, not product flight behavior."""
import ast
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    'tools/ci/export_historical_blockly_program.py': (
        '15a9d45c273efdb7db7830b17386f0ac833e9133',
        ('instrument_print_observer', 'instrument_completion_observer', 'instrument_sensor_probe_observer')),
    'tools/grand_prix/evaluator_native_kinematics_v2.py': (
        '9dfcfba91636a7c7c9190a10c62c8eb13a28d75e',
        ('_vector', '_orientation', '_now_ms')),
}


def load_functions(source, names):
    tree = ast.parse(source)
    selected = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    if {n.name for n in selected} != set(names):
        raise RuntimeError('missing exact functions')
    ns = {'math': math}
    exec(compile(ast.Module(body=selected, type_ignores=[]), '<source functions>', 'exec'), ns)
    return ns


def load_exact(path):
    expected, names = SOURCES[path]
    file = ROOT / path
    observed = subprocess.check_output(['git', 'hash-object', str(file)], cwd=ROOT, text=True).strip()
    if observed != expected:
        raise RuntimeError(f'source drift: {path} {observed}')
    return load_functions(file.read_text(encoding='utf-8'), names)


def run(w, k):
    results = []
    marker = 'R1A_MARKER'
    def observe(name, wrapper, stimulus, expected, *args):
        src = wrapper(stimulus, 'R1A-synthetic', marker, *args)
        p = subprocess.run([sys.executable, '-I', '-c', src], capture_output=True, text=True, timeout=5)
        actual = p.returncode == 0 and marker in p.stdout.splitlines()
        if actual != expected:
            raise AssertionError((name, actual, p.stdout, p.stderr))
        results.append({'case': name, 'marker_and_exit_0': actual, 'exit': p.returncode})
    complete = w['instrument_completion_observer']
    printed = w['instrument_print_observer']
    multi = w['instrument_sensor_probe_observer']
    observe('completion without motion', complete, 'pass', True)
    observe('completion interrupted', complete, 'raise RuntimeError("failed")', False)
    observe('print without sensor access', printed, 'print("constant")', True)
    observe('print nonfinite sample', printed, 'print(float("nan"))', True)
    observe('no print', printed, 'pass', False)
    observe('print then error', printed, 'print("constant"); raise RuntimeError("failed")', False)
    prefixes = ('Gyro:', 'GPS:', 'getDist:', 'getColor:')
    observe('all prefixes with invalid values', multi, '\n'.join(f'print({(p + " invalid")!r})' for p in prefixes), True, prefixes)
    observe('one prefix missing', multi, '\n'.join(f'print({p!r})' for p in prefixes[:-1]), False, prefixes)
    def check(name, f, args, expected):
        try:
            f(*args)
        except RuntimeError as e:
            actual, reason = False, str(e)
        else:
            actual, reason = True, None
        if actual != expected:
            raise AssertionError((name, actual, reason))
        results.append({'case': name, 'accepted': actual, 'reason': reason})
    check('current finite pose', k['_vector'], ([0., 0., .65], 3, 'position'), True)
    check('current NaN pose', k['_vector'], ([0., 0., float('nan')], 3, 'position'), False)
    check('current nonfinite velocity', k['_vector'], ([0., 0., 0., 0., 0., float('inf')], 6, 'linear/angular velocity'), False)
    check('current proper rotation', k['_orientation'], ([1.,0.,0.,0.,1.,0.,0.,0.,1.],), True)
    check('current reflected orientation', k['_orientation'], ([1.,0.,0.,0.,1.,0.,0.,0.,-1.],), False)
    check('current singular orientation', k['_orientation'], ([1.,0.,0.,0.,0.,0.,0.,0.,1.],), False)
    check('current canonical tick', k['_now_ms'], (2.112,), True)
    check('current off-grid tick', k['_now_ms'], (2.113,), False)
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    run(*(load_exact(path) for path in SOURCES))
