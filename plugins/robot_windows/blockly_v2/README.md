# Runtime v2 Blockly assets

Runtime v2 uses the pinned `blockly@13.2.1` dependency declared in this directory. Generated browser assets live in `vendor/` and are intentionally not committed.

From a clean checkout, prepare the Runtime v2 Robot Window once before opening `worlds/crazyflie_runtime_v2.wbt`:

```bash
./tools/prepare_runtime_v2.sh
```

Requirements:

- Node.js 22 or newer;
- npm;
- network access during this preparation step to install the pinned npm dependency.

The resulting Robot Window is self-contained at runtime: Blockly browser assets
are served from the local `vendor/` directory and the pinned Webots R2025a
bridge is served from `webots/`. No external browser resource is required while
Webots is running.

`tools/prepare_runtime_v2.sh` and `tools/prepare_runtime_v2.ps1` are developer
preparation paths. CI must exercise them from a checkout where `vendor/` does
not already exist; a workflow-only npm preparation is not product packaging
evidence. Student Windows machines use the prepared classroom archive and need
neither Node.js nor npm.

## R2025a sprite compatibility

`sprite-compat/` contains the exact SVG/raster pair formerly consumed from
Blockly 2020, together with its upstream Apache-2.0 license. Source provenance:
[`main@9053d003`, historical media](https://github.com/djibian/webeeblocks/tree/9053d003d7eb41ef4c26993b6fa4b7f9a649a017/plugins/robot_windows/blockly/google-blockly-31ee4ea/media).
Original Git blobs: SVG `3f09ef3a4d6313f8f75070f2b1b2e75ef6abb57b`, PNG
`20aadb6c4c31f4a46f0a3316241788687c2fc444`.
The preparer still requires SVG equality (LF/CRLF normalized), rewrites exactly
three references, and pins Blockly 13.2.1. The generated vendor lock is unchanged.
The historical media remains available in the exact archived snapshot
`5c8cbde3aa0573e35414369437c8b0b7afb35f83`; the modern checkout contains
only the pinned compatibility pair and license above. Modern preparation
never reads the old tree. The old paths in cache-key formulas remain for
exact older subjects; their absence changes the current cache key, which
must be prepared and verified by the existing maintenance mechanism.
