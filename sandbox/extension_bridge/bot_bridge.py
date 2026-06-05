from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

import websockets


logging.getLogger("websockets").setLevel(logging.CRITICAL)
logging.getLogger("websockets.server").setLevel(logging.CRITICAL)
logging.getLogger("websockets.asyncio.server").setLevel(logging.CRITICAL)

REQUIRED_RECORDING_PROTOCOL_VERSION = 2
START_SCREEN_SUPPRESSION_MAX_FRAMES = 30
START_SCREEN_SUPPRESSION_MAX_SECONDS = 2.0
STALE_PLAYABLE_MIN_FRAMES = 60
STALE_PLAYABLE_MIN_SECONDS = 3.0
STALE_PLAYABLE_SCORE_THRESHOLD = 3
AUTO_RECORDING_EXTENSION_DISCONNECTED_LOG_PREFIX = (
    "Auto recording hard stop detected: reason=extension_disconnected"
)
AUTO_RECORDING_BRIDGE_SHUTDOWN_LOG_PREFIX = (
    "Auto recording hard stop detected: reason=bridge_shutdown"
)
EXTENSION_RUNTIME_HINT = (
    r"C:\dev\slither_extension\inject.js or sandbox/extension_runtime/inject.js"
)


def resolve_repo_root() -> Path:
    configured = os.environ.get("SLITHER_BOT_REPO")
    candidates = []
    if configured:
        candidates.append(Path(configured))
    candidates.append(Path.cwd())

    for candidate in candidates:
        if (candidate / "sandbox").is_dir() and (candidate / "sandbox" / "config.py").exists():
            return candidate.resolve()
    raise RuntimeError(
        "Unable to resolve bot repo root. Launch from the target repo root or set SLITHER_BOT_REPO."
    )


REPO_ROOT = resolve_repo_root()
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

from sandbox.bot.controller import BotController
from sandbox.bot.raw_hazard import raw_hazard_from_browser_state
from sandbox.config import Config
from sandbox.food import FoodItem
from sandbox.snake import Snake
from sandbox.tools.live_run_manifest import (
    create_live_run_manifest,
    sanitize_path_part,
    update_live_run_manifest,
    utc_timestamp_iso,
    utc_timestamp_slug,
)
from sandbox.vector import Vector2


def create_runtime_state() -> dict[str, object]:
    run_label = os.environ.get("SLITHER_LIVE_RUN_LABEL")
    run_manifest = create_live_run_manifest(
        REPO_ROOT,
        label=run_label,
        bridge_script=__file__,
    )
    run_paths = run_manifest["paths"]
    return {
        "manifest": run_manifest,
        "manifest_path": Path(run_paths["manifest"]),
        "telemetry_path": Path(run_paths["telemetry"]),
        "repo_root": REPO_ROOT,
        "stats": {
            "messages_received": 0,
            "records_written": 0,
        },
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
        "behavior_mode": "normal",
        "active_client_id": None,
        "next_client_id": 0,
        "warned_unsupported_recording_clients": set(),
    }


def normalize_behavior_mode(value: object) -> str:
    return "shadow" if value == "shadow" else "normal"


def apply_runtime_behavior_mode(runtime_state: dict[str, object], requested_mode: object | None = None) -> str:
    if requested_mode in {"normal", "shadow"}:
        runtime_state["behavior_mode"] = requested_mode
    mode = normalize_behavior_mode(runtime_state.get("behavior_mode"))
    runtime_state["behavior_mode"] = mode
    Config.AI_BEHAVIOR_MODE = mode
    return mode


def activate_runtime_client(runtime_state: dict[str, object]) -> int:
    client_id = int(runtime_state.get("next_client_id", 0)) + 1
    runtime_state["next_client_id"] = client_id
    runtime_state["active_client_id"] = client_id
    return client_id


def is_active_runtime_client(runtime_state: dict[str, object], client_id: int) -> bool:
    return runtime_state.get("active_client_id") == client_id


def set_recording_enabled(
    runtime_state: dict[str, object],
    enabled: bool,
    *,
    source: str,
    stop_reason: str = "manual_stop",
) -> dict[str, object] | None:
    active_session = runtime_state.get("recording_session")
    if enabled and runtime_state.get("recording_enabled") is True:
        runtime_state["manual_recording_override"] = True
        if isinstance(active_session, dict):
            active_session["recording_source"] = "manual"
        return None
    if enabled:
        runtime_state["recording_enabled"] = True
        runtime_state["manual_recording_override"] = True
        start_recording_session(runtime_state, source=source, recording_source="manual")
        return None
    if runtime_state.get("recording_enabled") is False and not isinstance(active_session, dict):
        runtime_state["manual_recording_override"] = False
        return None
    runtime_state["recording_enabled"] = False
    runtime_state["manual_recording_override"] = False
    return finalize_recording_session(runtime_state, reason=stop_reason)


def is_explicit_recording_control(data: dict[str, object]) -> bool:
    control = data.get("control") if isinstance(data.get("control"), dict) else {}
    if "recording_enabled" not in control:
        return False
    return data.get("control_event") == "manual_recording_toggle"


def client_recording_protocol_version(data: dict[str, object]) -> int | None:
    runtime = data.get("client_runtime") if isinstance(data.get("client_runtime"), dict) else {}
    value = runtime.get("recording_protocol_version")
    if value is None:
        value = data.get("recording_protocol_version")
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def has_supported_recording_protocol(data: dict[str, object]) -> bool:
    version = client_recording_protocol_version(data)
    return version is not None and version >= REQUIRED_RECORDING_PROTOCOL_VERSION


def append_control_telemetry(
    telemetry_path: Path,
    run_id: object,
    data: dict[str, object],
) -> None:
    with telemetry_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "timestamp": time.time(),
            "run_id": run_id,
            "raw_data": data,
            "decision": None,
            "action": None,
            "event": {
                "type": "control",
                "control_event": data.get("control_event"),
                "control_event_id": data.get("control_event_id"),
                "recording_protocol_version": client_recording_protocol_version(data),
            },
        }) + "\n")


def runtime_decision_metadata(decision: dict[str, object] | None) -> dict[str, object] | None:
    if not isinstance(decision, dict):
        return None
    metadata = dict(decision)
    for key in (
        "shadow_target_id",
        "shadow_distance_error",
        "shadow_target_heading",
        "shadow_target_boosting",
    ):
        metadata.setdefault(key, None)
    return metadata


def finite_number_or_none(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def bool_or_none(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def apply_browser_snake_facts(snake: Snake, snake_data: dict[str, object]) -> Snake:
    snake.scale = finite_number_or_none(snake_data.get("sc"))
    snake.body_part_count = finite_number_or_none(snake_data.get("sct"))
    snake.fractional_body = finite_number_or_none(snake_data.get("fam"))
    snake.playing = bool_or_none(snake_data.get("playing"))
    return snake


def snake_from_browser_payload(
    snake_data: dict[str, object],
    *,
    map_radius: float,
    default_id: int,
    is_player: bool = False,
) -> Snake:
    snake_id = hash(snake_data.get("id", default_id)) % 1000000
    snake = Snake(
        snake_id,
        float(snake_data["x"]) - map_radius,
        float(snake_data["y"]) - map_radius,
        finite_number_or_none(snake_data.get("angle")) or 0.0,
    )
    snake.wang = finite_number_or_none(snake_data.get("wang"))
    if snake.wang is None:
        snake.wang = snake.angle
    snake.mass = finite_number_or_none(snake_data.get("mass")) or 10.0
    snake.radius = Config.BASE_RADIUS + (snake.mass * 0.05)
    snake.is_dead = bool(snake_data.get("dead", False))
    if snake.is_dead:
        snake.alive = False
    apply_browser_snake_facts(snake, snake_data)
    if not is_player and "playing" not in snake_data:
        snake.playing = None

    trail_data = snake_data.get("trail", [])
    if isinstance(trail_data, list):
        trail = []
        for point in trail_data:
            if not isinstance(point, dict):
                continue
            x = finite_number_or_none(point.get("x"))
            y = finite_number_or_none(point.get("y"))
            if x is None or y is None:
                continue
            trail.append(Vector2(x - map_radius, y - map_radius))
        snake.trail = deque(trail)
        snake.segments = list(snake.trail)
    return snake


def food_from_browser_payload(food_data: dict[str, object], *, map_radius: float) -> FoodItem:
    source_type = food_data.get("source_type")
    is_prey = food_data.get("is_prey") is True
    if source_type not in {"food", "prey"}:
        source_type = "prey" if is_prey else "food"
    return FoodItem(
        float(food_data["x"]) - map_radius,
        float(food_data["y"]) - map_radius,
        finite_number_or_none(food_data.get("value")) or 1.0,
        source_type=source_type,
        is_prey=is_prey,
        angle=finite_number_or_none(food_data.get("ang")),
        wanted_heading=finite_number_or_none(food_data.get("wang")),
        speed=finite_number_or_none(food_data.get("speed")),
    )


def enemy_snakes_from_browser_payloads(
    snakes_data: object,
    *,
    map_radius: float,
) -> list[Snake]:
    if not isinstance(snakes_data, list):
        return []
    enemies: list[Snake] = []
    for snake_data in snakes_data:
        if not isinstance(snake_data, dict):
            continue
        enemy = snake_from_browser_payload(
            snake_data,
            map_radius=map_radius,
            default_id=2,
        )
        if not enemy.is_dead:
            enemies.append(enemy)
    return enemies


def session_recordings_dir(repo_root: Path) -> Path:
    return repo_root / "reports" / "session_recordings"


def recording_mode_from_env() -> str:
    mode = str(os.environ.get("SLITHER_RECORDING_MODE", "compact")).strip().lower()
    return "full" if mode == "full" else "compact"


def unique_recording_path(recordings_dir: Path, filename: str) -> Path:
    candidate = recordings_dir / filename
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    counter = 2
    while True:
        candidate = recordings_dir / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def start_recording_session(
    runtime_state: dict[str, object],
    *,
    source: str,
    mode: str | None = None,
    recording_source: str | None = None,
) -> dict[str, object]:
    active = runtime_state.get("recording_session")
    if isinstance(active, dict):
        return active

    repo_root = runtime_state.get("repo_root")
    if not isinstance(repo_root, Path):
        repo_root = REPO_ROOT
    recordings_dir = session_recordings_dir(repo_root)
    recordings_dir.mkdir(parents=True, exist_ok=True)
    timestamp = utc_timestamp_slug()
    source_slug = sanitize_path_part(source)
    recording_path = unique_recording_path(
        recordings_dir,
        f"{timestamp}_{source_slug}_recording.jsonl",
    )
    recording_mode = "full" if mode == "full" else recording_mode_from_env()
    session = {
        "path": recording_path,
        "started_at": utc_timestamp_iso(),
        "source": source,
        "recording_source": recording_source or source,
        "mode": recording_mode,
        "frames_written": 0,
    }
    runtime_state["recording_session"] = session
    runtime_state["last_recording_result"] = None
    runtime_state["recording_snake_id"] = None
    runtime_state["recording_previous_active_compact"] = None
    reset_start_screen_suppression(runtime_state)
    reset_stale_playable_watchdog(runtime_state)
    recording_path.touch(exist_ok=True)
    if recording_source != "auto":
        print(f"Started session recording: {recording_path}")
    return session


def _compact_heading_quality(quality: object) -> dict[str, object] | None:
    if not isinstance(quality, dict):
        return None
    return {
        "open_space_score": quality.get("open_space_score"),
        "collision_risk": quality.get("collision_risk"),
        "collision_threat_distance": quality.get("collision_threat_distance"),
        "collision_lateral_offset": quality.get("collision_lateral_offset"),
        "enemy_head_intercept_risk": quality.get("enemy_head_intercept_risk"),
        "enemy_head_intercept_time": quality.get("enemy_head_intercept_time"),
        "enemy_head_intercept_distance": quality.get("enemy_head_intercept_distance"),
        "tactical_lookahead_risk": quality.get("tactical_lookahead_risk"),
        "nearest_body_clearance": quality.get("nearest_body_clearance"),
        "nearest_head_clearance": quality.get("nearest_head_clearance"),
        "body_clearance": quality.get("body_clearance"),
        "min_clearance": quality.get("min_clearance"),
        "collision_count": quality.get("collision_count"),
        "boundary_forward_distance": quality.get("boundary_forward_distance"),
        "quality_score": quality.get("quality_score"),
    }


def _compact_fallback_quality(quality: object) -> dict[str, object] | None:
    if not isinstance(quality, dict):
        return None
    return {
        "better_than_requested": quality.get("better_than_requested"),
        "materially_safer": quality.get("materially_safer"),
        "requested_heading": quality.get("requested_heading"),
        "fallback_heading": quality.get("fallback_heading"),
        "requested_risk": quality.get("requested_risk"),
        "fallback_risk": quality.get("fallback_risk"),
        "risk_delta": quality.get("risk_delta"),
        "body_clearance_delta": quality.get("body_clearance_delta"),
        "min_clearance_delta": quality.get("min_clearance_delta"),
        "collision_risk_delta": quality.get("collision_risk_delta"),
        "collision_count_delta": quality.get("collision_count_delta"),
        "quality_score_delta": quality.get("quality_score_delta"),
        "reason": quality.get("reason"),
    }


def _compact_unified_candidates(candidates: object) -> list[dict[str, object]]:
    if not isinstance(candidates, list):
        return []
    compact_candidates = []
    for candidate in candidates[:3]:
        if not isinstance(candidate, dict):
            continue
        compact_candidates.append({
            "heading": candidate.get("heading"),
            "total_score": candidate.get("total_score"),
            "body_clearance_score": candidate.get("body_clearance_score"),
            "head_clearance_score": candidate.get("head_clearance_score"),
            "projected_collision_score": candidate.get("projected_collision_score"),
            "open_space_score": candidate.get("open_space_score"),
            "boundary_score": candidate.get("boundary_score"),
            "turn_cost_penalty": candidate.get("turn_cost_penalty"),
            "collision_chain_penalty": candidate.get("collision_chain_penalty"),
            "nearest_body_clearance": candidate.get("nearest_body_clearance"),
            "nearest_head_clearance": candidate.get("nearest_head_clearance"),
            "min_projected_body_clearance": candidate.get("min_projected_body_clearance"),
            "min_projected_head_clearance": candidate.get("min_projected_head_clearance"),
            "trajectory_clearance_score": candidate.get("trajectory_clearance_score"),
            "collision_risk": candidate.get("collision_risk"),
            "enemy_head_intercept_risk": candidate.get("enemy_head_intercept_risk"),
            "reason": candidate.get("reason"),
        })
    return compact_candidates


def _compact_geometry_candidates(candidates: object) -> list[dict[str, object]]:
    if not isinstance(candidates, list):
        return []
    compact_candidates = []
    for candidate in candidates[:3]:
        if not isinstance(candidate, dict):
            continue
        compact_candidates.append({
            "heading": candidate.get("heading"),
            "score": candidate.get("score"),
            "reason": candidate.get("reason"),
            "min_projected_body_clearance": candidate.get("min_projected_body_clearance"),
            "min_projected_head_clearance": candidate.get("min_projected_head_clearance"),
            "clearance_trend": candidate.get("clearance_trend"),
            "swept_min_body_clearance": candidate.get("swept_min_body_clearance"),
            "swept_min_head_clearance": candidate.get("swept_min_head_clearance"),
            "swept_min_boundary_clearance": candidate.get("swept_min_boundary_clearance"),
            "swept_min_total_clearance": candidate.get("swept_min_total_clearance"),
            "swept_clearance_trend": candidate.get("swept_clearance_trend"),
            "swept_collision_imminent": candidate.get("swept_collision_imminent"),
            "swept_recovery_score": candidate.get("swept_recovery_score"),
            "radar_open_but_swept_blocked": candidate.get("radar_open_but_swept_blocked"),
            "radar_open_distance": candidate.get("radar_open_distance"),
            "angular_sector_blocked": candidate.get("angular_sector_blocked"),
            "open_arc_alignment_score": candidate.get("open_arc_alignment_score"),
            "boundary_forward_distance": candidate.get("boundary_forward_distance"),
            "turn_cost": candidate.get("turn_cost"),
        })
    return compact_candidates


def _compact_geometry_foundation_candidates(candidates: object) -> list[dict[str, object]]:
    if not isinstance(candidates, list):
        return []
    compact_candidates = []
    for candidate in candidates[:5]:
        if not isinstance(candidate, dict):
            continue
        compact_candidates.append({
            "heading": candidate.get("heading"),
            "boost": candidate.get("boost"),
            "min_body_clearance": candidate.get("min_body_clearance"),
            "min_head_clearance": candidate.get("min_head_clearance"),
            "min_boundary_clearance": candidate.get("min_boundary_clearance"),
            "min_total_clearance": candidate.get("min_total_clearance"),
            "clearance_trend": candidate.get("clearance_trend"),
            "collision_imminent": candidate.get("collision_imminent"),
            "current_body_clearance": candidate.get("current_body_clearance"),
            "current_head_clearance": candidate.get("current_head_clearance"),
            "current_boundary_clearance": candidate.get("current_boundary_clearance"),
            "current_total_clearance": candidate.get("current_total_clearance"),
            "current_clearance_included": candidate.get("current_clearance_included"),
            "effective_body_clearance": candidate.get("effective_body_clearance"),
            "effective_head_clearance": candidate.get("effective_head_clearance"),
            "effective_boundary_clearance": candidate.get("effective_boundary_clearance"),
            "effective_total_clearance": candidate.get("effective_total_clearance"),
            "clearance_model_delta": candidate.get("clearance_model_delta"),
            "legacy_body_clearance_used": candidate.get("legacy_body_clearance_used"),
            "legacy_head_clearance_used": candidate.get("legacy_head_clearance_used"),
            "effective_clearance_source": candidate.get("effective_clearance_source"),
            "clearance_pressure_level": candidate.get("clearance_pressure_level"),
            "observed_movement_heading": candidate.get("observed_movement_heading"),
            "turn_limited_heading": candidate.get("turn_limited_heading"),
            "effective_command_heading": candidate.get("effective_command_heading"),
            "heading_error_from_observed": candidate.get("heading_error_from_observed"),
            "heading_error_from_current": candidate.get("heading_error_from_current"),
            "max_reachable_turn": candidate.get("max_reachable_turn"),
            "reachable_within_horizon": candidate.get("reachable_within_horizon"),
            "turn_lag_penalty": candidate.get("turn_lag_penalty"),
            "turn_lag_pressure": candidate.get("turn_lag_pressure"),
            "survival_score": candidate.get("survival_score"),
            "intent_score": candidate.get("intent_score"),
            "turn_cost_score": candidate.get("turn_cost_score"),
            "total_score": candidate.get("total_score"),
            "rejection_reason": candidate.get("rejection_reason"),
            "enemy_head_intercept_risk": candidate.get("enemy_head_intercept_risk"),
            "enemy_head_intercept_penalty": candidate.get("enemy_head_intercept_penalty"),
            "enemy_head_intercept_count": candidate.get("enemy_head_intercept_count"),
            "enemy_head_closing_count": candidate.get("enemy_head_closing_count"),
            "max_enemy_turn_intent_angle": candidate.get("max_enemy_turn_intent_angle"),
            "enemy_prediction_source": candidate.get("enemy_prediction_source"),
            "pressure_escape_bucket": candidate.get("pressure_escape_bucket"),
            "pressure_escape_score": candidate.get("pressure_escape_score"),
            "near_term_body_clearance_delta": candidate.get("near_term_body_clearance_delta"),
            "near_term_total_clearance_delta": candidate.get("near_term_total_clearance_delta"),
            "relative_body_clearance_delta": candidate.get("relative_body_clearance_delta"),
            "relative_total_clearance_delta": candidate.get("relative_total_clearance_delta"),
            "relative_escape": candidate.get("relative_escape"),
            "candidate_source": candidate.get("candidate_source"),
            "candidate_was_expanded": candidate.get("candidate_was_expanded"),
            "candidate_was_open_arc": candidate.get("candidate_was_open_arc"),
        })
    return compact_candidates


def _compact_survival_candidates(candidates: object) -> list[dict[str, object]]:
    if not isinstance(candidates, list):
        return []
    compact_candidates = []
    for candidate in candidates[:5]:
        if not isinstance(candidate, dict):
            continue
        compact_candidates.append({
            "heading": candidate.get("heading"),
            "source": candidate.get("source"),
            "reachable": candidate.get("reachable"),
            "rejection_reason": candidate.get("rejection_reason"),
            "min_clearance": candidate.get("min_clearance"),
            "body_clearance": candidate.get("body_clearance"),
            "head_clearance": candidate.get("head_clearance"),
            "boundary_clearance": candidate.get("boundary_clearance"),
            "open_space_score": candidate.get("open_space_score"),
            "trap_risk_score": candidate.get("trap_risk_score"),
            "head_intercept_risk": candidate.get("head_intercept_risk"),
            "food_score": candidate.get("food_score"),
            "score": candidate.get("score"),
        })
    return compact_candidates


def _dict_get(value: object, key: str) -> object | None:
    return value.get(key) if isinstance(value, dict) else None


def _first_not_none(*values: object) -> object | None:
    for value in values:
        if value is not None:
            return value
    return None


def _bool_or_none(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _finite_or_none_from_mapping(value: object, key: str) -> float | None:
    if not isinstance(value, dict):
        return None
    return finite_number_or_none(value.get(key))


def browser_raw_visibility_diagnostics(data: dict[str, object]) -> dict[str, object]:
    keys = (
        "browser_raw_snake_count",
        "browser_raw_enemy_snake_count",
        "browser_raw_snake_with_trail_count",
        "browser_raw_enemy_trail_point_count",
        "browser_raw_enemy_head_count",
        "browser_raw_enemy_with_render_position_count",
        "browser_raw_enemy_with_scale_count",
        "browser_raw_enemy_with_speed_count",
        "browser_nearest_raw_enemy_head_distance",
        "browser_nearest_raw_enemy_body_distance",
        "browser_nearest_raw_enemy_id",
        "browser_nearest_raw_enemy_body_id",
        "browser_nearest_raw_enemy_body_point_count",
        "browser_nearest_raw_enemy_body_distance_source",
        "browser_nearest_raw_enemy_head_render_distance",
        "browser_nearest_raw_enemy_body_render_distance",
    )
    return {key: data.get(key) for key in keys}


def compact_drop_diagnostics(
    *,
    raw_data: dict[str, object],
    decision: dict[str, object] | None,
    snakes: list[object],
) -> dict[str, object]:
    decision_dict = decision if isinstance(decision, dict) else {}
    raw_enemy_count = _first_not_none(
        finite_number_or_none(raw_data.get("browser_raw_enemy_snake_count")),
        len(snakes),
    )
    visible_count = finite_number_or_none(decision_dict.get("visible_snake_count"))
    perception_count = _first_not_none(
        finite_number_or_none(decision_dict.get("perception_processed_enemy_count")),
        visible_count,
    )
    active_count = finite_number_or_none(decision_dict.get("active_threat_count"))
    return {
        "raw_enemy_snake_count": raw_enemy_count,
        "perception_enemy_snake_count": perception_count,
        "raw_to_visible_snake_drop_count": (
            max(0, int(raw_enemy_count) - int(visible_count))
            if raw_enemy_count is not None and visible_count is not None
            else None
        ),
        "visible_to_perception_snake_drop_count": (
            max(0, int(visible_count) - int(perception_count))
            if visible_count is not None and perception_count is not None
            else None
        ),
        "perception_to_threat_drop_count": (
            max(0, int(perception_count) - int(active_count))
            if perception_count is not None and active_count is not None
            else None
        ),
        "raw_to_threat_drop_count": (
            max(0, int(raw_enemy_count) - int(active_count))
            if raw_enemy_count is not None and active_count is not None
            else None
        ),
        "raw_snake_drop_missing_id_count": decision_dict.get("raw_snake_drop_missing_id_count"),
        "raw_snake_drop_self_count": decision_dict.get("raw_snake_drop_self_count"),
        "raw_snake_drop_dead_count": decision_dict.get("raw_snake_drop_dead_count"),
        "raw_snake_drop_missing_position_count": decision_dict.get("raw_snake_drop_missing_position_count"),
        "raw_snake_drop_missing_trail_count": decision_dict.get("raw_snake_drop_missing_trail_count"),
        "raw_snake_drop_out_of_range_count": decision_dict.get("raw_snake_drop_out_of_range_count"),
        "raw_snake_drop_small_far_body_count": decision_dict.get("raw_snake_drop_small_far_body_count"),
        "raw_snake_drop_unknown_reason_count": (
            max(0, int(raw_enemy_count) - int(perception_count))
            if raw_enemy_count is not None and perception_count is not None
            else None
        ),
    }


def death_mismatch_diagnostics(previous: object, event: object) -> dict[str, object]:
    base = {
        "death_mismatch_detected": False,
        "death_mismatch_reason": "not_a_mismatch",
        "death_mismatch_browser_death_signal": None,
        "death_mismatch_previous_model_pressure": None,
        "death_mismatch_previous_active_threat_count": None,
        "death_mismatch_previous_raw_enemy_count": None,
        "death_mismatch_previous_nearest_raw_enemy_distance": None,
        "death_mismatch_previous_nearest_perceived_enemy_distance": None,
    }
    if not isinstance(event, dict) or event.get("type") not in {"death", "death_inferred", "session_end"}:
        return base
    if not isinstance(previous, dict):
        base.update({
            "death_mismatch_detected": True,
            "death_mismatch_reason": "raw_snakes_missing_before_death",
            "death_mismatch_browser_death_signal": event.get("type"),
        })
        return base

    survival_enabled = previous.get("survival_kernel_enabled") is True
    pressure = (
        previous.get("survival_pressure_level")
        or previous.get("geometry_foundation_clearance_pressure_level")
        or previous.get("geometry_foundation_pressure_level")
        or previous.get("pressure")
    )
    fallback_pressure = (
        previous.get("geometry_foundation_clearance_pressure_level")
        or previous.get("geometry_foundation_pressure_level")
        or previous.get("pressure")
    )
    active_threat_count = previous.get("active_threat_count")
    raw_enemy_count = _first_not_none(
        previous.get("browser_raw_enemy_snake_count"),
        previous.get("raw_enemy_snake_count"),
    )
    visible_snake_count = previous.get("visible_snake_count")
    perception_enemy_count = previous.get("perception_processed_enemy_count")
    raw_hazard_active = (
        previous.get("survival_raw_hazard_active")
        if survival_enabled
        else previous.get("geometry_foundation_raw_hazard_active")
    )
    model_safe_but_raw_danger = (
        previous.get("survival_model_safe_but_raw_danger")
        if survival_enabled
        else previous.get("geometry_foundation_model_safe_but_raw_danger")
    )
    nearest_raw_body = previous.get("browser_nearest_raw_enemy_body_distance")
    nearest_raw_head = previous.get("browser_nearest_raw_enemy_head_distance")
    nearest_raw = _first_not_none(nearest_raw_body, nearest_raw_head)
    nearest_perceived = _first_not_none(
        previous.get("perception_nearest_enemy_body_distance"),
        previous.get("perception_nearest_enemy_head_distance"),
    )
    base.update({
        "death_mismatch_browser_death_signal": event.get("type"),
        "death_mismatch_previous_model_pressure": pressure,
        "death_mismatch_previous_active_threat_count": active_threat_count,
        "death_mismatch_previous_raw_enemy_count": raw_enemy_count,
        "death_mismatch_previous_nearest_raw_enemy_distance": nearest_raw,
        "death_mismatch_previous_nearest_perceived_enemy_distance": nearest_perceived,
    })

    if survival_enabled:
        active_clear = active_threat_count in {None, 0, 0.0}
        raw_clear = raw_enemy_count in {None, 0, 0.0}
        visible_clear = visible_snake_count in {None, 0, 0.0}
        perception_clear = perception_enemy_count in {None, 0, 0.0}
        raw_hazard_clear = raw_hazard_active in {None, False}
        safe_survival_model = (
            pressure == "safe"
            and active_clear
            and raw_hazard_clear
            and model_safe_but_raw_danger is not True
        )
        if not safe_survival_model:
            return base

        reason = "survival_model_safe_death"
        if raw_clear and visible_clear:
            reason = "survival_raw_snakes_missing_before_death"
        elif visible_clear:
            reason = "survival_visible_snakes_missing_before_death"
        elif active_clear:
            reason = "survival_no_active_threats_before_death"
        elif perception_clear:
            reason = "survival_safe_with_unknown_cause"
        base["death_mismatch_detected"] = True
        base["death_mismatch_reason"] = reason
        return base

    pressure = fallback_pressure
    if pressure != "safe" or active_threat_count not in {0, 0.0}:
        return base
    if raw_enemy_count in {None, 0, 0.0}:
        reason = "raw_snakes_missing_before_death"
    elif nearest_raw_body is not None and nearest_perceived is None:
        reason = "nearest_raw_body_close_but_filtered"
    elif nearest_raw_head is not None and nearest_perceived is None:
        reason = "nearest_raw_head_close_but_filtered"
    else:
        reason = "raw_snakes_present_perception_empty"
    base["death_mismatch_detected"] = True
    base["death_mismatch_reason"] = reason
    return base


def previous_death_snapshot(previous: object) -> dict[str, object]:
    if not isinstance(previous, dict):
        previous = {}
    return {
        "death_previous_frame_timestamp": previous.get("timestamp"),
        "death_previous_snake_id": previous.get("snake_id"),
        "death_previous_mass": previous.get("mass"),
        "death_previous_x": previous.get("x"),
        "death_previous_y": previous.get("y"),
        "death_previous_pressure_level": previous.get("geometry_foundation_pressure_level"),
        "death_previous_effective_total_clearance": previous.get("geometry_foundation_effective_total_clearance"),
        "death_previous_active_threat_count": previous.get("active_threat_count"),
        "death_previous_visible_snake_count": previous.get("visible_snake_count"),
        "death_previous_raw_enemy_snake_count": previous.get("raw_enemy_snake_count"),
        "death_previous_raw_snake_count": previous.get("raw_snake_count"),
        "death_previous_browser_raw_enemy_snake_count": previous.get("browser_raw_enemy_snake_count"),
        "death_previous_nearest_raw_enemy_head_distance": previous.get("browser_nearest_raw_enemy_head_distance"),
        "death_previous_nearest_raw_enemy_body_distance": previous.get("browser_nearest_raw_enemy_body_distance"),
        "death_previous_nearest_perceived_enemy_head_distance": previous.get("perception_nearest_enemy_head_distance"),
        "death_previous_nearest_perceived_enemy_body_distance": previous.get("perception_nearest_enemy_body_distance"),
        "death_previous_raw_to_perception_snake_drop_count": previous.get("visible_to_perception_snake_drop_count"),
        "death_previous_survival_kernel_enabled": previous.get("survival_kernel_enabled"),
        "death_previous_survival_pressure_level": previous.get("survival_pressure_level"),
        "death_previous_survival_raw_hazard_active": previous.get("survival_raw_hazard_active"),
        "death_previous_survival_raw_hazard_pressure_level": previous.get("survival_raw_hazard_pressure_level"),
        "death_previous_survival_model_safe_but_raw_danger": previous.get("survival_model_safe_but_raw_danger"),
        "death_previous_survival_selected_reachable": previous.get("survival_selected_reachable"),
        "death_previous_survival_selected_source": previous.get("survival_selected_source"),
        "death_previous_survival_min_selected_clearance": previous.get("survival_min_selected_clearance"),
        "death_previous_survival_nearest_raw_body_clearance": previous.get("survival_nearest_raw_body_clearance"),
        "death_previous_survival_nearest_raw_head_clearance": previous.get("survival_nearest_raw_head_clearance"),
        "death_previous_survival_nearest_perceived_body_clearance": previous.get("survival_nearest_perceived_body_clearance"),
        "death_previous_survival_nearest_perceived_head_clearance": previous.get("survival_nearest_perceived_head_clearance"),
        "death_previous_survival_candidate_count": previous.get("survival_candidate_count"),
        "death_previous_survival_safe_candidate_count": previous.get("survival_safe_candidate_count"),
        "death_previous_survival_reachable_candidate_count": previous.get("survival_reachable_candidate_count"),
    }


def _avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _max_abs(values: list[float]) -> float | None:
    return max((abs(value) for value in values), default=None)


def browser_render_diagnostics(data: dict[str, object]) -> dict[str, object]:
    my_snake = data.get("my_snake") if isinstance(data.get("my_snake"), dict) else {}
    return {
        "browser_self_render_x": _finite_or_none_from_mapping(my_snake, "render_x"),
        "browser_self_render_y": _finite_or_none_from_mapping(my_snake, "render_y"),
        "browser_self_render_offset_x": _finite_or_none_from_mapping(my_snake, "render_offset_x"),
        "browser_self_render_offset_y": _finite_or_none_from_mapping(my_snake, "render_offset_y"),
        "browser_self_render_offset_distance": _finite_or_none_from_mapping(my_snake, "render_offset_distance"),
        "browser_self_fx": _finite_or_none_from_mapping(my_snake, "fx"),
        "browser_self_fy": _finite_or_none_from_mapping(my_snake, "fy"),
        "browser_self_ehang": _finite_or_none_from_mapping(my_snake, "ehang"),
        "browser_self_wehang": _finite_or_none_from_mapping(my_snake, "wehang"),
        "browser_self_angle_to_ehang_delta": _finite_or_none_from_mapping(my_snake, "angle_to_ehang_delta"),
        "browser_self_wang_to_wehang_delta": _finite_or_none_from_mapping(my_snake, "wang_to_wehang_delta"),
        "browser_self_ssp": _finite_or_none_from_mapping(my_snake, "ssp"),
        "browser_self_fsp": _finite_or_none_from_mapping(my_snake, "fsp"),
        "browser_self_msp": _finite_or_none_from_mapping(my_snake, "msp"),
        "browser_self_tsp": _finite_or_none_from_mapping(my_snake, "tsp"),
        "browser_self_boost_ratio_sp_to_fsp": _finite_or_none_from_mapping(my_snake, "boost_ratio_sp_to_fsp"),
        "browser_self_boost_ratio_tsp_to_fsp": _finite_or_none_from_mapping(my_snake, "boost_ratio_tsp_to_fsp"),
        "browser_self_speed_band_available": _bool_or_none(my_snake.get("speed_band_available")) if isinstance(my_snake, dict) else None,
        "browser_self_scang": _finite_or_none_from_mapping(my_snake, "scang"),
        "browser_self_spang": _finite_or_none_from_mapping(my_snake, "spang"),
        "browser_self_turn_physics_available": _bool_or_none(my_snake.get("turn_physics_available")) if isinstance(my_snake, dict) else None,
        "browser_self_turn_physics_scale_product": _finite_or_none_from_mapping(my_snake, "turn_physics_scale_product"),
        "browser_gsc": finite_number_or_none(data.get("browser_gsc")),
        "browser_view_xx": finite_number_or_none(data.get("browser_view_xx")),
        "browser_view_yy": finite_number_or_none(data.get("browser_view_yy")),
        "browser_view_render_available": _bool_or_none(data.get("browser_view_render_available")),
        "browser_visible_min_x": finite_number_or_none(data.get("browser_visible_min_x")),
        "browser_visible_max_x": finite_number_or_none(data.get("browser_visible_max_x")),
        "browser_visible_min_y": finite_number_or_none(data.get("browser_visible_min_y")),
        "browser_visible_max_y": finite_number_or_none(data.get("browser_visible_max_y")),
    }


def browser_enemy_render_diagnostics(snakes: object) -> dict[str, object]:
    snake_dicts = [snake for snake in snakes if isinstance(snake, dict)] if isinstance(snakes, list) else []
    render_offsets = [
        offset
        for snake in snake_dicts
        if (offset := finite_number_or_none(snake.get("render_offset_distance"))) is not None
    ]
    turn_products = [
        product
        for snake in snake_dicts
        if (product := finite_number_or_none(snake.get("turn_physics_scale_product"))) is not None
    ]
    speed_ratios = [
        ratio
        for snake in snake_dicts
        if (ratio := finite_number_or_none(snake.get("boost_ratio_sp_to_fsp"))) is not None
    ]
    angle_deltas = [
        delta
        for snake in snake_dicts
        if (delta := finite_number_or_none(snake.get("angle_to_ehang_delta"))) is not None
    ]
    wang_deltas = [
        delta
        for snake in snake_dicts
        if (delta := finite_number_or_none(snake.get("wang_to_wehang_delta"))) is not None
    ]
    return {
        "browser_enemy_render_diagnostics_count": len(snake_dicts),
        "browser_enemy_render_available_count": len(render_offsets),
        "browser_enemy_max_render_offset_distance": max(render_offsets, default=None),
        "browser_enemy_avg_render_offset_distance": _avg(render_offsets),
        "browser_enemy_turn_physics_available_count": sum(
            1 for snake in snake_dicts if snake.get("turn_physics_available") is True
        ),
        "browser_enemy_max_turn_physics_scale_product": max(turn_products, default=None),
        "browser_enemy_avg_turn_physics_scale_product": _avg(turn_products),
        "browser_enemy_speed_band_available_count": sum(
            1 for snake in snake_dicts if snake.get("speed_band_available") is True
        ),
        "browser_enemy_max_boost_ratio_sp_to_fsp": max(speed_ratios, default=None),
        "browser_enemy_avg_boost_ratio_sp_to_fsp": _avg(speed_ratios),
        "browser_enemy_render_heading_available_count": sum(
            1 for snake in snake_dicts if snake.get("ehang_available") is True or snake.get("wehang_available") is True
        ),
        "browser_enemy_max_angle_to_ehang_delta": _max_abs(angle_deltas),
        "browser_enemy_avg_angle_to_ehang_delta": _avg([abs(delta) for delta in angle_deltas]),
        "browser_enemy_max_wang_to_wehang_delta": _max_abs(wang_deltas),
        "browser_enemy_avg_wang_to_wehang_delta": _avg([abs(delta) for delta in wang_deltas]),
    }


def browser_liveness_diagnostics(data: dict[str, object]) -> dict[str, object]:
    snake_data = data.get("my_snake") if isinstance(data.get("my_snake"), dict) else None
    session_event = data.get("session_event") if isinstance(data.get("session_event"), dict) else None
    session_event_type = _first_not_none(
        data.get("session_event_type"),
        session_event.get("type") if isinstance(session_event, dict) else None,
    )
    top_level_liveness_keys = {"playing", "alive", "dead", "my_snake_present", "my_snake_id"}
    snake_liveness_keys = {"playing", "alive", "dead"}
    has_liveness = any(key in data for key in top_level_liveness_keys) or (
        isinstance(snake_data, dict) and any(key in snake_data for key in snake_liveness_keys)
    )
    return {
        "browser_playing": _first_not_none(
            _bool_or_none(data.get("playing")),
            _bool_or_none(snake_data.get("playing") if isinstance(snake_data, dict) else None),
        ),
        "browser_alive": _first_not_none(
            _bool_or_none(data.get("alive")),
            _bool_or_none(snake_data.get("alive") if isinstance(snake_data, dict) else None),
        ),
        "browser_dead": _first_not_none(
            _bool_or_none(data.get("dead")),
            _bool_or_none(snake_data.get("dead") if isinstance(snake_data, dict) else None),
        ),
        "browser_my_snake_present": _first_not_none(
            _bool_or_none(data.get("my_snake_present")),
            isinstance(snake_data, dict),
        ),
        "browser_my_snake_id": _first_not_none(data.get("my_snake_id"), browser_snake_id(snake_data)),
        "browser_session_event_type": session_event_type,
        "browser_session_state_reason": _first_not_none(
            data.get("session_state_reason"),
            session_event.get("reason") if isinstance(session_event, dict) else None,
        ),
        "browser_payload_has_liveness": bool(has_liveness),
        "browser_payload_has_session_event": bool(
            isinstance(session_event, dict) or session_event_type is not None
        ),
        "browser_start_screen_visible": _bool_or_none(data.get("start_screen_visible")),
        "browser_login_visible": _bool_or_none(data.get("login_visible")),
        "browser_play_visible": _bool_or_none(data.get("play_visible")),
        "browser_lastscore_visible": _bool_or_none(data.get("lastscore_visible")),
        "browser_game_connected": _first_not_none(
            _bool_or_none(data.get("browser_game_connected")),
            _bool_or_none(data.get("game_connected")),
        ),
        "browser_game_time": _first_not_none(data.get("browser_game_time"), data.get("game_time")),
        "browser_game_frame_time": _first_not_none(
            data.get("browser_game_frame_time"),
            data.get("game_frame_time"),
        ),
        "browser_game_last_update_time": _first_not_none(
            data.get("browser_game_last_update_time"),
            data.get("game_last_update_time"),
        ),
        "browser_game_want_play": _bool_or_none(data.get("game_want_play")),
        "browser_game_dead_mtm": data.get("game_dead_mtm"),
        "browser_game_dead_mtm_active": _bool_or_none(data.get("game_dead_mtm_active")),
        "browser_game_login_fr": data.get("game_login_fr"),
        "browser_game_login_iv": data.get("game_login_iv"),
        "browser_game_lb_fr": data.get("game_lb_fr"),
        "browser_game_socket_ready_state": _first_not_none(
            data.get("browser_game_socket_ready_state"),
            data.get("game_socket_ready_state"),
        ),
        "browser_ui_start_screen_visible": _first_not_none(
            _bool_or_none(data.get("browser_ui_start_screen_visible")),
            _bool_or_none(data.get("start_screen_visible")),
        ),
        "browser_ui_play_visible": _first_not_none(
            _bool_or_none(data.get("browser_ui_play_visible")),
            _bool_or_none(data.get("play_visible")),
        ),
        "browser_ui_login_visible": _first_not_none(
            _bool_or_none(data.get("browser_ui_login_visible")),
            _bool_or_none(data.get("login_visible")),
        ),
        "browser_ui_lastscore_visible": _first_not_none(
            _bool_or_none(data.get("browser_ui_lastscore_visible")),
            _bool_or_none(data.get("lastscore_visible")),
        ),
        "browser_ui_play_or_lastscore_visible": _bool_or_none(
            data.get("browser_ui_play_or_lastscore_visible")
        ),
        "browser_slither_exists": _bool_or_none(data.get("browser_slither_exists")),
        "browser_slither_id": data.get("browser_slither_id"),
        "browser_slither_x": data.get("browser_slither_x"),
        "browser_slither_y": data.get("browser_slither_y"),
        "browser_slither_render_x": data.get("browser_slither_render_x"),
        "browser_slither_render_y": data.get("browser_slither_render_y"),
        "browser_slither_mass": data.get("browser_slither_mass"),
        "browser_slither_dead_amt": _first_not_none(
            data.get("browser_slither_dead_amt"),
            data.get("slither_dead_amt"),
        ),
        "browser_slither_alive_amt": _first_not_none(
            data.get("browser_slither_alive_amt"),
            data.get("slither_alive_amt"),
        ),
        "browser_slither_dir": data.get("browser_slither_dir"),
        "browser_slither_ang": data.get("browser_slither_ang"),
        "browser_slither_wang": data.get("browser_slither_wang"),
        "browser_slither_sp": data.get("browser_slither_sp"),
        "browser_slither_tsp": data.get("browser_slither_tsp"),
        "browser_slither_ehang": data.get("browser_slither_ehang"),
        "browser_slither_wehang": data.get("browser_slither_wehang"),
        "extension_protocol_version": client_recording_protocol_version(data),
    }


def _build_compact_record(
    *,
    source: str,
    raw_data: dict[str, object],
    decision: dict[str, object] | None,
    action: dict[str, object] | None,
    event: dict[str, object] | None = None,
) -> dict[str, object]:
    my_snake = raw_data.get("my_snake") if isinstance(raw_data.get("my_snake"), dict) else {}
    snakes = raw_data.get("snakes") if isinstance(raw_data.get("snakes"), list) else []
    foods = raw_data.get("foods") if isinstance(raw_data.get("foods"), list) else []
    requested_quality = decision.get("requested_heading_quality") if isinstance(decision, dict) else None
    final_quality = decision.get("final_heading_quality") if isinstance(decision, dict) else None
    fallback_quality = decision.get("safetygate_fallback_quality") if isinstance(decision, dict) else None
    compact = {
        "timestamp": time.time(),
        "source": source,
        "snake_id": my_snake.get("id"),
        "x": my_snake.get("x"),
        "y": my_snake.get("y"),
        "mass": my_snake.get("mass"),
        "speed": my_snake.get("speed"),
        "strategy_mode": decision.get("strategy_mode") if isinstance(decision, dict) else None,
        "controller_architecture": decision.get("controller_architecture") if isinstance(decision, dict) else None,
        "survival_kernel_enabled": decision.get("survival_kernel_enabled") if isinstance(decision, dict) else None,
        "survival_kernel_selected": decision.get("survival_kernel_selected") if isinstance(decision, dict) else None,
        "survival_selected_heading": decision.get("survival_selected_heading") if isinstance(decision, dict) else None,
        "survival_selected_source": decision.get("survival_selected_source") if isinstance(decision, dict) else None,
        "survival_selected_reachable": decision.get("survival_selected_reachable") if isinstance(decision, dict) else None,
        "survival_selected_rejection_reason": decision.get("survival_selected_rejection_reason") if isinstance(decision, dict) else None,
        "survival_pressure_level": decision.get("survival_pressure_level") if isinstance(decision, dict) else None,
        "survival_candidate_count": decision.get("survival_candidate_count") if isinstance(decision, dict) else None,
        "survival_reachable_candidate_count": decision.get("survival_reachable_candidate_count") if isinstance(decision, dict) else None,
        "survival_rejected_candidate_count": decision.get("survival_rejected_candidate_count") if isinstance(decision, dict) else None,
        "survival_safe_candidate_count": decision.get("survival_safe_candidate_count") if isinstance(decision, dict) else None,
        "survival_panic_mode": decision.get("survival_panic_mode") if isinstance(decision, dict) else None,
        "survival_open_space_heading": decision.get("survival_open_space_heading") if isinstance(decision, dict) else None,
        "survival_raw_hazard_active": decision.get("survival_raw_hazard_active") if isinstance(decision, dict) else None,
        "survival_raw_hazard_pressure_level": decision.get("survival_raw_hazard_pressure_level") if isinstance(decision, dict) else None,
        "survival_model_safe_but_raw_danger": decision.get("survival_model_safe_but_raw_danger") if isinstance(decision, dict) else None,
        "survival_raw_body_clearance": decision.get("survival_raw_body_clearance") if isinstance(decision, dict) else None,
        "survival_raw_head_clearance": decision.get("survival_raw_head_clearance") if isinstance(decision, dict) else None,
        "survival_nearest_raw_body_clearance": decision.get("survival_nearest_raw_body_clearance") if isinstance(decision, dict) else None,
        "survival_nearest_raw_head_clearance": decision.get("survival_nearest_raw_head_clearance") if isinstance(decision, dict) else None,
        "survival_nearest_perceived_body_clearance": decision.get("survival_nearest_perceived_body_clearance") if isinstance(decision, dict) else None,
        "survival_nearest_perceived_head_clearance": decision.get("survival_nearest_perceived_head_clearance") if isinstance(decision, dict) else None,
        "survival_min_selected_clearance": decision.get("survival_min_selected_clearance") if isinstance(decision, dict) else None,
        "survival_selected_open_space_score": decision.get("survival_selected_open_space_score") if isinstance(decision, dict) else None,
        "survival_selected_trap_risk": decision.get("survival_selected_trap_risk") if isinstance(decision, dict) else None,
        "survival_selected_head_intercept_risk": decision.get("survival_selected_head_intercept_risk") if isinstance(decision, dict) else None,
        "survival_food_score_applied": decision.get("survival_food_score_applied") if isinstance(decision, dict) else None,
        "survival_legacy_bypassed": decision.get("survival_legacy_bypassed") if isinstance(decision, dict) else None,
        "survival_boost_requested": decision.get("survival_boost_requested") if isinstance(decision, dict) else None,
        "survival_boost_allowed": decision.get("survival_boost_allowed") if isinstance(decision, dict) else None,
        "survival_final_boost": decision.get("survival_final_boost") if isinstance(decision, dict) else None,
        "survival_boost_reason": decision.get("survival_boost_reason") if isinstance(decision, dict) else None,
        "survival_top_candidates": _compact_survival_candidates(
            decision.get("survival_top_candidates") if isinstance(decision, dict) else None
        ),
        "geometry_foundation_enabled": decision.get("geometry_foundation_enabled") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_heading": decision.get("geometry_foundation_selected_heading") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_score": decision.get("geometry_foundation_selected_score") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_reason": decision.get("geometry_foundation_selected_reason") if isinstance(decision, dict) else None,
        "geometry_foundation_survival_score": decision.get("geometry_foundation_survival_score") if isinstance(decision, dict) else None,
        "geometry_foundation_intent_score": decision.get("geometry_foundation_intent_score") if isinstance(decision, dict) else None,
        "geometry_foundation_turn_cost_score": decision.get("geometry_foundation_turn_cost_score") if isinstance(decision, dict) else None,
        "geometry_foundation_min_body_clearance": decision.get("geometry_foundation_min_body_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_min_head_clearance": decision.get("geometry_foundation_min_head_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_min_boundary_clearance": decision.get("geometry_foundation_min_boundary_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_min_total_clearance": decision.get("geometry_foundation_min_total_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_clearance_trend": decision.get("geometry_foundation_clearance_trend") if isinstance(decision, dict) else None,
        "geometry_foundation_collision_imminent": decision.get("geometry_foundation_collision_imminent") if isinstance(decision, dict) else None,
        "geometry_foundation_current_body_clearance": decision.get("geometry_foundation_current_body_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_current_head_clearance": decision.get("geometry_foundation_current_head_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_current_boundary_clearance": decision.get("geometry_foundation_current_boundary_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_current_total_clearance": decision.get("geometry_foundation_current_total_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_current_clearance_included": decision.get("geometry_foundation_current_clearance_included") if isinstance(decision, dict) else None,
        "geometry_foundation_effective_body_clearance": decision.get("geometry_foundation_effective_body_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_effective_head_clearance": decision.get("geometry_foundation_effective_head_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_effective_boundary_clearance": decision.get("geometry_foundation_effective_boundary_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_effective_total_clearance": decision.get("geometry_foundation_effective_total_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_clearance_model_delta": decision.get("geometry_foundation_clearance_model_delta") if isinstance(decision, dict) else None,
        "geometry_foundation_legacy_body_clearance_used": decision.get("geometry_foundation_legacy_body_clearance_used") if isinstance(decision, dict) else None,
        "geometry_foundation_legacy_head_clearance_used": decision.get("geometry_foundation_legacy_head_clearance_used") if isinstance(decision, dict) else None,
        "geometry_foundation_effective_clearance_source": decision.get("geometry_foundation_effective_clearance_source") if isinstance(decision, dict) else None,
        "geometry_foundation_clearance_pressure_level": decision.get("geometry_foundation_clearance_pressure_level") if isinstance(decision, dict) else None,
        "geometry_foundation_raw_hazard_active": decision.get("geometry_foundation_raw_hazard_active") if isinstance(decision, dict) else None,
        "geometry_foundation_raw_hazard_pressure_level": decision.get("geometry_foundation_raw_hazard_pressure_level") if isinstance(decision, dict) else None,
        "geometry_foundation_raw_hazard_source": decision.get("geometry_foundation_raw_hazard_source") if isinstance(decision, dict) else None,
        "geometry_foundation_raw_hazard_body_clearance": decision.get("geometry_foundation_raw_hazard_body_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_raw_hazard_head_clearance": decision.get("geometry_foundation_raw_hazard_head_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_raw_hazard_effective_clearance": decision.get("geometry_foundation_raw_hazard_effective_clearance") if isinstance(decision, dict) else None,
        "geometry_foundation_raw_hazard_overrode_model_safe": decision.get("geometry_foundation_raw_hazard_overrode_model_safe") if isinstance(decision, dict) else None,
        "geometry_foundation_model_safe_but_raw_danger": decision.get("geometry_foundation_model_safe_but_raw_danger") if isinstance(decision, dict) else None,
        "geometry_foundation_pre_caution_squeeze_active": decision.get("geometry_foundation_pre_caution_squeeze_active") if isinstance(decision, dict) else None,
        "geometry_foundation_pre_caution_squeeze_reason": decision.get("geometry_foundation_pre_caution_squeeze_reason") if isinstance(decision, dict) else None,
        "geometry_foundation_pre_caution_negative_body_delta_frames": decision.get("geometry_foundation_pre_caution_negative_body_delta_frames") if isinstance(decision, dict) else None,
        "geometry_foundation_pre_caution_negative_total_delta_frames": decision.get("geometry_foundation_pre_caution_negative_total_delta_frames") if isinstance(decision, dict) else None,
        "geometry_foundation_clearance_collapse_rate": decision.get("geometry_foundation_clearance_collapse_rate") if isinstance(decision, dict) else None,
        "geometry_foundation_escape_generation_expanded": decision.get("geometry_foundation_escape_generation_expanded") if isinstance(decision, dict) else None,
        "geometry_foundation_escape_generation_reason": decision.get("geometry_foundation_escape_generation_reason") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_candidate_source": decision.get("geometry_foundation_selected_candidate_source") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_candidate_was_expanded": decision.get("geometry_foundation_selected_candidate_was_expanded") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_candidate_was_open_arc": decision.get("geometry_foundation_selected_candidate_was_open_arc") if isinstance(decision, dict) else None,
        "geometry_foundation_normal_candidate_count": decision.get("geometry_foundation_normal_candidate_count") if isinstance(decision, dict) else None,
        "geometry_foundation_expanded_candidate_count": decision.get("geometry_foundation_expanded_candidate_count") if isinstance(decision, dict) else None,
        "geometry_foundation_relative_escape_candidate_count": decision.get("geometry_foundation_relative_escape_candidate_count") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_relative_escape": decision.get("geometry_foundation_selected_relative_escape") if isinstance(decision, dict) else None,
        "geometry_foundation_expanded_best_bucket": decision.get("geometry_foundation_expanded_best_bucket") if isinstance(decision, dict) else None,
        "geometry_foundation_expanded_best_relative_body_delta": decision.get("geometry_foundation_expanded_best_relative_body_delta") if isinstance(decision, dict) else None,
        "geometry_foundation_expanded_best_relative_total_delta": decision.get("geometry_foundation_expanded_best_relative_total_delta") if isinstance(decision, dict) else None,
        "geometry_foundation_open_arc_candidate_bucket": decision.get("geometry_foundation_open_arc_candidate_bucket") if isinstance(decision, dict) else None,
        "geometry_foundation_open_arc_promotion_active": decision.get("geometry_foundation_open_arc_promotion_active") if isinstance(decision, dict) else None,
        "geometry_foundation_expanded_candidate_promoted": decision.get("geometry_foundation_expanded_candidate_promoted") if isinstance(decision, dict) else None,
        "geometry_foundation_expanded_escape_candidate_count": decision.get("geometry_foundation_expanded_escape_candidate_count") if isinstance(decision, dict) else None,
        "geometry_foundation_expanded_strong_escape_candidate_count": decision.get("geometry_foundation_expanded_strong_escape_candidate_count") if isinstance(decision, dict) else None,
        "geometry_foundation_open_arc_escape_heading": decision.get("geometry_foundation_open_arc_escape_heading") if isinstance(decision, dict) else None,
        "geometry_foundation_open_arc_escape_used": decision.get("geometry_foundation_open_arc_escape_used") if isinstance(decision, dict) else None,
        "geometry_foundation_no_safe_candidate": decision.get("geometry_foundation_no_safe_candidate") if isinstance(decision, dict) else None,
        "geometry_foundation_emergency_selection_reason": decision.get("geometry_foundation_emergency_selection_reason") if isinstance(decision, dict) else None,
        "geometry_foundation_observed_movement_heading": decision.get("geometry_foundation_observed_movement_heading") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_vs_observed_heading_error": decision.get("geometry_foundation_selected_vs_observed_heading_error") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_heading_reachable": decision.get("geometry_foundation_selected_heading_reachable") if isinstance(decision, dict) else None,
        "geometry_foundation_turn_lag_pressure": decision.get("geometry_foundation_turn_lag_pressure") if isinstance(decision, dict) else None,
        "geometry_foundation_turn_limited_heading": decision.get("geometry_foundation_turn_limited_heading") if isinstance(decision, dict) else None,
        "geometry_foundation_effective_command_heading": decision.get("geometry_foundation_effective_command_heading") if isinstance(decision, dict) else None,
        "geometry_foundation_heading_error_from_observed": decision.get("geometry_foundation_heading_error_from_observed") if isinstance(decision, dict) else None,
        "geometry_foundation_heading_error_from_current": decision.get("geometry_foundation_heading_error_from_current") if isinstance(decision, dict) else None,
        "geometry_foundation_max_reachable_turn": decision.get("geometry_foundation_max_reachable_turn") if isinstance(decision, dict) else None,
        "geometry_foundation_reachable_within_horizon": decision.get("geometry_foundation_reachable_within_horizon") if isinstance(decision, dict) else None,
        "geometry_foundation_turn_lag_penalty": decision.get("geometry_foundation_turn_lag_penalty") if isinstance(decision, dict) else None,
        "geometry_foundation_enemy_intent_enabled": decision.get("geometry_foundation_enemy_intent_enabled") if isinstance(decision, dict) else None,
        "geometry_foundation_enemy_wang_blend": decision.get("geometry_foundation_enemy_wang_blend") if isinstance(decision, dict) else None,
        "geometry_foundation_enemy_head_intercept_risk": decision.get("geometry_foundation_enemy_head_intercept_risk") if isinstance(decision, dict) else None,
        "geometry_foundation_enemy_head_intercept_penalty": decision.get("geometry_foundation_enemy_head_intercept_penalty") if isinstance(decision, dict) else None,
        "geometry_foundation_enemy_head_intercept_count": decision.get("geometry_foundation_enemy_head_intercept_count") if isinstance(decision, dict) else None,
        "geometry_foundation_enemy_head_closing_count": decision.get("geometry_foundation_enemy_head_closing_count") if isinstance(decision, dict) else None,
        "geometry_foundation_max_enemy_turn_intent_angle": decision.get("geometry_foundation_max_enemy_turn_intent_angle") if isinstance(decision, dict) else None,
        "geometry_foundation_enemy_prediction_source": decision.get("geometry_foundation_enemy_prediction_source") if isinstance(decision, dict) else None,
        "geometry_foundation_pressure_escape_bucket": decision.get("geometry_foundation_pressure_escape_bucket") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_escape_bucket": decision.get("geometry_foundation_selected_escape_bucket") if isinstance(decision, dict) else None,
        "geometry_foundation_pressure_escape_score": decision.get("geometry_foundation_pressure_escape_score") if isinstance(decision, dict) else None,
        "geometry_foundation_near_term_body_clearance_delta": decision.get("geometry_foundation_near_term_body_clearance_delta") if isinstance(decision, dict) else None,
        "geometry_foundation_near_term_total_clearance_delta": decision.get("geometry_foundation_near_term_total_clearance_delta") if isinstance(decision, dict) else None,
        "geometry_foundation_body_escape_candidate_count": decision.get("geometry_foundation_body_escape_candidate_count") if isinstance(decision, dict) else None,
        "geometry_foundation_strong_escape_candidate_count": decision.get("geometry_foundation_strong_escape_candidate_count") if isinstance(decision, dict) else None,
        "geometry_foundation_reachable_candidate_count": decision.get("geometry_foundation_reachable_candidate_count") if isinstance(decision, dict) else None,
        "geometry_foundation_reachability_limited": decision.get("geometry_foundation_reachability_limited") if isinstance(decision, dict) else None,
        "geometry_foundation_least_bad_reachability_used": decision.get("geometry_foundation_least_bad_reachability_used") if isinstance(decision, dict) else None,
        "geometry_foundation_previous_selected_heading": decision.get("geometry_foundation_previous_selected_heading") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_heading_delta": decision.get("geometry_foundation_selected_heading_delta") if isinstance(decision, dict) else None,
        "geometry_foundation_heading_flip_suppressed": decision.get("geometry_foundation_heading_flip_suppressed") if isinstance(decision, dict) else None,
        "geometry_foundation_heading_flip_reason": decision.get("geometry_foundation_heading_flip_reason") if isinstance(decision, dict) else None,
        "geometry_foundation_top_candidates": _compact_geometry_foundation_candidates(
            decision.get("geometry_foundation_top_candidates") if isinstance(decision, dict) else None
        ),
        "geometry_foundation_rejected_count": decision.get("geometry_foundation_rejected_count") if isinstance(decision, dict) else None,
        "geometry_foundation_post_invariant_heading": decision.get("geometry_foundation_post_invariant_heading") if isinstance(decision, dict) else None,
        "geometry_foundation_invariant_overridden": decision.get("geometry_foundation_invariant_overridden") if isinstance(decision, dict) else None,
        "geometry_foundation_invariant_reason": decision.get("geometry_foundation_invariant_reason") if isinstance(decision, dict) else None,
        "geometry_foundation_fallback_materially_safer": decision.get("geometry_foundation_fallback_materially_safer") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_boost_requested": decision.get("geometry_foundation_selected_boost_requested") if isinstance(decision, dict) else None,
        "geometry_foundation_selected_boost_allowed": decision.get("geometry_foundation_selected_boost_allowed") if isinstance(decision, dict) else None,
        "geometry_foundation_boost_safety_reason": decision.get("geometry_foundation_boost_safety_reason") if isinstance(decision, dict) else None,
        "geometry_foundation_final_boost": decision.get("geometry_foundation_final_boost") if isinstance(decision, dict) else None,
        "geometry_foundation_boost_denied": decision.get("geometry_foundation_boost_denied") if isinstance(decision, dict) else None,
        "geometry_foundation_boost_denial_reason": decision.get("geometry_foundation_boost_denial_reason") if isinstance(decision, dict) else None,
        "legacy_controller_enabled_for_telemetry": decision.get("legacy_controller_enabled_for_telemetry") if isinstance(decision, dict) else None,
        "legacy_strategy_mode": decision.get("legacy_strategy_mode") if isinstance(decision, dict) else None,
        "legacy_requested_heading": decision.get("legacy_requested_heading") if isinstance(decision, dict) else None,
        "legacy_final_heading": decision.get("legacy_final_heading") if isinstance(decision, dict) else None,
        "legacy_safety_gate_reason": decision.get("legacy_safety_gate_reason") if isinstance(decision, dict) else None,
        "geometry_vs_legacy_heading_delta": decision.get("geometry_vs_legacy_heading_delta") if isinstance(decision, dict) else None,
        "geometry_vs_legacy_score_delta": decision.get("geometry_vs_legacy_score_delta") if isinstance(decision, dict) else None,
        "defensive_reason": decision.get("defensive_reason") if isinstance(decision, dict) else None,
        "requested_heading": decision.get("requested_heading") if isinstance(decision, dict) else None,
        "final_heading": decision.get("final_heading") if isinstance(decision, dict) else None,
        "requested_boost": decision.get("requested_boost") if isinstance(decision, dict) else None,
        "final_boost": decision.get("final_boost") if isinstance(decision, dict) else None,
        "shadow_target_id": decision.get("shadow_target_id") if isinstance(decision, dict) else None,
        "shadow_distance_error": decision.get("shadow_distance_error") if isinstance(decision, dict) else None,
        "shadow_target_heading": decision.get("shadow_target_heading") if isinstance(decision, dict) else None,
        "shadow_target_boosting": decision.get("shadow_target_boosting") if isinstance(decision, dict) else None,
        "shadow_requested_boost": decision.get("requested_boost") if isinstance(decision, dict) else None,
        "safety_gate_overridden": decision.get("safety_gate_overridden") if isinstance(decision, dict) else None,
        "safety_gate_reason": decision.get("safety_gate_reason") if isinstance(decision, dict) else None,
        "active_threat_count": decision.get("active_threat_count") if isinstance(decision, dict) else None,
        "immediate_threat_count": decision.get("immediate_threat_count") if isinstance(decision, dict) else None,
        "medium_threat_count": decision.get("medium_threat_count") if isinstance(decision, dict) else None,
        "far_threat_count": decision.get("far_threat_count") if isinstance(decision, dict) else None,
        "perception_raw_enemy_count": decision.get("perception_raw_enemy_count") if isinstance(decision, dict) else None,
        "perception_processed_enemy_count": decision.get("perception_processed_enemy_count") if isinstance(decision, dict) else None,
        "perception_enemy_with_body_count": decision.get("perception_enemy_with_body_count") if isinstance(decision, dict) else None,
        "perception_body_segment_count": decision.get("perception_body_segment_count") if isinstance(decision, dict) else None,
        "perception_threat_candidate_count": decision.get("perception_threat_candidate_count") if isinstance(decision, dict) else None,
        "perception_active_threat_count": decision.get("perception_active_threat_count") if isinstance(decision, dict) else None,
        "perception_filtered_enemy_count": decision.get("perception_filtered_enemy_count") if isinstance(decision, dict) else None,
        "perception_filtered_body_segment_count": decision.get("perception_filtered_body_segment_count") if isinstance(decision, dict) else None,
        "perception_nearest_enemy_head_distance": decision.get("perception_nearest_enemy_head_distance") if isinstance(decision, dict) else None,
        "perception_nearest_enemy_body_distance": decision.get("perception_nearest_enemy_body_distance") if isinstance(decision, dict) else None,
        "perception_nearest_enemy_body_snake_id": decision.get("perception_nearest_enemy_body_snake_id") if isinstance(decision, dict) else None,
        "perception_nearest_enemy_head_snake_id": decision.get("perception_nearest_enemy_head_snake_id") if isinstance(decision, dict) else None,
        "closing_threat_count": decision.get("closing_threat_count") if isinstance(decision, dict) else None,
        "nearest_body_clearance": decision.get("nearest_body_clearance") if isinstance(decision, dict) else None,
        "nearest_head_clearance": _first_not_none(
            decision.get("nearest_head_clearance") if isinstance(decision, dict) else None,
            _dict_get(requested_quality, "nearest_head_clearance"),
            _dict_get(final_quality, "nearest_head_clearance"),
        ),
        "requested_heading_risk": _first_not_none(
            decision.get("requested_heading_risk") if isinstance(decision, dict) else None,
            _dict_get(requested_quality, "collision_risk"),
        ),
        "final_heading_risk": _first_not_none(
            decision.get("final_heading_risk") if isinstance(decision, dict) else None,
            _dict_get(final_quality, "collision_risk"),
        ),
        "fallback_materially_safer": _first_not_none(
            decision.get("fallback_materially_safer") if isinstance(decision, dict) else None,
            _dict_get(fallback_quality, "materially_safer"),
        ),
        "nearest_body_clearance_delta_5": decision.get("nearest_body_clearance_delta_5") if isinstance(decision, dict) else None,
        "nearest_body_clearance_delta_15": decision.get("nearest_body_clearance_delta_15") if isinstance(decision, dict) else None,
        "escape_progress_score": decision.get("escape_progress_score") if isinstance(decision, dict) else None,
        "escape_progress_delta_5": decision.get("escape_progress_delta_5") if isinstance(decision, dict) else None,
        "escape_progress_delta_15": decision.get("escape_progress_delta_15") if isinstance(decision, dict) else None,
        "projected_collision_chain_length": decision.get("projected_collision_chain_length") if isinstance(decision, dict) else None,
        "tactical_collision_chain_length": decision.get("tactical_collision_chain_length") if isinstance(decision, dict) else None,
        "shadow_abort_active": decision.get("shadow_abort_active") if isinstance(decision, dict) else None,
        "shadow_abort_reason": decision.get("shadow_abort_reason") if isinstance(decision, dict) else None,
        "shadow_abort_cooldown_remaining": decision.get("shadow_abort_cooldown_remaining") if isinstance(decision, dict) else None,
        "shadow_abort_trigger_chain_length": decision.get("shadow_abort_trigger_chain_length") if isinstance(decision, dict) else None,
        "shadow_abort_projected_chain_threshold": decision.get("shadow_abort_projected_chain_threshold") if isinstance(decision, dict) else None,
        "shadow_abort_high_risk_projected_chain_threshold": decision.get("shadow_abort_high_risk_projected_chain_threshold") if isinstance(decision, dict) else None,
        "unified_scorer_selected_heading": decision.get("unified_scorer_selected_heading") if isinstance(decision, dict) else None,
        "unified_scorer_selected_score": decision.get("unified_scorer_selected_score") if isinstance(decision, dict) else None,
        "unified_scorer_current_score": decision.get("unified_scorer_current_score") if isinstance(decision, dict) else None,
        "unified_scorer_requested_score": decision.get("unified_scorer_requested_score") if isinstance(decision, dict) else None,
        "unified_scorer_final_score": decision.get("unified_scorer_final_score") if isinstance(decision, dict) else None,
        "unified_scorer_agrees_with_final": decision.get("unified_scorer_agrees_with_final") if isinstance(decision, dict) else None,
        "unified_scorer_best_reason": decision.get("unified_scorer_best_reason") if isinstance(decision, dict) else None,
        "unified_scorer_top_candidates": _compact_unified_candidates(
            decision.get("unified_scorer_top_candidates") if isinstance(decision, dict) else None
        ),
        "unified_scorer_candidate_count": decision.get("unified_scorer_candidate_count") if isinstance(decision, dict) else None,
        "unified_scorer_heading_span": decision.get("unified_scorer_heading_span") if isinstance(decision, dict) else None,
        "unified_scorer_top_heading_span": decision.get("unified_scorer_top_heading_span") if isinstance(decision, dict) else None,
        "unified_scorer_unique_top_headings": decision.get("unified_scorer_unique_top_headings") if isinstance(decision, dict) else None,
        "unified_scorer_score_spread": decision.get("unified_scorer_score_spread") if isinstance(decision, dict) else None,
        "unified_scorer_clearance_score_spread": decision.get("unified_scorer_clearance_score_spread") if isinstance(decision, dict) else None,
        "unified_scorer_turn_cost_spread": decision.get("unified_scorer_turn_cost_spread") if isinstance(decision, dict) else None,
        "unified_scorer_override_active": decision.get("unified_scorer_override_active") if isinstance(decision, dict) else None,
        "unified_scorer_override_reason": decision.get("unified_scorer_override_reason") if isinstance(decision, dict) else None,
        "unified_scorer_score_delta": decision.get("unified_scorer_score_delta") if isinstance(decision, dict) else None,
        "unified_scorer_original_final_heading": decision.get("unified_scorer_original_final_heading") if isinstance(decision, dict) else None,
        "unified_scorer_applied_heading": decision.get("unified_scorer_applied_heading") if isinstance(decision, dict) else None,
        "unified_scorer_override_frames_count": decision.get("unified_scorer_override_frames_count") if isinstance(decision, dict) else None,
        "unified_scorer_negative_clearance_override_active": decision.get("unified_scorer_negative_clearance_override_active") if isinstance(decision, dict) else None,
        "unified_scorer_projected_body_clearance_improvement": decision.get("unified_scorer_projected_body_clearance_improvement") if isinstance(decision, dict) else None,
        "unified_scorer_negative_clearance_score_margin": decision.get("unified_scorer_negative_clearance_score_margin") if isinstance(decision, dict) else None,
        "unified_scorer_min_projected_clearance_improvement": decision.get("unified_scorer_min_projected_clearance_improvement") if isinstance(decision, dict) else None,
        "legacy_requested_heading": decision.get("legacy_requested_heading") if isinstance(decision, dict) else None,
        "legacy_final_heading": decision.get("legacy_final_heading") if isinstance(decision, dict) else None,
        "geometry_controller_authority_enabled": decision.get("geometry_controller_authority_enabled") if isinstance(decision, dict) else None,
        "geometry_selected_heading": decision.get("geometry_selected_heading") if isinstance(decision, dict) else None,
        "geometry_selected_score": decision.get("geometry_selected_score") if isinstance(decision, dict) else None,
        "geometry_agrees_with_legacy_final": decision.get("geometry_agrees_with_legacy_final") if isinstance(decision, dict) else None,
        "geometry_score_delta_vs_legacy_final": decision.get("geometry_score_delta_vs_legacy_final") if isinstance(decision, dict) else None,
        "geometry_selected_reason": decision.get("geometry_selected_reason") if isinstance(decision, dict) else None,
        "geometry_top_candidates": _compact_geometry_candidates(
            decision.get("geometry_top_candidates") if isinstance(decision, dict) else None
        ),
        "geometry_swept_selected_min_clearance": decision.get("geometry_swept_selected_min_clearance") if isinstance(decision, dict) else None,
        "geometry_swept_selected_body_clearance": decision.get("geometry_swept_selected_body_clearance") if isinstance(decision, dict) else None,
        "geometry_swept_selected_head_clearance": decision.get("geometry_swept_selected_head_clearance") if isinstance(decision, dict) else None,
        "geometry_swept_selected_boundary_clearance": decision.get("geometry_swept_selected_boundary_clearance") if isinstance(decision, dict) else None,
        "geometry_swept_selected_clearance_trend": decision.get("geometry_swept_selected_clearance_trend") if isinstance(decision, dict) else None,
        "geometry_swept_selected_collision_imminent": decision.get("geometry_swept_selected_collision_imminent") if isinstance(decision, dict) else None,
        "geometry_swept_legacy_min_clearance": decision.get("geometry_swept_legacy_min_clearance") if isinstance(decision, dict) else None,
        "geometry_swept_legacy_clearance_trend": decision.get("geometry_swept_legacy_clearance_trend") if isinstance(decision, dict) else None,
        "geometry_swept_score_delta_vs_legacy": decision.get("geometry_swept_score_delta_vs_legacy") if isinstance(decision, dict) else None,
        "geometry_radar_clearance_disagreement": decision.get("geometry_radar_clearance_disagreement") if isinstance(decision, dict) else None,
        "nearest_scale_body_clearance": decision.get("nearest_scale_body_clearance") if isinstance(decision, dict) else None,
        "nearest_scale_head_clearance": decision.get("nearest_scale_head_clearance") if isinstance(decision, dict) else None,
        "scale_body_clearance_delta_vs_current": decision.get("scale_body_clearance_delta_vs_current") if isinstance(decision, dict) else None,
        "scale_head_clearance_delta_vs_current": decision.get("scale_head_clearance_delta_vs_current") if isinstance(decision, dict) else None,
        "geometry_open_sector_count": decision.get("geometry_open_sector_count") if isinstance(decision, dict) else None,
        "geometry_blocked_sector_count": decision.get("geometry_blocked_sector_count") if isinstance(decision, dict) else None,
        "geometry_open_fraction": decision.get("geometry_open_fraction") if isinstance(decision, dict) else None,
        "geometry_surround_pressure": decision.get("geometry_surround_pressure") if isinstance(decision, dict) else None,
        "geometry_largest_open_arc_deg": decision.get("geometry_largest_open_arc_deg") if isinstance(decision, dict) else None,
        "geometry_largest_open_arc_center": decision.get("geometry_largest_open_arc_center") if isinstance(decision, dict) else None,
        "geometry_current_heading_in_open_arc": decision.get("geometry_current_heading_in_open_arc") if isinstance(decision, dict) else None,
        "geometry_requested_heading_in_open_arc": decision.get("geometry_requested_heading_in_open_arc") if isinstance(decision, dict) else None,
        "geometry_final_heading_in_open_arc": decision.get("geometry_final_heading_in_open_arc") if isinstance(decision, dict) else None,
        "geometry_radar_open_distance_selected": decision.get("geometry_radar_open_distance_selected") if isinstance(decision, dict) else None,
        "geometry_radar_open_distance_requested": decision.get("geometry_radar_open_distance_requested") if isinstance(decision, dict) else None,
        "geometry_radar_open_distance_final": decision.get("geometry_radar_open_distance_final") if isinstance(decision, dict) else None,
        "geometry_radar_best_heading": decision.get("geometry_radar_best_heading") if isinstance(decision, dict) else None,
        "geometry_radar_best_open_distance": decision.get("geometry_radar_best_open_distance") if isinstance(decision, dict) else None,
        "geometry_selected_boost_allowed": decision.get("geometry_selected_boost_allowed") if isinstance(decision, dict) else None,
        "geometry_selected_boost_reason": decision.get("geometry_selected_boost_reason") if isinstance(decision, dict) else None,
        "dominant_body_snake_id": decision.get("dominant_body_snake_id") if isinstance(decision, dict) else None,
        "gap_width_best": decision.get("gap_width_best") if isinstance(decision, dict) else None,
        "gap_width_delta_5": decision.get("gap_width_delta_5") if isinstance(decision, dict) else None,
        "best_gap_heading": decision.get("best_gap_heading") if isinstance(decision, dict) else None,
        "best_gap_closing_rate": decision.get("best_gap_closing_rate") if isinstance(decision, dict) else None,
        "trap_basin_id": decision.get("trap_basin_id") if isinstance(decision, dict) else None,
        "recent_basin_reentry": decision.get("recent_basin_reentry") if isinstance(decision, dict) else None,
        "requested_heading_quality": _compact_heading_quality(requested_quality),
        "final_heading_quality": _compact_heading_quality(final_quality),
        "safetygate_fallback_quality": _compact_fallback_quality(fallback_quality),
        "visible_food_count": decision.get("visible_food_count") if isinstance(decision, dict) else None,
        "visible_snake_count": decision.get("visible_snake_count") if isinstance(decision, dict) else None,
        "raw_food_count": len(foods),
        "raw_snake_count": len(snakes),
        "action": action,
    }
    compact.update(browser_raw_visibility_diagnostics(raw_data))
    compact.update(compact_drop_diagnostics(raw_data=raw_data, decision=decision, snakes=snakes))
    compact.update(browser_render_diagnostics(raw_data))
    compact.update(browser_enemy_render_diagnostics(snakes))
    if event is not None:
        compact["event"] = event
    return compact


def append_recording_record(
    runtime_state: dict[str, object],
    *,
    raw_data: dict[str, object],
    decision: dict[str, object] | None,
    action: dict[str, object] | None,
    event: dict[str, object] | None = None,
) -> dict[str, object] | None:
    session = runtime_state.get("recording_session")
    if not isinstance(session, dict):
        return None

    if session.get("mode") == "full":
        record = {
            "timestamp": time.time(),
            "source": session.get("source", "session"),
            "raw_data": raw_data,
            "decision": decision,
            "action": action,
        }
        if event is not None:
            record["event"] = event
    else:
        record = _build_compact_record(
            source=str(session.get("source", "session")),
            raw_data=raw_data,
            decision=decision,
            action=action,
            event=event,
        )
        record.update(death_mismatch_diagnostics(None, None))
        if event is not None:
            previous = runtime_state.get("recording_previous_active_compact")
            record.update(previous_death_snapshot(previous))
            record.update(death_mismatch_diagnostics(previous, event))
        record.update(browser_liveness_diagnostics(raw_data))
        record.update({
            "recording_source": session.get("recording_source"),
            "recording_snake_id": runtime_state.get("recording_snake_id"),
            "recording_enabled": runtime_state.get("recording_enabled") is True,
            "recording_started": False,
            "recording_stopped": event is not None and event.get("type") in {
                "death",
                "death_inferred",
                "session_end",
            },
            "recording_stop_reason": event.get("reason") if isinstance(event, dict) else None,
            "recording_missing_liveness_frame_count": runtime_state.get(
                "recording_missing_liveness_frame_count"
            ),
            "recording_last_liveness_seen_frame": runtime_state.get(
                "recording_last_liveness_seen_frame"
            ),
            "recording_last_session_event_type": runtime_state.get(
                "recording_last_session_event_type"
            ),
            "recording_start_screen_candidate": runtime_state.get(
                "recording_start_screen_candidate"
            ) is True,
            "recording_start_screen_stop_suppressed": runtime_state.get(
                "recording_start_screen_stop_suppressed"
            ) is True,
            "recording_start_screen_stop_suppression_reason": runtime_state.get(
                "recording_start_screen_stop_suppression_reason"
            ),
            "recording_start_screen_suppressed_frame_count": runtime_state.get(
                "recording_start_screen_suppressed_frame_count"
            ),
            "recording_start_screen_suppressed_elapsed": runtime_state.get(
                "recording_start_screen_suppressed_elapsed"
            ),
            "recording_start_screen_stale_timeout_active": runtime_state.get(
                "recording_start_screen_stale_timeout_active"
            ) is True,
            "recording_start_screen_stale_timeout_reason": runtime_state.get(
                "recording_start_screen_stale_timeout_reason"
            ),
            "recording_stale_playable_watchdog_active": runtime_state.get(
                "recording_stale_playable_watchdog_active"
            ) is True,
            "recording_stale_playable_score": runtime_state.get(
                "recording_stale_playable_score"
            ),
            "recording_stale_playable_reason": runtime_state.get(
                "recording_stale_playable_reason"
            ),
            "recording_stale_playable_frame_count": runtime_state.get(
                "recording_stale_playable_frame_count"
            ),
            "recording_stale_playable_elapsed": runtime_state.get(
                "recording_stale_playable_elapsed"
            ),
            "recording_stale_playable_timeout_active": runtime_state.get(
                "recording_stale_playable_timeout_active"
            ) is True,
            "recording_mass_unchanged_frames": runtime_state.get(
                "recording_mass_unchanged_frames"
            ),
            "recording_low_motion_frames": runtime_state.get(
                "recording_low_motion_frames"
            ),
            "recording_game_time_stale_frames": runtime_state.get(
                "recording_game_time_stale_frames"
            ),
            "recording_lifecycle_uncertain_frames": runtime_state.get(
                "recording_lifecycle_uncertain_frames"
            ),
            "extension_connection_id": runtime_state.get("active_client_id"),
            "extension_protocol_version": client_recording_protocol_version(raw_data),
        })

    recording_path = session["path"]
    with recording_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    session["frames_written"] = int(session.get("frames_written", 0)) + 1
    if event is None and decision is not None and isinstance(raw_data.get("my_snake"), dict):
        runtime_state["recording_previous_active_compact"] = record
    return session


def finalize_recording_session(runtime_state: dict[str, object], *, reason: str) -> dict[str, object] | None:
    session = runtime_state.get("recording_session")
    if not isinstance(session, dict):
        return None

    result = {
        "path": str(session["path"]),
        "started_at": session.get("started_at"),
        "closed_at": utc_timestamp_iso(),
        "frames_written": int(session.get("frames_written", 0)),
        "reason": reason,
        "source": session.get("source"),
        "recording_source": session.get("recording_source"),
    }
    runtime_state["recording_session"] = None
    runtime_state["last_recording_result"] = result
    runtime_state["recording_snake_id"] = None
    runtime_state["recording_missing_frame_count"] = 0
    runtime_state["recording_missing_liveness_frame_count"] = 0
    runtime_state["recording_last_liveness_seen_frame"] = None
    runtime_state["recording_last_session_event_type"] = None
    runtime_state["recording_liveness_warning_count"] = 0
    runtime_state["recording_start_screen_candidate"] = False
    runtime_state["recording_start_screen_stop_suppressed"] = False
    runtime_state["recording_start_screen_stop_suppression_reason"] = None
    runtime_state["recording_start_screen_suppression_log_count"] = 0
    reset_start_screen_suppression(runtime_state)
    reset_stale_playable_watchdog(runtime_state)
    runtime_state["recording_previous_active_compact"] = None
    if result.get("source") == "bot_control" and session.get("recording_source") == "auto":
        print(
            f"Auto session recording finished: {result['path']} "
            f"({result['frames_written']} records, reason={reason})"
        )
    else:
        print(
            f"Finished session recording: {result['path']} "
            f"({result['frames_written']} records, reason={reason})"
        )
    return result


def browser_snake_id(snake_data: object) -> object | None:
    if not isinstance(snake_data, dict):
        return None
    snake_id = snake_data.get("id")
    return snake_id if snake_id not in {None, ""} else None


def is_playable_snake_frame(data: dict[str, object]) -> bool:
    snake_data = data.get("my_snake")
    if not isinstance(snake_data, dict) or browser_snake_id(snake_data) is None:
        return False
    if snake_data.get("dead") is True:
        return False
    if snake_data.get("alive") is False:
        return False
    if snake_data.get("playing") is False:
        return False
    return True


def active_recording_source(runtime_state: dict[str, object]) -> str | None:
    session = runtime_state.get("recording_session")
    if not isinstance(session, dict):
        return None
    source = session.get("recording_source")
    return str(source) if source is not None else None


def recording_response_fields(runtime_state: dict[str, object]) -> dict[str, object]:
    session = runtime_state.get("recording_session")
    result = runtime_state.get("last_recording_result")
    recording_path = None
    if isinstance(session, dict):
        recording_path = str(session.get("path"))
    elif isinstance(result, dict):
        recording_path = result.get("path")
    return {
        "recording_enabled": runtime_state.get("recording_enabled") is True,
        "recording_path": recording_path,
        "recording_source": active_recording_source(runtime_state),
        "recording_snake_id": runtime_state.get("recording_snake_id"),
        "recording_start_screen_candidate": runtime_state.get("recording_start_screen_candidate") is True,
        "recording_start_screen_stop_suppressed": (
            runtime_state.get("recording_start_screen_stop_suppressed") is True
        ),
        "recording_start_screen_stop_suppression_reason": runtime_state.get(
            "recording_start_screen_stop_suppression_reason"
        ),
        "recording_start_screen_suppressed_frame_count": runtime_state.get(
            "recording_start_screen_suppressed_frame_count"
        ),
        "recording_start_screen_suppressed_elapsed": runtime_state.get(
            "recording_start_screen_suppressed_elapsed"
        ),
        "recording_start_screen_stale_timeout_active": runtime_state.get(
            "recording_start_screen_stale_timeout_active"
        ) is True,
        "recording_start_screen_stale_timeout_reason": runtime_state.get(
            "recording_start_screen_stale_timeout_reason"
        ),
        "recording_stale_playable_watchdog_active": runtime_state.get(
            "recording_stale_playable_watchdog_active"
        ) is True,
        "recording_stale_playable_score": runtime_state.get("recording_stale_playable_score"),
        "recording_stale_playable_reason": runtime_state.get("recording_stale_playable_reason"),
        "recording_stale_playable_frame_count": runtime_state.get(
            "recording_stale_playable_frame_count"
        ),
        "recording_stale_playable_elapsed": runtime_state.get(
            "recording_stale_playable_elapsed"
        ),
        "recording_stale_playable_timeout_active": runtime_state.get(
            "recording_stale_playable_timeout_active"
        ) is True,
    }


def track_auto_recording_liveness_diagnostics(
    runtime_state: dict[str, object],
    data: dict[str, object],
) -> None:
    if active_recording_source(runtime_state) != "auto":
        return
    diagnostics = browser_liveness_diagnostics(data)
    stats = runtime_state.get("stats")
    frame_count = stats.get("messages_received") if isinstance(stats, dict) else None
    session_event_type = diagnostics.get("browser_session_event_type")
    if session_event_type is not None:
        runtime_state["recording_last_session_event_type"] = session_event_type
    if diagnostics.get("browser_payload_has_liveness") is True:
        runtime_state["recording_missing_liveness_frame_count"] = 0
        runtime_state["recording_last_liveness_seen_frame"] = frame_count
        return
    missing_count = int(runtime_state.get("recording_missing_liveness_frame_count", 0)) + 1
    runtime_state["recording_missing_liveness_frame_count"] = missing_count
    warning_count = int(runtime_state.get("recording_liveness_warning_count", 0))
    if missing_count == 1 or missing_count % 300 == 0:
        runtime_state["recording_liveness_warning_count"] = warning_count + 1
        print("Auto recording diagnostic: liveness fields missing while auto recording active")


def auto_recording_stop_reason(runtime_state: dict[str, object], data: dict[str, object]) -> str | None:
    if active_recording_source(runtime_state) != "auto":
        return None
    track_auto_recording_liveness_diagnostics(runtime_state, data)
    session_event = data.get("session_event") if isinstance(data.get("session_event"), dict) else None
    session_event_type = _first_not_none(
        data.get("session_event_type"),
        session_event.get("type") if isinstance(session_event, dict) else None,
    )
    if session_event_type == "death":
        reset_start_screen_suppression(runtime_state)
        return "death_event"
    if (
        data.get("game_dead_mtm_active") is True
        or data.get("browser_game_dead_mtm_active") is True
    ):
        reset_start_screen_suppression(runtime_state)
        reset_stale_playable_watchdog(runtime_state)
        return "dead_mtm_active"
    if session_event_type == "start_screen" or data.get("start_screen_visible") is True:
        start_screen_reason = _auto_recording_start_screen_stop_reason(runtime_state, data)
        if start_screen_reason is not None:
            return start_screen_reason
        return None
    if session_event_type == "session_end":
        reset_start_screen_suppression(runtime_state)
        return str(session_event_type)
    reset_start_screen_suppression(runtime_state)
    snake_data = data.get("my_snake")
    if not isinstance(snake_data, dict):
        runtime_state["recording_missing_frame_count"] = int(
            runtime_state.get("recording_missing_frame_count", 0)
        ) + 1
        if runtime_state["recording_missing_frame_count"] >= 1:
            return "my_snake_missing"
        return None
    runtime_state["recording_missing_frame_count"] = 0
    if snake_data.get("dead") is True:
        return "my_snake_dead"
    if snake_data.get("alive") is False:
        return "my_snake_alive_false"
    if snake_data.get("playing") is False:
        return "playing_false"
    if data.get("playing") is False:
        return "playing_false"
    snake_id = browser_snake_id(snake_data)
    recording_snake_id = runtime_state.get("recording_snake_id")
    if recording_snake_id is not None and snake_id is not None and snake_id != recording_snake_id:
        return "snake_id_changed"
    return update_stale_playable_watchdog(runtime_state, data)


def reset_start_screen_suppression(runtime_state: dict[str, object]) -> None:
    runtime_state["recording_start_screen_candidate"] = False
    runtime_state["recording_start_screen_stop_suppressed"] = False
    runtime_state["recording_start_screen_stop_suppression_reason"] = None
    runtime_state["recording_start_screen_suppression_log_count"] = 0
    runtime_state["recording_start_screen_suppressed_frame_count"] = 0
    runtime_state["recording_start_screen_suppressed_first_timestamp"] = None
    runtime_state["recording_start_screen_suppressed_last_timestamp"] = None
    runtime_state["recording_start_screen_suppressed_elapsed"] = None
    runtime_state["recording_start_screen_stale_timeout_active"] = False
    runtime_state["recording_start_screen_stale_timeout_reason"] = None


def reset_stale_playable_watchdog(runtime_state: dict[str, object]) -> None:
    runtime_state["recording_playable_frame_count"] = 0
    runtime_state["recording_last_mass"] = None
    runtime_state["recording_mass_unchanged_frames"] = 0
    runtime_state["recording_last_position"] = None
    runtime_state["recording_position_change_distance"] = None
    runtime_state["recording_low_motion_frames"] = 0
    runtime_state["recording_last_browser_game_time"] = None
    runtime_state["recording_game_time_stale_frames"] = 0
    runtime_state["recording_last_slither_alive_amt"] = None
    runtime_state["recording_last_slither_dead_amt"] = None
    runtime_state["recording_lifecycle_uncertain_frames"] = 0
    runtime_state["recording_stale_playable_watchdog_active"] = False
    runtime_state["recording_stale_playable_score"] = 0
    runtime_state["recording_stale_playable_reason"] = None
    runtime_state["recording_stale_playable_first_timestamp"] = None
    runtime_state["recording_stale_playable_last_timestamp"] = None
    runtime_state["recording_stale_playable_frame_count"] = 0
    runtime_state["recording_stale_playable_elapsed"] = None
    runtime_state["recording_stale_playable_timeout_active"] = False


def _number_from_data(data: dict[str, object], *keys: str) -> float | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            return float(value)
    return None


def _bool_from_data(data: dict[str, object], *keys: str) -> bool | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, bool):
            return value
    return None


def _stale_playable_reason_parts(runtime_state: dict[str, object], data: dict[str, object]) -> list[str]:
    reasons: list[str] = []
    socket_state = _number_from_data(data, "browser_game_socket_ready_state", "game_socket_ready_state")
    game_connected = _bool_from_data(data, "browser_game_connected", "game_connected")
    play_or_lastscore_visible = _bool_from_data(
        data,
        "browser_ui_play_or_lastscore_visible",
        "ui_play_or_lastscore_visible",
    )
    session_event_type = _first_not_none(
        data.get("session_event_type"),
        data.get("browser_session_event_type"),
    )
    dead_amt = _number_from_data(data, "browser_slither_dead_amt", "slither_dead_amt")
    alive_amt = _number_from_data(data, "browser_slither_alive_amt", "slither_alive_amt")

    if play_or_lastscore_visible is True:
        reasons.append("play_or_lastscore_visible")
    if socket_state is not None and socket_state >= 2:
        reasons.append("socket_not_open")
    if game_connected is False:
        reasons.append("game_disconnected")
    if dead_amt is not None and dead_amt > 0:
        reasons.append("slither_dead_amt_positive")
    if int(runtime_state.get("recording_game_time_stale_frames", 0)) > 0:
        reasons.append("game_time_stale")
    if int(runtime_state.get("recording_lifecycle_uncertain_frames", 0)) >= STALE_PLAYABLE_MIN_FRAMES:
        reasons.append("lifecycle_uncertain")
    if int(runtime_state.get("recording_mass_unchanged_frames", 0)) > 0:
        reasons.append("mass_unchanged")
    if int(runtime_state.get("recording_low_motion_frames", 0)) > 0:
        reasons.append("low_motion")
    if runtime_state.get("recording_start_screen_stop_suppressed") is True:
        reasons.append("recent_start_screen_suppressed")
    if session_event_type is None and runtime_state.get("recording_last_session_event_type") == "start_screen":
        reasons.append("session_event_cleared_after_start_screen")
    if alive_amt is not None and alive_amt < 1 and int(runtime_state.get("recording_playable_frame_count", 0)) > STALE_PLAYABLE_MIN_FRAMES:
        reasons.append("slither_alive_amt_not_settled")
    return reasons


def update_stale_playable_watchdog(runtime_state: dict[str, object], data: dict[str, object]) -> str | None:
    if not is_playable_snake_frame(data):
        reset_stale_playable_watchdog(runtime_state)
        return None

    now = time.time()
    runtime_state["recording_playable_frame_count"] = int(
        runtime_state.get("recording_playable_frame_count", 0)
    ) + 1

    mass = _number_from_data(data, "browser_slither_mass")
    snake_data = data.get("my_snake") if isinstance(data.get("my_snake"), dict) else None
    if mass is None and isinstance(snake_data, dict):
        mass = _number_from_data(snake_data, "mass")
    last_mass = runtime_state.get("recording_last_mass")
    if mass is not None and isinstance(last_mass, (int, float)) and abs(mass - float(last_mass)) < 1e-6:
        runtime_state["recording_mass_unchanged_frames"] = int(
            runtime_state.get("recording_mass_unchanged_frames", 0)
        ) + 1
    elif mass is not None:
        runtime_state["recording_mass_unchanged_frames"] = 0
    if mass is not None:
        runtime_state["recording_last_mass"] = mass

    x = _number_from_data(data, "browser_slither_x")
    y = _number_from_data(data, "browser_slither_y")
    if (x is None or y is None) and isinstance(snake_data, dict):
        x = _number_from_data(snake_data, "x")
        y = _number_from_data(snake_data, "y")
    last_position = runtime_state.get("recording_last_position")
    if x is not None and y is not None and isinstance(last_position, tuple) and len(last_position) == 2:
        distance = math.hypot(x - float(last_position[0]), y - float(last_position[1]))
        runtime_state["recording_position_change_distance"] = distance
        if distance < 0.25:
            runtime_state["recording_low_motion_frames"] = int(
                runtime_state.get("recording_low_motion_frames", 0)
            ) + 1
        else:
            runtime_state["recording_low_motion_frames"] = 0
    elif x is not None and y is not None:
        runtime_state["recording_position_change_distance"] = None
    if x is not None and y is not None:
        runtime_state["recording_last_position"] = (x, y)

    game_time = _number_from_data(data, "browser_game_time", "game_time")
    last_game_time = runtime_state.get("recording_last_browser_game_time")
    if game_time is not None and isinstance(last_game_time, (int, float)):
        if game_time <= float(last_game_time):
            runtime_state["recording_game_time_stale_frames"] = int(
                runtime_state.get("recording_game_time_stale_frames", 0)
            ) + 1
        else:
            runtime_state["recording_game_time_stale_frames"] = 0
    if game_time is not None:
        runtime_state["recording_last_browser_game_time"] = game_time

    alive_amt = _number_from_data(data, "browser_slither_alive_amt", "slither_alive_amt")
    dead_amt = _number_from_data(data, "browser_slither_dead_amt", "slither_dead_amt")
    runtime_state["recording_last_slither_alive_amt"] = alive_amt
    runtime_state["recording_last_slither_dead_amt"] = dead_amt

    session_event_type = _first_not_none(
        data.get("session_event_type"),
        data.get("browser_session_event_type"),
    )
    has_lifecycle = (
        session_event_type is not None
        or _bool_from_data(data, "browser_start_screen_visible", "start_screen_visible") is not None
        or _bool_from_data(data, "browser_game_connected", "game_connected") is not None
        or _number_from_data(data, "browser_game_socket_ready_state", "game_socket_ready_state") is not None
        or alive_amt is not None
        or dead_amt is not None
    )
    if not has_lifecycle:
        runtime_state["recording_lifecycle_uncertain_frames"] = int(
            runtime_state.get("recording_lifecycle_uncertain_frames", 0)
        ) + 1
    else:
        runtime_state["recording_lifecycle_uncertain_frames"] = 0

    reason_parts = _stale_playable_reason_parts(runtime_state, data)
    hard_lifecycle_parts = {
        "play_or_lastscore_visible",
        "socket_not_open",
        "game_disconnected",
        "slither_dead_amt_positive",
        "game_time_stale",
        "lifecycle_uncertain",
        "recent_start_screen_suppressed",
        "session_event_cleared_after_start_screen",
    }
    lifecycle_score = sum(1 for part in reason_parts if part in hard_lifecycle_parts)
    boring_score = sum(1 for part in reason_parts if part in {"mass_unchanged", "low_motion"})
    score = lifecycle_score + min(1, boring_score)
    runtime_state["recording_stale_playable_score"] = score
    runtime_state["recording_stale_playable_reason"] = ",".join(reason_parts) if reason_parts else None

    if score < STALE_PLAYABLE_SCORE_THRESHOLD:
        runtime_state["recording_stale_playable_watchdog_active"] = False
        runtime_state["recording_stale_playable_first_timestamp"] = None
        runtime_state["recording_stale_playable_last_timestamp"] = None
        runtime_state["recording_stale_playable_frame_count"] = 0
        runtime_state["recording_stale_playable_elapsed"] = None
        runtime_state["recording_stale_playable_timeout_active"] = False
        return None

    first = runtime_state.get("recording_stale_playable_first_timestamp")
    if not isinstance(first, (int, float)):
        first = now
        runtime_state["recording_stale_playable_first_timestamp"] = first
    stale_frame_count = int(runtime_state.get("recording_stale_playable_frame_count", 0)) + 1
    elapsed = max(0.0, now - float(first))
    runtime_state["recording_stale_playable_watchdog_active"] = True
    runtime_state["recording_stale_playable_last_timestamp"] = now
    runtime_state["recording_stale_playable_frame_count"] = stale_frame_count
    runtime_state["recording_stale_playable_elapsed"] = elapsed

    if stale_frame_count >= STALE_PLAYABLE_MIN_FRAMES and elapsed >= STALE_PLAYABLE_MIN_SECONDS:
        runtime_state["recording_stale_playable_timeout_active"] = True
        reason = runtime_state.get("recording_stale_playable_reason")
        print(
            "Auto recording stale playable session timed out: "
            f"frames={stale_frame_count} elapsed={elapsed:.2f} reason={reason}"
        )
        return "stale_playable_session_timeout"
    return None


def _auto_recording_start_screen_stop_reason(
    runtime_state: dict[str, object],
    data: dict[str, object],
) -> str | None:
    runtime_state["recording_start_screen_candidate"] = True
    runtime_state["recording_start_screen_stop_suppressed"] = False
    runtime_state["recording_start_screen_stop_suppression_reason"] = None
    snake_data = data.get("my_snake") if isinstance(data.get("my_snake"), dict) else None
    recording_snake_id = runtime_state.get("recording_snake_id")
    snake_id = browser_snake_id(snake_data)
    if data.get("game_dead_mtm_active") is True:
        reset_start_screen_suppression(runtime_state)
        runtime_state["recording_start_screen_candidate"] = True
        return "start_screen"
    if data.get("playing") is False:
        reset_start_screen_suppression(runtime_state)
        runtime_state["recording_start_screen_candidate"] = True
        return "start_screen"
    if snake_data is None:
        reset_start_screen_suppression(runtime_state)
        runtime_state["recording_start_screen_candidate"] = True
        return "start_screen"
    if snake_data.get("playing") is False:
        reset_start_screen_suppression(runtime_state)
        runtime_state["recording_start_screen_candidate"] = True
        return "start_screen"
    if snake_data.get("dead") is True:
        reset_start_screen_suppression(runtime_state)
        runtime_state["recording_start_screen_candidate"] = True
        return "start_screen"
    if snake_data.get("alive") is False:
        reset_start_screen_suppression(runtime_state)
        runtime_state["recording_start_screen_candidate"] = True
        return "start_screen"
    if recording_snake_id is not None and snake_id is not None and snake_id != recording_snake_id:
        reset_start_screen_suppression(runtime_state)
        runtime_state["recording_start_screen_candidate"] = True
        return "start_screen"
    if data.get("my_snake_present") is False:
        reset_start_screen_suppression(runtime_state)
        runtime_state["recording_start_screen_candidate"] = True
        return "start_screen"

    runtime_state["recording_start_screen_stop_suppressed"] = True
    runtime_state["recording_start_screen_stop_suppression_reason"] = "playable_snake_present"
    now = time.time()
    first = runtime_state.get("recording_start_screen_suppressed_first_timestamp")
    if not isinstance(first, (int, float)):
        first = now
        runtime_state["recording_start_screen_suppressed_first_timestamp"] = first
    frame_count = int(runtime_state.get("recording_start_screen_suppressed_frame_count", 0)) + 1
    elapsed = max(0.0, now - float(first))
    runtime_state["recording_start_screen_suppressed_frame_count"] = frame_count
    runtime_state["recording_start_screen_suppressed_last_timestamp"] = now
    runtime_state["recording_start_screen_suppressed_elapsed"] = elapsed
    log_count = int(runtime_state.get("recording_start_screen_suppression_log_count", 0))
    if log_count == 0 or log_count % 300 == 0:
        print(
            "Auto recording start-screen stop suppressed: "
            f"playable snake still present snake_id={snake_id}"
        )
    runtime_state["recording_start_screen_suppression_log_count"] = log_count + 1
    if (
        frame_count > START_SCREEN_SUPPRESSION_MAX_FRAMES
        or elapsed > START_SCREEN_SUPPRESSION_MAX_SECONDS
    ):
        runtime_state["recording_start_screen_stale_timeout_active"] = True
        runtime_state["recording_start_screen_stale_timeout_reason"] = (
            "start_screen_stale_playable_timeout"
        )
        print(
            "Auto recording stale start-screen suppression timed out: "
            f"playable snake still present snake_id={snake_id} "
            f"frames={frame_count} elapsed={elapsed:.2f}"
        )
        return "start_screen_stale_playable_timeout"
    return None


def auto_recording_stop_event(runtime_state: dict[str, object], data: dict[str, object], reason: str) -> dict[str, object]:
    snake_data = data.get("my_snake")
    current_snake_id = browser_snake_id(snake_data)
    event_type = "death" if reason == "death_event" else (
        "death_inferred"
        if reason in {"my_snake_dead", "my_snake_alive_false", "dead_mtm_active"}
        else "session_end"
    )
    event = {
        "type": event_type,
        "reason": reason,
        "previous_snake_id": runtime_state.get("recording_snake_id"),
        "current_snake_id": current_snake_id,
    }
    session_event = data.get("session_event") if isinstance(data.get("session_event"), dict) else None
    if session_event is not None:
        event["reported_event"] = session_event
    if reason == "start_screen_stale_playable_timeout":
        event.update({
            "recording_start_screen_suppressed_frame_count": runtime_state.get(
                "recording_start_screen_suppressed_frame_count"
            ),
            "recording_start_screen_suppressed_elapsed": runtime_state.get(
                "recording_start_screen_suppressed_elapsed"
            ),
            "recording_start_screen_stale_timeout_active": runtime_state.get(
                "recording_start_screen_stale_timeout_active"
            ) is True,
            "recording_start_screen_stale_timeout_reason": runtime_state.get(
                "recording_start_screen_stale_timeout_reason"
            ),
        })
    if reason == "stale_playable_session_timeout":
        event.update({
            "recording_stale_playable_watchdog_active": runtime_state.get(
                "recording_stale_playable_watchdog_active"
            ) is True,
            "recording_stale_playable_score": runtime_state.get(
                "recording_stale_playable_score"
            ),
            "recording_stale_playable_reason": runtime_state.get(
                "recording_stale_playable_reason"
            ),
            "recording_stale_playable_frame_count": runtime_state.get(
                "recording_stale_playable_frame_count"
            ),
            "recording_stale_playable_elapsed": runtime_state.get(
                "recording_stale_playable_elapsed"
            ),
            "recording_stale_playable_timeout_active": runtime_state.get(
                "recording_stale_playable_timeout_active"
            ) is True,
            "recording_mass_unchanged_frames": runtime_state.get(
                "recording_mass_unchanged_frames"
            ),
            "recording_low_motion_frames": runtime_state.get(
                "recording_low_motion_frames"
            ),
            "recording_game_time_stale_frames": runtime_state.get(
                "recording_game_time_stale_frames"
            ),
            "recording_lifecycle_uncertain_frames": runtime_state.get(
                "recording_lifecycle_uncertain_frames"
            ),
            "browser_ui_play_or_lastscore_visible": _bool_from_data(
                data,
                "browser_ui_play_or_lastscore_visible",
            ),
            "browser_game_socket_ready_state": _first_not_none(
                data.get("browser_game_socket_ready_state"),
                data.get("game_socket_ready_state"),
            ),
            "browser_game_connected": _first_not_none(
                _bool_from_data(data, "browser_game_connected"),
                _bool_from_data(data, "game_connected"),
            ),
            "browser_slither_alive_amt": _first_not_none(
                data.get("browser_slither_alive_amt"),
                data.get("slither_alive_amt"),
            ),
            "browser_slither_dead_amt": _first_not_none(
                data.get("browser_slither_dead_amt"),
                data.get("slither_dead_amt"),
            ),
        })
    return event


def start_auto_recording_if_needed(runtime_state: dict[str, object], data: dict[str, object]) -> bool:
    if runtime_state.get("auto_recording_enabled") is not True:
        return False
    if runtime_state.get("manual_recording_override") is True:
        return False
    if isinstance(runtime_state.get("recording_session"), dict):
        return False
    if not is_playable_snake_frame(data):
        return False
    snake_id = browser_snake_id(data.get("my_snake"))
    session = start_recording_session(
        runtime_state,
        source="bot_control",
        recording_source="auto",
    )
    runtime_state["recording_enabled"] = True
    runtime_state["recording_snake_id"] = snake_id
    runtime_state["recording_missing_frame_count"] = 0
    reset_start_screen_suppression(runtime_state)
    print(f"Auto recording start trigger: playable_snake snake_id={snake_id}")
    print(f"Auto session recording started: {session['path']} snake_id={snake_id}")
    return True


def finalize_auto_recording_if_needed(
    runtime_state: dict[str, object],
    data: dict[str, object],
    *,
    decision: dict[str, object] | None = None,
    action: dict[str, object] | None = None,
) -> dict[str, object] | None:
    reason = auto_recording_stop_reason(runtime_state, data)
    if reason is None:
        return None
    print(
        "Auto recording hard stop detected: "
        f"reason={reason} snake_id={runtime_state.get('recording_snake_id')}"
    )
    event = auto_recording_stop_event(runtime_state, data, reason)
    append_recording_record(
        runtime_state,
        raw_data=data,
        decision=decision,
        action=action,
        event=event,
    )
    runtime_state["recording_enabled"] = False
    return finalize_recording_session(runtime_state, reason=reason)


def finalize_active_auto_recording(
    runtime_state: dict[str, object],
    *,
    reason: str,
) -> dict[str, object] | None:
    source = active_recording_source(runtime_state)
    if source != "auto":
        if reason == "extension_disconnected" and source == "manual":
            print("Manual recording active during extension disconnect; leaving session open.")
        return None
    session = runtime_state.get("recording_session")
    previous_snake_id = runtime_state.get("recording_snake_id")
    records = int(session.get("frames_written", 0)) if isinstance(session, dict) else 0
    print(
        "Auto recording hard stop detected: "
        f"reason={reason} snake_id={previous_snake_id}"
    )
    event = {
        "type": "session_end",
        "reason": reason,
        "previous_snake_id": previous_snake_id,
        "records": records,
    }
    append_recording_record(
        runtime_state,
        raw_data={
            "client_runtime": {
                "recording_protocol_version": REQUIRED_RECORDING_PROTOCOL_VERSION,
            },
            "my_snake": None,
            "snakes": [],
            "foods": [],
            "my_snake_present": False,
            "my_snake_id": previous_snake_id,
            "playing": None,
            "alive": None,
            "dead": None,
            "session_event_type": "session_end",
            "session_state_reason": reason,
        },
        decision=None,
        action=None,
        event=event,
    )
    runtime_state["recording_enabled"] = False
    return finalize_recording_session(runtime_state, reason=reason)


def persist_runtime_stats(runtime_state: dict[str, object], *, closed_at: str | None = None) -> dict[str, object]:
    manifest_path: Path = runtime_state["manifest_path"]
    stats = runtime_state.get("stats")
    if not isinstance(stats, dict):
        stats = {"messages_received": 0, "records_written": 0}
        runtime_state["stats"] = stats

    updates: dict[str, object] = {"stats": stats}
    if closed_at is not None:
        updates["closed_at"] = closed_at
    return update_live_run_manifest(manifest_path, **updates)


async def bot_handler(websocket, runtime_state: dict[str, object]):
    client_id = activate_runtime_client(runtime_state)
    print("Extension connected to Live Bot AI!")

    run_manifest = runtime_state["manifest"]
    telemetry_path: Path = runtime_state["telemetry_path"]
    stats = runtime_state["stats"]

    bot_controller = None
    disconnect_reason = None

    try:
        async for message in websocket:
            if not is_active_runtime_client(runtime_state, client_id):
                continue
            stats["messages_received"] += 1
            data = json.loads(message)
            control = data.get("control") if isinstance(data.get("control"), dict) else {}
            bot_enabled = control.get("bot_enabled", True) is not False
            behavior_mode = apply_runtime_behavior_mode(
                runtime_state,
                control.get("behavior_mode") if "behavior_mode" in control else None,
            )
            session_event = (
                data.get("session_event") if isinstance(data.get("session_event"), dict) else None
            )
            response = {
                "bot_enabled": bot_enabled,
                "recording_enabled": runtime_state.get("recording_enabled") is True,
                "observe_only": not bot_enabled,
                "behavior_mode": behavior_mode,
                "recording_started": False,
                "recording_stopped": False,
                "recording_stop_reason": None,
            }
            response.update(recording_response_fields(runtime_state))
            if data.get("control_event_id") is not None:
                response["control_event_id"] = data.get("control_event_id")

            if data.get("control_event") is not None:
                try:
                    append_control_telemetry(telemetry_path, run_manifest["run_id"], data)
                    stats["records_written"] += 1
                except Exception as exc:
                    print(f"Failed to write control telemetry: {exc}")

            if not has_supported_recording_protocol(data):
                warned_clients = runtime_state.get("warned_unsupported_recording_clients")
                if not isinstance(warned_clients, set):
                    warned_clients = set()
                    runtime_state["warned_unsupported_recording_clients"] = warned_clients
                if client_id not in warned_clients:
                    warned_clients.add(client_id)
                    print(
                        "Unsupported or stale extension runtime connected: "
                        f"recording_protocol_version={client_recording_protocol_version(data)!r}; "
                        f"required>={REQUIRED_RECORDING_PROTOCOL_VERSION}. "
                        f"Reload the Firefox extension using {EXTENSION_RUNTIME_HINT}."
                    )
                response["bot_enabled"] = False
                response["observe_only"] = True
                response["recording_enabled"] = False
                response["recording_error"] = (
                    f"stale extension runtime; reload Firefox extension using {EXTENSION_RUNTIME_HINT}"
                )
                await websocket.send(json.dumps(response))
                continue

            recording_result = None
            if is_explicit_recording_control(data):
                requested_recording_enabled = control.get("recording_enabled") is True
                print(
                    "Manual recording toggle received: "
                    f"requested={'ON' if requested_recording_enabled else 'OFF'}, "
                    f"event_id={data.get('control_event_id')}, "
                    f"source={'bot_control' if bot_enabled else 'manual_control'}"
                )
                if requested_recording_enabled:
                    set_recording_enabled(
                        runtime_state,
                        True,
                        source="bot_control" if bot_enabled else "manual_control",
                    )
                    session = runtime_state.get("recording_session")
                    if isinstance(session, dict):
                        response["recording_started"] = True
                        response["recording_path"] = str(session.get("path"))
                        response["recording_source"] = "manual"
                        print(f"Manual recording started: {session.get('path')}")
                    print(
                        "Manual recording state: "
                        f"{'ON' if runtime_state.get('recording_enabled') is True else 'OFF'}"
                    )
                else:
                    recording_result = set_recording_enabled(
                        runtime_state,
                        False,
                        source="bot_control" if bot_enabled else "manual_control",
                        stop_reason="manual_stop",
                    )
                    if recording_result is not None:
                        response["recording_stopped"] = True
                        response["recording_path"] = recording_result["path"]
                        response["recording_source"] = recording_result.get("recording_source")
                        response["recording_stop_reason"] = recording_result["reason"]
                        print(
                            f"Manual recording stopped: {recording_result['path']} "
                            f"({recording_result['frames_written']} records, "
                            f"reason={recording_result['reason']})"
                        )
                    else:
                        print("Manual recording stop requested, but no active session was open.")
                response["recording_enabled"] = runtime_state.get("recording_enabled") is True

            auto_stop_result = finalize_auto_recording_if_needed(runtime_state, data)
            if auto_stop_result is not None:
                response["recording_stopped"] = True
                response["recording_path"] = auto_stop_result["path"]
                response["recording_source"] = auto_stop_result.get("recording_source")
                response["recording_stop_reason"] = auto_stop_result["reason"]
                response.update(recording_response_fields(runtime_state))
                response["recording_stopped"] = True
                response["recording_path"] = auto_stop_result["path"]
                response["recording_source"] = "auto"
                response["recording_stop_reason"] = auto_stop_result["reason"]
                await websocket.send(json.dumps(response))
                continue
            auto_started = start_auto_recording_if_needed(runtime_state, data)
            if auto_started:
                session = runtime_state.get("recording_session")
                response["recording_started"] = True
                response["recording_source"] = "auto"
                response["recording_path"] = str(session.get("path")) if isinstance(session, dict) else None

            if session_event is not None and auto_stop_result is None:
                append_recording_record(
                    runtime_state,
                    raw_data=data,
                    decision=None,
                    action=None,
                    event=session_event,
                )

            my_snake_data = data.get("my_snake")
            snakes_data = data.get("snakes", [])
            foods_data = data.get("foods", [])
            map_radius = finite_number_or_none(data.get("map_radius")) or 40000.0

            if not my_snake_data:
                response.update(recording_response_fields(runtime_state))
                stopped_result = recording_result or auto_stop_result
                if stopped_result is not None:
                    response["recording_stopped"] = True
                    response["recording_path"] = stopped_result["path"]
                    response["recording_source"] = stopped_result.get("recording_source")
                    response["recording_stop_reason"] = stopped_result["reason"]
                await websocket.send(json.dumps(response))
                continue

            Config.WORLD_RADIUS = map_radius
            Config.AI_VISION_RADIUS = 3000.0
            Config.AI_THREAT_VISION_RADIUS = 6500.0
            Config.BASE_RADIUS = 40.0

            my_snake = snake_from_browser_payload(
                my_snake_data,
                map_radius=map_radius,
                default_id=1,
                is_player=True,
            )

            if bot_controller is None:
                bot_controller = BotController(my_snake)
            else:
                bot_controller.snake = my_snake

            enemy_snakes = enemy_snakes_from_browser_payloads(
                snakes_data,
                map_radius=map_radius,
            )

            foods = [
                food_from_browser_payload(f_data, map_radius=map_radius)
                for f_data in foods_data
                if isinstance(f_data, dict)
            ]

            decision = None
            action_payload = None
            action = None
            if bot_enabled:
                apply_runtime_behavior_mode(runtime_state)
                raw_hazard = raw_hazard_from_browser_state(data, map_radius=map_radius).as_dict()
                action = bot_controller.update(enemy_snakes, foods, raw_hazard=raw_hazard)
                decision = bot_controller.last_decision
                action_payload = {
                    "target_angle": action.target_angle,
                    "boost": action.boost,
                }

                try:
                    with telemetry_path.open("a", encoding="utf-8") as handle:
                        telemetry_record = {
                            "timestamp": time.time(),
                            "run_id": run_manifest["run_id"],
                            "raw_data": data,
                            "decision": decision,
                            "action": action_payload,
                        }
                        handle.write(json.dumps(telemetry_record) + "\n")
                    stats["records_written"] += 1
                except Exception as exc:
                    print(f"Failed to write telemetry: {exc}")

            try:
                append_recording_record(
                    runtime_state,
                    raw_data=data,
                    decision=decision,
                    action=action_payload,
                )
            except Exception as exc:
                print(f"Failed to write session recording: {exc}")

            if bot_enabled and action is not None:
                target_x = my_snake_data["x"] + math.cos(action.target_angle) * 1000
                target_y = my_snake_data["y"] + math.sin(action.target_angle) * 1000

                response["target_x"] = target_x
                response["target_y"] = target_y
                response["boost"] = action.boost
                response["decision"] = runtime_decision_metadata(decision)
            else:
                response["decision"] = None

            response.update(recording_response_fields(runtime_state))
            if auto_stop_result is not None:
                response["recording_stopped"] = True
                response["recording_path"] = auto_stop_result["path"]
                response["recording_source"] = auto_stop_result.get("recording_source")
                response["recording_stop_reason"] = auto_stop_result["reason"]
            elif recording_result is not None:
                response["recording_stopped"] = True
                response["recording_path"] = recording_result["path"]
                response["recording_source"] = recording_result.get("recording_source")
                response["recording_stop_reason"] = recording_result["reason"]
            if auto_started:
                response["recording_started"] = True
                response["recording_source"] = "auto"
            await websocket.send(json.dumps(response))
        disconnect_reason = "extension_disconnected"
    except websockets.exceptions.ConnectionClosed:
        print("Extension disconnected.")
        disconnect_reason = "extension_disconnected"
    except Exception as exc:
        print(f"Error: {exc}")
        import traceback

        traceback.print_exc()
    finally:
        if disconnect_reason is not None and is_active_runtime_client(runtime_state, client_id):
            finalize_active_auto_recording(runtime_state, reason=disconnect_reason)
        persist_runtime_stats(runtime_state, closed_at=utc_timestamp_iso())


async def main():
    runtime_state = create_runtime_state()
    manifest = runtime_state["manifest"]
    manifest_path: Path = runtime_state["manifest_path"]
    telemetry_path: Path = runtime_state["telemetry_path"]

    print("Starting Live Bot AI on ws://localhost:8765 ...")
    print("Waiting for the Slither.io browser extension to connect...")
    print(f"Repo root: {REPO_ROOT}")
    print(f"Live run id: {manifest['run_id']}")
    print(f"Manifest: {manifest_path}")
    print(f"Telemetry: {telemetry_path}")
    print(
        "Auto recording: "
        f"{'enabled' if runtime_state.get('auto_recording_enabled') is True else 'disabled'}"
    )
    try:
        async with websockets.serve(
            lambda ws: bot_handler(ws, runtime_state),
            "localhost",
            8765,
            logger=logging.getLogger("websockets"),
        ):
            await asyncio.Future()
    finally:
        finalize_active_auto_recording(runtime_state, reason="bridge_shutdown")
        persist_runtime_stats(runtime_state, closed_at=utc_timestamp_iso())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutting down bot server.")
