"""Pure numeric document witness, no generator or runtime control."""
import json
from pathlib import Path
import socket
import time
import urllib.parse
import urllib.request
import websocket

HTML = """<div id="editor" style="width:640px;height:340px"></div>
<button id="export" type="button">Exporter le document</button>
<script src="blockly_compressed.js"></script><script src="blocks_compressed.js"></script>
<script src="en.js"></script><script>
const ws=Blockly.inject('editor',{});
const n=ws.newBlock('math_number');
n.initSvg(); n.render(); n.moveBy(40,40); n.setFieldValue('6','NUM');
window.numericFieldRoot=()=>n.getField('NUM').getSvgRoot();
window.docWitness=()=>({value:n.getFieldValue('NUM'),json:JSON.stringify(Blockly.serialization.workspaces.save(ws))});
document.querySelector('#export').onclick=e=>{
 if(!e.isTrusted)throw Error('untrusted export');
 window.exportClickTrusted=e.isTrusted;
 const url=URL.createObjectURL(new Blob([docWitness().json],{type:'application/json'}));
 const a=document.createElement('a'); a.href=url; a.download='numeric-witness.json'; a.click();
 setTimeout(()=>URL.revokeObjectURL(url),2000);
};
</script>"""

class CDP:
    def __init__(self, evidence):
        assert evidence['verified']
        profile=Path(evidence['launch']['profile'])
        port=int((profile/'DevToolsActivePort').read_text().splitlines()[0])
        base='http://127.0.0.1:'+str(port)+'/json/list'
        with urllib.request.urlopen(base,timeout=3) as r:
            assert r.geturl()==base
            pages=[p for p in json.load(r) if p.get('type')=='page']
        assert len(pages)==1 and pages[0]['id']==evidence['pages'][0]['id']
        endpoint=pages[0]['webSocketDebuggerUrl']
        url=urllib.parse.urlsplit(endpoint)
        assert url.scheme=='ws' and url.hostname in ('localhost','127.0.0.1') and url.port==port
        self.ws=websocket.create_connection(endpoint,timeout=5,suppress_origin=True)
        self.id=0

    def send(self, method, params=None):
        self.id+=1
        self.ws.send(json.dumps(dict(id=self.id,method=method,params=params or {})))
        deadline=time.monotonic()+6
        while time.monotonic()<deadline:
            data=json.loads(self.ws.recv())
            if data.get('id')!=self.id: continue
            if 'error' in data: raise RuntimeError(str(data['error']))
            return data.get('result',{})
        raise RuntimeError('CDP timeout')

    def evaluate(self, expr):
        result=self.send('Runtime.evaluate',dict(expression=expr,returnByValue=True))
        if 'exceptionDetails' in result: raise RuntimeError(str(result['exceptionDetails']))
        return result['result'].get('value')

    def click(self, selector):
        coords=self.evaluate("""(()=>{const a=document.querySelectorAll(%s);
if(a.length!==1)throw Error('selector not unique');const e=a[0],r=e.getBoundingClientRect();
const x=r.x+r.width/2,y=r.y+r.height/2;
if(!e.contains(document.elementFromPoint(x,y)))throw Error('target obscured');return {x,y}})()""" % json.dumps(selector))
        for kind in ['mousePressed','mouseReleased']:
            self.send('Input.dispatchMouseEvent',dict(type=kind,button='left',clickCount=1,**coords))

    def close(self):
        self.ws.close()

def witness(cdp):
    result=cdp.evaluate('window.docWitness()')
    blocks=json.loads(result['json'])['blocks']['blocks']
    assert len(blocks)==1 and blocks[0]['type']=='math_number'
    assert str(blocks[0]['fields']['NUM'])==str(result['value'])
    return result

def edit_and_snapshot(evidence, folder):
    assert not list(folder.iterdir())
    cdp=CDP(evidence)
    try:
        initial=witness(cdp)
        assert str(initial['value'])=='6'
        (folder.parent/'document-before-edit.json').write_text(json.dumps(initial,indent=2))
        d=cdp.evaluate("""(()=>{const e=numericFieldRoot(); const a=[...document.querySelectorAll('#editor g.blocklyEditableField')];
return {id:e?.id,tag:e?.tagName,cls:e?.getAttribute('class'),legacyCount:document.querySelectorAll('g.blocklyEditableText').length,
candidates:a.map(x=>({id:x.id,cls:x.getAttribute('class'),text:x.textContent})),exact:a.length===1&&a[0]===e}})()""")
        (folder.parent/'document-field-target.json').write_text(json.dumps(d,indent=2))
        assert d['exact']
        cdp.click('#editor g.blocklyEditableField')
        focus=cdp.evaluate("({active:document.activeElement?.outerHTML,valid:document.activeElement?.classList.contains('blocklyHtmlInput')===true})")
        (folder.parent/'document-field-focus.json').write_text(json.dumps(focus,indent=2))
        assert focus['valid']
        cdp.send('Input.dispatchKeyEvent',dict(type='rawKeyDown',key='a',code='KeyA',windowsVirtualKeyCode=65,modifiers=2))
        cdp.send('Input.dispatchKeyEvent',dict(type='keyUp',key='a',code='KeyA',windowsVirtualKeyCode=65,modifiers=2))
        cdp.send('Input.insertText',dict(text='7'))
        for event in ('rawKeyDown','keyUp'):
            cdp.send('Input.dispatchKeyEvent',dict(type=event,key='Enter',code='Enter',windowsVirtualKeyCode=13))
        changed=witness(cdp)
        assert str(changed['value'])=='7' and changed['json']!=initial['json']
        assert not list(folder.iterdir())
        return {'initial':initial,'edited':changed,'no_export_before_close':True}
    finally: cdp.close()

def export_after_close(before, after, snapshot, folder):
    assert after['verified']
    assert before['launch']==after['launch']
    assert before['pages']==after['pages'] and before['windows']==after['windows']
    endpoint=urllib.parse.urlsplit(before['launch']['url'])
    assert endpoint.hostname in ('localhost','127.0.0.1') and endpoint.port
    try:
        with socket.create_connection(('127.0.0.1',endpoint.port),timeout=2): pass
    except ConnectionRefusedError:
        pass
    else:
        raise RuntimeError('host still listening')
    assert not list(folder.iterdir())
    cdp=CDP(after)
    try:
        persisted=witness(cdp)
        assert persisted==snapshot['edited']
        cdp.click('#export')
        assert cdp.evaluate('window.exportClickTrusted===true')
        path=folder/'numeric-witness.json'
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            if path.exists() and list(folder.iterdir())==[path]: break
            time.sleep(.2)
        assert list(folder.iterdir())==[path]
        assert path.read_bytes()==persisted['json'].encode('utf-8')
        return dict(persisted=persisted,host_port_refused=True,explicit_export=True,export_filename=path.name,exact_bytes=True)
    finally: cdp.close()
