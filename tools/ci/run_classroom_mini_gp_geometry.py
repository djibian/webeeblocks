#!/usr/bin/env python3
"""A7 Draft-only genuine R2025a colliders, rays and contact probe.

Two independent real Webots launches, original Crazyflie PROTO + Multi-ranger.
Test-only Supervisor teleports the craft and calibrates contact with gravity.
Never a flown pupil .wbb, PID feasibility test or native mission GO.
"""
from pathlib import Path
import hashlib
import json
import math
import os
import re
import sys
import subprocess
import time

import prepare_classroom_altitude_scene_ack as classroom
from grand_prix_u_log_capture import (
    NativeLogCapture, stop_groups, owned_process_group_state,
    require_no_terminal_crash, require_no_fatal_exit_statuses,
)

ROOT = classroom.ROOT
ARTIFACT = ROOT / "ci-artifacts/progression-mini-gp-geometry"
PROJECT_TEXT = "Webots Project File version R2025a\nrobotWindow: Crazyflie WebeeBlocks\n"
MARKER = "# WEBEEBLOCKS_A7_NATIVE_GEOMETRY_CI_ONLY"
TOKEN = "WEBEEBLOCKS_A7_NATIVE_PASS"
FATAL = "WEBEEBLOCKS_A7_NATIVE_FATAL"
BASE_CONTROLLER = 'controller "crazyflie_classroom_v2"'
BASE_WINDOW = 'window "altitude_scene_ack_probe"'
PROBE_CONTROLLER = 'controller "progression_mini_gp_geometry_probe"'


def compose(letter, source=None, scene=None):
    if type(letter) is not str or letter not in ("L", "R"):
        raise ValueError("invalid Mini Grand Prix variant")
    base = classroom.compose(classroom.SOURCE.read_text(encoding="utf-8")
                             if source is None else source)
    if scene is None:
        scene = (ROOT / f"worlds/scenes/mini-grand-prix-{letter.lower()}-v1.wbo").read_text(
            encoding="utf-8")
    if (base.count(BASE_CONTROLLER) != 1 or base.count(BASE_WINDOW) != 1 or
            'WEBEEBLOCKS_MINI_GP_' in base or
            scene.count(f"DEF WEBEEBLOCKS_MINI_GP_{letter}_SCENE Group") != 1 or
            scene.count(" Solid {") != 9 or scene.count("boundingObject Box") != 9 or
            scene.count("Robot {") != 1 or
            scene.count('name "Mini Grand Prix native evaluator"') != 1 or
            scene.count('controller "progression_mini_grand_prix_v1"') != 1 or
            scene.count("supervisor TRUE") != 1 or
            scene.count("synchronization TRUE") != 1 or
            "TouchSensor" in scene or
            f"DEF WEBEEBLOCKS_MINI_GP_{'R' if letter == 'L' else 'L'}_SCENE" in scene):
        raise ValueError("unattested or ambiguous classroom/mini-GP source")
    out = (base.replace(BASE_CONTROLLER, PROBE_CONTROLLER, 1)
           .replace(BASE_WINDOW, 'window ""', 1))
    if (out.count(PROBE_CONTROLLER) != 1 or BASE_CONTROLLER in out or
            'controller "crazyflie_runtime_v2"' in out or
            'WEBEEBLOCKS_MINI_GP_' in out):
        raise ValueError("untrusted native controller substitution")
    return out.rstrip() + "\n" + MARKER + "\n" + scene.rstrip() + "\n"


# Shared A7 retirement for geometry and scene selector probes.
PROBE_EXIT = "INFO: 'progression_mini_gp_geometry_probe' controller exited successfully."
CONTROLLER_EXIT_PREFIXES = tuple(
    "WARNING: '" + name + "' controller exited with status: "
    for name in ("progression_mini_gp_geometry_probe",
                 "progression_mini_grand_prix_v1"))


SELECTOR_PROBE_EXIT = "INFO: 'progression_mini_gp_scene_probe' controller exited successfully."
SELECTOR_EXIT_PREFIXES = (
    "WARNING: 'progression_mini_gp_scene_probe' controller exited with status: ",
    "WARNING: 'progression_mini_grand_prix_v1' controller exited with status: ",
)


def probe_exited_successfully(data, *, probe_exit=PROBE_EXIT,
                              exit_prefixes=CONTROLLER_EXIT_PREFIXES):
    return (data.splitlines().count(probe_exit) == 1
            and not any(prefix in data for prefix in exit_prefixes))


def run_sealed_probe(world, project, source, project_text, marker, log,
                     observed, observation_timeout, *, probe_exit=PROBE_EXIT,
                     exit_prefixes=CONTROLLER_EXIT_PREFIXES):
    """Observe the witness, retire the owned launcher and seal the log.

    The caller still checks its complete, distinct physical/semantic oracle.
    """
    log.parent.mkdir(parents=True, exist_ok=True)
    if world.exists() or project.exists() or not os.environ.get("DISPLAY"):
        raise RuntimeError("unavailable isolated A7 world or outer Xvfb")
    proc = capture = None
    world_owned = project_owned = completed = False
    evidence = {"strict_retirement": False, "stdout_eof": False}
    started = time.monotonic()
    try:
        with world.open("x", encoding="utf-8") as handle:
            world_owned = True
            handle.write(source)
        with project.open("x", encoding="utf-8") as handle:
            project_owned = True
            handle.write(project_text)
        env = dict(os.environ)
        env["LIBGL_ALWAYS_SOFTWARE"] = "true"
        env["WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE"] = "true"
        capture = NativeLogCapture(log)
        with capture as output:
            proc = subprocess.Popen(
                ["webots", "--stdout", "--stderr", "--batch", "--mode=fast", str(world)],
                cwd=ROOT, env=env, stdout=output, stderr=subprocess.STDOUT,
                start_new_session=True)
            deadline = time.monotonic() + observation_timeout
            while time.monotonic() < deadline:
                data = log.read_text(encoding="utf-8", errors="replace")
                if ("WB_MINI_NATIVE_FATAL" in data or FATAL in data
                        or any(prefix in data for prefix in exit_prefixes)
                        or proc.poll() is not None):
                    break
                if observed(data) and probe_exited_successfully(
                        data, probe_exit=probe_exit, exit_prefixes=exit_prefixes):
                    completed = True
                    break
                time.sleep(.25)
    finally:
        try:
            if proc is not None:
                evidence["before_term"] = proc.poll()
                normal = completed and proc.poll() is None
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
                            if world.read_text(encoding="utf-8") != source or source.count(marker) != 1:
                                raise RuntimeError("refuse cleanup of altered A7 world")
                            world.unlink()
                    finally:
                        if project_owned:
                            if project.read_text(encoding="utf-8") != project_text:
                                raise RuntimeError("refuse cleanup of altered Webots project")
                            project.unlink()
    if not (evidence["strict_retirement"] and evidence["stdout_eof"]
            and evidence["group"]["status"] == "empty"):
        raise RuntimeError("normal A7 geometry-probe retirement unproven")
    require_no_terminal_crash(log)
    data = log.read_text(encoding="utf-8", errors="replace")
    if ("XIO:  fatal IO error" in data or "X11 connection broke" in data
            or not probe_exited_successfully(
                data, probe_exit=probe_exit, exit_prefixes=exit_prefixes)
            or "WB_MINI_NATIVE_FATAL" in data or FATAL in data):
        raise RuntimeError("contradictory A7 probe retirement: " + str(log))
    return data


def run_lr_arms(script, artifact, outer_timeout):
    rows = []
    for letter in "LR":
        path = artifact / letter / "result.json"
        if path.exists():
            raise FileExistsError("refuse stale A7 probe evidence")
        subprocess.run(["timeout", "-k", "5s", outer_timeout, "xvfb-run", "-a",
                        sys.executable, script, letter], check=True)
        row = json.loads(path.read_text(encoding="utf-8"))
        if row["variant"] != letter:
            raise RuntimeError("A7 probe result identity mismatch")
        rows.append(row)
    return rows


def publish_arm(artifact, letter, run_one):
    if letter not in "LR" or len(letter) != 1:
        raise ValueError("invalid A7 probe arm")
    result = run_one(letter)
    with (artifact / letter / "result.json").open("x", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True)


def run_one(letter):
    source = compose(letter)
    world = ROOT / f"worlds/ci_mini_gp_geometry_{letter.lower()}.wbt"
    project = ROOT / f"worlds/.ci_mini_gp_geometry_{letter.lower()}.wbproj"
    log = ARTIFACT / letter / "webots.log"
    print(f"A7_GEOMETRY_WORLD_SHA256 {letter} {hashlib.sha256(source.encode()).hexdigest()}",
          flush=True)
    data = run_sealed_probe(world, project, source, PROJECT_TEXT, MARKER, log,
                            lambda data: TOKEN in data, 115)
    m = re.findall(
        r"WEBEEBLOCKS_A7_NATIVE_PASS variant=([LR]) safe=(\d+) "
        r"bar_contact=(\d+) closed_contact=(\d+) "
        r"front_low_m=([0-9.]+) front_high_m=([0-9.]+) "
        r"closed_front_m=([0-9.]+) motors=OFF pupil_wbb=UNPROVEN", data)
    if (FATAL in data or len(m) != 1 or m[0][0] != letter or
            any("ERROR:" in line for line in data.splitlines())):
        raise AssertionError(f"native Webots A7 geometry unproven in {log}")
    row = m[0]
    safe, bar, panel = map(int, row[1:4])
    low, high, closed = map(float, row[4:7])
    if (safe != (130 if letter == "L" else 145) or bar < 1 or panel < 1 or
            not all(math.isfinite(v) for v in (low, high, closed)) or
            not 1.3 < low <= 2.001 or not .20 < high < 1.25 or
            low - high < .35 or not .20 < closed < .70):
        raise AssertionError("native A7 collision/range attestation incomplete")
    print(f"A7_NATIVE_GEOMETRY_CONFIRMED variant={letter} safe={safe} "
          f"bar_contact={bar} closed_contact={panel} "
          f"open_low_m={low:.6f} open_high_m={high:.6f} "
          f"closed_m={closed:.6f}", flush=True)
    return {"variant": letter, "safe_geometry_samples": safe,
            "open_bar_gravity_contacts": bar, "closed_panel_gravity_contacts": panel,
            "open_h_low_range_m": low, "open_h_high_range_m": high,
            "closed_h_front_range_m": closed}


def main():
    observations = run_lr_arms(__file__, ARTIFACT, "125s")
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    result = {"schema": "webeeblocks-a7-draft-native-geometry-v1",
              "webots": "R2025a", "physical_colliders_attested": True,
              "two_independent_worlds": True, "motorized_flight": False,
              "pupil_program_tested": False,
              "not_pedagogical_or_physical_flight_pass": True,
              "variants": observations}
    (ARTIFACT / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8")
    print("WEBEEBLOCKS_A7_NATIVE_GEOMETRY_BOTH_PASS variants=L,R "
          "physical=contacts_and_rays flight=NOT_TESTED pupil=UNPROVEN", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif len(sys.argv) == 2:
        publish_arm(ARTIFACT, sys.argv[1], run_one)
    else:
        raise SystemExit("invalid A7 probe invocation")
