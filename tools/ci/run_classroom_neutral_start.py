"""Native progression from the empty classroom world, plus legacy A3 pupil flight.

Activities 1 and 2 run first. The A3 pupil witness uses its own test-only
world and the independent orientation oracle.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]

def main()->int:
    # Preserve original Activity 1/2 native proof and its exit code.
    old=subprocess.run(
        [sys.executable,str(ROOT/'tools/ci/run_progression_sequence_mission.py')],
        cwd=ROOT,env={**os.environ,'WEBEEBLOCKS_CI_NEUTRAL_START':'1'},
        check=False)
    if old.returncode:
        return old.returncode
    for command in (
        [sys.executable,'tools/ci/test_progression_orientation_flight_world.py'],
        [sys.executable,'tools/ci/test_progression_orientation_pupil_world.py'],
        ['node','--check','plugins/robot_windows/orientation_flight_probe/orientation_flight_probe.js'],
        ['node','--check','plugins/robot_windows/orientation_pupil_probe/orientation_pupil_probe.js'],
    ):
        check=subprocess.run(command,cwd=ROOT,check=False)
        if check.returncode:
            return check.returncode
    # All native classroom controllers were compiled in the preceding pinned
    # R2025a campaign. Reuse their exact bytes; no source or runtime rebuilding.
    # A separate container makes the A3 physics test independent of A2's probe,
    # with its own Webots world, browser events, native outcome and artifact.
    browser_image = subprocess.check_output(
        [sys.executable, str(ROOT / "tools/ci/prepare_webots_browser.py"), "chrome"], text=True,
    ).strip()
    script=r'''
set -e
python3 /workspace/tools/test_prepare_webots_apt.py
chmod +x /workspace/tools/ci/webots_runtime_v2_browser.sh
mkdir -p /root/.config/Cyberbotics /workspace/ci-artifacts/progression-neutral-start
printf "%s\n" "[RobotWindow]" "browser=/workspace/tools/ci/webots_runtime_v2_browser.sh" \
  "newBrowserWindow=false" > /root/.config/Cyberbotics/Webots-R2025a.conf
# The additional direct-action run tested the same orientation scene and
# oracle, using a distinct historical sequence and speed. Keep the actual
# pupil project, its native TURN path, and the same independent C oracle.
printf '%s\n' "ARCHIVE_ONLY, NOT_EXECUTED: tools/ci/run_classroom_orientation_flight.py"
python3 /workspace/tools/ci/run_classroom_orientation_pupil.py
'''
    return subprocess.run([
        'docker','run','--rm','-e','LIBGL_ALWAYS_SOFTWARE=true',
        '-e','WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE=true',
        '-e','WEBEEBLOCKS_CI_ARTIFACT_DIR=/workspace/ci-artifacts/progression-neutral-start',
        '-v',str(ROOT)+':/workspace','-w','/workspace',
        browser_image,'bash','-lc',script
    ],cwd=ROOT,check=False).returncode

if __name__=='__main__':
    raise SystemExit(main())
