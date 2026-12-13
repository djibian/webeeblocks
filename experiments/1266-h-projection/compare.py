import hashlib, json
from pathlib import Path
root=Path('/workspace')
old=json.loads((root/'replay.json').read_text())
records={r['configuration']:r for r in old['results']}
summaries=list((root/'ci-artifacts/grand-prix-v2-h-native').glob('invocation-*/summary.json'))
if len(summaries)!=1: raise RuntimeError('fresh summary count')
summary=json.loads(summaries[0].read_text())
if summary.get('claim')!='full-course-native-H-rays-and-contact-no-flight' or len(summary.get('results',[]))!=2: raise RuntimeError('fresh scope')
contrast=[]
for r in summary['results']:
    raw=summaries[0].parent/r['evidence_file']
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=r['evidence_sha256']: raise RuntimeError('fresh hash')
    oldr=records[r['configuration']]
    if r['world_sha256']!=oldr['world_sha256']: raise RuntimeError('fresh world differs')
    contrast.append(dict(configuration=r['configuration'], world_equal=True, raw_equal=r['evidence_sha256']==oldr['evidence_sha256'],
                         fresh_sha256=r['evidence_sha256'], old_sha256=oldr['evidence_sha256']))
(root/'contrast.json').write_text(json.dumps(contrast,indent=2)+'\n')
print('FRESH_H_PROJECTION_CONTRAST',json.dumps(contrast),flush=True)
