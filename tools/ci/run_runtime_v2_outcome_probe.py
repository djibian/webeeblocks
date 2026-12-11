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

# Every active shard has a real independent proof. Keep surviving IDs stable
# for diagnostics and artifact provenance; 2, 3, 4 and 5 are retired, never empty PASS.
NEUTRAL_START = "tools/ci/run_classroom_neutral_start.py"
SHARD_PROOFS = {
    0: ("tools/ci/run_progression_sequence_mission.py",),
    1: (NEUTRAL_START,),
    6: (FRESHNESS,),
}
PROGRESSION = tuple(proof for shard, proofs in SHARD_PROOFS.items()
                    if shard != 6 for proof in proofs)
ARCHIVED_SIMPLE_DECISION = "tools/ci/run_progression_simple_decision_mission.py"
ARCHIVED_SIMPLE_DECISION_SHA = "4d3b6768cc32a857ebfe62cf0f9b9daaef79435a"
ARCHIVED_REPEAT = "tools/ci/run_progression_repeat_mission.py"
ARCHIVED_REPEAT_SHA = "aff3eec25373b00047eb13163a88857040ae1dd5"
ARCHIVED_AUTONOMOUS = "tools/ci/run_progression_autonomous_mission.py"
ARCHIVED_AUTONOMOUS_SHA = "d60438e004835be5d44f988ac02e19f15485cd46"
ARCHIVED_MEMORY = "tools/ci/run_progression_memory_mission.py"
ARCHIVED_MEMORY_OVERWRITE = "tools/ci/run_progression_memory_overwrite.py"
# Durable main ancestor with all ten original native evidence source blobs.
ARCHIVED_MEMORY_SHA = "352c19706244312adefb9fb90e05d86aa1879721"
ARCHIVED_COMBINED = "tools/ci/run_progression_combined_decisions_mission.py"
ARCHIVED_COMBINED_SHA = "0c139544ff6663508a9680607d9f94d03efe9365"
ARCHIVED_REACTIVE = "tools/ci/run_progression_reactive_mission.py"
ARCHIVED_REACTIVE_SHA = "06191f5a5ec593ed37da894814fcc49d4a43eb07"
ARCHIVED_ORIENTATION_PUPIL = "tools/ci/run_classroom_orientation_pupil.py"
ARCHIVED_ORIENTATION_PUPIL_SHA = "b86edc2d67130d7d66bd300437e4c1d7e2bdb52a"


def proofs_for_shard(shard: int) -> tuple[str, ...]:
    if shard not in SHARD_PROOFS:
        raise ValueError(f"invalid progression shard: {shard}")
    return SHARD_PROOFS[shard]


def record_archive(attestation, key, script, source_sha):
    attestation[key] = {
        "script": script,
        "source_sha": source_sha,
        "disposition": "ARCHIVE_ONLY",
        "execution": "NOT_EXECUTED",
    }
    print(f"ARCHIVE_ONLY, NOT_EXECUTED: {source_sha}:{script}")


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
    parser.add_argument("--shard", type=int, choices=tuple(SHARD_PROOFS),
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
        if delegate_shared and proof == NEUTRAL_START:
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
            record_archive(attestation, "historical_simple_decision",
                           ARCHIVED_SIMPLE_DECISION, ARCHIVED_SIMPLE_DECISION_SHA)
        if args.shard == 1:
            record_archive(attestation, "historical_orientation_pupil",
                           ARCHIVED_ORIENTATION_PUPIL, ARCHIVED_ORIENTATION_PUPIL_SHA)
        if args.shard == 6:
            record_archive(attestation, "historical_autonomous",
                           ARCHIVED_AUTONOMOUS, ARCHIVED_AUTONOMOUS_SHA)
            record_archive(attestation, "historical_repeat",
                           ARCHIVED_REPEAT, ARCHIVED_REPEAT_SHA)
            record_archive(attestation, "historical_memory",
                           ARCHIVED_MEMORY, ARCHIVED_MEMORY_SHA)
            record_archive(attestation, "historical_memory_overwrite",
                           ARCHIVED_MEMORY_OVERWRITE, ARCHIVED_MEMORY_SHA)
            record_archive(attestation, "historical_combined_decisions",
                           ARCHIVED_COMBINED, ARCHIVED_COMBINED_SHA)
            record_archive(attestation, "historical_reactive",
                           ARCHIVED_REACTIVE, ARCHIVED_REACTIVE_SHA)
        manifest.write_text(json.dumps(attestation, indent=2) + "\n", encoding="utf-8")
        print(f"PASS native R2025a proofs required for progression shard {args.shard}")
    elif len(proofs) == 1:
        print("PASS real-Webots activity outcome foundation; progression missions are proved by the required Runtime suite on the same exact CI target")
    else:
        print("PASS real-Webots activity outcome foundation and active progression missions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
