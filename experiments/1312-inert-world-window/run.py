import http.server, json, os, re, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
from urllib.parse import urlsplit
BASE=Path('/workspace')
SRC=BASE/'experiments/1312-inert-world-window/project'
ART=Path('/artifacts')
ART.mkdir(exist_ok=True)
def phase(name):
 print(name,flush=True)
 with (ART/'phase.log').open('a') as f:f.write(name+'\n')
phase('PYTHON_STARTED')
sys.path.insert(0,str(BASE/'tools/ci'))
from grand_prix_u_log_capture import NativeLogCapture, stop_groups, owned_process_group_state, require_no_terminal_crash
EVENTS=[]; CONNECTED=[]; LOCK=threading.Lock(); DONE=threading.Event()
PRIMARY=None
SEEDED_DOC=None
def valid_seed(d):
 try:
  if not (isinstance(d,dict) and d['id'] and d['workspaceId'] and d['blockId'] and d['version']=='13.2.1' and d['name']=='inert.wbb' and d['target'] is True and d['picks']==d['streams']==1 and d['releases']==d['denials']==0 and len(d['commits'])==1 and d['current']!=d['commits'][0]):return False
  for text,value in ((d['commits'][0],10),(d['current'],11)):
   w=json.loads(text)
   if w['format']!='webeeblocks-project' or w['version']!=1 or w['activity']!={'id':'inert-document-v1','semantics':'webeeblocks-ast-v1'}:return False
   blocks=w['workspace']['blocks']['blocks']
   if len(blocks)!=1 or blocks[0]['type']!='math_number' or blocks[0]['id']!=d['blockId'] or blocks[0]['fields']['NUM'] not in (value,str(value)):return False
  return True
 except (KeyError,TypeError,ValueError,IndexError):return False
def valid_final(d,seed):
 if not isinstance(d,dict) or not valid_seed(seed):return False
 expect=dict(seed,streams=2,denials=1,commits=[seed['commits'][0],seed['current']])
 return d==expect
class Handler(http.server.BaseHTTPRequestHandler):
 def allowed(self):
  origin=self.headers.get('Origin','')
  try:
   u=urlsplit(origin)
   return u.scheme=='http' and u.hostname in ('localhost','127.0.0.1') and not u.username and not u.password
  except ValueError:return False
 def respond_headers(self,n):
  self.send_response(n);self.send_header('Access-Control-Allow-Origin',self.headers['Origin']);self.send_header('Access-Control-Allow-Headers','Content-Type');self.send_header('Access-Control-Allow-Methods','POST, OPTIONS');self.send_header('Content-Type','application/json');self.end_headers()
 def do_OPTIONS(self):
  if not self.allowed():self.send_error(403);return
  self.respond_headers(204)
 def do_POST(self):
  global PRIMARY, SEEDED_DOC
  if self.path!='/event' or not self.allowed():self.send_error(403);return
  try:
   n=int(self.headers.get('Content-Length','0'));assert 0<n<8192
   e=json.loads(self.rfile.read(n));assert isinstance(e,dict) and isinstance(e.get('event'),str)
  except (ValueError,AssertionError):self.send_error(400);return
  action={}
  with LOCK:
   evt={k:e.get(k) for k in ('event','page','origin','tab','text','label','instance','message','bridge','document','destination')};EVENTS.append(evt)
   with (ART/'events-partial.jsonl').open('a') as f:f.write(json.dumps(evt)+'\n')
   if e['event']=='PAGE':
    if PRIMARY is None:PRIMARY=e.get('page')
    action={'primary':e.get('page')==PRIMARY}
   if e['event']=='DOC_SEEDED':
    if SEEDED_DOC is None and len(CONNECTED)==1 and e.get('page')==PRIMARY and e.get('instance')==CONNECTED[0]['instance'] and e.get('bridge')==CONNECTED[0]['bridge'] and valid_seed(e.get('document')):
     SEEDED_DOC=e['document']
    else:EVENTS.append({'event':'ERROR','message':'invalid inert document seed'})
   if e['event']=='CONNECTED':
    label=e.get('label');token=e.get('instance')
    if isinstance(token,str) and re.fullmatch('[0-9a-f]{32}',token) and token not in [x['instance'] for x in CONNECTED]:
     index=len(CONNECTED)
     bridge=e.get('bridge')
     if (index<3 and label==('H','B','A')[index] and e.get('page')==PRIMARY
         and isinstance(bridge,str) and bridge not in [x['bridge'] for x in CONNECTED]
         and (index==0 or (e.get('text')=='fictitious unsaved document' and SEEDED_DOC is not None and e.get('document')==SEEDED_DOC))):
      CONNECTED.append(evt)
      action={'seed':index==0,'next':index<2}
     else:EVENTS.append({'event':'UNEXPECTED_NATIVE_INSTANCE','label':label,'instance':token,'page':e.get('page'),'bridge':bridge,'text':e.get('text')})
   if e['event']=='DOC_SAVED':
    if len(CONNECTED)==3 and e.get('page')==PRIMARY and e.get('instance')==CONNECTED[-1]['instance'] and e.get('bridge')==CONNECTED[-1]['bridge'] and valid_final(e.get('document'),SEEDED_DOC):DONE.set()
    else:EVENTS.append({'event':'ERROR','message':'invalid final explicit document save'})
  self.respond_headers(200);self.wfile.write(json.dumps(action).encode())

def main():
 result={'preserveDocument':True,'contrast':'single-page-fresh-bridge','complete':False,'stdout_eof':False};proc=None;server=None;log=None
 with tempfile.TemporaryDirectory(prefix='inert-1312-') as tmp:
  project=Path(tmp)/'project';shutil.copytree(SRC,project);phase('PROJECT_COPIED')
  target=project/'plugins/robot_windows/blockly_v2/webots';target.parent.mkdir(parents=True)
  shutil.copytree(BASE/'plugins/robot_windows/blockly_v2/webots',target);phase('BRIDGE_COPIED')
  vendor=project/'plugins/robot_windows/blockly_v2/vendor'
  (vendor/'msg').mkdir(parents=True)
  for name in ('blockly_compressed.js','blocks_compressed.js','msg/fr.js'):
   shutil.copyfile(BASE/'plugins/robot_windows/blockly_v2/vendor'/name,vendor/name)
  files=project/'plugins/robot_windows/blockly/webeeblocks/project_files.js';files.parent.mkdir(parents=True)
  shutil.copyfile(BASE/'plugins/robot_windows/blockly/webeeblocks/project_files.js',files)
  phase('DOCUMENT_ASSETS_COPIED')
  wrapper=Path(tmp)/'browser.sh';shutil.copyfile(BASE/'tools/ci/webots_runtime_v2_browser.sh',wrapper);wrapper.chmod(0o755)
  config=Path.home()/'.config/Cyberbotics';config.mkdir(parents=True,exist_ok=True)
  (config/'Webots-R2025a.conf').write_text('[RobotWindow]\nbrowser='+str(wrapper)+'\nnewBrowserWindow=false\n')
  try:
   server=http.server.ThreadingHTTPServer(('127.0.0.1',8765),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
   phase('OBSERVER_LISTENING')
   env=dict(os.environ,WEBOTS_WEB_BROWSER=str(wrapper),WEBEEBLOCKS_CI_ARTIFACT_DIR=str(ART),LIBGL_ALWAYS_SOFTWARE='true',WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true')
   log=NativeLogCapture(ART/'webots.log');log.__enter__()
   proc=subprocess.Popen(['webots','--stdout','--stderr','--batch','--mode=realtime',str(project/'worlds/H.wbt')],cwd=project,stdout=log,stderr=subprocess.STDOUT,env=env,start_new_session=True)
   phase('WEBOTS_SPAWNED')
   deadline=time.monotonic()+80
   try:
    while time.monotonic()<deadline and proc.poll() is None:
     if DONE.wait(.2):break
   finally:
    result['complete']=DONE.is_set();result['before_stop']=proc.poll();phase('OBSERVATION_ENDED')
    try:stop_groups([proc],via_launcher=(proc.poll() is None))
    finally:result['exit']=proc.returncode;result['group']=owned_process_group_state(proc.pid)
  except Exception as e:result['error']=repr(e)
  finally:
   if log:
    try:log.__exit__(None,None,None);log.finish();result['stdout_eof']=True
    except Exception as e:result['log_error']=repr(e)
   if server:server.shutdown();server.server_close()
   (ART/'events.json').write_text(json.dumps(EVENTS,indent=2));(ART/'result.json').write_text(json.dumps(result,indent=2))
  logtext=(ART/'webots.log').read_text(errors='replace') if (ART/'webots.log').exists() else ''
  starts=re.findall(r'^INERT_START ([HAB]) ([0-9a-f]{32})\s*$',logtext,re.M)
  switches=re.findall(r'^INERT_SWITCH ([HAB]) ([0-9a-f]{32}) ([AB])\s*$',logtext,re.M)
  expected=[(x['label'],x['instance']) for x in CONNECTED]
  if (not result['complete'] or not result['stdout_eof'] or 'error' in result or len(expected)!=3 or starts!=expected or switches!=[(label,token,target) for (label,token),target in zip(expected[:2],('B','A'))] or result.get('exit')!=0 or result.get('group',{}).get('status')!='empty' or any(e['event'] in ('ERROR','UNEXPECTED_NATIVE_INSTANCE') for e in EVENTS)):
   print('UNPROVEN inert window cycle; consult raw traces');return 1
  require_no_terminal_crash(ART/'webots.log')
  if len({x['page'] for x in CONNECTED})!=1 or len({x['bridge'] for x in CONNECTED})!=3:
   print('UNPROVEN same page and fresh bridge');return 1
  opens={e['bridge'] for e in EVENTS if e['event']=='SOCKET_OPEN' and e['page']==PRIMARY}
  if not {x['bridge'] for x in CONNECTED}.issubset(opens):
   print('UNPROVEN socket opened for each fresh bridge');return 1
  launches=(ART/'browser-launch.log').read_text().splitlines()
  if sum(line.startswith('BROWSER_LAUNCHED') for line in launches)!=1 or any(e['event']=='SECONDARY_PAGE' for e in EVENTS) or sum(e['event']=='PAGE' for e in EVENTS)!=1:
   print('UNPROVEN one initial browser page; unexpected additional launch');return 1
  if any(e['event']=='PLANNED_RETIRE' and e['bridge'] not in {x['bridge'] for x in EVENTS if x['event']=='WIRE_CLOSED'} for e in EVENTS) or sum(e['event']=='PLANNED_RETIRE' for e in EVENTS)!=2:
   print('UNPROVEN explicit retirement reached wire closure');return 1
  if not valid_seed(SEEDED_DOC) or not any(e['event']=='DOC_SAVED' and valid_final(e['document'],SEEDED_DOC) for e in EVENTS):
   print('UNPROVEN inert document/target continuity or explicit final save');return 1
  observed=[]
  kinds={'SELECTION_CANCELLED','SELECTION_REFUSED','SELECTION_ACCEPTED','NEXT','PLANNED_RETIRE'}
  for e in EVENTS:
   if e['event'] in kinds:
    if e.get('page')!=PRIMARY or e.get('document')!=SEEDED_DOC:
     print('UNPROVEN same document during selector');return 1
    observed.append((e['event'],e.get('instance'),e.get('bridge'),e.get('destination')))
  required=[]
  for item,target in zip(CONNECTED[:2],('B','A')):
   i,b=item['instance'],item['bridge']
   required.extend((kind,i,b,value) for kind,value in [('SELECTION_CANCELLED',None),('SELECTION_REFUSED',''),('SELECTION_REFUSED','UNKNOWN'),('SELECTION_ACCEPTED',target),('NEXT',target),('PLANNED_RETIRE',target)])
  if observed!=required:
   print('UNPROVEN selection/cancel/order');return 1
  for i,item in enumerate(CONNECTED[:2]):
   positions=[n for n,e in enumerate(EVENTS) if e['event'] in kinds and e.get('bridge')==item['bridge']]
   closures=[n for n,e in enumerate(EVENTS) if e['event']=='WIRE_CLOSED' and e.get('bridge')==item['bridge']]
   if len(positions)!=6 or len(closures)!=1 or not (EVENTS.index(item)<min(positions)<=max(positions)<closures[0]<EVENTS.index(CONNECTED[i+1])):
    print('UNPROVEN selector between connected and wire retirement');return 1
  print('Observed inert H/B/A selector with real DOM button handlers, cancelled/invalid choices inert, one page and synthetic document/target continuity.');return 0
if __name__=='__main__':sys.exit(main())
