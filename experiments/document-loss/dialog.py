from firefox_project_dialog_driver import XDriver,wait_window,wait_closed
import os,json,time
from pathlib import Path
out=Path(os.environ['WEBEEBLOCKS_CI_ARTIFACT_DIR'])
d=XDriver()
deadline=time.monotonic()+80
title='Enregistrer le projet WebeeBlocks'
def height(p):
    return json.loads(p.read_bytes())['workspace']['blocks']['blocks'][0]['inputs']['HEIGHT']['block']['fields']['NUM']
for i in [1,2]:
    w=wait_window(d,title,deadline)
    t=time.monotonic()
    print('QT_EXACT_DIALOG',i,w,t,flush=True)
    if i==2:
        journal=out/'browser-events.jsonl'
        while time.monotonic()<deadline and 'QT_UNCONFIRMED' not in journal.read_text():time.sleep(.02)
        entries=[json.loads(line) for line in journal.read_text().splitlines()]
        mark=lambda k:next(e['host_wall_s'] for e in entries if e['event']['stage']==k)
        assert t<mark('QT_BEFORE_CLOSE')<mark('QT_UNCONFIRMED')<time.monotonic()
        assert height(out/'target1.wbb')==0.5
    p=out/f'target{i}.wbb'
    d.accept_path(w,str(p))
    wait_closed(d,title,w,deadline)
while time.monotonic()<deadline and not p.exists():time.sleep(.03)
assert height(p)==0.6
(out/'disk.json').write_text(json.dumps({'same_file':height(out/'target1.wbb'),'after_loss':height(p),'clock':time.monotonic()}))
