# Route evaluator A/B — original failed native qualification

- Source: `15d266c70dc3ae8ad1a2df2e2841576a2ce425b3` (the archived A/B runner is unchanged from parent `64af07751027717ce845081fe5f9bc418722530a`).
- [Run 48325442021, job 148380117799](https://github.com/djibian/webeeblocks/actions/runs/48325442021/job/148380117799), [original artifact 16297547943](https://github.com/djibian/webeeblocks/actions/runs/48325442021/artifacts/16297547943).
- Exact GitHub ZIP, 613670 bytes, 177 entries with valid CRC, SHA-256 `4173581d889d3ebf588c1ec38f8af43342d73391d8add0311e9cbb7aa7fd530d`.
- Refutation and raw sample analysis: [#914](https://github.com/djibian/webeeblocks/issues/914#issuecomment-7557003843), [97 samples](https://github.com/djibian/webeeblocks/issues/914#issuecomment-7557081707). This is a failed historical comparison and evidence for its exact subject.
- To reproduce the original procedure, use the exact source SHA above and the `grand-prix-route-evaluator` job from `.github/workflows/ci-runtime.yml`, with the original Docker image and unchanged historical `tools/ci/run_grand_prix_u_geometry.py` entry point.
