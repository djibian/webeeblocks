#!/usr/bin/env python3
"""Read-only ordinal-to-package-resource resolution contrast. Never interpret resources."""
import ast,hashlib,sys,tempfile,zipfile,json
from pathlib import Path
SOURCE_BLOB='a5aa0d0f7c78e020712bb1137ff7814ec5038fb3'
ZIP_SHA='50ddf3691886285b55b92f9360b96e2462635a2eb116ce571782f4420fbe9f52'
def sha(data):return hashlib.sha256(data).hexdigest()
def main(package,source):
    src=Path(source).read_bytes()
    assert hashlib.sha1(b'blob '+str(len(src)).encode()+b'\0'+src).hexdigest()==SOURCE_BLOB
    t=ast.parse(src)
    def literal(name):
        return ast.literal_eval(next(n.value for n in t.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==name))
    counts=literal('COUNTS')
    names={'refuse','reparse','within','checked_file','selection'}
    funcs=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in funcs}==names
    # Compile ONLY the three path-construction/resolution assignments.
    # Do NOT run the subsequent file content/scene validation.
    original=next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name=='canonical_world')
    prefix=original.body[:3]
    assert [n.targets[0].id for n in prefix if isinstance(n,ast.Assign)]==['stem','path','view']
    suffix=ast.parse('return path, view').body[0]
    wrapper=ast.FunctionDef(name='resolve_pair_only',args=original.args,body=prefix+[suffix],decorator_list=[])
    env={'COUNTS':counts,'WINDOW':literal('WINDOW'),'Path':Path}
    exec(compile(ast.fix_missing_locations(ast.Module(body=funcs+[wrapper],type_ignores=[])),'<pinned generic file-resolution fragment>','exec'),env)
    assert sha(Path(package).read_bytes())==ZIP_SHA
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)/'package';root.mkdir()
        with zipfile.ZipFile(package) as z:
            seen=set()
            for item in z.infolist():
                parts=item.filename.rstrip('/').split('/')
                assert all(x not in ('','.','..') and ':' not in x and '\\' not in x for x in parts)
                assert item.filename.casefold() not in seen;seen.add(item.filename.casefold())
                assert (item.external_attr>>16)&0o170000 != 0o120000
            assert z.testzip() is None
            z.extractall(root)
        choose=env['selection'];resolve=env['resolve_pair_only']
        paths=set();pairs=[]
        for a,count in enumerate(counts,1):
            for v in range(1,count+1):
                i=choose(a,v);pair=resolve(root,i,None)
                assert len(set(pair))==2 and all(p not in paths for p in pair)
                paths.update(pair);pairs.append(pair)
        assert len(pairs)==35 and len(paths)==70
        refusals=[]
        def refusal(n,i):
            try:resolve(root,i,None)
            except ValueError as e:refusals.append([n,str(e)]);return
            raise AssertionError('unexpected acceptance '+n)
        for label,p in zip(('first resource','companion resource'),pairs[0]):
            save=p.with_name(p.name+'.neutral-test-backup')
            p.rename(save)
            refusal(label+' missing',0)
            p.symlink_to(save)
            refusal(label+' redirected',0)
            p.unlink();save.rename(p)
            assert resolve(root,0,None)==pairs[0]
        assert all(resolve(root,i,None)==pair for i,pair in enumerate(pairs))
        assert sha(Path(package).read_bytes())==ZIP_SHA
        print(json.dumps({'main_source_blob':SOURCE_BLOB,'release_zip_sha256':ZIP_SHA,'ordinal_pairs':len(pairs),'distinct_existing_resource_paths':len(paths),'refusals':refusals,'restored_all_pairs':True,'resource_content_interpreted':False,'native_admission_exercised':False,'platform':'Linux filesystem; Windows reparse semantics not qualified'},ensure_ascii=False))
if __name__=='__main__':main(*sys.argv[1:])
