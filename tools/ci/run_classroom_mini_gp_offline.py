#!/usr/bin/env python3
"""Run unchanged A7 and A4 native oracles with the pinned R2025a assets."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from prepare_classroom_altitude_scene_ack import ROOT, SOURCE
from runtime_v2_outcome_assets import prepare, install_verified_projects
sys.path.insert(0, str(ROOT))
from tools.grand_prix.launch_linux import ensure_blockly_assets, ensure_webots_assets, webots_home

A4_RUNNERS = frozenset('run_classroom_decision_h_' + name for name in (
    'native_start', 'range', 'low_contact', 'scene_selector', 'pupil', 'blind'))


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("WEBEEBLOCKS_CI_LOCAL_CLASSROOM_SOURCE"):
        raise RuntimeError("fresh disposable classroom CI container required")
    command = sys.argv[1:]
    scripts = [Path(arg).stem for arg in command if arg.endswith(".py")]
    if len(scripts) != 1:
        raise ValueError("one native classroom witness required")
    if scripts[0] in A4_RUNNERS:
        family = 'decision-h'
    elif scripts[0].startswith('run_classroom_mini_gp_'):
        family = 'mini-gp'
    else:
        raise ValueError("unsupported native classroom witness")
    evidence = ROOT / ('ci-artifacts/progression-' + family + '-assets')
    evidence.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    # Share the existing lock-keyed R2025a cache across native CI jobs.
    # The job's mounted workspace is private; the lock rechecks every byte.
    os.environ["WEBEEBLOCKS_OUTCOME_ASSET_CACHE"] = str(ROOT / ".ci-r2025a-outcome-assets")
    with tempfile.TemporaryDirectory(prefix="wbb-classroom-assets-") as name:
        folder = Path(name)
        receipt = evidence / (scripts[0] + ".json")
        if receipt.exists():
            raise FileExistsError("refuse stale classroom asset preparation receipt")
        # Prepare the actual classroom source, not a surrogate route world.
        # The physical-only A4 witnesses have no Blockly/Node requirement.
        # Keep the existing Blockly check for pupil/browser witnesses and A7.
        home = webots_home(None)
        localized, projects = prepare(folder / "verified-official-assets", SOURCE, receipt)
        install_verified_projects(home, projects)
        ensure_webots_assets(home)
        if family == "mini-gp" or scripts[0] in {
                "run_classroom_decision_h_pupil", "run_classroom_decision_h_blind"}:
            ensure_blockly_assets()
        details = json.loads(receipt.read_text(encoding="utf-8"))
        details["classroom_source_world_sha256"] = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        details["classroom_local_world_sha256"] = hashlib.sha256(localized.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(details, indent=2) + "\n", encoding="utf-8")
        env["WEBEEBLOCKS_CI_LOCAL_CLASSROOM_SOURCE"] = str(localized)
        return subprocess.run(command, cwd=ROOT, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
