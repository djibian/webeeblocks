# WebeeBlocks — native evidence snapshot (2026-12-07)

Original byte-identical GitHub Actions ZIPs for the open native issues #637, #665, #1065, #1196 and #1199. This archive is a separate Git root commit, not part of main or a product release. The archive stores positive contrasts alongside negative observations without transferring their scope or resolving any issue. No code, workflow, test selection, product or checkpoint is modified. No artifact belonging to #1179 is included.

`MANIFEST.json` binds each file to the original run, artifact, source HEAD, expiration date, length and SHA-256. `SHA256SUMS` verifies the original ZIPs offline. All ZIP CRCs and every recognized flat SHA-256 JSON manifest entry were checked before packaging. The original LAND s3 native_trace.csv is included, unlike the supplementary archive identified in experiments/ARCHIVED_EVIDENCE.md on main. The artifact expiry dates describe the original Actions objects, not a Git archive retention policy. The archive is not a comprehensive backup of all Actions runs.

## Offline verification

```sh
sha256sum -c SHA256SUMS
```

Refer to the original issues, exact source commits and run metadata for the scope of each observation. For historical replay use the original source HEAD separately, not this archive-only snapshot. An absent, modified or corrupted source is a failure, never an implied success. This is preservation of observed bytes, not a new experiment or a proof that a defect is fixed.

The `archive/native-refutations-2026-12-07` tag is intended to be published without force only after checking the destination and provenance. Do not merge this archive-only commit into main. Do not use a product-release tag or create a release. Retain the exact commit and annotated tag identity in the audit issue. The snapshot contains no workflows. A tag can still be removed by an authorized actor; its hash must remain the reference, not a mutable name alone.
