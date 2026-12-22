import http.server,os,re,subprocess,threading,json,sys,pathlib,importlib.util,html
root=pathlib.Path(sys.argv[1]).resolve();art=pathlib.Path(sys.argv[2]).resolve();art.mkdir(parents=True,exist_ok=True)
os.chdir(root)
spec=importlib.util.spec_from_file_location('core_harness',root/'tools/ci/run_runtime_v2_core_harness.py')
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
HTML='''<!doctype html><meta charset="utf-8"><pre id="result">RUNNING</pre>
<iframe id="frame" src="/plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html" width="1280" height="720"></iframe>
<script>
(async()=>{const out=document.querySelector('#result'), frame=document.querySelector('#frame');
 const assert=(p,m)=>{if(!p)throw Error(m)};
 async function until(fn){for(let i=0;i<150;i++){if(fn())return;await new Promise(r=>setTimeout(r,50));}throw Error('bounded wait expired')}
 try {
  await until(()=>{const w=frame.contentWindow;return w&&w.workspace&&w.runtimeProfile&&w.robotWindow&&w.runtimeBackend&&w.runtimeBackend.robotWindow===w.robotWindow});
  const w=frame.contentWindow, backend=w.runtimeBackend, win=w.robotWindow, ws=w.workspace, profile=w.runtimeProfile;
  assert(win.transportClosed===false,'transport already closed before stimulus');
  const r=await fetch('/__reject_pending',{method:'POST'});assert(r.ok,'actual Upgrade not acquired');const mode=(await r.json()).mode;
  if(mode==='reject'){
   await until(()=>win.transportClosed===true&&w.runtimeBackend===null);
   assert(w.robotWindow===win&&w.workspace===ws&&w.runtimeProfile===profile,'unexpected document replacement');
   assert(frame.contentDocument.getElementById('runtimeState').textContent==='ERREUR','missing visible error');
   out.textContent='PASS real Upgrade refusal revoked previously constructed backend';
  }else{
   for(let i=0;i<40;i++){assert(w.robotWindow===win&&w.runtimeBackend===backend&&win.transportClosed===false,'backend revoked while Upgrade held');await new Promise(r=>setTimeout(r,50));}
   out.textContent='PASS held Upgrade preserved previously constructed backend';
  }
  out.dataset.status='PASS';
 }catch(e){out.textContent='FAIL '+e.message;out.dataset.status='FAIL';}
})();</script>'''
outcomes=[]
for mode in ('reject','hold'):
 seen=threading.Event();release=threading.Event();done=threading.Event();events=[]
 class H(http.server.SimpleHTTPRequestHandler):
  def log_message(self,*a):pass
  def do_GET(self):
   if self.path=='/__compact_transport_probe':
    body=HTML.encode();self.send_response(200);self.send_header('Content-Type','text/html');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
   if self.path=='/plugins/' and self.headers.get('Upgrade','').lower()=='websocket':
    events.append('UPGRADE_SEEN');seen.set()
    release.wait()
    if mode=='reject' and not done.is_set():
     events.append('HTTP_404');self.send_error(404)
    return
   super().do_GET()
  def do_POST(self):
   if self.path!='/__reject_pending' or not seen.wait(4):self.send_error(409);return
   events.append('POST_AFTER_CONSTRUCTION');body=json.dumps({'mode':mode}).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
   if mode=='reject':release.set()
 with http.server.ThreadingHTTPServer(('127.0.0.1',0),H) as server:
  threading.Thread(target=server.serve_forever,daemon=True).start()
  try:
   p=subprocess.Popen([h.browser_binary(),'--headless=new','--disable-gpu','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--virtual-time-budget=18000','--dump-dom',f'http://127.0.0.1:{server.server_address[1]}/__compact_transport_probe'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
   dom,err,forced=h.collect_browser_dom(p,60)
  finally:done.set();release.set();server.shutdown()
 m=re.search(r'<pre id="result"([^>]*)>([^<]*)</pre>',dom)
 marker=html.unescape(m.group(2)).strip() if m else None
 expected='PASS real Upgrade refusal revoked previously constructed backend' if mode=='reject' else 'PASS held Upgrade preserved previously constructed backend'
 ok=bool(m and 'data-status="PASS"' in m.group(1) and marker==expected and p.returncode==0 and not forced and events.count('UPGRADE_SEEN')==1 and events.count('POST_AFTER_CONSTRUCTION')==1 and events.count('HTTP_404')==(mode=='reject'))
 result={'mode':mode,'events':events,'exit':p.returncode,'forced':forced,'status':m.group(1) if m else 'missing','marker':marker,'pass':ok}
 outcomes.append(result)
 (art/(mode+'-dom.html')).write_text(dom)
 (art/(mode+'-stderr.log')).write_text(err)
 (art/'results.json').write_text(json.dumps(outcomes,indent=2))
 print(json.dumps(result),flush=True)
if not all(x['pass'] for x in outcomes):raise SystemExit('UNPROVEN constructed-then-revoked causal contrast')
