#!/usr/bin/env python3
"""Read-only generic package integrity/catalogue preflight contrast. Never run package code."""
import ast,copy,hashlib,json,re,sys,tempfile,zipfile
from pathlib import Path
SOURCE_BLOB='a5aa0d0f7c78e020712bb1137ff7814ec5038fb3'
ZIP_SHA='50ddf3691886285b55b92f9360b96e2462635a2eb116ce571782f4420fbe9f52'
RELEASE_SOURCE='3d9073af4c8a2b2533a091ce09dab12a5b971046'
def sha(data): return hashlib.sha256(data).hexdigest()
def main(package,source):
    src=Path(source).read_bytes()
    assert hashlib.sha1(b'blob '+str(len(src)).encode()+b'\0'+src).hexdigest()==SOURCE_BLOB
    tree=ast.parse(src)
    counts=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='COUNTS'))
    names={'refuse','sha256','reparse','within','checked_file','verify_package'}
    functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in functions}==names
    env={'hashlib':hashlib,'re':re,'json':json,'COUNTS':counts}
    exec(compile(ast.Module(body=functions,type_ignores=[]),'<pinned package integrity helpers>','exec'),env)
    verify=env['verify_package']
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
        got,meta=verify(root)
        assert got==RELEASE_SOURCE and len(meta['course_ids'])==35
        manifest=root/'MANIFEST.sha256';catalogue=root/'COURSES.json'
        m0=manifest.read_bytes();c0=catalogue.read_bytes()
        files=sum(1 for p in root.rglob('*') if p.is_file())
        refusals=[]
        def refusal(label):
            try:verify(root)
            except ValueError as e:refusals.append([label,str(e)]);return
            raise AssertionError('unexpected acceptance '+label)
        # Metadata only mutations on temporary extracted copy.
        catalogue.write_bytes(c0+b' ');refusal('unmanifested content change');catalogue.write_bytes(c0)
        extra=root/'NEUTRAL-UNMANIFESTED.txt';extra.write_text('neutral');refusal('extra file');extra.unlink()
        for label,mutation in [('wrong count',lambda m:m['variant_counts'].__setitem__(0,2)),
                               ('duplicate identity',lambda m:m['course_ids'].__setitem__(1,m['course_ids'][0])),
                               ('missing identity',lambda m:m['course_ids'].pop())]:
            alter=copy.deepcopy(meta);mutation(alter)
            c=json.dumps(alter,ensure_ascii=False).encode()
            catalogue.write_bytes(c)
            old_digest=sha(c0).encode();new_digest=sha(c).encode()
            assert m0.count(old_digest+b'  COURSES.json')==1
            manifest.write_bytes(m0.replace(old_digest+b'  COURSES.json',new_digest+b'  COURSES.json'))
            refusal(label+' (consistent synthetic manifest)')
            manifest.write_bytes(m0);catalogue.write_bytes(c0)
        assert verify(root)==(got,meta)
        assert sha(Path(package).read_bytes())==ZIP_SHA
        print(json.dumps({'source_blob':SOURCE_BLOB,'release_zip_sha256':ZIP_SHA,'exact_package_verifier_pass':True,'source_sha':got,'verified_files_including_manifest':files,'activities':len(meta['variant_counts']),'identities':len(meta['course_ids']),'refusals':refusals,'restored_original_pass':True,'native_world_or_control_executed':False,'platform':'Linux filesystem; Windows reparse semantics not qualified'},ensure_ascii=False))
if __name__=='__main__':main(*sys.argv[1:])
