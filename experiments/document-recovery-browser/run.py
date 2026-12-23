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
import websocket

ROOT=Path.cwd()
ART=ROOT/'ci-artifacts/document-recovery-browser'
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

class CDP:
    def __init__(self,address):
        if not re.fullmatch(r'ws://(?:127\.0\.0\.1|localhost):\d+/devtools/(?:browser|page)/[A-Za-z0-9-]+',address):
            raise RuntimeError('unexpected DevTools endpoint')
        self.ws=websocket.create_connection(address,timeout=5,suppress_origin=True)
        self.id=0;self.events=[]
    def command(self,method,**params):
        self.id+=1
        self.ws.send(json.dumps(dict(id=self.id,method=method,params=params)))
        deadline=time.monotonic()+8
        self.ws.settimeout(5)
        while time.monotonic()<deadline:
            message=json.loads(self.ws.recv())
            if message.get('id')==self.id:
                if 'error' in message: raise RuntimeError(message['error'])
                return message.get('result',{})
            self.events.append(message)
        raise TimeoutError(method)
    def collect(self,secs):
        deadline=time.monotonic()+secs
        while time.monotonic()<deadline:
            self.ws.settimeout(min(.25,max(.01,deadline-time.monotonic())))
            try:self.events.append(json.loads(self.ws.recv()))
            except websocket.WebSocketTimeoutException:pass
    def eval(self,expr):
        r=self.command('Runtime.evaluate',expression=expr,returnByValue=True)
        if 'exceptionDetails' in r:raise RuntimeError(r['exceptionDetails'])
        return r['result'].get('value')
    def click(self,selector):
        box=self.eval("""(()=>{const a=document.querySelectorAll(%s);if(a.length!==1)throw Error('not unique');
const e=a[0],r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;
if(!e.contains(document.elementFromPoint(x,y)))throw Error('obscured target');return{x,y}})()"""%json.dumps(selector))
        for kind in ('mousePressed','mouseReleased'):
            self.command('Input.dispatchMouseEvent',type=kind,button='left',clickCount=1,**box)
    def close(self):self.ws.close()

def get_json(url):
    with urllib.request.urlopen(url,timeout=3) as r:
        if r.geturl()!=url:raise RuntimeError('redirect')
        return json.load(r)

def retry(fn,seconds=15):
    limit=time.monotonic()+seconds
    last=None
    while time.monotonic()<limit:
        try:
            result=fn()
            if result:return result
        except Exception as e:last=e
        time.sleep(.15)
    raise RuntimeError(f'precondition timeout: {last!r}')

def run_case(chrome,url,mode,result):
    folder=ART/mode;folder.mkdir()
    downloads=folder/'downloads';downloads.mkdir()
    browser=page=None
    with tempfile.TemporaryDirectory(prefix='neutral-recovery-chrome-') as name, (folder/'chrome.log').open('wb') as log:
        profile=Path(name)
        (profile/'Default').mkdir()
        (profile/'Default'/'Preferences').write_text(json.dumps({'download':{'default_directory':str(downloads),'prompt_for_download':False,'directory_upgrade':True}}))
        proc=subprocess.Popen([chrome,'--headless=new','--user-data-dir='+name,'--remote-debugging-port=0',
            '--remote-debugging-address=127.0.0.1','--no-first-run','--no-default-browser-check',
            '--disable-background-networking','--disable-dev-shm-usage','--window-size=1280,900',url],
            stdout=log,stderr=subprocess.STDOUT)
        try:
            details=retry(lambda:(profile/'DevToolsActivePort').read_text().splitlines())
            port=int(details[0]);assert 1024<=port<=65535
            http='http://127.0.0.1:'+str(port)
            version=retry(lambda:get_json(http+'/json/version'))
            result['browser_version']=version['Browser']
            browser=CDP(version['webSocketDebuggerUrl'])
            policy=dict(behavior=mode,downloadPath=str(downloads),eventsEnabled=True)
            result['download_policy']=policy
            result['policy_response']=browser.command('Browser.setDownloadBehavior',**policy)
            def original():
                pages=[p for p in get_json(http+'/json/list') if p.get('type')=='page' and p.get('url')==url]
                return pages[0] if len(pages)==1 else None
            initial=retry(original)
            result['original_page_id']=initial['id']
            page=CDP(initial['webSocketDebuggerUrl'])
            retry(lambda:page.eval("typeof docSnapshot==='function'&&document.readyState==='complete'"))
            state=page.eval('docSnapshot()')
            assert not state['open'] and state['hidden'] and state['href'] is None and state['encodes']==0
            assert not list(downloads.iterdir())
            page.click('#projectRecover')
            before=page.eval('docSnapshot()')
            assert before['open'] and not before['hidden'] and before['text']==EXPECTED
            assert before['href'].startswith('blob:') and before['filename']=='WebeeBlocks-recuperation.wbb'
            assert before['encodes']==1 and before['target']=='oldref' and before['dirty']
            assert not before['runtimeProjectPending'] and not before['faults']
            result['before_click']=before
            browser.collect(1)
            assert not list(downloads.iterdir())
            assert not [e for e in browser.events if e.get('method')=='Browser.downloadWillBegin']
            page.click('#projectRecoveryDownload')
            assert page.eval('clicks')==[True]
            if mode=='allow':
                path=downloads/before['filename']
                retry(lambda:path.exists() and list(downloads.iterdir())==[path],seconds=12)
                assert path.read_bytes()==EXPECTED.encode('utf-8')
                result['file_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
                browser.collect(1)
            else:
                browser.collect(5)
                assert not list(downloads.iterdir())
            result['download_events']=[e for e in browser.events if e.get('method','').startswith('Browser.download')]
            result['targets_after']=browser.command('Target.getTargets')['targetInfos']
            same=original()
            assert same and same['id']==initial['id']
            after=page.eval('docSnapshot()')
            result['after_click']=after
            result['after_click_trusted_events']=page.eval('clicks')
            result['after_click_downloads']=[str(p.relative_to(downloads)) for p in downloads.iterdir()]
            assert after==before, 'document snapshot changed'
            assert result['after_click_trusted_events']==[True], ('trusted event count',result['after_click_trusted_events'])
            assert result['after_click_downloads']==([] if mode=='deny' else [before['filename']]), ('unexpected downloads',result['after_click_downloads'])
            page.command('Page.bringToFront')
            page.click('#projectRecoveryDialog form button')
            retry(lambda:not page.eval('docSnapshot().open'))
            result['first_closed_snapshot']=page.eval('docSnapshot()')
            result['first_closed_event_count']=page.eval('recoveryCloseEvents')
            # HTML dialog close notification is queued, not synchronous with removal of open.
            retry(lambda:page.eval('recoveryCloseEvents===1'))
            after_close=page.eval('docSnapshot()')
            result['close_event_count']=page.eval('recoveryCloseEvents')
            assert result['close_event_count']==1
            assert after_close['hidden'] and after_close['href'] is None and not after_close['text'], ('close snapshot',after_close)
            assert after_close['target']==before['target'] and after_close['dirty']==before['dirty']
            result['after_close']=after_close
            result['status']='PASS'
        finally:
            if page:page.close()
            if browser:
                try:browser.command('Browser.close')
                except Exception:pass
                browser.close()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.terminate();proc.wait(timeout=10)

def run_reopen(chrome,url,version,result):
    folder=ART/('reopen-'+version);folder.mkdir()
    browser=page=None
    with tempfile.TemporaryDirectory(prefix='neutral-reopen-chrome-') as name, (folder/'chrome.log').open('wb') as log:
        proc=subprocess.Popen([chrome,'--headless=new','--user-data-dir='+name,'--remote-debugging-port=0',
            '--remote-debugging-address=127.0.0.1','--no-first-run','--no-default-browser-check',
            '--disable-background-networking','--disable-dev-shm-usage','--window-size=1280,900',url],
            stdout=log,stderr=subprocess.STDOUT)
        try:
            details=retry(lambda:(Path(name)/'DevToolsActivePort').read_text().splitlines())
            port=int(details[0]);assert 1024<=port<=65535
            http='http://127.0.0.1:'+str(port)
            version_details=retry(lambda:get_json(http+'/json/version'))
            result['browser_version']=version_details['Browser']
            browser=CDP(version_details['webSocketDebuggerUrl'])
            initial=retry(lambda:next((p for p in get_json(http+'/json/list') if p.get('type')=='page' and p.get('url')==url),None))
            page=CDP(initial['webSocketDebuggerUrl'])
            retry(lambda:page.eval("typeof docSnapshot==='function'&&document.readyState==='complete'"))
            page.click('#projectRecover')
            first=page.eval('docSnapshot()')
            assert first['open'] and first['text']==EXPECTED and first['href'].startswith('blob:')
            result['first']=first
            # Reopen synchronously by DOM in the same task as close. Not a real pupil click sequence.
            same_task=page.eval("""(()=>{document.getElementById('projectRecoveryDialog').close();
document.getElementById('projectRecover').click();return {snapshot:docSnapshot(),events:recoveryCloseEvents,created:[...createdUrls]}})()""")
            result['same_task']=same_task
            assert same_task['snapshot']['open'] and same_task['snapshot']['text']==EXPECTED
            assert same_task['events']==0 and len(same_task['created'])==2
            old,new=same_task['created'];assert old!=new and first['href']==old and same_task['snapshot']['href']==new
            retry(lambda:page.eval('recoveryCloseEvents===1'))
            after=page.eval('docSnapshot()');result['after_old_close']=after
            assert after['open'] and after['encodes']==2 and after['target']=='oldref' and after['dirty'] and not after['faults']
            if version=='base':
                assert after['hidden'] and not after['text'] and after['href'] is None, ('baseline not reproduced',after)
                retry(lambda:page.eval('revokedUrls.length===1'))
                result['revoked_after_old_close']=page.eval('revokedUrls')
                assert result['revoked_after_old_close']==[new], 'expected original URL not retired'
            else:
                assert after['text']==EXPECTED and after['href']==new and not after['hidden'],after
                retry(lambda:page.eval('revokedUrls.length===1'))
                result['revoked_after_old_close']=page.eval('revokedUrls')
                assert result['revoked_after_old_close']==[old]
            page.click('#projectRecoveryDialog form button')
            retry(lambda:page.eval('recoveryCloseEvents===2'))
            final=page.eval('docSnapshot()');result['final']=final
            assert not final['open'] and not final['text'] and final['hidden'] and final['href'] is None
            assert final['target']=='oldref' and final['dirty'] and not final['faults']
            if version=='candidate':
                retry(lambda:page.eval('revokedUrls.length===2'))
                result['revoked_final']=page.eval('revokedUrls')
                assert result['revoked_final']==[old,new]
                result['status']='PASS'
            else:
                assert page.eval('revokedUrls')==[new]
                result['status']='REFUTED'
        finally:
            if page:page.close()
            if browser:
                try:browser.command('Browser.close')
                except Exception:pass
                browser.close()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.terminate();proc.wait(timeout=10)

def main():
    ART.mkdir(parents=True,exist_ok=False)
    result={'status':'UNPROVEN','sources':PIN,'expected_sha256':hashlib.sha256(EXPECTED.encode('utf-8')).hexdigest(),'cases':{}}
    server=None
    try:
        chrome=shutil.which('google-chrome') or shutil.which('chromium')
        assert chrome
        content=fixture();base_content=fixture(True)
        (ART/'fixture.html').write_bytes(content);(ART/'base-fixture.html').write_bytes(base_content)
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data={'/fixture':content,'/base':base_content}.get(self.path)
                if data is None:
                    self.send_error(404);return
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            def log_message(self,*args):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url=f'http://127.0.0.1:{server.server_port}/fixture'
        for mode in ('allow','deny'):
            case={'status':'UNPROVEN'};result['cases'][mode]=case
            try:run_case(chrome,url,mode,case)
            except Exception as e:case['error']=repr(e);case['traceback']=__import__('traceback').format_exc()
        result['reopen']={}
        for version in ('base','candidate'):
            case={'status':'UNPROVEN'};result['reopen'][version]=case
            try:run_reopen(chrome,url if version=='candidate' else url.replace('/fixture','/base'),version,case)
            except Exception as e:case['error']=repr(e);case['traceback']=__import__('traceback').format_exc()
        if all(c['status']=='PASS' for c in result['cases'].values()) and result['reopen']['base']['status']=='REFUTED' and result['reopen']['candidate']['status']=='PASS':result['status']='PASS'
    except Exception as e:
        result['error']=repr(e)
    finally:
        if server:server.shutdown();server.server_close()
        (ART/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return int(result['status']!='PASS')
if __name__=='__main__':raise SystemExit(main())
