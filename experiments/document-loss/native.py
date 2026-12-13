"""One isolated contrast. Keep Chrome alive and lose its WebSocket in real native PAUSE."""
from pathlib import Path
src=Path('tools/ci')
def change(s,a,b):
    if s.count(a)!=1:raise RuntimeError('fixture no longer matches '+repr(a))
    return s.replace(a,b)
js=(src/'fixtures/grand_prix_route_pause_browser.js').read_text()
js=change(js,"    document.getElementById('stepMode').checked=true;", """
    const btn=id=>document.getElementById(id);
    const handle=await (await navigator.storage.getDirectory()).getFileHandle('test.wbb',{create:true});
    const saved=async()=>JSON.parse(await (await handle.getFile()).text()).workspace.blocks.blocks[0].inputs.HEIGHT.block.fields.NUM;
    window.showSaveFilePicker=async()=>handle;
    window.showOpenFilePicker=async()=>[handle];
    await until(()=>!btn('projectSaveAs').disabled,10000,'no File System Access');
    btn('projectSaveAs').click();
    await until(()=>!runtimeProjectPending && !btn('projectSave').disabled,5000,'no saved target');
    if(await saved()!==0.4)throw Error('wrong initial file');
    record('FILE_BEFORE',{height:await saved()});
    document.getElementById('stepMode').checked=true;""")
js=change(js,"      return; // Keep the live native PAUSE and browser heartbeat until killed.", """
      const channel=backend.robotWindow.socket;
      if(channel.readyState!==1||!root.isReadOnly())throw Error('not live or locked before loss');
      channel.close(1000);
      await until(()=>channel.readyState===3 && !window.runtimeRunning &&
        !window.runtimeOutcomePending && !root.isReadOnly(),6000,'no document after real socket loss');
      const check=()=>{if(btn('runtimeState').textContent!=='ERREUR'||!btn('submit').disabled||
          !btn('resetSimulation').disabled||backend.ready||!backend.robotWindow.transportClosed||
          !runtimeSafetyUnknown||backend.robotWindow.pendingMsgs.length||btn('projectSave').disabled||
          window.WebeeBlocksRouteClockBinding()||nativeResumeCount!==1)throw Error('lost authority fence');};
      check();
      record('SOCKET_CLOSED',{state:btn('runtimeState').textContent,detail:btn('runtimeDetail').textContent,
        count:root.getAllBlocks(false).length,active:runtimeRunning});
      height.setFieldValue('0.6','NUM');
      btn('projectSave').click();
      await until(()=>!runtimeProjectPending,5000,'save pending');
      if(await saved()!==0.6)throw Error('lost edit');
      root.clear();
      btn('projectOpen').click();
      await until(()=>!runtimeProjectPending && root.getAllBlocks(false).length===4,5000,'reopen pending');
      if(!root.getAllBlocks(false).some(b=>b.getFieldValue('NUM')===0.6))throw Error('reopen wrong');
      await Promise.all([resetSimulation(),runProgram(),stopSimulation()]);
      check();
      record('FILE_PRESERVED',{height:await saved(),run:!btn('submit').disabled,
        reset:!btn('resetSimulation').disabled,ready:backend.ready,queued:backend.robotWindow.pendingMsgs.length});
      return;""")
(src/'socket_loss.js').write_text(js)
s=(src/'run_grand_prix_route_pause_product_native.py').read_text()
s=s[:s.index("if __name__ == '__main__':")]
s=change(s,"FIXTURE = ROOT / 'tools/ci/fixtures/grand_prix_route_pause_browser.js'","FIXTURE = ROOT / 'tools/ci/socket_loss.js'")
s=change(s,"    original = (route / 'grand_prix_route_v2.html').read_text()", """    shutil.copy2(HTML.parent / 'fps_settings.js', route / 'fps_settings.js')
    original = (route / 'grand_prix_route_v2.html').read_text()""")
s=change(s,"lost_browser_pid = terminate_actual_robot_window()", """lost_browser_pid = int((OUT/'browser-main.pid').read_text())
                            os.kill(lost_browser_pid,0)""")
s=change(s,"    native_events = [e['value'] for e in items\n                     if e['stage'] in ('NATIVE_PAUSED', 'NATIVE_RESUMED')]", """    if any(stages.count(k)!=1 for k in ('FILE_BEFORE','SOCKET_CLOSED','FILE_PRESERVED')):
        raise RuntimeError('missing native browser document survival')
    native_events = [e['value'] for e in items
                     if e['stage'] in ('NATIVE_PAUSED', 'NATIVE_RESUMED')]""") if s.count("    native_events = [e['value'] for e in items\n                     if e['stage'] in ('NATIVE_PAUSED', 'NATIVE_RESUMED')]")==1 else s
s=change(s,"                verify_actual_window_loss(OUT/'webots.log',journal,compiled,", """                os.kill(lost_browser_pid,0)
                stages=[e['stage'] for e in events(journal)]
                if any(stages.count(k)!=1 for k in ('FILE_BEFORE','SOCKET_CLOSED','FILE_PRESERVED')):
                    raise RuntimeError('missing native browser document survival')
                verify_actual_window_loss(OUT/'webots.log',journal,compiled,""")
s=s.replace('NATIVE_LOST_REAL_CHROME_FAIL_CLOSED_PASS','CHROME_SURVIVED_SOCKET_LOSS').replace('gp-route-native-window-loss-e2e-r2025a-v1','experiment-socket-loss-v1').replace('real Chrome process terminated while native Webots flight PAUSED','Chrome WebSocket closed while native Webots flight PAUSED').replace("'chrome_sigkill_confirmed': True","'chrome_sigkill_confirmed': False").replace('GP_ROUTE_NATIVE_WINDOW_LOSS_FAIL_CLOSED_PASS','SOCKET_LOSS_CHROME_PRESERVED_WATCHDOG_LANDED')
(src/'socket_loss.py').write_text(s+"""
WINDOW_LOSS_MODE=True
OUT=ROOT/'ci-artifacts/socket-loss'
raise SystemExit(main())
""")
