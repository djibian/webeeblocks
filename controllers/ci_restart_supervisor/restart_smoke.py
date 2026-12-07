#!/usr/bin/env python3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMP_WORLD = ROOT / "worlds" / "ci_restart_smoke.wbt"
TARGET_DIR = ROOT / "controllers" / "ci_restart_target"
CONTROLLER = TARGET_DIR / "ci_restart_target.py"
INITIAL = "WEBEEBLOCKS_CI_RESTART_INITIAL"
RESTARTED = "WEBEEBLOCKS_CI_RESTARTED_CONTROLLER"

# This witness tests the Webots restart primitive, not Pioneer physics.
# Neither historical PROTOs, sidecar nor a browser is needed.
WORLD_SOURCE = '''#VRML_SIM R2025a utf8

WorldInfo {
  basicTimeStep 32
  coordinateSystem "NUE"
}
Viewpoint {
  position 0 1 2
}
Robot {
  name "restart-supervisor"
  controller "ci_restart_supervisor"
  supervisor TRUE
}
DEF ROBOT Robot {
  translation 1 0 0
  name "restart-target"
  controller "ci_restart_target"
}
'''


def controller_source(marker):
    return (
        "from controller import Robot\n"
        "robot = Robot()\n"
        f"print('{marker}', flush=True)\n"
        "while robot.step(int(robot.getBasicTimeStep())) != -1:\n"
        "    pass\n"
    )


def prepare():
    if TEMP_WORLD.exists() or TEMP_WORLD.is_symlink() or TARGET_DIR.exists() or TARGET_DIR.is_symlink():
        raise RuntimeError("stale restart smoke fixture exists")
    TARGET_DIR.mkdir()
    try:
        with CONTROLLER.open("x", encoding="utf-8") as handle:
            handle.write(controller_source(INITIAL))
        with TEMP_WORLD.open("x", encoding="utf-8") as handle:
            handle.write(WORLD_SOURCE)
    except BaseException:
        restore()
        raise
    print(f"PASS: prepared {TEMP_WORLD.name} and initial controller marker")


def restore():
    # The always-run cleanup must not remove unrelated or unexpected files.
    if TEMP_WORLD.is_symlink() or TARGET_DIR.is_symlink() or CONTROLLER.is_symlink():
        raise RuntimeError("unexpected symlink in restart smoke fixture")
    if TEMP_WORLD.exists() and TEMP_WORLD.read_text(encoding="utf-8") != WORLD_SOURCE:
        raise RuntimeError("unexpected restart smoke world; preserving evidence")
    if TARGET_DIR.exists():
        if set(TARGET_DIR.iterdir()) - {CONTROLLER}:
            raise RuntimeError("unexpected restart smoke target files; preserving evidence")
        if CONTROLLER.exists() and CONTROLLER.read_text(encoding="utf-8") not in (
            controller_source(INITIAL), controller_source(RESTARTED),
        ):
            raise RuntimeError("unexpected restart smoke controller; preserving evidence")
        CONTROLLER.unlink(missing_ok=True)
        TARGET_DIR.rmdir()
    TEMP_WORLD.unlink(missing_ok=True)
    print("PASS: restored restart smoke fixtures")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"prepare", "restore"}:
        raise SystemExit("usage: restart_smoke.py {prepare|restore}")
    prepare() if sys.argv[1] == "prepare" else restore()


if __name__ == "__main__":
    main()
