import ctypes, importlib.util, os, signal, subprocess, sys, threading, time
from pathlib import Path
assert ctypes.CDLL(None,use_errno=True).prctl(36,1,0,0,0)==0
leader_source="""import os,sys,signal,time
mode=sys.argv[1]
signal.signal(signal.SIGTERM,signal.SIG_IGN if mode=='leader' else lambda *_:sys.exit(0))
child=0
if mode in ('zombie','voluntary','persistent'):
    r,w=os.pipe()
    child=os.fork()
    if child==0:
        os.close(w)
        signal.signal(signal.SIGTERM,signal.SIG_IGN)
        if mode=='zombie':os._exit(0)
        if mode=='voluntary':
            os.read(r,1)
            time.sleep(.12)
            os._exit(0)
        while True:time.sleep(.02)
    os.close(r)
    if mode=='zombie':
        while open('/proc/%s/stat'%child).read().split(') ')[1].split()[0]!='Z': time.sleep(.002)
print(child,flush=True)
while True:time.sleep(.02)
"""
def stat(pid):
    try:
        cols=Path(f'/proc/{pid}/stat').read_text().rsplit(') ',1)[1].split()
        return cols[0],int(cols[1])
    except FileNotFoundError:return None
real_killpg=os.killpg
for tag in ('old','natural'):
    spec=importlib.util.spec_from_file_location('support_'+tag,tag+'.py')
    s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
    for mode in ('nominal','zombie','voluntary','persistent','leader'):
        p=subprocess.Popen([sys.executable,'-c',leader_source,mode],stdout=subprocess.PIPE,text=True,start_new_session=True)
        descendant=int(p.stdout.readline())
        initial=stat(descendant) if descendant else None
        stop=threading.Event()
        adoption=[]
        def reap():
            while not stop.is_set():
                a=stat(descendant)
                if a and a[1]==os.getpid():
                    adoption.append((a,time.monotonic()));break
                time.sleep(.002)
            if not adoption:return
            if mode=='zombie': time.sleep(.12)
            while not stop.is_set():
                try:
                    pid,status=os.waitpid(descendant,os.WNOHANG)
                    if pid:return
                except ChildProcessError:return
                time.sleep(.002)
        t=threading.Thread(target=reap) if descendant else None
        if t:t.start()
        signals=[]
        def traced(pgid,sig):
            if sig:signals.append(int(sig))
            return real_killpg(pgid,sig)
        os.killpg=traced
        start=time.monotonic()
        try:
            error=None
            try:s.stop_groups([p], term_timeout=.40, via_launcher=True)
            except RuntimeError as exc:error=str(exc)
            elapsed=time.monotonic()-start
            group=s.owned_process_group_state(p.pid)
            assert group['status']=='empty',group
            assert p.stdout.read() == '', 'inherited stdout not closed'
            assert (error is None)==(mode=='nominal' or (tag=='natural' and mode in ('zombie','voluntary'))), (tag,mode,error)
            assert (signal.SIGKILL in signals)==(error is not None)
            assert initial is None or mode!='zombie' or initial[0]=='Z'
            print(tag,mode,'leader_return',p.returncode,'initial',initial,'adopted',adoption[0][0] if adoption else None,'signals',signals,'elapsed',round(elapsed,3),'group',group['status'],'verdict','REFUSE' if error else 'ACCEPT')
        finally:
            os.killpg=real_killpg
            try:real_killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait(timeout=5)
            if t:
                t.join(1);stop.set();t.join()
                try:os.waitpid(descendant,0)
                except ChildProcessError:pass
