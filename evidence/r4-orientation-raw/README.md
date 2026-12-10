# Historical raw orientation witness — exact native comparison

The original Actions ZIPs are preserved byte for byte. They retain the raw
legacy-classroom A3 evidence as well as the other witnesses emitted by shard 1.

| Source HEAD | Run and artifact | Verdict | Bytes | SHA-256 |
| --- | --- | --- | ---: | --- |
| `2016c8f3873c279d0aa87494eb1d3a161e6a0db3` | [48483822987 / 16372890858](https://github.com/djibian/webeeblocks/actions/runs/48483822987/artifacts/16372890858) | FAIL, browser timeout on request 5 TURN, after four responses. Pupil witness was not run. | 267718 | `82b073e949f45c3a1f3431598c96fedcc8954ce57f5bc61c3a062001e1998a96` |
| `503eadd9be85912921be5d6c2369e09df80dd5bd` | [48422508553 / 16342694188](https://github.com/djibian/webeeblocks/actions/runs/48422508553/artifacts/16342694188) | PASS, legacy raw and pupil witnesses | 271137 | `3adc6242d27d148b53a2fac0af1342df895145071b31964f49c18245947cc901` |

Reproduction uses the source revision, `ci-runtime.yml` progression shard 1,
its exact browser inputs, and `tools/ci/run_classroom_neutral_start.py`.
The historical FAIL remains a FAIL. The evidence does not establish a cause or
a verdict for modern Grand Prix A3. The [contrast in #1176](https://github.com/djibian/webeeblocks/issues/1176#issuecomment-7577230469)
records what could and could not be separated.
