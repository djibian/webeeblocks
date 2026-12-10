#!/usr/bin/env python3
"""Read-only CI performance / historical-evidence audit. Never grants a CI GO.

The canonical CI Gate remains the sole automated merge check. This script uses
public GitHub Actions run/job metadata, not billable-minute or coverage claims.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import statistics
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

WORKFLOW = "ci.yml"
SHARDS = tuple(f"Runtime suite / runtime-v2-progression (shard {n})" for n in range(7))
HISTORICAL_NAMES = ("historical", "webots-smoke")
# #1176 owner decision 7426588210, integrated by #1178. This describes
# observed workload for advisory timing only, never CI admission.
R1A_PR_SKIPS = frozenset(f"Webots suite / {name}" for name in (
    "encoders-historical", "gyro-gps-historical", "light-sensor-historical",
))
# Known complete display-name inventory of the 54-job canonical CI profile,
# established against the workflows at f8fe61f5 and full API job lists from
# runs 47444356950, 47499884567 and 47517998213. It is an advisory workload
# signature, not an integration gate. Unknown inventories are not comparable.
FULL_JOB_PROFILE = frozenset((
    "CI Gate", "Select suites", *SHARDS,
    *(f"Runtime suite / {name}" for name in (
        "clean-checkout-runtime-v2",
        "grand-prix-progression-a1-native",
        "grand-prix-progression-a2-native",
        "grand-prix-progression-a3-native",
        "grand-prix-progression-a4-native",
        "grand-prix-progression-a5-native",
        "grand-prix-prototype",
        "grand-prix-route-evaluator",
        "grand-prix-u-geometry",
        "grand-prix-v2-native-matrix",
        "progression-mini-gp-native",
        "reset-contract-fast",
        "reset-replay-webots",
        "runtime-v2-core",
        "runtime-v2-observability",
        "runtime-v2-project-files",
        "runtime-v2-webots",
        "runtime-v2-windows-assets",
        "runtime-v2-windows-release",
        "student-ui",
    )),
    *(f"Runtime suite / Grand Prix A{n} complete native campaign / Native R2025a A{n}"
      for n in (6, 7, 8)),
    *(f"Webots suite / {name}" for name in (
        "c-world-z-research",
        "crazyflie-ab-matrix",
        "crazyflie-b-edges",
        "crazyflie-blockly-l",
        "crazyflie-l-course",
        "crazyflie-primitive-matrix",
        "crazyflie-runtime-wwi",
        "crazyflie-square",
        "crazyflie-square-position",
        "encoders-historical",
        "first-collision-obstacle",
        "gyro-gps-historical",
        "historical-blockly-ui",
        "light-sensor-historical",
        "parametric-blockly-obstacle",
        "robot-window-roundtrip",
        "s3-surface-offset-build",
        "sensor-probing-historical",
        "stop-vs-chain",
        "strategy-timing",
        "timed-challenge-ux",
        "webots-smoke",
    )),
))
# A7 shared workflow changes only the display name of one existing job.
# Keep the former complete profile for historical timing; never pool names
# across these topologies and never admit a missing or extra nested job.
A7_SHARED_JOB_PROFILE = (FULL_JOB_PROFILE - {"Runtime suite / progression-mini-gp-native"}
                         | {"Runtime suite / progression-mini-gp-native / native"})
# A4 shares a workflow definition while preserving the Runtime core job id.
A4_SHARED_JOB_PROFILE = (A7_SHARED_JOB_PROFILE - {"Runtime suite / runtime-v2-core"}
                         | {"Runtime suite / runtime-v2-core / runtime-v2-core"})
# Owner decision #1176 / 7516280841: archive only Pioneer XML/WebSocket.
# New inventory, never pooled with the earlier 54-job campaigns.
R1B_SCOPE_JOB = "Webots suite / pioneer-archive-scope"
R1B_UI_JOB = "Webots suite / historical-blockly-ui"
R1B_JOB_PROFILE = A4_SHARED_JOB_PROFILE | {R1B_SCOPE_JOB}
R1B_PR_SKIPS = R1A_PR_SKIPS | {R1B_UI_JOB}
R1B_NON_PR_SKIPS = frozenset({R1B_UI_JOB})
# R4: distinct advisory timing cohort; never used for CI admission.
R4_STRATEGY_JOB = "Webots suite / strategy-timing"
R4_WWI_JOB = "Webots suite / crazyflie-runtime-wwi"
R4_PARAMETRIC_JOB = "Webots suite / parametric-blockly-obstacle"
R4_TIMED_UX_JOB = "Webots suite / timed-challenge-ux"
R4_ARCHIVE_JOBS = frozenset({R4_STRATEGY_JOB, R4_WWI_JOB, R4_PARAMETRIC_JOB, R4_TIMED_UX_JOB})
SETUP_KINDS = ("webots_pull", "blockly_assets")


def timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def minutes(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    try:
        elapsed = (timestamp(end) - timestamp(start)).total_seconds() / 60
    except (TypeError, ValueError):
        return None
    return elapsed if elapsed >= 0 else None


def observed_setup(jobs: list[dict]) -> dict:
    """Measure named setup steps, not total setup cost or billing.

    Missing timing is unknown rather than zero; skipped steps consume no
    observed setup time. Only completed successful CI runs enter the cohort.
    """
    result = {kind: {"steps": 0, "missing_timing": 0, "minutes": 0.0}
              for kind in SETUP_KINDS}
    for job in jobs:
        for step in job.get("steps") or ():
            name = step.get("name") or ""
            if name == "Pull official Webots R2025a image":
                kind = "webots_pull"
            elif name.startswith("Prepare ") and "Blockly 13.2.1" in name:
                kind = "blockly_assets"
            else:
                continue
            if step.get("conclusion") == "skipped":
                continue
            observed = result[kind]
            observed["steps"] += 1
            duration = minutes(step.get("started_at"), step.get("completed_at"))
            if duration is None:
                observed["missing_timing"] += 1
            else:
                observed["minutes"] += duration
    for observed in result.values():
        observed["minutes"] = (None if observed["missing_timing"] else
                               round(observed["minutes"], 3))
    return result


def get_json(url: str, token: str) -> dict:
    request = Request(url, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "webeeblocks-ci-optimization/1",
    })
    with urlopen(request, timeout=20) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError(f"Unexpected GitHub API JSON at {url}")
    return data


def fetch_jobs(api: str, repo: str, run_id: int, token: str, *, max_pages: int = 5) -> list[dict]:
    jobs: list[dict] = []
    total = None
    for page in range(1, max_pages + 1):
        url = f"{api}/repos/{repo}/actions/runs/{run_id}/jobs?" + urlencode({"per_page": 100, "page": page})
        payload = get_json(url, token)
        if total is None:
            total = payload.get("total_count")
            if not isinstance(total, int) or total < 0:
                raise ValueError(f"Missing job count for run {run_id}")
        batch = payload.get("jobs")
        if not isinstance(batch, list):
            raise ValueError(f"Missing job array for run {run_id}")
        jobs.extend(batch)
        if len(jobs) >= total:
            if len(jobs) != total:
                raise ValueError(f"Inconsistent job pagination for {run_id}")
            return jobs
        if not batch:
            break
    raise ValueError(f"Incomplete job pagination for run {run_id} ({len(jobs)}/{total})")


def fetch_runs(api: str, repo: str, token: str, *, days: int, limit: int, now: datetime) -> list[dict]:
    since = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found: list[dict] = []
    # Fixed upper bound: 2*limit API records; reports are samples, not exhaustive history.
    max_pages = min(5, (2 * limit + 99) // 100 + 1)
    for page in range(1, max_pages + 1):
        query = urlencode({"per_page": 100, "page": page, "status": "completed", "created": f">={since}"})
        payload = get_json(f"{api}/repos/{repo}/actions/workflows/{WORKFLOW}/runs?{query}", token)
        batch = payload.get("workflow_runs")
        if not isinstance(batch, list):
            raise ValueError("Missing canonical workflow_runs array")
        for run in batch:
            if run.get("event") not in {"pull_request", "schedule", "workflow_dispatch"}:
                continue
            if not isinstance(run.get("id"), int) or not run.get("head_sha"):
                continue
            found.append(run)
            if len(found) >= limit:
                return found
        if len(batch) < 100:
            break
    return found


def observed_draft_u(run: dict, jobs: list[dict]) -> dict | None:
    """Observe the named Draft-only step, never a qualification or a speedup.

    Historical Draft identity comes from the actual Gate name, not the current
    PR state. A cancelled campaign is not equivalent to a completed campaign.
    """
    gates = [j for j in jobs if j.get("name") == "CI Gate (Draft)"]
    if run.get("event") != "pull_request" or not gates:
        return None
    result = {"job_id": None, "conclusion": None, "seconds": None, "reason": None}

    def unknown(reason):
        return {**result, "reason": reason}

    selects = [j for j in jobs if j.get("name") == "Select suites"]
    if (len(gates) != 1 or len(selects) != 1 or
            any(j.get("name") == "CI Gate" for j in jobs)):
        return unknown("ambiguous Draft job identity")
    job = selects[0]
    if (run.get("status") != "completed" or
            type(run.get("id")) is not int or type(run.get("run_attempt")) is not int or
            not isinstance(run.get("head_sha"), str) or
            len(run["head_sha"]) != 40 or
            any(c not in "0123456789abcdef" for c in run["head_sha"]) or
            any(j.get("run_id") != run["id"] or
                j.get("run_attempt") != run["run_attempt"] or
                j.get("head_sha") != run["head_sha"] or
                j.get("status") != "completed" or
                type(j.get("id")) is not int
                for j in (job, gates[0])) or job["id"] == gates[0]["id"]):
        return unknown("unproven run/attempt/HEAD identity")
    result["job_id"] = job["id"]
    steps = [s for s in job.get("steps") or ()
             if s.get("name") == "Falsify simulation-only Grand Prix Draft prototype"]
    if len(steps) != 1:
        return unknown("missing or duplicate Draft U step")
    step = steps[0]
    result["conclusion"] = step.get("conclusion")
    if step.get("status") != "completed":
        return unknown("step not completed")
    conclusion = result["conclusion"]
    if (not isinstance(conclusion, str) or
            conclusion not in {"success", "failure", "cancelled", "timed_out", "skipped"}):
        return unknown("unrecognized step conclusion")
    # Explicit skip with no interval is zero observed work. Every dated
    # observation, including a skip, must satisfy the same job/step bounds.
    if conclusion == "skipped" and (step.get("started_at"), step.get("completed_at")) == (None, None):
        return {**result, "seconds": 0}
    times = (job.get("started_at"), step.get("started_at"),
             step.get("completed_at"), job.get("completed_at"))
    try:
        if not all(isinstance(t, str) for t in times):
            raise ValueError("missing timestamp")
        start, step_start, step_end, end = map(timestamp, times)
        if not all(t.utcoffset() is not None for t in (start, step_start, step_end, end)):
            raise ValueError("timestamp without timezone")
        if not start <= step_start <= step_end <= end:
            raise ValueError("step outside job")
    except (TypeError, ValueError):
        return unknown("missing, malformed or incoherent step timing")
    if conclusion == "skipped":
        # Compare instants before rounding: even a sub-millisecond interval
        # contradicts an explicit skip.
        if step_start != step_end:
            return unknown("incoherent skipped step timing")
        return {**result, "seconds": 0}
    return {**result, "seconds": round((step_end - step_start).total_seconds(), 3)}


def summarize_run(run: dict, jobs: list[dict]) -> dict:
    names = {j.get("name"): j for j in jobs}
    gate = names.get("CI Gate")
    all_success = bool(jobs) and all(j.get("status") == "completed" and j.get("conclusion") == "success" for j in jobs)
    has_shards = all(name in names and names[name].get("conclusion") == "success" for name in SHARDS)
    skipped = sorted(str(j.get("name")) for j in jobs if j.get("conclusion") == "skipped")
    unique_names = len(names) == len(jobs) and all(
        isinstance(j.get("name"), str) and j["name"] for j in jobs)
    complete_inventory = unique_names and any(
        names.keys() == profile for profile in (FULL_JOB_PROFILE, A7_SHARED_JOB_PROFILE, A4_SHARED_JOB_PROFILE))
    # Require the entire known inventory in BOTH regimes. Missing skipped rows
    # cannot masquerade as an older all-success run, and two identically
    # truncated observations cannot become a qualified timing cohort.
    r1a_profile = (
        run.get("event") == "pull_request"
        and skipped == sorted(R1A_PR_SKIPS)
        and all(j.get("status") == "completed" and j.get("conclusion") ==
                ("skipped" if j.get("name") in R1A_PR_SKIPS else "success")
                for j in jobs)
    )
    archive_inventory = unique_names and names.keys() == R1B_JOB_PROFILE
    archive_skips = (R1B_PR_SKIPS if run.get("event") == "pull_request"
                     else R1B_NON_PR_SKIPS)
    archive_skips = archive_skips | R4_ARCHIVE_JOBS.intersection(skipped)
    archive_profile = (
        archive_inventory
        and skipped == sorted(archive_skips)
        and all(j.get("status") == "completed" and j.get("conclusion") ==
                ("skipped" if j.get("name") in archive_skips else "success")
                for j in jobs)
    )
    full_success = (run.get("status") == "completed" and run.get("conclusion") == "success"
                    and gate is not None and gate.get("conclusion") == "success"
                    and run.get("event") in {"pull_request", "schedule", "workflow_dispatch"}
                    and has_shards
                    and ((complete_inventory and (all_success or r1a_profile))
                         or archive_profile))
    job_minutes = []
    active = {}
    executed_jobs = [job for job in jobs if job.get("conclusion") != "skipped"]
    for job in executed_jobs:
        duration = minutes(job.get("started_at"), job.get("completed_at"))
        if duration is not None:
            job_minutes.append(duration)
            if job.get("name"):
                active[job["name"]] = round(duration, 3)
    # Missing timing cannot become a fabricated smaller total.
    runner_minutes = round(sum(job_minutes), 3) if len(job_minutes) == len(executed_jobs) else None
    gate_elapsed = (minutes(run.get("run_started_at"), gate.get("completed_at"))
                    if gate is not None and gate.get("status") == "completed" else None)
    return {
        "id": run["id"], "head_sha": run.get("head_sha"), "event": run.get("event"),
        "run_attempt": run.get("run_attempt"), "status": run.get("status"),
        "conclusion": run.get("conclusion"), "url": run.get("html_url"),
        # The legacy run-updated span is not the Gate completion time.
        "wall_minutes": minutes(run.get("run_started_at"), run.get("updated_at")),
        "gate_elapsed_minutes": gate_elapsed,
        "runner_minutes_estimate": runner_minutes,
        "timing_complete": gate_elapsed is not None and runner_minutes is not None,
        "job_count": len(jobs), "job_set": sorted(str(j.get("name")) for j in jobs),
        "all_jobs_success": all_success,
        "known_complete_inventory": complete_inventory or archive_inventory,
        "skipped_jobs": skipped,
        "full_success": full_success, "seven_shards_proven": has_shards,
        "gate": gate.get("conclusion") if gate else None,
        "jobs": active, "setup": observed_setup(jobs),
        "draft_u": observed_draft_u(run, jobs),
        "non_success": [{"name": j.get("name"), "result": j.get("conclusion")}
                        for j in jobs if j.get("conclusion") != "success"],
    }


def inventory(root: Path) -> dict:
    # Include the extracted A7 body once, as part of the Runtime workload.
    paths = tuple(root / ".github/workflows" / name for name in (
        "ci-runtime.yml", "ci-webots.yml", "ci-progression-a7-native.yml",
        "ci-progression-a4-core.yml",
    ))
    result: dict[str, dict] = {}
    for path in paths:
        text = path.read_text(encoding="utf-8")
        result[path.name] = {
            "lines": len(text.splitlines()),
            "explicit_docker_pull": text.count("docker pull cyberbotics/webots:R2025a-ubuntu22.04"),
            "apt_get_update": text.count("apt-get update"),
            "runtime_asset_preparation_refs": text.count("prepare_runtime_v2"),
        }
    return result


def discover(runs: list[dict], counts: dict, *, comparable_successes: list[dict] | None = None) -> list[dict]:
    # Only compare job durations within the same selected workload and trigger.
    successes = (comparable_successes if comparable_successes is not None else
                 [r for r in runs if r["full_success"] and r["seven_shards_proven"]])
    proposals = []
    if successes:
        grouped: dict[str, list[float]] = {}
        for run in successes:
            for name, duration in run["jobs"].items():
                grouped.setdefault(name, []).append(duration)
        for name, durations in grouped.items():
            if len(durations) >= 3 and statistics.median(durations) >= 12:
                proposals.append({"kind": "long_job_observation", "candidate": name,
                                  "median_minutes": round(statistics.median(durations), 2),
                                  "sample": len(durations),
                                  "proposal": "Long-running job observed; actual Gate latency impact is unproven."})
        historical = [(name, d) for name, d in grouped.items() if any(tag in name.lower() for tag in HISTORICAL_NAMES)]
        if historical:
            costs = [sum(run["jobs"].get(name, 0) for name, _ in historical) for run in successes]
            proposals.append({"kind": "historical_audit", "jobs": sorted(name for name, _ in historical),
                              "median_runner_minutes": round(statistics.median(costs), 2),
                              "proposal": "Review active product dependencies before considering any retirement; no automatic deletion."})
    # Workflow-text pull sites are inventory, not a measured setup expense.
    # They belong in report["counts"], never in advisory optimization candidates.
    errors = [r for r in runs if r["conclusion"] == "failure"]
    if errors:
        # A recurring failure needs distinct run IDs, not multiple jobs with the
        # same display name inside one run (or a duplicate run record).
        failed_names_by_run: dict[int, set[str]] = {}
        for run in errors:
            if not isinstance(run.get("id"), int):
                continue
            failed_names = {j.get("name") for j in run["non_success"]
                            if j.get("name") not in {None, "CI Gate", "CI Gate (Draft)"}
                            and j.get("result") == "failure"}
            failed_names_by_run.setdefault(run["id"], set()).update(failed_names)
        names = Counter(name for run_names in failed_names_by_run.values()
                        for name in sorted(run_names))
        for name, count in names.most_common(3):
            # A lone failed run is evidence to retain, not a recurring
            # reliability candidate; NO_ACTION must not advertise one.
            if count < 2:
                continue
            proposals.append({"kind": "reliability", "candidate": name, "failed_runs": count,
                              "proposal": "Investigate original failing evidence; do not blindly retry or weaken oracle."})
    return proposals


def build_report(repo: str, runs: list[dict], counts: dict, *, days: int, now: datetime) -> tuple[dict, str]:
    eligible = [r for r in runs if r["full_success"] and r["seven_shards_proven"]]
    # The most recent eligible run defines the comparison cohort. Mixing selected
    # job sets (or event types) confounds runner-minute and duration medians.
    anchor = next((r for r in eligible if r["timing_complete"]), None)
    complete = ([r for r in eligible
                 if r["timing_complete"] and r["event"] == anchor["event"]
                 and r["job_set"] == anchor["job_set"]
                 and r["skipped_jobs"] == anchor["skipped_jobs"]][:12]
                if anchor else [])
    comparable_ids = {r["id"] for r in complete}
    def median(key: str) -> float | None:
        values = [r[key] for r in complete if r[key] is not None]
        return round(statistics.median(values), 2) if values else None
    # Avoid an apparently precise zero when an expected step has no timing.
    # A category not observed in every cohort run has no comparable median.
    setup_medians = {
        kind: (round(statistics.median(r["setup"][kind]["minutes"] for r in complete), 2)
               if complete and all(r["setup"][kind]["steps"] > 0 and
                                   r["setup"][kind]["minutes"] is not None for r in complete)
               else None)
        for kind in SETUP_KINDS
    }
    proposals = discover(runs, counts, comparable_successes=complete)
    # Two distinct compatible samples establish recurrence, not confidence.
    recurring = next((p for p in proposals
                      if p["kind"] == "reliability" and p["failed_runs"] >= 2), None)
    if len({r["id"] for r in complete}) < 2:
        verdict = "INSUFFICIENT_EVIDENCE"
        reason = "Fewer than two distinct comparable successful runs with complete Gate/job timing."
    elif recurring:
        verdict = "EXPERIMENT_CANDIDATE"
        reason = "Repeated failure deserves log-based investigation; no speedup or cause established."
    else:
        verdict = "NO_ACTION"
        reason = ("No targeted investigation justified in this narrow evidence scope; "
                  "long jobs and static setup repetitions are not causal speedups.")
    qualification = {
        "verdict": verdict,
        "evidence": {"run_ids": [r["id"] for r in complete],
                     "reference_run_id": anchor["id"] if anchor else None,
                     "eligible_before_filter": len(eligible),
                     "scope": "same trigger/job names/skips and complete timing; workloads not proven identical"},
        "reason": reason,
        "candidate": ({"kind": "reliability", "job": recurring["candidate"],
                       "failed_runs": recurring["failed_runs"]}
                      if verdict == "EXPERIMENT_CANDIDATE" else None),
    }
    data = {
        "schema": "webeeblocks-ci-optimization-v3", "generated_at": now.isoformat(),
        "repository": repo, "window_days": days, "inspected_runs": len(runs),
        "full_successful_sharded_runs": len(complete),
        "eligible_before_cohort_filter": len(eligible),
        "cohort_reference_run_id": anchor["id"] if anchor else None,
        "cohort_event": anchor["event"] if anchor else None,
        "cohort_job_count": len(anchor["job_set"]) if anchor else None,
        "cohort_skipped_jobs": anchor["skipped_jobs"] if anchor else None,
        "coverage_disclaimer": "Gate/job metadata is NOT proof of test coverage or product correctness.",
        "wall_median_minutes": median("wall_minutes"),
        "gate_median_minutes": median("gate_elapsed_minutes"),
        "runner_median_minutes_estimate": median("runner_minutes_estimate"),
        "observed_setup_median_runner_minutes": setup_medians,
        "counts": counts,
        "candidates": proposals, "qualification": qualification,
        "runs": [{**{k: v for k, v in r.items() if k not in ("jobs", "job_set")},
                  "cohort_comparable": r["id"] in comparable_ids} for r in runs],
    }
    lines = [f"# CI optimization — {repo}", "", f"Generated UTC: {now.isoformat()}",
             f"Window: {days} days; completed canonical CI runs inspected: {len(runs)}.",
             f"Comparable successful same-workload sharded runs: {len(complete)} "
             f"(of {len(eligible)} eligible; same event, exact job set and skips; at most 12).",
             f"Reference run: {anchor['id'] if anchor else 'none'}; "
             f"job count (including skipped): {len(anchor['job_set']) if anchor else 'n/a'}; "
             f"skipped jobs: {', '.join(anchor['skipped_jobs']) or 'none' if anchor else 'n/a'}.", "",
             "**Advisory only.** This report does not change CI Gate, selection, safety oracles or repository contents.",
             "A green Gate and job list cannot alone prove that the selector ran every affected oracle.", "",
             f"Median run-start to actual CI Gate finish (min): **{data['gate_median_minutes']}**; "
             f"median runner minutes (not billing): **{data['runner_median_minutes_estimate']}**.",
             f"Legacy run-start to updated_at span (min): **{data['wall_median_minutes']}** "
             "(not Gate completion; retained for continuity).", "",
             f"Evidence verdict: **{qualification['verdict']}** — {qualification['reason']}",
             f"Investigation candidate: **{qualification['candidate']}**.", "",
             "## Measured repeated preparation (same-workload cohort)", "",
             f"Median observed Webots image pull steps (runner min): "
             f"**{setup_medians['webots_pull']}**.",
             f"Median observed Blockly asset preparation steps (runner min): "
             f"**{setup_medians['blockly_assets']}**.",
             "Only explicitly named steps are measured: not total setup time or billing, "
             "and not proof that caching would reduce elapsed time.",
             "None means insufficient comparable step timing or no matching step; "
             "it never means a free operation.", "",
             "## Observations and investigation signals (no causal savings claimed)", ""]
    if not complete:
        lines.append("Not enough fully successful sharded evidence; no performance claim.")
    if not data["candidates"]:
        lines.append("No candidates meet the current reporting rules.")
    for item in data["candidates"]:
        lines.append(f"- **{item['kind']}** — {item.get('candidate', 'relevant CI area')}: {item['proposal']}")
    # Keep Draft observations separate from Ready cohorts and reliability decisions.
    # No total/median or potential savings from this bounded, mixed-outcome sample.
    lines += ["", "## Draft U step observations (non-decision)", "",
              "Only runs with the actual Draft Gate job are identified here; current PR state is not used.",
              "Seconds measure the named step, including its host tests and preparation, not billing or native flight time.",
              "Cancelled/failed observations are partial work, not completed campaigns or avoidable costs.",
              "A valid skip is zero observed step time; unknown is not zero. Missing Draft Gate identity is not classified.",
              "", "| Run / attempt | HEAD | Select job | Step result | Seconds | Timing limitation |",
              "|---|---|---:|---|---:|---|"]
    for r in runs:
        observation = r.get("draft_u")
        if observation is not None:
            lines.append(f"| [{r['id']}]({r['url']}) / {r['run_attempt']} | "
                         f"`{r['head_sha']}` | {observation['job_id']} | "
                         f"{observation['conclusion']} | {observation['seconds']} | "
                         f"{observation['reason'] or '—'} |")
    lines += ["", "## Provenance (latest inspected runs)", "",
              "| Run | Event | Result | Full evidence | Gate min | Legacy updated span min | Runner min* | Pull steps | Pull runner min* |", "|---|---|---|---|---:|---:|---:|---:|---:|"]
    for r in runs[:25]:
        lines.append(f"| [{r['id']}]({r['url']}) | {r['event']} | {r['conclusion']} | "
                     f"{'yes' if r['id'] in comparable_ids else 'no'} | "
                     f"{r['gate_elapsed_minutes']} | {r['wall_minutes']} | {r['runner_minutes_estimate']} | "
                     f"{r['setup']['webots_pull']['steps']} | "
                     f"{r['setup']['webots_pull']['minutes']} |")
    lines += ["", "*Full evidence in this table means same-workload comparability; "
              "it does not prove selection of every scientifically applicable oracle.",
              "*Sum of job occupied minutes, **not** invoiced GitHub usage.",
              "This is a bounded sample, not an exhaustive history or a causal before/after experiment.",
              "Same event, job names and skips do not prove identical workloads, changed source, cache state or runner conditions.", "",
              "## CI setup inventory", "", "~~~json", json.dumps(counts, indent=2, sort_keys=True), "~~~", ""]
    return data, "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--days", type=int, default=21)
    parser.add_argument("--max-runs", type=int, default=60)
    parser.add_argument("--out-dir", type=Path, default=Path("ci-artifacts/ci-optimization"))
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    if not token or args.repository.count("/") != 1:
        parser.error("GITHUB_TOKEN and a repository in owner/name format are required")
    if not 1 <= args.days <= 90 or not 1 <= args.max_runs <= 100:
        parser.error("bounded ranges: days 1..90 and max-runs 1..100")
    now = datetime.now(timezone.utc)
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    # Treat incomplete API evidence as error rather than silently reporting 0 runs.
    try:
        raw = fetch_runs(api, args.repository, token, days=args.days, limit=args.max_runs, now=now)
        records = [summarize_run(r, fetch_jobs(api, args.repository, r["id"], token)) for r in raw]
        data, report = build_report(args.repository, records, inventory(Path.cwd()), days=args.days, now=now)
    except (HTTPError, URLError, ValueError, KeyError, OSError) as exc:
        print(f"CI optimization: INCOMPLETE INPUT: {exc}", file=sys.stderr)
        return 1
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "report.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (args.out_dir / "report.md").write_text(report, encoding="utf-8")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write(report)
    print(report)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
