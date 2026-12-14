#!/usr/bin/env python3
"""A7 Draft: reject physical A4 scene families mixed into the native L/R world.

Each of four real Webots R2025a worlds contains one intact A7 scene and a
complete genuine A4 world of six physical Solids. The evaluator must fail BEFORE READY,
not after an accidental collision or a pupil-generated completion marker.
This is an observer provenance counterexample, NOT a flown pupil program.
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
ARTIFACT = ROOT / "ci-artifacts/progression-mini-gp-foreign-scene"
MARKER = "# WEBEEBLOCKS_A7_FOREIGN_A4_SCENE_REFUSAL_CI_ONLY"
FATAL = "WB_MINI_NATIVE_FATAL invalid native scene, colliders or observer"
EXIT_PREFIX = "WARNING: 'progression_mini_grand_prix_v1' controller exited with status: "
EXIT_2 = EXIT_PREFIX + "2."


def refusal_observed(data):
    return not (data.count(FATAL) != 1 or
                data.count(EXIT_PREFIX) != 1 or
                data.splitlines().count(EXIT_2) != 1 or
                "WB_MINI_NATIVE_READY" in data or
                "WB_MINI_NATIVE_ATTEMPT" in data or
                "WB_MINI_NATIVE_RESULT" in data or
                any("ERROR:" in line for line in data.splitlines()))


def compose(letter, foreign):
    if type(letter) is not str or letter not in ("L", "R"):
        raise ValueError("invalid A7 variant")
    if type(foreign) is not str or foreign not in ("A", "B"):
        raise ValueError("invalid A4 foreign scene")
    source = observer.compose(letter)
    if (source.count(observer.MARKER) != 1 or
            "WEBEEBLOCKS_DECISION_A_SCENE" in source or
            "WEBEEBLOCKS_DECISION_B_SCENE" in source or MARKER in source):
        raise ValueError("already polluted A7 baseline")
    identity = "WEBEEBLOCKS_DECISION_" + foreign + "_SCENE"
    # Reuse the actual released A4 scene with SIX real colliders. Merely
    # adding an A4-looking DEF would not prove that the A7 evaluator refuses
    # a second physically legitimate mission. The extra A4 evaluator is
    # inactive in this CI-only mutant: only the A7 observer decides admission.
    alien = (ROOT / "worlds/scenes" /
             ("decision-h-" + foreign.lower() + "-v1.wbo")).read_text(
                 encoding="utf-8")
    a4_controller = 'controller "progression_decision_h_v1"'
    if (alien.count("DEF " + identity + " Group {") != 1 or
            alien.count(" Solid {") != 6 or
            alien.count("boundingObject Box") != 6 or
            alien.count(a4_controller) != 1 or
            alien.count('Robot {') != 1):
        raise ValueError("untrusted genuine A4 physical asset")
    alien = alien.replace(a4_controller, 'controller "<none>"', 1)
    result = source.rstrip() + "\n" + MARKER + "\n" + alien
    if (result.count("DEF " + identity + " Group {") != 1 or
            result.count("boundingObject Box") != 15 or
        result.count(" Solid {") != 15 or
        result.count('controller "<none>"') != 1 or
        result.count('controller "progression_mini_grand_prix_v1"') != 1 or
        result.count('controller "progression_mini_gp_geometry_probe"') != 1 or
            result.count(observer.MARKER) != 1 or result.count(MARKER) != 1):
        raise ValueError("malformed independent A4 contamination")
    return result


def run_one(letter, foreign):
    source = compose(letter, foreign)
    id_code = letter.lower() + foreign.lower()
    world = ROOT / f"worlds/ci_mini_gp_foreign_{id_code}.wbt"
    project = ROOT / f"worlds/.ci_mini_gp_foreign_{id_code}.wbproj"
    log = ARTIFACT / id_code / "webots.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    if world.exists() or project.exists():
        raise FileExistsError("refuse to overwrite prior native A7 world")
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
                                raise RuntimeError("refuse cleanup of mutated A7 foreign world")
                            world.unlink()
                    finally:
                        if project_owned:
                            if project.read_text(encoding="utf-8") != observer.PROJECT:
                                raise RuntimeError("refuse cleanup of mutated A7 Webots project")
                            project.unlink()

    if not (evidence["strict_retirement"] and evidence["stdout_eof"]
            and evidence["group"]["status"] == "empty"):
        raise RuntimeError("normal foreign-scene native retirement unproven")
    require_no_terminal_crash(log)
    data = log.read_text(encoding="utf-8", errors="replace")
    if "XIO:  fatal IO error" in data or "X11 connection broke" in data:
        raise RuntimeError("X11 retirement failure")
    if not refusal_observed(data):
        raise AssertionError(f"foreign A4 was not rejected before A7 READY: {log}")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    print(f"A7_FOREIGN_A4_REJECTED a7={letter} a4={foreign} "
          f"world_sha256={digest} before_ready=true", flush=True)
    return {"a7": letter, "a4": foreign, "pass": True,
            "before_ready": True, "world_sha256": digest,
            "motorized_flight": False, "pupil_wbb": False}


def main():
    # Each arm keeps the original independent 75s containment, now outside
    # Xvfb/Python. The child publishes its actual result only after retirement.
    results = []
    for letter in "LR":
        for foreign in "AB":
            path = ARTIFACT / (letter.lower() + foreign.lower()) / "result.json"
            if path.exists():
                raise FileExistsError("refuse stale foreign-scene evidence")
            subprocess.run(["timeout", "-k", "5s", "75s", "xvfb-run", "-a",
                            sys.executable, __file__, letter, foreign], check=True)
            row = json.loads(path.read_text(encoding="utf-8"))
            if (row["a7"], row["a4"], row["world_sha256"]) != (
                    letter, foreign, hashlib.sha256(compose(letter, foreign).encode("utf-8")).hexdigest()):
                raise RuntimeError("foreign-scene result identity mismatch")
            results.append(row)
    if len(results) != 4 or not all(row["pass"] for row in results):
        raise AssertionError("all four native combinations must fail closed")
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    (ARTIFACT / "summary.json").write_text(
        json.dumps({"schema": "webeeblocks-a7-foreign-a4-rejection-v1",
                    "webots": "R2025a", "real_foreign_colliders": True,
                    "not_release_evidence": True, "results": results},
                   sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("A7_FOREIGN_A4_NATIVE_ALL_REJECTED L+A,L+B,R+A,R+B", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif len(sys.argv) == 3:
        letter, foreign = sys.argv[1:]
        result = run_one(letter, foreign)
        with (ARTIFACT / (letter.lower() + foreign.lower()) / "result.json").open(
                "x", encoding="utf-8") as handle:
            json.dump(result, handle, sort_keys=True)
    else:
        raise SystemExit("invalid foreign-scene invocation")
