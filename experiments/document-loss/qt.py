"""Actual Qt dialog. After the second Save As is pending and WWI has been
closed, finish the disk write and independently compare UI and disk."""
from pathlib import Path
src=Path('tools/ci')
j=(src/'fixtures/grand_prix_route_pause_browser.js').read_text()
j=j[:j.index("    document.getElementById('stepMode').checked=true;")]+"""
    const btn=id=>document.getElementById(id);
    await until(()=>!btn('projectSaveAs').disabled,10000,'no file support '+btn('projectFileState').textContent);
    if(document.body.dataset.projectFileMode!=='wwi-native')throw Error('not Qt');
    btn('projectSaveAs').click();
    await until(()=>!runtimeProjectPending && !btn('projectSave').disabled,20000,'no Qt target');
    record('QT_INITIAL_SAVE',btn('projectFileState').textContent);
    height.setFieldValue('0.5','NUM');
    btn('projectSave').click();
    await until(()=>!runtimeProjectPending,10000,'Qt save pending');
    record('QT_SAME_TARGET',btn('projectFileState').textContent);
    height.setFieldValue('0.6','NUM');
    btn('projectSaveAs').click();
    // The host will independently require the real dialog and hold its
    // acceptance until after the browser reports loss of the socket.
    await delay(2500);
    if(!runtimeProjectPending || !btn('blocklyDiv').inert)throw Error('not locked before loss');
    record('QT_BEFORE_CLOSE',btn('projectFileState').textContent);
    backend.robotWindow.socket.close(1000);
    await until(()=>backend.robotWindow.transportClosed && !runtimeProjectPending,10000,'no settlement');
    if(btn('blocklyDiv').inert || root.isReadOnly() || !btn('submit').disabled ||
      !btn('resetSimulation').disabled || backend.ready || !btn('projectSaveAs').disabled ||
      !btn('projectSave').disabled || !btn('projectOpen').disabled ||
      root.getAllBlocks(false).length!==4 || !btn('projectFileState').textContent.includes('non confirmée'))
      throw Error('UI accepted unconfirmed save '+btn('projectFileState').textContent);
    height.setFieldValue('0.7','NUM');
    record('QT_UNCONFIRMED',btn('projectFileState').textContent);
    await delay(2000);
    if(height.getFieldValue('NUM')!==0.7 || !btn('projectFileState').textContent.includes('non confirmée'))
      throw Error('late confirmation changed UI or document');
    record('QT_DOCUMENT', {height:height.getFieldValue('NUM'),file:btn('projectFileState').textContent});
  }
  experiment().catch(error=>record('FAIL',{message:String(error),stack:String(error.stack||'').slice(0,600)}));
})();
"""
j=j.replace("  const endpoint =", "  window.showSaveFilePicker=window.showOpenFilePicker=undefined;\n  const endpoint =")
(src/'qt_loss.js').write_text(j)
s=(src/'socket_loss.py').read_text().replace("tools/ci/socket_loss.js","tools/ci/qt_loss.js").replace("OUT=ROOT/'ci-artifacts/socket-loss'","OUT=ROOT/'ci-artifacts/qt-loss'")
s=s.replace("str(home/'webots'),'--stdout'", """'bash','-c','python3 /workspace/tools/ci/qt_loss_dialog.py & exec "$@"','driver',
                       str(home/'webots'),'--stdout'""")
a=s.index('                    if WINDOW_LOSS_MODE:',s.index('                    current = events(journal)'))
b=s.index('                    if (not any(',a)
s=s[:a]+"""                    if any(i['stage']=='QT_DOCUMENT' for i in current) and (OUT/'disk.json').is_file():
                        print('QT_DISK_AND_UI', (OUT/'disk.json').read_text(), current,flush=True)
                        break
                    if time.monotonic()>ui_deadline: raise RuntimeError('Qt contrast timed out')
"""+s[b:]
a=s.index('            if WINDOW_LOSS_MODE:',s.index("raise RuntimeError('real Grand Prix Chrome Robot Window never launched')"))
b=s.index('    finally:',a)
s=s[:a]+"""            if not (OUT/'disk.json').is_file():raise RuntimeError('no independent disk proof')
            if 'Segmentation fault' in log.read_text(errors='replace'):raise RuntimeError('Webots crashed')
"""+s[b:]
(src/'qt_loss.py').write_text(s)
