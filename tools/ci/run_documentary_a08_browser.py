#!/usr/bin/env python3
"""One-use A08/A17 causal contrast. No Webots, Gate or permission injection."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import hashlib, json, os, re, signal, subprocess, tempfile, threading, time
from pathlib import Path

ROOT = Path('/workspace')
OUT = ROOT / 'ci-artifacts/arch-a08'
PLUGIN = ROOT / 'plugins'
PAGE = '/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html'
UI = '/robot_windows/blockly_v2/project_ui.js'
FIXTURE = ROOT / 'tools/ci/fixtures/documentary_a08_browser.js'
assert (PLUGIN / 'robot_windows/blockly_v2/vendor/VERSION').read_text().strip() == '13.2.1'
OUT.mkdir(parents=True, exist_ok=True)
original = (PLUGIN / UI.lstrip('/')).read_bytes()
before = b"      var previous=JSON.parse(window.sessionStorage.getItem(classroom.storageKey+'-draft')||'null');\n      if(!classroom.identity && !manager.hasCurrentTarget() && draft.name) {"
after = b"      if(!classroom.identity && !manager.hasCurrentTarget() && draft.name) {\n        var previous=JSON.parse(window.sessionStorage.getItem(classroom.storageKey+'-draft')||'null');"
assert original.count(before) == 1
assert hashlib.sha1(b'blob '+str(len(original)).encode()+b'\0'+original).hexdigest() == '3de041ecddac804d5c1a8473bd5fea3b613362ad'
variant = original.replace(before, after, 1)
page = (PLUGIN / PAGE.lstrip('/')).read_text()
attrs = """ data-classroom-session="1234567890abcdef1234567890abcdef" data-classroom-contexts='[{"activity":0,"variant":1,"index":35,"course":"gp-free-flight-v1"}]'"""
page, n = re.subn(r'(<script src="setup\.js[^"]*")', r'\1'+attrs, page, count=1)
assert n == 1
assert page.count('</body>') == 1

def run(arm, source):
    out = OUT / arm
    out.mkdir(exist_ok=True)
    (out / 'subject.js').write_bytes(source)
    (out / 'sha256.txt').write_text(hashlib.sha256(source).hexdigest()+'\n')
    injected = f'<script>window.archArm="{arm}";</script><script src="/probe.js"></script>'
    subject = page.replace('</body>', injected+'\n</body>', 1).encode()
    records = []
    lock = threading.Lock()
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(PLUGIN),**kwargs)
        def do_GET(self):
            path = self.path.split('?',1)[0]
            contents = {PAGE: (subject, 'text/html'), UI: (source, 'text/javascript'),
                        '/stage.html': (('<!doctype html><meta charset="utf-8">'+injected).encode(),'text/html'),
                        '/probe.js': (FIXTURE.read_bytes(),'text/javascript')}
            if path not in contents:return super().do_GET()
            data, kind = contents[path]
            self.send_response(200)
            self.send_header('Content-Type',kind)
            self.send_header('Cache-Control','no-store')
            self.end_headers(); self.wfile.write(data)
        def do_POST(self):
            if self.path!='/trace':self.send_error(404);return
            data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            assert data['arm']==arm
            with lock:
                records.append(data)
                with (out/'trace.jsonl').open('a') as f:f.write(json.dumps(data,ensure_ascii=False)+'\n')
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
        raise RuntimeError(arm+' timeout '+stage)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(prefix='wbb-a08-') as tmp:
            profile=Path(tmp)/'profile';profile.mkdir()
            env=dict(os.environ,WEBEEBLOCKS_CI_CHROME_FILE_PICKER='1',
                     WEBEEBLOCKS_CI_CHROME_DEBUG_PROFILE=str(profile),
                     WEBEEBLOCKS_CI_ARTIFACT_DIR=str(out))
            with (out/'chrome.log').open('w') as log:
                browser=subprocess.Popen(['bash',str(ROOT/'tools/ci/webots_runtime_v2_browser.sh'),
                    f'http://localhost:{server.server_port}'+PAGE+'?name=neutral'],env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                try:
                    wait('NORMAL',65)
                    wait('MALFORMED_PREVIOUS',20)
                    wait('PROVENANCE',65)
                    wait('INVALID_INITIAL',65)
                    wait('DONE',10)
                finally:
                    try:os.killpg(browser.pid,signal.SIGTERM)
                    except ProcessLookupError:pass
                    try:browser.wait(timeout=8)
                    except subprocess.TimeoutExpired:os.killpg(browser.pid,signal.SIGKILL);browser.wait(timeout=4)
    finally:server.shutdown();server.server_close()
    return {stage:get(stage) for stage in ('NORMAL','MALFORMED_PREVIOUS','PROVENANCE','INVALID_INITIAL')}

results = {arm:run(arm, source) for arm,source in (('baseline',original),('variant',variant))}
assert results['baseline']['NORMAL']['liveNumber'] == results['variant']['NORMAL']['liveNumber']
assert results['baseline']['PROVENANCE']['provenance'] == results['variant']['PROVENANCE']['provenance']
(OUT/'contrast.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
print('A08/A17 isolated contrast successful; not integration or P0 PASS',flush=True)
