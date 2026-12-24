#!/usr/bin/env python3
"""Run the unchanged A7 native oracle with the existing pinned R2025a assets."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from prepare_classroom_altitude_scene_ack import ROOT, SOURCE
from localize_webots_world import localize
from run_grand_prix_route_pause_product_native import install_official_assets_for_native_probe
from tools.grand_prix.launch_linux import webots_home


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("WEBEEBLOCKS_CI_LOCAL_CLASSROOM_SOURCE"):
        raise RuntimeError("fresh disposable A7 CI container required")
    command = sys.argv[1:]
    scripts = [Path(arg).stem for arg in command if arg.endswith(".py")]
    if len(scripts) != 1 or not scripts[0].startswith("run_classroom_mini_gp_"):
        raise ValueError("one native A7 witness required")
    evidence = ROOT / "ci-artifacts/progression-mini-gp-assets"
    evidence.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    # This job-local cache only avoids downloading verified identical bytes
    # once per isolated Docker invocation. The existing lock rechecks each byte.
    os.environ["WEBEEBLOCKS_OUTCOME_ASSET_CACHE"] = str(evidence / "cache")
    with tempfile.TemporaryDirectory(prefix="wbb-a7-assets-") as name:
        folder = Path(name)
        receipt = evidence / (scripts[0] + ".json")
        if receipt.exists():
            raise FileExistsError("refuse stale A7 asset preparation receipt")
        install_official_assets_for_native_probe(webots_home(None), folder, receipt)
        localized = folder / "classroom.wbt"
        localize(SOURCE, localized, expected=4)
        details = json.loads(receipt.read_text(encoding="utf-8"))
        details["classroom_source_world_sha256"] = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        details["classroom_local_world_sha256"] = hashlib.sha256(localized.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(details, indent=2) + "\n", encoding="utf-8")
        env["WEBEEBLOCKS_CI_LOCAL_CLASSROOM_SOURCE"] = str(localized)
        return subprocess.run(command, cwd=ROOT, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
