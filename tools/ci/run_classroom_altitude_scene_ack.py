#!/usr/bin/env python3
"""Witness real R2025a altitude/orientation SCENE/SCENE_OK without pupil flight.

Runs only inside the already prepared/pinned Webots CI container. Browser
messages are a test-only source; the classroom C++ scene selector remains the
single native authority. The evaluator READY must arise from Webots import,
not from a preloaded world or a mocked JavaScript backend.
"""
from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import prepare_classroom_altitude_scene_ack as world_probe
from grand_prix_u_log_capture import (
    NativeLogCapture, stop_groups, require_no_fatal_exit_statuses,
    require_no_terminal_crash, owned_process_group_state,
    require_no_controller_exit_statuses,
)

ARTIFACT = world_probe.ROOT / "ci-artifacts/progression-sequence-mission/altitude-scene-ack"
EVENTS = []
REQUIRED = (
    "CLASSROOM_WINDOW_HTML_LOADED",
    "CLASSROOM_PROBE_JS_STARTED",
    "CLASSROOM_BRIDGE_CONSTRUCTED",
    "CLASSROOM_RUNTIME_READY",
    "TAKEOFF_BEFORE_SCENE_REFUSED",
    "UNKNOWN_SCENE_REFUSED",
    "ALTITUDE_SCENE_ACK",
    "LEGACY_SCENE_RESTORED",
    "ALTITUDE_SCENE_REATTACHED",
    "ORIENTATION_SCENE_ACK",
    "LEGACY_AFTER_ORIENTATION_RESTORED",
    "ORIENTATION_SCENE_REATTACHED",
    "NATIVE_SCENE_ACK_TEST_COMPLETE",
)


# Verify the existing native workload of both legacy scene restorations.
# The separate direct-retirement experiment passed with missing executables
# replaced by generic controllers; silence alone does not establish identity.
LEGACY_READY = tuple("WEBEEBLOCKS_" + role + "_EVALUATOR_READY"
                     for role in ("PRECISE", "REPEAT", "DECISION", "REACTIVE",
                                  "COMBINED", "MEMORY", "AUTONOMOUS"))


# All four actual executables must retire without explicit nonzero status.
# This witness has no intentional controller-exit negative (unlike 64 ms smoke).
SCENE_ACK_CONTROLLERS = (
    "crazyflie_classroom_v2", "progression_altitude_v1",
    "progression_orientation_3d", "crazyflie_runtime_v2",
)


def legacy_restoration_observed(transcript: str) -> bool:
    return all(transcript.count(marker) >= 2 for marker in LEGACY_READY)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_POST(self):
        if self.path != "/event":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 8192:
                raise ValueError("event length out of bounds")
            event = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(event, dict) or not isinstance(event.get("event"), str):
                raise ValueError("invalid browser event")
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self.send_error(400)
            return
        EVENTS.append(event)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")


def run() -> int:
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    output = ARTIFACT / "webots.log"
    observed = ARTIFACT / "events.json"
    server = None
    process = None
    log = None
    prepared = False
    ready_twice = False
    retirement = {"trigger": False, "stdout_eof": False, "strict_retirement": False}
    started = time.monotonic()
    if not os.environ.get("DISPLAY"):
        raise RuntimeError("outer Xvfb display required")
    legacy = world_probe.ROOT / "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2"
    if not legacy.is_file() or not legacy.stat().st_size or not os.access(legacy, os.X_OK):
        raise RuntimeError("actual Legacy evaluator binary required for SCENE restoration")
    try:
        # No cleanup of an unknown preexisting world is authorized.
        world_probe.prepare()
        prepared = True
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = dict(os.environ)
        env["WEBOTS_WEB_BROWSER"] = "/workspace/tools/ci/webots_runtime_v2_browser.sh"
        log = NativeLogCapture(output)
        log.__enter__()
        process = subprocess.Popen(
            ["webots",
             "--stdout", "--stderr", "--batch", "--mode=realtime", str(world_probe.WORLD)],
            cwd=str(world_probe.ROOT), stdout=log, stderr=subprocess.STDOUT,
            env=env, start_new_session=True,
        )
        deadline = time.monotonic() + 110
        ready_marker = (
            "WEBEEBLOCKS_ALTITUDE_READY scene=altitude-v1 "
            "oracle=progression-altitude-3d-v1"
        )
        orientation_ready_marker = (
            "WEBEEBLOCKS_ORIENTATION_3D_READY scene=orientation-v1 "
            "oracle=progression-orientation-3d-v1"
        )
        while time.monotonic() < deadline:
            complete = any(e["event"] == "NATIVE_SCENE_ACK_TEST_COMPLETE" for e in EVENTS)
            # A scene ACK can precede the corresponding Webots evaluator
            # startup. Both independently imported evaluators must each start
            # twice, including after legacy restoration, before teardown.
            ready_twice = complete and output.exists() and (
                output.read_text(encoding="utf-8", errors="replace").count(ready_marker) >= 2
                and output.read_text(encoding="utf-8", errors="replace").count(orientation_ready_marker) >= 2
                and legacy_restoration_observed(output.read_text(encoding="utf-8", errors="replace"))
            )
            if ready_twice:
                retirement["trigger"] = True
                retirement["trigger_elapsed_s"] = time.monotonic() - started
                break
            if any(e["event"] == "WINDOW_ERROR" for e in EVENTS):
                break
            if process.poll() is not None:
                break
            time.sleep(0.2)
    finally:
        try:
            if process is not None:
                normal = (retirement["trigger"] and process.poll() is None
                          and not any(e["event"] == "WINDOW_ERROR" for e in EVENTS))
                retirement["before_term"] = process.poll()
                try:
                    stop_groups([process], via_launcher=normal)
                    require_no_fatal_exit_statuses([process])
                    retirement["strict_retirement"] = normal and process.returncode == 0
                finally:
                    retirement["launcher_exit"] = process.returncode
                    retirement["owned_group"] = owned_process_group_state(process.pid)
        finally:
            try:
                if log:
                    log.__exit__(None, None, None)
                    log.finish()
                    retirement["stdout_eof"] = True
            finally:
                try:
                    if server:
                        server.shutdown()
                        server.server_close()
                    observed.write_text(json.dumps(EVENTS, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                finally:
                    retirement["total_elapsed_s"] = time.monotonic() - started
                    (ARTIFACT / "retirement.json").write_text(json.dumps(retirement, indent=2, sort_keys=True) + "\n")
                    if prepared:
                        world_probe.cleanup()

    if not (retirement["strict_retirement"] and retirement["stdout_eof"]
            and retirement["owned_group"]["status"] == "empty"):
        raise RuntimeError("normal native retirement unproven")
    require_no_terminal_crash(output)
    if "XIO:  fatal IO error" in output.read_text(errors="replace") or "X11 connection broke" in output.read_text(errors="replace"):
        raise RuntimeError("X11 retirement failure")

    transcript = output.read_text(encoding="utf-8", errors="replace")
    require_no_controller_exit_statuses(transcript, SCENE_ACK_CONTROLLERS)
    found = [e["event"] for e in EVENTS]
    # Preserve enough evidence to distinguish a browser launch failure
    # from HTML loading, script evaluation, bridge initialization and native
    # liveness. Do not mark READY on the strength of these diagnostic markers.
    browser_log = world_probe.ROOT / "ci-artifacts/progression-sequence-mission/browser-launch.log"
    browser_log_text = (browser_log.read_text(encoding="utf-8", errors="replace")
                        if browser_log.exists() else "")
    browser_launched = ("BROWSER_LAUNCHED args=" in browser_log_text and
                        "altitude_scene_ack_probe.html" in browser_log_text)
    (ARTIFACT / "browser-launch-evidence.json").write_text(
        json.dumps({"browser_launched": browser_launched,
                    "launch_log": browser_log_text[-2000:]}, indent=2) + "\n",
        encoding="utf-8")
    missing = [name for name in REQUIRED if found.count(name) != 1]
    fatal = ("WEBEEBLOCKS_ALTITUDE_FATAL" in transcript or
             "WEBEEBLOCKS_ORIENTATION_3D_FATAL" in transcript or
             "WEBEEBLOCKS_ORIENTATION_3D_ERROR" in transcript or
             "WEBEEBLOCKS_RUNTIME_V2 FATAL" in transcript or
             "WEBEEBLOCKS_RUNTIME_V2 ERROR" in transcript or
             "WARNING: crazyflie_runtime_v2: Starts the <generic> controller instead." in transcript)
    # Two successive imports genuinely start the scene-local evaluator twice.
    two_evaluators = transcript.count(
        "WEBEEBLOCKS_ALTITUDE_READY scene=altitude-v1 oracle=progression-altitude-3d-v1") >= 2
    two_orientations = transcript.count(
        "WEBEEBLOCKS_ORIENTATION_3D_READY scene=orientation-v1 oracle=progression-orientation-3d-v1") >= 2
    flight_ready = "WEBEEBLOCKS_RUNTIME_V2 READY" in transcript
    if (missing or "WINDOW_ERROR" in found or fatal or not two_evaluators
            or not two_orientations or not flight_ready or not browser_launched
            or not legacy_restoration_observed(transcript)):
        print("FAIL native altitude SCENE/ACK witness: " +
              json.dumps({"missing":missing, "events":EVENTS,
                          "browser_launched":browser_launched,
                          "fatal":fatal, "altitude_ready_twice":two_evaluators,
                          "orientation_ready_twice":two_orientations,
                          "flight_ready":flight_ready,
                          "actual_legacy_restorations":legacy_restoration_observed(transcript)}), file=sys.stderr)
        print(transcript[-8000:], file=sys.stderr)
        return 1
    print("PASS real R2025a SCENE altitude-v1/orientation-v1 ACK, legacy restoration and two native starts per evaluator")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run())
    except Exception as exc:
        print("FAIL native altitude SCENE witness exception: " + repr(exc), file=sys.stderr)
        raise
