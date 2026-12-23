#!/usr/bin/env python3
"""Actual neutral .wbb emergency-download and fresh-document reopen; no simulator."""
import hashlib,json,shutil,subprocess,threading,time,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path.cwd()
ART=ROOT/'ci-artifacts/1312-recovery-roundtrip'
def sha(data): return hashlib.sha256(data).hexdigest()
def blob(data):return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
UI=(ROOT/'plugins/robot_windows/blockly_v2/project_ui.js').read_bytes()
PROJECT=(ROOT/'plugins/robot_windows/blockly/webeeblocks/project_files.js').read_bytes()
assert blob(UI)=='bcb4e5b59b2c7df485dc4dde24b20fb843e0ec5c'
assert blob(PROJECT)=='9618d9c26e34e4fd580de3d3d060904370e62112'
source=UI.decode()
recovery=source[source.index('  function recoveryAvailable()'):source.index('  function renderButtons()')]
script=r"""
var supported=false,runtimeProjectPending=false,diagnostics=[],writes=0,releases=0;
var workspace=new Blockly.Workspace(),manager=null;
var runtimeProfile={id:"inert-number",world:"neutral-document",brief:{title:"Document neutre"},parameterBounds:{math_number:{NUM:{min:0,max:100}}}};
var BlocklyAPI=WebeeBlocksProjectFiles;
var WebeeBlocksActivities={PROJECT_DOCUMENT:{}};
function documentRuntimeLocked(){return false}
function diagnostic(op,e){diagnostics.push(op+':'+e.message)}
function fileState(text,failed){document.getElementById('status').textContent=text}
var originalProfile=runtimeProfile, initial=null, ready=false, outcome=null;
const handle={kind:'fixture',id:'file-input'};
const contract={preflightWorkspace(p,w){if(w.getAllBlocks(false).some(b=>b.type!=="math_number"))throw Error("non-neutral block")},applyFieldBounds(){},preflightAst(){}};
var deps={Blockly,workspace,getProfile:()=>runtimeProfile,setProfile:p=>{throw Error("unexpected profile change")},profiles:{resolveById(doc,id){if(id!==runtimeProfile.id)throw Error("unknown neutral profile");return runtimeProfile}},activitiesDocument:{},portableActivitiesDocument:{},blockCatalog:{},semanticAst:{compileWorkspace(){return {semantics:BlocklyAPI.SEMANTICS}}},activityContract:contract,transport:{nativeFileSystemAccess:false,async open(){const f=document.querySelector('#file').files[0];if(!f)throw Error('missing file');return {handle,name:f.name,text:await f.text()}},async saveAs(name,text){writes++;return {handle,name}},async release(h){if(h!==handle)throw Error('unexpected handle');releases++}},confirmDiscard:()=>window.confirm('Discard neutral document?')};
if(location.pathname==='/recover') {
 const b=workspace.newBlock("math_number");b.setFieldValue("1","NUM");
 manager=BlocklyAPI.createManager(deps);manager.saveAs('initial.wbb').then(()=>{b.setFieldValue('7','NUM');initial=manager.encodeCurrent();ready=true;});
} else {
 manager=BlocklyAPI.createManager(deps);initial=manager.encodeCurrent();ready=true;
}
document.querySelector('#open').addEventListener('click',async()=>{try{outcome=await manager.openIntoCurrentActivity()}catch(e){outcome={error:e.message}}});
window.snapshot=()=>({ready,initial,encoded:manager.encodeCurrent(),name:manager.currentName(),blocks:workspace.getAllBlocks(false).map(b=>[b.type,Number(b.getFieldValue('NUM'))]),writes,releases,diagnostics,profileSame:runtimeProfile===originalProfile,outcome,dialog:document.querySelector('#projectRecoveryDialog').open,downloadHidden:document.querySelector('#projectRecoveryDownload').hidden});
"""
html=('<!doctype html><meta charset="utf-8"><body data-project-file-mode="unavailable"><button id="projectRecover">Récupérer le document</button><dialog id="projectRecoveryDialog"><textarea id="projectRecoveryText" readonly></textarea><a id="projectRecoveryDownload" download="WebeeBlocks-recuperation.wbb" target="_blank" rel="noopener" hidden>Télécharger une copie de secours</a><form method="dialog"><button>Fermer</button></form></dialog><input id="file" type="file" accept=".wbb"><button id="open">Ouvrir</button><span id="status"></span><script src="/blockly.js"></script><script src="/blocks.js"></script><script src="/messages.js"></script><script src="/project-files.js"></script><script>'+script+recovery+'\nbindDocumentRecovery();</script>').encode()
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
    downloads=ART/'downloads';downloads.mkdir()
    result={'status':'UNPROVEN','ui_blob':blob(UI),'manager_blob':blob(PROJECT)}
    server=driver=proc=None
    try:
        firefox=shutil.which('firefox');gecko=shutil.which('geckodriver');assert firefox and gecko
        root=ROOT/'plugins/robot_windows/blockly_v2/node_modules/blockly'
        assets={'/blockly.js':(root/'blockly_compressed.js').read_bytes(),'/blocks.js':(root/'blocks_compressed.js').read_bytes(),'/messages.js':(root/'msg/en.js').read_bytes(),'/project-files.js':PROJECT}
        assert json.loads((root/'package.json').read_text())['version']=='13.2.1'
        (ART/'fixture.html').write_bytes(html)
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data=assets.get(self.path)
                if data is None and self.path in ('/recover','/reopen'):data=html
                if data is None:self.send_error(404);return
                self.send_response(200);self.send_header('Content-Type','application/javascript' if self.path in assets else 'text/html; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            def log_message(self,*args):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{server.server_port}'
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        with (ART/'gecko.log').open('wb') as log:
            proc=subprocess.Popen([gecko,'--host','127.0.0.1','--port',str(port)],stdout=log,stderr=subprocess.STDOUT)
            driver=Driver(f'http://127.0.0.1:{port}');retry(lambda:driver.request('GET','/status').get('ready'))
            cap=driver.start(firefox,downloads);result['browser_version']=cap.get('browserVersion')
            def navigate(page):
                driver.cmd('POST','/url',{'url':url+'/'+page})
                retry(lambda:driver.js("return typeof snapshot==='function'&&snapshot().ready"))
                return driver.js('return snapshot()')
            start=navigate('recover');result['initial']=start
            assert start['name']=='initial.wbb' and start['blocks']==[['math_number',7]] and start['writes']==1
            assert not list(downloads.iterdir())
            driver.click('#projectRecover')
            opened=driver.js('return snapshot()');result['dialog']=opened
            assert opened['dialog'] and not opened['downloadHidden'] and opened['encoded']==start['encoded']
            driver.click('#projectRecoveryDownload')
            target=downloads/'WebeeBlocks-recuperation.wbb'
            retry(lambda:target.exists() and target.stat().st_size>=len(start['encoded'].encode()),20)
            data=target.read_bytes();assert data==start['encoded'].encode()
            result['download_sha256']=sha(data);result['download_bytes']=len(data)
            after=driver.js('return snapshot()');result['after_download']=after
            assert after['name']==start['name'] and after['encoded']==start['encoded'] and after['writes']==1 and after['releases']==0
            fresh=navigate('reopen');result['fresh']=fresh
            assert fresh['blocks']==[] and fresh['name'] is None and fresh['writes']==0
            def select_file(file):
                el=driver.cmd('POST','/element',{'using':'css selector','value':'#file'})['element-6066-11e4-a52e-4f735466cecf']
                driver.cmd('POST','/element/'+el+'/value',{'text':str(file)})
                driver.click('#open')
                retry(lambda:driver.js('return snapshot().outcome!==null'))
                return driver.js('return snapshot()')
            restored=select_file(target);result['restored']=restored
            assert not restored['outcome'].get('error') and restored['encoded']==start['encoded'] and restored['name']==target.name and restored['blocks']==start['blocks'] and restored['writes']==0 and restored['profileSame'] and not restored['diagnostics']
            bad=ART/'unsupported.wbb';mutated=json.loads(data);mutated['version']=9999;bad.write_text(json.dumps(mutated))
            fresh2=navigate('reopen');rejected=select_file(bad);result['rejected']=rejected
            assert rejected['outcome'].get('error') and rejected['encoded']==fresh2['encoded'] and rejected['name'] is None and rejected['writes']==0 and rejected['releases']==1 and rejected['blocks']==[] and rejected['profileSame']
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
