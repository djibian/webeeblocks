#!/usr/bin/env python3
"""Branch-only native A2 retirement contrast, never a CI Gate."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import prepare_classroom_altitude_smoke as scene
from grand_prix_u_log_capture import (
    NativeLogCapture, owned_process_group_state, require_no_fatal_exit_statuses,
    require_no_terminal_crash, stop_groups,
)

READY = "WEBEEBLOCKS_ALTITUDE_READY scene=altitude-v1 oracle=progression-altitude-3d-v1"
FLIGHT = "WEBEEBLOCKS_RUNTIME_V2 READY"
REFUSAL = "WEBEEBLOCKS_ALTITUDE_FATAL invalid scene identity or geometry"
EXIT2 = "'progression_altitude_v1' controller exited with status: 2."

def predicate(text, negative):
    if negative:
        return REFUSAL in text and EXIT2 in text and FLIGHT in text and "WEBEEBLOCKS_ALTITUDE_READY" not in text
    return READY in text and FLIGHT in text and "WEBEEBLOCKS_ALTITUDE_ATTEMPT attempt=1" in text

def validate(text, negative):
    if not predicate(text, negative):
        raise RuntimeError("original observation and stronger matched markers missing")
    if "WEBEEBLOCKS_RUNTIME_V2 FATAL" in text or "WEBEEBLOCKS_RUNTIME_V2 ERROR" in text:
        raise RuntimeError("unexpected runtime failure")
    if not negative and ("WEBEEBLOCKS_ALTITUDE_FATAL" in text or "WEBEEBLOCKS_ALTITUDE_ERROR" in text):
        raise RuntimeError("unexpected altitude failure")
    if negative and (text.count(REFUSAL) != 1 or "WEBEEBLOCKS_ALTITUDE_ERROR" in text):
        raise RuntimeError("ambiguous intended refusal")
    if "XIO:  fatal IO error" in text or "The X11 connection broke" in text:
        raise RuntimeError("X11 retirement failure persists")

def run(negative):
    if not os.environ.get("DISPLAY"):
        raise RuntimeError("outer display missing")
    launcher = shutil.which("webots")
    if not launcher:
        raise RuntimeError("Webots launcher missing")
    root = scene.ROOT / "ci-artifacts/experiment-a2-smoke-retirement" / ("negative" if negative else "positive")
    root.mkdir(parents=True, exist_ok=False)
    log = root / "webots.log"
    project = scene.OUTPUT.with_name("." + scene.OUTPUT.stem + ".wbproj")
    if scene.OUTPUT.exists() or project.exists():
        raise RuntimeError("unknown temporary world/project already exists")
    original = scene.compose(scene.START.read_text(encoding="utf-8"), scene.SCENE.read_text(encoding="utf-8"))
    prepared = original
    if negative:
        if original.count("basicTimeStep 32") != 1:
            raise RuntimeError("original 32ms world not established")
        prepared = original.replace("basicTimeStep 32", "basicTimeStep 64", 1)
    scene.OUTPUT.write_text(prepared, encoding="utf-8")
    (root / "world.wbt").write_text(prepared, encoding="utf-8")
    capture = None
    proc = None
    normal = False
    started = time.monotonic()
    try:
        capture = NativeLogCapture(log)
        try:
            with capture:
                proc = subprocess.Popen(
                    [launcher, "--stdout", "--stderr", "--batch", "--mode=fast", str(scene.OUTPUT)],
                    cwd=scene.ROOT, stdout=capture, stderr=subprocess.STDOUT, start_new_session=True,
                )
                try:
                    while True:
                        if proc.poll() is not None:
                            raise RuntimeError("early native launcher exit: " + str(proc.returncode))
                        if time.monotonic() - started >= 75:
                            raise RuntimeError("original observation bound reached")
                        data = log.read_bytes()
                        text = data[:data.rfind(b"\n")+1].decode("utf-8", errors="replace")
                        require_no_terminal_crash(log)
                        if predicate(text, negative):
                            trigger = time.monotonic()
                            normal = True
                            break
                        time.sleep(.1)
                finally:
                    stop_groups([proc], via_launcher=normal)
        finally:
            capture.finish()
        require_no_fatal_exit_statuses([proc])
        require_no_terminal_crash(log)
        group = owned_process_group_state(proc.pid)
        if not normal or proc.returncode != 0 or group["status"] != "empty":
            raise RuntimeError("normal launcher retirement not established")
        validate(log.read_text(encoding="utf-8", errors="replace"), negative)
        result = dict(negative=negative, launcher_exit=proc.returncode, group=group,
                      eof=True, strict_retirement=True, display=os.environ["DISPLAY"],
                      launch_to_trigger_s=round(trigger-started, 3),
                      trigger_to_eof_s=round(time.monotonic()-trigger, 3),
                      world_sha256=hashlib.sha256(prepared.encode()).hexdigest(),
                      claim="native-startup-observation-and-retirement-only")
        (root / "retirement.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
        print(json.dumps(result), flush=True)
    finally:
        scene.OUTPUT.unlink(missing_ok=True)
        project.unlink(missing_ok=True)

if __name__ == "__main__":
    if sys.argv[1:] not in (["positive"], ["negative"]):
        raise SystemExit("positive or negative required")
    run(sys.argv[1] == "negative")
