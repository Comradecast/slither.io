from pathlib import Path

import pytest

from sandbox.tools.sync_extension_runtime import sync_extension_runtime


def test_sync_extension_runtime_copies_repo_runtime(tmp_path):
    extension_dir = tmp_path / "extension"
    extension_dir.mkdir()
    (extension_dir / "manifest.json").write_text("{}", encoding="utf-8")

    destination = sync_extension_runtime(extension_dir)

    assert destination == extension_dir / "inject.js"
    assert destination.exists()
    synced = destination.read_text(encoding="utf-8")
    assert "ZEUS_RECORDING_PROTOCOL_VERSION = 2" in synced
    assert "dead: window.slither.dead === true" in synced
    assert "alive: window.slither.alive === false ? false : null" in synced
    assert "playing: typeof window.playing === 'boolean' ? window.playing : null" in synced
    assert "map_radius: window.grd || 40000,\n            playing:" in synced
    assert "sendControlState('manual_recording_toggle')" in synced


def test_sync_extension_runtime_requires_manifest(tmp_path):
    with pytest.raises(FileNotFoundError, match="Extension manifest"):
        sync_extension_runtime(tmp_path)
