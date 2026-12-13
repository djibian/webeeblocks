import hashlib, json, os, shutil, subprocess, time
from pathlib import Path
root = Path.cwd()
sdk = Path(os.environ["WEBOTS_HOME"])
assert (sdk / "resources/version.txt").read_text().strip() == "R2025a"
env = dict(os.environ)
env["PATH"] = os.pathsep.join(map(str, (sdk/"msys64/mingw64/bin", sdk/"msys64/usr/bin", env["PATH"])))
make = str(sdk/"msys64/usr/bin/make.exe")
objdump = str(sdk/"msys64/mingw64/bin/objdump.exe")
evidence = root/"runtime-c-windows-evidence"
evidence.mkdir(exist_ok=True)
controllers = root/"controllers"
route = controllers/"grand_prix_route_flight"
shared = controllers/"crazyflie_runtime_v2/crazyflie_runtime_v2.c"
common = controllers/"grand_prix_u_flight/Makefile"
route_make = route/"Makefile"
header = route/"gp_route_takeoff_profile.h"
generated = route/"build/runtime_u.c"
snapshots = {}
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def build(label, clean=False, prepare=False):
    with (evidence/(label+".log")).open("w") as log:
        def run(args):
            subprocess.run(args,cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
        if clean:
            run([make,"-C",str(route),"clean"])
        if prepare:
            run([os.sys.executable,"tools/grand_prix/prepare_route_runtime.py"])
        run([make,"-C",str(route),"VERBOSE=1"])
def capture(label):
    folder = evidence/label
    folder.mkdir()
    objects = list(route.rglob("runtime_u.o"))+list(route.rglob("crazyflie_runtime_v2.o"))
    assert len(objects)==1, objects
    obj=objects[0]
    dep=obj.with_suffix(".d")
    binary=route/"grand_prix_route_flight.exe"
    assert dep.is_file() and binary.is_file()
    for source,name in ((obj,"runtime.o"),(dep,"runtime.d"),(binary,"controller.exe")):
        shutil.copyfile(source,folder/name)
    if generated.exists():
        shutil.copyfile(generated,folder/"runtime_u.c")
    for item in ("runtime.o","controller.exe"):
        for opts,kind in ((["-h"],"sections"),(["-drwC"],"disassembly"),(["-t"],"symbols"),(["-r"],"relocations")):
            with (folder/(item+"-"+kind+".txt")).open("wb") as out:
                subprocess.run([objdump,*opts,item],cwd=folder,env=env,stdout=out,stderr=subprocess.STDOUT,check=True,timeout=120)
    data=dict(object=str(obj.relative_to(root)),mtime=obj.stat().st_mtime_ns,object_sha=sha(obj),binary_sha=sha(binary),binary_size=binary.stat().st_size,dependency=dep.read_text(errors="replace"),generated=generated.exists())
    snapshots[label]=data
    (evidence/"snapshots.json").write_text(json.dumps(snapshots,indent=2))
    return data
def replace(path,old,new):
    content=path.read_text()
    assert content.count(old)==1,(str(path),old)
    path.write_text(content.replace(old,new),newline="\n")
build("baseline",True,True)
before=capture("baseline")
build("baseline-repeat",True,True)
repeat=capture("baseline-repeat")
replace(shared,'#include "../gp_route_takeoff_profile.h"','#include "gp_route_takeoff_profile.h"')
replace(common,'C_SOURCES = build/runtime_u.c','C_SOURCES = ../crazyflie_runtime_v2/crazyflie_runtime_v2.c')
replace(common,'GP_PREPARE_SCRIPT ?= ../../tools/grand_prix/prepare_u_runtime.py\n','')
replace(common,'-DWEBEEBLOCKS_GP_BROKER_FILTER $(GP_EXTRA_CFLAGS)','-DWEBEEBLOCKS_GP_BROKER_FILTER -DWEBEEBLOCKS_GP_U_COMPOSITION=1 $(GP_EXTRA_CFLAGS)')
replace(common,'build/runtime_u.c: $(GP_PREPARE_SCRIPT) $(GP_PREPARE_DEPENDENCIES) ../../tools/grand_prix/prepare_u_runtime.py ../crazyflie_runtime_v2/crazyflie_runtime_v2.c\n\tpython3 $(GP_PREPARE_SCRIPT)\n','')
replace(route_make,'GP_PREPARE_SCRIPT = ../../tools/grand_prix/prepare_route_runtime.py\n','')
replace(route_make,'-DWEBEEBLOCKS_GP_ROUTE_MODE -I../grand_prix_u_flight','-DWEBEEBLOCKS_GP_ROUTE_MODE -DWEBEEBLOCKS_GP_ROUTE_COMPOSITION=1 -I../grand_prix_u_flight')
generated.unlink(missing_ok=True)
build("direct",True)
after=capture("direct")
assert not after["generated"] and "gp_route_takeoff_profile.h" in after["dependency"]
build("noop")
noop=capture("noop")
assert noop["mtime"]==after["mtime"]
for label,path,previous in (("shared-touch",shared,noop),("header-touch",header,None)):
    previous=previous or snapshots["shared-touch"]
    original=sha(path)
    time.sleep(2.1)
    path.touch()
    build(label)
    result=capture(label)
    assert result["mtime"]>previous["mtime"] and sha(path)==original
    assert result["object_sha"]==after["object_sha"]
    assert not generated.exists()
comparison={label:{name:(evidence/a/name).read_bytes()==(evidence/b/name).read_bytes() for name in ("runtime.o","controller.exe")} for label,a,b in (("repeatability","baseline","baseline-repeat"),("direct","baseline","direct"))}
(evidence/"comparison.json").write_text(json.dumps(comparison,indent=2))
print(json.dumps(comparison))
assert all(all(x.values()) for x in comparison.values()), "Literal identity not established; examine retained bytes, COFF/PE metadata and repeatability"
print("PASS: literal repeatable direct Windows route build and dependency contrasts; not native mission qualification")
