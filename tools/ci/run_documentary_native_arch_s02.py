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
    Attributes, XDriver, chrome_save_dialog_title, wait_chrome_window,
)

REPO = Path('/workspace')
CI = REPO / 'tools/ci'
OUT = REPO / 'ci-artifacts/documentary-native-arch-s02'
# The existing revocation helper deliberately accepts only this test path.
FILES = REPO / 'ci-artifacts/runtime-v2-project-files/classroom-context'
NEUTRAL = CI / 'fixtures/documentary_native_arch_s02.html'
TRANSPORT = REPO / 'plugins/robot_windows/blockly/webeeblocks/project_files.js'
PAGE = '/robot_windows/grand_prix_route_v2/documentary-neutral.html'
PRODUCT = TRANSPORT.parent
VENDOR = REPO/'plugins/robot_windows/blockly_v2/vendor'
ASSETS = {f'/product/{name}.js':PRODUCT/f'{name}.js' for name in
          ('crazyflie_v2','activity_profiles','activities','semantic_ast','activity_contract','project_files')}
ASSETS.update({f'/vendor/{name}':VENDOR/name for name in
               ('blockly_compressed.js','blocks_compressed.js','msg/fr.js')})


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def drive_picker(mode, stage):
    """Single native gesture; this process owns and closes its X11 connection."""
    driver = XDriver()
    driver.bind(driver.x, 'XCloseDisplay', C.c_int, C.c_void_p)
    try:
        require(stage in ('initial','reauthorize','cancel'),'invalid picker stage')
        target = FILES/('chrome-reload.wbb' if stage=='initial' else 'chrome-reauthorized.wbb')
        initial = FILES/'chrome-initial.wbb'
        require(not target.exists() and (stage!='initial' or not initial.exists()),'nonfresh target')
        probe_title='WebeeBlocks Native File Probe' if stage=='initial' else 'WebeeBlocks Reauthorize File Probe'
        deadline=time.monotonic()+30
        window, titles=wait_chrome_window(driver,
            lambda title:title.startswith(probe_title),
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
        if stage=='cancel':
            driver.focus(dialog)
            driver.key(0xff1b,True)
            driver.key(0xff1b,False)
            driver.x.XSync(driver.display,0)
        else:
            driver.accept_path(dialog,str(target))
        while time.monotonic()<deadline:
            if all(row[0]!=dialog for row in driver.mapped_titles()): break
            time.sleep(.05)
        else: raise RuntimeError('actual native Save dialog did not close')
        if stage=='cancel':
            require(not target.exists(),'cancellation created target')
            print('NATIVE_CANCEL_DIALOG_CLOSED',flush=True)
            return 0
        while time.monotonic()<deadline:
            try:
                data=target.read_bytes()
                json.loads(data)
            except (OSError,ValueError):
                time.sleep(.025)
                continue
            if stage=='initial': initial.write_bytes(data)
            print('NATIVE_FILE_OBSERVED',flush=True)
            return 0
        raise RuntimeError('actual native file not observed')
    finally:
        driver.x.XCloseDisplay(driver.display)
        print('X11_CONNECTION_CLOSED',flush=True)


def run_arm(arm):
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
            choices = {PAGE:(NEUTRAL,'text/html'), **{route:(path,'text/javascript') for route,path in ASSETS.items()}}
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
                    setup=subprocess.run([sys.executable,str(Path(__file__)),
                          '--drive-picker','pointer','initial'],capture_output=True,text=True,timeout=40)
                    (destination/'setup-driver.log').write_text(setup.stdout+setup.stderr)
                    require(setup.returncode==0 and 'X11_CONNECTION_CLOSED' in setup.stdout,
                            'initial pointer setup incomplete')
                    initial = wait('INITIAL_RESULT')
                    initial_click=wait('INITIAL_CLICK')
                    require(initial_click.get('pointerType')=='mouse' and
                            all(initial_click[k] for k in ('trusted','active','focus','buttonFocused')),
                            'setup pointer not attested')

                    restore = wait('REVOKE_READY')
                    require(initial['binding']==restore['binding'],'binding differs after reload')
                    old = FILES/'chrome-reload.wbb'
                    baseline=initial['bytes'].encode()
                    require(old.read_bytes()==baseline==restore['bytes'].encode(),'initial or restored bytes differ')
                    require((FILES/'chrome-initial.wbb').read_bytes()==baseline,'baseline copy differs')
                    result = subprocess.run(['/opt/webeeblocks-ci/node',str(CI/'revoke_chrome_file_grant.js'),
                                             str(profile),origin,str(old)],capture_output=True,text=True,timeout=25)
                    (destination/'revoke.log').write_text(result.stdout+result.stderr)
                    require(result.returncode==0,'native revocation failed')
                    revoked.set()
                    refusal = wait('REFUSED')
                    require(refusal['binding']==initial['binding'],'refusal changed binding')
                    require(refusal['permission'] in ('prompt','denied') and not refusal['active'] and
                            refusal['error']['name'] in ('SecurityError','NotAllowedError'),
                            'native permission refusal not established')
                    require(old.read_bytes()==baseline,'refused Save altered original')
                    wait('CANCEL_READY')
                    cancelled_driver=subprocess.run([sys.executable,str(Path(__file__)),
                          '--drive-picker','pointer','cancel'],capture_output=True,text=True,timeout=40)
                    (destination/'cancel-driver.log').write_text(cancelled_driver.stdout+cancelled_driver.stderr)
                    require(cancelled_driver.returncode==0 and
                            'NATIVE_CANCEL_DIALOG_CLOSED' in cancelled_driver.stdout and
                            'X11_CONNECTION_CLOSED' in cancelled_driver.stdout,'native cancellation incomplete')
                    cancelled=wait('CANCELLED')
                    new=FILES/'chrome-reauthorized.wbb'
                    require(old.read_bytes()==baseline and not new.exists(),'cancellation altered files')
                    require(cancelled['binding']==initial['binding'] and
                            cancelled['bytes']==restore['dirtyBytes'] and
                            cancelled['clean']==initial['bytes'] and cancelled['dirty'] and
                            cancelled['permission'] in ('prompt','denied') and
                            cancelled['error']['name']=='AbortError','manager cancellation mismatch')
                    wait('RECOVERY_READY')
                    recovered_driver=subprocess.run([sys.executable,str(Path(__file__)),
                          '--drive-picker','pointer','reauthorize'],capture_output=True,text=True,timeout=40)
                    (destination/'recovery-driver.log').write_text(recovered_driver.stdout+recovered_driver.stderr)
                    require(recovered_driver.returncode==0 and
                            'X11_CONNECTION_CLOSED' in recovered_driver.stdout,'native recovery incomplete')
                    done=wait('DONE')
                    for stage in ('INITIAL_CLICK','CANCEL_CLICK','RECOVERY_CLICK'):
                        click=wait(stage)
                        require(all(click[k] for k in ('trusted','active','focus','buttonFocused'))
                                and click['pointerType']=='mouse' and
                                all(click['beforeCall'][k] for k in ('trusted','active','focus')),
                                'native gesture not established')
                    require(old.read_bytes()==baseline and new.read_bytes()==restore['dirtyBytes'].encode()
                            and done['bytes']==restore['dirtyBytes'] and done['clean']==done['bytes']
                            and not done['dirty'] and done['permission']=='granted'
                            and done['binding']!=initial['binding'],'final external file or manager state differs')
                    return {'status':'OBSERVED_EXPECTED_CONTRAST','initial':initial,'refusal':refusal,
                            'cancelled':cancelled,'recovery':done}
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
        return {'arm':arm,'status':'INCOMPLETE_OR_REFUTED','error':str(error)}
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
                     CI/'webots_browser/inputs.json', *ASSETS.values())
    }
    (OUT/'provenance.json').write_text(json.dumps(provenance,indent=2))
    results=[run_arm('manager-cancel-recover')]
    (OUT/'result.json').write_text(json.dumps(results,indent=2))
    print(json.dumps(results,indent=2),flush=True)
    return 0 if all(r['status']=='OBSERVED_EXPECTED_CONTRAST' for r in results) else 1


if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--drive-picker':
        require(os.environ.get('GITHUB_ACTIONS')=='true' and Path.cwd()==REPO,'private runner only')
        raise SystemExit(drive_picker(sys.argv[2],sys.argv[3]))
    raise SystemExit(main())
