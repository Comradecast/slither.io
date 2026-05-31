from pathlib import Path


SOURCE = Path("sandbox/extension_runtime/inject.js")


def _source() -> str:
    return SOURCE.read_text(encoding="utf-8")


def test_runtime_has_singleton_global_guard():
    source = _source()

    assert "__ZEUS_SLITHER_RUNTIME__" in source
    assert "window[RUNTIME_KEY]" in source
    assert ".dispose()" in source
    assert "clearInterval(runtime.sendInterval)" in source
    assert "runtime.ws.close()" in source


def test_f2_ignores_repeat_and_stops_event():
    source = _source()
    f2_block = source[source.index('event.code === "F2"'):]

    assert "if (event.repeat)" in source
    assert "return;" in source[source.index("if (event.repeat)"):]
    assert "event.preventDefault();" in f2_block
    assert "event.stopPropagation();" in f2_block
    assert "setBehaviorMode" in f2_block


def test_recording_hotkey_ignores_repeat_and_stops_event():
    source = _source()
    recording_block = source[source.index('event.code === "F3"'):]

    assert "if (event.repeat)" in source
    assert "event.preventDefault();" in recording_block
    assert "event.stopPropagation();" in recording_block
    assert "setRecording(!runtime.recording)" in recording_block


def test_behavior_mode_persists_across_reconnect_source():
    source = _source()

    assert 'localStorage.getItem("zeus_behavior_mode")' in source
    assert 'localStorage.setItem("zeus_behavior_mode", mode)' in source
    assert 'behavior_mode: runtime.behaviorMode' in source
