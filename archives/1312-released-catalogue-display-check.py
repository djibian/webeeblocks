#!/usr/bin/env python3
"""Archived, read-only #1312 catalogue presentation witness. No imports of app code."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

RELEASE_SHA = "50ddf3691886285b55b92f9360b96e2462635a2eb116ce571782f4420fbe9f52"
RELEASE_SOURCE = "3d9073af4c8a2b2533a091ce09dab12a5b971046"
CATALOGUE_SHA = "fa49b8c78a6ccb8d8f13a8fcb6e3fdb5c02b27299428f105c70fe9efd4cfdf9f"
BLOBS = ("c1500f9af8fc5b966973f58d0c20c9960ee7033d",
         "a5aa0d0f7c78e020712bb1137ff7814ec5038fb3",
         "5bf8667a742fee1ddccf87b5b912e538a16409b5")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def verified_text(path, blob):
    b = Path(path).read_bytes()
    assert hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest() == blob
    return b.decode("utf-8")

def literal(source, name):
    matches = [node for node in ast.parse(source).body
               if isinstance(node, ast.Assign) and len(node.targets) == 1
               and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name]
    assert len(matches) == 1
    return ast.literal_eval(matches[0].value)

def project(meta, menu, names, counts):
    labels, lengths = map(tuple, zip(*menu))
    if (labels != names or lengths != counts or len(labels) != 8
            or len(set(labels)) != 8 or any(type(n) is not str or not n.strip() for n in labels)):
        raise ValueError("metadata disagree")
    got = meta.get("variant_counts")
    ids = meta.get("course_ids")
    if (type(got) is not list or any(type(n) is not int for n in got)
            or tuple(got) != lengths or type(ids) is not list
            or any(type(i) is not str or not i for i in ids)
            or len(ids) != sum(lengths) or len(set(ids)) != len(ids)):
        raise ValueError("inventory disagree")
    return {"names": list(labels), "counts": list(lengths)}

def main(package, linux, windows, display):
    b = Path(package).read_bytes()
    assert sha(b) == RELEASE_SHA
    with zipfile.ZipFile(package) as z:
        assert z.testzip() is None
        assert z.read("SOURCE_SHA").decode().strip() == RELEASE_SOURCE
        raw = z.read("COURSES.json")
        assert sha(raw) == CATALOGUE_SHA
        entry = [x for x in z.read("MANIFEST.sha256").decode().splitlines() if x.endswith("COURSES.json")]
        assert len(entry) == 1 and entry[0].split()[0] == CATALOGUE_SHA
    meta = json.loads(raw)
    linux_text, windows_text, display_text = (verified_text(p,h) for p,h in zip((linux,windows,display),BLOBS))
    args = (literal(linux_text,"LESSON_MENU"), literal(windows_text,"NAMES"), literal(windows_text,"COUNTS"))
    result = project(meta,*args)
    expected = json.loads(re.search(r'<script type="application/json" id="catalog">(.*?)</script>',display_text,re.S).group(1))
    assert result == expected and set(result) == {"names","counts"}
    serialized = json.dumps(result,ensure_ascii=False)
    assert all(i not in serialized and i not in display_text for i in meta["course_ids"])
    cases=[]
    a=copy.deepcopy(meta);a["variant_counts"][3],a["variant_counts"][4]=a["variant_counts"][4],a["variant_counts"][3];cases.append((a,args))
    a=copy.deepcopy(meta);a["course_ids"].pop();cases.append((a,args))
    a=copy.deepcopy(meta);a["course_ids"][1]=a["course_ids"][0];cases.append((a,args))
    menu,names,counts=args
    swapped=list(counts);swapped[3],swapped[4]=swapped[4],swapped[3];cases.append((meta,(menu,names,tuple(swapped))))
    cases.append((meta,(menu,("autre",)+names[1:],counts)))
    for a,h in cases:
        try:
            project(a,*h)
        except ValueError:
            pass
        else:
            raise AssertionError("altered inventory unexpectedly accepted")
    a=copy.deepcopy(meta);a["private_test"]="NE_PAS_EXPORTER"
    assert project(a,*args)==result
    print(json.dumps({"match_release_current_display":True,"projection_sha256":sha(serialized.encode()),
                      "fields":sorted(result),"choices":sum(result["counts"]),"labels":len(result["names"]),
                      "internal_values_absent":len(meta["course_ids"]),"refusals":len(cases),"extraneous_omitted":True}))

if __name__ == "__main__":
    main(*sys.argv[1:])
