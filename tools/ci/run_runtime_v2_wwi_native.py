#!/usr/bin/env python3
"""Retire the real Runtime v2 WWI witness after its terminal observation."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from grand_prix_u_log_capture import (
    NativeLogCapture, stop_groups, owned_process_group_state,
    require_no_terminal_crash, require_no_fatal_exit_statuses,
)

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "ci-artifacts/runtime-v2-webots"
EVENTS = ART / "browser-events.jsonl"
LOG = ART / "native-retirement.log"
SEAL = ART / "retirement.json"
PREFIX = "WEBEEBLOCKS_RUNTIME_V2 "
TX = PREFIX + "REQUEST 41 LAND"
RX = PREFIX + "RESPONSE 41 OK"

def terminal(events, native):
    # The HTTP server appends/fsyncs before returning 204. This observation
    # does not claim the browser received that response. No new WWI request.
    if not events or not events.endswith(b"\n"):
        return None
    try:
        rows = [json.loads(line) for line in events.splitlines()]
    except (ValueError, UnicodeError, RecursionError):
        return None
    if any(not isinstance(row, dict) for row in rows):
        return None
    if any(type(row.get("seq")) is not int or row["seq"] != index
           for index, row in enumerate(rows)):
        return None
    if any(r.get("event") in ("ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION")
           for r in rows):
        return None
    if rows[-1].get("event") != "DONE" or sum(r.get("event") == "DONE" for r in rows) != 1:
        return None
    tx = [(i,r.get("detail")) for i,r in enumerate(rows) if r.get("event") == "WWI_TX"]
    rx = [(i,r.get("detail")) for i,r in enumerate(rows) if r.get("event") == "WWI_RX"]
    reset = [i for i,r in enumerate(rows) if r.get("event") == "SPEED_RESET_OK"]
    if (not tx or not rx or len(reset) != 1 or tx[-1][1] != TX or rx[-1][1] != RX
            or not tx[-1][0] < rx[-1][0] < reset[0] < len(rows)-1):
        return None
    # Only complete native lines are eligible at the trigger.
    lines = native[:native.rfind(b"\n")+1].decode("utf-8", errors="replace").splitlines()
    responses = [line for line in lines if line.startswith(PREFIX + "RESPONSE ")]
    traces = [line for line in lines if line.startswith(PREFIX + "TRACE ")]
    if not responses or responses[-1] != RX or responses.count(RX) != 1:
        return None
    if not traces or traces[-1] != PREFIX + "TRACE LAND stop=1":
        return None
    if lines.index(RX) <= max(i for i,line in enumerate(lines) if line == traces[-1]):
        return None
    if type(rows[-1].get("wall_ms")) is not int:
        return None
    return {"seq": rows[-1]["seq"], "wall_ms": rows[-1]["wall_ms"]}

def read_events():
    return EVENTS.read_bytes() if EVENTS.exists() else b""

def timeout(signum, frame):
    raise TimeoutError("original outer 300s containment expired")

def require_clean_native(path):
    require_no_terminal_crash(path)
    native = path.read_bytes()
    # Live observation uses only complete lines. After EOF a truncated
    # protocol record must not disappear behind the last complete ACK.
    tail = native.rsplit(b"\n", 1)[-1]
    prefix = PREFIX.encode("ascii")
    if tail and (tail.startswith(prefix) or prefix.startswith(tail)):
        raise RuntimeError("incomplete protocol record in closed native output")
    decoded = native.decode("utf-8", errors="replace")
    if any(s in decoded for s in ("XIO:  fatal IO error", "X11 connection broke",
                                  "controller crashed", "Starts the <generic> controller instead.",
                                  "controller exited with status:", PREFIX + "FATAL", "ERROR:")):
        raise RuntimeError("contradictory retirement output (not a SIGSEGV attribution)")
    return native


def main():
    ART.mkdir(parents=True, exist_ok=True)
    if any(p.exists() for p in (EVENTS, LOG, SEAL)):
        raise RuntimeError("stale WWI native evidence")
    if not os.environ.get("DISPLAY"):
        raise RuntimeError("outer Xvfb required")
    signal.signal(signal.SIGTERM, timeout)
    capture = NativeLogCapture(LOG)
    proc = None
    trigger = None
    evidence = {"strict_retirement": False, "stdout_eof": False}
    started = time.monotonic()
    try:
        try:
            with capture:
                proc = subprocess.Popen(
                    ["webots", "--stdout", "--stderr", "--batch",
                     "--mode=realtime", "--no-rendering",
                     str(ROOT / "worlds/crazyflie_runtime_v2.wbt")],
                    stdout=capture, stderr=subprocess.STDOUT,
                    cwd=ROOT, start_new_session=True)
                try:
                    while True:
                        if proc.poll() is not None:
                            raise RuntimeError("launcher exited before terminal observation")
                        # Do not stop on browser errors: preserve the original
                        # observation horizon for a possibly late native ACK.
                        trigger = terminal(read_events(), LOG.read_bytes())
                        if trigger is not None:
                            evidence["trigger"] = trigger
                            evidence["trigger_elapsed_s"] = time.monotonic() - started
                            break
                        time.sleep(.1)
                finally:
                    evidence["before_term"] = proc.poll()
                    normal = trigger is not None and proc.poll() is None
                    try:
                        stop_groups([proc], via_launcher=normal)
                        require_no_fatal_exit_statuses([proc])
                        evidence["strict_retirement"] = normal and proc.returncode == 0
                    finally:
                        evidence["launcher_exit"] = proc.returncode
                        evidence["group"] = owned_process_group_state(proc.pid)
        finally:
            capture.finish()
            evidence["stdout_eof"] = True
        native = require_clean_native(LOG)
        if not (evidence["strict_retirement"] and evidence["stdout_eof"]
                and evidence["group"]["status"] == "empty"
                and terminal(read_events(), native) == trigger):
            raise RuntimeError("closed native or terminal event evidence unproven")
        evidence["post_retirement_terminal"] = trigger
    finally:
        evidence["total_elapsed_s"] = time.monotonic() - started
        SEAL.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
        sys.stdout.buffer.write(LOG.read_bytes())
        sys.stdout.buffer.flush()
    print("STRICT_WWI_RETIREMENT " + json.dumps(evidence, sort_keys=True), flush=True)

def verify_retirement(root):
    """Bind the final archive after the container/event server has stopped."""
    seal = json.loads((root / "retirement.json").read_text())
    final = terminal((root / "browser-events.jsonl").read_bytes(),
                     require_clean_native(root / "native-retirement.log"))
    if not ((root / "exit-code.txt").read_text().strip() == "0"
            and seal["strict_retirement"] is True and seal["stdout_eof"] is True
            and type(seal["launcher_exit"]) is int and seal["launcher_exit"] == 0
            and seal["before_term"] is None
            and seal["group"] == {"status": "empty", "members": [], "evidence": "kernel-pgid-esrch"}
            and final is not None
            and final == seal["trigger"] == seal["post_retirement_terminal"]):
        raise RuntimeError("final WWI retirement evidence unproven")
    print("PASS strict scoped WWI retirement", seal)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif sys.argv[1:] == ["--verify"]:
        verify_retirement(ART)
    else:
        raise SystemExit("invalid WWI native invocation")
