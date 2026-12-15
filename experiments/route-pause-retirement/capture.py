#!/usr/bin/env python3
"""One-shot private kernel core diagnostic of the exact RED PAUSE arm.

No debugger attached to live Webots. Same actual browser/native acquisition,
unchanged experiment runner, distinct pinned offline debugger. No raw core
or sysroot in the artifact directory. This is not a qualification candidate.
"""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ci import run_grand_prix_u_core_capture as capture
from tools.ci.prepare_webots_browser import prepare

OUT = ROOT / "ci-artifacts/route-pause-core"
ARM = ROOT / "ci-artifacts/runtime-v2-webots/product-native-pause"
BINARY = Path("/usr/local/webots/bin/webots-bin")
SUBJECT = "25392be329f2a9ab6e0103aa430986ad9aa665b9"
RUNNER_BLOB = "205a46b069ee00f9b27482c79cb39fc4ce4a9641"


def verify_source():
    path = "tools/ci/run_grand_prix_route_pause_product_native.py"
    actual = subprocess.check_output(["git", "hash-object", path], cwd=ROOT, text=True).strip()
    if actual != RUNNER_BLOB:
        raise RuntimeError("actual PAUSE runner differs from RED subject")
    base = subprocess.check_output(["git", "rev-parse", SUBJECT + ":" + path],
                                   cwd=ROOT, text=True).strip()
    if base != actual:
        raise RuntimeError("source binding failed")


def analyse(core, binary, label):
    # Reuse the exact-image ELF export, private mounts, bounded offline GDB and
    # original thread-helper verification. Pass the LOCAL subject image ID to
    # the debugger process too; its default IMAGE describes the U campaign.
    with tempfile.TemporaryDirectory(prefix="gp-u-sysroot-", dir="/tmp") as tmp:
        sysroot = Path(tmp)
        capture.export_snapshot(core, binary, sysroot)
        cid = core.parent / (label + ".cid")
        code = ("import sys; sys.path.insert(0,'/workspace'); "
                "from tools.ci import run_grand_prix_u_core_capture as c; "
                "from pathlib import Path; c.IMAGE=sys.argv[1]; "
                "raise SystemExit(c.container_backtrace(*map(Path,sys.argv[2:])))")
        command = ["docker", "run", "--rm", "--pull", "never",
                   "--network", "none", "--cidfile", str(cid),
                   "-v", f"{ROOT}:/workspace:ro",
                   "-v", f"{OUT}:{OUT}",
                   "-v", f"{core.parent}:{core.parent}:ro",
                   "-v", f"{sysroot}:{sysroot}:ro",
                   "--entrypoint", "python3", capture.debugger_image(),
                   "-c", code, capture.IMAGE, str(core), str(binary),
                   str(OUT / label), str(sysroot)]
        try:
            return subprocess.run(command, timeout=40, check=False).returncode
        finally:
            capture.retire_container(cid)


def observed_boundary():
    evidence = {}
    log = ARM / "webots.log"
    if log.is_file():
        lines = log.read_text(errors="replace").splitlines()
        evidence["launcher_sigsegv_pids"] = [
            int(m.group(1)) for line in lines
            if (m := re.search(r':\s+(\d+)\s+Segmentation fault.*webots-bin', line))
        ]
        evidence["terminating_lines"] = [
            i + 1 for i, line in enumerate(lines) if "Terminating" in line]
        evidence["sigsegv_lines"] = [
            i + 1 for i, line in enumerate(lines) if "Segmentation fault" in line]
    journal = ARM / "browser-events.jsonl"
    if journal.is_file():
        try:
            rows = [json.loads(line)["event"] for line in journal.read_text().splitlines()]
            stages = [row["stage"] for row in rows]
            if not all(isinstance(stage, str) for stage in stages):
                raise ValueError("invalid browser stage")
            evidence["browser_stages"] = stages
        except (OSError, ValueError, KeyError, TypeError) as error:
            evidence["browser_parse_error"] = type(error).__name__
    retirement = ARM / "retirement.json"
    if retirement.is_file():
        try:
            value = json.loads(retirement.read_text())
            if not isinstance(value, dict):
                raise ValueError("invalid retirement object")
            evidence["retirement"] = value
        except (OSError, ValueError, TypeError) as error:
            evidence["retirement_parse_error"] = type(error).__name__
    return evidence


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    capture.OUT = OUT
    record = dict(schema=1, status="UNPROVEN", raw_core_uploaded=False,
                  original_red_subject=SUBJECT, runner_blob=RUNNER_BLOB,
                  subject_returncode=None, subject_timed_out=False, subject_init=True)
    def interrupted(signum, frame):
        raise InterruptedError(f"capture interrupted by signal {signum}")
    old = {sig: signal.signal(sig, interrupted) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        verify_source()
        if ARM.exists():
            raise RuntimeError("stale PAUSE artifacts")
        capture.IMAGE = prepare("chrome-qt")
        actual_id = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", capture.IMAGE],
            text=True).strip()
        if actual_id != capture.IMAGE:
            raise RuntimeError("exact browser image identity mismatch")
        record["subject_image_id"] = actual_id
        record["browser_inputs_sha256"] = capture.digest(
            ROOT / "tools/ci/webots_browser/inputs.json")
        debugger = capture.debugger_image()
        subprocess.run(["docker", "pull", debugger], check=True, timeout=180)
        with tempfile.TemporaryDirectory(prefix="gp-u-core-", dir="/tmp") as tmp:
            directory = Path(tmp)
            with capture.kernel_capture(directory, record):
                preflight, executable = capture.preflight(directory)
            if analyse(preflight, executable, "core-capture-preflight") != 0:
                raise RuntimeError("exact-browser-image post-mortem preflight failed")
            if not capture.control_threads_verified(
                    (OUT / "core-capture-preflight.txt").read_text()):
                raise RuntimeError("preflight distinct threads/helper unproven")
            record["preflight_verified"] = True
            preflight.unlink()
            ARM.mkdir(parents=True)
            cid = directory / "subject.cid"
            # Same authenticated xvfb-run; Docker init prevents the observed
            # PID-1 wrapper readiness stall (contrast run 49422261702).
            command = ["docker", "run", "--rm", "--init", "--pull", "never", "--cidfile", str(cid),
                       *capture.core_mount(str(directory)),
                       "-e", "LIBGL_ALWAYS_SOFTWARE=true",
                       "-e", "WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE=true",
                       "-v", f"{ROOT}:/workspace", "-w", "/workspace", capture.IMAGE,
                       "bash", "-lc",
                       'set -e; chmod +x tools/ci/webots_runtime_v2_browser.sh; '
                       'python3 tools/ci/test_pause_wwi_evidence.py; '
                       'xvfb-run -a -e ci-artifacts/runtime-v2-webots/product-native-pause/xvfb.log '
                       '-s "-screen 0 1280x900x24" '
                       'python3 tools/ci/run_grand_prix_route_pause_product_native.py --pause']
            # No change to native deadlines or terminal predicates. The host
            # bound is additional containment; no rerun if this arm fails.
            with capture.kernel_capture(directory, record):
                try:
                    record["subject_returncode"] = subprocess.run(
                        command, timeout=900, check=False).returncode
                except subprocess.TimeoutExpired:
                    record["subject_timed_out"] = True
                finally:
                    capture.retire_container(cid)
                    if record["subject_timed_out"] and not cid.is_file():
                        raise RuntimeError("timeout without owned container identity")
            record["native_core_inventory"] = capture.inventory_native_cores(directory, "webots-bin")
            record["observed_boundary"] = observed_boundary()
            found = capture.cores(directory, "webots-bin")
            if len(found) != 1:
                raise RuntimeError(f"expected exactly one native core, found {len(found)}")
            pid = int(found[0].name.split(".")[2])
            record["core_pid"] = pid
            record["launcher_pid_match"] = (
                record["observed_boundary"].get("launcher_sigsegv_pids") == [pid])
            # Always obtain the stack if there is exactly one bounded core,
            # even if attribution is unproven. Do not equate it with the RED
            # terminal crash unless the actual PID and boundary support it.
            code = analyse(found[0], BINARY, "pause-host-backtrace")
            record["backtrace_returncode"] = code
            if code == 0:
                boundary = record["observed_boundary"]
                complete_aux = ("browser_stages" in boundary and
                                "retirement" in boundary)
                record["status"] = ("CAPTURED_PID_MATCH"
                                    if record["launcher_pid_match"]
                                    and not record["subject_timed_out"] and complete_aux
                                    else "CAPTURED_PHASE_UNPROVEN")
            else:
                record["status"] = "UNPROVEN"
            if code:
                raise RuntimeError("native stack incomplete")
        # A captured failure is still a failure. A non-reproduction or a
        # contradictory nominal run cannot produce a positive decision.
        return record["subject_returncode"] or 1
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        record["reason"] = type(error).__name__ + ": " + str(error)[:500]
        return record["subject_returncode"] or 1
    finally:
        capture.write_json(OUT / "capture-host.json", record)
        for sig, handler in old.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    raise SystemExit(main())
