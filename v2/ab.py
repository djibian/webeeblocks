import os,subprocess,signal,resource,collections
from pathlib import Path
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
for mode in ('group','wrapper','engine'):
    results=collections.Counter()
    for failure in ['ok']*12+['fault','hang']:
        p=subprocess.Popen(['./webots',failure],start_new_session=True,env=dict(os.environ, HOME=str(Path.cwd())),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        a,b,c=p.stdout.readline().split()
        assert a=='ready' and int(b)==p.pid
        os.kill({'group':-p.pid,'wrapper':p.pid,'engine':int(c)}[mode],signal.SIGTERM)
        try: lines=p.communicate(timeout=.7)[0]
        except subprocess.TimeoutExpired:
            os.killpg(p.pid,signal.SIGKILL)
            lines=p.communicate()[0]
        lines='\n'.join({'engine sender '+str(os.getpid()):'harness','engine sender '+str(p.pid):'launcher'}.get(l,l) for l in lines.splitlines())
        results[failure,p.returncode,tuple(sorted(l for l in lines.splitlines() if not l.startswith('./webots:')))]+=1
    print(mode,results)
