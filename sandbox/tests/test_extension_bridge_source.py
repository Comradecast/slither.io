from pathlib import Path

from sandbox.extension_bridge.bot_bridge import (
    activate_runtime_client,
    apply_runtime_behavior_mode,
    finalize_recording_session,
    is_active_runtime_client,
    set_recording_enabled,
)


SOURCE = Path("sandbox/extension_bridge/bot_bridge.py")


def _source() -> str:
    return SOURCE.read_text(encoding="utf-8")


def _runtime_state(tmp_path: Path) -> dict[str, object]:
    return {
        "repo_root": tmp_path,
        "recording_session": None,
        "last_recording_result": None,
        "recording_enabled": False,
        "behavior_mode": "normal",
        "active_client_id": None,
        "next_client_id": 0,
    }


def test_full_bridge_startup_manifest_and_telemetry_strings_are_preserved():
    source = _source()

    assert "Starting Live Bot AI" in source
    assert "Live run id" in source
    assert "Manifest" in source
    assert "Telemetry" in source


def test_bridge_uses_live_run_manifest_helpers():
    source = _source()

    assert "from sandbox.tools.live_run_manifest import" in source
    assert "create_live_run_manifest" in source
    assert "update_live_run_manifest" in source
    assert "utc_timestamp_slug" in source


def test_active_client_guard_ignores_stale_clients(tmp_path):
    state = _runtime_state(tmp_path)
    first = activate_runtime_client(state)
    second = activate_runtime_client(state)

    assert first != second
    assert is_active_runtime_client(state, second) is True
    assert is_active_runtime_client(state, first) is False


def test_stale_client_cannot_force_shadow_back_to_normal(tmp_path):
    state = _runtime_state(tmp_path)
    first = activate_runtime_client(state)
    apply_runtime_behavior_mode(state, "shadow")
    second = activate_runtime_client(state)

    if is_active_runtime_client(state, first):
        apply_runtime_behavior_mode(state, "normal")

    assert is_active_runtime_client(state, second) is True
    assert apply_runtime_behavior_mode(state) == "shadow"


def test_invalid_behavior_mode_is_ignored_safely(tmp_path):
    state = _runtime_state(tmp_path)
    apply_runtime_behavior_mode(state, "shadow")

    assert apply_runtime_behavior_mode(state, "banana") == "shadow"


def test_repeated_recording_true_packets_do_not_create_multiple_sessions(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    first_session = state["recording_session"]
    set_recording_enabled(state, True, source="bot_control")

    assert state["recording_enabled"] is True
    assert state["recording_session"] is first_session
    assert len(list((tmp_path / "reports" / "session_recordings").glob("*.jsonl"))) == 0


def test_repeated_recording_false_packets_do_not_finalize_repeatedly(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    first = set_recording_enabled(state, False, source="bot_control")
    second = set_recording_enabled(state, False, source="bot_control")

    assert first is not None
    assert second is None
    assert state["recording_enabled"] is False
    assert state["recording_session"] is None


def test_death_event_finalization_is_idempotent(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    state["recording_enabled"] = False
    first = finalize_recording_session(state, reason="death_event")
    second = finalize_recording_session(state, reason="death_event")

    assert first is not None
    assert second is None
    assert state["recording_session"] is None
