#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import hashlib
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

if __package__:
    from .localize_webots_world import localize_text
else:
    from localize_webots_world import localize_text

ROOT = Path(__file__).resolve().parents[2]
NEUTRAL_START = os.environ.get('WEBEEBLOCKS_CI_NEUTRAL_START') == '1'
ARTIFACT_ROOT = ROOT / "ci-artifacts" / ("progression-neutral-start" if NEUTRAL_START else "progression-sequence-mission")
WEBOTS_IMAGE = "cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099"
TEMP_WORLD = ROOT / "worlds" / "ci_progression_sequence.wbt"
TEMP_PROJECT = ROOT / "worlds" / ".ci_progression_sequence.wbproj"


def prepare_progression_world(source_world: str, *, neutral: bool) -> str:
    """Prepare the declared Robot Window, school-only flight role and local asset URLs.

    The neutral classroom proof must exercise the same real school controller
    as the Windows ZIP. The historical world must preserve its original pilot.
    """
    probe = "sequence_neutral_probe" if neutral else "sequence_probe"
    if source_world.count('window "blockly_v2"') != 1:
        raise ValueError("ambiguous source Robot Window identity")
    prepared = source_world.replace('window "blockly_v2"', f'window "{probe}"', 1)
    if neutral:
        craft = re.compile(
            r'(?m)(^\s*name "Crazyflie WebeeBlocks"\r?\n\s*controller )"crazyflie_runtime_v2"'
        )
        prepared, count = craft.subn(r'\g<1>"crazyflie_classroom_v2"', prepared)
        if count != 1:
            raise ValueError("expected exactly one pupil Crazyflie controller")
        if prepared.count('controller "crazyflie_classroom_v2"') != 1:
            raise ValueError("school-only controller role ambiguous")
    return localize_text(prepared, expected=4)


def native_context(world_name: str, source_world: str, prepared_world: str, *, neutral: bool) -> dict:
    """Archive input identities, not a claim of identical ODE contact dynamics.

    The scenario source and the actual role/URL-substituted world are
    different bytes. Both need explicit identities for future PASS/FAIL A/B
    comparisons; the Docker digest alone cannot attest host or contact state.
    """
    if world_name not in ('crazyflie_classroom_start.wbt', 'crazyflie_runtime_v2.wbt'):
        raise ValueError('unknown progression world')
    if neutral != (world_name == 'crazyflie_classroom_start.wbt'):
        raise ValueError('progression context mode/world mismatch')
    if prepared_world != prepare_progression_world(source_world, neutral=neutral):
        raise ValueError('prepared progression world does not match exact source roles')
    digest = lambda text: hashlib.sha256(text.encode('utf-8')).hexdigest()
    return {
        'schema': 'progression-native-source-context-v1',
        'claim': 'source-identities-only-not-reproducible-contact-physics',
        'neutral_start': neutral,
        'world_source_path': 'worlds/' + world_name,
        'world_source_sha256': digest(source_world),
        'prepared_world_path': 'worlds/ci_progression_sequence.wbt',
        'prepared_world_sha256': digest(prepared_world),
        'webots_container_image': WEBOTS_IMAGE,
        'browser_package': 'sha256-locked-ci-package',
        'unattested': [
            'host-kernel-and-runner', 'ODE-contact-solver-initial-state',
            'runtime-resolved-PROTO-assets',
        ],
    }


def instrument_position(source: str) -> str:
    """Observe GPS versus Supervisor coordinates without changing flight rules."""
    if 'sequence_ci_position' in source:
        raise ValueError('sequence position instrumentation already present')
    # Accept only the two literal native MOVE entry forms. Preserve the route
    # diagnostic block verbatim; insert the CI counter before stable_since.
    move_command = "        command = CMD_MOVE;"
    move_entries = (
        "        command = CMD_MOVE;\n        stable_since = -1.0;",
        "        command = CMD_MOVE;\n#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n        printf(\"GP_HORIZONTAL_START id=%d t=%.9f x=%.9f y=%.9f gx=%.9f gy=%.9f yaw=%.9f speed=%.9f vx=%.9f vy=%.9f\\n\",\n               active_id, now, x, y, target_x, target_y, yaw, move_speed_limit, vx_global, vy_global);\n        fflush(stdout);\n#endif\n        stable_since = -1.0;",
    )
    if source.count(move_command) != 1 or sum(source.count(entry) for entry in move_entries) != 1:
        raise ValueError('ambiguous sequence position instrumentation: MOVE entry')
    move_entry = next(entry for entry in move_entries if source.count(entry) == 1)
    helper = r'''
#include <sys/time.h>
#include <time.h>

static long long sequence_ci_wall_ms(void) {
  struct timeval tv;
  if (gettimeofday(&tv, NULL) != 0)
    return -1;
  return (long long)tv.tv_sec * 1000 + tv.tv_usec / 1000;
}

// Distinguish realtime clock adjustments from genuine Webots-step stalls.
// This CI-only observation is not a mission clock or a deadline source.
static long long sequence_ci_monotonic_ms(void) {
  struct timespec ts;
  if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0)
    return -1;  // Unavailable observation: never infer an interval from -1.
  return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void sequence_ci_position(const char *phase, int request_id,
                                 WbNodeRef self, WbDeviceTag gps,
                                 WbFieldRef translation) {
  const double *value = wb_gps_get_values(gps);
  const double gps_copy[3] = {value[0], value[1], value[2]};
  value = wb_supervisor_node_get_position(self);
  const double world_copy[3] = {value[0], value[1], value[2]};
  value = wb_supervisor_field_get_sf_vec3f(translation);
  printf("WEBEEBLOCKS_SEQUENCE_CI_POSITION phase=%s request=%d time=%.9f node=%d gps=%.9f,%.9f,%.9f world=%.9f,%.9f,%.9f translation=%.9f,%.9f,%.9f\n",
         phase, request_id, wb_robot_get_time(), wb_supervisor_node_get_id(self),
         gps_copy[0], gps_copy[1], gps_copy[2],
         world_copy[0], world_copy[1], world_copy[2], value[0], value[1], value[2]);
  fflush(stdout);
}


static void sequence_ci_native_land(int request_id, double now, WbNodeRef self) {
  // Read-only Supervisor observations: contact locations are not contact forces.
  // Keep the on-line volume bounded; a partial array is explicitly labelled.
  const double *observed_velocity = wb_supervisor_node_get_velocity(self);
  double velocity[6] = {NAN, NAN, NAN, NAN, NAN, NAN};
  // Webots may reuse API-owned memory; snapshot velocity before reading contacts.
  if (observed_velocity != NULL)
    for (int i = 0; i < 6; ++i)
      velocity[i] = observed_velocity[i];
  int contact_count = -1;
  WbContactPoint *points = wb_supervisor_node_get_contact_points(self, true, &contact_count);
  const int shown = contact_count < 6 ? contact_count : 6;
  int valid = observed_velocity != NULL && contact_count >= 0 &&
              (contact_count == 0 || points != NULL);
  if (valid) {
    for (int i = 0; i < 6; ++i)
      if (!isfinite(velocity[i]))
        valid = 0;
    for (int i = 0; i < shown; ++i)
      for (int axis = 0; axis < 3; ++axis)
        if (!isfinite(points[i].point[axis]))
          valid = 0;
  }
  printf("WEBEEBLOCKS_SEQUENCE_CI_LAND_NATIVE id=%d t=%.9f status=%s contacts=%d shown=%d",
         request_id, now, valid ? "OBSERVED" : "UNPROVEN", contact_count, shown);
  if (valid) {
    printf(" velocity=%.9f,%.9f,%.9f,%.9f,%.9f,%.9f",
           velocity[0], velocity[1], velocity[2],
           velocity[3], velocity[4], velocity[5]);
    for (int i = 0; i < shown; ++i)
      printf(" cp%d=%d:%.9f,%.9f,%.9f", i, points[i].node_id,
             points[i].point[0], points[i].point[1], points[i].point[2]);
  }
  printf("\n");
  fflush(stdout);
}

'''
    edits = (
        ('int main(void) {', helper + 'int main(void) {'),
        ('  send_text(PREFIX " READY");',
         '  printf("WEBEEBLOCKS_SEQUENCE_CI_STARTUP legacy=%d evaluators=%d sequence=%d\\n",\n'
         '         wb_supervisor_node_get_from_def("WEBEEBLOCKS_LEGACY_SCENE") != 0,\n'
         '         wb_supervisor_node_get_from_def("WEBEEBLOCKS_LEGACY_EVALUATORS") != 0,\n'
         '         wb_supervisor_node_get_from_def("WEBEEBLOCKS_SEQUENCE_SCENE") != 0);\n'
         '  sequence_ci_position("ready", -1, self_node, gps, translation_field);\n'
         '  send_text(PREFIX " READY");'),
        ('      request_t request = parse_request(message);',
         '      request_t request = parse_request(message);\n'
         '      sequence_ci_position(message, request.id, self_node, gps, translation_field);'),
        ('          if (request.scene_nonce[0]) {',
         '          sequence_ci_position("scene-selected", request.id, self_node, gps, translation_field);\n'
         '          if (request.scene_nonce[0]) {'),
        # CI-only observations of the unchanged LAND controller, sampled at
        # 128 ms in free descent and every 8 ms near the ground. These are
        # *commanded* motor values, not measured thrust or contact forces.
        ('  double reset_max_stable = 0.0;',
         '  double reset_max_stable = 0.0;\n'
         '  unsigned long sequence_ci_land_samples = 0;\n'
         '  unsigned long sequence_ci_land_step_samples = 0;\n'
         '  unsigned long sequence_ci_move_samples = 0;'),
        # CI-only paired clocks for the already-active MOVE: never change
        # simulated deadlines, student behavior, response codes or oracles.
        (move_entry, move_entry[:-len("        stable_since = -1.0;")] +
         "        sequence_ci_move_samples = 0;\n"
         "        stable_since = -1.0;"),
        # Read-only, bounded sample after wb_robot_step has *returned* during
        # LAND. When a LAND response times out, absence of this marker after
        # a POST_CONTACT marker separates a blocked Webots step from a blocked
        # contact read; this is not a mission clock or a new acceptance oracle.
        ('    const double now = wb_robot_get_time();',
         '    const double now = wb_robot_get_time();\n'
         '    if (command == CMD_LAND && sequence_ci_land_step_samples++ % 32 == 0) {\n'
         '      printf("WEBEEBLOCKS_SEQUENCE_CI_LAND_NEXT_STEP id=%d t=%.9f wall_ms=%lld monotonic_ms=%lld\\n",\n'
         '             active_id, now, sequence_ci_wall_ms(), sequence_ci_monotonic_ms());\n'
         '      fflush(stdout);\n'
         '    }'),
        ('    if (command != CMD_IDLE && command != CMD_RESET &&',
         '    if (command == CMD_MOVE && sequence_ci_move_samples++ % 128 == 0) {\n'
         '      printf("WEBEEBLOCKS_SEQUENCE_CI_MOVE id=%d sim=%.9f elapsed_sim=%.9f wall_ms=%lld monotonic_ms=%lld x=%.9f y=%.9f z=%.9f roll=%.9f pitch=%.9f\\n",\n'
         '             active_id, now, now - action_start, sequence_ci_wall_ms(), sequence_ci_monotonic_ms(), x, y, z,\n'
         '             actual.roll, actual.pitch);\n'
         '      fflush(stdout);\n'
         '    }\n'
         '    if (command != CMD_IDLE && command != CMD_RESET &&'),
        # The first sample belongs to this LAND request, including after RESET.
        # Without a reset, later LAND attempts can miss their initial 128 ms window.
        ('        command = CMD_LAND;\n        stable_since = -1.0;',
         '        command = CMD_LAND;\n'
         '        sequence_ci_land_samples = 0;\n'
         '        sequence_ci_land_step_samples = 0;\n'
         '        stable_since = -1.0;'),
        ('      wb_motor_set_velocity(m4, motor_power(power.m4));',
         '      wb_motor_set_velocity(m4, motor_power(power.m4));\n'
         '      if (command == CMD_LAND &&\n'
         '          (z <= origin_z + 0.15 || sequence_ci_land_samples % 16 == 0)) {\n'
         '        printf("WEBEEBLOCKS_SEQUENCE_CI_LAND id=%d t=%.9f x=%.9f y=%.9f z=%.9f vx=%.9f vy=%.9f vz=%.9f roll=%.9f pitch=%.9f des_vx=%.9f des_vy=%.9f des_z=%.9f motor1=%.9f motor2=%.9f motor3=%.9f motor4=%.9f\\n",\n'
         '               active_id, now, x, y, z, vx_global, vy_global, vz,\n'
         '               actual.roll, actual.pitch, desired.vx, desired.vy,\n'
         '               desired.altitude, -motor_power(power.m1),\n'
         '               motor_power(power.m2), -motor_power(power.m3),\n'
         '               motor_power(power.m4));\n'
         '        fflush(stdout);\n'
         '        sequence_ci_native_land(active_id, now, self_node);\n'
         '        printf("WEBEEBLOCKS_SEQUENCE_CI_LAND_POST_CONTACT id=%d t=%.9f\\n", active_id, now);\n'
         '        fflush(stdout);\n'
         '      }\n'
         '      if (command == CMD_LAND)\n'
         '        ++sequence_ci_land_samples;'),
        ('          trace_land();',
         '          sequence_ci_position("land-stop", active_id, self_node, gps, translation_field);\n'
         '          trace_land();'),
    )
    for before, after in edits:
        if source.count(before) != 1:
            raise ValueError('ambiguous sequence position instrumentation: ' + before)
        source = source.replace(before, after, 1)
    return source


def instrument_sequence_step(source: str, *, selected: str) -> str:
    """Opt-in #637 step timing on the real sequence-collision R2025a path.

    The default source remains byte-identical. In the explicit diagnostic
    mode reuse the same timed wb_robot_step wrapper as the autonomous probe,
    without adding its extra RESET_PHASE instrumentation.
    """
    if selected == "0":
        return source
    if selected != "1":
        raise ValueError("invalid native sequence step timing selection")
    import importlib.util
    instrument_path = ROOT / "experiments/runtime-reset-phase/instrument.py"
    spec = importlib.util.spec_from_file_location("reset_step_probe", instrument_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.instrument_step(source)


def run(command: list[str], *, cwd: Path = ROOT, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        text=True,
        check=False,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )


def fail(message: str, detail: str | None = None) -> int:
    print(f"FAIL progression mission evidence: {message}", file=sys.stderr)
    if detail:
        print(detail, file=sys.stderr)
    return 1


def cleanup_temp_world() -> None:
    for path in (TEMP_WORLD, TEMP_PROJECT):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def shared_native_regression_commands(delegated_sha: str | None) -> str:
    """Independent mechanical shell tests, never a scene-specific flight."""
    if delegated_sha is not None:
        if not re.fullmatch(r"[0-9a-f]{40}", delegated_sha):
            raise ValueError("invalid delegated native regression subject")
        return ("printf '%s\\n' 'DELEGATED, NOT_EXECUTED: shared native LAND, "
                "airborne-idle, idle-stop; required shard 0; " + delegated_sha + "'")
    return r'''
# Additional #637 regression; the complete browser campaign below is unchanged.
python3 /workspace/tools/ci/run_land_contact_regression.py \
  --home /usr/local/webots --xvfb /usr/bin/Xvfb \
  --out /workspace/ci-artifacts/progression-sequence-mission/land-contact-regression
# Separate adversarial native attitude fail-safe; original LAND oracle above unchanged.
python3 /workspace/tools/ci/run_land_contact_regression.py \
  --case airborne-idle \
  --home /usr/local/webots --xvfb /usr/bin/Xvfb \
  --out /workspace/ci-artifacts/progression-sequence-mission/airborne-idle-failsafe
# Completed TAKEOFF followed by STOP must not re-emit an error for the old ID.
python3 /workspace/tools/ci/run_land_contact_regression.py \
  --case idle-stop \
  --home /usr/local/webots --xvfb /usr/bin/Xvfb \
  --out /workspace/ci-artifacts/progression-sequence-mission/idle-stop-response
'''.strip()


ALT_SMOKE_READY = "WEBEEBLOCKS_ALTITUDE_READY scene=altitude-v1 oracle=progression-altitude-3d-v1"
ALT_SMOKE_FLIGHT = "WEBEEBLOCKS_RUNTIME_V2 READY"
ALT_SMOKE_REFUSAL = "WEBEEBLOCKS_ALTITUDE_FATAL invalid scene identity or geometry"
ALT_SMOKE_EXIT2 = "'progression_altitude_v1' controller exited with status: 2."

def altitude_smoke_observed(text, negative):
    if negative:
        return ALT_SMOKE_REFUSAL in text and ALT_SMOKE_EXIT2 in text and ALT_SMOKE_FLIGHT in text and "WEBEEBLOCKS_ALTITUDE_READY" not in text
    return ALT_SMOKE_READY in text and ALT_SMOKE_FLIGHT in text and "WEBEEBLOCKS_ALTITUDE_ATTEMPT attempt=1" in text

def validate_altitude_smoke(text, negative):
    if not altitude_smoke_observed(text, negative):
        raise RuntimeError("original observation and stronger matched markers missing")
    if "WEBEEBLOCKS_RUNTIME_V2 FATAL" in text or "WEBEEBLOCKS_RUNTIME_V2 ERROR" in text:
        raise RuntimeError("unexpected runtime failure")
    if not negative and ("WEBEEBLOCKS_ALTITUDE_FATAL" in text or "WEBEEBLOCKS_ALTITUDE_ERROR" in text):
        raise RuntimeError("unexpected altitude failure")
    altitude_exits = [line for line in text.splitlines()
                      if "'progression_altitude_v1' controller exited with status:" in line]
    if altitude_exits != (["WARNING: " + ALT_SMOKE_EXIT2] if negative else []):
        raise RuntimeError("unexpected altitude evaluator exit status")
    if "'crazyflie_classroom_v2' controller exited with status:" in text:
        raise RuntimeError("unexpected classroom flight controller exit status")
    if negative and (text.splitlines().count(ALT_SMOKE_REFUSAL) != 1 or
                     text.count("WEBEEBLOCKS_ALTITUDE_FATAL") != 1 or
                     "WEBEEBLOCKS_ALTITUDE_ATTEMPT" in text or
                     "WEBEEBLOCKS_ALTITUDE_ERROR" in text):
        raise RuntimeError("ambiguous intended refusal")
    if "XIO:  fatal IO error" in text or "The X11 connection broke" in text:
        raise RuntimeError("X11 retirement failure persists")

def retire_altitude_smoke(negative):
    import prepare_classroom_altitude_smoke as scene
    from localize_webots_world import localize
    from grand_prix_u_log_capture import (
        NativeLogCapture, owned_process_group_state, require_no_fatal_exit_statuses,
        require_no_terminal_crash, stop_groups,
    )
    if not os.environ.get("DISPLAY"):
        raise RuntimeError("outer display missing")
    launcher = shutil.which("webots")
    if not launcher:
        raise RuntimeError("Webots launcher missing")
    root = Path(os.environ["WEBEEBLOCKS_CI_ARTIFACT_DIR"])
    root.mkdir(parents=True, exist_ok=True)
    stem = "altitude-wrong-timestep" if negative else "altitude-native-smoke"
    log = root / (stem + ".log")
    world_archive = root / (stem + ".wbt")
    seal = root / (stem + "-retirement.json")
    if any(path.exists() for path in (log, world_archive, seal)):
        raise RuntimeError("stale altitude smoke evidence")
    project = scene.OUTPUT.with_name("." + scene.OUTPUT.stem + ".wbproj")
    if scene.OUTPUT.exists() or project.exists():
        raise RuntimeError("unknown temporary world/project already exists")
    original = scene.compose(scene.START.read_text(encoding="utf-8"), scene.SCENE.read_text(encoding="utf-8"))
    prepared = original
    if negative:
        if original.count("basicTimeStep 32") != 1:
            raise RuntimeError("original 32ms world not established")
        prepared = original.replace("basicTimeStep 32", "basicTimeStep 64", 1)
    world_owned = False
    capture = None
    proc = None
    normal = False
    started = time.monotonic()
    try:
        with scene.OUTPUT.open("x", encoding="utf-8") as world:
            world_owned = True
            world.write(prepared)
        # Exact pinned R2025a assets from the running R2025a image, rather
        # than a network request during this native observation (403 can
        # produce an incomplete world before the controller starts).
        localize(scene.OUTPUT, scene.OUTPUT, 4)
        prepared = scene.OUTPUT.read_text(encoding="utf-8")
        world_archive.write_text(prepared, encoding="utf-8")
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
                        if altitude_smoke_observed(text, negative):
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
        validate_altitude_smoke(log.read_text(encoding="utf-8", errors="replace"), negative)
        result = dict(negative=negative, launcher_exit=proc.returncode, group=group,
                      eof=True, strict_retirement=True, display=os.environ["DISPLAY"],
                      launch_to_trigger_s=round(trigger-started, 3),
                      trigger_to_eof_s=round(time.monotonic()-trigger, 3),
                      world_sha256=hashlib.sha256(prepared.encode()).hexdigest(),
                      claim="native-startup-observation-and-retirement-only")
        seal.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
        print(json.dumps(result), flush=True)
        if negative:
            print("PASS Activity 2 native 64ms timestep rejected before READY (Webots exit 0)", flush=True)
        else:
            print("PASS two independent native R2025a controllers started with exact Activity 2 geometry", flush=True)
        return 0
    finally:
        if world_owned:
            if (scene.OUTPUT.exists() and
                    scene.OUTPUT.read_text(encoding="utf-8").count("# WEBEEBLOCKS_ALTITUDE_NATIVE_SMOKE_V1") != 1):
                raise ValueError("refusing to delete an unrecognized test world")
            scene.OUTPUT.unlink(missing_ok=True)
            project.unlink(missing_ok=True)

def native_completion(events: Path):
    """Observe a complete terminal browser row; this is not mission admission."""
    if not events.exists():
        return None
    data = events.read_bytes()
    rows = [json.loads(row) for row in data.split(b"\n")[:-1] if row]
    if any(row.get("event") in ("ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION")
           for row in rows):
        raise RuntimeError("browser reported a failure")
    done = [row for row in rows if row.get("event") == "PRECISE_MISSION_TEST_COMPLETE"]
    if not done:
        return None
    if len(done) != 1 or rows[-1] != done[0]:
        raise RuntimeError("ambiguous completion boundary")
    # Do not stop on a complete terminal row followed by an in-flight write.
    return done[0] if data.endswith(b"\n") else None


# The isolated sequence/precision browser witness admits both historical
# and classroom worlds, not the separate intentional status-2 A2 smoke.
SEQUENCE_RETIREMENT_CONTROLLERS = (
    "crazyflie_classroom_v2", "crazyflie_runtime_v2", "progression_sequence_3d",
)


def require_native_retirement(artifact: Path) -> None:
    """Bind the seal to the closed browser transcript and native log."""
    from grand_prix_u_log_capture import require_no_controller_exit_statuses
    completion = native_completion(artifact / "browser-events.jsonl")
    seal = json.loads((artifact / "native-retirement.json").read_text(encoding="utf-8"))
    if (completion is None or seal.get("completion_event") != completion["event"] or
            type(completion.get("wall_ms")) is not int or
            seal.get("completion_wall_ms") != completion["wall_ms"] or
            type(seal.get("launcher_exit")) is not int or seal["launcher_exit"] != 0 or
            seal.get("claim") != "retirement-only-not-mission-pass" or
            any(seal.get(key) is not True for key in
                ("owned_group_absent", "stdout_eof", "no_escalation"))):
        raise RuntimeError("normal Webots retirement seal missing or inconsistent")
    require_no_controller_exit_statuses(
        (artifact / "native-retirement.log").read_text(encoding="utf-8", errors="replace"),
        SEQUENCE_RETIREMENT_CONTROLLERS,
    )


def retire_native_progression() -> int:
    # Called only by the existing container witness with an outer Xvfb.
    from grand_prix_u_log_capture import (
        NativeLogCapture, require_no_fatal_exit_statuses, require_no_terminal_crash,
        stop_groups,
    )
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
                        completion = native_completion(events)
                        if completion is not None:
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
    print("PROGRESSION_NATIVE_RETIREMENT " + json.dumps(result), flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Native sequence and precision missions")
    parser.add_argument("--delegate-shared-regressions", action="store_true",
                        help="canonical exact-subject shard 1; shard 0 remains required")
    args = parser.parse_args()
    delegated_sha = None
    if args.delegate_shared_regressions:
        delegated_sha = os.environ.get("WEBEEBLOCKS_CI_TARGET_SHA", "")
        if (not NEUTRAL_START or not re.fullmatch(r"[0-9a-f]{40}", delegated_sha)
                or subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                           text=True).strip() != delegated_sha):
            return fail("shared native regression delegation requires exact neutral shard subject")
    timing_selection = os.environ.get("WEBEEBLOCKS_SEQUENCE_CI_STEP_TIMING", "0")
    if timing_selection not in ("0", "1"):
        return fail("invalid native sequence step timing selection")
    if shutil.which("docker") is None:
        return fail("docker is unavailable")
    cleanup_temp_world()
    shutil.rmtree(ARTIFACT_ROOT, ignore_errors=True)
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)

    checks = [
        ["python3", "-m", "py_compile", "tools/ci/run_land_contact_regression.py"],
        ["python3", "tools/ci/test_progression_land_instrumentation.py"],
        ["python3", "tools/ci/test_land_contact_summary.py"],
        [sys.executable, "tools/ci/test_classroom_altitude_smoke_world.py"],
        [sys.executable, "tools/ci/test_classroom_altitude_scene_ack.py"],
        ["node", "--check", "plugins/robot_windows/altitude_scene_ack_probe/altitude_scene_ack_probe.js"],
        [sys.executable, "tools/ci/test_progression_sequence_3d_native.py"],
        ["node", "tools/ci/test_progression_sequence_contract.js"],
        ["node", "--check", "plugins/robot_windows/sequence_probe/sequence_probe.js"],
    ]
    for command in checks:
        result = run(command, capture=True)
        if result.returncode:
            return fail("progression mission source validation failed", result.stdout)

    world_name = 'crazyflie_classroom_start.wbt' if NEUTRAL_START else 'crazyflie_runtime_v2.wbt'
    source_world = (ROOT / "worlds" / world_name).read_text(encoding="utf-8")
    if source_world.count('window "blockly_v2"') != 1:
        return fail("Runtime v2 world Robot Window identity is ambiguous")
    markers = (
        "WEBEEBLOCKS_SEQUENCE_MISSION_V1_BEGIN",
        "WEBEEBLOCKS_PRECISE_MOVEMENT_MISSION_V1_BEGIN",
        'name "Crazyflie WebeeBlocks"',
        'name "Progression sequence evaluator"',
        '"sequence-evaluator-v1"',
        'name "Progression precise movement evaluator"',
        '"precise-evaluator-v1"',
    ) if not NEUTRAL_START else (
        'DEF WEBEEBLOCKS_CLASSROOM_START_WORLD WorldInfo {',
        'name "Crazyflie WebeeBlocks"', 'name "Progression sequence evaluator"',
        '"sequence-evaluator-v1"',
    )
    for marker in markers:
        if marker not in source_world:
            return fail(f"missing progression world marker: {marker}")
    try:
        prepared_world = prepare_progression_world(source_world, neutral=NEUTRAL_START)
    except ValueError as exc:
        return fail("progression preparation denied: " + str(exc))
    TEMP_WORLD.write_text(prepared_world, encoding="utf-8")
    TEMP_PROJECT.write_text(
        "Webots Project File version R2025a\nrobotWindow: Crazyflie WebeeBlocks\n",
        encoding="utf-8",
    )

    (ARTIFACT_ROOT / 'native-context.json').write_text(
        json.dumps(native_context(world_name, source_world, prepared_world, neutral=NEUTRAL_START),
                   sort_keys=True, indent=2) + '\n', encoding='utf-8')

    try:
        pull = run(["docker", "pull", WEBOTS_IMAGE], capture=True)
        if pull.returncode:
            return fail("pinned Webots image could not be prepared", pull.stdout)

        controller = ROOT / "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c"
        original = controller.read_bytes()
        diagnostic_source = instrument_position(original.decode("utf-8"))
        diagnostic = instrument_sequence_step(diagnostic_source, selected=timing_selection).encode("utf-8")
        (ARTIFACT_ROOT / "runtime-original.c").write_bytes(original)
        (ARTIFACT_ROOT / "runtime-instrumented.c").write_bytes(diagnostic)
        (ARTIFACT_ROOT / "runtime-source-sha256.json").write_text(json.dumps({
            "original": hashlib.sha256(original).hexdigest(),
            "instrumented": hashlib.sha256(diagnostic).hexdigest(),
            "step_timing_enabled": timing_selection == "1",
        }, indent=2) + "\n", encoding="utf-8")
        # Compile the school executable from the ORIGINAL flight C bytes,
        # not from the temporary CI diagnostics inserted for the legacy probe.
        # The same clean native build also produces the independent sequence
        # observer in its real controllers/progression_sequence_3d directory.
        # The earlier throwaway build was only a compile check, not a flight.
        # The actual observer is executed below, with its native READY oracle.
        # This is a distinct, executable artifact; the physical runtime's
        # generated-input hash lock is never weakened or rewritten.
        classroom_built = run([
            "docker", "run", "--rm",
            "-v", f"{ROOT}:/workspace",
            "-w", "/workspace/controllers/crazyflie_runtime_v2",
            WEBOTS_IMAGE,
            "bash", "-lc", "make -C ../progression_altitude_v1 clean && make -C ../progression_altitude_v1 && make -C ../progression_orientation_3d clean && make -C ../progression_orientation_3d && test -s ../progression_orientation_3d/progression_orientation_3d && make -C ../crazyflie_classroom_v2 clean && make -C ../crazyflie_classroom_v2 && test -s ../crazyflie_classroom_v2/crazyflie_classroom_v2 && make -C ../progression_sequence_3d clean && make -C ../progression_sequence_3d && test -s ../progression_sequence_3d/progression_sequence_3d",
        ], capture=True)
        (ARTIFACT_ROOT / "classroom-original-build.log").write_text(
            classroom_built.stdout or "", encoding="utf-8")
        if classroom_built.returncode:
            return fail("independent classroom native R2025a build from unmodified flight source failed",
                        (classroom_built.stdout or "")[-6000:])

        # The existing legacy probe still requires its position/timing
        # diagnostics. Never mistake THAT instrumented build for a classroom
        # product build. Always restore the original C source in finally.
        try:
            controller.write_bytes(diagnostic)
            built = run([
                "docker", "run", "--rm",
                "-v", f"{ROOT}:/workspace",
                "-w", "/workspace/controllers/crazyflie_runtime_v2",
                WEBOTS_IMAGE,
                "bash", "-lc", "make clean && make",
            ], capture=True)
        finally:
            controller.write_bytes(original)
        (ARTIFACT_ROOT / "build.log").write_text(built.stdout or "", encoding="utf-8")
        if built.returncode:
            return fail("Runtime v2 diagnostic progression build failed",
                        (built.stdout or "")[-6000:])

        browser_image = subprocess.check_output(
            [sys.executable, str(ROOT / "tools/ci/prepare_webots_browser.py"), "chrome"], text=True,
        ).strip()
        (ARTIFACT_ROOT / 'browser-image.txt').write_text(browser_image + '\n', encoding='ascii')
        inner = r'''
set -e
python3 /workspace/tools/test_prepare_webots_apt.py
# Independent real-Webots process loading witness, *only* in normal shard 0.
# It is neither a flight PASS nor an SCENE ACK/RESET/Save/Open assertion.
if [ "WB_ALTITUDE_NATIVE_SMOKE_ENABLED" = "1" ]; then
  # The same preassembled 32ms scene and its sole 64ms mutation retain
  # their independent observations; only their retirement boundary changes.
  # Each has its original outer deadline and a live X server until EOF.
  timeout -k 5s 75s xvfb-run -a -e /dev/stderr python3 /workspace/tools/ci/run_progression_sequence_mission.py --retire-altitude-smoke positive
  timeout -k 5s 75s xvfb-run -a -e /dev/stderr python3 /workspace/tools/ci/run_progression_sequence_mission.py --retire-altitude-smoke negative
fi
# Historical preassembled orientation startup (#990): actual SCENE import
# and two native READY witnesses remain below; real pupil flight is shard 1.
WB_SHARED_NATIVE_REGRESSION_COMMANDS
# Configure native Robot Window BEFORE the scene-ACK witness.
chmod +x /workspace/tools/ci/webots_runtime_v2_browser.sh
mkdir -p /workspace/ci-artifacts/progression-sequence-mission /root/.config/Cyberbotics
printf "%s\n" \
  "[RobotWindow]" \
  "browser=/workspace/tools/ci/webots_runtime_v2_browser.sh" \
  "newBrowserWindow=false" \
  > /root/.config/Cyberbotics/Webots-R2025a.conf
# Distinct, observable Webots canopy mission: intentionally experimental.
# This is a raw backend command test, not proof of a Blockly pupil program.
if [ "WB_CANOPY_NATIVE_FLIGHT_ENABLED" = "1" ]; then
  python3 /workspace/tools/ci/run_classroom_altitude_canopy.py
  # Separate actual Blockly 13/.wbb→AST→interpreter witness; both worlds are
  # isolated and each starts the original school pilot and native C oracle.
  python3 /workspace/tools/ci/run_classroom_altitude_pupil.py
fi
# This additional witness is school-only; never a program / flight PASS.
if [ "WB_ALTITUDE_NATIVE_SMOKE_ENABLED" = "1" ]; then
  timeout -k 5s 115s xvfb-run -a -e /dev/stderr python3 /workspace/tools/ci/run_classroom_altitude_scene_ack.py
fi
python3 /workspace/tools/ci/runtime_wwi_event_server.py \
  --output /workspace/ci-artifacts/progression-sequence-mission/browser-events.jsonl &
server=$!
trap "kill $server 2>/dev/null || true" EXIT
sleep 0.5
# Behavioral native witness, not viewport acceptance (same CI boundary as #1098).
# Keep the actual Robot Window, real-time physics, complete mission oracles and wall budget.
timeout -k 5s 260s xvfb-run -a -e /dev/stderr python3 /workspace/tools/ci/run_progression_sequence_mission.py --retire-native
'''.strip()
        inner = inner.replace("WB_SHARED_NATIVE_REGRESSION_COMMANDS",
                              shared_native_regression_commands(delegated_sha))
        inner = inner.replace('WB_ALTITUDE_NATIVE_SMOKE_ENABLED', '0' if NEUTRAL_START else '1')
        inner = inner.replace('WB_CANOPY_NATIVE_FLIGHT_ENABLED', '1' if NEUTRAL_START else '0')
        inner = inner.replace('progression-sequence-mission', ARTIFACT_ROOT.name)

        # Reuse the locked R2025a closure already qualified by outcome freshness.
        # Preparation must finish before the native deadlines begin; no remote
        # PROTO fallback, source mutation or weaker flight oracle.
        from runtime_v2_outcome_assets import prepare as prepare_assets
        with tempfile.TemporaryDirectory(prefix="webeeblocks-progression-assets-") as temporary:
            try:
                local_classroom, projects = prepare_assets(
                    Path(temporary) / "assets", ROOT / "worlds/crazyflie_classroom_start.wbt",
                    ARTIFACT_ROOT / "prepared-assets.json",
                )
            except (OSError, ValueError, RuntimeError) as exc:
                return fail(f"CI asset preparation failed (no native launch): {exc}")
            env = os.environ.copy()
            run_result = subprocess.run(
                [
                    "docker", "run", "--rm",
                    "-e", "LIBGL_ALWAYS_SOFTWARE=true",
                    "-e", "WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE=true",
                    "-e", f"WEBEEBLOCKS_CI_ARTIFACT_DIR=/workspace/ci-artifacts/{ARTIFACT_ROOT.name}",
                    "-v", f"{ROOT}:/workspace",
                    "-v", f"{projects}:/usr/local/webots/projects:ro",
                    "-v", f"{local_classroom}:/tmp/webeeblocks-local-classroom.wbt:ro",
                    "-e", "WEBEEBLOCKS_CI_LOCAL_CLASSROOM_SOURCE=/tmp/webeeblocks-local-classroom.wbt",
                    "-w", "/workspace",
                    browser_image,
                    "bash", "-lc", inner,
                ],
                cwd=ROOT,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                check=False,
            )
        webots_log = run_result.stdout or ""
        (ARTIFACT_ROOT / "webots.log").write_text(webots_log, encoding="utf-8")
        (ARTIFACT_ROOT / "exit-code.txt").write_text(str(run_result.returncode) + "\n", encoding="utf-8")
        if run_result.returncode != 0:
            return fail(f"Webots progression mission exited with {run_result.returncode}", webots_log[-14000:])
        if delegated_sha is not None:
            marker = ("DELEGATED, NOT_EXECUTED: shared native LAND, airborne-idle, "
                      "idle-stop; required shard 0; " + delegated_sha)
            if webots_log.splitlines().count(marker) != 1:
                return fail("missing exact shared native regression delegation marker", webots_log[-14000:])
            print(marker, flush=True)
        # The school-only flight binary does not carry the temporary legacy
        # diagnostic marker. Refuse preloaded scenes in the prepared world;
        # the exact browser SCENE_UNAVAILABLE refusal is checked below.
        if NEUTRAL_START and (
            "DEF WEBEEBLOCKS_LEGACY_SCENE" in prepared_world or
            "DEF WEBEEBLOCKS_SEQUENCE_SCENE" in prepared_world
        ):
            return fail("neutral world contained a preloaded scenario")
        # The Python oracle deliberately has no such line. A shared READY or
        # RESULT message can never prove the native executable was selected.
        native_c_marker = (
            "WEBEEBLOCKS_SEQUENCE_3D_NATIVE_C_READY "
            "oracle=progression-sequence-3d-v1 scene=sequence-v1"
        )
        if native_c_marker not in webots_log:
            return fail("Activity 1 real Webots mission did not launch native C observer",
                        webots_log[-14000:])

        event_path = ARTIFACT_ROOT / "browser-events.jsonl"
        if not event_path.exists() or event_path.stat().st_size == 0:
            return fail("missing browser progression evidence", webots_log[-14000:])
        try:
            events = [json.loads(line) for line in event_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except Exception as exc:
            return fail(f"invalid browser progression evidence: {exc}")

        try:
            require_native_retirement(ARTIFACT_ROOT)
        except (OSError, ValueError, RuntimeError) as exc:
            return fail(f"invalid native retirement evidence: {exc}", webots_log[-14000:])

        errors = [event for event in events if event.get("event") in ("ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION")]
        if errors:
            detail = json.dumps(errors[0], ensure_ascii=False) + "\n--- Webots tail ---\n" + webots_log[-14000:]
            return fail("browser progression probe reported an error", detail)
        names = [event.get("event") for event in events]
        required = (
            "SEQUENCE_PROBE_READY",
            "SEQUENCE_SCENE_ISOLATED",
            "LEGACY_SCENE_RESTORED",
            "LEGACY_SCENE_REATTACHED",
            "SEQUENCE_SCENE_REATTACHED",
            "SEQUENCE_REATTACHED_RANGE",
            "SEQUENCE_ACHIEVED",
            "SEQUENCE_RESET_FRESH",
            "SEQUENCE_REPEAT_ACHIEVED",
            "SEQUENCE_REPEAT_RESET_FRESH",
            "SEQUENCE_NOT_ACHIEVED",
            "SEQUENCE_SECOND_RESET_FRESH",
            "SEQUENCE_FORWARD_ONLY_NOT_ACHIEVED",
            "SEQUENCE_THIRD_RESET_FRESH",
            "SEQUENCE_ALTERNATIVE_ACHIEVED",
            "SEQUENCE_MISSION_TEST_COMPLETE",
            "ELAPSED_TIME_WEBOTS",
            "PRECISE_INITIAL_RESET_FRESH",
            "PRECISE_ACHIEVED",
            "PRECISE_RESET_FRESH",
            "PRECISE_UNDERSHOOT_NOT_ACHIEVED",
            "PRECISE_UNDERSHOOT_RESET_FRESH",
            "PRECISE_OVERSHOOT_NOT_ACHIEVED",
            "PRECISE_OVERSHOOT_RESET_FRESH",
            "PRECISE_LATERAL_NOT_ACHIEVED",
            "PRECISE_LATERAL_RESET_FRESH",
            "PRECISE_COLLISION_NOT_ACHIEVED",
            "PRECISE_COLLISION_RESET_FRESH",
            "PRECISE_ALTERNATIVE_ACHIEVED",
            "PRECISE_MISSION_TEST_COMPLETE",
        )
        missing = [name for name in required if name not in names]
        if missing:
            return fail(f"missing causal progression events: {missing}", json.dumps(names))

        details = {name: next(event["detail"] for event in events if event.get("event") == name) for name in required}
        if NEUTRAL_START:
            refusals = [event for event in events if event.get('event') == 'NEUTRAL_TAKEOFF_REFUSED']
            if len(refusals) != 1 or refusals[0]['detail'] != {'code':'SCENE_UNAVAILABLE'}:
                return fail('missing exact native TAKEOFF refusal before scene preparation')
            if names.index('NEUTRAL_TAKEOFF_REFUSED') > names.index('SEQUENCE_SCENE_ISOLATED'):
                return fail('neutral TAKEOFF refusal did not precede scene selection')
        if details['SEQUENCE_SCENE_ISOLATED'] != {'scene':'sequence-v1'} or details['LEGACY_SCENE_RESTORED'] != {'scene':'legacy-v1'}:
            return fail('missing physical scene switch evidence')
        for event, scene in (("LEGACY_SCENE_REATTACHED", "legacy-v1"), ("SEQUENCE_SCENE_REATTACHED", "sequence-v1")):
            if details[event] != {"scene": scene, "requests": 1}:
                return fail(f"missing native reattachment acknowledgement: {event}")
        if abs(details["SEQUENCE_REATTACHED_RANGE"].get("front", -1) - 2.0) > 0.01:
            return fail("reattached Activity 1 did not restore isolated sensing")
        for name in ("SEQUENCE_ACHIEVED", "SEQUENCE_REPEAT_ACHIEVED", "SEQUENCE_ALTERNATIVE_ACHIEVED",
                     "PRECISE_ACHIEVED", "PRECISE_ALTERNATIVE_ACHIEVED"):
            if details[name] != {"status": "achieved"}:
                return fail(f"unexpected achieved event {name}: {details[name]}")
        # A1 and the legacy precision oracle share a physical C observer but
        # not the same outcome transport. A1 reasons belong exclusively to
        # the school broker; the hash-locked physical broker must still see
        # the original status-only A1 and precision negatives.
        for name in ("SEQUENCE_NOT_ACHIEVED", "SEQUENCE_FORWARD_ONLY_NOT_ACHIEVED"):
            expected = ({"status": "not-achieved", "reason": "wrong-pad"}
                        if NEUTRAL_START else {"status": "not-achieved"})
            if details[name] != expected:
                return fail(f"unexpected A1 negative event {name}: {details[name]}")
        for name in ("PRECISE_UNDERSHOOT_NOT_ACHIEVED",
                     "PRECISE_OVERSHOOT_NOT_ACHIEVED", "PRECISE_LATERAL_NOT_ACHIEVED"):
            if details[name] != {"status": "not-achieved"}:
                return fail(f"unexpected precision negative event {name}: {details[name]}")
        if details["PRECISE_COLLISION_NOT_ACHIEVED"] != {
            "status":"not-achieved", "runtime_code":"UNSAFE_OR_TIMEOUT", "completion_preserved":True
        }:
            return fail(f"unexpected collision event: {details['PRECISE_COLLISION_NOT_ACHIEVED']}")
        for name in ("SEQUENCE_RESET_FRESH", "SEQUENCE_REPEAT_RESET_FRESH", "SEQUENCE_SECOND_RESET_FRESH",
                     "SEQUENCE_THIRD_RESET_FRESH",
                     "PRECISE_INITIAL_RESET_FRESH", "PRECISE_RESET_FRESH", "PRECISE_UNDERSHOOT_RESET_FRESH",
                     "PRECISE_OVERSHOOT_RESET_FRESH", "PRECISE_LATERAL_RESET_FRESH", "PRECISE_COLLISION_RESET_FRESH"):
            if details[name] != {"code": "OUTCOME_UNAVAILABLE"}:
                return fail(f"outcome survived reset at {name}: {details[name]}")
        if details["SEQUENCE_MISSION_TEST_COMPLETE"] != {
            "canonical": "achieved", "repeat": "achieved", "negative": "not-achieved",
            "forwardOnly": "not-achieved", "alternative": "achieved"
        }:
            return fail(f"unexpected sequence mission summary: {details['SEQUENCE_MISSION_TEST_COMPLETE']}")
        if details["PRECISE_MISSION_TEST_COMPLETE"] != {
            "canonical": "achieved", "undershoot": "not-achieved", "overshoot": "not-achieved",
            "lateral": "not-achieved", "collision": "not-achieved", "alternative": "achieved"
        }:
            return fail(f"unexpected precise mission summary: {details['PRECISE_MISSION_TEST_COMPLETE']}")

        # Require actual native C transport selection in BOTH completed A1
        # negative flights, not merely the browser's formatted outcome.
        expected_reason = "wrong-pad" if NEUTRAL_START else "none"
        for attempt in (3, 4):
            line = (f"WEBEEBLOCKS_SEQUENCE_3D_RESULT attempt={attempt} "
                    f"status=not-achieved reason={expected_reason}")
            if not re.search(r"(?m)^" + re.escape(line) + r"$", webots_log):
                return fail(f"unexpected native A1 channel/attempt: {line}", webots_log[-14000:])

        for marker in (
            "WEBEEBLOCKS_SEQUENCE_3D_READY target_x=0.350 target_y=0.280",
            "WEBEEBLOCKS_SEQUENCE_3D_RESULT attempt=1 status=achieved",
            "WEBEEBLOCKS_SEQUENCE_3D_RESULT attempt=2 status=achieved",
            "WEBEEBLOCKS_SEQUENCE_3D_RESULT attempt=3 status=not-achieved",
            "WEBEEBLOCKS_SEQUENCE_3D_RESULT attempt=4 status=not-achieved",
            "WEBEEBLOCKS_SEQUENCE_3D_RESULT attempt=5 status=achieved",
            "WEBEEBLOCKS_PRECISE_RESULT attempt=6 status=achieved",
            "WEBEEBLOCKS_PRECISE_RESULT attempt=7 status=not-achieved",
            "WEBEEBLOCKS_PRECISE_RESULT attempt=8 status=not-achieved",
            "WEBEEBLOCKS_PRECISE_RESULT attempt=9 status=not-achieved",
            "WEBEEBLOCKS_PRECISE_COLLISION attempt=10",
            "WEBEEBLOCKS_PRECISE_RESULT attempt=10 status=not-achieved",
            "WEBEEBLOCKS_PRECISE_RESULT attempt=11 status=achieved",
        ):
            if marker not in webots_log:
                return fail(f"missing Webots progression marker: {marker}", webots_log[-14000:])
        if "ERROR:" in webots_log:
            return fail("Webots emitted an ERROR line", webots_log[-14000:])

        print("PASS progression missions: Activity 1 sequencing plus Activity 2 whole-craft precision, undershoot, overshoot, lateral miss, collision fail-safe, alternative decomposition and reset freshness in real R2025a")
        return 0
    finally:
        cleanup_temp_world()


if __name__ == "__main__":
    if sys.argv[1:] == ["--retire-native"]:
        raise SystemExit(retire_native_progression())
    if sys.argv[1:] in (["--retire-altitude-smoke", "positive"], ["--retire-altitude-smoke", "negative"]):
        raise SystemExit(retire_altitude_smoke(sys.argv[2] == "negative"))
    raise SystemExit(main())
