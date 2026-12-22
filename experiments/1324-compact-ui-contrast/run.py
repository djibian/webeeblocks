import html, http.server, importlib.util, json, os, pathlib, re, socketserver, subprocess, sys, threading
root=pathlib.Path(sys.argv[1]).resolve();art=pathlib.Path(sys.argv[2]).resolve()
art.mkdir(parents=True,exist_ok=True)
os.chdir(root)
spec=importlib.util.spec_from_file_location('core_harness',root/'tools/ci/run_runtime_v2_core_harness.py')
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
expected='PASS compact instructions and punctual observations on two browser viewport sizes'
print('SUBJECT',subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),flush=True)
print('BROWSER',subprocess.check_output([h.browser_binary(),'--version'],text=True).strip(),flush=True)
outcomes=[]
for mode in ('refuse','hold'):
 seen=[]
 class Refuse(h.QuietHandler):
  def send_response(self,code,message=None):
   if self.path=='/plugins/' and self.headers.get('Upgrade','').lower()=='websocket':
    seen.append({'upgrade_response':code})
   return super().send_response(code,message)
 class Hold(h.StepNavigationHandler):
  def do_GET(self):
   if self.path=='/plugins/' and self.headers.get('Upgrade','').lower()=='websocket':
    seen.append({'upgrade_held':True})
   return super().do_GET()
 handler=Hold if mode=='hold' else Refuse
 cls=http.server.ThreadingHTTPServer if mode=='hold' else socketserver.TCPServer
 with cls(('127.0.0.1',0),handler) as server:
  if mode=='hold':server.smoke_done=threading.Event()
  threading.Thread(target=server.serve_forever,daemon=True).start()
  url=f'http://127.0.0.1:{server.server_address[1]}/tools/ci/blockly_compact_ui_harness.html'
  try:
   proc=subprocess.Popen([h.browser_binary(),'--headless=new','--disable-gpu','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--virtual-time-budget=45000','--dump-dom',url],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
   dom,err,forced=h.collect_browser_dom(proc,60)
  finally:
   if mode=='hold':server.smoke_done.set()
   server.shutdown()
  m=re.search(r'<pre id="result"([^>]*)>([^<]*)</pre>',dom)
  marker=html.unescape(m.group(2)).strip() if m else None
  ok=bool(m and 'data-status="PASS"' in m.group(1) and marker==expected and (proc.returncode==0 or forced))
  outcome={'mode':mode,'upgrade_events':seen,'exit':proc.returncode,'forced':forced,'status':m.group(1) if m else 'missing','marker':marker,'pass':ok}
  outcomes.append(outcome)
  (art/(mode+'-dom.html')).write_text(dom)
  (art/(mode+'-stderr.log')).write_text(err)
  print(json.dumps(outcome),flush=True)
  (art/'results.json').write_text(json.dumps(outcomes,indent=2))
if not outcomes[1]['pass'] or not outcomes[1]['upgrade_events']:
 raise SystemExit('UNPROVEN held-upgrade positive contrast')
