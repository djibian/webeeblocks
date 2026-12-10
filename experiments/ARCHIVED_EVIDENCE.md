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

- RESET phase/contact acquisition and analysis are now historical; see the
  exact replay source index below. Current sequence CI still imports
  `runtime-reset-phase/instrument.py` for read-only native step timing.
  That shared source is unchanged.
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

## Archived autonomous host replay and RESET diagnostic front ends — #1196 / #637

The active autonomous-maze obligation was disposed of by #1219; #637's
RESET_TIMEOUT and #665/#1065 remain separate unresolved findings. This tranche
archives the **replay implementation**, not the underlying RESET/contact
obligation or a claimed fix. The memory-overwrite native retirement guard,
sequence/precision contact and fresh RESET, canopy contact and reflight, modern
A7/A8 and Reset Replay remain active. The actual native evaluator, legacy scene,
shared Blockly profiles and the physical binary lock are intentionally unchanged.

Complete last current replay source (including the old two-mode retirement
host and tests, all 14 cases, acquisition/analysis scripts, results and README):
[d60438e004835be5d44f988ac02e19f15485cd46](https://github.com/djibian/webeeblocks/tree/d60438e004835be5d44f988ac02e19f15485cd46).
This is an exact main ancestor; original observations retain their own source
and image identity. To reproduce the historical host procedure, make a detached
worktree at this commit and follow its original README / run instructions.
Use the earlier archive checkout above for original offline trace verification,
and the durable [native-refutations tag](https://github.com/djibian/webeeblocks/tree/archive/native-refutations-2026-12-07)
and [grouped native evidence tag](https://github.com/djibian/webeeblocks/tree/archive/r4-native-evidence-2026-12-08)
for the original ZIPs. Do not rerun an experiment without a new applicable
refutation or a concrete decision need; neither replay nor a successful run
transfers PASS to a later subject. No new acquisition is claimed.

Archived path inventory at the replay source:

| Path | Git blob |
| --- | --- |
| `experiments/runtime-reset-contact/RESULTS.json` | `5362b2d9a2a81ca98b3efaa95317405e266e320f` |
| `experiments/runtime-reset-contact/VALIDATION.json` | `d9860ee47b4b901b245b43d1414bdd0a107a5499` |
| `experiments/runtime-reset-contact/cases.json` | `95d54fac243436cda2f31fa7e090097d3e14182d` |
| `experiments/runtime-reset-contact/contact_observer.py` | `bec40aacaa147a542886cf72339cb7163c6c8eaa` |
| `experiments/runtime-reset-contact/probe.js` | `f8200e13c48b27bba8d6ea4461d6f6ed94a26298` |
| `experiments/runtime-reset-contact/run.py` | `cff6c06a2ebef1d88c4a1b67ca7f6c1f90726b2b` |
| `experiments/runtime-reset-contact/test_evidence.py` | `55895be2a268b0eb98834be8432cfb4812aae012` |
| `experiments/runtime-reset-phase/BROWSER_EXPERIMENT.md` | `452b9ce0435098a4e27f3583b8671f4d271c6304` |
| `experiments/runtime-reset-phase/BROWSER_RESULTS.json` | `4209e2d7428d75537ed23fc930cb7109324a371c` |
| `experiments/runtime-reset-phase/RESULTS.json` | `df6463b3adef0fab9e1d3b85560bbe0dbc6877f3` |
| `experiments/runtime-reset-phase/after-impact.cjs` | `8a203cbf732f3c35bf8b0a5838780b1db5c6a872` |
| `experiments/runtime-reset-phase/analyze.py` | `cb7132ea17eefa4d3f53443bcb999cc433de4d97` |
| `experiments/runtime-reset-phase/campaign.py` | `a608e3cca736848e2cc3e0ff0caad8ec83ac058c` |
| `experiments/runtime-reset-phase/defer.py` | `fc66f9ece921249383a97a32a3d95a599359c7cc` |
| `experiments/runtime-reset-phase/run.py` | `15374337de1f454dbb53e4903b321232206e5f19` |
| `experiments/runtime-reset-phase/test_analysis.py` | `0b3a41a934a26a00ace798ea600cedbc42b9d4c5` |
| `experiments/runtime-reset-phase/test_defer.py` | `84438a8f6dd3ca9f6c21a29ec6536e3c54e3b9c5` |
| `experiments/runtime-reset-phase/verify.py` | `cb83e93fb851928f96674881fdd3f54497b3c8ec` |
| `plugins/robot_windows/autonomous_probe/autonomous_probe.html` | `70014d1c22bcb3dd25b97bfc3e3ecfab888ff90f` |
| `plugins/robot_windows/autonomous_probe/autonomous_probe.js` | `14c9c443d265e8c0eef8ad05e4474f15573ee663` |
| `tools/ci/autonomous_incident_evidence.py` | `20f4ee8d31ab4897c83f53ea92a9351d56046c67` |
| `tools/ci/fixtures/autonomous_reset_observer.py` | `b8255ac4a50bf2d758968c2fac1170ff0363c9ba` |
| `tools/ci/reset_native_summary.py` | `e7be75aba00c88cab8b17f3ff96d163ee0e45eb6` |
| `tools/ci/reset_post_teleport.py` | `4a331a7766e6f9122c1f42e60e45ab5b3f4d6183` |
| `tools/ci/run_progression_autonomous_mission.py` | `81da479b7a48d28153cab4e62bc0e9df26df6c03` |
| `tools/ci/test_progression_autonomous_contract.js` | `a27404d85b49aa3e3cfc2c02af5fd55951222b9a` |
| `tools/ci/test_reset_native_summary.py` | `d72b1025221e738d276a798045e5ff84114250dd` |
| `tools/ci/test_reset_post_teleport.py` | `420815f6af37340138c60b08876b9f3c2d71b17f` |
| `tools/ci/test_runtime_v2_autonomous_observer.py` | `45c7332e1fd1f969ffc11fcc56e3bb02bb37101c` |


## Archived preassembled orientation startup — #990

The preassembled CI-only world of #990 is ARCHIVE_ONLY: the retained
orientation scene is imported by the actual classroom selector. The original
bounded obligation was both native processes reaching READY, without a
student command, SCENE ACK, flight, or packaged Windows claim.
[Original GO 6855597800](https://github.com/djibian/webeeblocks/issues/990#issuecomment-6855597800),
canonical run [43437692319](https://github.com/djibian/webeeblocks/actions/runs/43437692319),
artifact 14046020187. The old observation remains limited to its exact subject.

On current exact-subject CI the required shard 0 runs the real
`run_classroom_altitude_scene_ack.py`: native school READY, correlated
SCENE ACKs, two native orientation READY markers, restoration/reimport and
fail-closed errors; shard 1 runs the actual pupil Blockly roundtrip,
preflight/interpreter and independent C three-checkpoint LAND outcome.
Each shard independently builds the school controller from the original
sources and imports the same versioned orientation-v1.wbo; no preloaded
orientation group or cross-shard binary reuse is involved. The Windows builder packages the
scene asset, not the preassembled smoke world. The native C oracle, real
scene identity/geometry tests, distinct negative cases, altitude startup
and physical qualification package smoke remain active. No equivalence
with #450's exact packaged world is claimed.

Complete original startup procedure is recoverable on a detached worktree
at [93912a413f728f13e9bc1a6aaf808a0d548851c7](https://github.com/djibian/webeeblocks/tree/93912a413f728f13e9bc1a6aaf808a0d548851c7):
`tools/ci/prepare_classroom_orientation_smoke.py` blob
`1e481103e0b263d5331263cf1533d4a541f42dea`,
`tools/ci/test_classroom_orientation_smoke_world.py` blob
`251972a4f16bdc25149410fc0753e0e909b7fb5f`,
and the original `tools/ci/run_progression_sequence_mission.py` blob
`a6f6deaf0b9444ec567a61f51d5db16ba0bb9a19`.
Its temporary world and cleanup rules belong to that replay only.
Historical artifacts remain at their original references; no new
download or byte verification of the old ZIP is claimed.


## Archived three-beacon repeat campaign — #516

The old 32-ms three-beacon delivery world is not Grand Prix A3 (three
directed H on 2.50-m sides, 8 ms). The owner decision
[#587, 2026-11-19](https://github.com/djibian/webeeblocks/issues/587#issuecomment-7016042309)
supersedes the old pedagogical scenario. The dedicated repeat campaign is
ARCHIVE_ONLY, not a PASS transferred to the modern mission.

Applicable guarantees remain active, not merely assumed from a green gate:
- Actual A3 saved Blockly 13.2.1 repeat(3) project through AST/preflight/
  interpreter, real R2025a route evaluator, positive native LAND, wrong
  turn/course-boundary, STOP and fresh RESET. The observer takes native
  pose/velocity/contact, time and attempt-bound completion, not pupil AST.
  Its directed cursor and terminal dwell require every H and the last leg
  before achievement, regardless of syntax. The required geometry job
  executes the pure gate/coupled course adversaries via
  `CompleteCourseFootprintTests`, and the pure attempt/terminal dwell tests
  (incomplete H, reversed or unarmed crossing, wrong pad/contact). These
  are host proofs, not new native A3 negatives.
- Real A4 legacy alternative/bypass/collision and reactive unrolled/bypass/
  no-collision FAILURE refusal remain; native C++ broker tests exercise
  exact-attempt/exact-oracle FAILURE without COMPLETE, including the repeat
  oracle, and actual UI recovery tests keep missing/mismatch/stale/nonnegative
  evidence fail-closed. Shared native freshness, #637 shell, browser collision
  RESET and Reset Replay remain required; no intermittent cause is declared
  repaired. #157 exact .wbb, native runtime and lock are unchanged.

The old positive unrolled trace and isolated skipped/order/wrong-distance/
collision trajectories remain valid **only for that historical mission**.
In particular [NO_GO 5793360138](https://github.com/djibian/webeeblocks/pull/516#issuecomment-5793360138)
and [repair 5793498627](https://github.com/djibian/webeeblocks/pull/516#issuecomment-5793498627)
show why a distance error must actually miss the historical inspection zones.
The retained modern proof does not claim that those same paths were rerun.
Exact historical CI [48600069128](https://github.com/djibian/webeeblocks/actions/runs/48600069128),
job 149343948260: PASS all six cases/scoping/RESET, exit 0 in 337.71 s.
Artifact 16431951016, SHA256
d8a6356b7c1274f947ba2c3c6c6d11cb750536643a69696fc0516e1c2a9e5a2e
(metadata, retention-bound; ZIP not opened). Original sources, negatives and
procedure recoverable at exact ancestor
[aff3eec25373b00047eb13163a88857040ae1dd5](https://github.com/djibian/webeeblocks/tree/aff3eec25373b00047eb13163a88857040ae1dd5):
`tools/ci/run_progression_repeat_mission.py` blob
`3433f11c7b171004c9df8fff2111647484a7aa5c`,
`plugins/robot_windows/repeat_probe/repeat_probe.js` blob
`2e8af5f0390deb1e14613bc2e4f34259222e3603`,
`plugins/robot_windows/repeat_probe/repeat_probe.html` blob
`2b915ad66468cedcd577c4dfe44152dd936f9fc3`.
Replay only when a new applicable decision requires it, from this detached
ancestor with the original procedure. Following #1242 and #1243, source
closure removes only the three replay-only files listed above. The archive
contract checks their original blobs and absence from the active tree.
No active dispatch, native oracle, profile, scene, package or lock changes.

All seven required shard jobs remain. Independent memory-overwrite moves from
shard 3 to shard 2: it builds its own Runtime, generates a fresh separate world
and artifact root and verifies real native retirement; it consumes no reactive
campaign state. Shard 3 keeps reactive. Each retained proof executes once
on the exact subject. The shard 2 manifest records repeat only as
ARCHIVE_ONLY/NOT_EXECUTED, never completed. No claimed wall-time saving,
statistical equivalence, physical PASS or authorization.
