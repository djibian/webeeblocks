#!/usr/bin/env python3
"""One-shot ARCH-S02/P1 research: native UI, no Webots or Gate."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json, os, re, signal, subprocess, tempfile, threading, time
from pathlib import Path

ROOT = Path('/workspace')
OUT = ROOT / 'ci-artifacts/arch-p1'
PLUGIN = ROOT / 'plugins'
PAGE = '/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html'
FIXTURE = ROOT / 'tools/ci/fixtures/documentary_p1_browser.js'
assert (PLUGIN / 'robot_windows/blockly_v2/vendor/VERSION').read_text().strip() == '13.2.1'
OUT.mkdir(parents=True, exist_ok=True)
records = []
lock = threading.Lock()
page = (PLUGIN / PAGE.lstrip('/')).read_text()
attrs = """ data-classroom-session="1234567890abcdef1234567890abcdef" data-classroom-contexts='[{"activity":0,"variant":1,"index":35,"course":"gp-free-flight-v1"}]'"""
page, n = re.subn(r'(<script src="setup\.js[^"]*")', r'\1'+attrs, page, count=1)
assert n == 1
page = page.replace('</body>', '<script src="/probe.js"></script>\n</body>', 1)
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(PLUGIN),**kwargs)
    def do_GET(self):
        path = self.path.split('?',1)[0]
        if path in (PAGE,'/probe.js'):
            data = page.encode() if path==PAGE else FIXTURE.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type','text/html' if path==PAGE else 'text/javascript')
            self.send_header('Cache-Control','no-store')
            self.end_headers(); self.wfile.write(data); return
        return super().do_GET()
    def do_POST(self):
        if self.path!='/trace':self.send_error(404);return
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        with lock:
            records.append(data)
            with (OUT/'trace.jsonl').open('a') as f:f.write(json.dumps(data,ensure_ascii=False)+'\n')
        print(json.dumps(data,ensure_ascii=False),flush=True)
        self.send_response(204);self.end_headers()
def get(stage):
    with lock:return next((r for r in records if r['stage']==stage),None)
def wait(stage,timeout):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if get('FAIL'):raise RuntimeError(str(get('FAIL')))
        value=get(stage)
        if value:return value
        time.sleep(.05)
    raise RuntimeError('timeout '+stage)
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
try:
    with tempfile.TemporaryDirectory(prefix='wbb-p1-') as tmp:
        tmp=Path(tmp);profile=tmp/'profile';profile.mkdir()
        env=dict(os.environ,WEBEEBLOCKS_CI_CHROME_FILE_PICKER='1',
                 WEBEEBLOCKS_CI_CHROME_DEBUG_PROFILE=str(profile),
                 WEBEEBLOCKS_CI_ARTIFACT_DIR=str(OUT))
        with (OUT/'chrome.log').open('w') as log:
            browser=subprocess.Popen(['bash',str(ROOT/'tools/ci/webots_runtime_v2_browser.sh'),
                f'http://localhost:{server.server_port}'+PAGE+'?name=neutral'],env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            try:
                wait('RELOAD_PREPARED',55)
                wait('A_INITIAL_RECOVERY',55)
                wait('C_FAILURE_RECOVERY',20)
                wait('DONE',10)
                a=get('A_INITIAL_RECOVERY');c=get('C_FAILURE_RECOVERY')
                if not a['status']['visible'] or not c['failed']['visible'] or not c['recovered']['visible']:
                    raise RuntimeError('status not visible')
                if not a['expectedWarning'] or not c['warningCleared']:
                    raise RuntimeError('status projection refuted')
                print('A/C targeted native contrast successful; not integration PASS',flush=True)
            finally:
                try:os.killpg(browser.pid,signal.SIGTERM)
                except ProcessLookupError:pass
                try:browser.wait(timeout=8)
                except subprocess.TimeoutExpired:os.killpg(browser.pid,signal.SIGKILL);browser.wait(timeout=4)
finally:server.shutdown();server.server_close()
