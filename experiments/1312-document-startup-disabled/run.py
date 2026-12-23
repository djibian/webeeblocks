import hashlib, json, os, re, shutil, socket, subprocess, time, urllib.request
from pathlib import Path
ART=Path('ci-artifacts/1312-document-startup-disabled').resolve()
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
    result={'status':'UNPROVEN','cases':{}}
    proc=browser=None
    try:
        firefox=shutil.which('firefox');gecko=shutil.which('geckodriver');assert firefox and gecko
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        with (ART/'gecko.log').open('wb') as log:
            proc=subprocess.Popen([gecko,'--host','127.0.0.1','--port',str(port)],stdout=log,stderr=subprocess.STDOUT)
            browser=Driver(f'http://127.0.0.1:{port}')
            retry(lambda:browser.request('GET','/status').get('ready'))
            cap=browser.start(firefox,ART);result['browser_version']=cap.get('browserVersion')
            for name in ('base','candidate'):
                file=Path('experiments/1312-document-startup-disabled')/(name+'.html')
                data=file.read_bytes();(ART/(name+'.html')).write_bytes(data)
                browser.cmd('POST','/url',{'url':file.resolve().as_uri()})
                snapshot=json.loads(browser.js("return document.getElementById('result').textContent;"))
                result['cases'][name]=snapshot
                assert all(x['disabled']==x['semantic'] for stage in ('before','waiting','ready','failed') for x in snapshot[stage])
                assert [x['disabled'] for x in snapshot['before']]==[name=='candidate']*4
                assert snapshot['earlyClicks']==(0 if name=='candidate' else 4)
                assert [x['disabled'] for x in snapshot['waiting']]==[True]*4
                assert [x['disabled'] for x in snapshot['ready']]==[False,False,True,False]
                assert snapshot['readyClicks']==3
                assert [x['disabled'] for x in snapshot['failed']]==[True]*4
            result['status']='PASS'
    except Exception as e:
        result['error']=repr(e);result['traceback']=__import__('traceback').format_exc()
    finally:
        if browser:
            try:browser.close()
            except Exception as e:result['cleanup_error']=repr(e)
        if proc:
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=10)
        (ART/'result.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
    return int(result['status']!='PASS' or 'cleanup_error' in result)
if __name__=='__main__':raise SystemExit(main())
