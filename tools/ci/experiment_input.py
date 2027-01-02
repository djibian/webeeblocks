"""One real Enter per operation. Hold the receiver callback, not the picker."""
import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

source=Path('plugins/robot_windows/blockly/webeeblocks/project_files.js').read_bytes()

class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type','text/html')
        self.end_headers()
        self.wfile.write(b'<button>test</button><script>'+source+b'</script>')

server=HTTPServer(('127.0.0.1',0),Page)
threading.Thread(target=server.serve_forever,daemon=True).start()
def call(path, data=None, method=None):
    raw=json.dumps(data).encode() if data is not None else None
    req=urllib.request.Request('http://127.0.0.1:9515/'+path,raw,{'Content-Type':'application/json'},method=method)
    with urllib.request.urlopen(req,timeout=15) as result:
        return json.load(result)['value']

deadline=time.monotonic()+10
while True:
    try:
        if call('status')['ready']: break
    except OSError:
        pass
    if time.monotonic()>deadline: raise RuntimeError('driver unavailable')
    time.sleep(.05)
session='session/'+call('session',{'capabilities':{'alwaysMatch':{'browserName':'chrome',
    'goog:chromeOptions':{'args':['--headless=new']}}}})['sessionId']+'/'

def script(code,*args):
    return call(session+'execute/sync',dict(script=code,args=args))

def press(key):
    call(session+'actions',{'actions':[dict(type='key',id='keys',actions=[
        dict(type='keyDown',value=key),dict(type='keyUp',value=key)])]})

try:
    for method in ['open','saveAs']:
        for second in [False,True]:
            call(session+'url',{'url':'http://127.0.0.1:%d/'%server.server_port})
            script("""
            const method=arguments[0], button=document.querySelector('button');
            const Native=BroadcastChannel;
            window.BroadcastChannel=class extends Native {
              set onmessage(fn){super.onmessage=e=>{window.deliver=()=>fn(e)}}
            };
            window.calls=0;
            window.showOpenFilePicker=window.showSaveFilePicker=function(){
              calls++;throw Error('picker reached')
            };
            const transport=WebeeBlocksProjectFiles.createBrowserTransport(window,document);
            button.onclick=e=>{
              window.trusted=e.isTrusted && navigator.userActivation.isActive;
              window.result=transport[method]('x','bytes').catch(e=>e.message)
            };
            button.focus();
            """,method)
            press('\ue007')
            deadline=time.monotonic()+3
            while not script('return !!window.deliver'):
                if time.monotonic()>deadline: raise RuntimeError('no message')
                time.sleep(.01)
            assert script('return trusted && calls===0')
            if second: press('a')
            out=script('deliver();deliver();return result.then(message=>[message,calls])')
            print(method,second,out,flush=True)
            assert out==(['project file: picker relay interrupted: keydown',0] if second else ['picker reached',1])
finally:
    call(session.rstrip('/'),method='DELETE')
    server.shutdown()
