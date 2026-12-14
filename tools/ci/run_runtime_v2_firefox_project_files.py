#!/usr/bin/env python3
"""Exercise Firefox project files through the real Webots Qt/WWI broker path."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from grand_prix_u_log_capture import require_no_fatal_exit_statuses, require_no_terminal_crash
from runtime_v2_outcome_assets import prepare as prepare_assets

ROOT = Path(__file__).resolve().parents[2]
HTML = ROOT / "plugins/robot_windows/blockly_v2/blockly_v2.html"
ARTIFACT = ROOT / "ci-artifacts/runtime-v2-project-files/firefox"
FIREFOX_URL = "https://ftp.mozilla.org/pub/firefox/releases/155.0/linux-x86_64/en-US/firefox-155.0.tar.xz"
FIREFOX_SHA256 = "fd9ec3f5f113d0825ca0bd1ab3c0756fbc40241034eefce6743be953bcca7473"


def docker_script() -> str:
    return f'''set -euo pipefail
artifact=/workspace/ci-artifacts/runtime-v2-project-files/firefox
mkdir -p "$artifact" /root/.config/Cyberbotics
cp -a /wbb-input/firefox /tmp/firefox
/tmp/firefox/firefox --version | tee "$artifact/firefox-version.txt"
chmod +x /workspace/tools/ci/webots_runtime_v2_firefox.sh
printf "%s\\n" \\
  "[RobotWindow]" \\
  "browser=/workspace/tools/ci/webots_runtime_v2_firefox.sh" \\
  "newBrowserWindow=false" \\
  > /root/.config/Cyberbotics/Webots-R2025a.conf
python3 /workspace/tools/ci/runtime_wwi_event_server.py --output "$artifact/browser-events.jsonl" &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
sleep 0.5
xvfb-run -a bash -lc '\''
  set -euo pipefail
  artifact=/workspace/ci-artifacts/runtime-v2-project-files/firefox
  webots_bin=$(readlink -f "$(command -v webots)")
  webots_home=$(dirname "$webots_bin")
  qt_plugins="$webots_home/lib/webots/qt/plugins"
  test -f "$qt_plugins/platforms/libqxcb.so"
  unset QT_PLUGIN_PATH
  printf "%s\\n" "$qt_plugins" > "$artifact/qt-plugin-path.txt"
  if ! python3 /workspace/tools/ci/test_firefox_project_dialog_x11_stale.py \\
    > "$artifact/x11-stale-regression.log" 2>&1; then
    cat "$artifact/x11-stale-regression.log" >&2
    exit 1
  fi
  python3 /workspace/tools/ci/firefox_project_dialog_driver.py --root "$artifact" --timeout 80 \\
    > "$artifact/dialog-driver.log" 2>&1 &
  driver=$!
  webots --stdout --stderr --batch --mode=realtime /workspace/worlds/crazyflie_runtime_v2.wbt \\
    > "$artifact/webots.log" 2>&1 &
  webots_pid=$!
  driver_done=0
  driver_code=0
  complete=0
  for _ in $(seq 1 900); do
    if [ "$driver_done" -eq 0 ] && ! kill -0 "$driver" 2>/dev/null; then
      set +e
      wait "$driver"
      driver_code=$?
      set -e
      driver_done=1
      if [ "$driver_code" -ne 0 ]; then
        cat "$artifact/dialog-driver.log" >&2
        kill "$webots_pid" 2>/dev/null || true
        wait "$webots_pid" 2>/dev/null || true
        exit "$driver_code"
      fi
    fi
    if grep -q "FIREFOX_PROJECT_FILES_TEST_COMPLETE" "$artifact/browser-events.jsonl" 2>/dev/null; then
      complete=1
      break
    fi
    if ! kill -0 "$webots_pid" 2>/dev/null; then
      set +e
      wait "$webots_pid"
      code=$?
      set -e
      echo "Webots exited before Firefox completion: $code" >&2
      exit 1
    fi
    sleep 0.1
  done
  if [ "$complete" -ne 1 ]; then
    echo "Firefox project-file scenario timed out" >&2
    kill "$webots_pid" 2>/dev/null || true
    wait "$webots_pid" 2>/dev/null || true
    exit 1
  fi
  if [ "$driver_done" -eq 0 ]; then
    wait "$driver"
  fi
  kill "$webots_pid" 2>/dev/null || true
  code=0
  wait "$webots_pid" 2>/dev/null || code=$?
  printf "%s\\n" "$code" > "$artifact/webots-exit-code.txt"
'\''
'''


def prepare_firefox(root: Path) -> Path:
    archive = root / "firefox.tar.xz"
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                    "--proto", "=https", "--proto-redir", "=https",
                    "--output", str(archive), FIREFOX_URL], check=True)
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != FIREFOX_SHA256:
        raise ValueError("Unexpected Firefox archive SHA-256")
    subprocess.run(["tar", "-xJf", str(archive), "-C", str(root)], check=True)
    firefox = root / "firefox"
    if not (firefox / "firefox").is_file():
        raise ValueError("Verified Firefox archive lacks executable")
    return firefox


def run_scenario(browser_image: str) -> None:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", browser_image):
        raise ValueError("Expected exact prepared browser image ID")
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    for path in ARTIFACT.iterdir():
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    source_world = ROOT / "worlds/crazyflie_runtime_v2.wbt"
    original = HTML.read_bytes()
    with tempfile.TemporaryDirectory(prefix="wbb-firefox-") as directory:
        root = Path(directory)
        firefox = prepare_firefox(root)
        world, projects = prepare_assets(root / "assets", source_world,
                                         ARTIFACT / "asset-preparation.json")
        (ARTIFACT / "browser-inputs.json").write_text(json.dumps({
            "browser_image": browser_image, "firefox_sha256": FIREFOX_SHA256,
        }) + "\n", encoding="utf-8")
        try:
            subprocess.run([sys.executable, str(ROOT / "tools/ci/prepare_runtime_v2_firefox_project_files.py")], check=True)
            subprocess.run([
                "docker", "run", "--rm", "--network", "none",
                "-e", "LIBGL_ALWAYS_SOFTWARE=true",
                "-e", "WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE=true",
                "-e", "WEBEEBLOCKS_CI_ARTIFACT_DIR=/workspace/ci-artifacts/runtime-v2-project-files/firefox",
                "-e", "WEBEEBLOCKS_FIREFOX_BIN=/tmp/firefox/firefox",
                "-v", f"{ROOT}:/workspace",
                "-v", f"{firefox}:/wbb-input/firefox:ro",
                "-v", f"{projects}:/usr/local/webots/projects:ro",
                "-v", f"{world}:/workspace/worlds/crazyflie_runtime_v2.wbt:ro",
                "-w", "/workspace",
                browser_image,
                "bash", "-lc", docker_script(),
            ], check=True)
        finally:
            HTML.write_bytes(original)


def validate() -> None:
    version = (ARTIFACT / "firefox-version.txt").read_text(encoding="utf-8", errors="replace")
    if "Mozilla Firefox 155.0" not in version:
        raise AssertionError(f"unexpected Firefox version: {version!r}")
    events = [json.loads(line) for line in (ARTIFACT / "browser-events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    errors = [e for e in events if e.get("event") in {"ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION"}]
    if errors:
        raise AssertionError(errors[0])
    names = [e.get("event") for e in events]
    required = (
        "FIREFOX_BROKER_READY", "FIREFOX_SAVE_AS_OK", "FIREFOX_SAVE_AS_CANCEL_OK",
        "FIREFOX_OPEN_CANCEL_OK", "FIREFOX_OPEN_OK", "FIREFOX_SAME_FILE_SAVE_OK",
        "FIREFOX_TARGET_PRESERVED_OK", "FIREFOX_PROJECT_FILES_TEST_COMPLETE",
    )
    for name in required:
        if name not in names:
            raise AssertionError((name, names))
    rejected = [e for e in events if e.get("event") == "INVALID_OPEN_REJECTED"]
    labels = [e.get("detail", {}).get("label") for e in rejected]
    if labels != ["malformed", "unsupported-version", "unknown-activity"]:
        raise AssertionError(labels)
    ready = next(e["detail"] for e in events if e.get("event") == "FIREFOX_BROKER_READY")
    if ready.get("mode") != "wwi-native" or "Firefox/155.0" not in ready.get("userAgent", ""):
        raise AssertionError(ready)
    final = next(e["detail"] for e in events if e.get("event") == "FIREFOX_TARGET_PRESERVED_OK")
    if final.get("name") != "roundtrip.wbb":
        raise AssertionError(final)
    x11_regression = (ARTIFACT / "x11-stale-regression.log").read_text(
        encoding="utf-8", errors="replace"
    )
    if "PASS: real X11 stale-window probe consumes only the exact vanished XID" not in x11_regression:
        raise AssertionError(x11_regression)
    driver = (ARTIFACT / "dialog-driver.log").read_text(encoding="utf-8", errors="replace")
    if driver.count("DIALOG_STEP_OK") != 7 or "FIREFOX_DIALOG_PLAN_COMPLETE" not in driver:
        raise AssertionError(driver)
    project_path = ARTIFACT / "roundtrip.wbb"
    project = json.loads(project_path.read_text(encoding="utf-8"))
    if project.get("format") != "webeeblocks-project" or project.get("version") != 1:
        raise AssertionError(project)
    extras = sorted(path.name for path in ARTIFACT.glob("roundtrip*.wbb") if path.name != "roundtrip.wbb")
    if extras:
        raise AssertionError(f"unexpected duplicate Save files: {extras}")
    webots_log = (ARTIFACT / "webots.log").read_text(encoding="utf-8", errors="replace")
    if 'Could not find the Qt platform plugin "xcb"' in webots_log:
        raise AssertionError("controller did not receive the product Qt plugin runtime environment")
    require_no_terminal_crash(ARTIFACT / "webots.log")
    if "ERROR:" in webots_log:
        raise AssertionError("Native world/fixture error")
    code = int((ARTIFACT / "webots-exit-code.txt").read_text(encoding="utf-8"))
    require_no_fatal_exit_statuses([SimpleNamespace(returncode=code)])
    print("PASS: Firefox 155 -> real Webots Robot Window -> Qt/WWI Open/Save As/same-file Save/cancellation/fail-closed invalid Open")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-image", required=True)
    args = parser.parse_args()
    subprocess.run([
        sys.executable,
        str(ROOT / "tools/ci/firefox_project_dialog_driver.py"),
        "--self-test",
    ], check=True)
    run_scenario(args.browser_image)
    validate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
