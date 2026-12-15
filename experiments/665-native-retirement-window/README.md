# Bounded #665 experiment: distinguish failure from asynchronous group retirement

Base `e16d5ce18bdee7e059003cf57f971a55da854d9d`; canonical #1309 RED HEAD `1db2cafe990868fdd3aee865841225087ed96861`, run 49575762633 (A8/V7). Existing detailed diagnostic run 49595909812 succeeded normally and did not reproduce the historical failure. No retrospective PASS or causal claim for that RED.

## Separate immediately reusable observation

Parent commit `24ebd85002eb46e41be79d77897468d590da5c8b` changes only the diagnostic of the two already-existing escalation branches, retaining both causes if present. No new timeout, process census, signal, decision or workflow. Exact helper blob before 67a574b9fed9d052e43b69012518f5584aa32e0f, after 8b12a76ec3fa42aaa21b3427ebbddb4fd3482394. Exact existing test blob before 9b7958a96020d7be2b7b90339ebc93ad6f830a28, after 57291aeabe784e1de8ee7d76e100d7a121345241. Local execution of exact extracted OwnedNativeGroupRetirementTests: old 8/8 and revised 9/9 (including two timeout subcases); imports refer to the same standard library modules, no full suite claim. In addition, actual separate local process groups produced nominal exit0/kernel-empty, TERM-resistant leader exit-9/empty and diagnosis leader-wait-timeout, early clean leader with resistant descendant exit0/empty and diagnosis residual-group. Neither refusal became success.

## Counterexample to immediate escalation

The current helper checks kernel PGID immediately after the direct launcher exits. An already-dead descendant can still temporarily occupy that group pending adoption/reaping. The current helper then sends SIGKILL and refuses a seal even if the remaining member was already a zombie. The existing independent Supervisor-quit path in run_grand_prix_u_prototype.py already uses bounded PGID observation after normal exit (separate 2 s budget); it is not evidence that the A8 launcher uses that path.

The experimental patch in natural-window.patch is against the **original** base helper, not the diagnostic parent. It allows a zero-exit, nonpremature direct launcher (with no earlier escalation) to use the remaining part of its pre-existing TERM wait budget for natural group retirement. It does not extend the configured TERM timeout or waive kernel ESRCH, later EOF/native-fatal checks or the refusal when SIGKILL is required. The experiment intentionally changes the decision for natural retirement after leader exit; it is NOT promoted. The existing non-direct/group TERM branch is unchanged. No native trace is generated.

### Actual host contrast

Linux, Python 3.12; the test uses real isolated process groups, real TERM/KILL and kernel probes. The local process is subreaper only for its own deliberately orphaned child. A controlled 120 ms delay before reaping an adopted zombie discriminates OS lifetime from group lifetime. A second child exits voluntarily on parent pipe EOF after 120 ms. The recorded acceptance waits for inherited stdout EOF as well. TERM allowance 0.40 s for this test only; existing 5 s containment and polling shape retained.

| case | baseline | remaining-window experiment |
|---|---|---|
| nominal | ACCEPT, leader 0, no KILL, .003 s | ACCEPT, leader 0, no KILL, .003 s |
| adopted zombie (Z before and after adoption) | REFUSE, leader 0, KILL, .154 s | ACCEPT, leader 0, no KILL, .154 s |
| voluntary descendant (live at adoption) | REFUSE, leader 0, KILL, .066 s | ACCEPT, leader 0, no KILL, .166 s |
| persistent descendant | REFUSE, KILL, .066 s | REFUSE, KILL, .450 s |
| TERM-resistant leader | REFUSE, leader -9, KILL, .401 s | REFUSE, leader -9, KILL, .402 s |

All ten groups kernel-empty and stdout EOF at the end; all expected decisions observed. Eight existing extracted group-retirement tests also pass with experimental helper (no full suite). Exact source blob of experimental helper 7d877b7907dfd91c906e20f54cd1799d9b78a7b8; exact probe blob 456ead0914e77d7c753976341af5c30e07c8a915.

Reproduction in a disposable local directory, from a checkout containing this archive:

```sh
archive="$PWD/experiments/665-native-retirement-window"
tmp="$(mktemp -d)"
git show e16d5ce18bdee7e059003cf57f971a55da854d9d:tools/ci/grand_prix_u_log_capture.py > "$tmp/old.py"
(cd "$tmp" && patch -o natural.py old.py < "$archive/natural-window.patch" && cp "$archive/natural_probe.py" . && python3 natural_probe.py)
```

## Decision boundary

A8/V7 had no normal Terminating lines and the exact historical stage remains unobserved. The demonstrated host ambiguity does not establish that its failure was a residual zombie; a stalled launcher, live residuals or Webots internals remain possible. A natural-window policy needs independent review of its changed acceptance semantics, actual native evidence in a justified campaign, residual group identity/reuse and the finite deadline/scheduling boundary. In particular no positive result can be inferred for an unobservable kernel group or from a surviving process. Before promotion, challenge whether a live descendant's natural exit is adequate for each caller, and the longer observation interval's interaction with group ID reuse. The candidate does not hard-real-time certify when disappearance occurred between kernel observations. Reuse the diagnostic commit in the next otherwise justified candidate instead of relaunching the full CI merely for a clean sample; do not activate this experimental policy or infer historical repair without applicable evidence. Preserve #1179, no GO, no release or hardware decision.
