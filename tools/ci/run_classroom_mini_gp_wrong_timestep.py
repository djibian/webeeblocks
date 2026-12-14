#!/usr/bin/env python3
"""A7 Draft-only R2025a negative: the mission observer must reject 64-ms worlds.

The only change from each accepted L/R native scene is WorldInfo.basicTimeStep.
The physics geometry and controller identity remain unchanged. This is not a
motorized or pupil-program test; it qualifies a fail-closed admission boundary.
"""
from pathlib import Path
import hashlib
import json
import os
import sys
import subprocess
import time

import run_classroom_mini_gp_native_observer as observer
from grand_prix_u_log_capture import (
    NativeLogCapture, stop_groups, owned_process_group_state,
    require_no_terminal_crash, require_no_fatal_exit_statuses,
)

ROOT = observer.ROOT
ARTIFACT = ROOT / "ci-artifacts/progression-mini-gp-wrong-timestep"
MARKER = "# WEBEEBLOCKS_A7_WRONG_TIMESTEP_CI_ONLY"
FATAL = "WB_MINI_NATIVE_FATAL invalid timestep=64 expected=32"
GEOMETRY_FATAL = "WEBEEBLOCKS_A7_NATIVE_FATAL untrusted 32-ms isolated classroom robot or controller"
EXIT_PREFIXES = tuple("WARNING: '" + name + "' controller exited with status: "
                      for name in ("progression_mini_grand_prix_v1",
                                   "progression_mini_gp_geometry_probe"))


def refusal_observed(data):
    return not (data.count(FATAL) != 1 or
                data.count("WB_MINI_NATIVE_FATAL") != 1 or
                data.count("WEBEEBLOCKS_A7_NATIVE_FATAL") != 1 or
                data.splitlines().count(GEOMETRY_FATAL) != 1 or
                any(data.count(prefix) != 1 or data.splitlines().count(prefix + "2.") != 1
                    for prefix in EXIT_PREFIXES) or
                "WB_MINI_NATIVE_READY" in data or
                "WB_MINI_NATIVE_ATTEMPT" in data or
                "WB_MINI_NATIVE_RESULT" in data or
                any("ERROR:" in line for line in data.splitlines()))


def compose(letter):
    if type(letter) is not str or letter not in ("L", "R"):
        raise ValueError("invalid A7 variant")
    original = observer.compose(letter)
    if (original.count("basicTimeStep 32") != 1 or
            "basicTimeStep 64" in original or MARKER in original or
            original.count(observer.MARKER) != 1 or
            original.count('controller "progression_mini_grand_prix_v1"') != 1 or
            original.count(" Solid {") != 9 or
            original.count("boundingObject Box") != 9):
        raise ValueError("unexpected canonical A7 native scene")
    changed = original.replace("basicTimeStep 32", "basicTimeStep 64", 1)
    changed = changed.rstrip() + "\n" + MARKER + "\n"
    if (changed.count("basicTimeStep 64") != 1 or
            "basicTimeStep 32" in changed or
            changed.count(" Solid {") != 9 or
            changed.count("boundingObject Box") != 9 or
            changed.count('controller "progression_mini_grand_prix_v1"') != 1 or
            changed.count(observer.MARKER) != 1 or
            changed.count(MARKER) != 1):
        raise ValueError("wrong-step mutation altered the accepted scene")
    return changed


def run_one(letter):
    source = compose(letter)
    suffix = letter.lower()
    world = ROOT / f"worlds/ci_mini_gp_wrong_step_{suffix}.wbt"
    project = ROOT / f"worlds/.ci_mini_gp_wrong_step_{suffix}.wbproj"
    log = ARTIFACT / letter / "webots.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    if world.exists() or project.exists():
        raise FileExistsError("refuse to overwrite existing R2025a experiment")
    if not os.environ.get("DISPLAY"):
        raise RuntimeError("outer Xvfb display missing")
    proc = None
    capture = None
    world_owned = project_owned = False
    observed = False
    evidence = {"strict_retirement": False, "stdout_eof": False}
    started = time.monotonic()
    try:
        with world.open("x", encoding="utf-8") as handle:
            world_owned = True
            handle.write(source)
        with project.open("x", encoding="utf-8") as handle:
            project_owned = True
            handle.write(observer.PROJECT)
        env = dict(os.environ)
        env["LIBGL_ALWAYS_SOFTWARE"] = "true"
        env["WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE"] = "true"
        capture = NativeLogCapture(log)
        with capture as output:
            proc = subprocess.Popen(
                ["webots", "--stdout", "--stderr", "--batch", "--mode=fast", str(world)],
                cwd=ROOT, env=env, stdout=output, stderr=subprocess.STDOUT,
                start_new_session=True)
            deadline = time.monotonic() + 65
            while time.monotonic() < deadline:
                data = log.read_text(encoding="utf-8", errors="replace")
                if refusal_observed(data) and proc.poll() is None:
                    observed = True
                    break
                if ("WB_MINI_NATIVE_READY" in data or proc.poll() is not None):
                    break
                time.sleep(.25)
    finally:
        try:
            if proc is not None:
                evidence["before_term"] = proc.poll()
                normal = observed and proc.poll() is None
                try:
                    stop_groups([proc], term_timeout=7, via_launcher=normal)
                    require_no_fatal_exit_statuses([proc])
                    evidence["strict_retirement"] = normal and proc.returncode == 0
                finally:
                    evidence.update(launcher_exit=proc.returncode,
                                    group=owned_process_group_state(proc.pid))
        finally:
            try:
                if capture is not None:
                    capture.finish()
                    evidence["stdout_eof"] = True
            finally:
                try:
                    evidence["total_wall_s"] = time.monotonic() - started
                    (log.parent / "retirement.json").write_text(
                        json.dumps(evidence, sort_keys=True, indent=2) + "\n")
                finally:
                    try:
                        if world_owned:
                            if world.read_text(encoding="utf-8") != source:
                                raise RuntimeError("refuse cleanup of altered wrong-step world")
                            world.unlink()
                    finally:
                        if project_owned:
                            if project.read_text(encoding="utf-8") != observer.PROJECT:
                                raise RuntimeError("refuse cleanup of altered Webots project")
                            project.unlink()

    if not (evidence["strict_retirement"] and evidence["stdout_eof"]
            and evidence["group"]["status"] == "empty"):
        raise RuntimeError("normal wrong-step native retirement unproven")
    require_no_terminal_crash(log)
    data = log.read_text(encoding="utf-8", errors="replace")
    if "XIO:  fatal IO error" in data or "X11 connection broke" in data:
        raise RuntimeError("X11 retirement failure")
    if not refusal_observed(data):
        raise AssertionError(f"wrong native timestep admitted or ambiguous: {log}")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    print(f"A7_WRONG_TIMESTEP_REJECTED variant={letter} "
          f"timestep_ms=64 before_ready=true world_sha256={digest}", flush=True)
    return {"variant": letter, "wrong_timestep_ms": 64, "before_ready": True,
            "world_sha256": digest, "motorized_flight": False,
            "pupil_program_tested": False}


def main():
    # Keep each original 75s containment; the child must prove both
    # expected native refusals and complete retirement before publication.
    results = []
    for letter in "LR":
        path = ARTIFACT / letter / "result.json"
        if path.exists():
            raise FileExistsError("refuse stale wrong-step evidence")
        subprocess.run(["timeout", "-k", "5s", "75s", "xvfb-run", "-a",
                        sys.executable, __file__, letter], check=True)
        row = json.loads(path.read_text(encoding="utf-8"))
        if (row["variant"], row["wrong_timestep_ms"], row["world_sha256"]) != (
                letter, 64, hashlib.sha256(compose(letter).encode("utf-8")).hexdigest()):
            raise RuntimeError("wrong-step result identity mismatch")
        results.append(row)
    if len(results) != 2 or not all(row["before_ready"] for row in results):
        raise AssertionError("both native Mini GP variants must reject 64-ms")
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    (ARTIFACT / "summary.json").write_text(
        json.dumps({"schema": "webeeblocks-a7-wrong-timestep-rejection-v1",
                    "webots": "R2025a", "not_release_evidence": True,
                    "results": results}, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    print("A7_WRONG_TIMESTEP_BOTH_REJECTED L,R at 64ms before READY", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif len(sys.argv) == 2:
        letter = sys.argv[1]
        result = run_one(letter)
        with (ARTIFACT / letter / "result.json").open("x", encoding="utf-8") as handle:
            json.dump(result, handle, sort_keys=True)
    else:
        raise SystemExit("invalid wrong-step invocation")
