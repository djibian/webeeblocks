# Clean-checkout + rendered strict WWI: archived experiment B

Subject c80ede04b23c44c7c0b3e0a71e27c9f9c1f44d53 (parent 50660481a511af860ced7c9e8cefa3e0f207455d), temporary push workflow from the subject. [Run 50674457641](https://github.com/djibian/webeeblocks/actions/runs/50674457641), attempt 1, job 156365711070, success (non-decision). The temporary workflow is retained in history only. No CI Gate, no product qualification transfer.

## Original ZIPs

| Artifact | Run | SHA-256 | Bytes | CRC |
| --- | --- | --- | ---: | --- |
| [17140743333](https://github.com/djibian/webeeblocks/actions/runs/50106284560/artifacts/17140743333) | 50106284560 | 524e09df733aec16a3e6ac8c00bb3a7d9fa796dea89b26d776b3560d307f6e31 | 4315 | 5/5 |
| [17384925806](https://github.com/djibian/webeeblocks/actions/runs/50671720469/artifacts/17384925806) | 50671720469 | a970e6392f510702b891ccf0baf0668b0247866f7dbff864020d327c4f06741a | 4321 | 5/5 |
| [17386066205](https://github.com/djibian/webeeblocks/actions/runs/50674457641/artifacts/17386066205) | 50674457641 | 0926cab07ab2a37adb8cd8ec576f4f153d187a69fceed9523b29124e0cbc218d | 13917 | 12/12 |

Each stored ZIP is byte-exact to the artifact digest. Both historical clean-checkout ZIPs end during admitted motion, exit 124, after valid PRE_READY_GUARD_OK. B acquires seven-record prefix in 13.681620968s (35s externally measured horizon); prefix hash and exact prefix relation to final journal independently validated. Full 165 contiguous events through DONE, launcher exit 0, stdout EOF true, kernel group empty, retirement total 220.838209042s (80s approximate margin to the 300s horizon), without modifying other product source.

Comparison with original canonical no-rendering artifact [17385220386](https://github.com/djibian/webeeblocks/actions/runs/50671720469/artifacts/17385220386), SHA-256 da1c1fafc4269d1ebd4daf53ae7351c43a254d1f0d589dcd981976c971feebbb, 1461301 bytes, CRC 46/46 verified independently, external reference not copied here. Same exact product content.

| Metric | B rendered | #1314 no rendering |
| --- | ---: | ---: |
| elapsed from HARNESS_START to READY | 31.537s | 12.169s |
| elapsed from HARNESS_START to DONE | 207.590s | 100.564s |
| strict retirement elapsed | 220.838s | 109.491s |
| WWI MOVE34 response | 7.015s | 3.999s |
| WWI TAKEOFF32 response | 17.419s | 9.477s |
| Native execution step (Actions timestamps) | 262s | 133s |

The separate historical clean-checkout opening step cost 80s in the #1314 run. Comparing 262s against 133+80s suggests no material net savings at this observation even before assuming placement in job graph; runners differ, not a population estimate or billing calculation. The longer rendered trace consumes extra headroom and reintroduces the #1065 contention pathway. This supports retaining separate WWI no-rendering, with scoped strict clean-checkout alternative A rather than B. B shows feasible conjunction, not stability or resolution of older refutations. See #665 and #1266 (bounded evidence, not transferred PASS).
