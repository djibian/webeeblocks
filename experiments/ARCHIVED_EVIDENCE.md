# Archived native captures — RESET / LAND

The five compressed captures below are historical observations, not current
product or automated CI inputs. They are retained byte-for-byte in the
[exact ancestor commit `9053d003d7eb41ef4c26993b6fa4b7f9a649a017`](https://github.com/djibian/webeeblocks/tree/9053d003d7eb41ef4c26993b6fa4b7f9a649a017/experiments),
tree `cf1193a5f9da73cc02f913f2c96fd40f9d30c3fb`. That commit is an ancestor of the removal candidate
and remains reachable from main after integration. No Git history rewrite,
new branch for retention, LFS, release, or expiring Actions artifact is needed.

This index is a location change only. It does not change the acquisition SHA,
native run identity, evidence scope, measurements, or any refutation. In
particular, #637's historical RESET_TIMEOUT is not explained by the successful
finite RESET captures. The LAND archive is supplementary and does not contain
the original full s3 native trace; its original Actions ZIP and its limitations
remain as documented in the LAND dossier. This change does not assert that the
original Actions ZIP is independently preserved here.

| Original repository path (at ancestor above) | Bytes | Git blob | SHA-256 |
| --- | ---: | --- | --- |
| [`experiments/runtime-reset-phase/evidence/baseline.tar.gz`](https://github.com/djibian/webeeblocks/blob/9053d003d7eb41ef4c26993b6fa4b7f9a649a017/experiments/runtime-reset-phase/evidence/baseline.tar.gz) | 8740738 | `55351a15f155ce31b035c7effb5c097e52098803` | `f2fa93dfb2054dd628c97979a4860d12a8640001d59727570c4ae0d89e3f16fa` |
| [`experiments/runtime-reset-phase/evidence/after-impact.tar.gz`](https://github.com/djibian/webeeblocks/blob/9053d003d7eb41ef4c26993b6fa4b7f9a649a017/experiments/runtime-reset-phase/evidence/after-impact.tar.gz) | 7747577 | `2ef375a9c36a174d70213536b46cf37a8f8fd535` | `c3a9e5fb0fee14339b821f3bfca18917bab99cb60cea70f8f217525e48b37759` |
| [`experiments/runtime-reset-contact/evidence/baseline.tar.gz`](https://github.com/djibian/webeeblocks/blob/9053d003d7eb41ef4c26993b6fa4b7f9a649a017/experiments/runtime-reset-contact/evidence/baseline.tar.gz) | 5651857 | `a42849a35848bc96dfaef9e3bbaad67b7c792109` | `956e72ab9a9efe20626f9e3454e7d209ff272bfd70366deb77a9463c9f8b157c` |
| [`experiments/runtime-reset-contact/evidence/sweep.tar.gz`](https://github.com/djibian/webeeblocks/blob/9053d003d7eb41ef4c26993b6fa4b7f9a649a017/experiments/runtime-reset-contact/evidence/sweep.tar.gz) | 157627 | `3043031025cd18f16ad6f3e801fdcd2d782b847e` | `46ab709e039d32389a9268b3dd23bf5e01c311b1f166f9c51c8b0750f98ca91d` |
| [`experiments/land-touchdown-637/evidence/captures.tar.gz`](https://github.com/djibian/webeeblocks/blob/9053d003d7eb41ef4c26993b6fa4b7f9a649a017/experiments/land-touchdown-637/evidence/captures.tar.gz) | 698017 | `839e0ac51f0b0a24f0a5025fc82bd9cad1a7add8` | `059db3ecb3a6c86ce97ec48b8ab656d32d59bde29a428461676f70d9aa823218` |

Total removed compressed payload: **22,995,816 bytes** (21.93 MiB).
All five files were retrieved via the GitHub file API at the pinned commit,
base64-decoded, and SHA-256 recalculated against the existing RESULTS.json /
LAND README digests before this candidate was constructed. This is byte
verification, not a new native acquisition or internal trace reanalysis.

## Retrieve and reanalyze

In a clone of this repository, create an isolated detached checkout at the
archive commit. If the commit is absent in a shallow clone, fetch that exact
commit first (the full history remains available). Use a new destination path.

```sh
(
set -eu
archive_sha=9053d003d7eb41ef4c26993b6fa4b7f9a649a017
git cat-file -e "$archive_sha^{commit}" || git fetch --depth=1 origin "$archive_sha"
git worktree add --detach ../webeeblocks-native-evidence "$archive_sha"
cd ../webeeblocks-native-evidence
test "$(git rev-parse HEAD)" = "$archive_sha"
sha256sum -c <<'SHA256'
f2fa93dfb2054dd628c97979a4860d12a8640001d59727570c4ae0d89e3f16fa  experiments/runtime-reset-phase/evidence/baseline.tar.gz
c3a9e5fb0fee14339b821f3bfca18917bab99cb60cea70f8f217525e48b37759  experiments/runtime-reset-phase/evidence/after-impact.tar.gz
956e72ab9a9efe20626f9e3454e7d209ff272bfd70366deb77a9463c9f8b157c  experiments/runtime-reset-contact/evidence/baseline.tar.gz
46ab709e039d32389a9268b3dd23bf5e01c311b1f166f9c51c8b0750f98ca91d  experiments/runtime-reset-contact/evidence/sweep.tar.gz
059db3ecb3a6c86ce97ec48b8ab656d32d59bde29a428461676f70d9aa823218  experiments/land-touchdown-637/evidence/captures.tar.gz
SHA256
python3 experiments/runtime-reset-phase/verify.py
)
```

The last command runs the original offline verifier, including archive and
internal manifest digests, source instrumentation comparison, predicate
recalculation and RESET evidence assertions. Use the original checkout for
historical reanalysis and the current checkout for new experiments; new
captures are distinct evidence. For the contact and LAND analyses, follow
their retained README procedures and original manifests and inputs. A failure
to fetch the exact commit, verify a digest or obtain an original input is a
failure to recover that evidence, not permission to substitute a new capture.

For retrieval without Git, each pinned file link above is also accessible
through GitHub (subject to repository permissions); download raw bytes and
verify the listed SHA-256. A shallow clone or a source ZIP by itself is not a
complete archive of all history. Do not copy raw data back into main just to
run historical analysis.

## What remains current

- [RESET phase](runtime-reset-phase/README.md): all acquisition/analyzer/
  verifier scripts, results, original provenance and interpretation. The
  offline verifier is a historical consumer of the two removed archives;
  its original invocation is preserved in the detached checkout.
  Current CI imports instrument.py, analyze.py and optionally defer.py;
  those are not moved.
- [RESET contact](runtime-reset-contact/README.md): all scripts, cases, tests,
  results and VALIDATION.json; new acquisition uses a fresh output directory.
- [LAND touchdown](land-touchdown-637/README.md): all scripts, results and
  original limitations; the mandatory native regression generates new evidence.
- Physical raw evidence, including #180/#236/#251/#561, is not in this tranche:
  current analysis and qualification consume some of those files. Student
  .wbb, Blockly/Boost, Windows packaging, workflows, selector and checkpoints
  are unchanged. No qualification is retired.

See [architectural audit #1176](https://github.com/djibian/webeeblocks/issues/1176).

## Archived physical observations — #180 / #236 / #251

A separate tranche archives 90 non-fixture raw files (4,655,636 bytes) from
these three imported checkpoints at their exact main ancestor
[`cc7960c205f56460b6e1388a0c5f7a4c22985b50`](https://github.com/djibian/webeeblocks/tree/cc7960c205f56460b6e1388a0c5f7a4c22985b50/experiments/crazyflie-ukf-surface-range/evidence), tree
`16a9f544eaa774f94ad523312390f3641b102b45`. The [physical evidence index](crazyflie-ukf-surface-range/evidence/README.md)
records all four retained CI fixtures and the detached-worktree recovery
procedure. The original source manifests, source metadata, audit script and
derived inventory remain; verify the complete original input set in that
ancestor. All 94 raw files were retrieved and matched both historical digests
and the ancestor's Git blobs and sizes. #561 remains fully in the current tree
because the world-Z canonical CI replay consumes its raw data and manifest.
No physical verdict, exclusion, acquisition SHA, oracle, stimulus or flight
authority changes. #70 remains suspended.
