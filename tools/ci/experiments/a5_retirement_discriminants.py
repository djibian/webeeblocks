"""One-shot NON-GATE A5/V5 retirement experiment; no product changes."""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

import tools.ci.run_grand_prix_progression_native as runner
from tools.ci.grand_prix_u_log_capture import owned_process_group_state

ARM = sys.argv[1]
OUT = Path('/workspace/retirement-evidence')
OUT.mkdir(exist_ok=True)
LOG = OUT / 'processes.jsonl'
HOME = Path(os.environ['WEBOTS_HOME'])
PROJECT = OUT / 'original.wbb'
orig_stop = runner.stop_groups
orig_killpg = os.killpg

def emit(event, **row):
    with LOG.open('a') as f:
        f.write(json.dumps(dict(event=event, wall=time.monotonic(), **row))+'\n')

def rows(pgid):
    result=[]
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            s=(p/'stat').read_text().rsplit(')',1)[1].split()
            if int(s[2]) != pgid:
                continue
            row=dict(pid=int(p.name),state=s[0],ppid=int(s[1]),pgid=int(s[2]),sid=int(s[3]),
                     start_ticks=int(s[19]),exit_status=int(s[49]))
            for k in ['exe','fd/1','fd/2']:
                try: row[k]=os.readlink(p/k)
                except OSError as e: row[k]=type(e).__name__
            try: row['cmdline']=(p/'cmdline').read_bytes().replace(b'\x00',b' ').decode(errors='replace')
            except OSError: pass
            result.append(row)
        except (OSError, ValueError, IndexError): pass
    return sorted(result,key=lambda x:x['pid'])

def xclose(pid):
    """Send a normal X11 WM_DELETE_WINDOW to exactly the engine's top-level
    window supporting that protocol; never destroy the window or kill Xvfb."""
    L=c.CDLL('libX11.so.6')
    U=c.c_ulong; I=c.c_int; P=c.c_void_p
    def bind(name,args,ret):
        f=getattr(L,name);f.argtypes=args;f.restype=ret;return f
    op=bind('XOpenDisplay',[c.c_char_p],P)
    close=bind('XCloseDisplay',[P],I)
    root=bind('XDefaultRootWindow',[P],U)
    atom=bind('XInternAtom',[P,c.c_char_p,I],U)
    query=bind('XQueryTree',[P,U,c.POINTER(U),c.POINTER(U),c.POINTER(c.POINTER(U)),c.POINTER(c.c_uint)],I)
    prop=bind('XGetWindowProperty',[P,U,U,c.c_long,c.c_long,I,U,c.POINTER(U),c.POINTER(I),c.POINTER(U),c.POINTER(U),c.POINTER(P)],I)
    free=bind('XFree',[P],I)
    sync=bind('XSync',[P,I],I)
    class Message(c.Structure):
        _fields_=[('type',I),('serial',U),('send_event',I),('display',P),('window',U),
                  ('message_type',U),('format',I),('data',c.c_long*5)]
    class Event(c.Union):
        _fields_=[('msg',Message),('pad',c.c_long*24)]
    send=bind('XSendEvent',[P,U,I,c.c_long,c.POINTER(Event)],I)
    d=op(None)
    if not d: raise RuntimeError('X display unavailable')
    def property32(w,a):
        typ=U();fmt=I();n=U();remaining=U();data=P()
        ret=prop(d,w,a,0,1024,0,0,c.byref(typ),c.byref(fmt),c.byref(n),c.byref(remaining),c.byref(data))
        try:
            if ret or fmt.value!=32 or remaining.value or not data: return []
            return list(c.cast(data,c.POINTER(U))[:n.value])
        finally:
            if data: free(data)
    try:
        r=root(d); actual=U();parent=U();children=c.POINTER(U)();count=c.c_uint()
        if not query(d,r,c.byref(actual),c.byref(parent),c.byref(children),c.byref(count)):
            raise RuntimeError('X tree unavailable')
        try: windows=list(children[:count.value]) if children else []
        finally:
            if children: free(c.cast(children,P))
        pid_atom=atom(d,b'_NET_WM_PID',0)
        protocols=atom(d,b'WM_PROTOCOLS',0)
        delete=atom(d,b'WM_DELETE_WINDOW',0)
        matches=[w for w in windows if property32(w,pid_atom)==[pid] and delete in property32(w,protocols)]
        emit('window_selection',pid=pid,matches=matches)
        if len(matches)!=1: raise RuntimeError('unique native-close window not established')
        e=Event();e.msg.type=33;e.msg.window=matches[0];e.msg.message_type=protocols;e.msg.format=32
        e.msg.data[0]=delete;e.msg.data[1]=0
        if not send(d,matches[0],0,0,c.byref(e)): raise RuntimeError('WM_DELETE_WINDOW not sent')
        sync(d,0)
    finally: close(d)

def retire(children, *, term_timeout=5):
    p,=children
    pg=p.pid
    before=rows(pg)
    emit('pre_retirement',group=before,pid1=Path('/proc/1/cmdline').read_bytes().decode(errors='replace'),direct_poll=p.poll())
    stop=threading.Event()
    def capture():
        while not stop.is_set():
            emit('sample',group=rows(pg))
            stop.wait(.05)
    t=threading.Thread(target=capture);t.start()
    def observed_killpg(group,sig):
        if sig: emit('group_signal',pgid=group,signal=int(sig),members=rows(group))
        return orig_killpg(group,sig)
    os.killpg=observed_killpg
    try:
        if ARM in ('group-no-init','group-init') or sys.exc_info()[0] is not None:
            orig_stop(children,term_timeout=term_timeout)
        else:
            engines=[row for row in before if row.get('exe')==str(HOME/'bin/webots-bin')]
            if len(engines)!=1: raise RuntimeError('unique owned engine identity not established')
            pid=engines[0]['pid']
            if ARM=='engine-term':
                emit('engine_signal',pid=pid,signal=15)
                os.kill(pid,signal.SIGTERM)
            elif ARM=='native-close':
                xclose(pid)
            else: raise ValueError(ARM)
            code=p.wait(timeout=term_timeout)
            emit('wrapper_wait',code=code)
            deadline=time.monotonic()+5
            while owned_process_group_state(pg)['status']=='nonempty' and time.monotonic()<deadline:
                time.sleep(.05)
            if code!=0 or owned_process_group_state(pg)['status']!='empty':
                raise RuntimeError('normal retirement failed; refuse seal')
    except BaseException as exc:
        emit('retirement_refused',error=repr(exc),direct_poll=p.poll(),group=rows(pg))
        # Do not rerun the tested cleanup; only administratively contain a
        # still-active normal-close arm after refusal.
        if ARM in ('engine-term','native-close'):
            try: orig_stop(children,term_timeout=term_timeout)
            except BaseException as secondary: emit('fallback_refused',error=repr(secondary))
        raise
    finally:
        stop.set();t.join();os.killpg=orig_killpg
        emit('retirement_end',direct_poll=p.poll(),group=rows(pg),kernel=owned_process_group_state(pg))

runner.stop_groups=retire
# Every mission oracle remains the exact candidate's runner and WWI probe.
# The only changed input to the runner is the method of owned retirement.
assert hashlib.sha256(PROJECT.read_bytes()).hexdigest()==os.environ['PROJECT_SHA']
try:
    runner.run_native(HOME,os.environ.copy(),5,5,PROJECT)
    emit('runner_sealed')
finally:
    base=runner.OUT/'route-a5-v5-native'
    if (base/'world.wbt').exists():
        assert hashlib.sha256((base/'world.wbt').read_bytes()).hexdigest()==os.environ['WORLD_SHA']
    if (base/'pupil-project.wbb').exists():
        assert (base/'pupil-project.wbb').read_bytes()==PROJECT.read_bytes()
