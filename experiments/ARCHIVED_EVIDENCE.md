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
- Historical A4 alternative/bypass/collision is archived below; active reactive unrolled/bypass/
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
(original ZIP downloaded, CRC and published SHA256 verified; durable
[archive commit e20f083](https://github.com/djibian/webeeblocks/tree/e20f0831370bd2c48bb39e6b6c0e6676ec0c90d9),
Git blob `b235f4af696be460b9acb3cfe8a8ab4025fcf0df`). Original sources, negatives and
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

## Archived mobile-door simple-decision campaign — #518

Disposition under #1217: ARCHIVE_ONLY of the old delivery-door campaign, not
of the underlying obligation. [NO_GO 5292202785](https://github.com/djibian/webeeblocks/pull/518#pullrequestreview-5292202785)
refuted hidden route points that reject a collision-free path satisfying the
stated mission. [Repair 5293455311](https://github.com/djibian/webeeblocks/pull/518#pullrequestreview-5293455311)
required visible gates, explicit passage obligation and an actual negative
bypass. The #587 modern progression replaces that door problem, not the
requirement that the visible mission and behavior oracle agree.

Applicable proof remains active on the exact candidate (no transfer of PASS):

- `grand_prix_progression.js` explicitly asks A5 pupils to land on the opposite
  side of the L turn. The canonical `progression_courses.py` constructs the
  required pad from the turn; `course_static_world_v2.py` renders both visible
  landing tiles from the same CoursePlan that the active evaluator consumes.
  The canonical-course check prevents a different forged plan; the red
  boundary/low bands/physical solids share the same route primitives. Pure
  `test_grand_prix_course_static_world_v2.py`, coupled progress, footprint,
  attempt and terminal dwell adversaries remain required. These are construction
  and host guarantees, not claims of native tests of every possible path.
- The independent oracle observes native pose/velocity/contact, time and
  attempt-bound completion. Directed progression and required terminal dwell
  are independent of pupil AST; no variable, IF, LT/GT or code shape is required
  for achievement. Actual native A5 uses one byte-identical Blockly 13.2.1
  saved .wbb, shared compiler/preflight/interpreter and real measurements across
  all five variants. Each succeeds, each wrong-pad attempt is refused as
  wrong-landing, with STOP, RESET freshness and timeout adversaries retained.
  Reference run [48641388091](https://github.com/djibian/webeeblocks/actions/runs/48641388091),
  exact HEAD `4b734bd893d605ff2cbf4e024fa0717cf8f941a1`, tree equal to main
  `4d3b6768cc32a857ebfe62cf0f9b9daaef79435a`. Job 149491943352, artifact 16453669752 verified;
  .wbb SHA256 `19915b61614ec33450925a0789cd38a7b90871c009e0b644a39beb64102a937a`.
- Retained reactive job 149491943710, artifact 16454645696 verified: four
  patterns, equivalent unrolled program, ordinary collision-free bypass
  not-achieved, fixed-route and one-observation counterexamples, no-collision
  FAILURE unavailable, fresh RESET. Its own explicit visible row contract and
  static behavior-only oracle checks remain. Combined-decisions job 149491943626
  actually runs GT range comparisons and equivalent opposite-order decision
  structures, with insufficient-perception negatives and RESET. Thus shared
  comparison semantics are not reduced to a regex or a single historic LT case.
- Runtime core 149491944076 retains shared compiler/profile/IF preflight,
  mission broker exact-attempt/exact-oracle and FAILURE without COMPLETE,
  fail-closed missing/stale/malformed evidence and UI recovery. Sequence,
  neutral, memory, memory-overwrite, freshness and shared shell proofs remain.

The deleted static test was **executed** by the old native runner. Its assertions
were examined: exact old title/mission/goal/objective, toolbox/directions/bounds,
old gate coordinates/boxes/tolerance/door parity, old oracle IDs, registration
and probe event names are historical campaign particulars; no new tests should
transpose these to A5. The general non-prescriptive mission, behavior-only
oracle, visible obligations and shared interpreter/refusal/RESET are covered
above. Existing historic project opening/profile compatibility, evaluator C,
world, entry/Makefile and package/physical lock are deliberately unchanged:
this is campaign closure, not proof that the legacy runtime graph is dead.

Historical source checkout (ancestor, exact blobs):

| Path | Git blob |
| --- | --- |
| `tools/ci/run_progression_simple_decision_mission.py` | `962a257627e705b4e9689ed20c6f01fe5d7e312e` |
| `tools/ci/test_progression_simple_decision_contract.js` | `36b643b6748a8277f5207288af3c3a94c0c5430f` |
| `plugins/robot_windows/simple_decision_probe/simple_decision_probe.js` | `3371be7c1e5e6b31b02ebbec2c342a8f26a09505` |
| `plugins/robot_windows/simple_decision_probe/simple_decision_probe.html` | `363fe689d34616c0e19f829d6772a6a180eb7356` |

Reproduce only when a new applicable decision needs it, from a detached
worktree at `4d3b6768cc32a857ebfe62cf0f9b9daaef79435a`. Last native proof job 149491943773 ran
292.88 s, eight cases: LT both configurations, hard-coded forward/left refused,
GT equivalent both achieved, wrong decision refused, ordinary bypass refused.
Verified original shard ZIP 16455075767, SHA256
`d1c0444503ed40d821f243dec3bdfe1fe4fa1310f186018d2060c2424229294a`.
Byte-identical browser events, complete native Webots log and shard manifest
extracted and preserved
[outside main](https://github.com/djibian/webeeblocks/tree/32facb9ba4adc7b169843a3ccc2d975a180b8986/simple-decision-16455075767),
with per-member provenance and SHA256SUMS; this is a selected-member archive,
not the full mixed shard ZIP. The log preserves the causal discriminator
identified by independent [NO_GO 6291940669](https://github.com/djibian/webeeblocks/pull/1245#pullrequestreview-6291940669):
original path `progression-simple-decision-mission/webots.log`, 16496 bytes,
SHA256 `7f0a4bbb0703108707e7f6b4cd8a385143e516bcd21099f62cbfec42b6b96c8a`,
Git blob `166f4cb3d5812550622036b6989d044bd42145c8`. Attempt 8 has
route=0, landed=1, stationary=1, in_arrival=1 and not-achieved; attempts
1/2/5/6 have valid routes, and attempts 3/4/7 explicit collisions. Thus
the missing visible passage is distinguished from the wrong destination,
unstable landing or collision in the historical native trace itself.
No rerun, oracle change or transfer of PASS. The retained reactive bypass
is an ordinary refusal, not an isolated missing-checkpoint discriminator:
its candidate trace has checkpoints=0, landed=1, in_arrival=1, stationary=0.
The construction/host adversaries and modern A5 wrong-pad discriminators
remain part of the argument.

Shard 0 executes sequence only, records the archived door campaign as
ARCHIVE_ONLY/NOT_EXECUTED, and still fails closed on sequence failure. Other six
shards keep identical required scripts and identity; no workflow/selector
change. Dispatch and archive-contract tests preserve full partition, original
blob recovery, non-shard first/subsequent failure and no attestation on failure.
No new physical authorization, #157 proof, or wall-time guarantee.

## Durable R5 clean-checkout refutation

Original artifact 16447365254 (run 48628267388, job 149445206360, HEAD
`55f3de3c56f2cf2d715fb0f175754888e767e2f0`) downloaded, CRC and published
SHA256 `6fde27f7b1a94f1738eb29c27e51363520afadcc4e72de1b9190be689c01000d`
verified and preserved byte-for-byte in the same archive commit e20f083 above,
Git blob `6b2e3813a0950f8e5be348f7a9391f73d4730e24`. Original seq33 ERROR,
FINAL_DIAG ready idle; cause unproven, no repair or PASS inferred. No new
causal investigation or rerun without a new applicable refutation.

## Archived parcel memory and overwrite campaign — #524

Disposition proposed under #1217: ARCHIVE_ONLY of the replaced parcel geometry,
not of memory, fresh observations, explicit overwrites, behavior-only outcomes,
refusals or RESET. Historical [NO_GO 5307250535](https://github.com/djibian/webeeblocks/pull/524#pullrequestreview-5307250535),
[5307295183](https://github.com/djibian/webeeblocks/pull/524#pullrequestreview-5307295183),
[5307339097](https://github.com/djibian/webeeblocks/pull/524#pullrequestreview-5307339097),
[5307733702](https://github.com/djibian/webeeblocks/pull/524#pullrequestreview-5307733702),
[repair 5307950097](https://github.com/djibian/webeeblocks/pull/524#pullrequestreview-5307950097)
and [GO 5331418749](https://github.com/djibian/webeeblocks/pull/524#pullrequestreview-5331418749)
remain scoped to the original mission, including the lateral old-panel bypass.

Applicable guarantees:

- The approved A5 matrix requires five variants, one saved WBB, opposite pad,
  native late rear/other immediate sensor non-recoverability after 2.5 m, and
  comparison of strategies with/without memory. The old panel disappearance
  and two parcel-dependent sorting decisions do not exist in A5. A5 native
  `reachChoice` measures both lateral ranges, saturates back/left/right at the
  terminal choice and scans rear at yaw 0/±8/±12; it refuses each wrong pad
  after LAND/COMPLETE and retains timeout, STOP and RESET. This is a bounded
  physical discriminator, not a proof of every possible strategy. The shared
  canonical CoursePlan determines visible pads and the behavior-only oracle.
- Integrated #1246, [GO 6295130935](https://github.com/djibian/webeeblocks/pull/1246#pullrequestreview-6295130935),
  actual A5 profile: real Blockly set/change lowering, old/new values crossing
  LT 0, two independent stable IDs and exact ordered sensor readings/movements,
  explicit replacement, observer and Save/Open, no pre-effect uninitialized
  read or cross-execution state. A8 actually reassigns sensor variables and
  counts crossings in one WBB across twelve variants. Host tests qualify
  semantics; native A5/A8 qualify physical behavior. No AST shape is an oracle.
- Retain reactive/combined positive and negative variants, including reactive
  no-collision FAILURE unavailable, ordinary refusal and fresh RESET. Shared
  broker and UI retain fail-closed missing/stale/cross/malformed evidence, STOP
  and physical boundaries. Modern route authority is different: evaluator
  revokes authority on runtime failure, pilot alone publishes negative state;
  no transplantation of a legacy unavailable predicate or parcel geometry.
- The executed old static memory contract is removed only after examining its
  assertions. Historical exact mission text, panel height/disappearance,
  route geometry, probe syntax and marker strings are old campaign particulars.
  Existing preflight/sequence contracts keep legacy IDs, profile fields,
  hidden starter and round-trip; the latter also retains the old memory
  oracle identifier, directions, arithmetic surface and absence of duplicate
  active starter. No removal of legacy profile, scene, combined C evaluator,
  shared runtime/Makefile, physical lock or localized #450 package.
- M1b #798 was a clean native-exit proof specific to historical browser OCI
  campaigns. Its NO_GO 6573099604 refuted EOF+PGID as detached Chrome absence;
  final GO 6575940589 required direct ELF exit, ACK, exact evidence, and private
  namespace census. Those claims and original report are preserved below.
  The current Node WWI runner uses administrative termination, not a claimed
  clean native exit or all-descendant absence. #1247 is the prerequisite to
  preserve the applicable crash/late-log/owned-group/EOF refusals by reuse,
  without copying the old temporary Supervisor, nonce, or private cgroup protocol.
  U prototype remains separately qualified, with its normal-quit and crash/core
  safeguards; no causal repair of #665 or unobserved-crash absence inferred.

Original native subject `1b17e501e6f120d6e419af9344234b649233a675`, run
[48693721618](https://github.com/djibian/webeeblocks/actions/runs/48693721618).
Full original ZIPs, CRC and published SHA256 verified, retained
[outside main](https://github.com/djibian/webeeblocks/tree/32facb9ba4adc7b169843a3ccc2d975a180b8986/archives):

| Artifact | Job | SHA256 | Git blob |
| --- | --- | --- | --- |
| 16478023844 | 149675696015 | `60cedd94266d32cf97aabdf6ce80e35723cacc05b9fbe76555bd26ebe91090f5` | `e1d24c46642dc5b5cb16b48678640b45f569231d` |
| 16478263716 | 149675695982 | `1e5b2d12ba38b3ff3f8cbc6dc75bab7a31a16faae2a28ea8b35acc75fd8d2f66` | `8cc1a37bd92c06115ec267f2beb526473303bdf9` |

Overwrite native log: lateral late reread attempt 1 first route invalid;
attempt 2 correct first/invalid second; attempt 3 both routes valid,
collision=0 landed=1 stationary=1 arrival=0, ordinary refusal; attempt 4
explicit collision. Positive memory log: stored and alternate strategies
achieve both classes, reread small succeeds, reread large fails; browser
records failure-probe unavailable and fresh RESET. Overwrite ZIP includes
normal-quit report/request/ACK, native log, browser events and manifest,
not a selected summary. Observed 123.58s + 434.39s native execution, not a
wall-time saving prediction. No replay or transfer of historical PASS.

Original replay source recoverable from the durable main ancestor
`352c19706244312adefb9fb90e05d86aa1879721`, with all ten blobs independently compared equal to the exact
native subject above (before #1247's import-only helper relocation):

| Path | Git blob |
| --- | --- |
| `controllers/ci_progression_retirement/ci_progression_retirement.py` | `b796b56e5b282ff69b7af04c774f56133295fad2` |
| `plugins/robot_windows/memory_overwrite_probe/memory_overwrite_probe.html` | `338b19caa398357a777326395f917e643b01a8b9` |
| `plugins/robot_windows/memory_overwrite_probe/memory_overwrite_probe.js` | `83a120fb78abf0592ef6a69e2593b738a259386e` |
| `plugins/robot_windows/memory_probe/memory_probe.html` | `e39dfbe6e68e2b07e7f1adc652381bc6c25906e7` |
| `plugins/robot_windows/memory_probe/memory_probe.js` | `82723a97426f012a71bed1cba6ace36ab9b22699` |
| `tools/ci/progression_native_retirement.py` | `c35c319180d32b2ce3a88aa30f776b492f8d11de` |
| `tools/ci/run_progression_memory_mission.py` | `e81f2f905ce93e8cda08461da6d74e39a05e7f8f` |
| `tools/ci/run_progression_memory_overwrite.py` | `15b06ee5bcf72a57d3501ad27efca26819915768` |
| `tools/ci/test_progression_memory_contract.js` | `1c015673b3b59b7d2a4d5d3df59dd6d96cd0ab35` |
| `tools/ci/test_progression_native_retirement.py` | `694ea1897447ceb44f6ad5fdb54660bb10b97e67` |

Reproduce only when a new applicable decision requires it, in a detached
checkout of the cited main ancestor using the original procedure. Active partitions 0, 1, 3, 4, 6 keep
sequence, neutral-start, reactive, combined and freshness respectively;
2 and 5 reject as invalid, never execute an empty fake PASS. Archive metadata
for repeat and both memory campaigns is on shard 6 alongside autonomous,
not completed proofs. The matrix alone changes inside the existing required
Runtime suite; top-level selector and Gate policy unchanged. No product,
physical or release acceptance claim.

## Archived warehouse combined decisions — #522

Proposed ARCHIVE_ONLY of the three-exit warehouse campaign, not of generic
conjunction, fresh directional sensing, safe navigation or behavior-only
evaluation. See #1176 comment 7616964989 and the integrated #1248 review
6296857520. The earlier hidden-right-checkpoint NO_GO 5303119040 and repair
5303230548 bound three visible markers to old evaluator coordinates;
NO_GO 5304801814 and GO 5306121392 establish the physical clearance of the
old right-then-forward traversal. Those specific corridors no longer exist
in the current Grand Prix. Preserve the C evaluator, world, Makefile, legacy
profile and blank project compatibility, including oracle ID, directions,
cumulative Boolean/repeat surface. The actual physical package and #450
world are unchanged. Existing source floor/marker contracts are not removed
from reactive. No claim that historical compatibility is modern flight proof.

Current A6 authority requires both lateral sensors and the two frontal
ambiguity pairs, not three warehouse exits or proof that every possible
one-side strategy fails. The actual native check_a6_native_evidence.py
requires one identical saved WBB across five variants, both lateral readings
(.20..45 open, >1.9 closed), fresh front after an open H, V2/V4 and V3/V5
initial frontal ambiguity <=.05, collision/STOP independent LAND, RESET.
A7/A8 retain fresh directional conjunctions, physical variants and negatives.
Canonical CoursePlan supplies visible geometry and independent behavioral
oracle; course progress adversaries refuse skipped H and concave shortcuts.
Native A5 wrong-pad LAND/COMPLETE and sequence ordinary/collision refusals
remain mandatory. The shared interpreter is separately exercised by actual
A6 profile with all four bilateral Boolean combinations and both orders,
including asymmetric synthetic samples which would expose an ignored
operand, false AND or spurious reread. This is host semantics, not an added
physical variant or a claim that one side cannot classify existing A6 worlds.
Real Blockly field/portable tests, host repeated-sensing exact trace and
physical shared-interpreter control-flow tests remain.

Reactive remains active: its no-collision FAILURE unavailable and fresh
RESET trace is the retained legacy native causal discriminator. Core broker
and UI still distinguish unavailable, malformed and stale evidence; modern
pilot/evaluator authority remains different, no old predicate transplanted.
Alternative decomposition is still proved in native sequence and reactive
(unrolled). No dependency on this removed campaign for those claims. The
modern native runner's integrated #1247 guards remain.

Exact original full ZIP 16499861449 (run 48742086190, job 149836856918,
HEAD 0f94fdad96d89d0077193d50bd66b94127e82f90), 5755 bytes, SHA256
`5a0276d24f3d2cd3462ce7ab33711b7d67924c314a54a9b61b0461f12455570a`,
Git blob `cf40b23a3eaa5b5ce61c01b4513721c662c1b6f6`,
[durable archive](https://github.com/djibian/webeeblocks/blob/90aeeb7546496e642068e1027c7d318beaca6e5e/archives/16499861449.zip).
Original browser/native logs, build and complete manifest; success in all
three configurations and reversed branch ordering, collision negatives
6 and 9, causal failure probe and RESET. 305.00s measured native work, not
a predicted Gate latency gain. Exact archived source blobs on durable
main ancestor `0c139544ff6663508a9680607d9f94d03efe9365`, independently equal to the original native subject:

| Path | Git blob |
| --- | --- |
| `plugins/robot_windows/combined_decisions_probe/combined_decisions_probe.html` | `f7eecd3c57dd40eb8a0bb69f984d023817fe1e18` |
| `plugins/robot_windows/combined_decisions_probe/combined_decisions_probe.js` | `90416683948c59b69a52acf0093a5176bc4984d2` |
| `tools/ci/run_progression_combined_decisions_mission.py` | `4b643e7f2d4c2e54fba66b9a30f9b7a131804f4a` |
| `tools/ci/test_progression_combined_decisions_contract.js` | `0cb108b47eca1de893c1d57405590aa95f41bdd7` |

Replay only for a new applicable decision. Four nonempty active partitions
0,1,3,6; retired 4 invalid, no empty native PASS. Archive metadata on shard 6
only NOT_EXECUTED. No selector/Gate policy, product, physical lock, launcher,
signing, deployment or release change.

## Archived warehouse reactive rows — #521

Proposed ARCHIVE_ONLY of the old rows campaign, not of fresh perception,
conditional execution, behavior-only outcomes, refusal/RESET, or #450.
See #1176 comments 7616964989 and 7620786388. Recomposed after #1249 integration on main `00fcc943d3852b53888966def5032e372905f29a`.
The earlier #1249 disposition retained reactive explicitly; this section
supplies the separate applicability argument for its removal. #1250 is
integrated, exact independent GO 6298884850 and canonical 48784740398.
No historical PASS transfer.

- #521 fixed threshold authorability, future parcels below the current
  world, visible checkpoints and exact bounded floor extension. Those
  row-local activation patterns, same-first-row BOB/BBO shortcut and
  overflow landing are not current Grand Prix geometry. The modern
  product uses canonical CoursePlan, attested static worlds, native
  physical observations and measured crossings/landings. A6 frontal
  ambiguity pairs are specifically retained; A7/A8 use fresh directional
  sensing and repeated variable assignment in one actual saved WBB across
  all required variants. Do not infer universal impossibility of fixed
  or single-observation programs. A4–A8 requirements remain.
- Shared interpreter real Blockly repeat witness consumes three distinct
  readings; runtime observability trace .4/.8/.3 gives left/forward/left,
  and invalid repeat fails before native effects. A8 repeatedly reads
  and replaces front/left/right, counts H and chooses correct pad.
  Alternative decomposition remains qualified by the native sequence/
  precise campaign and behavior-only modern oracle plus course-progress
  adversaries (missed H, concave shortcut). No syntax or repeat shape is
  inspected by the mission evaluator. Legacy static profile exact oracle,
  toolbox, statements, directions and repeat bounds retained in preflight;
  blank stable-ID import, number grid and integer repeat semantics remain.
- The old no-collision FAILURE unavailable predicate is a property of the
  historical reactive C evaluator, not a modern requirement to suppress
  a generic pilot failure. Modern #1250 exercises actual publisher tick:
  current FAILURE revokes ALIVE with internal runtime-failure, mismatched
  attempt/oracle fails as invalid observation, no vehicle write or invented
  physical cause, closed epoch cannot revive, new admission is fresh.
  Core broker and production mission failure UI refuse unproven, stale,
  mismatch and non-negative evidence without synthesizing completion.
  Native sequence/precise retains actual collision refusal and ordinary
  outcome, exact COMPLETE preservation and fresh RESET. Modern native
  A5 wrong-pad LAND/COMPLETE, A6–A8 collision/STOP independent LAND, A7
  PROGRAM_INVALID/USER_STOPPED/limit STOP and RESET, and native authority
  loss/timeout remain. These have distinct responsibilities; no claim
  that host fakes prove pilot LAND or that the old collision-only
  predicate is equivalent to modern authority revocation.
- Old floor extension and inactive parcel contact attribution are
  warehouse-specific; the actual source 4x4 literal is a shared physical
  localization requirement. Retain its exact unique input guard in the
  existing physical package static contract and verify the actual
  localized 4x4 visual/collision floor in the existing built-bundle test.
  The actual packaged R2025a READY smoke, source/controller lock, source
  world, legacy C evaluator/runtime_entry/Makefile and package code are
  unchanged. Do not retire those shared sources merely from this campaign
  closure. #157 stays UNPROVEN and #450 remains required.
- Prior proof-budget/ordinary-refusal versus collision findings
  5300850866→5301246764, 5301554880→5301796743 and final 5302034778
  remain preserved. The independent speed incident #1065 and old #637
  reset failure are not repaired by archival disposition. Required
  sequence, shared neutral-start, freshness, modern and runtime native
  paths remain. No timeout or refusal weakening.

Exact original full ZIP 16500555523 (run 48742086190, job 149836856903,
HEAD 0f94fdad96d89d0077193d50bd66b94127e82f90), 6187 bytes, SHA256
`e498d01ab5def3c370dc9d7a8e90c54bca9ea27ecbeda08cd7945507a9c10d33`,
Git blob `00625ee84bad5b8e39afac4be73a8de82b9a04e2`,
[durable archive](https://github.com/djibian/webeeblocks/blob/90aeeb7546496e642068e1027c7d318beaca6e5e/archives/16500555523.zip).
Original browser/native logs, build/exit and complete manifest, eleven
attempts: collision rows 2/3 on attempts 7/8, ordinary refusal on 9;
bypass 11 no collision, checkpoints=0, landed=1, stationary=0, arrival=1.
The latter is NOT an isolated missing-checkpoint discriminator.
398.09s observed native work, not a forecast of Gate latency.
Exact sources at durable main `06191f5a5ec593ed37da894814fcc49d4a43eb07`, independently identical
in blob and mode to the exact original native subject:

| Path | Git blob |
| --- | --- |
| `plugins/robot_windows/reactive_probe/reactive_probe.html` | `f6efb2175610917f2b595d589c175efdc8abca82` |
| `plugins/robot_windows/reactive_probe/reactive_probe.js` | `21681ecb8b40e8e959f88ae79a4facff79f31bae` |
| `tools/ci/run_progression_reactive_mission.py` | `9f1ff0029997d947d5b326a65f91abe2a58edf83` |
| `tools/ci/test_progression_reactive_contract.js` | `2edc19bba02ff3b1144700cfa142e9540d93ad9d` |

Replay only for a new applicable decision. Remove shard 3 from the already integrated four-shard matrix,
leaving three nonempty active partitions 0,1,6. No empty PASS, archive metadata NOT_EXECUTED and exact source.
No selector/Gate policy, product, launcher, signature, managed
deployment, release or #1179 mutation.

## Archived legacy orientation pupil flight — R5 / #1002

Proposed ARCHIVE_ONLY of the old six-action, three-beacon pupil flight under
#1217, not of real Blockly authorability, exact project roundtrip, native
scene import, independent behavioral verdicts, real ground contact, or RESET.
The product vision and roadmap now select Grand Prix A1–A8; old beacon
geometry, legacy turn/height sequence, 32 ms observation and 1.5 s completion
window are not transferred to the modern course. The legacy profile, scene,
C controller/oracle, package and their existing applicable tests remain.

- #1002: nonexistent API and AST drift (6879800648, 6880133215; GO 6881248138).
  Retain actual legacy profile Blockly roundtrip through the production
  manager in test_runtime_v2_project_files.js (0.12 m/s on 0.01 grid,
  reject 0.125 and 0.17, exact AST, stable profile identity, repeat/turn/vertical).
  Modern grand_prix_a123_pupil.js selects the real profile via setup.js,
  builds a three-repeat six-action motif, saves/reopens and preflights exact
  AST; grand_prix_progression_node_probe.js runs production Interpreter and
  real WWI; run_grand_prix_progression_native.py verifies the saved WBB digest,
  native trajectory and independent mission verdict, not just a fixture AST.
- #1007: stale scene assertions and stale double (6892583389, 6892647204).
  Keep actual native school scene import/reimport and observer READY,
  host nonce-matched SCENE_OK and legacy OK refusal, unique profile,
  exact legacy catalog and blank starter. Move the old non-prescriptive
  mission assertions to the existing sequence contract. No syntax of the
  winning program is required by the evaluator.
- #1009: source-only claim was insufficient (6893037316); retain native
  product WBB binding and separate actual browser/WWI evidence in the
  sequence, neutral and freshness paths. Modern Node WWI is not proof
  of every old browser path. No replacement by #1250 host publisher fakes.
- #1015: sparse observations were not proof of continuous dwell (6898860564).
  #1006 exact dwell/deadline and #1240 independent discriminator tests remain
  on the legacy C oracle, including contact, gap, motion/pad interruption,
  equality and just-after deadline. #1241 NO_GO 6284416312 (hidden duplicate
  pad) repaired in GO 6285466512; exact unique pad and geometry tests,
  actual native import and orientation READY retained. Modern A3 uses
  its own continuous 8 ms native observation, independent ground and whole
  vehicle landing criteria and modern deadline; do not transplant old thresholds.

Original full modern A3 proof ZIP 16525733390, same canonical run 48792853532,
job 150010584014, SHA256 13181e783e4047f4e02476f2dbaf70c2bfae1e5c5b134b1612b5661f58bf5cba.
Inspected actual CRC, pupil-reference and pupil-project WBB, WWI and trajectory:
A123_WBB_PRODUCT_PASS activity=3 Blockly 13.2.1, WBB SHA256
3254d009f9e4ddc6708df2c15408473750ab1ff1ca4f2ee24eaadc0f37de74fc;
three native crossings, terminal 110464 ms (admission 15576 ms), ground=true,
completed=true, achieved; wrong turn/boundary refusal, STOP, independent
LAND and RESET in the real native path. This is the original exact subject,
not a PASS for this candidate; canonical exact Ready CI remains required.

Original legacy full ZIP 16527231906, run 48792853532, job 150010584303,
HEAD 076ab21c3aa2c3b7aee0b01b9c3ae1cbafa2a047, 47832 bytes, 21 ZIP entries,
SHA256 71c5982f63b7bc1de29a3373b945f8edea4ed827c0a6c95017fdaf8f29af460d,
Git blob 5ec305af4ab8e9b61a60447c18a7956fda27014f, exact bytes preserved
[outside main](https://github.com/djibian/webeeblocks/blob/fc7196ccabe68fd275a70c8997ffde48974701dd/archives/16527231906.zip).
Archive transfer verified and temporary branch retired in run 48853762330.
Actual legacy public profile, six actions x2, 16 ACK, independent C three
checkpoints and full LAND, exact roundtrip; original complete shard also
contains distinct neutral-start proofs (not archived as obligations).

Exact historical source at durable ancestor b86edc2d67130d7d66bd300437e4c1d7e2bdb52a, identical
in blob and mode to the original native subject:

| Path | Git blob |
| --- | --- |
| `plugins/robot_windows/orientation_pupil_probe/orientation_pupil_probe.html` | `39ce86cc2ab711b3cba0a7ce4034528eadad445e` |
| `plugins/robot_windows/orientation_pupil_probe/orientation_pupil_probe.js` | `6450def90aa521dd515e63e30339dbbdb0419ffa` |
| `tools/ci/prepare_classroom_orientation_pupil.py` | `0abd56a262a866248a7811f8a7f713194b95321d` |
| `tools/ci/run_classroom_orientation_pupil.py` | `4b2bfd39c94bf7308e5bd9cd6340a13322cf9d40` |
| `tools/ci/test_progression_orientation_pupil_world.py` | `18ca245bb4d3308734355756e5cc22b3d8415825` |
| `tools/ci/run_classroom_neutral_start.py` | `7f76965c93114f542eceb770db18315d0b53d1fa` |

Only five exclusive fixture files and the wrapper's extra flight container
are retired. The wrapper still propagates sequence exit and arguments and
sets the actual neutral-start environment. Shards [0,1,6], real native
sequence/precise, neutral and freshness remain. Archive is NOT_EXECUTED,
never a completed proof. Preserve #637 post-collision RESET evidence, #665
startup observation and #1065 movement evidence without claiming repair.
#450 actual packaged READY, altitude 32/64 ms contrast, physical lock and
#157 genuine same-program simulation/physical proof and authorization boundary
unchanged. No CI selector, launcher, signature, managed deployment, release,
or #1179 change. Replay only for a new applicable decision.
