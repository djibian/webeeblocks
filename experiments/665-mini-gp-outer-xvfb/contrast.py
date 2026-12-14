#!/usr/bin/env python3
"""Branch-only contrast: original foreign-scene oracle, outer Xvfb, direct launcher."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ci"))
import run_classroom_mini_gp_foreign_scene as original
from grand_prix_u_log_capture import (
    NativeLogCapture, stop_groups, owned_process_group_state,
    require_no_terminal_crash, require_no_fatal_exit_statuses,
)

def run(letter, foreign):
    source = original.compose(letter, foreign)
    code = letter.lower() + foreign.lower()
    out = ROOT / "ci-artifacts/665-mini-gp-outer-xvfb" / code
    out.mkdir(parents=True, exist_ok=False)
    world = ROOT / f"worlds/ci_mini_gp_foreign_{code}.wbt"
    project = ROOT / f"worlds/.ci_mini_gp_foreign_{code}.wbproj"
    if world.exists() or project.exists():
        raise FileExistsError("prior world/project")
    log = out / "webots.log"
    (out / "world.wbt").write_text(source, encoding="utf-8")
    info = {"case": code, "world_sha256": hashlib.sha256(source.encode()).hexdigest(),
            "display": os.environ.get("DISPLAY"), "pass": False}
    proc = None
    retirement_error = None
    capture = NativeLogCapture(log)
    try:
        if not info["display"]:
            raise RuntimeError("outer Xvfb missing")
        world.write_text(source, encoding="utf-8")
        project.write_text(original.observer.PROJECT, encoding="utf-8")
        env = dict(os.environ, LIBGL_ALWAYS_SOFTWARE="true",
                   WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE="true")
        command = ["/usr/local/webots/webots", "--stdout", "--stderr",
                   "--batch", "--mode=fast", str(world)]
        info["command"] = command
        try:
            with capture:
                proc = subprocess.Popen(command, cwd=ROOT, env=env, stdout=capture,
                                        stderr=subprocess.STDOUT, start_new_session=True)
                start = time.monotonic()
                deadline = start + 65
                try:
                    while time.monotonic() < deadline:
                        data = log.read_text(encoding="utf-8", errors="replace")
                        if (original.FATAL in data or "WB_MINI_NATIVE_READY" in data
                                or proc.poll() is not None):
                            break
                        time.sleep(.25)
                    info["observed_refusal"] = original.FATAL in log.read_text(errors="replace")
                    info["elapsed_to_observation_s"] = time.monotonic() - start
                    info["alive_before_stop"] = proc.poll() is None
                finally:
                    retired_at = time.monotonic()
                    try:
                        stop_groups([proc], term_timeout=7,
                                    via_launcher=bool(info.get("observed_refusal")
                                                      and info.get("alive_before_stop")))
                    except Exception as error:
                        retirement_error = str(error)
                    info["retirement_s"] = time.monotonic() - retired_at
        finally:
            capture.finish()
            info["stdout_eof"] = True
        data = log.read_text(encoding="utf-8", errors="replace")
        info["xio"] = "XIO:  fatal IO error" in data or "X11 connection broken" in data or "XIO:" in data
        info["semantic_refusal"] = (
            data.count(original.FATAL) == 1 and
            not any(x in data for x in ("WB_MINI_NATIVE_READY", "WB_MINI_NATIVE_ATTEMPT",
                                         "WB_MINI_NATIVE_RESULT")) and
            not any("ERROR:" in line for line in data.splitlines()))
        require_no_fatal_exit_statuses([proc])
        require_no_terminal_crash(log)
        if retirement_error:
            raise RuntimeError(retirement_error)
        if not (info["semantic_refusal"] and info["alive_before_stop"] and
                proc.returncode == 0 and not info["xio"]):
            raise RuntimeError("contrast refuted: refusal, native retirement or XIO")
        info["pass"] = True
    except Exception as error:
        info["error"] = repr(error)
        raise
    finally:
        if proc is not None:
            info["returncode"] = proc.returncode
            info["group"] = owned_process_group_state(proc.pid)
        if retirement_error is not None:
            info["retirement_error"] = retirement_error
        (out / "result.json").write_text(json.dumps(info, indent=2, sort_keys=True)+"\n")
        print(json.dumps(info, sort_keys=True), flush=True)
        for path, expected in ((world, source), (project, original.observer.PROJECT)):
            if path.exists():
                if path.read_text(encoding="utf-8") != expected:
                    raise RuntimeError("refuse mutated world/project cleanup")
                path.unlink()

if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("letter foreign")
    run(*sys.argv[1:])
