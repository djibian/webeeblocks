# Raw physical evidence for #70

The complete byte-for-byte UTF-8 imports of owner-attached checkpoints #180,
#236 and #251 are archived in the immutable [ancestor `cc7960c205f56460b6e1388a0c5f7a4c22985b50`](https://github.com/djibian/webeeblocks/tree/cc7960c205f56460b6e1388a0c5f7a4c22985b50/experiments/crazyflie-ukf-surface-range/evidence),
tree `16a9f544eaa774f94ad523312390f3641b102b45`. That commit remains reachable from main; no
attachment download or expiring Actions artifact is needed to inspect these
retained bytes. It is the storage location, not the original acquisition SHA.

The current tree retains only four raw provenance fixtures from those imports,
at their original paths and with identical blobs:

| Fixture (relative to this directory) | Git blob |
| --- | --- |
| `checkpoint-180/raw/S3-173b7c5-bundle/s3_session.py` | `cfbfb1d49451631c74283165f238c2e64e3ede89` |
| `checkpoint-180/raw/S3-173b7c5-bundle/results-20ms/cache/E5446F4B.json` | `d024129503ddd4fa9e5d531931957ed0633adf9f` |
| `checkpoint-236/raw/S3-8561ec3-checkpoint-236-evidence/README.txt` | `5d3838663a764590edbc1a2ee8c200144b42d394` |
| `checkpoint-251/raw/README.txt` | `8a3fda744d176c0c76fc4ae6a834904ba6446d11` |

`tools/ci/test_x3_characterization_package.py` reads these four inputs to check
the reset TOC type, reset pulse/settle order, and the valid-vs-divergent
provenance. Do not remove them as merely historical. All #561 data remain
current: the world-Z research and its canonical CI replay consume that archive.

No current automated consumer was identified for the other 90 raw files
(4,655,636 bytes); they include excluded/invalid observations and historical
scripts/caches.
All 94 original raw files (4,745,472 bytes) were retrieved from the pinned
ancestor and checked against both SOURCE.json and MANIFEST.sha256 (size,
SHA-256 and Git blob identity). The manifests, source provenance and derived
inventory below remain unchanged and describe the **complete archived imports**,
not the four-file subset in this checkout.

The [11 September input audit](analysis-2026-09-11/README.md) verifies all 94
retained files and establishes the next #70 boundary: continuous raw barometer,
accelerometer/gyroscope samples and an independent metric reference are absent.
The independent-displacement question is UNPROVEN from these archives; the
inactive/conditional barometer diagnostics must not substitute for those inputs.

| Checkpoint | Text files | CSV files | Archive SHA-256 provenance |
| --- | ---: | ---: | --- |
| [#180](https://github.com/djibian/webeeblocks/issues/180) | 50 | 36 | Observed digest; no prior archive digest was published |
| [#236](https://github.com/djibian/webeeblocks/issues/236) | 16 | 14 | Matches the owner's published digest |
| [#251](https://github.com/djibian/webeeblocks/issues/251) | 28 | 26 | Matches the owner's published digest |

Each `SOURCE.json` records the source attachment/comment, archive hash and size,
and the exact paths, sizes and SHA-256 digests of the copied files.
`MANIFEST.sha256` independently supports local file verification. Archive hashes
identify the human result archives, not the separately published firmware bundles.

For historical analysis, use a fresh detached worktree. If needed, fetch the
exact commit in a shallow clone. Run the unchanged manifest checks in that
worktree, not against the partial current raw directories:

```sh
(
set -eu
archive_sha=cc7960c205f56460b6e1388a0c5f7a4c22985b50
git cat-file -e "$archive_sha^{commit}" || git fetch --depth=1 origin "$archive_sha"
git worktree add --detach ../webeeblocks-x3-evidence "$archive_sha"
cd ../webeeblocks-x3-evidence
test "$(git rev-parse HEAD)" = "$archive_sha"
cd experiments/crazyflie-ukf-surface-range/evidence
(cd checkpoint-180 && sha256sum -c MANIFEST.sha256)
(cd checkpoint-236 && sha256sum -c MANIFEST.sha256)
(cd checkpoint-251 && sha256sum -c MANIFEST.sha256)
)
```

For the complete 94-file inventory, follow the [reproduction instructions](analysis-2026-09-11/README.md)
in this same detached worktree. Do not regenerate or substitute raw measurements,
relax the full-file-set verifier, or copy historical data back into main just to
run the analysis. The audit script's default invocation in the current partial
checkout must fail its original full-file-set check; it is not a current CI
fixture consumer.

The nested binary `original/S3-8561ec3-results.tar.gz` in #236 contains the
excluded initial series. It remains in the original owner attachment; its exact
hash, size and omission are recorded in `checkpoint-236/SOURCE.json`. No omitted
archive is silently treated as an empty or successful experiment. The top-level
valid runs and the separately retained excluded fast S3-C trial are retained
in the pinned ancestor.

Original line endings are preserved. The local `.gitattributes` prevents Git
newline conversion and recognizes CRLF in whitespace checks; CSV values and
source hashes are not rewritten to satisfy formatting checks. The failed
temporary importer run [34480695293](https://github.com/djibian/webeeblocks/actions/runs/34480695293)
had successfully downloaded and verified the archives, then stopped at
`git diff --cached --check` on those CRLF files. The original import PR #292 removed its temporary workflow and notes.

Preserve the original checkpoint verdicts and exclusions. In particular, the
initial invalid series and operator-error trials are not acceptance evidence.
These files do not establish a new physical capability, validate a terrain
classifier, or authorize firmware retuning or motorized testing. Script/cache
files in the archives are historical evidence, not an instruction to execute
them or an additional source of observed sensor samples.
