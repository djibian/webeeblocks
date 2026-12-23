#!/usr/bin/env python3
"""Real Firefox contrast for a stale neutral document chooser, no native simulation."""
import hashlib,json,re,shutil,subprocess,tempfile,threading,time,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path.cwd()
ART=ROOT/'ci-artifacts/1312-modal-stale-availability'
UI='plugins/robot_windows/blockly_v2/project_ui.js'
BASE='6dd8bcf970a38c53abbeaa1fcba5618d6c692dcd'
CANDIDATE='7caca9870ecaaf3863a463a94e3a97ad97e62ee3'
PINS={'base':'e09645987a7219d96b73b8c454d9d5d05e9e2795','candidate':'bcb4e5b59b2c7df485dc4dde24b20fb843e0ec5c'}

def fixture(version):
    data=subprocess.check_output(['git','show',(BASE if version=='base' else CANDIDATE)+':'+UI])
    assert hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==PINS[version]
    source=data.decode()
    def exact(pattern):
        found=re.findall(pattern,source,re.M|re.S)
        assert len(found)==1,pattern
        return found[0]
    locked=exact(r'^  function documentRuntimeLocked\(\) \{.*?(?=^  function projectDependencies\()')
    op=exact(r'^  async function operation\(name, action\) \{.*?(?=^  function applyProfile\()')
    chooser=exact(r'^  function progressionProfiles\(\) \{.*?(?=^  function bindProjectButtons\()')
    bind=exact(r"^    var activityButton = document.getElementById\('projectActivity'\);.*?(?=^    // `manager.openTemplate\()")
    closure=exact(r"directRobotWindow.addCloseListener\(function\(\) \{\n(        supported = false;\n        document.body.dataset.projectFileMode = 'unavailable';\n        fileState\('Session interrompue\. Accès aux fichiers indisponible\.', true\);\n        renderButtons\(\);)\n      \}\);")
    pre="""<!doctype html><meta charset="utf-8"><title>Neutral document chooser</title>
<button type="button" id="projectActivity">Démarrer une activité</button>
<p id="projectFileState"></p><textarea id="doc">Document neutre : 7</textarea><script>
let supported=true,runtimeLocked=false,runtimeRunning=false,runtimeOutcomePending=false,runtimeProjectPending=false;
let target='ancien.wbb',calls=0,changed=0,writes=0,diagnostics=[];
const runtimeProfile={world:'Neutral'};
const profile={id:'progression-neutral',world:'Neutral',brief:{title:'Document exemple'}};
const WebeeBlocksActivities={DOCUMENT:{activities:[profile]}};
const WebeeBlocksProjectFiles={createStarterText(){return 'Nouveau document';}};
const manager={async openTemplateText(name,text){calls++;document.getElementById('doc').value=text;target=null;return {name};}};
function updateRuntimeActions(){}
function renderButtons(){document.getElementById('projectActivity').disabled=runtimeProjectPending||!supported||documentRuntimeLocked();}
function fileState(text,failed){const el=document.getElementById('projectFileState');el.textContent=text;el.dataset.error=String(failed);}
function diagnostic(name,e){diagnostics.push(name+':'+e);}
function isCancellation(e){return e&&e.name==='AbortError';}
function markProjectChanged(){changed++;}
window.snapshot=()=>({supported,locked:documentRuntimeLocked(),pending:runtimeProjectPending,modal:!!document.getElementById('activityChooser'),active:document.activeElement?.id||document.activeElement?.tagName,disabled:document.getElementById('projectActivity').disabled,text:document.getElementById('doc').value,target,calls,changed,writes,status:document.getElementById('projectFileState').textContent,diagnostics:[...diagnostics]});
window.loss=()=>{"""
    rest="""};
window.lock=()=>{runtimeOutcomePending=true;renderButtons();};
"""
    return (pre+closure+rest+locked+op+chooser+bind+"\nrenderButtons();</script>").encode()
from urllib.error import HTTPError
import socket
def retry(fn,seconds=15):
    until=time.monotonic()+seconds
    last=None
    while time.monotonic()<until:
        try:
            value=fn()
            if value:return value
        except Exception as e:last=e
        time.sleep(.15)
    raise RuntimeError(f'precondition timeout: {last!r}')

class Driver:
    def __init__(self,url):self.url=url;self.sid=None
    def request(self,method,path,body=None,timeout=12):
        data=json.dumps(body).encode() if body is not None else None
        req=urllib.request.Request(self.url+path,data=data,method=method,headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=timeout) as response:return json.load(response)['value']
        except HTTPError as e:raise RuntimeError(f'{path}: {e.read().decode()}') from e
    def start(self,firefox,downloads):
        r=self.request('POST','/session',{'capabilities':{'alwaysMatch':{'browserName':'firefox','moz:firefoxOptions':{'binary':firefox,'args':['-headless'],'prefs':{
            'browser.download.folderList':2,'browser.download.dir':str(downloads),'browser.download.useDownloadDir':True,
            'browser.helperApps.neverAsk.saveToDisk':'application/octet-stream',
            'browser.download.alwaysOpenPanel':False,'browser.download.manager.showWhenStarting':False,
            'browser.download.start_downloads_in_tmp_dir':False}}}}},timeout=60)
        self.sid=r['sessionId'];return r['capabilities']
    def cmd(self,method,path,body=None):return self.request(method,'/session/'+self.sid+path,body)
    def js(self,code):return self.cmd('POST','/execute/sync',{'script':code,'args':[]})
    def click(self,selector):
        result=self.cmd('POST','/element',{'using':'css selector','value':selector})
        self.cmd('POST','/element/'+result['element-6066-11e4-a52e-4f735466cecf']+'/click',{})
    def close(self):
        if self.sid:self.cmd('DELETE','')


def main():
    ART.mkdir(parents=True,exist_ok=False)
    result={'status':'UNPROVEN','sources':PINS,'cases':{}}
    server=driver=proc=None
    try:
        firefox=shutil.which('firefox');gecko=shutil.which('geckodriver');assert firefox and gecko
        content={v:fixture(v) for v in ('base','candidate')}
        for v,data in content.items():(ART/(v+'.html')).write_bytes(data)
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data=content.get(self.path.removeprefix('/'))
                if data is None:self.send_error(404);return
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            def log_message(self,*args):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{server.server_port}'
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        with (ART/'gecko.log').open('wb') as log:
            proc=subprocess.Popen([gecko,'--host','127.0.0.1','--port',str(port)],stdout=log,stderr=subprocess.STDOUT)
            driver=Driver(f'http://127.0.0.1:{port}')
            retry(lambda:driver.request('GET','/status').get('ready'))
            cap=driver.start(firefox,ART)
            result['browser_version']=cap.get('browserVersion')
            for version in ('base','candidate'):
                for mode in ('nominal','cancel','loss','lock'):
                    case={};result['cases'][version+'-'+mode]=case
                    driver.cmd('POST','/url',{'url':url+'/'+version})
                    retry(lambda:driver.js("return typeof snapshot==='function'&&document.readyState==='complete';"))
                    before=driver.js('return snapshot();');case['before']=before
                    assert not before['disabled'] and not before['modal'] and before['text']=='Document neutre : 7' and before['target']=='ancien.wbb'
                    driver.click('#projectActivity')
                    during=driver.js('return snapshot();');case['during']=during
                    assert during['modal'] and during['pending'] and during['disabled']
                    if mode=='loss':driver.js('loss();')
                    if mode=='lock':driver.js('lock();')
                    if mode=='cancel':driver.click('#activityChooser > button')
                    else:driver.click('#activityChooser ul li button')
                    retry(lambda:driver.js('return !snapshot().pending&&!snapshot().modal;'))
                    final=driver.js('return snapshot();');case['final']=final
                    assert not final['diagnostics'] and final['writes']==0
                    replaced=mode=='nominal' or (version=='base' and mode in ('loss','lock'))
                    assert final['calls']==int(replaced) and final['changed']==int(replaced)
                    assert final['text']==('Nouveau document' if replaced else before['text'])
                    assert final['target']==(None if replaced else before['target'])
                    assert final['disabled']==(mode in ('loss','lock'))
                    if mode=='loss':
                        assert final['status'].startswith('Activité : ' if replaced else 'Session interrompue.')
                    case['status']='REFUTED' if version=='base' and mode in ('loss','lock') else 'PASS'
            assert len(result['cases'])==8
            result['status']='PASS'
    except Exception as e:
        result['error']=repr(e);result['traceback']=__import__('traceback').format_exc()
    finally:
        if driver:
            try:driver.close()
            except Exception as e:result['cleanup_error']=repr(e)
        if proc:
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=10)
        if server:server.shutdown();server.server_close()
        (ART/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return int(result['status']!='PASS' or 'cleanup_error' in result)
if __name__=='__main__':raise SystemExit(main())
