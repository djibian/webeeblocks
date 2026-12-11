"""Native progression from the empty classroom world."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]

def main()->int:
    return subprocess.run(
        [sys.executable,str(ROOT/'tools/ci/run_progression_sequence_mission.py'), *sys.argv[1:]],
        cwd=ROOT,env={**os.environ,'WEBEEBLOCKS_CI_NEUTRAL_START':'1'},
        check=False).returncode

if __name__=='__main__':
    raise SystemExit(main())
