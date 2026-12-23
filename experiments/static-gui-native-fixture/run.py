"""Independent static GUI fixture. No mobile object, device or application code."""
import ctypes as C
import ctypes.util
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as S
import tempfile
import time
import urllib.request
import document_fixture as doc

ART = Path('/artifacts')
ARM = os.environ.get('ARM', '')
NONCE = os.environ.get('FIXTURE_NONCE', 'static-window-fixture')
WORLD = """#VRML_SIM R2025a utf8
WorldInfo { basicTimeStep 32 }
Viewpoint { position 0 0 3 }
Robot { name "StaticFixture" controller "<generic>" window "static" }
"""
PROJECT = 'Webots Project File version R2025a\n'
PAGE = ('<!doctype html><meta charset=utf-8><title>Static fixture</title><p>' + NONCE + '</p>\n'+doc.HTML).encode()
BROWSER = """#!/usr/bin/env python3
import json, os, pathlib, sys, tempfile, urllib.parse, urllib.request
out=pathlib.Path('/artifacts')
url=sys.argv[1] if len(sys.argv)==2 else ''
with (out/'browser-requests.jsonl').open('a') as f:
    f.write(json.dumps({'argv':sys.argv})+'\\n')
p=urllib.parse.urlsplit(url)
if p.scheme!='http' or p.hostname not in ['127.0.0.1','localhost'] or not p.port or p.path!='/robot_windows/static/static.html':
    raise SystemExit(2)
with urllib.request.urlopen(url,timeout=8) as r:
    if r.geturl()!=url: raise RuntimeError('redirect')
    (out/'static-response.html').write_bytes(r.read())
profile=tempfile.mkdtemp(prefix='static-gui-chrome-')
pathlib.Path(profile,'Default').mkdir()
pathlib.Path(profile,'Default','Preferences').write_text(json.dumps({'download':{'default_directory':'/artifacts/doc-download','prompt_for_download':False,'directory_upgrade':True}}))
stat=pathlib.Path('/proc/self/stat').read_text()
starttime=int(stat[stat.rindex(')')+2:].split()[19])
tmp=out/'browser-id.tmp'
tmp.write_text(json.dumps({'pid':os.getpid(),'starttime':starttime,'profile':profile,'url':url}))
tmp.replace(out/'browser-id.json')
with (out/'browser.log').open('ab') as log:
    os.dup2(log.fileno(),1); os.dup2(log.fileno(),2)
    binary='/usr/bin/google-chrome'
    os.execv(binary,[binary,'--user-data-dir='+profile,'--remote-debugging-port=0',
        '--remote-debugging-address=127.0.0.1','--no-sandbox','--disable-dev-shm-usage',
        '--disable-background-networking','--no-first-run','--no-default-browser-check',url])
"""

def write_json(name, data):
    tmp=ART/(name+'.tmp')
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True))
    tmp.replace(ART/name)

def proc_table():
    records={}
    for path in Path('/proc').glob('[0-9]*/stat'):
        try:
            s=path.read_text()
            a=s.index('('); b=s.rindex(')')
            fields=s[b+2:].split()
            pid=int(s[:a]); name=s[a+1:b]
            try: exe=os.readlink(path.parent/'exe')
            except OSError: exe=''
            records[pid]={'pid':pid,'name':name,'state':fields[0],
                          'ppid':int(fields[1]),'pgid':int(fields[2]),
                          'sid':int(fields[3]),'starttime':int(fields[19]),'exe':exe}
        except (OSError,ValueError,IndexError):
            continue
    return records

def identity(row):
    return (row['pid'],row['starttime'])

class Witness:
    def __init__(self, leader):
        self.leader=leader
        self.seen=set()
    def sample(self):
        rows=proc_table()
        selected={pid for pid,r in rows.items()
                  if r['sid']==self.leader or r['pgid']==self.leader
                  or identity(r) in self.seen}
        while True:
            expanded=selected|{pid for pid,r in rows.items() if r['ppid'] in selected}
            if expanded==selected: break
            selected=expanded
        current=[rows[pid] for pid in sorted(selected)]
        self.seen.update(map(identity,current))
        with (ART/'process-samples.jsonl').open('a') as fp:
            fp.write(json.dumps({'monotonic':time.monotonic(),'processes':current})+'\n')
        return current

def cmd(*args):
    return S.run(args,text=True,capture_output=True,timeout=4,check=True).stdout

def target(rows):
    by_pid={r['pid']:r for r in rows if Path(r['exe']).name in {'webots','webots-bin'}}
    tree=cmd('xwininfo','-root','-children')
    found=[]
    for wid in re.findall(r'^\s+(0x[0-9a-fA-F]+)\s',tree,re.M):
        try:
            props=cmd('xprop','-id',wid,'_NET_WM_PID','WM_PROTOCOLS','WM_NAME')
            pid=re.search(r'^_NET_WM_PID\(CARDINAL\) = (\d+)$',props,re.M)
            prot=re.search(r'^WM_PROTOCOLS\(ATOM\): protocols\s+(.*)$',props,re.M)
            if not pid or int(pid[1]) not in by_pid or not prot: continue
            if 'WM_DELETE_WINDOW' not in re.split(r',\s*',prot[1]): continue
            info=cmd('xwininfo','-id',wid)
        except (S.SubprocessError, OSError):
            return [],tree # ambiguous window observation; retry
        if 'Map State: IsViewable' in info:
            title=re.search(r'^WM_NAME\([^)]*\) = "([^"\n]*)"$',props,re.M)
            world_title=bool(title and re.search(r'(?<![A-Za-z0-9_.-])Static\.wbt(?![A-Za-z0-9_.-])',title[1]))
            found.append({'window':wid,'owner':by_pid[int(pid[1])],'props':props,'world_title':world_title})
    return found,tree

class ClientData(C.Union):
    _fields_=[('b',C.c_char*20),('s',C.c_short*10),('l',C.c_long*5)]
class ClientMessage(C.Structure):
    _fields_=[('type',C.c_int),('serial',C.c_ulong),('send_event',C.c_int),
             ('display',C.c_void_p),('window',C.c_ulong),('message_type',C.c_ulong),
             ('format',C.c_int),('data',ClientData)]
class XEvent(C.Union):
    _fields_=[('client',ClientMessage),('pad',C.c_long*24)]

def native_close(wid):
    lib=C.CDLL('libX11.so.6')
    lib.XOpenDisplay.argtypes=[C.c_char_p];lib.XOpenDisplay.restype=C.c_void_p
    lib.XInternAtom.argtypes=[C.c_void_p,C.c_char_p,C.c_int];lib.XInternAtom.restype=C.c_ulong
    lib.XSendEvent.argtypes=[C.c_void_p,C.c_ulong,C.c_int,C.c_long,C.POINTER(XEvent)]
    lib.XSendEvent.restype=C.c_int
    lib.XSync.argtypes=[C.c_void_p,C.c_int];lib.XSync.restype=C.c_int
    lib.XCloseDisplay.argtypes=[C.c_void_p];lib.XCloseDisplay.restype=C.c_int
    d=lib.XOpenDisplay(None)
    if not d: raise RuntimeError('no X11 display')
    try:
        protocols=lib.XInternAtom(d,b'WM_PROTOCOLS',1)
        delete=lib.XInternAtom(d,b'WM_DELETE_WINDOW',1)
        if not protocols or not delete: raise RuntimeError('missing atoms')
        ev=XEvent()
        ev.client.type=33
        ev.client.display=d
        ev.client.window=int(wid,16)
        ev.client.message_type=protocols
        ev.client.format=32
        ev.client.data.l[0]=delete
        ev.client.data.l[1]=0
        if not lib.XSendEvent(d,ev.client.window,0,0,C.byref(ev)):
            raise RuntimeError('XSendEvent returned failure')
        lib.XSync(d,0)
    finally:
        lib.XCloseDisplay(d)

def browser_evidence(witness):
    """Observe only the isolated, explicitly launched browser identity."""
    result={'verified':False,'identity_present':False}
    record=ART/'browser-id.json'
    if not record.exists(): return result
    try:
        info=json.loads(record.read_text())
        result['launch']=info
        row=proc_table().get(info['pid'])
        if not row or row['starttime']!=info['starttime']: return result
        result['identity_present']=True
        result['process']=row
        witness.seen.add(identity(row))
        if Path(row['exe']).name not in {'chrome','google-chrome','chromium'}:
            return result
        profile=Path(info['profile'])
        if profile.parent!=Path('/tmp') or not profile.name.startswith('static-gui-chrome-'):
            raise RuntimeError('unexpected isolated profile')
        port=int((profile/'DevToolsActivePort').read_text().splitlines()[0])
        if not 1024<=port<=65535: raise RuntimeError('unexpected local devtools port')
        local='http://127.0.0.1:'+str(port)+'/json/list'
        with urllib.request.urlopen(local,timeout=2) as response:
            if response.geturl()!=local: raise RuntimeError('unexpected redirect')
            pages=[p for p in json.load(response) if p.get('type')=='page']
        result['pages']=[{'id':p.get('id'),'url':p.get('url'),'title':p.get('title')} for p in pages]
        tree=cmd('xwininfo','-root','-children')
        windows=[]
        for wid in re.findall(r'^\s+(0x[0-9a-fA-F]+)\s',tree,re.M):
            props=cmd('xprop','-id',wid,'_NET_WM_PID','WM_PROTOCOLS','WM_NAME')
            pid=re.search(r'^_NET_WM_PID\(CARDINAL\) = (\d+)$',props,re.M)
            prot=re.search(r'^WM_PROTOCOLS\(ATOM\): protocols\s+(.*)$',props,re.M)
            title=re.search(r'^WM_NAME\([^)]*\) = "([^"\n]*)"$',props,re.M)
            if not pid or int(pid[1])!=row['pid'] or not prot or 'WM_DELETE_WINDOW' not in re.split(r',\s*',prot[1]):
                continue
            if 'Map State: IsViewable' in cmd('xwininfo','-id',wid):
                windows.append({'window':wid,'props':props,'page_title':bool(title and 'Static fixture' in title[1])})
        result['windows']=windows
        result['verified']=(len(pages)==1 and pages[0].get('url')==info['url'] and pages[0].get('title')=='Static fixture'
                            and len(windows)==1 and windows[0]['page_title'])
    except Exception as exc:
        result['error']=repr(exc)
    return result

def page_evidence():
    path=ART/'browser-requests.jsonl'
    requests=[json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    response=ART/'static-response.html'
    dom=ART/'rendered.html'
    return {'requests':requests,
            'exact_resource':response.exists() and response.read_bytes()==PAGE,
            'rendered_nonce':dom.exists() and ('<p>'+NONCE+'</p>').encode() in dom.read_bytes()}

def main():
    ART.mkdir(exist_ok=True)
    result={'arm':ARM,'status':'UNPROVEN','close_sent':False,
            'scope':'numeric document in stock Blockly; no generator, runtime or product'}
    proc=None; witness=None
    try:
        if ARM!='E' or not re.fullmatch(r'[a-zA-Z0-9_-]+',NONCE):
            raise RuntimeError('invalid arm/nonce')
        for binary in ['webots','google-chrome','xprop','xwininfo']:
            if not shutil.which(binary): raise RuntimeError('missing '+binary)
        if not os.environ.get('DISPLAY'): raise RuntimeError('no DISPLAY')
        if not ctypes.util.find_library('X11'): raise RuntimeError('missing libX11')
        base=Path(tempfile.mkdtemp(prefix='static-gui-fixture-'))
        project=base/'project'
        world=project/'worlds/Static.wbt';world.parent.mkdir(parents=True)
        world.write_text(WORLD)
        perspective=world.parent/'.Static.wbproj'
        perspective.write_text(PROJECT+('robotWindow: StaticFixture\n' if ARM=='E' else ''))
        page=project/'plugins/robot_windows/static/static.html'
        page.parent.mkdir(parents=True);page.write_bytes(PAGE)
        (ART/'doc-download').mkdir()
        assets={}
        for name in ('blockly_compressed.js','blocks_compressed.js','en.js'):
            data=(Path('/fixture/assets')/name).read_bytes()
            (page.parent/name).write_bytes(data)
            assets[name]=hashlib.sha256(data).hexdigest()
        result['stock_blockly_13_2_1_sha256']=assets
        wrapper=base/'browser';wrapper.write_text(BROWSER);wrapper.chmod(0o755)
        home=base/'home';home.mkdir()
        if os.getuid()==0 and not Path('/.dockerenv').exists():
            raise RuntimeError('root preferences allowed only inside disposable Docker fixture')
        config=(Path('/root/.config') if os.getuid()==0 else home/'.config')/'Cyberbotics'
        config.mkdir(parents=True,exist_ok=True)
        conf=config/'Webots-R2025a.conf'
        fixture_conf='[%General]\ntheme=webots_night.qss\ntelemetry=false\ncheckWebotsUpdateOnStartup=false\n[Internal]\nfirstLaunch=false\n[RobotWindow]\nbrowser='+str(wrapper)+'\nnewBrowserWindow=false\n'
        conf.write_text(fixture_conf)
        (ART/'fixture-preferences.conf').write_text(fixture_conf)
        result['fixture_preferences_path']=str(conf)
        env=dict(os.environ,HOME=str(home),XDG_CONFIG_HOME=str(home/'.config'),
                 WEBOTS_WEB_BROWSER=str(wrapper),LIBGL_ALWAYS_SOFTWARE='true')
        (ART/'fixture.wbt').write_text(WORLD)
        (ART/'fixture.wbproj').write_bytes(perspective.read_bytes())
        (ART/'fixture.html').write_bytes(PAGE)
        result['sha256']={name:hashlib.sha256((ART/name).read_bytes()).hexdigest()
                          for name in ('fixture.wbt','fixture.wbproj','fixture.html')}
        with (ART/'webots.log').open('wb') as log:
            proc=S.Popen([shutil.which('webots'),'--mode=realtime',str(world)],
                         cwd=project,env=env,stdout=log,stderr=S.STDOUT,start_new_session=True)
        witness=Witness(proc.pid)
        result['leader']=proc.pid
        deadline=time.monotonic()+70
        stable_since=None
        last=None
        while time.monotonic()<deadline and proc.poll() is None:
            rows=witness.sample()
            candidates,tree=target(rows)
            key=(candidates[0]['window'],identity(candidates[0]['owner'])) if len(candidates)==1 and candidates[0]['world_title'] else None
            if key!=last:
                stable_since=time.monotonic() if key else None
                last=key
            if key and stable_since is not None and time.monotonic()-stable_since>=30:
                break
            time.sleep(.25)
        before=witness.sample()
        candidates,tree=target(before)
        result['before']=before
        result['page_before_close']=page_evidence()
        result['candidates_before_close']=candidates
        (ART/'x11-tree-before-close.txt').write_text(tree)
        write_json('before-close.json',result)
        if proc.poll() is not None or len(candidates)!=1 or not candidates[0]['world_title'] or stable_since is None:
            raise RuntimeError('no unique live, stable loaded Static.wbt window; no close attempted')
        current=(candidates[0]['window'],identity(candidates[0]['owner']))
        if current!=last or time.monotonic()-stable_since<30:
            raise RuntimeError('close target not stable for observation interval')
        browser_before=browser_evidence(witness)
        result['browser_before_close']=browser_before
        page_before=page_evidence()
        result['page_before_close']=page_before
        write_json('before-close.json',result)
        if not browser_before['verified'] or not page_before['exact_resource'] or len(page_before['requests'])!=1:
            raise RuntimeError('no unique verified persistent browser and static resource; no close attempted')
        result['document_before']=doc.edit_and_snapshot(browser_before,ART/'doc-download')
        write_json('before-close.json',result)
        # Ordinary client close, not a simulator or process-control command.
        native_close(candidates[0]['window'])
        result['close_sent']=True
        deadline=time.monotonic()+30
        while time.monotonic()<deadline and proc.poll() is None:
            witness.sample()
            time.sleep(.25)
        result['natural_exit_code']=proc.poll()
        result['remaining_after_webots']=witness.sample()
        result['browser_after_webots']=browser_evidence(witness)
        # Seal observation before any separate browser close request.
        time.sleep(2)
        result['browser_after_webots_second']=browser_evidence(witness)
        result['remaining_after_webots_second']=witness.sample()
        write_json('after-webots-before-browser-close.json',result)
        if result['natural_exit_code']!=0:
            raise RuntimeError('ordinary Webots close not established')
        b=result['browser_after_webots_second']
        if b['verified'] and result['browser_after_webots']['verified']:
            result['document_after']=doc.export_after_close(browser_before,b,result['document_before'],ART/'doc-download')
            write_json('document-recovery-before-browser-close.json',result)
            result['status']='OBSERVED_LOCAL_DOCUMENT_RECOVERY'
            result['browser_close_status']='UNPROVEN'
            native_close(b['windows'][0]['window'])
            result['browser_close_sent']=True
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                rows=witness.sample()
                if not rows: break
                time.sleep(.25)
            result['browser_after_own_close']=browser_evidence(witness)
            result['remaining_after_browser_close']=witness.sample()
            result['browser_close_status']='OBSERVED_RETIRED' if not result['browser_after_own_close']['identity_present'] and not result['remaining_after_browser_close'] else 'UNPROVEN'
        elif not b['identity_present'] and not result['browser_after_webots']['identity_present'] and not result['remaining_after_webots_second']:
            result['reason']='browser retired before explicit export; recovery not established'
        else:
            result['reason']='browser persistence or retirement not identified; no separate close attempted'
    except Exception as exc:
        result['error']=repr(exc)
    finally:
        if witness:
            result['remaining_final']=witness.sample()
            result['final_leader_exit']=proc.poll()
        # No signal or fixture removal here. Docker cleanup follows the evidence write.
        write_json('result.json',result)
    print(json.dumps(result,indent=2))
    return int(result['status']=='UNPROVEN')

if __name__=='__main__':
    raise SystemExit(main())
