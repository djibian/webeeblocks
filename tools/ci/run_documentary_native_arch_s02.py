#!/usr/bin/env python3
"""ARCH-S02 one-use causal probe, never a Gate or integration oracle."""
from __future__ import annotations

import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from firefox_project_dialog_driver import (
    Attributes, XDriver, chrome_save_dialog_title, chrome_session_target, wait_chrome_window,
)

REPO = Path('/workspace')
CI = REPO / 'tools/ci'
OUT = REPO / 'ci-artifacts/documentary-native-arch-s02'
# The existing revocation helper deliberately accepts only this test path.
FILES = REPO / 'ci-artifacts/runtime-v2-project-files/classroom-context'
NEUTRAL = CI / 'fixtures/documentary_native_arch_s02.html'
TRANSPORT = REPO / 'plugins/robot_windows/blockly/webeeblocks/project_files.js'
PAGE = '/robot_windows/grand_prix_route_v2/documentary-neutral.html'
BASELINE = b'{"fixture":"ARCH-S02","revision":1}'
DIRTY = b'{"fixture":"ARCH-S02","revision":2}'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def cancel_picker():
    driver = XDriver()
    window, titles = wait_chrome_window(
        driver, lambda title: title.startswith('WebeeBlocks Reauthorize File Probe'),
        'prepared browser', time.monotonic()+12)
    driver.focus(window)
    driver.key(0xff0d, True)
    driver.key(0xff0d, False)
    driver.x.XSync(driver.display, 0)
    print('CHROME_CANCEL_TRUSTED_INPUT', titles, flush=True)
    window, titles = wait_chrome_window(
        driver, chrome_save_dialog_title, 'native Save dialog', time.monotonic()+20)
    driver.focus(window)
    driver.key(0xff1b, True)
    driver.key(0xff1b, False)
    driver.x.XSync(driver.display, 0)
    deadline = time.monotonic()+10
    while time.monotonic()<deadline:
        if all(record[0]!=window for record in driver.mapped_titles()):
            print('CHROME_CANCEL_NATIVE_DIALOG_CLOSED', titles, flush=True)
            return
        time.sleep(.05)
    raise RuntimeError('native Save dialog did not close on Escape')


def drive_first_picker(mode):
    """Single native gesture; this process owns and closes its X11 connection."""
    driver = XDriver()
    driver.bind(driver.x, 'XCloseDisplay', C.c_int, C.c_void_p)
    try:
        target = FILES/'chrome-reload.wbb'
        initial = FILES/'chrome-initial.wbb'
        require(not target.exists() and not initial.exists(), 'nonfresh target')
        deadline=time.monotonic()+30
        window, titles=wait_chrome_window(driver,
            lambda title:title.startswith('WebeeBlocks Native File Probe'),
            'prepared browser',time.monotonic()+12)
        before=driver.input_focus()
        driver.focus(window)
        require(driver.input_focus()==window,'X11 focus not established')
        if mode=='enter':
            driver.key(0xff0d,True)
            driver.key(0xff0d,False)
        elif mode=='pointer':
            # The neutral subject places its real button over the central
            # content region. Derive a screen point from the actual X11 window;
            # document reception must still attest a hit on that button.
            attrs=Attributes()
            require(driver.x.XGetWindowAttributes(driver.display,window,C.byref(attrs)),
                    'missing window geometry')
            require(attrs.width>300 and attrs.height>250,'unexpected browser size')
            x,y=C.c_int(),C.c_int()
            child=C.c_ulong()
            driver.bind(driver.x,'XTranslateCoordinates',C.c_int,C.c_void_p,
                        C.c_ulong,C.c_ulong,C.c_int,C.c_int,
                        C.POINTER(C.c_int),C.POINTER(C.c_int),C.POINTER(C.c_ulong))
            require(driver.x.XTranslateCoordinates(driver.display,window,attrs.root,
                    attrs.width//2,attrs.height//2,C.byref(x),C.byref(y),C.byref(child)),
                    'X11 coordinate translation failed')
            driver.bind(driver.xt,'XTestFakeMotionEvent',C.c_int,C.c_void_p,
                        C.c_int,C.c_int,C.c_int,C.c_ulong)
            driver.bind(driver.xt,'XTestFakeButtonEvent',C.c_int,C.c_void_p,
                        C.c_uint,C.c_int,C.c_ulong)
            require(driver.xt.XTestFakeMotionEvent(driver.display,-1,x.value,y.value,0),
                    'native pointer move failed')
            require(driver.xt.XTestFakeButtonEvent(driver.display,1,1,0),'native press failed')
            require(driver.xt.XTestFakeButtonEvent(driver.display,1,0,0),'native release failed')
            print('POINTER_SCREEN',x.value,y.value,flush=True)
        else:
            raise RuntimeError('invalid input mode')
        driver.x.XSync(driver.display,0)
        print('NATIVE_INPUT',json.dumps({'mode':mode,'window':window,'before':before,
              'after':driver.input_focus(),'titles':titles}),flush=True)
        dialog,titles=wait_chrome_window(driver,chrome_save_dialog_title,'native Save dialog',
                                       min(deadline,time.monotonic()+20))
        driver.accept_path(dialog,str(target))
        while time.monotonic()<deadline:
            if all(row[0]!=dialog for row in driver.mapped_titles()): break
            time.sleep(.05)
        else: raise RuntimeError('actual native Save dialog did not close')
        while time.monotonic()<deadline:
            try:
                data=target.read_bytes()
                json.loads(data)
            except (OSError,ValueError):
                time.sleep(.025)
                continue
            initial.write_bytes(data)
            print('NATIVE_FILE_OBSERVED',flush=True)
            return 0
        raise RuntimeError('actual native file not observed')
    finally:
        driver.x.XCloseDisplay(driver.display)
        print('X11_CONNECTION_CLOSED',flush=True)


def post_issue_read(profile, origin, destination):
    """Read only the private subject's memory after the one native attempt."""
    code=r"""
const fs=require('node:fs');
(async()=>{
  const [profile,origin]=process.argv.slice(1);
  const port=fs.readFileSync(profile+'/DevToolsActivePort','utf8').split('\n')[0];
  const response=await fetch('http://127.0.0.1:'+port+'/json/list');
  const pages=(await response.json()).filter(p=>p.type==='page' && p.url.startsWith(origin+'/robot_windows/grand_prix_route_v2/'));
  if(pages.length!==1) throw Error('ambiguous private subject');
  const ws=new WebSocket(pages[0].webSocketDebuggerUrl);
  const value=await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error('CDP timeout')),4000);
    ws.addEventListener('open',()=>ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{
      expression:'({reception:window.archS02Reception,focus:document.hasFocus(),active:navigator.userActivation.isActive,buttonFocused:document.activeElement?.id==="action",title:document.title})',
      returnByValue:true}})),{once:true});
    ws.addEventListener('message',e=>{const m=JSON.parse(e.data);if(m.id!==1)return;
      clearTimeout(timer);
      if(m.error || m.result.exceptionDetails)reject(Error(JSON.stringify(m)));
      else resolve(m.result.result.value);
    });
    ws.addEventListener('error',()=>{clearTimeout(timer);reject(Error('CDP connection error'));},{once:true});
  }).finally(()=>ws.close());
  console.log(JSON.stringify(value));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
    try:
        result=subprocess.run(['/opt/webeeblocks-ci/node','-e',code,str(profile),origin],
                              capture_output=True,text=True,timeout=8)
        (destination/'post-issue-cdp.log').write_text(result.stdout+result.stderr)
        if result.returncode==0: return json.loads(result.stdout)
        return {'unavailable':result.stderr}
    except Exception as error:
        return {'unavailable':str(error)}


def run_arm(arm, contrast=None):
    destination = OUT / arm
    destination.mkdir()
    FILES.mkdir(parents=True, exist_ok=False)
    records = []
    revoked = threading.Event()
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/revoked':
                self.send_response(200 if revoked.is_set() else 202)
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                return
            choices = {PAGE:(NEUTRAL,'text/html'), '/project_files.js':(TRANSPORT,'text/javascript')}
            route=self.path.split('?',1)[0]
            if route not in choices:
                self.send_error(404)
                return
            path, kind = choices[route]
            data = path.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if self.path != '/trace':
                self.send_error(404)
                return
            data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            with lock:
                records.append(data)
                with (destination/'trace.jsonl').open('a') as trace:
                    trace.write(json.dumps(data)+'\n')
            self.send_response(204)
            self.end_headers()

    def wait(stage, timeout=30):
        deadline = time.monotonic()+timeout
        while time.monotonic()<deadline:
            with lock:
                failure = next((event for event in records if event['stage']=='FAIL'),None)
                found = next((event for event in records if event['stage']==stage),None)
            if failure:
                raise RuntimeError(str(failure))
            if found:
                return found
            time.sleep(.025)
        raise RuntimeError('timed out waiting for '+stage)

    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin = f'http://localhost:{server.server_port}'
    try:
        with tempfile.TemporaryDirectory(prefix='wbb-context-native-') as tmp:
            profile = Path(tmp)/'chrome-profile'
            profile.mkdir()
            env = dict(os.environ, WEBEEBLOCKS_CI_CHROME_FILE_PICKER='1',
                       WEBEEBLOCKS_CI_CHROME_DEBUG_PROFILE=str(profile),
                       WEBEEBLOCKS_CI_ARTIFACT_DIR=str(destination))
            with (destination/'chrome.log').open('w') as log:
                subject=origin+PAGE+('?contrast='+contrast if contrast else '')
                browser = subprocess.Popen(['bash',str(CI/'webots_runtime_v2_browser.sh'),subject],
                                           env=env,stdout=log,stderr=subprocess.STDOUT,
                                           start_new_session=True)
                try:
                    wait('INITIAL_READY')
                    if contrast:
                        driver_result=subprocess.run([sys.executable,str(Path(__file__)),
                              '--drive-first',contrast],capture_output=True,text=True,timeout=40)
                        (destination/'native-driver.log').write_text(driver_result.stdout+driver_result.stderr)
                        try: wait('DONE',3)
                        except RuntimeError: pass
                        snapshot=post_issue_read(profile,origin,destination)
                        with lock:
                            observed=list(records)
                        done=next((r for r in observed if r['stage']=='DONE'),None)
                        click=next((r for r in observed if r['stage']=='INITIAL_CLICK'),None)
                        old=FILES/'chrome-reload.wbb'
                        received=snapshot.get('reception',[])
                        native_hit=any(r['type']=='click' and r['trusted'] and r['onButton']
                            and ((contrast=='enter' and r.get('detail')==0) or
                                 (contrast=='pointer' and r.get('pointerType')=='mouse'))
                            for r in received)
                        report={'arm':arm,'contrast':contrast,'driverExit':driver_result.returncode,
                                'driverClosed':'X11_CONNECTION_CLOSED' in driver_result.stdout,
                                'click':click,'done':done,'postIssue':snapshot,'filePresent':old.exists()}
                        if (driver_result.returncode==0 and report['driverClosed'] and native_hit and
                            click and all(click[k] for k in ('trusted','active','focus','buttonFocused'))
                            and done and done['outcome']=='saved' and done['permission']=='granted'
                            and old.read_bytes()==BASELINE and (FILES/'chrome-initial.wbb').read_bytes()==BASELINE):
                            report['status']='OBSERVED_EXPECTED_CONTRAST'
                        elif done and done['outcome']=='error' and native_hit and not old.exists():
                            report['status']='NATIVE_ERROR_OBSERVED'
                        elif 'reception' in snapshot and not received and not old.exists():
                            report['status']='NO_DOCUMENT_INPUT_OBSERVED'
                        else: report['status']='INCOMPLETE_OR_REFUTED'
                        return report
                    chrome_session_target(FILES,50)
                    initial = wait('INITIAL_RESULT')
                    restore = wait('REVOKE_READY')
                    require(initial['binding']==restore['binding'],'binding differs after reload')
                    old = FILES/'chrome-reload.wbb'
                    require(old.read_bytes()==BASELINE,'initial bytes differ')
                    require((FILES/'chrome-initial.wbb').read_bytes()==BASELINE,'baseline copy differs')
                    result = subprocess.run(['/opt/webeeblocks-ci/node',str(CI/'revoke_chrome_file_grant.js'),
                                             str(profile),origin,str(old)],capture_output=True,text=True,timeout=25)
                    (destination/'revoke.log').write_text(result.stdout+result.stderr)
                    require(result.returncode==0,'native revocation failed')
                    revoked.set()
                    refusal = wait('REFUSED')
                    require(refusal['binding']==initial['binding'],'refusal changed binding')
                    require(old.read_bytes()==BASELINE,'refused Save altered original')
                    wait('REAUTHORIZE_READY')
                    if arm == 'cancel':
                        cancel_picker()
                    else:
                        chrome_session_target(FILES,50,reauthorize=True)
                    done = wait('DONE')
                    for stage in ('INITIAL_CLICK','REAUTHORIZE_CLICK'):
                        click=wait(stage)
                        require(all(click[k] for k in ('trusted','active','focus','buttonFocused')),
                                'untrusted gesture: '+str(click))
                    require(old.read_bytes()==BASELINE,'reauthorization altered revoked original')
                    new = FILES/'chrome-reauthorized.wbb'
                    if arm=='cancel':
                        require(done['outcome']=='error' and done['error']['name']=='AbortError',
                                'no native AbortError: '+str(done))
                        require(done['binding']==initial['binding'] and not new.exists(),
                                'cancellation changed target')
                    else:
                        require(done['outcome']=='saved' and done['permission']=='granted'
                                and done['binding']!=initial['binding'] and new.read_bytes()==DIRTY,
                                'reauthorized result differs: '+str(done))
                    return {'arm':arm,'status':'OBSERVED_EXPECTED_CONTRAST','done':done}
                finally:
                    try:
                        os.killpg(browser.pid,signal.SIGTERM)
                        browser.wait(timeout=10)
                    except ProcessLookupError:
                        pass
                    except subprocess.TimeoutExpired:
                        os.killpg(browser.pid,signal.SIGKILL)
                        browser.wait(timeout=5)
    except Exception as error:
        return {'arm':arm,'contrast':contrast,'status':'INCOMPLETE_OR_REFUTED','error':str(error)}
    finally:
        server.shutdown()
        server.server_close()
        shutil.move(str(FILES),str(destination/'neutral-files'))


def main():
    require(os.environ.get('GITHUB_ACTIONS')=='true' and Path.cwd()==REPO,
            'only a disposable isolated runner is allowed')
    OUT.mkdir(parents=True,exist_ok=True)
    require(not FILES.exists(),'integrated witness files already exist; do not touch')
    provenance = {
        str(path.relative_to(REPO)):hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (TRANSPORT, NEUTRAL, Path(__file__), CI/'firefox_project_dialog_driver.py',
                     CI/'revoke_chrome_file_grant.js',CI/'webots_runtime_v2_browser.sh',
                     CI/'webots_browser/inputs.json')
    }
    (OUT/'provenance.json').write_text(json.dumps(provenance,indent=2))
    # One isolated driver process per profile; two kinds of real native input.
    # No retry, synthetic DOM click, CDP input or overridden permission.
    results=[run_arm(f'picker-{i+1}-{mode}',mode)
             for i,mode in enumerate(('enter','pointer','pointer','enter','enter','pointer'))]
    (OUT/'result.json').write_text(json.dumps(results,indent=2))
    print(json.dumps(results,indent=2),flush=True)
    return 0 if all(r['status']=='OBSERVED_EXPECTED_CONTRAST' for r in results) else 1


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--drive-first':
        require(os.environ.get('GITHUB_ACTIONS')=='true' and Path.cwd()==REPO,'private runner only')
        raise SystemExit(drive_first_picker(sys.argv[2]))
    raise SystemExit(main())
