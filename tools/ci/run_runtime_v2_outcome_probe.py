#!/usr/bin/env python3
from pathlib import Path
import argparse
import os
import subprocess
import sys
import json
import time

ROOT = Path(__file__).resolve().parents[2]
FRESHNESS = "tools/ci/run_runtime_v2_outcome_freshness.py"

# The active missions retain their exact worlds, negative cases and oracles.
PROGRESSION = (
        "tools/ci/run_progression_sequence_mission.py",
        "tools/ci/run_classroom_neutral_start.py",
        "tools/ci/run_progression_reactive_mission.py",
        "tools/ci/run_progression_combined_decisions_mission.py",
        "tools/ci/run_progression_memory_mission.py",
        "tools/ci/run_progression_memory_overwrite.py",
    )
ARCHIVED_SIMPLE_DECISION = "tools/ci/run_progression_simple_decision_mission.py"
ARCHIVED_SIMPLE_DECISION_SHA = "4d3b6768cc32a857ebfe62cf0f9b9daaef79435a"
ARCHIVED_REPEAT = "tools/ci/run_progression_repeat_mission.py"
ARCHIVED_REPEAT_SHA = "aff3eec25373b00047eb13163a88857040ae1dd5"
ARCHIVED_AUTONOMOUS = "tools/ci/run_progression_autonomous_mission.py"
ARCHIVED_AUTONOMOUS_SHA = "d60438e004835be5d44f988ac02e19f15485cd46"

# 2026-10-22 adversarial CI #39768379510 falsified the original three-way
# timing estimate: e.g. repeat took ~18 min rather than ~5, while all three
# 30-minute jobs were cancelled before their final mission. Partition seven
# isolated runners by native cost, leaving variable/heavy missions separate.
# #1196: the 32-ms autonomous maze is archive-only on this exact subject.
# Shard 6 owns the single required freshness proof. Mission shards build
# their own controllers and do not consume its evidence or binaries.
# Older checkouts keep their original dispatch.
# The historical three-beacon repeat mission is archive-only; retain all
# seven required jobs and run independent memory-overwrite in shard 2.
# The old mobile-door campaign is historical; shard 0 retains sequence.
SHARD_INDICES = ((0,), (1,), (5,), (2,), (3,), (4,), ())


def proofs_for_shard(shard: int) -> tuple[str, ...]:
    if shard not in range(len(SHARD_INDICES)):
        raise ValueError(f"invalid progression shard: {shard}")
    if shard == 6:
        return (FRESHNESS,)
    return tuple(PROGRESSION[i] for i in SHARD_INDICES[shard])


def proofs_for_job(job: str) -> tuple[str, ...]:
    # The canonical Runtime suite already runs this full outcome/progression
    # probe in the sibling runtime-v2-core job on the same exact target SHA.
    # Do not spend the bounded student-ui or runtime-v2-webots integration
    # budgets on the same long real-Webots progression missions a second time;
    # those jobs still prove outcome freshness here before their own dedicated
    # UI/render/dynamic-Webots evidence.
    if job in ("runtime-v2-webots", "student-ui"):
        return (FRESHNESS,)
    return (FRESHNESS, *PROGRESSION)


def main() -> int:
    parser = argparse.ArgumentParser(description="Native R2025a outcome and active progression proofs")
    parser.add_argument("--shard", type=int, choices=range(len(SHARD_INDICES)),
                        help="run one complete partition in an isolated required CI job")
    args = parser.parse_args()
    proofs = (proofs_for_shard(args.shard) if args.shard is not None
              else proofs_for_job(os.environ.get("GITHUB_JOB", "")))
    # Do not conflate an Actions pull-request merge ref with the exact tested
    # candidate. Every native runner checks the checkout against its target SHA.
    checkout_sha = None
    expected_sha = os.environ.get("WEBEEBLOCKS_CI_TARGET_SHA")
    if args.shard is not None and expected_sha:
        checkout_sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        if checkout_sha != expected_sha:
            print(f"FAIL native shard checkout {checkout_sha} != {expected_sha}", file=sys.stderr)
            return 2

    # Only the required exact-subject shard may omit the duplicate shell runs.
    delegate_shared = args.shard == 1 and checkout_sha is not None
    completed = []
    for proof in proofs:
        began = time.monotonic()
        print(f"BEGIN native R2025a proof {proof}", flush=True)
        command = [sys.executable, proof]
        if delegate_shared and proof == PROGRESSION[1]:
            command.append("--delegate-shared-regressions")
        result = subprocess.run(command, cwd=ROOT, check=False)
        seconds = round(time.monotonic() - began, 2)
        print(f"END native R2025a proof {proof}: exit={result.returncode} elapsed={seconds}s", flush=True)
        if result.returncode:
            return result.returncode
        completed.append({"script": proof, "elapsed_seconds": seconds})
    if args.shard is not None:
        # A full-shard manifest only exists when *every* native subprocess
        # succeeded. On abort/timeout only diagnostic artifacts are retained.
        if checkout_sha is None:
            checkout_sha = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip()
        manifest = ROOT / f"ci-artifacts/runtime-v2-progression-shard-{args.shard}/manifest.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        attestation = {
            "schema_version": 1,
            "head_sha": checkout_sha,
            "shard": args.shard,
            "required_proofs": list(proofs),
            "completed_proofs": completed,
            "complete": True,
        }
        if delegate_shared:
            attestation["shared_native_regressions"] = {
                "cases": ["land", "airborne-idle", "idle-stop"],
                "head_sha": checkout_sha,
                "required_shard": 0,
                "execution": "NOT_EXECUTED",
                "disposition": "DELEGATED",
            }
        if args.shard == 0:
            attestation["historical_simple_decision"] = {
                "script": ARCHIVED_SIMPLE_DECISION,
                "source_sha": ARCHIVED_SIMPLE_DECISION_SHA,
                "disposition": "ARCHIVE_ONLY",
                "execution": "NOT_EXECUTED",
            }
            print(f"ARCHIVE_ONLY, NOT_EXECUTED: {ARCHIVED_SIMPLE_DECISION_SHA}:{ARCHIVED_SIMPLE_DECISION}")
        if args.shard == 2:
            attestation["historical_repeat"] = {
                "script": ARCHIVED_REPEAT,
                "source_sha": ARCHIVED_REPEAT_SHA,
                "disposition": "ARCHIVE_ONLY",
                "execution": "NOT_EXECUTED",
            }
            print(f"ARCHIVE_ONLY, NOT_EXECUTED: {ARCHIVED_REPEAT_SHA}:{ARCHIVED_REPEAT}")
        if args.shard == 6:
            attestation["historical_autonomous"] = {
                "script": ARCHIVED_AUTONOMOUS,
                "source_sha": ARCHIVED_AUTONOMOUS_SHA,
                "disposition": "ARCHIVE_ONLY",
                "execution": "NOT_EXECUTED",
            }
            print(f"ARCHIVE_ONLY, NOT_EXECUTED: {ARCHIVED_AUTONOMOUS_SHA}:{ARCHIVED_AUTONOMOUS}")
        manifest.write_text(json.dumps(attestation, indent=2) + "\n", encoding="utf-8")
        print(f"PASS native R2025a proofs required for progression shard {args.shard}")
    elif len(proofs) == 1:
        print("PASS real-Webots activity outcome foundation; progression missions are proved by the required Runtime suite on the same exact CI target")
    else:
        print("PASS real-Webots activity outcome foundation and active progression missions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
