#!/usr/bin/env python3
"""Read-only ordinal availability contrast; no simulator/controller imports."""
import ast, hashlib, json, sys
from pathlib import Path
PINS={'windows':'a5aa0d0f7c78e020712bb1137ff7814ec5038fb3','linux':'c1500f9af8fc5b966973f58d0c20c9960ee7033d'}
def read(path,kind):
    data=Path(path).read_bytes()
    assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==PINS[kind]
    return ast.parse(data.decode())
def literal(tree,name):
    nodes=[n for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==name]
    assert len(nodes)==1
    return ast.literal_eval(nodes[0].value)
def isolated(tree,names,env):
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes}==set(names)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<pinned documentary ordinal functions>','exec'),env)
    return env
def rejected(fn,*args):
    try:fn(*args)
    except ValueError:return True
    raise AssertionError('unexpected acceptance')
def main(windows,linux):
    w,l=read(windows,'windows'),read(linux,'linux')
    counts=literal(w,'COUNTS'); names=literal(w,'NAMES'); menu=literal(l,'LESSON_MENU')
    assert tuple(counts)==tuple(n for _,n in menu)
    assert tuple(names)==tuple(n for n,_ in menu)
    win=isolated(w,{'selection','refuse'},{'COUNTS':counts})['selection']
    seen=[]
    for a,count in enumerate(counts,1):
        for v in range(1,count+1):
            index=win(a,v)
            assert index==len(seen) and win(a,v,20,index)==index
            assert rejected(win,a,v,20,(index+1)%35)
            seen.append((a,v))
    assert len(seen)==35
    bad=[(0,1),(9,1),(True,1),(1,True),(1,0),(1,2),(1,1.0),('1',1),(1,'1'),(8,13)]
    for args in bad:rejected(win,*args)
    for fps in (0,61,True,20.0):rejected(win,1,1,fps)
    # This is explicitly a synthetic admission provider, not the native authority.
    denied={(1,1),(4,2),(8,12)}
    calls=[]
    def fake(a,v):
        calls.append((a,v))
        if (a,v) in denied:raise ValueError('synthetic unavailable')
        return object()
    env=isolated(l,{'admitted_variants','active_progression_activities'},{'LESSON_MENU':menu,'selected_course':fake})
    available={a:env['admitted_variants'](a) for a in range(1,9)}
    assert calls==seen
    assert {(a,v) for a,vs in available.items() for v in vs}==set(seen)-denied
    assert env['active_progression_activities']()==tuple(range(2,9))
    assert all(env['admitted_variants'](a)==() for a in (0,9,True,1.0,'1'))
    # A provider failure is not an ordinary lack of availability.
    def unknown(*_):raise RuntimeError('synthetic unknown provider state')
    env['selected_course']=unknown
    try:env['admitted_variants'](1)
    except RuntimeError:pass
    else:raise AssertionError('unexpected suppression of uncertainty')
    # Existing Windows ordinal validator is independent of synthetic availability.
    assert all(win(a,v)==seen.index((a,v)) for a,v in denied)
    print(json.dumps({'pinned_blobs':PINS,'windows_nominal_pairs':len(seen),'inconsistent_index_refusals':len(seen),'invalid_ordinal_refusals':len(bad),'invalid_fps_refusals':4,'linux_synthetic_available':sum(map(len,available.values())),'linux_synthetic_removed':sorted(denied),'linux_empty_activity_omitted':True,'unknown_provider_failure_propagates':True,'windows_ordinals_not_admission':True,'native_admission_exercised':False},ensure_ascii=False))
if __name__=='__main__':main(*sys.argv[1:])
