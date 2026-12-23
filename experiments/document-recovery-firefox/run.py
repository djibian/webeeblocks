#!/usr/bin/env python3
"""Real browser exercise of exact exceptional document dialog only."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request

ROOT=Path.cwd()
ART=ROOT/'ci-artifacts/document-recovery-firefox'
EXPECTED='{\n  "document": "neutre",\n  "texte": "École : élève — déjà prêt",\n  "nombre": 7\n}\n'
UI='plugins/robot_windows/blockly_v2/project_ui.js'
LAYOUT='plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html'
PIN={UI:'e09645987a7219d96b73b8c454d9d5d05e9e2795',
     LAYOUT:'623691c63e02073de8d35c699972a1a9bfc2047a'}
BASE='80f8d3455b250cb5ced2bf8816dff4851cd20f99'
BASE_PIN={UI:'789a3074179b41d144355246874b0a9e38fd154a', LAYOUT:'4e41853905d8df0861e456904d2e0888a5f4482c'}

def source(path,base=False):
    data=subprocess.check_output(['git','show',BASE+':'+path]) if base else (ROOT/path).read_bytes()
    assert hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==(BASE_PIN if base else PIN)[path],path
    return data.decode('utf-8')

def fixture(base=False):
    ui=re.search(r'^  function bindDocumentRecovery\(\) \{.*?(?=^  function renderButtons\()',source(UI,base),re.M|re.S)
    dialog=re.search(r'<dialog id="projectRecoveryDialog"(?=[\s>]).*?</dialog>',source(LAYOUT,base),re.S)
    assert ui and dialog
    stub="""const expected=EXPECTED;
const target=Object.freeze({id:'oldref'});let encodes=0,dirty=true;
const manager=Object.freeze({target,encodeCurrent(){encodes++;return expected;}});
const WebeeBlocksActivities={PROJECT_DOCUMENT:true};
let runtimeProjectPending=false;
const recoveryAvailable=()=>true,documentRuntimeLocked=()=>false;
const faults=[];const diagnostic=(...a)=>faults.push(String(a)),fileState=(...a)=>faults.push(String(a));
window.clicks=[];window.recoveryCloseEvents=0;
window.createdUrls=[];window.revokedUrls=[];
const nativeCreateUrl=URL.createObjectURL.bind(URL),nativeRevokeUrl=URL.revokeObjectURL.bind(URL);
URL.createObjectURL=function(blob){const url=nativeCreateUrl(blob);createdUrls.push(url);return url;};
URL.revokeObjectURL=function(url){revokedUrls.push(url);return nativeRevokeUrl(url);};
document.getElementById('projectRecoveryDialog').addEventListener('close',()=>window.recoveryCloseEvents++);
document.addEventListener('click',e=>{if(e.target.closest('#projectRecoveryDownload'))clicks.push(e.isTrusted)},true);
window.docSnapshot=()=>{
 const d=document.getElementById('projectRecoveryDialog'),t=document.getElementById('projectRecoveryText'),a=document.getElementById('projectRecoveryDownload');
 return {url:location.href,open:d.open,text:t.value,hidden:a.hidden,href:a.getAttribute('href'),
         filename:a.download,encodes,target:manager.target.id,dirty,runtimeProjectPending,faults:[...faults]};
};""".replace('EXPECTED',json.dumps(EXPECTED,ensure_ascii=False),1)
    return ('<!doctype html><meta charset=utf-8><title>Neutral document recovery</title>'
            '<button type=button id=projectRecover>Récupérer</button>'+dialog[0]+
            '<script>'+stub+'\n'+ui[0]+'\nbindDocumentRecovery();</script>').encode('utf-8')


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
    result={'status':'UNPROVEN','sources':PIN,'expected_sha256':hashlib.sha256(EXPECTED.encode('utf-8')).hexdigest()}
    server=driver=proc=None
    try:
        firefox=shutil.which('firefox');gecko=shutil.which('geckodriver');assert firefox and gecko
        content=fixture()
        (ART/'fixture.html').write_bytes(content)
        downloads=ART/'downloads';downloads.mkdir()
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path!='/fixture':self.send_error(404);return
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)
            def log_message(self,*args):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{server.server_port}/fixture'
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        with (ART/'gecko.log').open('wb') as log:
            proc=subprocess.Popen([gecko,'--host','127.0.0.1','--port',str(port)],stdout=log,stderr=subprocess.STDOUT)
            driver=Driver(f'http://127.0.0.1:{port}')
            retry(lambda:driver.request('GET','/status').get('ready'))
            cap=driver.start(firefox,downloads)
            result['browser_version']=cap.get('browserVersion')
            result['geckodriver_version']=cap.get('moz:geckodriverVersion')
            driver.cmd('POST','/url',{'url':url})
            page=driver.cmd('GET','/window')
            assert driver.cmd('GET','/url')==url
            retry(lambda:driver.js("return typeof docSnapshot==='function'&&document.readyState==='complete';"))
            initial=driver.js('return docSnapshot();')
            assert not initial['open'] and initial['hidden'] and initial['href'] is None and not list(downloads.iterdir())
            driver.click('#projectRecover')
            before=driver.js('return docSnapshot();');result['before_click']=before
            assert before['open'] and before['text']==EXPECTED and not before['hidden'] and before['target']=='oldref' and before['dirty']
            assert before['encodes']==1 and not before['faults'] and not list(downloads.iterdir())
            driver.click('#projectRecoveryDownload')
            target=downloads/before['filename']
            retry(lambda:target.exists() and list(downloads.iterdir())==[target] and target.read_bytes()==EXPECTED.encode('utf-8'))
            result['file_sha256']=hashlib.sha256(target.read_bytes()).hexdigest()
            result['trusted_clicks']=driver.js('return clicks;')
            assert result['trusted_clicks']==[True]
            assert driver.cmd('GET','/window')==page and driver.cmd('GET','/url')==url
            after=driver.js('return docSnapshot();');result['after_click']=after
            assert after==before
            # Close/reopen in one JS task so the previous close notification is queued.
            same=driver.js("document.getElementById('projectRecoveryDialog').close();document.getElementById('projectRecover').click();return {snapshot:docSnapshot(),events:recoveryCloseEvents,created:[...createdUrls]};")
            result['same_task']=same
            assert same['events']==0 and same['snapshot']['open'] and same['snapshot']['text']==EXPECTED and len(same['created'])==2
            old,new=same['created'];assert old==before['href'] and new!=old
            retry(lambda:driver.js('return recoveryCloseEvents===1;'))
            reopened=driver.js('return docSnapshot();');result['after_old_close']=reopened
            assert reopened['open'] and reopened['text']==EXPECTED and reopened['href']==new and reopened['dirty'] and reopened['target']=='oldref' and not reopened['faults']
            retry(lambda:driver.js('return revokedUrls.length===1;'))
            assert driver.js('return revokedUrls;')==[old]
            driver.click('#projectRecoveryDialog form button')
            retry(lambda:driver.js('return recoveryCloseEvents===2;'))
            final=driver.js('return docSnapshot();');result['final']=final
            assert not final['open'] and not final['text'] and final['hidden'] and final['href'] is None and final['target']=='oldref' and final['dirty']
            retry(lambda:driver.js('return revokedUrls.length===2;'))
            result['revoked_final']=driver.js('return revokedUrls;');assert result['revoked_final']==[old,new]
            assert list(downloads.iterdir())==[target] and target.read_bytes()==EXPECTED.encode('utf-8')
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
