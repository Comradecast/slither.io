from pathlib import Path


SOURCE = Path("sandbox/extension_runtime/inject.js")


def _source() -> str:
    return SOURCE.read_text(encoding="utf-8")


def test_runtime_source_exists():
    assert SOURCE.exists()


def test_runtime_is_zoom_only_baseline():
    source = _source()

    assert "__SLITHER_ZOOM_BASELINE__" in source
    assert "Slither zoom baseline loaded" in source
    assert "WebSocket" not in source
    assert "Bot Control" not in source
    assert "recording" not in source.lower()
    assert "survival" not in source.lower()
    assert "raw_hazard" not in source.lower()


def test_runtime_preserves_zoom_controls_and_bounds():
    source = _source()

    assert "const DEFAULT_ZOOM = 0.9" in source
    assert "const MIN_ZOOM = 0.25" in source
    assert "const MAX_ZOOM = 2.5" in source
    assert "const ZOOM_STEP = 0.05" in source
    assert "function setZoom(value)" in source
    assert "function onWheel(event)" in source
    assert "event.key === \"[\"" in source
    assert "event.key === \"]\"" in source
    assert "event.key === \"0\"" in source


def test_runtime_wraps_slither_render_zoom_without_page_scaling():
    source = _source()

    assert "window.oef" in source
    assert "window.gsc = customZoom" in source
    assert "window.true_gsc = customZoom" in source
    assert "document.body.style.zoom" not in source
    assert "document.documentElement.style.zoom" not in source


def test_runtime_has_singleton_dispose_guard():
    source = _source()

    assert "window[RUNTIME_KEY]" in source
    assert "dispose()" in source
    assert "removeEventListener" in source
    assert "window.oef = this.originalOef" in source
