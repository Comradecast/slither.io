from sandbox.tools.analyze_live_failures import classify


def test_analyze_live_failures_classifies_survival_safe_death_as_raw_missing():
    active = [{
        "snake_id": "me",
        "survival_kernel_enabled": True,
        "survival_pressure_level": "safe",
        "survival_raw_hazard_active": False,
        "survival_raw_hazard_pressure_level": "safe",
        "survival_selected_reachable": True,
        "active_threat_count": 0,
        "raw_enemy_snake_count": 0,
        "browser_raw_enemy_snake_count": 0,
        "visible_snake_count": 0,
    }]
    final = {
        "recording_stop_reason": "death_event",
        "browser_session_event_type": "death",
        "browser_game_dead_mtm_active": True,
    }

    assert classify([*active, final], active, final) == "survival_raw_missing_death"


def test_analyze_live_failures_classifies_survival_known_pressure_death():
    active = [{
        "snake_id": "me",
        "survival_kernel_enabled": True,
        "survival_pressure_level": "danger",
        "survival_raw_hazard_active": True,
        "survival_raw_hazard_pressure_level": "danger",
        "survival_selected_reachable": True,
        "active_threat_count": 1,
        "raw_enemy_snake_count": 1,
        "visible_snake_count": 1,
    }]
    final = {
        "recording_stop_reason": "death_event",
        "browser_session_event_type": "death",
    }

    assert classify([*active, final], active, final) == "survival_known_pressure_death"


def test_analyze_live_failures_preserves_existing_raw_missing_classification():
    active = [{
        "snake_id": "me",
        "geometry_foundation_clearance_pressure_level": "safe",
        "active_threat_count": 0,
        "raw_snake_count": 0,
        "visible_snake_count": 0,
    }]
    final = {
        "recording_stop_reason": "death_event",
        "browser_session_event_type": "death",
    }

    assert classify([*active, final], active, final) == "raw_missing_death"
