# Extension-Only Baseline

This branch strips the failed Slither bot architecture from the active tree and
keeps only a small browser extension utility baseline.

## Status

```text
Current purpose: browser extension + zoom utility
Abandoned bot tag: failed-bot-graveyard-20260605
Active bot controller: none
Python bridge: none
Recording telemetry: none
```

## Files To Keep

```text
sandbox/extension_runtime/inject.js
sandbox/tools/sync_extension_runtime.py
sandbox/tests/test_extension_runtime_source.py
sandbox/tests/test_sync_extension_runtime.py
docs/browser_exposed_state.md
```

## Loading The Extension

The local unpacked extension lives at:

```text
C:\dev\slither_extension
```

Sync the runtime:

```powershell
python -m sandbox.tools.sync_extension_runtime
```

Then reload the unpacked extension from your browser extension page.

The sync command copies only:

```text
sandbox/extension_runtime/inject.js -> C:\dev\slither_extension\inject.js
```

## Zoom Usage

```text
mouse wheel: adjust zoom
[ or -: zoom out
] or =: zoom in
0: reset to 0.9x
Shift+Z: toggle zoom panel
```

Zoom bounds are `0.25x` to `2.5x`.

## Recovery

To inspect the abandoned bot:

```powershell
git switch -c inspect-failed-bot failed-bot-graveyard-20260605
```

Do not build new bot work on this stripped branch. Treat it as a clean parts bin
for a future rewrite.
