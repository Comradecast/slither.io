from pathlib import Path


SOURCE = Path("sandbox/extension_runtime/inject.js")


def _source() -> str:
    return SOURCE.read_text(encoding="utf-8")


def test_runtime_preserves_full_hud_markers():
    source = _source()

    assert "zeus-shadow-status" in source
    assert "zeus-behavior-status" in source
    assert "attachDraggable" in source
    assert "createHUD" in source


def test_runtime_has_singleton_global_guard():
    source = _source()

    assert "__ZEUS_SLITHER_RUNTIME__" in source
    assert "window[ZEUS_RUNTIME_KEY]" in source
    assert ".dispose()" in source
    assert "removeEventListener" in source
    assert "clearInterval" in source or "clearTimeout" in source
    assert "this.botWs.close()" in source


def test_f2_ignores_repeat_and_stops_event():
    source = _source()
    f2_block = source[source.index("e.key === 'F2'"):]

    assert "if (e.repeat)" in f2_block
    assert "e.preventDefault();" in f2_block
    assert "e.stopPropagation();" in f2_block
    assert "toggleBehaviorMode" in f2_block


def test_recording_hotkey_ignores_repeat_and_stops_event():
    source = _source()
    recording_block = source[source.index("e.key === 'F3'"):]

    assert "if (e.repeat)" in recording_block
    assert "e.preventDefault();" in recording_block
    assert "e.stopPropagation();" in recording_block
    assert "stopImmediatePropagation" in recording_block
    assert "toggleRecording" in recording_block
    assert "sendControlState('manual_recording_toggle')" in source
    assert "manual_recording_toggle" in source
    assert "addRuntimeListener(document, 'keydown', onKeyDown, true)" in source
    assert "document.getElementById('zeus-record-toggle').onclick = () => toggleRecording();" in source


def test_recording_manual_toggle_ignores_stale_state_echoes():
    source = _source()

    assert "let pendingRecordingControl = null;" in source
    assert "pendingRecordingControl = {" in source
    assert "recordingEnabled: expectedRecordingEnabled" in source
    assert "data.control_event_id === pendingRecordingControl.eventId" in source
    assert "data.recording_enabled === pendingRecordingControl.recordingEnabled" in source


def test_runtime_messages_include_recording_protocol_version():
    source = _source()

    assert "ZEUS_RUNTIME_VERSION" in source
    assert "ZEUS_RECORDING_PROTOCOL_VERSION = 2" in source
    assert "client_runtime: clientRuntimeMetadata()" in source
    assert "recording_protocol_version: ZEUS_RECORDING_PROTOCOL_VERSION" in source
    assert "control_event_id" in source
    assert "control_event_timestamp_ms" in source


def test_behavior_mode_persists_across_reconnect_source():
    source = _source()

    assert "localStorage.getItem(BEHAVIOR_MODE_STORAGE_KEY)" in source
    assert "localStorage.setItem(BEHAVIOR_MODE_STORAGE_KEY, currentBehaviorMode)" in source
    assert "behavior_mode: currentBehaviorMode" in source


def test_recording_death_detection_handles_dead_or_not_playing_player():
    source = _source()

    assert "function isPlayerAlive()" in source
    assert "window.slither.dead !== true" in source
    assert "window.slither.alive !== false" in source
    assert "window.slither.playing !== false" in source
    assert "window.playing !== false" in source
    assert "!(typeof window.dead_mtm === 'number' && window.dead_mtm >= 0)" in source
    assert "if (!isPlayerAlive())" in source


def test_recording_death_event_does_not_stop_local_recording():
    source = _source()
    death_block = source[source.index("const deathFacts = Object.assign"):]

    assert "type: 'death'" in death_block
    assert "browserSessionFacts('death', 'player_not_alive')" in death_block
    assert "my_snake_present: false" in death_block
    assert "my_snake_id: lastKnownSnake.id" in death_block
    assert "lastKnownSnake = null;" in death_block
    assert "updateControlStatus();" in death_block
    assert "finalizeRecording" not in source
    assert "recording_stopped" not in source


def test_player_payload_includes_liveness_flags():
    source = _source()

    assert "dead: window.slither.dead === true" in source
    assert "alive: typeof window.slither.alive === 'boolean' ? window.slither.alive : null" in source
    assert "playing: typeof window.playing === 'boolean' ? window.playing : null" in source
    assert "function browserStartScreenFacts()" in source
    assert "const login = document.getElementById('login')" in source
    assert "const playHolder = document.getElementById('playh')" in source
    assert "const lastScore = document.getElementById('lastscore')" in source
    assert "function browserGameSessionFacts()" in source
    assert "game_connected: typeof window.connected === 'boolean' ? window.connected : null" in source
    assert "game_want_play: typeof window.want_play === 'boolean' ? window.want_play : null" in source
    assert "game_dead_mtm: finiteNumberOrNull(window.dead_mtm)" in source
    assert "game_dead_mtm_active: typeof window.dead_mtm === 'number' ? window.dead_mtm >= 0 : null" in source
    assert "game_socket_ready_state" in source
    assert "function browserSessionFacts(sessionEventType, sessionStateReason)" in source
    assert "my_snake_present: !!player" in source
    assert "my_snake_id: player && player.id !== undefined ? player.id : null" in source
    assert "inferredSessionEventType = 'death'" in source
    assert "inferredSessionEventType = 'start_screen'" in source
    assert "session_event_type: inferredSessionEventType === undefined ? null : inferredSessionEventType" in source
    assert "start_screen_visible: startScreen.start_screen_visible" in source


def test_runtime_packets_include_explicit_session_facts():
    source = _source()

    assert "Object.assign({\n                client_runtime: clientRuntimeMetadata()" in source
    assert "}, browserSessionFacts(null));" in source
    assert "Object.assign({\n                    client_runtime: clientRuntimeMetadata()" in source
    assert "}, deathFacts)))" in source
    assert "let state = Object.assign({" in source
    assert "}, browserSessionFacts(null));" in source
