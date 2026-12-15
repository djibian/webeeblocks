# Counterexample: residual child failure after clean launcher exit

Subject: exact original helper 67a574b9fed9d052e43b69012518f5584aa32e0f, exact diagnostic-only helper 8b12a76ec3fa42aaa21b3427ebbddb4fd3482394, experimental natural-window helper 7d877b7907dfd91c906e20f54cd1799d9b78a7b8 (same patch as README). Local Python 3.12.16 on Linux. No Webots process, flight, browser, or decision qualification.

The probe creates a real isolated launcher process group with one descendant. The descendant waits on a pipe closed when the launcher exits on TERM, then waits 0.20 seconds and exits 0, exits 7, or terminates on SIGABRT without emitting a crash message (core dump disabled). A local subreaper records the real residual exit status solely for the experiment. The ordinary NativeLogCapture, group probes, EOF, native-fatal and direct-child/controller-diagnostic predicates are used unchanged. The configured TERM allowance is 0.8 seconds for this local experiment only.

| Helper | Residual planned result | Observed descendant exit | Direct exit | EOF / PGID absent / markers clean | Result |
| --- | --- | ---: | ---: | --- | --- |
| original | exit 0 | -9 | 0 | all true | refused |
| original | exit 7 | -9 | 0 | all true | refused |
| original | SIGABRT | -9 | 0 | all true | refused |
| stage diagnostic | exit 0 | -9 | 0 | all true | refused |
| stage diagnostic | exit 7 | -9 | 0 | all true | refused |
| stage diagnostic | SIGABRT | -9 | 0 | all true | refused |
| natural window | exit 0 | 0 | 0 | all true | accepted |
| natural window | exit 7 | 7 | 0 | all true | accepted |
| natural window | SIGABRT | -6 | 0 | all true | accepted |

All 9 groups were absent and their captured stdout fully closed. Original/diagnostic refused in 0.057–0.066 seconds, natural accepted in 0.216–0.217 seconds. These timings are test observations, not real Webots timing. Signal statuses of the original/diagnostic arms reflect their *requested SIGKILL*, not the planned exit.

**Limit:** the proposed remaining-window policy also accepts a genuinely live residual descendant that silently fails after the direct launcher exits. EOF, PGID absence, clean log, and direct launcher exit0 are insufficient to distinguish its result. The test does not prove that the real Webots process hierarchy can produce this exact silent outcome, nor that the shipped product has a crash. It refutes unconditional promotion of live-residual acceptance until caller-specific status/ownership guarantees are established. A zombie-only policy is not automatically established by this test; the process may already have failed before becoming a zombie, and snapshot races and reaping must be addressed. Do not weaken the existing refusal, extend native deadlines, or claim a root cause for A8/V7. The stage-only diagnostic is unchanged and remains appropriate for the next justified qualification.

Reproduction from a checkout containing this archive (disposable local Linux environment):
```sh
archive="$PWD/experiments/665-native-retirement-window"
tmp="$(mktemp -d)"
git show e16d5ce18bdee7e059003cf57f971a55da854d9d:tools/ci/grand_prix_u_log_capture.py > "$tmp/old.py"
git show 24ebd85002eb46e41be79d77897468d590da5c8b:tools/ci/grand_prix_u_log_capture.py > "$tmp/diagnostic.py"
(cd "$tmp" && patch -o natural.py old.py < "$archive/natural-window.patch" && cp "$archive/silent_residual.py" . && python3 silent_residual.py)
```
