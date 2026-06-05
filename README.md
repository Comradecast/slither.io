# Slither.io Extension Baseline

This repo is now an extension-only Slither.io utility baseline.

The previous bot architecture was abandoned and preserved in git history under
`failed-bot-graveyard-20260605`. Current retained feature: browser extension
runtime plus manual zoom controls.

No active bot controller is included in this baseline. There is no Python bot
bridge, no live controller, no telemetry recording loop, and no authority stack.

## Retained Files

- `sandbox/extension_runtime/inject.js` - zoom-only injected runtime.
- `sandbox/tools/sync_extension_runtime.py` - copies the runtime into the local unpacked extension.
- `sandbox/tests/test_extension_runtime_source.py` - source checks for zoom and absence of bot pathways.
- `sandbox/tests/test_sync_extension_runtime.py` - sync-tool checks.
- `docs/extension_only_baseline.md` - install and usage notes.

## Zoom Controls

- Mouse wheel: zoom in/out.
- `[` or `-`: zoom out.
- `]` or `=`: zoom in.
- `0`: reset to default zoom.
- `Shift+Z`: show or hide the small zoom status panel.

Default zoom is `0.9x`. Bounds are `0.25x` to `2.5x`. The runtime changes the
Slither render scale (`window.gsc` / `window.true_gsc`) and does not apply page
CSS scaling.

## Sync Runtime To Local Extension

The sync tool expects an unpacked extension at `C:\dev\slither_extension` with
a `manifest.json`.

```powershell
python -m sandbox.tools.sync_extension_runtime
```

Then reload the unpacked extension in the browser.

## Validation

```powershell
node --check sandbox\extension_runtime\inject.js
python -m pytest
python -m sandbox.tools.sync_extension_runtime
```

## Recovering The Old Bot

The failed bot code remains in git history:

```powershell
git switch -c inspect-failed-bot failed-bot-graveyard-20260605
```
