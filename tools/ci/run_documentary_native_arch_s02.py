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
    XDriver, chrome_save_dialog_title, wait_chrome_window,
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


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def drive_picker(mode):
    """One native key press/release, one isolated X11 connection."""
    driver=XDriver()
    driver.bind(driver.x,'XCloseDisplay',C.c_int,C.c_void_p)
    try:
        require(mode in ('enter','space-fast','space-hold'),'unsupported mode')
        target=FILES/'chrome-reload.wbb'
        initial=FILES/'chrome-initial.wbb'
        require(not target.exists() and not initial.exists(),'nonfresh target')
        deadline=time.monotonic()+30
        window,titles=wait_chrome_window(driver,
            lambda title:title.startswith('WebeeBlocks Native File Probe'),
            'prepared browser',time.monotonic()+12)
        before=driver.input_focus()
        driver.focus(window)
        require(driver.input_focus()==window,'X11 focus not established')
        keysym=0xff0d if mode=='enter' else 0x20
        driver.key(keysym,True)
        if mode=='space-hold':
            # Real key held briefly (below repeat delay), not a page timer,
            # extra gesture, programmatic click or permission override.
            driver.x.XSync(driver.display,0)
            time.sleep(.15)
        driver.key(keysym,False)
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


def summarize_browser_ipc(ipc):
    """Match Chromium 159 generator's stable hash, not a guessed event name."""
    signatures = {
        'activation': ('blink.mojom.LocalFrameHost',
                       'blink::mojom::LocalFrameHost::UpdateUserActivationState'),
        'picker': ('blink.mojom.FileSystemAccessManager',
                   'blink::mojom::FileSystemAccessManager::ChooseEntries')
    }
    hashes = {kind: (interface, int(hashlib.sha256(method.encode()).hexdigest()[:8],16))
              for kind,(interface,method) in signatures.items()}
    browser = sorted({e['pid'] for e in ipc['events'] if e.get('name')=='process_name'
                      and e.get('args',{}).get('name')=='Browser'})
    received = {kind: [] for kind in hashes}
    for e in sorted(ipc['events'], key=lambda e:e.get('ts',0)):
        if e.get('name')!='Receive mojo message' or e.get('pid') not in browser:
            continue
        info=e.get('args',{}).get('chrome_mojo_event_info',{})
        for kind,(interface,code) in hashes.items():
            if info.get('mojo_interface_tag')==interface and info.get('ipc_hash')==code:
                received[kind].append({k:e[k] for k in ('pid','tid','ts','dur') if k in e})
    first=received['picker'][0]['ts'] if received['picker'] else None
    before=[e for e in received['activation'] if first is not None and e['ts']<first]
    return {'browserPids':browser,'received':received,
            'traceComplete':len(browser)==1 and not ipc['truncated'] and not ipc['dataLossOccurred'],
            'activationBeforePicker':len(before),
            'lastActivationToPickerUs':first-before[-1]['ts'] if before else None,
            # Method receipt does not establish activation payload, frame or authorization.
            'payloadObserved':False}


def run_arm(arm, contrast):
    destination = OUT / arm
    destination.mkdir()
    FILES.mkdir(parents=True, exist_ok=False)
    records = []
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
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
                subject=origin+PAGE
                browser = subprocess.Popen(['bash',str(CI/'webots_runtime_v2_browser.sh'),subject],
                                           env=env,stdout=log,stderr=subprocess.STDOUT,
                                           start_new_session=True)
                try:
                    wait('INITIAL_READY')
                    # Start passive browser-level tracing before the sole native gesture.
                    # Never touch browser activation or authorization with CDP.
                    with (destination/'ipc-driver.log').open('w') as trace_log:
                        trace = subprocess.Popen(['/opt/webeeblocks-ci/node',
                            str(CI/'trace_documentary_activation_ipc.js'),str(profile),str(destination)],
                            stdin=subprocess.PIPE,stdout=trace_log,stderr=subprocess.STDOUT)
                        try:
                            deadline=time.monotonic()+15
                            while not (destination/'ipc-trace-ready').exists():
                                require(trace.poll() is None and time.monotonic()<deadline,'trace start failed')
                                time.sleep(.025)
                            driver_result=subprocess.run([sys.executable,str(Path(__file__)),
                                  '--drive-picker',contrast],capture_output=True,text=True,timeout=40)
                            (destination/'native-driver.log').write_text(driver_result.stdout+driver_result.stderr)
                            try: wait('DONE',3)
                            except RuntimeError: pass
                        finally:
                            if trace.poll() is None:
                                trace.stdin.write(b'stop\n')
                                trace.stdin.flush()
                                try: trace.wait(timeout=30)
                                except subprocess.TimeoutExpired:
                                    trace.kill()
                                    trace.wait(timeout=5)
                        require(trace.returncode==0 and (destination/'activation-ipc.json').is_file(),
                                'trace unavailable; do not conclude on IPC')
                    ipc=json.loads((destination/'activation-ipc.json').read_text())
                    snapshot=post_issue_read(profile,origin,destination)
                    with lock:
                        observed=list(records)
                    done=next((r for r in observed if r['stage']=='DONE'),None)
                    click=next((r for r in observed if r['stage']=='INITIAL_CLICK'),None)
                    file=FILES/'chrome-reload.wbb'
                    received=snapshot.get('reception',[])
                    expected_key='Enter' if contrast=='enter' else ' '
                    downs=[r for r in received if r['type']=='keydown' and r['trusted']
                           and r['onButton'] and r.get('key')==expected_key]
                    ups=[r for r in received if r['type']=='keyup' and r['trusted']
                         and r.get('key')==expected_key]
                    clicks=[r for r in received if r['type']=='click' and r['trusted']
                            and r['onButton'] and r.get('detail')==0]
                    # Prove the intended phase, not merely a trusted click.
                    phase_ok=(len(downs)==len(ups)==len(clicks)==1 and
                              (received.index(downs[0])<received.index(clicks[0])<received.index(ups[0]) if contrast=='enter'
                               else received.index(downs[0])<received.index(ups[0])<received.index(clicks[0])))
                    elapsed=clicks[0]['at']-downs[0]['at'] if len(downs)==len(clicks)==1 else None
                    if contrast=='space-hold':
                        phase_ok=phase_ok and elapsed is not None and 100<=elapsed<=1000
                    elif contrast=='space-fast':
                        phase_ok=phase_ok and elapsed is not None and 0<=elapsed<100
                    report={'arm':arm,'contrast':contrast,'driverExit':driver_result.returncode,
                            'driverClosed':'X11_CONNECTION_CLOSED' in driver_result.stdout,
                            'click':click,'done':done,'postIssue':snapshot,'filePresent':file.exists(),
                            'phaseObserved':phase_ok,'downToClickMs':elapsed,
                            'traceSummary':{k:v for k,v in ipc.items() if k!='events'},
                            'browserIpc':summarize_browser_ipc(ipc)}
                    valid=(report['driverClosed'] and phase_ok and click and
                           all(click[k] for k in ('trusted','active','focus','buttonFocused')) and
                           all((click.get('beforeCall') or {}).get(k) for k in ('trusted','active','focus')) and
                           click.get('issuePhase')=='next-animation-frame' and
                           isinstance(click.get('issuedAfterMs'),(int,float)) and
                           0<=click['issuedAfterMs']<=1000)
                    if (valid and driver_result.returncode==0 and done and
                        done['outcome']=='saved' and done['permission']=='granted' and
                        file.read_bytes()==BASELINE and (FILES/'chrome-initial.wbb').read_bytes()==BASELINE):
                        report['status']='OBSERVED_EXPECTED_CONTRAST'
                    elif valid and done and done['outcome']=='error' and not file.exists():
                        report['status']='NATIVE_ERROR_OBSERVED'
                    elif 'reception' in snapshot and not received and not file.exists():
                        report['status']='NO_DOCUMENT_INPUT_OBSERVED'
                    else: report['status']='INCOMPLETE_OR_REFUTED'
                    return report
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
                     CI/'webots_browser/inputs.json', CI/'trace_documentary_activation_ipc.js')
    }
    (OUT/'provenance.json').write_text(json.dumps(provenance,indent=2))
    # Test the next rendering callback against the archived immediate RED.
    # No new immediate controls, no retry; stop on first refutation/incomplete.
    results=[]
    for i in range(6):
        result=run_arm(f'frame-{i+1}-enter','enter')
        results.append(result)
        (OUT/'result.json').write_text(json.dumps(results,indent=2))
        observation=result.get('browserIpc',{})
        if (result['status']!='OBSERVED_EXPECTED_CONTRAST' or
            not observation.get('traceComplete') or not observation.get('received',{}).get('picker') or
            not observation.get('received',{}).get('activation') or
            not observation.get('activationBeforePicker')):
            break
    (OUT/'result.json').write_text(json.dumps(results,indent=2))
    print(json.dumps(results,indent=2),flush=True)
    return 0 if all(r['status']=='OBSERVED_EXPECTED_CONTRAST' and
                    not r.get('traceSummary',{}).get('dataLossOccurred',True) and
                    not r.get('traceSummary',{}).get('truncated',True) and
                    r.get('browserIpc',{}).get('traceComplete') and
                    r.get('browserIpc',{}).get('received',{}).get('activation') and
                    r.get('browserIpc',{}).get('received',{}).get('picker') and
                    r.get('browserIpc',{}).get('activationBeforePicker')
                    for r in results) else 1


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--drive-picker':
        require(os.environ.get('GITHUB_ACTIONS')=='true' and Path.cwd()==REPO,'private runner only')
        raise SystemExit(drive_picker(sys.argv[2]))
    raise SystemExit(main())
