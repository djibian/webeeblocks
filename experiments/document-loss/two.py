"""Two loaded Grand Prix documents, one Webots simulation, no flight."""
from pathlib import Path
src=Path('tools/ci')
j=(src/'qt_loss.js').read_text()
j=j[:j.index("    btn('projectSaveAs').click();")]+"""
    if(location.hash==='#other'){
      height.setFieldValue('0.6','NUM');
      window.secondLoaded=true;
      return;
    }
    const url=location.href.split('#')[0]+'#other';
    let second=window.open(url,'_blank'),kind='tab';
    if(!second){
      const f=document.createElement('iframe');f.src=url;document.body.appendChild(f);
      second=f.contentWindow;kind='frame';
    }
    await until(()=>second.secondLoaded,20000,'second UI not live');
    const other=id=>second.document.getElementById(id);
    const snapshot=()=>({kind,a:btn('projectFileState').textContent,b:other('projectFileState').textContent,
      aPending:runtimeProjectPending,bPending:second.runtimeProjectPending,
      aFileId:WebeeBlocksProjectTransport.nextId,bFileId:second.WebeeBlocksProjectTransport.nextId,
      aReady:backend.ready,bReady:second.runtimeBackend.ready});
    record('TWO_LIVE',snapshot());
    if(!backend.ready||!second.runtimeBackend.ready)throw Error('two sessions not ready');
    btn('projectSaveAs').click();
    await delay(350);
    other('projectSaveAs').click();
    await delay(200);
    record('TWO_SENT',snapshot());
    if(!runtimeProjectPending||!second.runtimeProjectPending)throw Error('not both pending');
    await until(()=>!runtimeProjectPending,20000,'first save');
    await delay(450);record('AFTER_FIRST',snapshot());
    await delay(3500);
    record('QT_DOCUMENT',snapshot());
  }
  experiment().catch(error=>record('FAIL',{message:String(error),stack:String(error.stack||'').slice(0,600)}));
})();
"""
(src/'qt_loss.js').write_text(j)
s=(src/'qt_loss.py').read_text()
s=s.replace("print('QT_DISK_AND_UI', (OUT/'disk.json').read_text(), current,flush=True)", """print('TWO_DOCS', (OUT/'disk.json').read_text(), current,flush=True)
                        end=next(i['value'] for i in current if i['stage']=='QT_DOCUMENT')
                        if not (end['a'].endswith('target1.wbb') and end['b'].endswith('target2.wbb')):
                            raise RuntimeError('separate document target association refuted')""")
(src/'qt_loss.py').write_text(s)
d=Path('experiments/document-loss/dialog.py').read_text()
d=d[:d.index('    if i==2:')]+"""    journal=out/'browser-events.jsonl'
    event='TWO_SENT' if i==1 else 'AFTER_FIRST'
    while time.monotonic()<deadline and event not in journal.read_text():time.sleep(.02)
    assert event in journal.read_text()
    if i==2:assert height(out/'target1.wbb')==0.4
    p=out/f'target{i}.wbb'
    d.accept_path(w,str(p))
    wait_closed(d,title,w,deadline)
while time.monotonic()<deadline and not p.exists():time.sleep(.03)
assert height(p)==0.6
(out/'disk.json').write_text(json.dumps({'one':height(out/'target1.wbb'),'two':height(p),'clock':time.monotonic()}))
"""
(src/'qt_loss_dialog.py').write_text(d)
