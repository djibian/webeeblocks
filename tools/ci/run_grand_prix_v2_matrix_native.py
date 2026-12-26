#!/usr/bin/env python3
"""Independent static native matrix; never a flight or historical PASS transfer."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'ci-artifacts/grand-prix-u-geometry'

# Closed project inputs, not a path-based test-selection heuristic. This
# directory is the only candidate source mounted for the canonical matrix.
# A newly required file must be added explicitly; missing dependencies fail.
MATRIX_INPUTS = (
    'controllers/grand_prix_v2_contact_probe/grand_prix_v2_contact_probe.py',
    'controllers/grand_prix_v2_h_probe/grand_prix_v2_h_probe.py',
    'controllers/grand_prix_v2_l_probe/grand_prix_v2_l_probe.py',
    'tools/ci/grand_prix_u_log_capture.py',
    'tools/ci/run_grand_prix_v2_contact_native.py',
    'tools/ci/run_grand_prix_v2_h_native.py',
    'tools/ci/run_grand_prix_v2_l_native.py',
    'tools/ci/run_grand_prix_v2_matrix_native.py',
    'tools/grand_prix/corridor_sweep_v2.py',
    'tools/grand_prix/course_footprint_v2.py',
    'tools/grand_prix/course_static_world_v2.py',
    'tools/grand_prix/free_flight.py',
    'tools/grand_prix/native_collider_contract_v2.py',
    'tools/grand_prix/native_field_lookup_v2.py',
    'tools/grand_prix/native_sfbbool_v2.py',
    'tools/grand_prix/progression_courses.py',
    'tools/grand_prix/route_courses_v2.py',
    'tools/grand_prix/route_open_h_v2.py',
    'tools/grand_prix/route_solid_v2.py',
    'tools/grand_prix/route_terminal_v2.py',
    'tools/grand_prix/route_v2.py',
    'worlds/crazyflie_runtime_v2.wbt',
)


def _verified_bytes(path, oid):
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o111:
        raise RuntimeError(f'matrix input is not a regular non-executable file: {path}')
    data = path.read_bytes()
    actual = hashlib.sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()
    if actual != oid:
        raise RuntimeError(f'matrix input differs from exact Git blob: {path}')
    return data


def materialize_matrix_project(root, project):
    """Copy exact checkout bytes from a finite, fail-closed Git projection."""
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    entries = subprocess.check_output(
        ['git', 'ls-tree', '-r', '-z', head, '--', *MATRIX_INPUTS], cwd=root)
    inputs = {}
    for raw in entries.split(b'\0'):
        if not raw:
            continue
        meta, name = raw.decode('utf-8').split('\t', 1)
        mode, kind, oid = meta.split()
        if mode != '100644' or kind != 'blob' or name in inputs:
            raise RuntimeError(f'invalid matrix Git entry: {name}')
        inputs[name] = oid
    if set(inputs) != set(MATRIX_INPUTS):
        raise RuntimeError('incomplete matrix Git input inventory')
    project.mkdir()
    for name, oid in inputs.items():
        data = _verified_bytes(root / name, oid)
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o644)
    return dict(source_sha=head, inputs=inputs)


def verify_matrix_project(project, manifest):
    if set(manifest['inputs']) != set(MATRIX_INPUTS):
        raise RuntimeError('incomplete matrix input manifest')
    for name, oid in manifest['inputs'].items():
        _verified_bytes(project / name, oid)


def run_full_route_matrix_native(home):
    """Check native L ranges, L contacts and H geometry on all 12 courses.

    The existing probe implementations own their real observations, refusal
    rules and per-case 120-s caps. Never replace missing proof with a mock.
    """
    if (home / 'resources/version.txt').read_text().strip() != 'R2025a':
        raise RuntimeError('full native matrix needs pinned Webots R2025a')
    from tools.grand_prix.route_courses_v2 import reference_course
    from tools.ci import run_grand_prix_v2_contact_native as contact
    from tools.ci import run_grand_prix_v2_h_native as h_probe
    from tools.ci import run_grand_prix_v2_l_native as l_range

    indices = tuple(range(12))
    contact.native_run(home, indices)
    h_root = OUT / 'route-h-native'
    range_root = OUT / 'route-l-range-native'
    h_probe.native_run(home, indices, output_root=h_root)
    l_range.native_run(home, indices, output_root=range_root)
    expected = [reference_course(index).identifier for index in indices]
    for source, version_key in ((contact.OUT, 'webots'), (h_root, 'webots'),
                                (range_root, 'webots_version')):
        summaries = list(source.glob('invocation-*/summary.json'))
        if len(summaries) != 1:
            raise RuntimeError('missing or ambiguous full native matrix summary')
        summary_path = summaries[0]
        summary = json.loads(summary_path.read_text())
        results = summary.get('results') if type(summary) is dict else None
        if (type(summary) is not dict or summary.get(version_key) != 'R2025a'
                or type(results) is not list
                or [r.get('configuration') for r in results
                    if type(r) is dict] != expected or len(results) != 12):
            raise RuntimeError('incomplete full native matrix')
        for position, (identifier, record) in enumerate(zip(expected, results)):
            expected_file = f'{position:02d}-{identifier}/native.json'
            if record.get('evidence_file') != expected_file:
                raise RuntimeError('native matrix evidence path mismatch')
            file = summary_path.parent / expected_file
            if (not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest()
                    != record.get('evidence_sha256')):
                raise RuntimeError('native matrix evidence digest mismatch')
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {file.relative_to(OUT).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
                for file in OUT.rglob('*') if file.is_file() and file != OUT / 'sha256.json'}
    (OUT / 'sha256.json').write_text(json.dumps(manifest, indent=2) + '\n')


if __name__ == '__main__':
    # Only the existing canonical paired unit owners may use this narrow
    # native entry. The full standalone entry still runs its own common units.
    if os.environ.get('WEBEEBLOCKS_GEOMETRY_COMMON_UNIT_OWNERS') != 'U_A5':
        raise RuntimeError('isolated matrix requires the existing U/A5 unit owners')
    print('GP_U_COMMON_UNITS delegated to required U/A5 owners', flush=True)
    run_full_route_matrix_native(Path(os.environ['WEBOTS_HOME']))
