import ctypes, os, subprocess, sys, time, signal, select
# Only this isolated synthetic experiment is a subreaper. No production change.
libc=ctypes.CDLL(None,use_errno=True)
assert libc.prctl(36,1,0,0,0)==0
def group(pgid):
    rows=[]
    for name in os.listdir('/proc'):
        if not name.isdecimal(): continue
        try:
            s=open('/proc/'+name+'/stat').read().rsplit(')',1)[1].split()
            if int(s[2])==pgid: rows.append((int(name),s[0],int(s[1])))
        except (OSError,ValueError): pass
    return rows
def exists(pg):
    try: os.killpg(pg,0); return True
    except ProcessLookupError: return False
# Wrapper forks a descendant which is reparented when wrapper exits on TERM.
childcode='import os,time,signal; signal.signal(signal.SIGTERM,signal.SIG_IGN); print(os.getpid(),flush=True); time.sleep(120)'
wrapper='import subprocess,sys,time; subprocess.Popen([sys.executable,"-c",sys.argv[1]]); time.sleep(120)'
p=subprocess.Popen([sys.executable,'-c',wrapper,childcode],stdout=subprocess.PIPE,start_new_session=True)
desc=int(p.stdout.readline())
try:
    print('before',group(p.pid),flush=True)
    os.killpg(p.pid,signal.SIGTERM); print('wrapper exit',p.wait(5),flush=True)
    print('after TERM',group(p.pid),'pgid exists',exists(p.pid),'EOF ready',bool(select.select([p.stdout],[],[],0)[0]),flush=True)
    os.killpg(p.pid,signal.SIGKILL)
    assert select.select([p.stdout],[],[],5)[0] and p.stdout.read()==b''
    print('after KILL EOF',group(p.pid),'pgid exists',exists(p.pid),flush=True)
    assert group(p.pid)==[(desc,'Z',os.getpid())] and exists(p.pid)
    os.killpg(p.pid,signal.SIGKILL)
    print('second KILL',group(p.pid),'pgid exists',exists(p.pid),flush=True)
    print('reaped',os.waitpid(desc,0),'pgid exists',exists(p.pid),flush=True)
    assert not exists(p.pid)
finally:
    if exists(p.pid): os.killpg(p.pid,signal.SIGKILL)
    try: os.waitpid(desc,0)
    except ChildProcessError: pass

# A child that creates a new session and closes its stream can survive both
# parent PGID absence and stdout EOF; this is not a claim about Webots.
wrapper2='import subprocess,sys,time; p=subprocess.Popen([sys.executable,"-c","import time; time.sleep(120)"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True); print(p.pid,flush=True); time.sleep(120)'
p=subprocess.Popen([sys.executable,'-c',wrapper2],stdout=subprocess.PIPE,start_new_session=True)
desc=int(p.stdout.readline())
try:
    os.killpg(p.pid,signal.SIGTERM); p.wait(5)
    assert p.stdout.read()==b'' and not exists(p.pid)
    os.kill(desc,0)
    print('detached case: old group absent, EOF, descendant alive',desc,flush=True)
finally: os.kill(desc,signal.SIGKILL); os.waitpid(desc,0)
