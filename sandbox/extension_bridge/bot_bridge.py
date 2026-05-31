from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

import websockets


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
        "behavior_mode": "normal",
        "active_client_id": None,
        "next_client_id": 0,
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
    if runtime_state.get("recording_enabled") is enabled:
        return None
    runtime_state["recording_enabled"] = enabled
    if enabled:
        start_recording_session(runtime_state, source=source)
        return None
    return finalize_recording_session(runtime_state, reason=stop_reason)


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
        "mode": recording_mode,
        "frames_written": 0,
    }
    runtime_state["recording_session"] = session
    runtime_state["last_recording_result"] = None
    print(f"Started session recording: {recording_path}")
    return session


def _compact_heading_quality(quality: object) -> dict[str, object] | None:
    if not isinstance(quality, dict):
        return None
    return {
        "open_space_score": quality.get("open_space_score"),
        "collision_risk": quality.get("collision_risk"),
        "enemy_head_intercept_risk": quality.get("enemy_head_intercept_risk"),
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
        "body_clearance_delta": quality.get("body_clearance_delta"),
        "min_clearance_delta": quality.get("min_clearance_delta"),
        "collision_risk_delta": quality.get("collision_risk_delta"),
        "collision_count_delta": quality.get("collision_count_delta"),
        "quality_score_delta": quality.get("quality_score_delta"),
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
    compact = {
        "timestamp": time.time(),
        "source": source,
        "snake_id": my_snake.get("id"),
        "x": my_snake.get("x"),
        "y": my_snake.get("y"),
        "mass": my_snake.get("mass"),
        "speed": my_snake.get("speed"),
        "strategy_mode": decision.get("strategy_mode") if isinstance(decision, dict) else None,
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
        "closing_threat_count": decision.get("closing_threat_count") if isinstance(decision, dict) else None,
        "nearest_body_clearance": decision.get("nearest_body_clearance") if isinstance(decision, dict) else None,
        "nearest_body_clearance_delta_5": decision.get("nearest_body_clearance_delta_5") if isinstance(decision, dict) else None,
        "nearest_body_clearance_delta_15": decision.get("nearest_body_clearance_delta_15") if isinstance(decision, dict) else None,
        "escape_progress_score": decision.get("escape_progress_score") if isinstance(decision, dict) else None,
        "escape_progress_delta_5": decision.get("escape_progress_delta_5") if isinstance(decision, dict) else None,
        "escape_progress_delta_15": decision.get("escape_progress_delta_15") if isinstance(decision, dict) else None,
        "projected_collision_chain_length": decision.get("projected_collision_chain_length") if isinstance(decision, dict) else None,
        "dominant_body_snake_id": decision.get("dominant_body_snake_id") if isinstance(decision, dict) else None,
        "gap_width_best": decision.get("gap_width_best") if isinstance(decision, dict) else None,
        "gap_width_delta_5": decision.get("gap_width_delta_5") if isinstance(decision, dict) else None,
        "best_gap_heading": decision.get("best_gap_heading") if isinstance(decision, dict) else None,
        "best_gap_closing_rate": decision.get("best_gap_closing_rate") if isinstance(decision, dict) else None,
        "trap_basin_id": decision.get("trap_basin_id") if isinstance(decision, dict) else None,
        "recent_basin_reentry": decision.get("recent_basin_reentry") if isinstance(decision, dict) else None,
        "requested_heading_quality": _compact_heading_quality(decision.get("requested_heading_quality")) if isinstance(decision, dict) else None,
        "final_heading_quality": _compact_heading_quality(decision.get("final_heading_quality")) if isinstance(decision, dict) else None,
        "safetygate_fallback_quality": _compact_fallback_quality(decision.get("safetygate_fallback_quality")) if isinstance(decision, dict) else None,
        "visible_food_count": decision.get("visible_food_count") if isinstance(decision, dict) else None,
        "visible_snake_count": decision.get("visible_snake_count") if isinstance(decision, dict) else None,
        "raw_food_count": len(foods),
        "raw_snake_count": len(snakes),
        "action": action,
    }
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

    recording_path = session["path"]
    with recording_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    session["frames_written"] = int(session.get("frames_written", 0)) + 1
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
    }
    runtime_state["recording_session"] = None
    runtime_state["last_recording_result"] = result
    print(
        f"Finished session recording: {result['path']} "
        f"({result['frames_written']} records, reason={reason})"
    )
    return result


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

    try:
        async for message in websocket:
            if not is_active_runtime_client(runtime_state, client_id):
                continue
            stats["messages_received"] += 1
            data = json.loads(message)
            control = data.get("control") if isinstance(data.get("control"), dict) else {}
            bot_enabled = control.get("bot_enabled", True) is not False
            recording_enabled = control.get("recording_enabled", False) is True
            behavior_mode = apply_runtime_behavior_mode(
                runtime_state,
                control.get("behavior_mode") if "behavior_mode" in control else None,
            )
            session_event = (
                data.get("session_event") if isinstance(data.get("session_event"), dict) else None
            )
            response = {
                "bot_enabled": bot_enabled,
                "recording_enabled": recording_enabled,
                "observe_only": not bot_enabled,
                "behavior_mode": behavior_mode,
            }

            recording_result = None
            if recording_enabled:
                set_recording_enabled(
                    runtime_state,
                    True,
                    source="bot_control" if bot_enabled else "manual_control",
                )
            else:
                recording_result = set_recording_enabled(
                    runtime_state,
                    False,
                    source="bot_control" if bot_enabled else "manual_control",
                    stop_reason="manual_stop",
                )
                if recording_result is not None:
                    response["recording_enabled"] = False
                    response["recording_stopped"] = True
                    response["recording_path"] = recording_result["path"]

            if session_event is not None:
                append_recording_record(
                    runtime_state,
                    raw_data=data,
                    decision=None,
                    action=None,
                    event=session_event,
                )
                if session_event.get("type") == "death":
                    runtime_state["recording_enabled"] = False
                    recording_result = finalize_recording_session(runtime_state, reason="death_event")
                    if recording_result is not None:
                        response["recording_enabled"] = False
                        response["recording_stopped"] = True
                        response["recording_path"] = recording_result["path"]

            my_snake_data = data.get("my_snake")
            snakes_data = data.get("snakes", [])
            foods_data = data.get("foods", [])
            map_radius = data.get("map_radius", 40000)

            if not my_snake_data:
                await websocket.send(json.dumps(response))
                continue

            Config.WORLD_RADIUS = map_radius
            Config.AI_VISION_RADIUS = 3000.0
            Config.AI_THREAT_VISION_RADIUS = 6500.0
            Config.BASE_RADIUS = 40.0

            my_x = my_snake_data["x"] - map_radius
            my_y = my_snake_data["y"] - map_radius

            my_id = hash(my_snake_data.get("id", 1)) % 1000000
            my_snake = Snake(my_id, my_x, my_y, my_snake_data.get("angle", 0))
            my_snake.wang = my_snake_data.get("wang", my_snake_data.get("angle", 0))
            my_snake.mass = my_snake_data.get("mass", 10)
            my_snake.radius = Config.BASE_RADIUS + (my_snake.mass * 0.05)

            trail_data = my_snake_data.get("trail", [])
            my_snake.trail = deque(
                [Vector2(pt["x"] - map_radius, pt["y"] - map_radius) for pt in trail_data]
            )
            my_snake.segments = list(my_snake.trail)

            if bot_controller is None:
                bot_controller = BotController(my_snake)
            else:
                bot_controller.snake = my_snake

            enemy_snakes = []
            for s_data in snakes_data:
                e_id = hash(s_data.get("id", 2)) % 1000000
                enemy = Snake(
                    e_id,
                    s_data["x"] - map_radius,
                    s_data["y"] - map_radius,
                    s_data.get("angle", 0),
                )
                enemy.wang = s_data.get("wang", s_data.get("angle", 0))
                enemy.is_dead = s_data.get("dead", False)
                enemy.mass = s_data.get("mass", 10)
                enemy.radius = Config.BASE_RADIUS + (enemy.mass * 0.05)

                enemy_trail = s_data.get("trail", [])
                enemy.trail = deque(
                    [Vector2(pt["x"] - map_radius, pt["y"] - map_radius) for pt in enemy_trail]
                )
                enemy.segments = list(enemy.trail)

                if not enemy.is_dead:
                    enemy_snakes.append(enemy)

            foods = [
                FoodItem(
                    f_data["x"] - map_radius,
                    f_data["y"] - map_radius,
                    f_data.get("value", 1),
                )
                for f_data in foods_data
            ]

            decision = None
            action_payload = None
            action = None
            if bot_enabled:
                apply_runtime_behavior_mode(runtime_state)
                action = bot_controller.update(enemy_snakes, foods)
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

            await websocket.send(json.dumps(response))

    except websockets.exceptions.ConnectionClosed:
        print("Extension disconnected.")
    except Exception as exc:
        print(f"Error: {exc}")
        import traceback

        traceback.print_exc()
    finally:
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
    async with websockets.serve(lambda ws: bot_handler(ws, runtime_state), "localhost", 8765):
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutting down bot server.")
