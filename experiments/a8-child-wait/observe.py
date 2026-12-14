#!/usr/bin/env python3
"""Off-main diagnostic only: observe actual engine wait status from the host."""
import json
import os
from pathlib import Path
import re
import resource
import signal
import subprocess as sp
import sys
import time

OUT = Path(os.environ["WBB_TRACE_OUT"]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
TRACE_FLAGS = ["-f", "-ttt", "-e", "trace=wait4,waitid,kill,tgkill",
               "-e", "signal=SIGCHLD,SIGTERM,SIGSEGV,SIGABRT,SIGBUS,SIGILL,SIGFPE,SIGKILL"]
def tracer(pid, name):
    return sp.Popen(["sudo", "-n", "strace", *TRACE_FLAGS, "-p", str(pid),
                     "-o", str(OUT / (name + ".strace"))],
                    stdout=sp.DEVNULL, stderr=(OUT / (name + ".attach.log")).open("w"))
def status(pid):
    try:
        return Path(f"/proc/{pid}/status").read_text()
    except (OSError, ProcessLookupError):
        return ""
def tracer_pid(pid):
    match = re.search(r"^TracerPid:\s+(\d+)$", status(pid), re.M)
    return int(match.group(1)) if match else 0
def wait_attached(pid, trace):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if tracer_pid(pid):
            return True
        if trace.poll() is not None or not status(pid):
            break
        time.sleep(.05)
    return False
def finish_trace(trace):
    try:
        return trace.wait(timeout=20)
    except sp.TimeoutExpired:
        # The runner is disposable. Detach the observer, never signal Webots
        # through this diagnostic. A missing terminal trace is not success.
        trace.send_signal(signal.SIGINT)
        trace.wait(timeout=10)
        raise RuntimeError("trace did not finish with its observed parent")
def preflight():
    marker = OUT / "preflight-release"
    marker.unlink(missing_ok=True)
    child = r"""
import os, sys, time, signal, resource
from pathlib import Path
resource.setrlimit(resource.RLIMIT_CORE, (0,0))
until=time.monotonic()+30
while not Path(sys.argv[1]).exists():
    if time.monotonic()>until: raise RuntimeError("preflight not released")
    time.sleep(.02)
for sig in (0, signal.SIGTERM, signal.SIGSEGV):
    pid=os.fork()
    if pid==0:
        if sig: os.kill(os.getpid(), sig)
        os._exit(0)
    _,st=os.waitpid(pid,0)
    print(pid,st,os.waitstatus_to_exitcode(st),flush=True)
"""
    with (OUT / "preflight-status.txt").open("w") as log:
        proc = sp.Popen([sys.executable, "-c", child, str(marker)], stdout=log)
        trace = tracer(proc.pid, "preflight")
        if not wait_attached(proc.pid, trace):
            proc.terminate()
            proc.wait(timeout=5)
            raise RuntimeError("host parent attach failed")
        marker.touch()
        if proc.wait(timeout=35) or finish_trace(trace):
            raise RuntimeError("preflight parent/tracer failed")
    raw = (OUT / "preflight.strace").read_text(errors="replace")
    observed = (OUT / "preflight-status.txt").read_text().splitlines()
    assert [int(line.split()[-1]) for line in observed] == [0, -15, -11], observed
    # Require actual *wait* decoding, not merely a signal-delivery line.
    for sig in ("SIGTERM", "SIGSEGV"):
        assert any(sig in line and ("WTERMSIG" in line or "si_status=" in line)
                   for line in raw.splitlines()), (sig, raw)
    assert any("WEXITSTATUS" in line and "== 0" in line for line in raw.splitlines()), raw

def snapshot(cid):
    try:
        result = sp.run(["docker", "top", cid, "-eo", "pid,ppid,comm,args"],
                        capture_output=True, text=True, timeout=5)
    except (sp.TimeoutExpired, OSError):
        return []
    if result.returncode:
        return []
    rows = []
    for line in result.stdout.splitlines()[1:]:
        fields = line.strip().split(None, 3)
        if len(fields) != 4 or not fields[0].isdigit():
            continue
        pid = int(fields[0])
        st = status(pid)
        ns = re.search(r"^NSpid:\s+(.+)$", st, re.M)
        try:
            exe = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            exe = None
        rows.append(dict(pid=pid, ppid=int(fields[1]), comm=fields[2],
                         args=fields[3], nspid=ns.group(1).split() if ns else [],
                         exe=exe, tracer=tracer_pid(pid)))
    return rows

def main():
    preflight()
    cidfile = OUT / "container.cid"
    cidfile.unlink(missing_ok=True)
    env = dict(os.environ, WBB_TRACE_CIDFILE=str(cidfile))
    with (OUT / "campaign.log").open("w") as campaign, (OUT / "processes.jsonl").open("w") as inventory:
        trial = sp.Popen(["bash", "../harness/tools/ci/run_grand_prix_native_campaign.sh"],
                         env=env, stdout=campaign, stderr=sp.STDOUT)
        traces = {}
        attached = set()
        last = None
        while trial.poll() is None:
            rows = snapshot(cidfile.read_text().strip()) if cidfile.exists() else []
            # docker top limits the candidates to the experiment container.
            # /proc exe may be inaccessible across Docker users; comm and the
            # actual argv must independently agree in that case.
            identity = [(x["pid"], x["ppid"], x["comm"], x["args"], x["nspid"], x["exe"]) for x in rows]
            if identity != last:
                inventory.write(json.dumps(dict(wall_ns=time.time_ns(), rows=rows)) + "\n")
                inventory.flush()
                last = identity
            for row in rows:
                pid = row["pid"]
                is_engine = row["comm"] == "webots-bin" and (
                    (row["exe"] or "").endswith("/webots-bin")
                    or "/webots-bin" in row["args"])
                if is_engine and pid not in traces:
                    # Only attach to the native engine, not launcher, test
                    # probe, Docker init, X server, or unrelated processes.
                    traces[pid] = tracer(pid, "engine-" + str(pid))
                    if wait_attached(pid, traces[pid]):
                        attached.add(pid)
                    inventory.write(json.dumps(dict(wall_ns=time.time_ns(),
                                                    engine_attach=pid, confirmed=pid in attached)) + "\n")
                    inventory.flush()
            time.sleep(.25)
        rc = trial.wait()
        outcomes = {str(pid): finish_trace(trace) for pid,trace in traces.items()}
    summary = dict(campaign_exit=rc, engine_pids=list(traces), attached=sorted(attached), trace_exit=outcomes)
    (OUT / "observer-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary, flush=True)
    # A missing observer is a diagnostic failure; never advertise this as
    # equivalent to uninstrumented native coverage or a decision Gate.
    if rc or len(attached) != 1 or any(outcomes.values()):
        return 1
    return 0
if __name__ == "__main__":
    sys.exit(main())
