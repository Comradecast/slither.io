from pathlib import Path

import pytest

from sandbox.tools.sync_extension_runtime import sync_extension_runtime


def test_sync_extension_runtime_copies_zoom_runtime(tmp_path):
    extension_dir = tmp_path / "extension"
    extension_dir.mkdir()
    (extension_dir / "manifest.json").write_text("{}", encoding="utf-8")

    destination = sync_extension_runtime(extension_dir)

    assert destination == extension_dir / "inject.js"
    assert destination.exists()
    synced = destination.read_text(encoding="utf-8")
    assert "__SLITHER_ZOOM_BASELINE__" in synced
    assert "const DEFAULT_ZOOM = 0.9" in synced
    assert "function onWheel(event)" in synced
    assert "window.gsc = customZoom" in synced
    assert "WebSocket" not in synced
    assert "Bot Control" not in synced


def test_sync_extension_runtime_requires_manifest(tmp_path):
    with pytest.raises(FileNotFoundError, match="Extension manifest"):
        sync_extension_runtime(tmp_path)
