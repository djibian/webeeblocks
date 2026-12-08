# Pioneer XML/WebSocket historical qualification archive

Owner disposition: [#1176 comment 7516280841](https://github.com/djibian/webeeblocks/issues/1176#issuecomment-7516280841).

Exact qualified source: [a2f8f449](https://github.com/djibian/webeeblocks/tree/a2f8f4493c33bece2f728bfd5e631fe1fa826f36); integrated identical tree at [5c8cbde3](https://github.com/djibian/webeeblocks/tree/5c8cbde3aa0573e35414369437c8b0b7afb35f83). This archive commit is evidence only, not executable source. Recover the executable checkout using `git worktree add --detach ../webeeblocks-pioneer-archive 5c8cbde3aa0573e35414369437c8b0b7afb35f83`. Run the original workflow steps and pinned dependencies from that source, not a future main. External package/browser/image availability is not guaranteed by Git preservation.

Canonical [run 48047594138 attempt 1](https://github.com/djibian/webeeblocks/actions/runs/48047594138), direct [historical UI job 147413092012](https://github.com/djibian/webeeblocks/actions/runs/48047594138/job/147413092012), [webots-smoke job 147413092223](https://github.com/djibian/webeeblocks/actions/runs/48047594138/job/147413092223). The two direct job logs are archived as exact connector-returned UTF-8 text. The original smoke artifact ZIP 16159989992 was downloaded, SHA-256 recalculated against GitHub metadata, all nine ZIP entry CRCs checked, and native markers inspected. ZIP bytes are unmodified; the Git blob identity matches local git hash-object.

```bash
sha256sum archives/webots-smoke-original.zip
# 94bc94d8519cabd7f901cd97bf9e79d7f8e67c5af33839435ef3a0648b75a8a4
unzip -t archives/webots-smoke-original.zip
git hash-object archives/webots-smoke-original.zip
# 7352389d184e7d02b8e3c9d1965b8b2f8e6d81a5
```

[Manifest](MANIFEST.json) records provenance and the two log blob identities. Evidence includes exact historical generator checks, UI round trip, protocol operations, actual installed SEND_CODE marker, Box and restart. It does not certify later subjects, Windows classroom, or physical flight. Other historical refutations remain in their original issue and archive records. No workflow, product source or checkpoint altered by this evidence commit.
