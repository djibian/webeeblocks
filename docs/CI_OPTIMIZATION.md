# CI optimization — ARCHIVE_ONLY (R5, 2026-12-11)

The separate weekly/manual, read-only advisory is retired under #1217 after
#1252. It was never a required CI Gate or qualification authority. Its
analyzer recognizes only seven successful native progression shards and
three exact 54-name inventories (including the old PR skip profile);
current qualification retains [0,1,6], with different underlying workloads.
Same job names/skips alone cannot establish equal workloads even before and
after #1252. Do not mix seven-, four- and three-shard cohorts, or distinct
workloads within one topology. Do not reinterpret any historical result as
a current product, native, physical or CI performance PASS.

## Evidence and retained method

- Exact pre-retirement source, tests, workflow and full measurement protocol:
  [main 95dd1054](https://github.com/djibian/webeeblocks/tree/95dd105438b5cf8f4c6a4eff4c69ded38e3a5a5d),
  [former instructions](https://github.com/djibian/webeeblocks/blob/95dd105438b5cf8f4c6a4eff4c69ded38e3a5a5d/docs/CI_OPTIMIZATION.md).
  #676 and its cohort refutation, #939 timing/recurrence refutations, #1181
  explicit skip-set cohort repair, and #1187 separate Draft U observations
  remain applicable to interpretation of their historical reports.
- Last successful scheduled report [45203652607](https://github.com/djibian/webeeblocks/actions/runs/45203652607),
  exact source fdb4a37b2a4b5163268b35cd7bc5e72376181921, job 137793427242,
  [original ZIP 14832353505](https://github.com/djibian/webeeblocks/blob/94b2196495888bad3fd7d7f469ce7295a78c9d8a/archives/14832353505.zip),
  8102 bytes, SHA256 14249bb62330f91723f1dda6b06aeb7b06780ba04635a4362ef8ed217e74444c,
  Git blob 5b18fcae299b43f62213e6126a40934317fd9314; both entries CRC valid.
  Schema v2: 60 inspected runs, ten eligible before cohort filter, only one
  comparable schedule run (45179691686, 51 jobs); INSUFFICIENT_EVIDENCE,
  no investigation candidate. Historical timing observations are not a baseline
  for the present workload.
- Last two weekly executions [46458061296](https://github.com/djibian/webeeblocks/actions/runs/46458061296)
  and [47863232514](https://github.com/djibian/webeeblocks/actions/runs/47863232514)
  passed respectively 23 and 38 analyzer unit tests, then failed on
  INCOMPLETE INPUT: HTTP Error 502: Bad Gateway; no report artifact produced.
  This is a scoped metadata acquisition failure, not a native qualification
  failure. No blind rerun and no claim that network repair is impossible.

No retained product requirement needs this continuous sampler; #1217
rationalisation used exact on-demand primary evidence instead. Retain the
historical [preparation audit](CI_HISTORICAL_PREPARATION_AUDIT.md) and actual
canonical CI metadata/artifacts. When a concrete optimization hypothesis has
decision value, use direct GitHub run/job/step evidence on exact subjects,
with complete provenance, matched event, workload, selected jobs/skips,
native completeness and environment; distinguish true Gate finish,
occupied runner minutes (not billing), incomplete timings and Draft observations.
Never infer causal savings, correct selection or scientific coverage from
metadata alone. V5 CI Gate, selector, all native and physical obligations,
failure visibility and independent review remain unchanged.
