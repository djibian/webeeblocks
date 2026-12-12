"""Non-gate native aliasing contrast using the original R2025a APIs."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from tools.ci.grand_prix_u_log_capture import (
    NativeLogCapture, stop_groups, require_no_terminal_crash,
    require_no_fatal_exit_statuses,
)

ROOT=Path.cwd()
source=ROOT/"experiments/wwi-buffer-lifetime"
out=ROOT/"ci-artifacts/wwi-buffer-lifetime"
out.mkdir(parents=True,exist_ok=True)
home=Path(os.environ["WEBOTS_HOME"])
assert (home/"resources/version.txt").read_text().strip()=="R2025a"
production=ROOT/"controllers/crazyflie_runtime_v2"
subject=subprocess.check_output(["git","rev-parse","HEAD^"],text=True).strip()
assert subject=="620a664e354eb379279137b6e043b6f9e2251439"
report={"engine":"R2025a","subject":subject,"experiment":os.environ.get("GITHUB_SHA"),"arms":{},
        "broker_sha256":hashlib.sha256((production/"file_broker_runtime.cpp").read_bytes()).hexdigest(),
        "scope":"actual shared production adapter, inert supervisor, not mission or decision qualification"}
for arm in ("legacy","product"):
    folder=out/arm
    folder.mkdir()
    ctl=folder/"controllers/wwi_probe"
    ctl.mkdir(parents=True)
    shutil.copyfile(source/"wwi_probe.cpp",ctl/"wwi_probe.cpp")
    for name in ("file_broker_runtime.cpp","file_broker_c.h"):
        shutil.copyfile(production/name,ctl/name)
    (ctl/"Makefile").write_text("CXX_SOURCES = wwi_probe.cpp file_broker_runtime.cpp\nUSE_C_API = true\ninclude $(WEBOTS_HOME)/resources/Makefile.include\n")
    with (folder/"build.log").open("w") as log:
        subprocess.run(["make","-C",str(ctl)],stdout=log,stderr=subprocess.STDOUT,check=True)
    # The generic window's native plugin calls receive_text in step_begin,
    # before the new step data arrive. Use an HTML-only window like the product.
    window=folder/"plugins/robot_windows/wwi_probe"
    window.mkdir(parents=True)
    (window/"wwi_probe.html").write_text("<!doctype html><title>WWI API contrast</title>")
    (folder/"worlds").mkdir()
    world=folder/"worlds/probe.wbt"
    world.write_text('#VRML_SIM R2025a utf8\nWorldInfo { basicTimeStep 8 }\nViewpoint { }\nRobot { name "Probe" controller "wwi_probe" window "wwi_probe" supervisor TRUE }\n')
    env=dict(os.environ,WWI_EXPERIMENT_DIR=str(folder),WWI_EXPERIMENT_ARM=arm)
    # Keep private root-owned XDG directories out of uploaded evidence.
    private=Path(tempfile.mkdtemp(prefix="wwi-native-profile-"))
    for key,name in (("XDG_CONFIG_HOME","config"),("XDG_CACHE_HOME","cache"),("XDG_RUNTIME_DIR","runtime")):
        path=private/name
        path.mkdir(mode=0o700)
        env[key]=str(path)
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    capture=NativeLogCapture(folder/"webots.log")
    with capture,(folder/"node.log").open("w") as log:
        p=subprocess.Popen(["xvfb-run","-a",str(home/"webots"),"--batch","--stdout","--stderr","--mode=fast","--minimize","--no-rendering",f"--port={port}",str(world)],env=env,stdout=capture,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            until=time.monotonic()+35
            while not (folder/"prime-ready").exists():
                if p.poll() is not None or time.monotonic()>until:raise RuntimeError("native startup not established")
                time.sleep(.025)
            subprocess.run(["node",str(source/"probe.js"),str(port),str(folder)],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=65)
            if p.poll() is not None: raise RuntimeError("premature native engine exit")
        finally:
            stop_groups([p],term_timeout=10)
    capture.finish()
    require_no_fatal_exit_statuses([p]);require_no_terminal_crash(folder/"webots.log")
    native=(folder/"webots.log").read_text(errors="replace")
    assert "PRIMED 513" in native and "FLUSH_RETURN" in native and "EXPERIMENT_ERROR" not in native
    rows=re.findall(r"^RX (first|second) (.*)$",native,re.M)
    ids=[int(m.group(1)) for _,line in rows if (m:=re.match(r"WEBEEBLOCKS_RUNTIME_V2 REQUEST 200000000([1-4])(?: |$)",line))]
    report["arms"][arm]={"rows":rows,"ids":ids,"log_sha256":hashlib.sha256((folder/"webots.log").read_bytes()).hexdigest()}
    print(arm,report["arms"][arm],flush=True)
report["exact_historical_signature"]=(report["arms"]["legacy"]["ids"]==[1,4,3,4] and report["arms"]["product"]["ids"]==[1,2,3,4])
(out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps(report,indent=2))
if not report["exact_historical_signature"]: sys.exit(3)
