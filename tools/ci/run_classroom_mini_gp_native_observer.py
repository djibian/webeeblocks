#!/usr/bin/env python3
"""Draft-only real-Webots A7 observer boundary; negative start evidence.

Runs the true C supervisor inside each independently built physical L/R scene.
The separate geometry supervisor teleports the craft (MOTORS OFF) and a
test-only attempt token is preseeded into the ordinary Webots customData field.
This is NEVER evidence that pupil Blockly or physical flight has succeeded.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import sys

import run_classroom_mini_gp_geometry as geometry

ROOT = geometry.ROOT
ARTIFACT = ROOT / "ci-artifacts/progression-mini-gp-native-observer"
PROJECT = "Webots Project File version R2025a\nrobotWindow: Crazyflie WebeeBlocks\n"
MARKER = "# WEBEEBLOCKS_A7_NATIVE_OBSERVER_START_NEGATIVE_CI_ONLY"
CONTROLLER = 'controller "progression_mini_gp_geometry_probe"'
CRAFT = '  name "Crazyflie WebeeBlocks"\n'


def compose(letter):
    if letter not in ("L", "R"):
        raise ValueError("untrusted Mini GP variant")
    source = geometry.compose(letter)
    if (source.count(CONTROLLER) != 1 or source.count(CRAFT) != 1 or
            source.count('controller "progression_mini_grand_prix_v1"') != 1 or
            source.count('name "Mini Grand Prix native evaluator"') != 1 or
            source.count(" Robot {") != 1 or
            "WB_MINI_NATIVE_READY" in source or
            "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1" in source):
        raise ValueError("already mutated native baseline")
    source = source.replace(CRAFT,
        CRAFT + '  customData "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1"\n', 1)
    if (source.count('controller "progression_mini_grand_prix_v1"') != 1 or
            source.count(MARKER) != 0 or source.count(CONTROLLER) != 1):
        raise ValueError("missing independent observer or modified flight authority")
    return source.rstrip() + "\n" + MARKER + "\n"


def run_one(letter):
    source = compose(letter)
    suffix = letter.lower()
    world = ROOT / f"worlds/ci_mini_gp_native_observer_{suffix}.wbt"
    project = ROOT / f"worlds/.ci_mini_gp_native_observer_{suffix}.wbproj"
    log = ARTIFACT / letter / "webots.log"
    print("A7_NATIVE_OBSERVER_WORLD_SHA256", letter,
          hashlib.sha256(source.encode()).hexdigest(), flush=True)
    data = geometry.run_sealed_probe(
        world, project, source, PROJECT, MARKER, log,
        lambda data: (f"WB_MINI_NATIVE_RESULT variant={letter} attempt=1" in data and
                      f"WEBEEBLOCKS_A7_NATIVE_PASS variant={letter} " in data), 120)
    ready = re.findall(
        rf"WB_MINI_NATIVE_READY variant={letter} "
        r"oracle=progression-mini-grand-prix-v1 origin_z=([0-9.]+) step=(\d+)",
        data)
    first = re.findall(
        rf"WB_MINI_NATIVE_FIRST variant={letter} attempt=1 "
        r"time=([0-9.]+) x=(-?[0-9.]+) y=(-?[0-9.]+) "
        r"z=(-?[0-9.]+) contact=(-?\d+)", data)
    finished = f"WB_MINI_NATIVE_RESULT variant={letter} attempt=1 status=not-achieved"
    probe = f"WEBEEBLOCKS_A7_NATIVE_PASS variant={letter} "
    if (len(ready) != 1 or len(first) != 1 or
            data.count(f"WB_MINI_NATIVE_ATTEMPT variant={letter} attempt=1") != 1 or
            data.count(finished) != 1 or probe not in data or
            "WB_MINI_NATIVE_FATAL" in data or
            "status=achieved" in data or
            any("ERROR:" in line for line in data.splitlines())):
        raise AssertionError(f"native A7 observer failure or spoof in {log}")
    origin, step = float(ready[0][0]), int(ready[0][1])
    t, x, y, z, contact = first[0]
    t, x, y, z, contact = float(t), float(x), float(y), float(z), int(contact)
    if (not 0 <= origin < .060 or step != 32 or t < 0 or
            not all(map(lambda v: abs(v) < 10, (x, y, z))) or
            (abs(x+1.4) <= .080 and abs(y) <= .080 and
             abs(z-.015) <= .040 and contact == 0)):
        raise AssertionError("adversarial first native observation was legitimate")
    print(f"A7_NATIVE_OBSERVER_REJECTED variant={letter} attempt=1 "
          f"x={x:.6f} y={y:.6f} z={z:.6f} contact={contact} "
          "motors=OFF pupil_wbb=UNPROVEN", flush=True)
    return {"variant": letter, "native_observer": True,
            "native_first_sample_xyz_m": [x, y, z],
            "observed_attempt": 1, "terminal_status": "not-achieved",
            "motorized_flight": False, "pupil_program_tested": False}


def main():
    rows = geometry.run_lr_arms(__file__, ARTIFACT, "130s")
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    summary = {"schema": "webeeblocks-a7-native-observer-negative-v1",
               "webots": "R2025a", "native_supervisor": True,
               "same_pupil_wbb": False, "motorized_flight": False,
               "pupil_program_tested": False, "not_release_evidence": True,
               "variants": rows}
    (ARTIFACT / "summary.json").write_text(
        json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("A7_NATIVE_OBSERVER_NEGATIVE_BOTH_PASS variants=L,R "
          "physical=sampled-native pupil=UNPROVEN motor=OFF", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif len(sys.argv) == 2:
        geometry.publish_arm(ARTIFACT, sys.argv[1], run_one)
    else:
        raise SystemExit("invalid A7 probe invocation")
