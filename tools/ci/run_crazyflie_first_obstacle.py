#!/usr/bin/env python3
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from grand_prix_u_log_capture import require_no_terminal_crash
from localize_webots_world import localize
from runtime_v2_outcome_assets import prepare

IMAGE = "cyberbotics/webots:R2025a-ubuntu22.04"
CONTACT_RESULT = "ci-artifacts/crazyflie-obstacle-contact.txt"
L_RESULT = "ci-artifacts/crazyflie-l-course-result.txt"


def run_world(root: Path, artifacts: Path, label: str, world: str, projects: Path, localized: Path) -> tuple[int, str]:
    log_path = artifacts / f"{label}.log"
    # Explicit, private authorization lifetime rather than xvfb-run's implicit
    # temporary-directory ownership. Preserve both child and wrapper exits.
    inner = r"""set -eu
auth_dir=$(mktemp -d /var/tmp/wbb-obstacle-xauth.XXXXXXXX)
export WBB_XVFB_CHILD_STATUS="$auth_dir/child-status"
touch "$auth_dir/Xauthority"
set +e
XVFB_RUN_TMPDIR= timeout -k 5s 90s xvfb-run -a -e /dev/stderr -f "$auth_dir/Xauthority" bash -c '"$@"; rc=$?; printf "%s\n" "$rc" > "$WBB_XVFB_CHILD_STATUS" || exit 1; exit "$rc"' bash webots --stdout --stderr --batch --mode=fast /workspace/""" + world + r"""
wrapper=$?
set -e
child=missing
if test -f "$WBB_XVFB_CHILD_STATUS"; then child=$(cat "$WBB_XVFB_CHILD_STATUS"); fi
printf 'WBB_OBSTACLE_XVFB_STATUS wrapper=%s child=%s\n' "$wrapper" "$child"
if ! rm -r -- "$auth_dir"; then exit 1; fi
if test "$wrapper" = 124; then exit 124; fi
if test "$child" != "$wrapper"; then exit 1; fi
exit "$wrapper"
"""
    command = [
        "docker", "run", "--rm", "--network", "none",
        "-v", f"{projects}:/usr/local/webots/projects:ro",
        "-v", f"{localized}:/workspace/{world}:ro",
        "-e", "LIBGL_ALWAYS_SOFTWARE=true",
        "-e", "WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE=true",
        "-v", f"{root}:/workspace",
        "-w", "/workspace",
        IMAGE,
        "bash", "-lc", inner,
    ]
    completed = subprocess.run(
        command,
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=105,
    )
    log_path.write_text(completed.stdout, encoding="utf-8")
    require_no_terminal_crash(log_path)
    return completed.returncode, completed.stdout


def parse_last_result(path: Path, prefix: str) -> dict[str, str]:
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"result missing: {path}")
    line = path.read_text(encoding="utf-8").strip().splitlines()[-1]
    if prefix not in line:
        raise RuntimeError(f"unexpected result: {line}")
    pairs = {}
    for token in line.split():
        if "=" in token:
            key, value = token.split("=", 1)
            pairs[key] = value
    return pairs


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    artifacts = root / "ci-artifacts" / "crazyflie-first-obstacle"
    artifacts.mkdir(parents=True, exist_ok=True)
    contact = root / CONTACT_RESULT
    l_result = root / L_RESULT

    summary = {
        "obstacle": {
            "center_x_m": 1.25,
            "transverse_m": 0.30,
            "thickness_m": 0.05,
            "height_m": 1.40,
            "crazyflie_radius_m": 0.05,
            "detour_nominal_clearance_m": 0.175,
        }
    }

    assets = tempfile.TemporaryDirectory(prefix="crazyflie-obstacle-assets-")
    try:
        asset_root = Path(assets.name)
        direct_world, projects = prepare(
            asset_root / "assets", root / "worlds/crazyflie_obstacle_direct.wbt",
            artifacts / "verified-official-assets.json",
        )
        detour_world = asset_root / "detour.wbt"
        localize(root / "worlds/crazyflie_obstacle_detour.wbt", detour_world, expected=4)
        # Witness: a characterized 2 m forward primitive must hit the obstacle.
        contact.unlink(missing_ok=True)
        l_result.unlink(missing_ok=True)
        direct_code, direct_log = run_world(
            root, artifacts, "direct", "worlds/crazyflie_obstacle_direct.wbt", projects, direct_world
        )
        if direct_code == 124:
            raise RuntimeError("direct witness timed out before collision")
        # The position controller deliberately quits with 2 on unsafe attitude.
        # A fresh physical contact is still mandatory; other exits are not evidence.
        if direct_code not in (0, 2):
            raise RuntimeError(f"direct witness Webots exit={direct_code}; see direct.log")
        if "ERROR:" in direct_log:
            raise RuntimeError("direct witness contains a Webots ERROR; see direct.log")
        direct = parse_last_result(contact, "WEBEEBLOCKS_OBSTACLE_RESULT")
        if direct.get("status") != "COLLISION":
            raise RuntimeError(f"direct witness did not classify COLLISION: {direct}")

        # Preserve the raw physical-contact witness before the shared result path
        # is cleared for the no-collision detour. This is the auditable evidence
        # containing the exact contact coordinates and Webots node id.
        (artifacts / "direct-contact.txt").write_text(
            contact.read_text(encoding="utf-8"), encoding="utf-8"
        )
        summary["direct"] = {
            "expected": "COLLISION",
            "observed": "COLLISION",
            "webots_exit": direct_code,
            "contact_time_s": float(direct["time"]),
            "contact_xyz_m": [float(direct["x"]), float(direct["y"]), float(direct["z"])],
        }

        # Detour: the already-proven STOP L must clear the exact same obstacle,
        # cross both virtual gates and land successfully.
        contact.unlink(missing_ok=True)
        l_result.unlink(missing_ok=True)
        detour_code, detour_log = run_world(
            root, artifacts, "detour", "worlds/crazyflie_obstacle_detour.wbt", projects, detour_world
        )
        if detour_code != 0:
            raise RuntimeError(f"detour Webots exit={detour_code}; see detour.log")
        if "ERROR:" in detour_log or "Traceback" in detour_log:
            raise RuntimeError("detour contains a Webots/Python error; see detour.log")
        if contact.exists():
            collision = parse_last_result(contact, "WEBEEBLOCKS_OBSTACLE_RESULT")
            raise RuntimeError(f"detour collided with obstacle: {collision}")
        detour = parse_last_result(l_result, "WEBEEBLOCKS_CF_L_RESULT")
        if detour.get("status") != "success" or detour.get("gates") != "2":
            raise RuntimeError(f"detour did not complete G1/G2/LAND: {detour}")
        summary["detour"] = {
            "expected": "SUCCESS",
            "observed": "SUCCESS",
            "webots_exit": detour_code,
            "gates": int(detour["gates"]),
            "endpoint_error_xy_m": float(detour["endpoint_error_xy"]),
            "yaw_error_deg": float(detour["yaw_error_deg"]),
            "total_s": float(detour["total_s"]),
        }

    except Exception as exc:
        (artifacts / "failure.txt").write_text(str(exc) + "\n", encoding="utf-8")
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        assets.cleanup()

    (artifacts / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    markdown = [
        "# First collision obstacle experiment",
        "",
        "Same physical obstacle in both runs: 0.30 m transverse × 0.05 m thick × 1.40 m high, center x=1.25 m.",
        "Nominal STOP-L clearance at the first corner: 0.175 m between the Crazyflie collision envelope and the obstacle.",
        "",
        "| Mission | Expected | Observed | Evidence |",
        "|---|---|---|---|",
        f"| direct forward 2.0 m | COLLISION | {summary['direct']['observed']} | contact t={summary['direct']['contact_time_s']:.3f} s; raw witness `direct-contact.txt` |",
        f"| STOP L detour | SUCCESS | {summary['detour']['observed']} | G1→G2→LAND; endpoint={summary['detour']['endpoint_error_xy_m']:.6f} m; yaw={summary['detour']['yaw_error_deg']:.6f}° |",
        "",
        "No sensor block, condition, scoring rule, avoidance algorithm or PID/navigation tuning is part of this experiment.",
    ]
    (artifacts / "summary.md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
    print((artifacts / "summary.md").read_text(encoding="utf-8"), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
