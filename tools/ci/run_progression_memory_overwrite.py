#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_ROOT = ROOT / "ci-artifacts" / "progression-memory-overwrite"
WEBOTS_IMAGE = "cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099"
TEMP_WORLD = ROOT / "worlds" / "ci_progression_memory_overwrite.wbt"
TEMP_PROJECT = ROOT / "worlds" / ".ci_progression_memory_overwrite.wbproj"


def run(command: list[str], *, cwd: Path = ROOT, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=cwd, text=True, check=False,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )


def fail(message: str, detail: str | None = None) -> int:
    print(f"FAIL Activity 7 negative evidence: {message}", file=sys.stderr)
    if detail:
        print(detail, file=sys.stderr)
    return 1


def cleanup() -> None:
    for path in (TEMP_WORLD, TEMP_PROJECT):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def main() -> int:
    if shutil.which("docker") is None:
        return fail("docker is unavailable")
    cleanup()
    shutil.rmtree(ARTIFACT_ROOT, ignore_errors=True)
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)

    guarded = run([sys.executable, "tools/ci/test_progression_native_retirement.py"], capture=True)
    if guarded.returncode:
        return fail("M1b native-retirement deterministic guard failed", guarded.stdout)
    checked = run(["node", "--check", "plugins/robot_windows/memory_overwrite_probe/memory_overwrite_probe.js"], capture=True)
    if checked.returncode:
        return fail("negative probe syntax failed", checked.stdout)

    source_world = (ROOT / "worlds" / "crazyflie_runtime_v2.wbt").read_text(encoding="utf-8")
    if source_world.count('window "blockly_v2"') != 1:
        return fail("Runtime v2 world Robot Window identity is ambiguous")
    for marker in (
        'name "Crazyflie WebeeBlocks"',
        'name "Progression combined decisions evaluator"',
        '"combined-decisions-evaluator-v1"',
    ):
        if marker not in source_world:
            return fail(f"missing shared evaluator world marker: {marker}")
    TEMP_WORLD.write_text(
        source_world.replace('window "blockly_v2"', 'window "memory_overwrite_probe"', 1)
        + '\nRobot { name "CI progression retirement" controller "ci_progression_retirement"'
          ' supervisor TRUE synchronization TRUE }\n',
        encoding="utf-8",
    )
    TEMP_PROJECT.write_text("Webots Project File version R2025a\nrobotWindow: Crazyflie WebeeBlocks\n", encoding="utf-8")

    try:
        pull = run(["docker", "pull", WEBOTS_IMAGE], capture=True)
        if pull.returncode:
            return fail("pinned Webots image could not be prepared", pull.stdout)
        built = run([
            "docker", "run", "--rm", "-v", f"{ROOT}:/workspace",
            "-w", "/workspace/controllers/crazyflie_runtime_v2", WEBOTS_IMAGE,
            "bash", "-lc", "make clean && make",
        ], capture=True)
        (ARTIFACT_ROOT / "build.log").write_text(built.stdout or "", encoding="utf-8")
        if built.returncode:
            return fail("Runtime v2/Activity 7 evaluator build failed", (built.stdout or "")[-6000:])

        inner = r'''
set -e
# The native witness uses Mesa software rendering; CUDA is not a dependency.
python3 /workspace/tools/prepare_webots_apt.py
python3 /workspace/tools/prepare_webots_apt.py --refresh-index
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wget ca-certificates >/dev/null
wget -q -O /tmp/google-chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
DEBIAN_FRONTEND=noninteractive apt-get install -y /tmp/google-chrome.deb >/dev/null
chmod +x /workspace/tools/ci/webots_runtime_v2_browser.sh
artifact_dir=/workspace/ci-artifacts/progression-memory-overwrite
events="$artifact_dir/browser-events.jsonl"
mkdir -p "$artifact_dir" /root/.config/Cyberbotics
printf "%s\n" \
  "[RobotWindow]" \
  "browser=/workspace/tools/ci/webots_runtime_v2_browser.sh" \
  "newBrowserWindow=false" \
  > /root/.config/Cyberbotics/Webots-R2025a.conf
python3 /workspace/tools/ci/runtime_wwi_event_server.py \
  --output "$events" &
server=$!
trap "kill $server 2>/dev/null || true" EXIT
sleep 0.5
# These proofs assert simulated world state and Runtime-v2 outcomes, not wall-clock
# pacing. Fast mode preserves the same 32 ms Webots steps. Keep rendering enabled:
# this evidence depends on the real browser/Robot Window lifecycle.
xvfb-run -a python3 -u /workspace/tools/ci/progression_native_retirement.py \
  --kind memory --world /workspace/worlds/ci_progression_memory_overwrite.wbt \
  --artifacts "$artifact_dir"
'''.strip()
        result = subprocess.run([
            "docker", "run", "--rm", "--init",
            "-e", "LIBGL_ALWAYS_SOFTWARE=true",
            "-e", "WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE=true",
            "-e", "WEBEEBLOCKS_CI_ARTIFACT_DIR=/workspace/ci-artifacts/progression-memory-overwrite",
            "-v", f"{ROOT}:/workspace", "-w", "/workspace", WEBOTS_IMAGE,
            "bash", "-lc", inner,
        ], cwd=ROOT, env=os.environ.copy(), text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        runner_log = result.stdout or ""
        (ARTIFACT_ROOT / "native-host.log").write_text(runner_log, encoding="utf-8")
        native_log = ARTIFACT_ROOT / "webots.log"
        webots_log = native_log.read_text(encoding="utf-8", errors="replace") if native_log.exists() else ""
        (ARTIFACT_ROOT / "exit-code.txt").write_text(str(result.returncode) + "\n", encoding="utf-8")
        event_path = ARTIFACT_ROOT / "browser-events.jsonl"
        if result.returncode == 124:
            detail = webots_log[-12000:]
            if event_path.exists():
                try:
                    detail += "\nBROWSER EVENTS AT TIMEOUT:\n" + event_path.read_text(encoding="utf-8")[-8000:]
                except Exception as exc:
                    detail += f"\nUnable to read browser events at timeout: {exc}"
            return fail("Webots Activity 7 negative proof exceeded the 1500s budget", detail)
        if result.returncode != 0:
            return fail(f"Webots Activity 7 negative proof exited with {result.returncode}", runner_log[-8000:] + '\n' + webots_log[-8000:])
        # Docker/xvfb exit alone is NOT Webots' terminal status.
        from progression_native_retirement import verify_native_report
        try:
            verify_native_report(ARTIFACT_ROOT, 'memory')
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            return fail("real Webots exit/ACK/EOF/PGID proof missing",
                        str(exc) + "\n" + runner_log[-8000:] + "\n" + webots_log[-8000:])

        if not event_path.exists() or event_path.stat().st_size == 0:
            return fail("missing Activity 7 negative browser evidence", webots_log[-16000:])
        try:
            events = [json.loads(line) for line in event_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except Exception as exc:
            return fail(f"invalid Activity 7 negative browser evidence: {exc}")
        errors = [event for event in events if event.get("event") in ("ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION")]
        if errors:
            return fail("Activity 7 negative browser probe reported an error", json.dumps(errors[0], ensure_ascii=False) + "\n" + webots_log[-16000:])

        required = (
            "MEMORY_OVERWRITE_PROBE_READY",
            "MEMORY_OVERWRITE_LARGE_FRESH",
            "MEMORY_OVERWRITE_LARGE_NOT_ACHIEVED",
            "MEMORY_LATERAL_REREAD_SMALL_FRESH",
            "MEMORY_LATERAL_REREAD_SMALL_NOT_ACHIEVED",
            "MEMORY_COLLISION_FRESH",
            "MEMORY_COLLISION_NOT_ACHIEVED",
            "MEMORY_FINAL_BAY_FRESH",
            "MEMORY_FINAL_BAY_NOT_ACHIEVED",
            "MEMORY_OVERWRITE_TEST_COMPLETE",
        )
        names = [event.get("event") for event in events]
        missing = [name for name in required if name not in names]
        if missing:
            return fail(f"missing Activity 7 negative events: {missing}", json.dumps(names))
        details = {name: next(event["detail"] for event in events if event.get("event") == name) for name in required}
        if details["MEMORY_OVERWRITE_PROBE_READY"] != {"ready": True}:
            return fail(f"negative probe did not become ready: {details['MEMORY_OVERWRITE_PROBE_READY']}")
        for fresh in (
            "MEMORY_OVERWRITE_LARGE_FRESH",
            "MEMORY_LATERAL_REREAD_SMALL_FRESH",
            "MEMORY_COLLISION_FRESH",
            "MEMORY_FINAL_BAY_FRESH",
        ):
            if details[fresh] != {"code":"OUTCOME_UNAVAILABLE"}:
                return fail(f"{fresh} did not start from a fresh outcome: {details[fresh]}")
        for negative in (
            "MEMORY_OVERWRITE_LARGE_NOT_ACHIEVED",
            "MEMORY_LATERAL_REREAD_SMALL_NOT_ACHIEVED",
            "MEMORY_COLLISION_NOT_ACHIEVED",
        ):
            if details[negative] not in (
                {"status":"not-achieved"},
                {"status":"not-achieved", "runtime_code":"UNSAFE_OR_TIMEOUT"},
            ):
                return fail(f"unexpected negative result for {negative}: {details[negative]}")
        if details["MEMORY_FINAL_BAY_NOT_ACHIEVED"] != {"status":"not-achieved"}:
            return fail(f"wrong final bay did not remain an ordinary completed mission failure: {details['MEMORY_FINAL_BAY_NOT_ACHIEVED']}")
        if details["MEMORY_OVERWRITE_TEST_COMPLETE"] != {
            "overwritten_large":"not-achieved",
            "collision":"not-achieved",
            "lateral_reread_small":"not-achieved",
            "wrong_final_bay":"not-achieved",
        }:
            return fail(f"unexpected Activity 7 negative summary: {details['MEMORY_OVERWRITE_TEST_COMPLETE']}")

        for marker in (
            "WEBEEBLOCKS_MEMORY_CONFIG attempt=1 pattern=small-far",
            "WEBEEBLOCKS_MEMORY_REFERENCE_UNAVAILABLE attempt=1",
            "WEBEEBLOCKS_MEMORY_ROUTE attempt=1 index=1 route=right valid=0",
            "WEBEEBLOCKS_MEMORY_RESULT attempt=1 status=not-achieved",
            "WEBEEBLOCKS_MEMORY_CONFIG attempt=2 pattern=large-near",
            "WEBEEBLOCKS_MEMORY_REFERENCE_UNAVAILABLE attempt=2",
            "WEBEEBLOCKS_MEMORY_ROUTE attempt=2 index=1 route=right valid=1",
            "WEBEEBLOCKS_MEMORY_ROUTE attempt=2 index=2 route=right valid=0",
            "WEBEEBLOCKS_MEMORY_RESULT attempt=2 status=not-achieved",
            "WEBEEBLOCKS_MEMORY_CONFIG attempt=3 pattern=small-far",
            "WEBEEBLOCKS_MEMORY_ROUTE attempt=3 index=1 route=left valid=1",
            "WEBEEBLOCKS_MEMORY_ROUTE attempt=3 index=2 route=right valid=1",
            "WEBEEBLOCKS_MEMORY_RESULT attempt=3 status=not-achieved",
            "WEBEEBLOCKS_MEMORY_COLLISION attempt=4",
            "WEBEEBLOCKS_MEMORY_RESULT attempt=4 status=not-achieved",
        ):
            if marker not in webots_log:
                return fail(f"missing Activity 7 negative Webots marker: {marker}", webots_log[-16000:])
        final_timeout = next(
            (line for line in webots_log.splitlines() if "WEBEEBLOCKS_MEMORY_TIMEOUT attempt=3" in line), "")
        if not final_timeout:
            return fail("wrong-final-bay proof did not settle through the completion path", webots_log[-16000:])
        for token in ("collision=0", "landed=1", "stationary=1", "arrival=0"):
            if token not in final_timeout:
                return fail(f"wrong-final-bay proof is missing {token}", final_timeout)
        if "ERROR:" in webots_log:
            return fail("Webots emitted an ERROR line", webots_log[-16000:])

        print("PASS Activity 7 negative boundaries: a deliberate lateral old-bypass reacquisition strategy, replacing stored memory before decision two, landing outside the final bay, and a physical collision each produce observable not-achieved outcomes in real R2025a")
        return 0
    finally:
        cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
