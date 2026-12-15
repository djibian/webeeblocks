#!/usr/bin/env python3
"""Branch-only diagnostic: retire the real RESET replay after its final unsafe refusal."""
import hashlib
import json
import os
import re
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
ART = ROOT / "ci-artifacts/runtime-v2-reset"
EVENTS = ART / "browser-events.jsonl"
LOG = ART / "native-retirement.log"
SEAL = ART / "retirement.json"
PREFIX = 'WEBEEBLOCKS_RUNTIME_V2 '
EXPECTED_FATAL = PREFIX + 'FATAL unsafe attitude or action timeout'
ERROR_RESPONSE = re.compile(re.escape(PREFIX) + r'RESPONSE [1-9][0-9]* ERR UNSAFE_OR_TIMEOUT')
RESET_TRACE = PREFIX + 'TRACE RESET '


def terminal(events, native):
    if not events or not events.endswith(b'\n'):
        return None
    try:
        rows = [json.loads(line) for line in events.splitlines()]
    except (ValueError, UnicodeError, RecursionError):
        return None
    if any(type(r) is not dict or type(r.get('seq')) is not int or r['seq'] != i
           for i, r in enumerate(rows)):
        return None
    names = [r.get('event') for r in rows]
    if any(n in ('ERROR', 'WINDOW_ERROR', 'UNHANDLED_REJECTION') for n in names):
        return None
    milestones = ('NORMAL_FIRST_DONE', 'NORMAL_REPLAY_DONE', 'UNSAFE_FIRST_DONE', 'UNSAFE_REPLAY_DONE')
    if (names[-1:] != ['UNSAFE_REPLAY_DONE'] or any(names.count(n) != 1 for n in milestones)
            or [names.index(n) for n in milestones] != sorted(names.index(n) for n in milestones)
            or names.count('RESET_OK') != 3):
        return None
    if type(rows[-1].get('wall_ms')) is not int:
        return None
    lines = native[:native.rfind(b'\n')+1].decode('utf-8', errors='replace').splitlines()
    fatals = [(i, s) for i, s in enumerate(lines) if s.startswith(PREFIX + 'FATAL')]
    responses = [(i, s) for i, s in enumerate(lines) if s.startswith(PREFIX + 'RESPONSE ')]
    errs = [(i, s) for i, s in responses if ERROR_RESPONSE.fullmatch(s)]
    resets = [i for i, s in enumerate(lines) if s.startswith(RESET_TRACE)]
    if (len(fatals) != 2 or any(s != EXPECTED_FATAL for _, s in fatals)
            or len(errs) != 2 or len(resets) != 3 or not responses or responses[-1] != errs[-1]
            or not (fatals[0][0] < errs[0][0] < resets[-1] < fatals[1][0] < errs[1][0])):
        return None
    return {'seq': rows[-1]['seq'], 'wall_ms': rows[-1]['wall_ms'],
            'journal_sha256': hashlib.sha256(events).hexdigest(), 'last_response': errs[-1][1]}


def read_events():
    return EVENTS.read_bytes() if EVENTS.exists() else b""

def timeout(signum, frame):
    raise TimeoutError("original outer 300s containment expired")

def require_clean_native(path):
    require_no_terminal_crash(path)
    native = path.read_bytes()
    if not native.endswith(b"\n"):
        raise RuntimeError("incomplete closed RESET replay native record")
    decoded = native.decode("utf-8", errors="replace")
    if any(s in decoded for s in ("XIO:  fatal IO error", "X11 connection broke",
                                  "X connection to ", "controller crashed",
                                  "Starts the <generic> controller instead.",
                                  "controller exited with status:", "ERROR:")):
        raise RuntimeError("contradictory retirement output")
    # Two actual unsafe attitude/action refusals are the required negative
    # product oracle, not process crashes. terminal() binds each to native ERR.
    return native


def main():
    ART.mkdir(parents=True, exist_ok=True)
    if any(p.exists() for p in (EVENTS, LOG, SEAL)):
        raise RuntimeError("stale RESET replay native evidence")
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
                     "--mode=realtime",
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
        evidence["native_sha256"] = hashlib.sha256(native).hexdigest()
    finally:
        evidence["total_elapsed_s"] = time.monotonic() - started
        SEAL.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
        sys.stdout.buffer.write(LOG.read_bytes())
        sys.stdout.buffer.flush()
    print("STRICT_RESET_REPLAY_RETIREMENT " + json.dumps(evidence, sort_keys=True), flush=True)

def verify_retirement(root):
    """Bind the final archive after the container/event server has stopped."""
    seal = json.loads((root / "retirement.json").read_text())
    native = require_clean_native(root / "native-retirement.log")
    final = terminal((root / "browser-events.jsonl").read_bytes(), native)
    if not ((root / "exit-code.txt").read_text().strip() == "0"
            and seal["strict_retirement"] is True and seal["stdout_eof"] is True
            and type(seal["launcher_exit"]) is int and seal["launcher_exit"] == 0
            and seal["before_term"] is None
            and seal["group"] == {"status": "empty", "members": [], "evidence": "kernel-pgid-esrch"}
            and seal["native_sha256"] == hashlib.sha256(native).hexdigest()
            and final is not None
            and final == seal["trigger"] == seal["post_retirement_terminal"]):
        raise RuntimeError("final RESET replay retirement evidence unproven")
    print("PASS strict scoped RESET replay retirement", seal)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif sys.argv[1:] == ["--verify"]:
        verify_retirement(ART)
    else:
        raise SystemExit("invalid RESET replay diagnostic invocation")
