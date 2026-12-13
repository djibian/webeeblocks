"""Non-decision experiment: original producers, fresh observations, closed project."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import zipfile

ROOT = Path('/workspace')
sys.path.insert(0, str(ROOT))
from tools.ci import run_grand_prix_v2_contact_native as contact
from tools.ci import run_grand_prix_v2_h_native as h
from tools.ci import run_grand_prix_v2_l_native as l
from tools.grand_prix.route_courses_v2 import reference_course

OUT = ROOT / 'ci-artifacts/grand-prix-u-geometry'
FAMILIES = [
    ('route-contact-native', contact, contact.CLAIM, 'webots', 'world_sha256', 'GP_V2_CONTACT_NATIVE '),
    ('route-h-native', h, h.CLAIM, 'webots', 'world_sha256', 'GP_V2_H_NATIVE '),
    ('route-l-range-native', l, 'L-only-native-teleport-perception-not-flight', 'webots_version', 'generated_world_sha256', 'GP_V2_L_NATIVE '),
]
def sha(b):
    return hashlib.sha256(b).hexdigest()

def require(ok, label):
    if not ok:
        raise RuntimeError(label)

def main():
    home = Path(os.environ['WEBOTS_HOME'])
    require((home/'resources/version.txt').read_text().strip() == 'R2025a', 'engine version')
    require(not (ROOT/'.git').exists() and not (ROOT/'plugins').exists() and not (ROOT/'AGENTS.md').exists(), 'projection leak')
    evidence = Path('/evidence/replay.zip')
    require(sha(evidence.read_bytes()) == '1986fe9fb35ab728103f560bc205e9f62dccc36bf8bf274ddff1946734133ab4', 'prior archive identity')
    with zipfile.ZipFile(evidence) as z:
        require(z.testzip() is None, 'prior CRC')
        historical = json.loads(z.read('report.json'))
    require(len(historical['archives']) == 4 and len(historical['comparisons']) == 36, 'prior scope')
    old = {}
    for a in historical['archives']:
        require(len(a['records']) == 36, 'prior coverage')
        for record in a['records']:
            key = (record['family'], record['configuration'])
            old.setdefault(key, []).append(record)
    require(len(old) == 36 and all(len(v) == 4 for v in old.values()), 'prior completeness')
    report = dict(claim='fresh isolated static observations, not CI Gate or flight', families=[])
    start = time.monotonic()
    for folder, mod, claim, version_key, world_key, marker in FAMILIES:
        t = time.monotonic()
        target = OUT / folder
        if mod is contact:
            require(contact.OUT == target, 'unexpected L contact destination')
            mod.native_run(home, tuple(range(12)))
        else:
            mod.native_run(home, tuple(range(12)), output_root=target)
        summaries = list(target.glob('invocation-*/summary.json'))
        require(len(summaries) == 1, 'unique fresh summary')
        summary = json.loads(summaries[0].read_text())
        require(summary.get('claim') == claim and summary.get(version_key) == 'R2025a', 'claim/version')
        require(len(summary['results']) == 12, 'fresh matrix count')
        results = []
        for i, record in enumerate(summary['results']):
            course = reference_course(i)
            key = (folder, course.identifier)
            require(record['configuration'] == course.identifier, 'configuration')
            expected = f'{i:02d}-{course.identifier}/native.json'
            require(record['evidence_file'] == expected, 'path')
            rawpath = summaries[0].parent / expected
            raw, log = rawpath.read_bytes(), rawpath.with_name('native.log').read_bytes()
            require(sha(raw) == record['evidence_sha256'], 'case digest')
            require(sha(mod.probe_scene(i).encode()) == record[world_key], 'world digest')
            observed = json.loads(raw)
            mod.check_native(observed, course)
            if mod is h:
                h.check_contacts(observed, course)
            lines = log.decode(errors='replace').splitlines()
            require(lines.count(marker + json.dumps(observed, sort_keys=True, allow_nan=False)) == 1, 'log binding')
            results.append(dict(configuration=course.identifier,
                raw_sha256=sha(raw), log_sha256=sha(log), world_sha256=record[world_key],
                raw_equal=all(x['raw_sha256']==sha(raw) for x in old[key]),
                log_equal=all(x['log_sha256']==sha(log) for x in old[key]),
                world_equal=all(x['world_sha256']==record[world_key] for x in old[key])))
        entry=dict(family=folder, elapsed_seconds=time.monotonic()-t, cases=results)
        report['families'].append(entry)
        (ROOT/'contrast.json').write_text(json.dumps(report,indent=2)+'\n')
        print('NATIVE_CLOSURE_FAMILY',folder,'raw',sum(x['raw_equal'] for x in results),'log',sum(x['log_equal'] for x in results),'world',sum(x['world_equal'] for x in results),'elapsed',entry['elapsed_seconds'],flush=True)
    report['elapsed_seconds']=time.monotonic()-start
    (ROOT/'contrast.json').write_text(json.dumps(report,indent=2)+'\n')
    print('NATIVE_CLOSURE_COMPLETE',sum(len(f['cases']) for f in report['families']),report['elapsed_seconds'],'seconds; not CI Gate',flush=True)

if __name__ == '__main__':
    main()
