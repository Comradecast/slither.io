# Browser Extension State

This repository no longer ships an active bot controller or bot telemetry
protocol. The previous bot-control browser state documentation belongs to the
graveyard tag `failed-bot-graveyard-20260605`.

The active browser runtime is now only:

```text
sandbox/extension_runtime/inject.js
```

## Runtime Identity

The injected script installs a singleton runtime on:

```text
window.__SLITHER_ZOOM_BASELINE__
```

Loading a newer copy disposes the previous copy by removing event listeners,
restoring the wrapped render-frame function, and removing the zoom panel.

## Zoom State

The runtime stores only zoom utility state in browser local storage:

```text
slither_zoom_baseline_level
slither_zoom_baseline_panel_visible
```

Defaults:

```text
default zoom: 0.9
minimum zoom: 0.25
maximum zoom: 2.5
step: 0.05
```

The zoom affects Slither rendering by forcing:

```text
window.gsc
window.true_gsc
```

It does not scale the page with CSS.

## Controls

```text
mouse wheel: adjust zoom
[ or -: zoom out
] or =: zoom in
0: reset zoom
Shift+Z: toggle status panel
```

## Removed State

The extension baseline intentionally does not expose or use:

```text
bot WebSocket control
bot action application
manual recording controls
auto recording
raw hazard telemetry
survival/geometry diagnostics
death mismatch auditing
live failure reports
```

Those systems are preserved only in git history.
