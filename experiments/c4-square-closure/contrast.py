"""Non-decision C4 contrast: actual historical 32-ms square, not product qualification.

Full archive vs projected archive of same commit, then projection of another
commit, then explicitly localized offline variant. No change to a product test.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ci-artifacts/c4-square-closure"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "tools/ci"))
from localize_webots_world import localize
from run_crazyflie_primitive_matrix import prepare_pinned_webots_projects
from summarize_crazyflie_repeatability import parse_result

OLD = "088c983a7bcb9b250928f435019f617c1997726f"
NEW = "93daab2e3579619d9b1e41624797605b1a9d6e0d"
IMAGE = "cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099"
CONTROLLER = "controllers/crazyflie_square"
WORLD = "worlds/crazyflie_square.wbt"
INPUTS = [
    CONTROLLER + "/Makefile",
    CONTROLLER + "/crazyflie_square.c",
    CONTROLLER + "/pid_controller.c",
    CONTROLLER + "/pid_controller.h",
    WORLD,
    "tools/ci/summarize_crazyflie_repeatability.py",
]
report = {"old": OLD, "new": NEW, "image": IMAGE, "trials": {}}
def save():
    (OUT / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)

def manifest(folder):
    return {p: {"sha256": sha((folder / p).read_bytes()),
                "mode": (folder / p).stat().st_mode & 0o777}
            for p in INPUTS}

def archive(ref, folder, full):
    folder.mkdir()
    raw = git("archive", ref, *( [] if full else INPUTS))
    subprocess.run(["tar", "-xf", "-", "-C", str(folder)], input=raw, check=True)
    actual = manifest(folder)
    for p in INPUTS:
        assert actual[p]["sha256"] == sha(git("show", ref + ":" + p)), p
        assert git("ls-tree", ref, p).startswith(b"100644 blob "), p
        assert actual[p]["mode"] == 0o644, p
    if not full:
        assert sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()) == sorted(INPUTS)
    return actual

def execute(name, folder, command, timeout):
    start = time.monotonic()
    try:
        p = subprocess.run(command, cwd=folder, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
        (OUT / (name + ".log")).write_bytes(p.stdout)
        return p.returncode, round(time.monotonic() - start, 3), p.stdout
    except subprocess.TimeoutExpired as e:
        (OUT / (name + ".log")).write_bytes(e.stdout or b"")
        return 124, round(time.monotonic() - start, 3), e.stdout or b""

def docker(folder, *opts, inner, directory="/workspace"):
    return ["docker", "run", "--rm", *opts, "-e", "LIBGL_ALWAYS_SOFTWARE=true",
            "-e", "WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE=true",
            "-v", str(folder) + ":/workspace", "-w", directory,
            IMAGE, "bash", "-lc", inner]

def trial(name, folder, projects=None):
    info = report["trials"][name] = {}
    code, seconds, _ = execute(name + "-build", folder,
        docker(folder, "--network", "none", inner="make clean && make",
               directory="/workspace/" + CONTROLLER), 120)
    info.update(build_exit=code, build_seconds=seconds)
    save()
    if code != 0:
        return
    binary = folder / CONTROLLER / "crazyflie_square"
    info["binary_sha256"] = sha(binary.read_bytes())
    info["world_sha256"] = sha((folder / WORLD).read_bytes())
    dest = folder / "ci-artifacts/crazyflie-square-result.txt"
    dest.parent.mkdir(exist_ok=True)
    dest.unlink(missing_ok=True)
    opts = ["--network", "none", "-v", str(projects) + ":/usr/local/webots/projects:ro"] if projects else []
    code, seconds, log = execute(name + "-native", folder,
        docker(folder, *opts, inner="timeout -k 5s 90s xvfb-run -a webots --stdout --stderr --batch --mode=fast /workspace/" + WORLD), 110)
    info.update(native_exit=code, native_seconds=seconds)
    if dest.is_file():
        (OUT / (name + "-result.txt")).write_bytes(dest.read_bytes())
    if code == 0 and b"ERROR:" not in log and b"WEBEEBLOCKS_CF_SQUARE_FAILED" not in log and dest.is_file() and dest.stat().st_size:
        try:
            values = parse_result(dest)
            values.pop("file")
            info["metrics"] = values
        except Exception as e:
            info["parse_error"] = str(e)
    save()

with tempfile.TemporaryDirectory(prefix="c4-square-") as tmp:
    temp = Path(tmp)
    # Docker mounts all arms at the same in-container path. Independent processes.
    full, old, new, offline, mutant = [temp / k for k in ("full-old","project-old","project-new","offline-new","mutant")]
    report["inputs"] = {"full-old": archive(OLD, full, True),
                        "project-old": archive(OLD, old, False),
                        "project-new": archive(NEW, new, False),
                        "offline-new": archive(NEW, offline, False)}
    assert len({json.dumps(x, sort_keys=True) for x in report["inputs"].values()}) == 1
    save()
    for name, folder in (("full-old", full), ("project-old", old), ("project-new", new)):
        trial(name, folder)
    # Use the existing exact upstream sparse asset preparer. A separate arm
    # changes only the URL prefix and native network availability.
    try:
        projects = prepare_pinned_webots_projects(ROOT)
        w = offline / WORLD
        local = w.with_name(".localized.wbt")
        localize(w, local, expected=4)
        local.replace(w)
        trial("offline-new", offline, projects)
    except Exception as e:
        report["offline_preparation_error"] = repr(e)
        save()
    # Discriminating negative: a direct required input change must affect the
    # manifest and the real build. Also test missing input and a mode change.
    archive(NEW, mutant, False)
    f = mutant / CONTROLLER / "pid_controller.c"
    raw = f.read_bytes()
    f.write_bytes(b"#error C4_REQUIRED_INPUT_MUTATION\n" + raw)
    assert manifest(mutant) != report["inputs"]["project-new"]
    code, sec, log = execute("mutant-build", mutant,
        docker(mutant, "--network", "none", inner="make clean && make",
               directory="/workspace/" + CONTROLLER), 120)
    report["mutant"] = {"build_exit": code, "seconds": sec,
                        "marker": b"C4_REQUIRED_INPUT_MUTATION" in log}
    f.write_bytes(raw)
    f.chmod(0o755)
    assert manifest(mutant) != report["inputs"]["project-new"]
    f.chmod(0o644)
    f.unlink()
    try:
        manifest(mutant)
    except FileNotFoundError:
        report["mutant"]["missing_refused"] = True
    else:
        raise AssertionError("missing input admitted")
    save()
    print(json.dumps(report, indent=2), flush=True)
    actual = report["trials"]
    assert report["mutant"]["build_exit"] != 0 and report["mutant"]["marker"]
    assert report["mutant"]["missing_refused"]
    assert set(actual) == {"full-old", "project-old", "project-new", "offline-new"}
    assert all("metrics" in x for x in actual.values()), "native trial not established"
    assert len({x["binary_sha256"] for x in actual.values()}) == 1, "binary difference"
    assert len({json.dumps(x["metrics"], sort_keys=True) for x in actual.values()}) == 1, "native observed metrics differ"
    print("C4_BOUNDED_SQUARE_CLOSURE_CONTRAST_PASS (not CI Gate, not reuse authorization)")
