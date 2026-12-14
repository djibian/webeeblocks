#!/usr/bin/env python3
"""Branch-only discriminant: retain the old mission oracle, retire its launcher."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from grand_prix_u_log_capture import (
    NativeLogCapture, require_no_fatal_exit_statuses, require_no_terminal_crash,
    stop_groups,
)

def main():
    root = Path(os.environ["WEBEEBLOCKS_CI_ARTIFACT_DIR"])
    events = root / "browser-events.jsonl"
    log = root / "native-retirement.log"
    seal = root / "native-retirement.json"
    if events.exists() or seal.exists():
        raise RuntimeError("stale browser/retirement evidence")
    if not os.environ.get("DISPLAY"):
        raise RuntimeError("outer Xvfb display missing")
    launcher = shutil.which("webots")
    if not launcher:
        raise RuntimeError("Webots launcher missing")
    started = time.monotonic()
    deadline = started + 260
    completion = None
    via_launcher = False
    capture = NativeLogCapture(log)
    process = None
    try:
        try:
            with capture:
                process = subprocess.Popen(
                    [launcher, "--stdout", "--stderr", "--batch",
                     "--mode=realtime", "--no-rendering",
                     "/workspace/worlds/ci_progression_sequence.wbt"],
                    stdout=capture, stderr=subprocess.STDOUT, start_new_session=True,
                )
                try:
                    while True:
                        if process.poll() is not None:
                            raise RuntimeError("Webots exited before owned retirement: " +
                                               str(process.returncode))
                        if time.monotonic() >= deadline:
                            raise RuntimeError("browser completion missing at original deadline")
                        if events.exists():
                            # Only fully persisted JSONL rows can trigger retirement.
                            # The unchanged host semantic oracle still decides PASS.
                            rows = events.read_bytes().split(b"\n")[:-1]
                            decoded = [json.loads(row) for row in rows if row]
                            if any(row.get("event") in
                                   ("ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION")
                                   for row in decoded):
                                raise RuntimeError("browser reported a failure")
                            done = [row for row in decoded
                                    if row.get("event") == "PRECISE_MISSION_TEST_COMPLETE"]
                            if done:
                                if len(done) != 1 or decoded[-1] != done[0]:
                                    raise RuntimeError("ambiguous completion boundary")
                                completion = done[0]
                                trigger = time.monotonic()
                                via_launcher = True
                                break
                        time.sleep(.1)
                finally:
                    stop_groups([process], term_timeout=5, via_launcher=via_launcher)
        finally:
            capture.finish()
        require_no_fatal_exit_statuses([process])
        require_no_terminal_crash(log)
        if not via_launcher or process.returncode != 0:
            raise RuntimeError("normal Webots retirement not established")
        result = {
            "completion_event": completion["event"],
            "completion_wall_ms": completion.get("wall_ms"),
            "launch_to_trigger_s": round(trigger - started, 3),
            "trigger_to_eof_s": round(time.monotonic() - trigger, 3),
            "launcher_exit": process.returncode,
            "owned_group_absent": True,
            "stdout_eof": True,
            "no_escalation": True,
            "claim": "retirement-only-not-mission-pass",
        }
        seal.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    finally:
        # Keep the original aggregate Docker transcript and all native markers.
        sys.stdout.buffer.write(log.read_bytes())
        sys.stdout.buffer.flush()
    print("EXPERIMENT_SEQUENCE_RETIREMENT " + json.dumps(result), flush=True)

if __name__ == "__main__":
    main()
