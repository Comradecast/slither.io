import json
from pathlib import Path

from sandbox.extension_bridge.bot_bridge import (
    _build_compact_record,
    activate_runtime_client,
    append_recording_record,
    apply_runtime_behavior_mode,
    auto_recording_stop_reason,
    browser_liveness_diagnostics,
    client_recording_protocol_version,
    enemy_snakes_from_browser_payloads,
    finalize_active_auto_recording,
    finalize_recording_session,
    finalize_auto_recording_if_needed,
    food_from_browser_payload,
    has_supported_recording_protocol,
    is_explicit_recording_control,
    is_active_runtime_client,
    is_playable_snake_frame,
    recording_response_fields,
    set_recording_enabled,
    snake_from_browser_payload,
    start_auto_recording_if_needed,
)


SOURCE = Path("sandbox/extension_bridge/bot_bridge.py")
INJECT_SOURCE = Path("sandbox/extension_runtime/inject.js")


def _source() -> str:
    return SOURCE.read_text(encoding="utf-8")


def _inject_source() -> str:
    return INJECT_SOURCE.read_text(encoding="utf-8")


def _runtime_state(tmp_path: Path) -> dict[str, object]:
    return {
        "repo_root": tmp_path,
        "recording_session": None,
        "last_recording_result": None,
        "recording_enabled": False,
        "recording_snake_id": None,
        "auto_recording_enabled": True,
        "manual_recording_override": False,
        "recording_missing_frame_count": 0,
        "recording_missing_liveness_frame_count": 0,
        "recording_last_liveness_seen_frame": None,
        "recording_last_session_event_type": None,
        "recording_liveness_warning_count": 0,
        "recording_start_screen_candidate": False,
        "recording_start_screen_stop_suppressed": False,
        "recording_start_screen_stop_suppression_reason": None,
        "recording_start_screen_suppression_log_count": 0,
        "recording_start_screen_suppressed_frame_count": 0,
        "recording_start_screen_suppressed_first_timestamp": None,
        "recording_start_screen_suppressed_last_timestamp": None,
        "recording_start_screen_suppressed_elapsed": None,
        "recording_start_screen_stale_timeout_active": False,
        "recording_start_screen_stale_timeout_reason": None,
        "recording_playable_frame_count": 0,
        "recording_last_mass": None,
        "recording_mass_unchanged_frames": 0,
        "recording_last_position": None,
        "recording_position_change_distance": None,
        "recording_low_motion_frames": 0,
        "recording_last_browser_game_time": None,
        "recording_game_time_stale_frames": 0,
        "recording_last_slither_alive_amt": None,
        "recording_last_slither_dead_amt": None,
        "recording_lifecycle_uncertain_frames": 0,
        "recording_stale_playable_watchdog_active": False,
        "recording_stale_playable_score": 0,
        "recording_stale_playable_reason": None,
        "recording_stale_playable_first_timestamp": None,
        "recording_stale_playable_last_timestamp": None,
        "recording_stale_playable_frame_count": 0,
        "recording_stale_playable_elapsed": None,
        "recording_stale_playable_timeout_active": False,
        "recording_previous_active_compact": None,
        "stats": {"messages_received": 0, "records_written": 0},
        "behavior_mode": "normal",
        "active_client_id": None,
        "next_client_id": 0,
        "warned_unsupported_recording_clients": set(),
    }


def _playable_frame(snake_id: object = "snake-live") -> dict[str, object]:
    return {
        "client_runtime": {"recording_protocol_version": 2},
        "my_snake": {
            "id": snake_id,
            "x": 10.0,
            "y": 20.0,
            "angle": 0.0,
            "mass": 42.0,
            "dead": False,
            "alive": None,
            "playing": True,
        },
        "snakes": [],
        "foods": [],
        "map_radius": 0.0,
        "playing": True,
        "alive": None,
        "dead": False,
        "my_snake_present": True,
        "my_snake_id": snake_id,
        "session_event_type": None,
        "browser_game_time": 1000.0,
        "browser_game_connected": True,
        "browser_game_socket_ready_state": 1,
        "browser_slither_alive_amt": 1.0,
        "browser_slither_dead_amt": 0.0,
        "browser_slither_x": 10.0,
        "browser_slither_y": 20.0,
        "browser_slither_mass": 42.0,
        "browser_ui_play_or_lastscore_visible": False,
        "recording_protocol_version": 2,
        "control": {"bot_enabled": True, "recording_enabled": False},
    }


def _stale_playable_frame(index: int, snake_id: object = "auto-1") -> dict[str, object]:
    frame = _playable_frame(snake_id)
    frame["my_snake"]["x"] = 10.0 + index
    frame["my_snake"]["y"] = 20.0
    frame["browser_slither_x"] = 10.0 + index
    frame["browser_slither_y"] = 20.0
    frame["browser_game_time"] = 5000.0
    frame["browser_game_connected"] = True
    frame["browser_game_socket_ready_state"] = 1
    frame["browser_ui_play_or_lastscore_visible"] = False
    frame["browser_slither_alive_amt"] = 1.0
    frame["browser_slither_dead_amt"] = 0.0
    return frame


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


def test_bridge_serializes_final_action_without_reselecting_heading_or_boost():
    source = _source()

    assert 'target_x = my_snake_data["x"] + math.cos(action.target_angle) * 1000' in source
    assert 'target_y = my_snake_data["y"] + math.sin(action.target_angle) * 1000' in source
    assert 'response["boost"] = action.boost' in source
    assert 'response["decision"] = runtime_decision_metadata(decision)' in source

    serialization_block = source[
        source.index('target_x = my_snake_data["x"] + math.cos(action.target_angle) * 1000'):
        source.index("response.update(recording_response_fields(runtime_state))")
    ]
    assert "safety_gate" not in serialization_block
    assert "unified_heading" not in serialization_block
    assert "strategy" not in serialization_block


def test_runtime_applies_bridge_target_vector_and_boost_without_reselecting():
    source = _inject_source()

    assert "window.xm = data.target_x - window.slither.xx;" in source
    assert "window.ym = data.target_y - window.slither.yy;" in source
    assert "window.setAcceleration(1);" in source
    assert "window.setAcceleration(0);" in source

    apply_block = source[
        source.index("if (data.target_x !== undefined && data.target_y !== undefined"):
        source.index("updateControlStatus();")
    ]
    assert "latestBotDecision" not in apply_block
    assert "safety" not in apply_block.lower()
    assert "strategy" not in apply_block.lower()


def test_recording_lifecycle_does_not_wrap_action_serialization_source():
    source = _source()
    handler_body = source[source.index("async def bot_handler"):source.index("async def main")]
    raw_hazard_index = handler_body.index("raw_hazard = raw_hazard_from_browser_state(data, map_radius=map_radius).as_dict()")
    update_index = handler_body.index("action = bot_controller.update(enemy_snakes, foods, raw_hazard=raw_hazard)")
    append_index = handler_body.index("append_recording_record(")
    serialize_index = handler_body.index('target_x = my_snake_data["x"] + math.cos(action.target_angle) * 1000')
    serialize_end = handler_body.index("response.update(recording_response_fields(runtime_state))")

    assert raw_hazard_index < update_index
    assert update_index < serialize_index
    assert append_index < serialize_index
    assert "recording" not in handler_body[serialize_index:serialize_end]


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
    assert len(list((tmp_path / "reports" / "session_recordings").glob("*.jsonl"))) == 1


def test_auto_recording_starts_when_playable_snake_appears(tmp_path):
    state = _runtime_state(tmp_path)

    started = start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    assert started is True
    assert state["recording_enabled"] is True
    assert state["recording_snake_id"] == "auto-1"
    assert state["recording_session"]["recording_source"] == "auto"
    assert Path(state["recording_session"]["path"]).exists()


def test_auto_recording_does_not_start_when_snake_not_playable(tmp_path):
    state = _runtime_state(tmp_path)
    frame = _playable_frame("auto-1")
    frame["my_snake"]["playing"] = False

    assert is_playable_snake_frame(frame) is False
    assert start_auto_recording_if_needed(state, frame) is False
    assert state["recording_session"] is None


def test_death_event_finalizes_auto_recording_and_preserves_path(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    path = str(state["recording_session"]["path"])
    death_frame = {
        "client_runtime": {"recording_protocol_version": 2},
        "my_snake": None,
        "snakes": [],
        "foods": [],
        "session_event": {"type": "death", "snake_id": "auto-1"},
    }

    result = finalize_auto_recording_if_needed(state, death_frame)

    assert result is not None
    assert result["path"] == path
    assert result["reason"] == "death_event"
    assert result["recording_source"] == "auto"
    assert Path(path).exists()
    assert state["recording_session"] is None


def test_snake_id_change_finalizes_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    result = finalize_auto_recording_if_needed(state, _playable_frame("auto-2"))

    assert result is not None
    assert result["reason"] == "snake_id_changed"
    assert state["recording_session"] is None


def test_dead_or_alive_false_finalizes_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    dead_frame = _playable_frame("auto-1")
    dead_frame["my_snake"]["dead"] = True

    dead_result = finalize_auto_recording_if_needed(state, dead_frame)

    assert dead_result is not None
    assert dead_result["reason"] == "my_snake_dead"

    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    not_alive_frame = _playable_frame("auto-1")
    not_alive_frame["my_snake"]["alive"] = False

    not_alive_result = finalize_auto_recording_if_needed(state, not_alive_frame)

    assert not_alive_result is not None
    assert not_alive_result["reason"] == "my_snake_alive_false"


def test_playing_false_after_active_session_finalizes_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")
    frame["my_snake"]["playing"] = False

    result = finalize_auto_recording_if_needed(state, frame)

    assert result is not None
    assert result["reason"] == "playing_false"


def test_top_level_playing_false_finalizes_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")
    frame["playing"] = False

    result = finalize_auto_recording_if_needed(state, frame)

    assert result is not None
    assert result["reason"] == "playing_false"


def test_missing_snake_after_active_session_finalizes_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    result = finalize_auto_recording_if_needed(state, {"my_snake": None})

    assert result is not None
    assert result["reason"] == "my_snake_missing"


def test_auto_stop_appends_final_event_record_with_cause_detail(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-2")

    result = finalize_auto_recording_if_needed(state, frame)

    assert result is not None
    records = Path(result["path"]).read_text(encoding="utf-8").strip().splitlines()
    assert len(records) == 1
    record = json.loads(records[0])
    assert record["event"]["type"] == "session_end"
    assert record["event"]["reason"] == "snake_id_changed"
    assert record["event"]["previous_snake_id"] == "auto-1"
    assert record["event"]["current_snake_id"] == "auto-2"


def test_active_auto_recording_finalizes_on_extension_disconnect(tmp_path):
    state = _runtime_state(tmp_path)
    state["active_client_id"] = 7
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    result = finalize_active_auto_recording(state, reason="extension_disconnected")

    assert result is not None
    assert result["reason"] == "extension_disconnected"
    assert state["recording_session"] is None
    records = Path(result["path"]).read_text(encoding="utf-8").strip().splitlines()
    record = json.loads(records[-1])
    assert record["event"]["type"] == "session_end"
    assert record["event"]["reason"] == "extension_disconnected"
    assert record["event"]["previous_snake_id"] == "auto-1"
    assert record["event"]["records"] == 0
    assert record["browser_my_snake_present"] is False
    assert record["extension_connection_id"] == 7


def test_extension_disconnect_finalizes_before_stale_playable_timeout(tmp_path, monkeypatch):
    state = _runtime_state(tmp_path)
    state["active_client_id"] = 7
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    monkeypatch.setattr("sandbox.extension_bridge.bot_bridge.time.time", lambda: 1000.0)
    for index in range(59):
        frame = _stale_playable_frame(index, "auto-1")
        frame["browser_ui_play_or_lastscore_visible"] = True
        assert finalize_auto_recording_if_needed(state, frame) is None

    result = finalize_active_auto_recording(state, reason="extension_disconnected")

    assert result is not None
    assert result["reason"] == "extension_disconnected"
    records = Path(result["path"]).read_text(encoding="utf-8").strip().splitlines()
    record = json.loads(records[-1])
    assert record["event"]["reason"] == "extension_disconnected"
    assert record["recording_stop_reason"] == "extension_disconnected"


def test_active_auto_recording_finalizes_on_bridge_shutdown(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    result = finalize_active_auto_recording(state, reason="bridge_shutdown")

    assert result is not None
    assert result["reason"] == "bridge_shutdown"
    record = json.loads(Path(result["path"]).read_text(encoding="utf-8").strip())
    assert record["event"]["type"] == "session_end"
    assert record["event"]["reason"] == "bridge_shutdown"
    assert record["event"]["previous_snake_id"] == "auto-1"


def test_repeated_stale_packets_do_not_refinalize_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    first = finalize_auto_recording_if_needed(state, {"my_snake": None})
    second = finalize_auto_recording_if_needed(state, {"my_snake": None})

    assert first is not None
    assert second is None


def test_manual_recording_override_blocks_auto_start(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    session = state["recording_session"]
    started = start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    assert started is False
    assert state["manual_recording_override"] is True
    assert state["recording_session"] is session
    assert state["recording_session"]["recording_source"] == "manual"


def test_auto_stop_does_not_close_manual_recording(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    session = state["recording_session"]
    result = finalize_auto_recording_if_needed(state, {"my_snake": None})

    assert result is None
    assert state["recording_session"] is session


def test_disconnect_finalizer_does_not_close_manual_recording(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    session = state["recording_session"]
    result = finalize_active_auto_recording(state, reason="extension_disconnected")

    assert result is None
    assert state["recording_session"] is session
    assert state["recording_session"]["recording_source"] == "manual"


def test_recording_response_fields_include_diagnostics(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    response = recording_response_fields(state)

    assert response["recording_enabled"] is True
    assert response["recording_path"] == str(state["recording_session"]["path"])
    assert response["recording_source"] == "auto"
    assert response["recording_snake_id"] == "auto-1"


def test_compact_record_includes_liveness_session_diagnostics():
    record = _build_compact_record(
        source="bot_control",
        raw_data={
            "client_runtime": {"recording_protocol_version": 2},
            "my_snake": {"id": "auto-1", "alive": False, "dead": True, "playing": False},
            "snakes": [],
            "foods": [],
            "playing": False,
            "my_snake_present": True,
            "my_snake_id": "auto-1",
            "session_event_type": "death",
            "start_screen_visible": False,
            "login_visible": False,
            "play_visible": False,
            "lastscore_visible": False,
        },
        decision=None,
        action=None,
    )
    record.update(browser_liveness_diagnostics({
        "client_runtime": {"recording_protocol_version": 2},
        "my_snake": {"id": "auto-1", "alive": False, "dead": True, "playing": False},
        "playing": False,
        "my_snake_present": True,
        "my_snake_id": "auto-1",
        "session_event_type": "death",
        "start_screen_visible": False,
        "login_visible": False,
        "play_visible": False,
        "lastscore_visible": False,
        "game_connected": False,
        "game_want_play": False,
        "game_dead_mtm": 12345.0,
        "game_dead_mtm_active": True,
        "game_login_fr": 0.5,
        "game_login_iv": -2,
        "game_lb_fr": 0.25,
        "game_socket_ready_state": 3,
        "browser_game_time": 123456.0,
        "browser_game_frame_time": 16.7,
        "browser_game_last_update_time": 123450.0,
        "browser_ui_start_screen_visible": False,
        "browser_ui_play_visible": False,
        "browser_ui_login_visible": False,
        "browser_ui_lastscore_visible": True,
        "browser_ui_play_or_lastscore_visible": True,
        "browser_slither_exists": True,
        "browser_slither_id": "auto-1",
        "browser_slither_x": 101.0,
        "browser_slither_y": 202.0,
        "browser_slither_render_x": 103.0,
        "browser_slither_render_y": 204.0,
        "browser_slither_mass": 45.0,
        "slither_dead_amt": 0.4,
        "slither_alive_amt": 1.0,
        "browser_slither_dir": 1.1,
        "browser_slither_ang": 1.2,
        "browser_slither_wang": 1.3,
        "browser_slither_sp": 5.5,
        "browser_slither_tsp": 6.5,
        "browser_slither_ehang": 1.4,
        "browser_slither_wehang": 1.5,
    }))

    assert record["browser_playing"] is False
    assert record["browser_alive"] is False
    assert record["browser_dead"] is True
    assert record["browser_my_snake_present"] is True
    assert record["browser_my_snake_id"] == "auto-1"
    assert record["browser_session_event_type"] == "death"
    assert record["browser_payload_has_liveness"] is True
    assert record["browser_payload_has_session_event"] is True
    assert record["browser_start_screen_visible"] is False
    assert record["browser_login_visible"] is False
    assert record["browser_play_visible"] is False
    assert record["browser_lastscore_visible"] is False
    assert record["browser_game_connected"] is False
    assert record["browser_game_want_play"] is False
    assert record["browser_game_dead_mtm"] == 12345.0
    assert record["browser_game_dead_mtm_active"] is True
    assert record["browser_game_login_fr"] == 0.5
    assert record["browser_game_login_iv"] == -2
    assert record["browser_game_lb_fr"] == 0.25
    assert record["browser_game_socket_ready_state"] == 3
    assert record["browser_game_time"] == 123456.0
    assert record["browser_game_frame_time"] == 16.7
    assert record["browser_game_last_update_time"] == 123450.0
    assert record["browser_ui_start_screen_visible"] is False
    assert record["browser_ui_play_visible"] is False
    assert record["browser_ui_login_visible"] is False
    assert record["browser_ui_lastscore_visible"] is True
    assert record["browser_ui_play_or_lastscore_visible"] is True
    assert record["browser_slither_exists"] is True
    assert record["browser_slither_id"] == "auto-1"
    assert record["browser_slither_x"] == 101.0
    assert record["browser_slither_y"] == 202.0
    assert record["browser_slither_render_x"] == 103.0
    assert record["browser_slither_render_y"] == 204.0
    assert record["browser_slither_mass"] == 45.0
    assert record["browser_slither_dead_amt"] == 0.4
    assert record["browser_slither_alive_amt"] == 1.0
    assert record["browser_slither_dir"] == 1.1
    assert record["browser_slither_ang"] == 1.2
    assert record["browser_slither_wang"] == 1.3
    assert record["browser_slither_sp"] == 5.5
    assert record["browser_slither_tsp"] == 6.5
    assert record["browser_slither_ehang"] == 1.4
    assert record["browser_slither_wehang"] == 1.5
    assert record["extension_protocol_version"] == 2


def test_compact_record_preserves_survival_kernel_telemetry_and_caps_candidates():
    record = _build_compact_record(
        source="bot_control",
        raw_data={"my_snake": {"id": "auto-1"}, "snakes": [], "foods": []},
        decision={
            "controller_architecture": "survival_kernel",
            "survival_kernel_enabled": True,
            "survival_kernel_selected": True,
            "survival_selected_heading": 1.25,
            "survival_selected_source": "open_arc",
            "survival_selected_reachable": True,
            "survival_selected_rejection_reason": None,
            "survival_pressure_level": "danger",
            "survival_candidate_count": 144,
            "survival_reachable_candidate_count": 12,
            "survival_rejected_candidate_count": 100,
            "survival_safe_candidate_count": 44,
            "survival_panic_mode": True,
            "survival_open_space_heading": 1.5,
            "survival_raw_hazard_active": True,
            "survival_raw_hazard_pressure_level": "danger",
            "survival_model_safe_but_raw_danger": True,
            "survival_raw_body_clearance": 24.0,
            "survival_raw_head_clearance": 120.0,
            "survival_nearest_raw_body_clearance": 24.0,
            "survival_nearest_raw_head_clearance": 120.0,
            "survival_nearest_perceived_body_clearance": 80.0,
            "survival_nearest_perceived_head_clearance": 140.0,
            "survival_min_selected_clearance": 80.0,
            "survival_selected_open_space_score": 0.9,
            "survival_selected_trap_risk": 0.1,
            "survival_selected_head_intercept_risk": 0.0,
            "survival_food_score_applied": 0.0,
            "survival_legacy_bypassed": True,
            "survival_boost_requested": False,
            "survival_boost_allowed": False,
            "survival_final_boost": False,
            "survival_boost_reason": "disabled_survival_first",
            "survival_top_candidates": [
                {"heading": float(index), "source": "full_sweep", "score": 100 - index}
                for index in range(8)
            ],
        },
        action=None,
    )

    assert record["controller_architecture"] == "survival_kernel"
    assert record["survival_kernel_enabled"] is True
    assert record["survival_selected_heading"] == 1.25
    assert record["survival_pressure_level"] == "danger"
    assert record["survival_model_safe_but_raw_danger"] is True
    assert record["survival_raw_body_clearance"] == 24.0
    assert record["survival_final_boost"] is False
    assert len(record["survival_top_candidates"]) == 5


def test_liveness_diagnostics_distinguish_missing_false_and_dead_true():
    missing = browser_liveness_diagnostics({"my_snake": {"id": "auto-1"}})
    alive_false = browser_liveness_diagnostics({"my_snake": {"id": "auto-1", "alive": False}})
    dead_true = browser_liveness_diagnostics({"my_snake": {"id": "auto-1", "dead": True}})

    assert missing["browser_payload_has_liveness"] is False
    assert missing["browser_alive"] is None
    assert alive_false["browser_payload_has_liveness"] is True
    assert alive_false["browser_alive"] is False
    assert dead_true["browser_dead"] is True


def test_compact_record_preserves_player_render_speed_turn_and_heading_diagnostics():
    record = _build_compact_record(
        source="bot_control",
        raw_data={
            "my_snake": {
                "id": "auto-1",
                "x": 100.0,
                "y": 200.0,
                "speed": 7.5,
                "render_x": 101.25,
                "render_y": 198.5,
                "render_offset_x": 1.25,
                "render_offset_y": -1.5,
                "render_offset_distance": 1.9525624189766635,
                "fx": 1.25,
                "fy": -1.5,
                "ehang": 0.4,
                "wehang": 0.45,
                "angle_to_ehang_delta": 0.1,
                "wang_to_wehang_delta": -0.05,
                "ssp": 5.0,
                "fsp": 6.0,
                "msp": 8.0,
                "tsp": 7.0,
                "boost_ratio_sp_to_fsp": 1.25,
                "boost_ratio_tsp_to_fsp": 1.1666666667,
                "speed_band_available": True,
                "scang": 0.7,
                "spang": 0.8,
                "turn_physics_available": True,
                "turn_physics_scale_product": 0.56,
            },
            "snakes": [],
            "foods": [],
            "browser_gsc": 0.9,
            "browser_view_xx": 12000.0,
            "browser_view_yy": 13000.0,
            "browser_view_render_available": True,
        },
        decision=None,
        action=None,
    )

    assert record["browser_self_render_x"] == 101.25
    assert record["browser_self_render_y"] == 198.5
    assert record["browser_self_render_offset_x"] == 1.25
    assert record["browser_self_render_offset_y"] == -1.5
    assert record["browser_self_render_offset_distance"] == 1.9525624189766635
    assert record["browser_self_fx"] == 1.25
    assert record["browser_self_fy"] == -1.5
    assert record["browser_self_ssp"] == 5.0
    assert record["browser_self_fsp"] == 6.0
    assert record["browser_self_msp"] == 8.0
    assert record["browser_self_tsp"] == 7.0
    assert record["browser_self_boost_ratio_sp_to_fsp"] == 1.25
    assert record["browser_self_boost_ratio_tsp_to_fsp"] == 1.1666666667
    assert record["browser_self_speed_band_available"] is True
    assert record["browser_self_scang"] == 0.7
    assert record["browser_self_spang"] == 0.8
    assert record["browser_self_turn_physics_available"] is True
    assert record["browser_self_turn_physics_scale_product"] == 0.56
    assert record["browser_self_ehang"] == 0.4
    assert record["browser_self_wehang"] == 0.45
    assert record["browser_self_angle_to_ehang_delta"] == 0.1
    assert record["browser_self_wang_to_wehang_delta"] == -0.05
    assert record["browser_gsc"] == 0.9
    assert record["browser_view_xx"] == 12000.0
    assert record["browser_view_yy"] == 13000.0
    assert record["browser_view_render_available"] is True


def test_compact_record_computes_enemy_render_turn_speed_and_heading_aggregates():
    record = _build_compact_record(
        source="bot_control",
        raw_data={
            "my_snake": {"id": "auto-1"},
            "snakes": [
                {
                    "render_offset_distance": 3.0,
                    "turn_physics_available": True,
                    "turn_physics_scale_product": 0.4,
                    "speed_band_available": True,
                    "boost_ratio_sp_to_fsp": 1.5,
                    "ehang_available": True,
                    "wehang_available": True,
                    "angle_to_ehang_delta": -0.2,
                    "wang_to_wehang_delta": 0.3,
                },
                {
                    "render_offset_distance": 5.0,
                    "turn_physics_available": True,
                    "turn_physics_scale_product": 0.8,
                    "speed_band_available": False,
                    "boost_ratio_sp_to_fsp": 1.0,
                    "ehang_available": True,
                    "wehang_available": False,
                    "angle_to_ehang_delta": 0.6,
                    "wang_to_wehang_delta": -0.1,
                },
                {"render_offset_distance": None},
            ],
            "foods": [],
        },
        decision=None,
        action=None,
    )

    assert record["browser_enemy_render_diagnostics_count"] == 3
    assert record["browser_enemy_render_available_count"] == 2
    assert record["browser_enemy_max_render_offset_distance"] == 5.0
    assert record["browser_enemy_avg_render_offset_distance"] == 4.0
    assert record["browser_enemy_turn_physics_available_count"] == 2
    assert record["browser_enemy_max_turn_physics_scale_product"] == 0.8
    assert record["browser_enemy_avg_turn_physics_scale_product"] == 0.6000000000000001
    assert record["browser_enemy_speed_band_available_count"] == 1
    assert record["browser_enemy_max_boost_ratio_sp_to_fsp"] == 1.5
    assert record["browser_enemy_avg_boost_ratio_sp_to_fsp"] == 1.25
    assert record["browser_enemy_render_heading_available_count"] == 2
    assert record["browser_enemy_max_angle_to_ehang_delta"] == 0.6
    assert record["browser_enemy_avg_angle_to_ehang_delta"] == 0.4
    assert record["browser_enemy_max_wang_to_wehang_delta"] == 0.3
    assert record["browser_enemy_avg_wang_to_wehang_delta"] == 0.2


def test_compact_record_missing_render_diagnostics_stays_null():
    record = _build_compact_record(
        source="bot_control",
        raw_data={"my_snake": {"id": "auto-1"}, "snakes": [{}], "foods": []},
        decision=None,
        action=None,
    )

    assert record["browser_self_render_x"] is None
    assert record["browser_self_boost_ratio_sp_to_fsp"] is None
    assert record["browser_self_speed_band_available"] is None
    assert record["browser_self_turn_physics_available"] is None
    assert record["browser_self_angle_to_ehang_delta"] is None
    assert record["browser_gsc"] is None
    assert record["browser_view_render_available"] is None
    assert record["browser_enemy_render_diagnostics_count"] == 1
    assert record["browser_enemy_render_available_count"] == 0
    assert record["browser_enemy_max_render_offset_distance"] is None
    assert record["browser_enemy_avg_render_offset_distance"] is None
    assert record["browser_enemy_turn_physics_available_count"] == 0
    assert record["browser_enemy_speed_band_available_count"] == 0
    assert record["browser_enemy_render_heading_available_count"] == 0


def test_compact_record_preserves_raw_enemy_visibility_diagnostics():
    record = _build_compact_record(
        source="test",
        raw_data={
            "my_snake": {"id": "me", "x": 100, "y": 100, "mass": 10},
            "snakes": [{"id": "enemy"}],
            "foods": [],
            "browser_raw_enemy_snake_count": 2,
            "browser_raw_enemy_trail_point_count": 7,
            "browser_nearest_raw_enemy_head_distance": 42.0,
            "browser_nearest_raw_enemy_body_distance": 18.0,
            "browser_nearest_raw_enemy_id": "enemy-head",
            "browser_nearest_raw_enemy_body_id": "enemy-body",
        },
        decision={"visible_snake_count": 1, "active_threat_count": 0},
        action=None,
    )

    assert record["browser_raw_enemy_snake_count"] == 2
    assert record["browser_raw_enemy_trail_point_count"] == 7
    assert record["browser_nearest_raw_enemy_head_distance"] == 42.0
    assert record["browser_nearest_raw_enemy_body_distance"] == 18.0
    assert record["browser_nearest_raw_enemy_id"] == "enemy-head"
    assert record["browser_nearest_raw_enemy_body_id"] == "enemy-body"


def test_compact_record_missing_raw_visibility_diagnostics_stays_null():
    record = _build_compact_record(
        source="test",
        raw_data={"my_snake": {"id": "me"}, "snakes": [], "foods": []},
        decision=None,
        action=None,
    )

    assert record["browser_raw_enemy_snake_count"] is None
    assert record["browser_nearest_raw_enemy_head_distance"] is None
    assert record["browser_nearest_raw_enemy_body_distance"] is None


def test_compact_record_computes_raw_to_threat_drop_counts():
    record = _build_compact_record(
        source="test",
        raw_data={
            "my_snake": {"id": "me"},
            "snakes": [{}, {}, {}],
            "foods": [],
            "browser_raw_enemy_snake_count": 3,
        },
        decision={
            "visible_snake_count": 2,
            "perception_processed_enemy_count": 1,
            "active_threat_count": 0,
        },
        action=None,
    )

    assert record["raw_enemy_snake_count"] == 3
    assert record["perception_enemy_snake_count"] == 1
    assert record["raw_to_visible_snake_drop_count"] == 1
    assert record["visible_to_perception_snake_drop_count"] == 1
    assert record["perception_to_threat_drop_count"] == 1
    assert record["raw_to_threat_drop_count"] == 3


def test_death_mismatch_is_detected_from_previous_safe_active_frame(tmp_path):
    recording_path = tmp_path / "recording.jsonl"
    state = _runtime_state(tmp_path)
    state["recording_session"] = {
        "path": recording_path,
        "started_at": "now",
        "source": "bot_control",
        "recording_source": "auto",
        "mode": "compact",
        "frames_written": 0,
    }

    append_recording_record(
        state,
        raw_data={
            "my_snake": {"id": "me", "x": 100, "y": 100, "mass": 10},
            "snakes": [],
            "foods": [],
            "browser_raw_enemy_snake_count": 0,
        },
        decision={
            "geometry_foundation_clearance_pressure_level": "safe",
            "active_threat_count": 0,
            "visible_snake_count": 0,
        },
        action=None,
    )
    append_recording_record(
        state,
        raw_data={"my_snake": None, "snakes": [], "foods": [], "session_event_type": "death"},
        decision=None,
        action=None,
        event={"type": "death", "reason": "death_event"},
    )

    records = [json.loads(line) for line in recording_path.read_text(encoding="utf-8").splitlines()]
    final_record = records[-1]
    assert final_record["death_mismatch_detected"] is True
    assert final_record["death_mismatch_reason"] == "raw_snakes_missing_before_death"
    assert final_record["death_mismatch_previous_model_pressure"] == "safe"
    assert final_record["death_mismatch_previous_active_threat_count"] == 0


def test_death_mismatch_distinguishes_raw_present_perception_empty(tmp_path):
    recording_path = tmp_path / "recording.jsonl"
    state = _runtime_state(tmp_path)
    state["recording_session"] = {
        "path": recording_path,
        "started_at": "now",
        "source": "bot_control",
        "recording_source": "auto",
        "mode": "compact",
        "frames_written": 0,
    }

    append_recording_record(
        state,
        raw_data={
            "my_snake": {"id": "me", "x": 100, "y": 100, "mass": 10},
            "snakes": [{"id": "enemy"}],
            "foods": [],
            "browser_raw_enemy_snake_count": 1,
        },
        decision={
            "geometry_foundation_clearance_pressure_level": "safe",
            "active_threat_count": 0,
            "visible_snake_count": 0,
        },
        action=None,
    )
    append_recording_record(
        state,
        raw_data={"my_snake": None, "snakes": [], "foods": [], "session_event_type": "death"},
        decision=None,
        action=None,
        event={"type": "death", "reason": "death_event"},
    )

    final_record = [
        json.loads(line)
        for line in recording_path.read_text(encoding="utf-8").splitlines()
    ][-1]
    assert final_record["death_mismatch_detected"] is True
    assert final_record["death_mismatch_reason"] == "raw_snakes_present_perception_empty"


def test_known_pressure_death_is_not_a_mismatch(tmp_path):
    recording_path = tmp_path / "recording.jsonl"
    state = _runtime_state(tmp_path)
    state["recording_session"] = {
        "path": recording_path,
        "started_at": "now",
        "source": "bot_control",
        "recording_source": "auto",
        "mode": "compact",
        "frames_written": 0,
    }

    append_recording_record(
        state,
        raw_data={"my_snake": {"id": "me"}, "snakes": [{}], "foods": []},
        decision={
            "geometry_foundation_clearance_pressure_level": "danger",
            "active_threat_count": 1,
            "visible_snake_count": 1,
        },
        action=None,
    )
    append_recording_record(
        state,
        raw_data={"my_snake": None, "snakes": [], "foods": [], "session_event_type": "death"},
        decision=None,
        action=None,
        event={"type": "death", "reason": "death_event"},
    )

    final_record = [
        json.loads(line)
        for line in recording_path.read_text(encoding="utf-8").splitlines()
    ][-1]
    assert final_record["death_mismatch_detected"] is False
    assert final_record["death_mismatch_reason"] == "not_a_mismatch"


def test_survival_kernel_safe_death_is_detected_and_snapshotted(tmp_path):
    recording_path = tmp_path / "recording.jsonl"
    state = _runtime_state(tmp_path)
    state["recording_session"] = {
        "path": recording_path,
        "started_at": "now",
        "source": "bot_control",
        "recording_source": "auto",
        "mode": "compact",
        "frames_written": 0,
    }

    append_recording_record(
        state,
        raw_data={
            "my_snake": {"id": "me", "x": 100, "y": 100, "mass": 10},
            "snakes": [],
            "foods": [],
            "browser_raw_enemy_snake_count": 0,
        },
        decision={
            "controller_architecture": "survival_kernel",
            "survival_kernel_enabled": True,
            "survival_pressure_level": "safe",
            "survival_raw_hazard_active": False,
            "survival_raw_hazard_pressure_level": "safe",
            "survival_model_safe_but_raw_danger": False,
            "survival_selected_reachable": True,
            "survival_selected_source": "open_arc",
            "survival_min_selected_clearance": 19248.8,
            "survival_nearest_raw_body_clearance": None,
            "survival_nearest_raw_head_clearance": None,
            "survival_nearest_perceived_body_clearance": 1551.5,
            "survival_nearest_perceived_head_clearance": None,
            "survival_candidate_count": 52,
            "survival_safe_candidate_count": 52,
            "survival_reachable_candidate_count": 11,
            "active_threat_count": 0,
            "visible_snake_count": 0,
        },
        action=None,
    )
    append_recording_record(
        state,
        raw_data={"my_snake": None, "snakes": [], "foods": [], "session_event_type": "death"},
        decision=None,
        action=None,
        event={"type": "death", "reason": "death_event"},
    )

    final_record = [
        json.loads(line)
        for line in recording_path.read_text(encoding="utf-8").splitlines()
    ][-1]
    assert final_record["death_mismatch_detected"] is True
    assert final_record["death_mismatch_reason"] == "survival_raw_snakes_missing_before_death"
    assert final_record["death_mismatch_previous_model_pressure"] == "safe"
    assert final_record["death_previous_survival_kernel_enabled"] is True
    assert final_record["death_previous_survival_pressure_level"] == "safe"
    assert final_record["death_previous_survival_raw_hazard_active"] is False
    assert final_record["death_previous_survival_selected_reachable"] is True
    assert final_record["death_previous_survival_selected_source"] == "open_arc"
    assert final_record["death_previous_survival_min_selected_clearance"] == 19248.8
    assert final_record["death_previous_survival_candidate_count"] == 52
    assert final_record["death_previous_survival_safe_candidate_count"] == 52
    assert final_record["death_previous_survival_reachable_candidate_count"] == 11


def test_survival_kernel_known_pressure_death_is_not_model_safe_mismatch(tmp_path):
    recording_path = tmp_path / "recording.jsonl"
    state = _runtime_state(tmp_path)
    state["recording_session"] = {
        "path": recording_path,
        "started_at": "now",
        "source": "bot_control",
        "recording_source": "auto",
        "mode": "compact",
        "frames_written": 0,
    }

    append_recording_record(
        state,
        raw_data={
            "my_snake": {"id": "me", "x": 100, "y": 100, "mass": 10},
            "snakes": [{"id": "enemy"}],
            "foods": [],
            "browser_raw_enemy_snake_count": 1,
        },
        decision={
            "controller_architecture": "survival_kernel",
            "survival_kernel_enabled": True,
            "survival_pressure_level": "danger",
            "survival_raw_hazard_active": True,
            "survival_raw_hazard_pressure_level": "danger",
            "survival_model_safe_but_raw_danger": False,
            "survival_selected_reachable": True,
            "active_threat_count": 1,
            "visible_snake_count": 1,
        },
        action=None,
    )
    append_recording_record(
        state,
        raw_data={"my_snake": None, "snakes": [], "foods": [], "session_event_type": "death"},
        decision=None,
        action=None,
        event={"type": "death", "reason": "death_event"},
    )

    final_record = [
        json.loads(line)
        for line in recording_path.read_text(encoding="utf-8").splitlines()
    ][-1]
    assert final_record["death_mismatch_detected"] is False
    assert final_record["death_mismatch_reason"] == "not_a_mismatch"


def test_repeated_stale_normal_bot_frames_do_not_stop_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")

    first = finalize_auto_recording_if_needed(state, frame)
    second = finalize_auto_recording_if_needed(state, frame)

    assert first is None
    assert second is None
    assert state["recording_session"] is not None


def test_low_motion_alone_does_not_trigger_stale_playable_timeout(tmp_path, monkeypatch):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    clock = [1000.0]

    def fake_time() -> float:
        return clock[0]

    monkeypatch.setattr("sandbox.extension_bridge.bot_bridge.time.time", fake_time)
    results = []
    for index in range(90):
        frame = _playable_frame("auto-1")
        frame["browser_game_time"] = 1000.0 + index
        frame["browser_slither_x"] = 10.0
        frame["browser_slither_y"] = 20.0
        frame["my_snake"]["x"] = 10.0
        frame["my_snake"]["y"] = 20.0
        clock[0] += 0.1
        results.append(finalize_auto_recording_if_needed(state, frame))

    assert all(result is None for result in results)
    assert state["recording_session"] is not None
    assert state["recording_low_motion_frames"] >= 60
    assert state["recording_stale_playable_timeout_active"] is False


def test_mass_unchanged_alone_does_not_trigger_stale_playable_timeout(tmp_path, monkeypatch):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    clock = [1000.0]

    def fake_time() -> float:
        return clock[0]

    monkeypatch.setattr("sandbox.extension_bridge.bot_bridge.time.time", fake_time)
    results = []
    for index in range(90):
        frame = _playable_frame("auto-1")
        frame["browser_game_time"] = 1000.0 + index
        frame["browser_slither_x"] = 10.0 + index
        frame["my_snake"]["x"] = 10.0 + index
        clock[0] += 0.1
        results.append(finalize_auto_recording_if_needed(state, frame))

    assert all(result is None for result in results)
    assert state["recording_session"] is not None
    assert state["recording_mass_unchanged_frames"] >= 60
    assert state["recording_stale_playable_timeout_active"] is False


def test_persistent_playable_lifecycle_inconsistency_triggers_stale_timeout(tmp_path, monkeypatch):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    clock = [1000.0]

    def fake_time() -> float:
        return clock[0]

    monkeypatch.setattr("sandbox.extension_bridge.bot_bridge.time.time", fake_time)
    results = []
    for index in range(61):
        frame = _stale_playable_frame(index, "auto-1")
        frame["browser_ui_play_or_lastscore_visible"] = True
        clock[0] += 0.1
        results.append(finalize_auto_recording_if_needed(state, frame))

    assert all(result is None for result in results[:60])
    result = results[-1]
    assert result is not None
    assert result["reason"] == "stale_playable_session_timeout"
    records = [
        json.loads(line)
        for line in Path(result["path"]).read_text(encoding="utf-8").splitlines()
    ]
    final_record = records[-1]
    assert final_record["event"]["type"] == "session_end"
    assert final_record["event"]["reason"] == "stale_playable_session_timeout"
    assert final_record["recording_stop_reason"] == "stale_playable_session_timeout"
    assert final_record["recording_stale_playable_timeout_active"] is True
    assert final_record["recording_stale_playable_score"] >= 3
    assert "game_time_stale" in final_record["recording_stale_playable_reason"]
    assert "play_or_lastscore_visible" in final_record["recording_stale_playable_reason"]
    assert final_record["event"]["recording_stale_playable_timeout_active"] is True
    assert final_record["event"]["recording_stale_playable_frame_count"] >= 60
    assert final_record["browser_ui_play_or_lastscore_visible"] is True
    assert final_record["browser_game_socket_ready_state"] == 1
    assert final_record["browser_game_connected"] is True
    assert final_record["browser_slither_alive_amt"] == 1.0
    assert final_record["browser_slither_dead_amt"] == 0.0


def test_death_event_finalizes_before_stale_playable_timeout(tmp_path, monkeypatch):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    monkeypatch.setattr("sandbox.extension_bridge.bot_bridge.time.time", lambda: 1000.0)
    for index in range(59):
        frame = _stale_playable_frame(index, "auto-1")
        frame["browser_ui_play_or_lastscore_visible"] = True
        assert finalize_auto_recording_if_needed(state, frame) is None

    death_frame = _stale_playable_frame(60, "auto-1")
    death_frame["session_event_type"] = "death"
    result = finalize_auto_recording_if_needed(state, death_frame)

    assert result is not None
    assert result["reason"] == "death_event"


def test_dead_mtm_active_finalizes_before_stale_playable_timeout(tmp_path, monkeypatch):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    monkeypatch.setattr("sandbox.extension_bridge.bot_bridge.time.time", lambda: 1000.0)
    for index in range(59):
        frame = _stale_playable_frame(index, "auto-1")
        frame["browser_ui_play_or_lastscore_visible"] = True
        assert finalize_auto_recording_if_needed(state, frame) is None

    dead_mtm_frame = _stale_playable_frame(60, "auto-1")
    dead_mtm_frame["game_dead_mtm_active"] = True
    result = finalize_auto_recording_if_needed(state, dead_mtm_frame)

    assert result is not None
    assert result["reason"] == "dead_mtm_active"


def test_geometry_risk_telemetry_alone_does_not_stop_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")

    result = finalize_auto_recording_if_needed(
        state,
        frame,
        decision={
            "geometry_foundation_collision_imminent": True,
            "geometry_foundation_no_safe_candidate": True,
            "geometry_foundation_effective_total_clearance": -12.0,
            "geometry_foundation_clearance_pressure_level": "collision",
        },
    )

    assert result is None
    assert state["recording_session"] is not None


def test_start_screen_session_event_finalizes_auto_recording(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = {
        "client_runtime": {"recording_protocol_version": 2},
        "my_snake": None,
        "snakes": [],
        "foods": [],
        "session_event_type": "start_screen",
        "start_screen_visible": True,
        "login_visible": True,
        "my_snake_present": False,
    }

    result = finalize_auto_recording_if_needed(state, frame)

    assert result is not None
    assert result["reason"] == "start_screen"
    record = json.loads(Path(result["path"]).read_text(encoding="utf-8").strip())
    assert record["browser_session_event_type"] == "start_screen"
    assert record["browser_start_screen_visible"] is True
    assert record["browser_login_visible"] is True


def test_start_screen_visible_finalizes_when_my_snake_present_false(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = {
        "client_runtime": {"recording_protocol_version": 2},
        "my_snake": {"id": "auto-1", "dead": False, "alive": True, "playing": True},
        "snakes": [],
        "foods": [],
        "start_screen_visible": True,
        "my_snake_present": False,
    }

    result = finalize_auto_recording_if_needed(state, frame)

    assert result is not None
    assert result["reason"] == "start_screen"


def test_start_screen_does_not_finalize_when_playable_snake_present(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")
    frame["session_event_type"] = "start_screen"
    frame["start_screen_visible"] = True
    frame["login_visible"] = True

    result = finalize_auto_recording_if_needed(state, frame)

    assert result is None
    assert state["recording_session"] is not None
    assert state["recording_enabled"] is True
    assert state["recording_start_screen_candidate"] is True
    assert state["recording_start_screen_stop_suppressed"] is True
    assert state["recording_start_screen_stop_suppression_reason"] == "playable_snake_present"
    assert state["recording_start_screen_suppressed_frame_count"] == 1
    assert state["recording_start_screen_stale_timeout_active"] is False


def test_start_screen_suppression_diagnostics_are_returned_and_recorded(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")
    frame["session_event_type"] = "start_screen"
    frame["start_screen_visible"] = True

    assert finalize_auto_recording_if_needed(state, frame) is None
    response = recording_response_fields(state)
    assert response["recording_start_screen_candidate"] is True
    assert response["recording_start_screen_stop_suppressed"] is True
    assert response["recording_start_screen_stop_suppression_reason"] == "playable_snake_present"
    assert response["recording_start_screen_suppressed_frame_count"] == 1
    assert response["recording_start_screen_stale_timeout_active"] is False
    assert response["recording_start_screen_stale_timeout_reason"] is None

    append_recording_record(state, raw_data=frame, decision=None, action=None)
    record = json.loads(Path(state["recording_session"]["path"]).read_text(encoding="utf-8").strip())
    assert record["recording_start_screen_candidate"] is True
    assert record["recording_start_screen_stop_suppressed"] is True
    assert record["recording_start_screen_stop_suppression_reason"] == "playable_snake_present"
    assert record["recording_start_screen_suppressed_frame_count"] == 1
    assert record["recording_start_screen_suppressed_elapsed"] is not None
    assert record["recording_start_screen_stale_timeout_active"] is False
    assert record["recording_start_screen_stale_timeout_reason"] is None


def test_start_screen_finalizes_when_playing_false(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")
    frame["session_event_type"] = "start_screen"
    frame["start_screen_visible"] = True
    frame["playing"] = False

    result = finalize_auto_recording_if_needed(state, frame)

    assert result is not None
    assert result["reason"] == "start_screen"


def test_start_screen_finalizes_when_dead_mtm_active(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")
    frame["session_event_type"] = "start_screen"
    frame["start_screen_visible"] = True
    frame["game_dead_mtm_active"] = True

    result = finalize_auto_recording_if_needed(state, frame)

    assert result is not None
    assert result["reason"] == "dead_mtm_active"


def test_repeated_playable_start_screen_frames_keep_single_auto_recording_open(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    first_session = state["recording_session"]
    frame = _playable_frame("auto-1")
    frame["session_event_type"] = "start_screen"
    frame["start_screen_visible"] = True

    results = [finalize_auto_recording_if_needed(state, frame) for _ in range(5)]
    started_again = start_auto_recording_if_needed(state, _playable_frame("auto-1"))

    assert results == [None, None, None, None, None]
    assert started_again is False
    assert state["recording_session"] is first_session
    assert state["recording_enabled"] is True


def test_repeated_playable_start_screen_frames_below_timeout_remain_suppressed(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")
    frame["session_event_type"] = "start_screen"
    frame["start_screen_visible"] = True

    results = [finalize_auto_recording_if_needed(state, frame) for _ in range(30)]

    assert all(result is None for result in results)
    assert state["recording_session"] is not None
    assert state["recording_start_screen_suppressed_frame_count"] == 30
    assert state["recording_start_screen_stale_timeout_active"] is False


def test_repeated_playable_start_screen_frames_above_timeout_finalize(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    frame = _playable_frame("auto-1")
    frame["session_event_type"] = "start_screen"
    frame["start_screen_visible"] = True

    results = [finalize_auto_recording_if_needed(state, frame) for _ in range(31)]

    assert all(result is None for result in results[:30])
    result = results[-1]
    assert result is not None
    assert result["reason"] == "start_screen_stale_playable_timeout"
    assert state["recording_session"] is None
    records = [
        json.loads(line)
        for line in Path(result["path"]).read_text(encoding="utf-8").splitlines()
    ]
    final_record = records[-1]
    assert final_record["event"]["type"] == "session_end"
    assert final_record["event"]["reason"] == "start_screen_stale_playable_timeout"
    assert final_record["recording_stop_reason"] == "start_screen_stale_playable_timeout"
    assert final_record["recording_start_screen_suppressed_frame_count"] == 31
    assert final_record["recording_start_screen_suppressed_elapsed"] is not None
    assert final_record["recording_start_screen_stale_timeout_active"] is True
    assert (
        final_record["recording_start_screen_stale_timeout_reason"]
        == "start_screen_stale_playable_timeout"
    )
    assert final_record["event"]["recording_start_screen_suppressed_frame_count"] == 31
    assert final_record["event"]["recording_start_screen_stale_timeout_active"] is True


def test_death_event_finalizes_before_start_screen_stale_timeout(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    stale_frame = _playable_frame("auto-1")
    stale_frame["session_event_type"] = "start_screen"
    stale_frame["start_screen_visible"] = True
    for _ in range(30):
        assert finalize_auto_recording_if_needed(state, stale_frame) is None

    death_frame = _playable_frame("auto-1")
    death_frame["session_event_type"] = "death"
    result = finalize_auto_recording_if_needed(state, death_frame)

    assert result is not None
    assert result["reason"] == "death_event"
    final_record = [
        json.loads(line)
        for line in Path(result["path"]).read_text(encoding="utf-8").splitlines()
    ][-1]
    assert final_record["event"]["reason"] == "death_event"
    assert final_record["recording_start_screen_stale_timeout_active"] is False


def test_new_auto_recording_resets_start_screen_suppression_counters(tmp_path):
    state = _runtime_state(tmp_path)
    start_auto_recording_if_needed(state, _playable_frame("auto-1"))
    stale_frame = _playable_frame("auto-1")
    stale_frame["session_event_type"] = "start_screen"
    stale_frame["start_screen_visible"] = True
    for _ in range(5):
        assert finalize_auto_recording_if_needed(state, stale_frame) is None
    finalize_active_auto_recording(state, reason="extension_disconnected")

    started = start_auto_recording_if_needed(state, _playable_frame("auto-2"))

    assert started is True
    assert state["recording_start_screen_candidate"] is False
    assert state["recording_start_screen_stop_suppressed"] is False
    assert state["recording_start_screen_suppressed_frame_count"] == 0
    assert state["recording_start_screen_suppressed_elapsed"] is None
    assert state["recording_start_screen_stale_timeout_active"] is False
    assert state["recording_start_screen_stale_timeout_reason"] is None


def test_bridge_source_contains_start_screen_suppression_log_string():
    source = _source()

    assert "Auto recording start-screen stop suppressed" in source
    assert "start_screen_stale_playable_timeout" in source
    assert "stale start-screen suppression timed out" in source


def test_repeated_recording_false_packets_do_not_finalize_repeatedly(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    first = set_recording_enabled(state, False, source="bot_control")
    second = set_recording_enabled(state, False, source="bot_control")

    assert first is not None
    assert second is None
    assert state["recording_enabled"] is False
    assert state["recording_session"] is None


def test_manual_recording_stop_closes_open_session_even_if_flag_is_false(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    session = state["recording_session"]
    assert isinstance(session, dict)
    state["recording_enabled"] = False

    result = set_recording_enabled(state, False, source="bot_control")

    assert result is not None
    assert result["path"] == str(session["path"])
    assert result["reason"] == "manual_stop"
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


def test_recording_control_requires_explicit_manual_recording_toggle():
    assert is_explicit_recording_control({
        "control_event": "manual_recording_toggle",
        "control": {"recording_enabled": False},
        "my_snake": {"id": 1},
        "snakes": [],
        "foods": [],
    }) is True
    assert is_explicit_recording_control({
        "control_event": "behavior_mode_toggle",
        "control": {"recording_enabled": False},
    }) is False
    assert is_explicit_recording_control({
        "control": {"recording_enabled": False},
    }) is False


def test_bridge_source_auto_recording_finalizes_session_end():
    source = _source()
    handler_block = source[source.index("if is_explicit_recording_control(data):"):]

    assert "client_reports_recording_disabled" not in source
    assert "client_recording_disabled" not in source
    assert "death_inferred" not in handler_block
    assert "stop_reason=\"manual_stop\"" in handler_block
    assert "finalize_auto_recording_if_needed" in handler_block
    assert '"death_event"' in source
    assert '"snake_id_changed"' in source
    assert '"my_snake_missing"' in source
    assert '"my_snake_dead"' in source
    assert '"my_snake_alive_false"' in source
    assert '"playing_false"' in source


def test_bridge_source_skips_normal_flow_after_hard_auto_stop():
    source = _source()
    hard_stop_block = source[source.index("auto_stop_result = finalize_auto_recording_if_needed"):]
    hard_stop_block = hard_stop_block[: hard_stop_block.index("auto_started = start_auto_recording_if_needed")]

    assert "await websocket.send(json.dumps(response))" in hard_stop_block
    assert "continue" in hard_stop_block
    assert "my_snake_data = data.get(\"my_snake\")" not in hard_stop_block


def test_bridge_requires_versioned_recording_protocol():
    assert client_recording_protocol_version({
        "client_runtime": {"recording_protocol_version": 2},
    }) == 2
    assert has_supported_recording_protocol({
        "client_runtime": {"recording_protocol_version": 2},
    }) is True
    assert has_supported_recording_protocol({
        "client_runtime": {"recording_protocol_version": 1},
    }) is False
    assert has_supported_recording_protocol({
        "control": {"recording_enabled": True},
    }) is False


def test_bridge_source_rejects_stale_runtime_before_recording_or_control():
    source = _source()

    stale_check = source[source.index("if not has_supported_recording_protocol(data):"):]
    assert source.index("if not has_supported_recording_protocol(data):") < source.index(
        "if is_explicit_recording_control(data):"
    )
    assert "stale extension runtime" in stale_check
    assert "recording_error" in stale_check
    assert "await websocket.send(json.dumps(response))" in stale_check
    assert "continue" in stale_check
    assert "C:\\dev\\slither_extension\\inject.js" in source
    assert 'data.get("control_event") == "manual_recording_toggle"' in source


def test_bridge_echoes_control_event_id_for_manual_recording_ack():
    source = _source()

    assert 'response["control_event_id"] = data.get("control_event_id")' in source


def test_bridge_logs_manual_recording_toggle_receipts():
    source = _source()

    assert "Manual recording toggle received:" in source
    assert "Manual recording stop requested, but no active session was open." in source


def test_bridge_logs_auto_recording_lifecycle():
    source = _source()

    assert "Auto recording:" in source
    assert "Auto recording start trigger:" in source
    assert "Auto session recording started:" in source
    assert "Auto recording hard stop detected:" in source
    assert "reason=extension_disconnected" in source
    assert "reason=bridge_shutdown" in source
    assert "Auto session recording finished:" in source
    assert "liveness fields missing while auto recording active" in source


def test_bridge_response_source_includes_recording_diagnostics():
    source = _source()

    assert '"recording_source"' in source
    assert '"recording_started"' in source
    assert '"recording_stopped"' in source
    assert '"recording_stop_reason"' in source
    assert '"recording_snake_id"' in source
    assert '"browser_playing"' in source
    assert '"browser_alive"' in source
    assert '"browser_dead"' in source
    assert '"browser_my_snake_present"' in source
    assert '"browser_payload_has_liveness"' in source
    assert '"recording_start_screen_suppressed_frame_count"' in source
    assert '"recording_start_screen_suppressed_elapsed"' in source
    assert '"recording_start_screen_stale_timeout_active"' in source
    assert '"recording_start_screen_stale_timeout_reason"' in source


def test_recording_session_creates_empty_file_on_start(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    session = state["recording_session"]

    assert isinstance(session, dict)
    assert Path(session["path"]).exists()


def test_manual_recording_stop_preserves_session_file(tmp_path):
    state = _runtime_state(tmp_path)

    set_recording_enabled(state, True, source="bot_control")
    session = state["recording_session"]
    assert isinstance(session, dict)
    path = Path(session["path"])

    result = set_recording_enabled(state, False, source="bot_control", stop_reason="manual_stop")

    assert result is not None
    assert path.exists()
    assert result["path"] == str(path)
    assert state["recording_session"] is None


def test_snake_payload_preserves_live_scale_body_facts():
    snake = snake_from_browser_payload(
        {
            "id": "player-live",
            "x": 4010.0,
            "y": 4020.0,
            "angle": 1.25,
            "mass": 42.0,
            "sc": 1.75,
            "sct": 64,
            "fam": 0.5,
            "playing": True,
            "trail": [{"x": 4000.0, "y": 4000.0}],
        },
        map_radius=4000.0,
        default_id=1,
        is_player=True,
    )

    assert snake.scale == 1.75
    assert snake.body_part_count == 64.0
    assert snake.fractional_body == 0.5
    assert snake.playing is True
    assert snake.mass == 42.0
    assert len(snake.segments) == 1


def test_missing_live_scale_body_facts_are_safe():
    snake = snake_from_browser_payload(
        {"id": "enemy", "x": 10.0, "y": 20.0},
        map_radius=0.0,
        default_id=2,
    )

    assert snake.scale is None
    assert snake.body_part_count is None
    assert snake.fractional_body is None
    assert snake.playing is None


def test_dead_enemies_are_filtered_after_preserving_live_facts():
    enemies = enemy_snakes_from_browser_payloads(
        [
            {"id": "alive", "x": 10.0, "y": 0.0, "sc": 1.2, "sct": 25, "fam": 0.1},
            {"id": "dead", "x": 20.0, "y": 0.0, "sc": 2.2, "dead": True},
        ],
        map_radius=0.0,
    )

    assert len(enemies) == 1
    assert enemies[0].scale == 1.2
    assert enemies[0].body_part_count == 25.0
    assert enemies[0].fractional_body == 0.1


def test_prey_motion_fields_are_preserved_on_food_item():
    food = food_from_browser_payload(
        {
            "x": 4100.0,
            "y": 4200.0,
            "value": 7.0,
            "ang": 0.5,
            "wang": 0.75,
            "speed": 6.5,
            "source_type": "prey",
            "is_prey": True,
        },
        map_radius=4000.0,
    )

    assert food.x == 100.0
    assert food.y == 200.0
    assert food.value == 7.0
    assert food.source_type == "prey"
    assert food.is_prey is True
    assert food.angle == 0.5
    assert food.wanted_heading == 0.75
    assert food.speed == 6.5


def test_injected_payload_captures_live_facts_and_excludes_player_from_enemies():
    source = _inject_source()

    assert "sc: finiteNumberOrNull(window.slither.sc)" in source
    assert "sct: finiteNumberOrNull(window.slither.sct)" in source
    assert "fam: finiteNumberOrNull(window.slither.fam)" in source
    assert "playing: typeof window.playing === 'boolean' ? window.playing : null" in source
    assert "sc: finiteNumberOrNull(s.sc)" in source
    assert "sct: finiteNumberOrNull(s.sct)" in source
    assert "fam: finiteNumberOrNull(s.fam)" in source
    assert "if (!s || s === window.slither) continue;" in source


def test_compact_record_flattens_remaining_safety_gate_fields_from_top_level():
    record = _build_compact_record(
        source="bot_control",
        raw_data={"my_snake": {"id": 1}, "snakes": [], "foods": []},
        decision={
            "nearest_head_clearance": 18.0,
            "controller_architecture": "geometry_foundation",
            "geometry_foundation_enabled": True,
            "geometry_foundation_selected_heading": 1.25,
            "geometry_foundation_selected_score": 900.0,
            "geometry_foundation_selected_reason": "survive",
            "geometry_foundation_survival_score": 820.0,
            "geometry_foundation_intent_score": 40.0,
            "geometry_foundation_turn_cost_score": -10.0,
            "geometry_foundation_min_body_clearance": 42.0,
            "geometry_foundation_min_head_clearance": 64.0,
            "geometry_foundation_min_boundary_clearance": 1500.0,
            "geometry_foundation_min_total_clearance": 42.0,
            "geometry_foundation_clearance_trend": 8.0,
            "geometry_foundation_collision_imminent": False,
            "geometry_foundation_current_body_clearance": 44.0,
            "geometry_foundation_current_head_clearance": 66.0,
            "geometry_foundation_current_boundary_clearance": 1510.0,
            "geometry_foundation_current_total_clearance": 44.0,
            "geometry_foundation_current_clearance_included": True,
            "geometry_foundation_effective_body_clearance": 40.0,
            "geometry_foundation_effective_head_clearance": 60.0,
            "geometry_foundation_effective_boundary_clearance": 1500.0,
            "geometry_foundation_effective_total_clearance": 40.0,
            "geometry_foundation_clearance_model_delta": -2.0,
            "geometry_foundation_legacy_body_clearance_used": True,
            "geometry_foundation_legacy_head_clearance_used": False,
            "geometry_foundation_effective_clearance_source": "legacy_body",
            "geometry_foundation_clearance_pressure_level": "caution",
            "geometry_foundation_raw_hazard_active": True,
            "geometry_foundation_raw_hazard_pressure_level": "danger",
            "geometry_foundation_raw_hazard_source": "raw_body",
            "geometry_foundation_raw_hazard_body_clearance": 24.0,
            "geometry_foundation_raw_hazard_head_clearance": 120.0,
            "geometry_foundation_raw_hazard_effective_clearance": 24.0,
            "geometry_foundation_raw_hazard_overrode_model_safe": True,
            "geometry_foundation_model_safe_but_raw_danger": True,
            "geometry_foundation_pre_caution_squeeze_active": True,
            "geometry_foundation_pre_caution_squeeze_reason": "safe_body_clearance_collapsing_no_escape_candidates",
            "geometry_foundation_pre_caution_negative_body_delta_frames": 3,
            "geometry_foundation_pre_caution_negative_total_delta_frames": 2,
            "geometry_foundation_clearance_collapse_rate": -8.0,
            "geometry_foundation_escape_generation_expanded": True,
            "geometry_foundation_escape_generation_reason": "pre_caution_squeeze",
            "geometry_foundation_selected_candidate_source": "open_arc",
            "geometry_foundation_selected_candidate_was_expanded": True,
            "geometry_foundation_selected_candidate_was_open_arc": True,
            "geometry_foundation_normal_candidate_count": 50,
            "geometry_foundation_expanded_candidate_count": 86,
            "geometry_foundation_relative_escape_candidate_count": 3,
            "geometry_foundation_selected_relative_escape": True,
            "geometry_foundation_expanded_best_bucket": "worsening",
            "geometry_foundation_expanded_best_relative_body_delta": 6.0,
            "geometry_foundation_expanded_best_relative_total_delta": 5.0,
            "geometry_foundation_open_arc_candidate_bucket": "flat",
            "geometry_foundation_open_arc_promotion_active": True,
            "geometry_foundation_expanded_candidate_promoted": False,
            "geometry_foundation_expanded_escape_candidate_count": 4,
            "geometry_foundation_expanded_strong_escape_candidate_count": 1,
            "geometry_foundation_open_arc_escape_heading": 0.75,
            "geometry_foundation_open_arc_escape_used": True,
            "geometry_foundation_no_safe_candidate": False,
            "geometry_foundation_emergency_selection_reason": None,
            "geometry_foundation_observed_movement_heading": 1.0,
            "geometry_foundation_selected_vs_observed_heading_error": None,
            "geometry_foundation_selected_heading_reachable": None,
            "geometry_foundation_turn_lag_pressure": None,
            "geometry_foundation_turn_limited_heading": 1.1,
            "geometry_foundation_effective_command_heading": 1.1,
            "geometry_foundation_heading_error_from_observed": 0.25,
            "geometry_foundation_heading_error_from_current": 0.35,
            "geometry_foundation_max_reachable_turn": 0.6,
            "geometry_foundation_reachable_within_horizon": True,
            "geometry_foundation_turn_lag_penalty": 0.0,
            "geometry_foundation_enemy_intent_enabled": True,
            "geometry_foundation_enemy_wang_blend": 0.3,
            "geometry_foundation_enemy_head_intercept_risk": 0.75,
            "geometry_foundation_enemy_head_intercept_penalty": 1350.0,
            "geometry_foundation_enemy_head_intercept_count": 1,
            "geometry_foundation_enemy_head_closing_count": 1,
            "geometry_foundation_max_enemy_turn_intent_angle": 0.4,
            "geometry_foundation_enemy_prediction_source": "ang_wang_speed",
            "geometry_foundation_pressure_escape_bucket": "strong_escape",
            "geometry_foundation_selected_escape_bucket": "strong_escape",
            "geometry_foundation_pressure_escape_score": 2990.0,
            "geometry_foundation_near_term_body_clearance_delta": 32.0,
            "geometry_foundation_near_term_total_clearance_delta": 24.0,
            "geometry_foundation_body_escape_candidate_count": 3,
            "geometry_foundation_strong_escape_candidate_count": 2,
            "geometry_foundation_reachable_candidate_count": 3,
            "geometry_foundation_reachability_limited": True,
            "geometry_foundation_least_bad_reachability_used": False,
            "geometry_foundation_previous_selected_heading": 1.0,
            "geometry_foundation_selected_heading_delta": 0.25,
            "geometry_foundation_heading_flip_suppressed": False,
            "geometry_foundation_heading_flip_reason": None,
            "geometry_foundation_rejected_count": 1,
            "geometry_foundation_post_invariant_heading": 1.25,
            "geometry_foundation_invariant_overridden": False,
            "geometry_foundation_invariant_reason": None,
            "geometry_foundation_fallback_materially_safer": False,
            "geometry_foundation_selected_boost_requested": True,
            "geometry_foundation_selected_boost_allowed": False,
            "geometry_foundation_boost_safety_reason": "boost_mass_reserve",
            "geometry_foundation_final_boost": False,
            "geometry_foundation_boost_denied": True,
            "geometry_foundation_boost_denial_reason": "boost_safety_rejected",
            "legacy_controller_enabled_for_telemetry": True,
            "legacy_strategy_mode": "shadow_target",
            "legacy_requested_heading": 0.25,
            "legacy_final_heading": 0.5,
            "legacy_safety_gate_reason": "projected_collision",
            "geometry_vs_legacy_heading_delta": 0.75,
            "geometry_vs_legacy_score_delta": 180.0,
            "geometry_foundation_top_candidates": [
                {
                    "heading": 1.25,
                    "boost": False,
                    "min_body_clearance": 42.0,
                    "min_head_clearance": 64.0,
                    "min_boundary_clearance": 1500.0,
                    "min_total_clearance": 42.0,
                    "clearance_trend": 8.0,
                    "collision_imminent": False,
                    "current_body_clearance": 44.0,
                    "current_head_clearance": 66.0,
                    "current_boundary_clearance": 1510.0,
                    "current_total_clearance": 44.0,
                    "current_clearance_included": True,
                    "effective_body_clearance": 40.0,
                    "effective_head_clearance": 60.0,
                    "effective_boundary_clearance": 1500.0,
                    "effective_total_clearance": 40.0,
                    "clearance_model_delta": -2.0,
                    "legacy_body_clearance_used": True,
                    "legacy_head_clearance_used": False,
                    "effective_clearance_source": "legacy_body",
                    "clearance_pressure_level": "caution",
                    "observed_movement_heading": 1.0,
                    "turn_limited_heading": 1.1,
                    "effective_command_heading": 1.1,
                    "heading_error_from_observed": 0.25,
                    "heading_error_from_current": 0.35,
                    "max_reachable_turn": 0.6,
                    "reachable_within_horizon": True,
                    "turn_lag_penalty": 0.0,
                    "turn_lag_pressure": "safe",
                    "enemy_head_intercept_risk": 0.75,
                    "pressure_escape_bucket": "strong_escape",
                    "near_term_body_clearance_delta": 32.0,
                    "near_term_total_clearance_delta": 24.0,
                    "relative_body_clearance_delta": 6.0,
                    "relative_total_clearance_delta": 5.0,
                    "relative_escape": True,
                    "candidate_source": "open_arc",
                    "candidate_was_expanded": True,
                    "candidate_was_open_arc": True,
                    "survival_score": 820.0,
                    "intent_score": 40.0,
                    "turn_cost_score": -10.0,
                    "total_score": 900.0,
                    "rejection_reason": None,
                },
                {"heading": 0.0},
                {"heading": 0.5},
                {"heading": 1.0},
                {"heading": 1.5},
                {"heading": 2.0},
            ],
            "requested_heading_risk": 1.5,
            "final_heading_risk": 0.25,
            "fallback_materially_safer": False,
            "tactical_collision_chain_length": 3,
            "projected_collision_chain_length": 2,
            "shadow_abort_active": True,
            "shadow_abort_reason": "projected_chain_negative_body_clearance",
            "shadow_abort_cooldown_remaining": 30,
            "shadow_abort_trigger_chain_length": 12,
            "shadow_abort_projected_chain_threshold": 12,
            "shadow_abort_high_risk_projected_chain_threshold": 3,
            "unified_scorer_selected_heading": 1.5,
            "unified_scorer_selected_score": 400.0,
            "unified_scorer_current_score": 200.0,
            "unified_scorer_requested_score": 100.0,
            "unified_scorer_final_score": 150.0,
            "unified_scorer_agrees_with_final": False,
            "unified_scorer_best_reason": "negative_body_clearance",
            "unified_scorer_override_active": True,
            "unified_scorer_override_reason": "negative_body_clearance",
            "unified_scorer_score_delta": 250.0,
            "unified_scorer_original_final_heading": 0.5,
            "unified_scorer_applied_heading": 1.5,
            "unified_scorer_override_frames_count": 4,
            "unified_scorer_negative_clearance_override_active": True,
            "unified_scorer_projected_body_clearance_improvement": 3.25,
            "unified_scorer_negative_clearance_score_margin": 20.0,
            "unified_scorer_min_projected_clearance_improvement": 1.5,
            "legacy_requested_heading": 0.25,
            "legacy_final_heading": 0.5,
            "geometry_controller_authority_enabled": False,
            "geometry_selected_heading": 1.25,
            "geometry_selected_score": 720.0,
            "geometry_agrees_with_legacy_final": False,
            "geometry_score_delta_vs_legacy_final": 80.0,
            "geometry_selected_reason": "radar_body",
            "geometry_swept_selected_min_clearance": 42.0,
            "geometry_swept_selected_body_clearance": 42.0,
            "geometry_swept_selected_head_clearance": 64.0,
            "geometry_swept_selected_boundary_clearance": 1500.0,
            "geometry_swept_selected_clearance_trend": 8.0,
            "geometry_swept_selected_collision_imminent": False,
            "geometry_swept_legacy_min_clearance": 12.0,
            "geometry_swept_legacy_clearance_trend": -6.0,
            "geometry_swept_score_delta_vs_legacy": 80.0,
            "geometry_radar_clearance_disagreement": True,
            "nearest_scale_body_clearance": 12.0,
            "nearest_scale_head_clearance": 18.0,
            "scale_body_clearance_delta_vs_current": -3.0,
            "scale_head_clearance_delta_vs_current": -2.0,
            "geometry_open_sector_count": 20,
            "geometry_blocked_sector_count": 12,
            "geometry_open_fraction": 0.625,
            "geometry_surround_pressure": 0.375,
            "geometry_largest_open_arc_deg": 180.0,
            "geometry_largest_open_arc_center": 1.0,
            "geometry_current_heading_in_open_arc": True,
            "geometry_requested_heading_in_open_arc": True,
            "geometry_final_heading_in_open_arc": False,
            "geometry_radar_open_distance_selected": 900.0,
            "geometry_radar_open_distance_requested": 300.0,
            "geometry_radar_open_distance_final": 450.0,
            "geometry_radar_best_heading": 1.25,
            "geometry_radar_best_open_distance": 900.0,
            "geometry_selected_boost_allowed": False,
            "geometry_selected_boost_reason": "not_requested",
            "geometry_top_candidates": [
                {
                    "heading": 1.25,
                    "score": 720.0,
                    "reason": "radar_body",
                    "min_projected_body_clearance": 42.0,
                    "min_projected_head_clearance": 64.0,
                    "clearance_trend": 8.0,
                    "swept_min_body_clearance": 42.0,
                    "swept_min_head_clearance": 64.0,
                    "swept_min_boundary_clearance": 1500.0,
                    "swept_min_total_clearance": 42.0,
                    "swept_clearance_trend": 8.0,
                    "swept_collision_imminent": False,
                    "swept_recovery_score": 0.2,
                    "radar_open_but_swept_blocked": True,
                    "radar_open_distance": 900.0,
                    "angular_sector_blocked": False,
                    "open_arc_alignment_score": 0.9,
                    "boundary_forward_distance": 1500.0,
                    "turn_cost": 0.2,
                },
            ],
            "unified_scorer_candidate_count": 35,
            "unified_scorer_heading_span": 6.08,
            "unified_scorer_top_heading_span": 1.57,
            "unified_scorer_unique_top_headings": 3,
            "unified_scorer_score_spread": 900.0,
            "unified_scorer_clearance_score_spread": 1.25,
            "unified_scorer_turn_cost_spread": 3.14,
            "unified_scorer_top_candidates": [
                {
                    "heading": 1.5,
                    "total_score": 400.0,
                    "body_clearance_score": 0.2,
                    "head_clearance_score": 0.1,
                    "projected_collision_score": 0.0,
                    "open_space_score": 1.0,
                    "boundary_score": 1.0,
                    "turn_cost_penalty": 0.2,
                    "collision_chain_penalty": 16.0,
                    "nearest_body_clearance": 36.0,
                    "nearest_head_clearance": 18.0,
                    "min_projected_body_clearance": 48.0,
                    "min_projected_head_clearance": 24.0,
                    "trajectory_clearance_score": 0.3,
                    "collision_risk": 0.0,
                    "enemy_head_intercept_risk": 0.0,
                    "reason": None,
                },
                {"heading": 1.0, "total_score": 350.0},
                {"heading": 2.0, "total_score": 300.0},
                {"heading": 3.0, "total_score": 250.0},
            ],
            "requested_heading_quality": {"collision_risk": 1.0},
            "final_heading_quality": {"collision_risk": 0.0},
            "safetygate_fallback_quality": {"materially_safer": False},
        },
        action=None,
    )

    assert record["nearest_head_clearance"] == 18.0
    assert record["controller_architecture"] == "geometry_foundation"
    assert record["geometry_foundation_enabled"] is True
    assert record["geometry_foundation_selected_heading"] == 1.25
    assert record["geometry_foundation_selected_score"] == 900.0
    assert record["geometry_foundation_min_total_clearance"] == 42.0
    assert record["geometry_foundation_collision_imminent"] is False
    assert record["geometry_foundation_current_body_clearance"] == 44.0
    assert record["geometry_foundation_current_head_clearance"] == 66.0
    assert record["geometry_foundation_current_total_clearance"] == 44.0
    assert record["geometry_foundation_current_clearance_included"] is True
    assert record["geometry_foundation_effective_body_clearance"] == 40.0
    assert record["geometry_foundation_effective_head_clearance"] == 60.0
    assert record["geometry_foundation_effective_total_clearance"] == 40.0
    assert record["geometry_foundation_clearance_model_delta"] == -2.0
    assert record["geometry_foundation_legacy_body_clearance_used"] is True
    assert record["geometry_foundation_legacy_head_clearance_used"] is False
    assert record["geometry_foundation_effective_clearance_source"] == "legacy_body"
    assert record["geometry_foundation_clearance_pressure_level"] == "caution"
    assert record["geometry_foundation_raw_hazard_active"] is True
    assert record["geometry_foundation_raw_hazard_pressure_level"] == "danger"
    assert record["geometry_foundation_raw_hazard_source"] == "raw_body"
    assert record["geometry_foundation_raw_hazard_body_clearance"] == 24.0
    assert record["geometry_foundation_raw_hazard_head_clearance"] == 120.0
    assert record["geometry_foundation_raw_hazard_effective_clearance"] == 24.0
    assert record["geometry_foundation_raw_hazard_overrode_model_safe"] is True
    assert record["geometry_foundation_model_safe_but_raw_danger"] is True
    assert record["geometry_foundation_pre_caution_squeeze_active"] is True
    assert record["geometry_foundation_pre_caution_squeeze_reason"] == "safe_body_clearance_collapsing_no_escape_candidates"
    assert record["geometry_foundation_pre_caution_negative_body_delta_frames"] == 3
    assert record["geometry_foundation_pre_caution_negative_total_delta_frames"] == 2
    assert record["geometry_foundation_clearance_collapse_rate"] == -8.0
    assert record["geometry_foundation_escape_generation_expanded"] is True
    assert record["geometry_foundation_escape_generation_reason"] == "pre_caution_squeeze"
    assert record["geometry_foundation_selected_candidate_source"] == "open_arc"
    assert record["geometry_foundation_selected_candidate_was_expanded"] is True
    assert record["geometry_foundation_selected_candidate_was_open_arc"] is True
    assert record["geometry_foundation_normal_candidate_count"] == 50
    assert record["geometry_foundation_expanded_candidate_count"] == 86
    assert record["geometry_foundation_relative_escape_candidate_count"] == 3
    assert record["geometry_foundation_selected_relative_escape"] is True
    assert record["geometry_foundation_expanded_best_bucket"] == "worsening"
    assert record["geometry_foundation_expanded_best_relative_body_delta"] == 6.0
    assert record["geometry_foundation_expanded_best_relative_total_delta"] == 5.0
    assert record["geometry_foundation_open_arc_candidate_bucket"] == "flat"
    assert record["geometry_foundation_open_arc_promotion_active"] is True
    assert record["geometry_foundation_expanded_candidate_promoted"] is False
    assert record["geometry_foundation_expanded_escape_candidate_count"] == 4
    assert record["geometry_foundation_expanded_strong_escape_candidate_count"] == 1
    assert record["geometry_foundation_open_arc_escape_heading"] == 0.75
    assert record["geometry_foundation_open_arc_escape_used"] is True
    assert record["geometry_foundation_no_safe_candidate"] is False
    assert record["geometry_foundation_observed_movement_heading"] == 1.0
    assert record["geometry_foundation_selected_vs_observed_heading_error"] is None
    assert record["geometry_foundation_selected_heading_reachable"] is None
    assert record["geometry_foundation_turn_lag_pressure"] is None
    assert record["geometry_foundation_turn_limited_heading"] == 1.1
    assert record["geometry_foundation_effective_command_heading"] == 1.1
    assert record["geometry_foundation_heading_error_from_observed"] == 0.25
    assert record["geometry_foundation_heading_error_from_current"] == 0.35
    assert record["geometry_foundation_max_reachable_turn"] == 0.6
    assert record["geometry_foundation_reachable_within_horizon"] is True
    assert record["geometry_foundation_turn_lag_penalty"] == 0.0
    assert record["geometry_foundation_enemy_intent_enabled"] is True
    assert record["geometry_foundation_enemy_wang_blend"] == 0.3
    assert record["geometry_foundation_enemy_head_intercept_risk"] == 0.75
    assert record["geometry_foundation_enemy_head_intercept_penalty"] == 1350.0
    assert record["geometry_foundation_enemy_head_intercept_count"] == 1
    assert record["geometry_foundation_enemy_head_closing_count"] == 1
    assert record["geometry_foundation_max_enemy_turn_intent_angle"] == 0.4
    assert record["geometry_foundation_enemy_prediction_source"] == "ang_wang_speed"
    assert record["geometry_foundation_pressure_escape_bucket"] == "strong_escape"
    assert record["geometry_foundation_selected_escape_bucket"] == "strong_escape"
    assert record["geometry_foundation_pressure_escape_score"] == 2990.0
    assert record["geometry_foundation_near_term_body_clearance_delta"] == 32.0
    assert record["geometry_foundation_near_term_total_clearance_delta"] == 24.0
    assert record["geometry_foundation_body_escape_candidate_count"] == 3
    assert record["geometry_foundation_strong_escape_candidate_count"] == 2
    assert record["geometry_foundation_reachable_candidate_count"] == 3
    assert record["geometry_foundation_reachability_limited"] is True
    assert record["geometry_foundation_least_bad_reachability_used"] is False
    assert record["geometry_foundation_previous_selected_heading"] == 1.0
    assert record["geometry_foundation_selected_heading_delta"] == 0.25
    assert record["geometry_foundation_heading_flip_suppressed"] is False
    assert record["geometry_foundation_heading_flip_reason"] is None
    assert record["geometry_foundation_rejected_count"] == 1
    assert record["geometry_foundation_post_invariant_heading"] == 1.25
    assert record["geometry_foundation_invariant_overridden"] is False
    assert record["geometry_foundation_fallback_materially_safer"] is False
    assert record["geometry_foundation_selected_boost_requested"] is True
    assert record["geometry_foundation_selected_boost_allowed"] is False
    assert record["geometry_foundation_boost_safety_reason"] == "boost_mass_reserve"
    assert record["geometry_foundation_final_boost"] is False
    assert record["geometry_foundation_boost_denied"] is True
    assert record["geometry_foundation_boost_denial_reason"] == "boost_safety_rejected"
    assert record["legacy_controller_enabled_for_telemetry"] is True
    assert record["legacy_strategy_mode"] == "shadow_target"
    assert record["legacy_safety_gate_reason"] == "projected_collision"
    assert record["geometry_vs_legacy_heading_delta"] == 0.75
    assert record["geometry_vs_legacy_score_delta"] == 180.0
    assert len(record["geometry_foundation_top_candidates"]) == 5
    assert record["geometry_foundation_top_candidates"][0]["min_total_clearance"] == 42.0
    assert record["geometry_foundation_top_candidates"][0]["current_total_clearance"] == 44.0
    assert record["geometry_foundation_top_candidates"][0]["current_clearance_included"] is True
    assert record["geometry_foundation_top_candidates"][0]["effective_total_clearance"] == 40.0
    assert record["geometry_foundation_top_candidates"][0]["effective_clearance_source"] == "legacy_body"
    assert record["geometry_foundation_top_candidates"][0]["reachable_within_horizon"] is True
    assert record["geometry_foundation_top_candidates"][0]["turn_lag_pressure"] == "safe"
    assert record["geometry_foundation_top_candidates"][0]["enemy_head_intercept_risk"] == 0.75
    assert record["geometry_foundation_top_candidates"][0]["pressure_escape_bucket"] == "strong_escape"
    assert record["geometry_foundation_top_candidates"][0]["near_term_body_clearance_delta"] == 32.0
    assert record["geometry_foundation_top_candidates"][0]["relative_escape"] is True
    assert record["geometry_foundation_top_candidates"][0]["candidate_source"] == "open_arc"
    assert record["geometry_foundation_top_candidates"][0]["candidate_was_expanded"] is True
    assert record["geometry_foundation_top_candidates"][0]["candidate_was_open_arc"] is True
    assert record["requested_heading_risk"] == 1.5
    assert record["final_heading_risk"] == 0.25
    assert record["fallback_materially_safer"] is False
    assert record["tactical_collision_chain_length"] == 3
    assert record["projected_collision_chain_length"] == 2
    assert record["shadow_abort_active"] is True
    assert record["shadow_abort_reason"] == "projected_chain_negative_body_clearance"
    assert record["shadow_abort_cooldown_remaining"] == 30
    assert record["shadow_abort_trigger_chain_length"] == 12
    assert record["shadow_abort_projected_chain_threshold"] == 12
    assert record["shadow_abort_high_risk_projected_chain_threshold"] == 3
    assert record["unified_scorer_selected_heading"] == 1.5
    assert record["unified_scorer_selected_score"] == 400.0
    assert record["unified_scorer_current_score"] == 200.0
    assert record["unified_scorer_requested_score"] == 100.0
    assert record["unified_scorer_final_score"] == 150.0
    assert record["unified_scorer_agrees_with_final"] is False
    assert record["unified_scorer_best_reason"] == "negative_body_clearance"
    assert record["unified_scorer_override_active"] is True
    assert record["unified_scorer_override_reason"] == "negative_body_clearance"
    assert record["unified_scorer_score_delta"] == 250.0
    assert record["unified_scorer_original_final_heading"] == 0.5
    assert record["unified_scorer_applied_heading"] == 1.5
    assert record["unified_scorer_override_frames_count"] == 4
    assert record["unified_scorer_negative_clearance_override_active"] is True
    assert record["unified_scorer_projected_body_clearance_improvement"] == 3.25
    assert record["unified_scorer_negative_clearance_score_margin"] == 20.0
    assert record["unified_scorer_min_projected_clearance_improvement"] == 1.5
    assert record["legacy_requested_heading"] == 0.25
    assert record["legacy_final_heading"] == 0.5
    assert record["geometry_controller_authority_enabled"] is False
    assert record["geometry_selected_heading"] == 1.25
    assert record["geometry_selected_score"] == 720.0
    assert record["geometry_agrees_with_legacy_final"] is False
    assert record["geometry_score_delta_vs_legacy_final"] == 80.0
    assert record["geometry_selected_reason"] == "radar_body"
    assert record["geometry_swept_selected_min_clearance"] == 42.0
    assert record["geometry_swept_selected_body_clearance"] == 42.0
    assert record["geometry_swept_selected_head_clearance"] == 64.0
    assert record["geometry_swept_selected_boundary_clearance"] == 1500.0
    assert record["geometry_swept_selected_clearance_trend"] == 8.0
    assert record["geometry_swept_selected_collision_imminent"] is False
    assert record["geometry_swept_legacy_min_clearance"] == 12.0
    assert record["geometry_swept_legacy_clearance_trend"] == -6.0
    assert record["geometry_swept_score_delta_vs_legacy"] == 80.0
    assert record["geometry_radar_clearance_disagreement"] is True
    assert record["nearest_scale_body_clearance"] == 12.0
    assert record["nearest_scale_head_clearance"] == 18.0
    assert record["scale_body_clearance_delta_vs_current"] == -3.0
    assert record["scale_head_clearance_delta_vs_current"] == -2.0
    assert record["geometry_open_sector_count"] == 20
    assert record["geometry_blocked_sector_count"] == 12
    assert record["geometry_open_fraction"] == 0.625
    assert record["geometry_surround_pressure"] == 0.375
    assert record["geometry_largest_open_arc_deg"] == 180.0
    assert record["geometry_largest_open_arc_center"] == 1.0
    assert record["geometry_current_heading_in_open_arc"] is True
    assert record["geometry_requested_heading_in_open_arc"] is True
    assert record["geometry_final_heading_in_open_arc"] is False
    assert record["geometry_radar_open_distance_selected"] == 900.0
    assert record["geometry_radar_open_distance_requested"] == 300.0
    assert record["geometry_radar_open_distance_final"] == 450.0
    assert record["geometry_radar_best_heading"] == 1.25
    assert record["geometry_radar_best_open_distance"] == 900.0
    assert record["geometry_selected_boost_allowed"] is False
    assert record["geometry_selected_boost_reason"] == "not_requested"
    assert record["geometry_top_candidates"][0]["radar_open_distance"] == 900.0
    assert record["geometry_top_candidates"][0]["swept_min_total_clearance"] == 42.0
    assert record["geometry_top_candidates"][0]["radar_open_but_swept_blocked"] is True
    assert record["unified_scorer_candidate_count"] == 35
    assert record["unified_scorer_heading_span"] == 6.08
    assert record["unified_scorer_top_heading_span"] == 1.57
    assert record["unified_scorer_unique_top_headings"] == 3
    assert record["unified_scorer_score_spread"] == 900.0
    assert record["unified_scorer_clearance_score_spread"] == 1.25
    assert record["unified_scorer_turn_cost_spread"] == 3.14
    assert len(record["unified_scorer_top_candidates"]) == 3
    assert record["unified_scorer_top_candidates"][0]["heading"] == 1.5
    assert record["unified_scorer_top_candidates"][0]["nearest_body_clearance"] == 36.0
    assert record["unified_scorer_top_candidates"][0]["min_projected_body_clearance"] == 48.0
    assert record["unified_scorer_top_candidates"][0]["trajectory_clearance_score"] == 0.3


def test_compact_record_flattens_safety_gate_fields_from_nested_quality_fallbacks():
    record = _build_compact_record(
        source="bot_control",
        raw_data={"my_snake": {"id": 1}, "snakes": [], "foods": []},
        decision={
            "requested_heading_quality": {
                "collision_risk": 0.75,
                "nearest_head_clearance": 22.0,
            },
            "final_heading_quality": {
                "collision_risk": 0.25,
                "nearest_head_clearance": 30.0,
            },
            "safetygate_fallback_quality": {"materially_safer": True},
        },
        action=None,
    )

    assert record["nearest_head_clearance"] == 22.0
    assert record["requested_heading_risk"] == 0.75
    assert record["final_heading_risk"] == 0.25
    assert record["fallback_materially_safer"] is True
    assert "tactical_collision_chain_length" in record
    assert record["tactical_collision_chain_length"] is None


def test_compact_record_missing_quality_objects_keeps_flattened_keys_null():
    record = _build_compact_record(
        source="bot_control",
        raw_data={"my_snake": {"id": 1}, "snakes": [], "foods": []},
        decision={},
        action=None,
    )

    assert record["nearest_head_clearance"] is None
    assert record["requested_heading_risk"] is None
    assert record["final_heading_risk"] is None
    assert record["fallback_materially_safer"] is None
    assert record["tactical_collision_chain_length"] is None
    assert record["shadow_abort_active"] is None
    assert record["shadow_abort_reason"] is None
    assert record["shadow_abort_cooldown_remaining"] is None
    assert record["shadow_abort_trigger_chain_length"] is None
    assert record["shadow_abort_projected_chain_threshold"] is None
    assert record["shadow_abort_high_risk_projected_chain_threshold"] is None
    assert record["unified_scorer_selected_heading"] is None
    assert record["unified_scorer_selected_score"] is None
    assert record["unified_scorer_current_score"] is None
    assert record["unified_scorer_requested_score"] is None
    assert record["unified_scorer_final_score"] is None
    assert record["unified_scorer_agrees_with_final"] is None
    assert record["unified_scorer_best_reason"] is None
    assert record["unified_scorer_top_candidates"] == []
    assert record["unified_scorer_override_active"] is None
    assert record["unified_scorer_override_reason"] is None
    assert record["unified_scorer_score_delta"] is None
    assert record["unified_scorer_original_final_heading"] is None
    assert record["unified_scorer_applied_heading"] is None
    assert record["unified_scorer_override_frames_count"] is None
    assert record["unified_scorer_negative_clearance_override_active"] is None
    assert record["unified_scorer_projected_body_clearance_improvement"] is None
    assert record["unified_scorer_negative_clearance_score_margin"] is None
    assert record["unified_scorer_min_projected_clearance_improvement"] is None
    assert record["geometry_selected_heading"] is None
    assert record["geometry_top_candidates"] == []
    assert record["nearest_scale_body_clearance"] is None
    assert record["geometry_selected_boost_reason"] is None
    assert record["unified_scorer_candidate_count"] is None
    assert record["unified_scorer_heading_span"] is None
    assert record["unified_scorer_top_heading_span"] is None
    assert record["unified_scorer_unique_top_headings"] is None
    assert record["unified_scorer_score_spread"] is None
    assert record["unified_scorer_clearance_score_spread"] is None
    assert record["unified_scorer_turn_cost_spread"] is None
