#!/usr/bin/env python3
"""One-shot #965 feasibility: unchanged Firefox/Qt oracle, no Ubuntu mirrors."""
import difflib
import hashlib
import os
from pathlib import Path
import subprocess
import re

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "tools/ci/run_runtime_v2_firefox_project_files.py"
OUT = ROOT / "ci-artifacts/965-firefox-no-apt"
OUT.mkdir(parents=True, exist_ok=True)
original = RUNNER.read_bytes()
assert subprocess.check_output(["git", "hash-object", str(RUNNER)], text=True).strip() == "14ff74b8a7acab03c51eba40d990e270e2c6c447"
source = original.decode("utf-8")
archive = Path(os.environ["FIREFOX_INPUT"]).resolve(strict=True)
assert archive.is_file()
digest = hashlib.sha256()
with archive.open("rb") as stream:
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
assert digest.hexdigest() == "fd9ec3f5f113d0825ca0bd1ab3c0756fbc40241034eefce6743be953bcca7473"
image = os.environ["LOCKED_BROWSER_IMAGE"]
assert re.fullmatch(r"sha256:[0-9a-f]{64}", image)
firefox = Path(os.environ["FIREFOX_EXTRACTED"]).resolve(strict=True)
assert (firefox / "firefox").is_file()
projects = Path(os.environ["OUTCOME_PROJECTS"]).resolve(strict=True)
assert projects.is_dir()
assert (projects / "robots/bitcraze/crazyflie/protos/Crazyflie.proto").is_file()
start = "apt-get update >/dev/null\n"
end = "echo \"{FIREFOX_SHA256}  /tmp/firefox.tar.xz\" | sha256sum -c -\n"
removed = "apt-get update >/dev/null\nDEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \\\\\n  wget ca-certificates xz-utils libgtk-3-0 libdbus-glib-1-2 libasound2 libxtst6 >/dev/null\nwget -q -O /tmp/firefox.tar.xz {FIREFOX_URL}\n"
docker = "            \"docker\", \"run\", \"--rm\",\n"
assert source.count(start) == source.count(end) == source.count(docker) == 1
assert source[source.index(start):source.index(end)] == removed
# The verified publisher archive is now extracted by the runner, not the SDK.
unpack = 'tar -xJf /tmp/firefox.tar.xz -C /tmp\n'
assert source.count(unpack) == 1
candidate = source.replace(removed + end + unpack,
    'cp -a /wbb-input/firefox /tmp/firefox\n', 1)
assert candidate != source and unpack not in candidate
image_seam = '            "cyberbotics/webots:R2025a-ubuntu22.04",\n'
assert candidate.count(image_seam) == 1
candidate = candidate.replace(image_seam, '            ' + repr(image) + ',\n', 1)
candidate = candidate.replace(docker, '            "docker", "run", "--rm", "--network", "none",\n'
    '            "-v", ' + repr(str(firefox) + ":/wbb-input/firefox:ro") + ',\n'
    '            "-v", ' + repr(str(projects) + ":/usr/local/webots/projects:ro") + ',\n', 1)
assert "apt-get " not in candidate and "wget -q " not in candidate
assert candidate.count('"--network", "none"') == 1
(OUT / "runner.patch").write_text("".join(difflib.unified_diff(source.splitlines(True),
    candidate.splitlines(True), fromfile="original", tofile="offline-probe")), encoding="utf-8")
(OUT / "input.txt").write_text(f"base=40f873e36ace88456de86b242ce179afb1162174\nrunner_blob=14ff74b8a7acab03c51eba40d990e270e2c6c447\nfirefox_sha256={digest.hexdigest()}\nprepared_image={image}\n", encoding="utf-8")
namespace = {"__name__": "firefox_offline_probe", "__file__": str(RUNNER)}
exec(compile(candidate, str(RUNNER), "exec"), namespace)
assert namespace["main"]() == 0
from sys import path
path.insert(0, str(ROOT / "tools/ci"))
from grand_prix_u_log_capture import require_no_terminal_crash
log = ROOT / "ci-artifacts/runtime-v2-project-files/firefox/webots.log"
require_no_terminal_crash(log)
assert "ERROR:" not in log.read_text(errors="replace"), "native world/fixture error"
