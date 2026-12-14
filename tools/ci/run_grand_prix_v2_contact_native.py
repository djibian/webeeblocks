#!/usr/bin/env python3
"""Strict Webots R2025a contact witness for #825, never flight PASS.

No synthetic success, no pooled result files, no motorized commands. Requires
reciprocal vehicle/L contact points on all four arms after forced overlap.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ci.grand_prix_u_log_capture import require_no_terminal_crash
from tools.grand_prix.course_static_world_v2 import static_course_world
from tools.grand_prix.route_courses_v2 import reference_course
from tools.grand_prix.route_solid_v2 import corner_boxes, HEIGHT

CLAIM = "full-course-native-L-contact-teleport-no-flight"
DEFAULT_INDICES = (0, 5, 6, 11)
# Kept inside the existing required geometry job's always-uploaded artifact.
OUT = ROOT / "ci-artifacts/grand-prix-u-geometry/route-contact-native"


def probe_scene(index):
    course = reference_course(index)
    scene = static_course_world(course)
    if (scene.count('controller "<none>"') != 1 or
            scene.count('window "<none>"') != 1 or
            scene.count("DEF GP_V2_L_") != 4 or
            scene.count("DEF GP_V2_H_") != 3 * course.count or
            scene.count("DEF GP_V2_FINAL_") != 4 or
            scene.count("boundingObject Box { size ") != 8 + 3 * course.count or
            "GP_ROUTE_EVALUATOR" in scene or "controllerArgs" in scene or
            'controller "grand_prix_route_flight"' in scene):
        raise RuntimeError("refusing noncanonical/in-flight native contact scene")
    return scene.replace('controller "<none>"',
                         'controller "grand_prix_v2_contact_probe"', 1)


def _check_arm(record, course, arm_index):
    target = corner_boxes(course.route)[arm_index]
    if (type(record) is not dict or record.get("claim") != CLAIM or
            record.get("configuration") != course.identifier or
            record.get("webots") != "R2025a" or
            record.get("timestep_ms") != 8 or
            record.get("source") != "Robot.getContactPoints(includeDescendants=True)" or
            record.get("target_source") != "Solid.getContactPoints(includeDescendants=False)" or
            record.get("target") != target.name):
        raise RuntimeError("native L contact witness identity mismatch")
    target_id = record.get("target_node_id")
    if type(target_id) is not int or target_id <= 0:
        raise RuntimeError("invalid native target ID")
    previous = -1
    seen_hit = False
    for phase in ("free", "collision"):
        observations = record.get(phase)
        if type(observations) is not list or len(observations) != 3:
            raise RuntimeError("incomplete native contact acquisition")
        for item in observations:
            if type(item) is not dict or set(item) != {"time_ms", "contacts", "target_contacts"}:
                raise RuntimeError("noncanonical native contact sample")
            clock, contacts = item["time_ms"], item["contacts"]
            target_contacts = item["target_contacts"]
            if (type(clock) is not int or clock <= previous or clock % 8 or
                    type(contacts) is not list or len(contacts) > 2048 or
                    type(target_contacts) is not list or len(target_contacts) > 2048):
                raise RuntimeError("stale/invalid native contact clock or collection")
            previous = clock
            for point in contacts + target_contacts:
                if (type(point) is not dict or set(point) != {"node_id", "point"} or
                        type(point["node_id"]) is not int or
                        not -(2**31) <= point["node_id"] < 2**31 or
                        type(point["point"]) is not list or len(point["point"]) != 3 or
                        any(type(v) not in (int, float) or not math.isfinite(v)
                            for v in point["point"])):
                    raise RuntimeError("invalid native contact value")
            for point in target_contacts:
                if point["node_id"] != target_id:
                    raise RuntimeError("target contact ID differs from queried Solid")
                if (abs(point["point"][0] - target.x) > target.sx / 2 + .002 or
                        abs(point["point"][1] - target.y) > target.sy / 2 + .002 or
                        abs(point["point"][2] - HEIGHT / 2) > HEIGHT / 2 + .002):
                    raise RuntimeError("native contact unrelated to target location")
                if any(math.dist(point["point"], own["point"]) <= 1e-6
                       for own in contacts):
                    seen_hit = True
            if phase == "free" and (contacts or target_contacts):
                raise RuntimeError("native contact at free-space baseline")
    if not seen_hit:
        raise RuntimeError("reciprocal real L contact not observed")


def check_native(record, course):
    """Four distinct real L Solids, reciprocal contacts and fresh 8-ms ticks."""
    _check_arm(record, course, 0)
    extra = record.get("additional")
    if type(extra) is not dict or set(extra) != {
            "target", "target_node_id", "free", "collision"}:
        raise RuntimeError("incomplete second-arm native contact witness")
    if extra["target_node_id"] == record["target_node_id"]:
        raise RuntimeError("native L arms share collider identity")
    if (type(extra["free"]) is not list or not extra["free"] or
            type(extra["free"][0]) is not dict or
            type(extra["free"][0].get("time_ms")) is not int or
            extra["free"][0]["time_ms"] <= record["collision"][-1]["time_ms"]):
        raise RuntimeError("stale second-arm native contact clock")
    _check_arm({**record, **extra}, course, 1)

    remaining = record.get("other_corner")
    if type(remaining) is not list or len(remaining) != 2:
        raise RuntimeError("incomplete second-corner native L contact witness")
    seen_ids = {record["target_node_id"], extra["target_node_id"]}
    previous_ms = extra["collision"][-1]["time_ms"]
    for arm_index, arm in enumerate(remaining, start=2):
        if type(arm) is not dict or set(arm) != {
                "target", "target_node_id", "free", "collision"}:
            raise RuntimeError("malformed second-corner native L witness")
        if arm["target_node_id"] in seen_ids:
            raise RuntimeError("duplicate native L arm collider identity")
        if (type(arm["free"]) is not list or not arm["free"] or
                type(arm["free"][0]) is not dict or
                type(arm["free"][0].get("time_ms")) is not int or
                arm["free"][0]["time_ms"] <= previous_ms):
            raise RuntimeError("stale second-corner native contact clock")
        _check_arm({**record, **arm}, course, arm_index)
        seen_ids.add(arm["target_node_id"])
        previous_ms = arm["collision"][-1]["time_ms"]


def native_run(home, indexes):
    OUT.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="invocation-", dir=OUT)).resolve()
    # Docker runs as root while Actions uploads from the host uid. Preserve
    # native failure logs as readable evidence without altering validation.
    folder.chmod(0o755)
    print("GP_V2_CONTACT_NATIVE_RUN_DIR " + str(folder), flush=True)
    version = home / "resources/version.txt"
    executable = home / "webots"
    if (not version.is_file() or version.read_text().strip() != "R2025a" or
            not executable.is_file() or not os.access(executable, os.X_OK)):
        raise RuntimeError("complete Webots R2025a required")
    results = []
    for position, index in enumerate(indexes):
        course = reference_course(index)
        case = folder / f"{position:02d}-{course.identifier}"
        case.mkdir()
        scene = probe_scene(index)
        with tempfile.NamedTemporaryFile(
                mode="w", prefix="ci_gp_v2_contact_", suffix=".wbt",
                dir=ROOT / "worlds", encoding="utf-8", delete=False) as target:
            target.write(scene)
            world = Path(target.name)
        evidence = case / "native.json"
        log = case / "native.log"
        env = dict(os.environ, WEBOTS_HOME=str(home),
                   GP_V2_CONTACT_INDEX=str(index), GP_V2_CONTACT_OUT=str(evidence),
                   LIBGL_ALWAYS_SOFTWARE="true",
                   WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE="true")
        process = None
        try:
            with log.open("w") as stream:
                process = subprocess.Popen(
                    [str(executable), "--stdout", "--stderr", "--batch",
                     "--mode=fast", "--minimize", str(world)],
                    cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
                status = process.wait(timeout=120)
            require_no_terminal_crash(log)
            output = log.read_text(errors="replace")
            if (status != 0 or evidence.with_suffix(".failure.log").exists() or
                    "Traceback (most recent call last)" in output or
                    any(line.startswith("ERROR:") for line in output.splitlines())):
                raise RuntimeError("native contact Webots failure (exit=" +
                                   str(status) + "): " + str(log))
            if not evidence.is_file():
                raise RuntimeError("missing native contact output")
            data = evidence.read_bytes()
            record = json.loads(data)
            check_native(record, course)
            witness = "GP_V2_CONTACT_NATIVE " + json.dumps(
                record, sort_keys=True, allow_nan=False)
            if output.splitlines().count(witness) != 1:
                raise RuntimeError("native JSON and stdout contact evidence disagree")
            results.append(dict(configuration=course.identifier,
                                world_sha256=hashlib.sha256(scene.encode()).hexdigest(),
                                evidence_file=str(evidence.relative_to(folder)),
                                evidence_sha256=hashlib.sha256(data).hexdigest()))
            print("PASS bounded native four-arm L-contact witness (not mission/flight) " +
                  course.identifier, flush=True)
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
            world.unlink(missing_ok=True)
            world.with_name("." + world.stem + ".wbproj").unlink(missing_ok=True)
    summary = dict(claim=CLAIM, invocation=folder.name, webots="R2025a",
                   results=results)
    with tempfile.NamedTemporaryFile(
            mode="w", prefix=".summary-", suffix=".tmp",
            dir=folder, encoding="utf-8", delete=False) as target:
        pending = Path(target.name)
        target.write(json.dumps(summary, indent=2) + "\n")
    # NamedTemporaryFile defaults to 0600 under root in the R2025a container.
    # The exact atomic summary must also be readable by the artifact uploader.
    pending.chmod(0o644)
    try:
        os.replace(pending, folder / "summary.json")
    finally:
        pending.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="R2025a contact témoin natif, SANS VOL NI ADMISSION")
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--index", action="append", type=int, default=[])
    parser.add_argument("--all-12", action="store_true")
    args = parser.parse_args(argv)
    if not args.native:
        parser.error("--native mandatory: no synthetic contact PASS")
    if args.all_12 and args.index:
        parser.error("--all-12 and --index cannot be combined")
    indexes = (tuple(range(12)) if args.all_12 else
               tuple(args.index) if args.index else DEFAULT_INDICES)
    for index in indexes:
        reference_course(index)
    home = os.environ.get("WEBOTS_HOME")
    if not home:
        parser.error("WEBOTS_HOME must be an isolated official R2025a installation")
    native_run(Path(home), indexes)


if __name__ == "__main__":
    main()
