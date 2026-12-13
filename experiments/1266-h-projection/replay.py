"""Non-Gate contrast only: replay original native H evidence in a closed source projection."""
import hashlib
import json
from pathlib import Path
import sys
import time
import zipfile

ROOT = Path('/workspace')
sys.path.insert(0, str(ROOT))
from tools.ci import run_grand_prix_v2_h_native as h
from tools.grand_prix.route_courses_v2 import reference_course

def digest(data):
    return hashlib.sha256(data).hexdigest()

def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)

def rejects(label, callback):
    try:
        callback()
    except (RuntimeError, ValueError, FileNotFoundError):
        print('EXPECTED_REFUSAL', label, flush=True)
    else:
        raise RuntimeError('false acceptance: ' + label)

def main():
    start = time.monotonic()
    prior = Path('/evidence/original.zip')
    require(digest(prior.read_bytes()) == '5964d5b239e8b173aeb8e01654feb7ae129f5399852ddfa50ead3b87d8a3298a', 'original Actions ZIP digest mismatch')
    require(not (ROOT/'.git').exists() and not (ROOT/'AGENTS.md').exists() and not (ROOT/'plugins').exists(), 'projection leaked full checkout')
    records = []
    with zipfile.ZipFile(prior) as archive:
        require(archive.testzip() is None, 'ZIP CRC')
        names = archive.namelist()
        require(len(names) == len(set(names)), 'duplicate ZIP members')
        manifests = [n for n in names if n == 'sha256.json' or n.endswith('/sha256.json')]
        require(len(manifests) == 1, 'unique aggregate manifest')
        manifest_path = manifests[0]
        prefix = manifest_path[:-len('sha256.json')]
        manifest = json.loads(archive.read(manifest_path))
        require(type(manifest) is dict and bool(manifest), 'manifest shape')
        for path, expected in manifest.items():
            require(digest(archive.read(prefix + path)) == expected, 'aggregate digest ' + path)
        summaries = [n for n in names if '/route-h-native/' in '/' + n and n.endswith('/summary.json')]
        require(len(summaries) == 1, 'unique H summary')
        summary_path = summaries[0]
        require(summary_path.startswith(prefix) and summary_path[len(prefix):] in manifest, 'unsealed H summary')
        summary = json.loads(archive.read(summary_path))
        require(summary.get('claim') == h.CLAIM and summary.get('webots') == 'R2025a', 'wrong native claim')
        results = summary['results']
        require(len(results) == 12, 'incomplete H matrix')
        for index, record in enumerate(results):
            course = reference_course(index)
            require(record['configuration'] == course.identifier, 'configuration order')
            world_hash = digest(h.probe_scene(index).encode())
            require(record['world_sha256'] == world_hash, 'world generation changed')
            expected = f'{index:02d}-{course.identifier}/native.json'
            require(record['evidence_file'] == expected, 'evidence path')
            parent = summary_path.rsplit('/', 1)[0] + '/'
            path = parent + expected
            logpath = path.removesuffix('native.json') + 'native.log'
            require(path[len(prefix):] in manifest and logpath[len(prefix):] in manifest, 'unsealed raw evidence')
            raw = archive.read(path)
            require(digest(raw) == record['evidence_sha256'], 'case digest')
            observed = json.loads(raw)
            log = archive.read(logpath).decode(errors='replace')
            require('Traceback (most recent call last)' not in log and not any(l.startswith('ERROR:') for l in log.splitlines()), 'native diagnostic')
            require('GP_V2_H_NATIVE ' + json.dumps(observed, allow_nan=False, sort_keys=True) in log.splitlines(), 'native log witness mismatch')
            h.check_native(observed, course)
            h.check_contacts(observed, course)
            bad = dict(observed, timestep_ms=32)
            rejects('changed timestep ' + course.identifier, lambda: h.check_native(bad, course))
            bad = dict(observed, contact_witnesses=[])
            rejects('removed contacts ' + course.identifier, lambda: h.check_contacts(bad, course))
            records.append(dict(index=index, configuration=course.identifier, world_sha256=world_hash, evidence_sha256=digest(raw)))
        count = len(names)
        sealed = len(manifest)
    loaded = {k: str(v.__file__) for k, v in sys.modules.items() if k.startswith('tools.') and getattr(v, '__file__', None)}
    require(all(Path(p).is_relative_to(ROOT) for p in loaded.values()), 'import outside projection')
    # Negative closure test: without the actual template, generation must fail.
    template = ROOT/'worlds/crazyflie_runtime_v2.wbt'
    temporary = template.with_suffix('.experiment-hidden')
    template.rename(temporary)
    try:
        rejects('missing actual world template', lambda: h.probe_scene(0))
    finally:
        temporary.rename(template)
    output = dict(claim='offline-replay-of-existing-H-observations-not-new-native-PASS', prior_artifact=16680299128,
                  original_zip_sha256=digest(prior.read_bytes()), zip_members=count, manifest_members=sealed,
                  results=records, imported=loaded, elapsed_seconds=time.monotonic()-start)
    Path('/workspace/replay.json').write_text(json.dumps(output,indent=2)+'\n')
    print('REPLAY_H_12_SCOPED_OBSERVATIONS', json.dumps(output), flush=True)

if __name__ == '__main__':
    main()
