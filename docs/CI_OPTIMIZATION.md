# CI optimization: independent advisory loop

The weekly **CI Optimization (advisory)** workflow runs on Mondays at 04:37 UTC,
with an optional manual `workflow_dispatch`. It reads GitHub Actions metadata
using the job's **read-only** `actions:read` and `contents:read` token. It emits
an Actions step summary and `report.json` / `report.md` artifact retained for
90 days. It does **not** create commits, issues or PRs and cannot approve or
merge changes. The workflow has no `push` or `pull_request` trigger and is **not**
a required `CI Gate` check.

The analyzer uses a bounded 21-day sample (max 60 completed canonical `ci.yml`
runs, paginated GitHub job reads). It only compares runs with the **complete
known 54-job inventory of distinct job display names**, the actual `CI Gate`
successful, all seven native progression shards successful, and all applicable
jobs completed successfully. The inventory is bound to the canonical workflow
topology at `f8fe61f5` and cross-checked against complete job lists from
runs [47444356950](https://github.com/djibian/webeeblocks/actions/runs/47444356950),
[47499884567](https://github.com/djibian/webeeblocks/actions/runs/47499884567) and
[47517998213](https://github.com/djibian/webeeblocks/actions/runs/47517998213).
The shared A7 reusable body has a second exact 54-name profile, replacing
`Runtime suite / progression-mini-gp-native` with
`Runtime suite / progression-mini-gp-native / native` only. Both profiles remain
separate cohorts; the shared name follows the caller/child naming convention
already used by the late native campaigns. Its observed Actions name must be
confirmed in exact Ready CI before integration. The static setup inventory
includes the shared body once, as part of Runtime.
The A4 shared qualification adds a third exact 54-name profile, replacing
`Runtime suite / runtime-v2-core` with
`Runtime suite / runtime-v2-core / runtime-v2-core` in the A7 shared profile.
The inner job id remains `runtime-v2-core`; actual Ready metadata and the
existing sharding identity assertion must confirm this topology. The static
inventory counts the shared workflow once, including diagnostic-only source
steps; static line and setup-site counts are not measured execution costs.
Unknown, amputated, extra or duplicate-name inventories are excluded even
when two runs have identical names and a green Gate. New topology versions
need an explicitly established profile; older unknown inventories remain
visible as observations, not qualified timings. After [#1178](https://github.com/djibian/webeeblocks/pull/1178),
the advisory analyzer also recognizes the exact PR-only workload with
`encoders-historical`, `gyro-gps-historical` and `light-sensor-historical`
explicitly skipped, all other jobs successful and every one of the 54 entries
present. Non-PR runs require all 54 successful. A missing skipped entry cannot
be treated as an older all-success run. This is a measurement profile, not a
gate or proof of complete coverage. For **quantitative comparisons only**, the newest
eligible run anchors a cohort with the **same event type, exact job names and
exact skipped-job set**: runs with extra or missing jobs or different skips cannot be pooled
into runner-minute or duration medians, even if all their own jobs passed. The
report records this cohort's reference run, event, job count, and how many runs
were eligible before filtering. Results report **actual CI Gate finish latency**
(run_started_at to completed canonical Gate job), the retained **legacy
updated_at span** (not Gate latency), and the **sum of occupied job minutes**; they are *not* GitHub billing and do not show
that all affected oracles were selected correctly. Older unsharded runs,
partial runs, unexpected skips and differing job/skip-set runs are listed separately but **not
pooled** into optimized medians. Expected skipped jobs occupy no runner minutes;
actual executed jobs with missing timing remain unknown. Each observation includes its run id / SHA and reports its exact
conclusion. Failed or canceled runs never become PASS, nor trigger blind reruns.

The report identifies (1) recurring >12-minute jobs as **long-job observations**
without a proven critical-path effect; (2) the measured cost of jobs with
historical labels for **manual active-dependency review**; (3) repeated Docker
image pull *sites* (inventory-only, never optimization candidates) without proven savings; and (4) failures to investigate
*causally*. A candidate is a **hypothesis, not permission to skip a check**. Historic Blockly and native scenarios may
still protect supported runtime behavior: naming or low cost cannot establish
that they are obsolete. Full-product semantic coverage cannot be inferred from
job counts or GitHub's `success` alone (as proved by the CI selector finding
behind #669 and #672).

## Draft U observations (non-decision)

The same bounded sample also reports the named **Falsify simulation-only
Grand Prix Draft prototype** step in the canonical Select suites job. The
historical Draft marker is the actual `CI Gate (Draft)` job, not the current
PR state. Unique Select/Gate identities must match the run id, attempt and
exact HEAD. Missing or duplicate steps, ambiguous identity, unsettled steps
and invalid timing are unknown, not zero. A completed skipped step records
zero observed time only with both timestamps absent or with equal instants
within the job bounds. Every dated step requires four valid timezone-aware
job/step timestamps in chronological order. Ready and non-PR runs are not
classified as Draft U.
Runs lacking the historical Draft marker remain unclassified.

The JSON per-run `draft_u` observation and the separate Markdown table
preserve the step conclusion, seconds, job id and any timing limitation.
A cancelled or failed step records only elapsed work, not a complete campaign.
The seconds include host tests/preparation, not just native execution, and
are not billing. No aggregate speedup, saved time or dependency closure is
inferred; changed paths must be reconstructed independently for the exact
historical candidate. These observations do not enter Ready timing cohorts,
reliability proposals or qualification decisions. No execution, trigger or
authority is changed.

## Evidence guardrails (V3)

The advisory report adds a four-field `qualification`: `verdict`, `evidence`,
`reason`, and `candidate`. `INSUFFICIENT_EVIDENCE` denotes fewer than two
distinct, complete same-trigger/job/skip-set successful campaigns with valid Gate
and job timing. Two observations are a logical minimum for repetition, not a
statistical confidence or profitability threshold. `NO_ACTION` means that no
targeted investigation is justified **within the measured, narrow scope**,
not that no optimization exists. `EXPERIMENT_CANDIDATE` is currently reserved
for recurring failures in the same non-Gate job in at least two failed runs:
it proposes log-based investigation, not an automated A/B test or a causal
performance claim. Failed/cancelled runs remain visible outside the cohort.

Missing, malformed or reversed timing is unknown, never zero. The existing
`wall_minutes` / `wall_median_minutes` remain explicitly labelled legacy
`updated_at` spans; new `gate_elapsed_minutes` / `gate_median_minutes`
measure the real canonical Gate finish. Identical job names do not prove
identical underlying workloads, selected oracles, or causal improvement.

## Converting a suggestion into a code change

1. Establish exact `main`, current `AGENTS.md`, vision, roadmap, and affected
   native/provenance contracts. Show the existing scenario/negative/oracle list.
2. Record a reproducible baseline and suspected cause. Avoid artificial timeouts,
   warm-run-only comparisons, and self-assigned GO.
3. Propose a small independent **Draft** PR with an explicit old/new proof map,
   pinned environment identities and adverse tests for any CI selection change.
4. Keep every negative case, evidence artifact and authoritative outcome. New
   partitions must fail closed if any shard or manifest is absent or truncated.
5. Ready HEAD exact: full canonical CI, successful real `CI Gate`, **independent
   V5 GO** covering #637/#665 interactions, conditional squash merge only when
   all requirements pass. No automatic merge or alteration of scientific gates.
6. Compare several successful full-suite runs and runner-minute distributions
   with corresponding native completeness; record regressions or unresolved
   variability, preserving provenance in the PR.

Local deterministic tests: `python3 -m unittest discover -s tools/ci -p test_ci_optimization_report.py`.
To run the report in a checkout with a **read-only token**:
`GITHUB_TOKEN=... python3 tools/ci/ci_optimization_report.py --repository djibian/webeeblocks`.
