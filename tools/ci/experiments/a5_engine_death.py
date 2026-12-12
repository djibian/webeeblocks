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
        orig_stop(children,term_timeout=term_timeout)
    except BaseException as exc:
        emit('retirement_refused',error=repr(exc),direct_poll=p.poll(),group=rows(pg))
        raise
    finally:
        stop.set();t.join();os.killpg=orig_killpg
        emit('retirement_end',direct_poll=p.poll(),group=rows(pg),kernel=owned_process_group_state(pg))

runner.stop_groups=retire
# This is a negative lifecycle witness only. No flight or mission result.
# The unchanged runner reaches actual READY, then the WWI invocation is
# deliberately replaced by a fatal engine-only SIGKILL. Capture adoption
# before the unchanged group cleanup. The runner must refuse, never seal.
original_popen=subprocess.Popen
original_run=subprocess.run
owned=None
def popen(*args, **kwargs):
    global owned
    p=original_popen(*args,**kwargs)
    if args and isinstance(args[0],list) and str(HOME/'webots') in args[0]:
        if owned is not None: raise RuntimeError('duplicate owned launcher')
        owned=p
    return p

def inject(*args,**kwargs):
    if not args or args[0][0]!='node':
        return original_run(*args,**kwargs)
    if owned is None or owned.poll() is not None:
        raise RuntimeError('no live owned launcher at READY')
    before=rows(owned.pid)
    engine=[r for r in before if r.get('exe')==str(HOME/'bin/webots-bin')]
    if len(engine)!=1 or len(before)<4:
        raise RuntimeError('native topology not established')
    emit('injected_engine_death',pid=engine[0]['pid'],group=before,signal=9)
    os.kill(engine[0]['pid'],signal.SIGKILL)
    limit=time.monotonic()+2
    while time.monotonic()<limit:
        emit('before_cleanup',group=rows(owned.pid),direct_poll=owned.poll())
        time.sleep(.05)
    raise RuntimeError('intentional engine death before mission: must refuse')
subprocess.Popen=popen
subprocess.run=inject
assert hashlib.sha256(PROJECT.read_bytes()).hexdigest()==os.environ['PROJECT_SHA']
try:
    runner.run_native(HOME,os.environ.copy(),5,5,PROJECT)
except Exception as e:
    emit('runner_refused',error=repr(e))
else:
    raise RuntimeError('incorrect seal on injected engine death')
finally:
    subprocess.Popen=original_popen
    subprocess.run=original_run
    base=runner.OUT/'route-a5-v5-native'
    assert hashlib.sha256((base/'world.wbt').read_bytes()).hexdigest()==os.environ['WORLD_SHA']
    assert (base/'pupil-project.wbb').read_bytes()==PROJECT.read_bytes()
assert 'injected_engine_death' in LOG.read_text()
print('NON-GATE negative: runner refused intentional engine death; inspect group evidence.')
