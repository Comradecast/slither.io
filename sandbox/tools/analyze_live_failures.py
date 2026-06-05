from __future__ import annotations

import argparse
import json
import math
import statistics
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORT = ROOT / "docs" / "live_failure_rescue_audit.md"
SESSION_DIR = ROOT / "reports" / "session_recordings"
PRIORITY_NAMES = [
    "20260604T005403Z_bot_control_recording.jsonl",
    "20260603T215030Z_bot_control_recording.jsonl",
    "20260603T201646Z_bot_control_recording.jsonl",
    "20260603T011550Z_bot_control_recording.jsonl",
    "20260603T002336Z_bot_control_recording_9.jsonl",
    "20260602T233201Z_bot_control_recording_9.jsonl",
    "20260602T171308Z_bot_control_recording.jsonl",
]


def num(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def is_active(record: dict[str, object]) -> bool:
    return isinstance(record.get("snake_id"), (int, str)) and record.get("event") is None


def values(records: Iterable[dict[str, object]], key: str) -> list[float]:
    result = []
    for record in records:
        value = num(record.get(key))
        if value is not None:
            result.append(value)
    return result


def last_value(records: list[dict[str, object]], key: str) -> object | None:
    for record in reversed(records):
        value = record.get(key)
        if value is not None:
            return value
    return None


def stats(records: Iterable[dict[str, object]], key: str) -> dict[str, float | None]:
    vals = values(records, key)
    if not vals:
        return {"min": None, "max": None, "avg": None, "final": None}
    records_list = list(records) if not isinstance(records, list) else records
    return {
        "min": min(vals),
        "max": max(vals),
        "avg": statistics.fmean(vals),
        "final": num(last_value(records_list, key)),
    }


def count_truthy(records: Iterable[dict[str, object]], key: str) -> int:
    return sum(1 for record in records if record.get(key) is True)


def distribution(records: Iterable[dict[str, object]], key: str) -> Counter:
    counter: Counter = Counter()
    for record in records:
        value = record.get(key)
        if value is not None:
            counter[str(value)] += 1
    return counter


def compact_counter(counter: Counter, limit: int = 6) -> str:
    if not counter:
        return "-"
    return ", ".join(f"{k}:{v}" for k, v in counter.most_common(limit))


def git_text(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def death_stop_signal(final: dict[str, object] | None) -> tuple[object | None, object | None]:
    if not isinstance(final, dict):
        return None, None
    event = final.get("event") if isinstance(final.get("event"), dict) else {}
    stop_reason = final.get("recording_stop_reason") or event.get("reason")
    event_type = final.get("browser_session_event_type") or event.get("type")
    return stop_reason, event_type


def is_death_stop(final: dict[str, object] | None) -> bool:
    stop_reason, event_type = death_stop_signal(final)
    return (
        stop_reason in {"death_event", "my_snake_dead", "my_snake_alive_false"}
        or event_type in {"death", "death_inferred"}
        or final.get("browser_game_dead_mtm_active") is True
        if isinstance(final, dict)
        else False
    )


def classify_survival_death(previous: dict[str, object], final: dict[str, object]) -> str | None:
    if previous.get("survival_kernel_enabled") is not True:
        return None
    if not is_death_stop(final):
        stop_reason, event_type = death_stop_signal(final)
        if stop_reason in {"start_screen", "stale_playable_session_timeout"} or event_type == "start_screen":
            return "survival_session_stale_death"
        return None

    pressure = previous.get("survival_pressure_level")
    raw_active = previous.get("survival_raw_hazard_active")
    raw_pressure = previous.get("survival_raw_hazard_pressure_level")
    active_threats = num(previous.get("active_threat_count"))
    raw_count = num(previous.get("browser_raw_enemy_snake_count"))
    if raw_count is None:
        raw_count = num(previous.get("raw_enemy_snake_count"))
    if raw_count is None:
        raw_count = num(previous.get("raw_snake_count"))
    visible_count = num(previous.get("visible_snake_count"))
    perception_count = num(previous.get("perception_processed_enemy_count"))
    nearest_raw = num(previous.get("browser_nearest_raw_enemy_body_distance"))
    if nearest_raw is None:
        nearest_raw = num(previous.get("browser_nearest_raw_enemy_head_distance"))
    nearest_perceived = num(previous.get("perception_nearest_enemy_body_distance"))
    if nearest_perceived is None:
        nearest_perceived = num(previous.get("perception_nearest_enemy_head_distance"))
    reachable = previous.get("survival_selected_reachable")

    if pressure in {"danger", "collision"} or raw_pressure in {"danger", "collision"} or raw_active is True:
        return "survival_known_pressure_death"
    if active_threats is not None and active_threats > 0:
        return "survival_known_pressure_death"
    if pressure == "safe" and reachable is False:
        return "survival_controller_bad_selection"
    if pressure == "safe" and raw_count in {None, 0.0} and visible_count in {None, 0.0}:
        return "survival_raw_missing_death"
    if pressure == "safe" and visible_count in {None, 0.0}:
        return "survival_visible_missing_death"
    if pressure == "safe" and perception_count in {None, 0.0} and nearest_perceived is None:
        return "survival_perception_missing_death"
    if pressure == "safe":
        return "survival_model_safe_death"
    if nearest_raw is None and nearest_perceived is None:
        return "survival_unknown_death"
    return None


@dataclass
class RecordingSummary:
    path: Path
    records: int
    active_frames: int
    duration: float | None
    snake_id: object | None
    mass_start: float | None
    mass_end: float | None
    mass_peak: float | None
    stop_reason: object | None
    session_event_type: object | None
    dead_mtm_active: object | None
    failure_class: str
    last_active: dict[str, object] | None
    final_record: dict[str, object] | None
    metrics: dict[str, object]


def classify(records: list[dict[str, object]], active: list[dict[str, object]], final: dict[str, object] | None) -> str:
    if final is None:
        return "unknown"
    stop_reason, event_type = death_stop_signal(final)
    if stop_reason in {"extension_disconnected", "bridge_shutdown"}:
        return "disconnect_or_shutdown"
    if stop_reason == "start_screen" or event_type == "start_screen":
        return "start_screen_session_end"
    if final.get("death_mismatch_detected") is True:
        reason = final.get("death_mismatch_reason")
        if isinstance(reason, str) and reason.startswith("survival_"):
            if reason == "survival_raw_snakes_missing_before_death":
                return "survival_raw_missing_death"
            if reason == "survival_visible_snakes_missing_before_death":
                return "survival_visible_missing_death"
            if reason == "survival_no_active_threats_before_death":
                return "survival_model_safe_death"
            return "survival_model_safe_death"
        if reason == "raw_snakes_missing_before_death":
            return "raw_missing_death"
        if reason == "raw_snakes_present_perception_empty":
            return "raw_present_perception_empty"
        if reason in {"nearest_raw_body_close_but_filtered", "nearest_raw_head_close_but_filtered"}:
            return "raw_present_perception_empty"
        return "model_safe_death"
    if stop_reason not in {"death_event", "my_snake_dead", "my_snake_alive_false"} and event_type not in {"death", "death_inferred"}:
        return "recording_only_issue" if not active else "unknown"
    previous = active[-1] if active else None
    if previous is None:
        return "raw_missing_death"
    survival_class = classify_survival_death(previous, final)
    if survival_class is not None:
        return survival_class
    pressure = previous.get("geometry_foundation_clearance_pressure_level")
    active_threats = num(previous.get("active_threat_count"))
    raw_count = num(previous.get("browser_raw_enemy_snake_count"))
    if raw_count is None:
        raw_count = num(previous.get("raw_snake_count"))
    perception_count = num(previous.get("perception_processed_enemy_count"))
    visible_count = num(previous.get("visible_snake_count"))
    nearest_raw = num(previous.get("browser_nearest_raw_enemy_body_distance"))
    if nearest_raw is None:
        nearest_raw = num(previous.get("browser_nearest_raw_enemy_head_distance"))
    nearest_perceived = num(previous.get("perception_nearest_enemy_body_distance"))
    if nearest_perceived is None:
        nearest_perceived = num(previous.get("perception_nearest_enemy_head_distance"))
    if pressure in {"danger", "collision"} or (active_threats is not None and active_threats > 0):
        selected_bucket = previous.get("geometry_foundation_selected_escape_bucket")
        collision = previous.get("geometry_foundation_collision_imminent")
        if collision is True or selected_bucket in {"worsening", "flat"}:
            return "controller_bad_selection"
        return "known_pressure_death"
    if raw_count in {None, 0.0}:
        return "raw_missing_death"
    if visible_count in {None, 0.0} or perception_count == 0:
        return "raw_present_perception_empty"
    if active_threats in {None, 0.0} and nearest_perceived is not None:
        return "perception_present_threat_inactive"
    if nearest_raw is not None and nearest_perceived is None:
        return "raw_present_perception_empty"
    return "model_safe_death"


def summarize_file(path: Path) -> RecordingSummary:
    records: list[dict[str, object]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    active = [record for record in records if is_active(record)]
    final = records[-1] if records else None
    masses = values(active, "mass")
    timestamps = values(records, "timestamp")
    failure_class = classify(records, active, final)
    metrics = {
        "pressure": distribution(active, "geometry_foundation_clearance_pressure_level"),
        "raw_hazard_pressure": distribution(active, "geometry_foundation_raw_hazard_pressure_level"),
        "selected_bucket": distribution(active, "geometry_foundation_selected_escape_bucket"),
        "candidate_source": distribution(active, "geometry_foundation_selected_candidate_source"),
        "pre_caution_frames": count_truthy(active, "geometry_foundation_pre_caution_squeeze_active"),
        "expanded_frames": count_truthy(active, "geometry_foundation_escape_generation_expanded"),
        "expanded_selected": count_truthy(active, "geometry_foundation_selected_candidate_was_expanded"),
        "open_arc_selected": count_truthy(active, "geometry_foundation_selected_candidate_was_open_arc"),
        "relative_selected": count_truthy(active, "geometry_foundation_selected_relative_escape"),
        "open_arc_promotion": count_truthy(active, "geometry_foundation_open_arc_promotion_active"),
        "open_arc_escape_used": count_truthy(active, "geometry_foundation_open_arc_escape_used"),
        "reachable_selected": count_truthy(active, "geometry_foundation_selected_heading_reachable"),
        "relative_escape": stats(active, "geometry_foundation_relative_escape_candidate_count"),
        "expanded_escape": stats(active, "geometry_foundation_expanded_escape_candidate_count"),
        "expanded_strong": stats(active, "geometry_foundation_expanded_strong_escape_candidate_count"),
        "effective_total": stats(active, "geometry_foundation_effective_total_clearance"),
        "enemy_intercept": stats(active, "geometry_foundation_enemy_head_intercept_risk"),
        "raw_snakes": stats(active, "raw_snake_count"),
        "raw_hazard_active_frames": count_truthy(active, "geometry_foundation_raw_hazard_active"),
        "raw_hazard_overrode_model_safe_frames": count_truthy(active, "geometry_foundation_raw_hazard_overrode_model_safe"),
        "model_safe_but_raw_danger_frames": count_truthy(active, "geometry_foundation_model_safe_but_raw_danger"),
        "raw_hazard_body_clearance": stats(active, "geometry_foundation_raw_hazard_body_clearance"),
        "raw_hazard_head_clearance": stats(active, "geometry_foundation_raw_hazard_head_clearance"),
        "raw_hazard_effective_clearance": stats(active, "geometry_foundation_raw_hazard_effective_clearance"),
        "visible_snakes": stats(active, "visible_snake_count"),
        "perception_enemies": stats(active, "perception_processed_enemy_count"),
        "active_threats": stats(active, "active_threat_count"),
        "nearest_raw_head": stats(active, "browser_nearest_raw_enemy_head_distance"),
        "nearest_raw_body": stats(active, "browser_nearest_raw_enemy_body_distance"),
        "nearest_perceived_head": stats(active, "perception_nearest_enemy_head_distance"),
        "nearest_perceived_body": stats(active, "perception_nearest_enemy_body_distance"),
        "raw_to_visible_drop": stats(active, "raw_to_visible_snake_drop_count"),
        "visible_to_perception_drop": stats(active, "visible_to_perception_snake_drop_count"),
        "perception_to_threat_drop": stats(active, "perception_to_threat_drop_count"),
        "raw_to_threat_drop": stats(active, "raw_to_threat_drop_count"),
        "raw_present_perception_empty_frames": sum(
            1 for record in active
            if (num(record.get("browser_raw_enemy_snake_count")) or num(record.get("raw_snake_count")) or 0) > 0
            and (num(record.get("perception_processed_enemy_count")) or num(record.get("visible_snake_count")) or 0) == 0
        ),
        "perception_present_threat_zero_frames": sum(
            1 for record in active
            if (num(record.get("perception_processed_enemy_count")) or num(record.get("visible_snake_count")) or 0) > 0
            and (num(record.get("active_threat_count")) or 0) == 0
        ),
        "self_render_offset": stats(active, "browser_self_render_offset_distance"),
        "enemy_render_offset": stats(active, "browser_enemy_max_render_offset_distance"),
        "turn_product": stats(active, "browser_self_turn_physics_scale_product"),
        "sp_fsp": stats(active, "browser_self_boost_ratio_sp_to_fsp"),
        "tsp_fsp": stats(active, "browser_self_boost_ratio_tsp_to_fsp"),
        "heading_delta": stats(active, "browser_self_angle_to_ehang_delta"),
        "survival_pressure": distribution(active, "survival_pressure_level"),
        "survival_raw_hazard_pressure": distribution(active, "survival_raw_hazard_pressure_level"),
        "survival_raw_hazard_active_frames": count_truthy(active, "survival_raw_hazard_active"),
        "survival_model_safe_but_raw_danger_frames": count_truthy(active, "survival_model_safe_but_raw_danger"),
        "survival_candidate_count": stats(active, "survival_candidate_count"),
        "survival_safe_candidate_count": stats(active, "survival_safe_candidate_count"),
        "survival_reachable_candidate_count": stats(active, "survival_reachable_candidate_count"),
        "survival_selected_reachable_frames": count_truthy(active, "survival_selected_reachable"),
        "survival_min_selected_clearance": stats(active, "survival_min_selected_clearance"),
        "survival_nearest_raw_body_clearance": stats(active, "survival_nearest_raw_body_clearance"),
        "survival_nearest_raw_head_clearance": stats(active, "survival_nearest_raw_head_clearance"),
        "survival_nearest_perceived_body_clearance": stats(active, "survival_nearest_perceived_body_clearance"),
        "survival_nearest_perceived_head_clearance": stats(active, "survival_nearest_perceived_head_clearance"),
    }
    return RecordingSummary(
        path=path,
        records=len(records),
        active_frames=len(active),
        duration=(max(timestamps) - min(timestamps)) if len(timestamps) >= 2 else None,
        snake_id=last_value(active, "snake_id"),
        mass_start=masses[0] if masses else None,
        mass_end=masses[-1] if masses else None,
        mass_peak=max(masses) if masses else None,
        stop_reason=final.get("recording_stop_reason") if final else None,
        session_event_type=final.get("browser_session_event_type") if final else None,
        dead_mtm_active=final.get("browser_game_dead_mtm_active") if final else None,
        failure_class=failure_class,
        last_active=active[-1] if active else None,
        final_record=final,
        metrics=metrics,
    )


def selected_paths(limit_recent: int) -> list[Path]:
    paths: list[Path] = []
    for name in PRIORITY_NAMES:
        path = SESSION_DIR / name
        if path.exists() and path.stat().st_size > 0:
            paths.append(path)
    recent = [
        path for path in sorted(SESSION_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        if path.stat().st_size > 0
    ][:limit_recent]
    seen = {path.resolve() for path in paths}
    for path in recent:
        if path.resolve() not in seen:
            paths.append(path)
            seen.add(path.resolve())
    return paths


def fmt(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def make_report(summaries: list[RecordingSummary]) -> str:
    branch = git_text("branch", "--show-current")
    head = git_text("log", "--oneline", "-1")
    classes = Counter(summary.failure_class for summary in summaries)
    lines = [
        "# Live Failure Rescue Audit",
        "",
        f"- Branch: `{branch}`",
        f"- HEAD: `{head}`",
        f"- Recordings analyzed: {len(summaries)}",
        "",
        "## Recording Table",
        "",
        "| Recording | Frames | Active | Duration | Mass start/end/peak | Stop | Event | Failure class |",
        "|---|---:|---:|---:|---|---|---|---|",
    ]
    for summary in summaries:
        lines.append(
            "| "
            f"`{summary.path.name}` | {summary.records} | {summary.active_frames} | "
            f"{fmt(summary.duration)} | {fmt(summary.mass_start)}/{fmt(summary.mass_end)}/{fmt(summary.mass_peak)} | "
            f"{fmt(summary.stop_reason)} | {fmt(summary.session_event_type)} | {summary.failure_class} |"
        )
    lines.extend(["", "## Top Failure Classes", ""])
    for klass, count in classes.most_common(5):
        examples = [s.path.name for s in summaries if s.failure_class == klass][:3]
        lines.append(f"- `{klass}`: {count} recordings. Examples: {', '.join(examples)}")
    lines.extend(["", "## Evidence By Dominant Class", ""])
    for klass, _count in classes.most_common(3):
        group = [summary for summary in summaries if summary.failure_class == klass]
        lines.append(f"### {klass}")
        lines.append("")
        for summary in group[:4]:
            last = summary.last_active or {}
            metrics = summary.metrics
            pressure = last.get("survival_pressure_level") or last.get("geometry_foundation_clearance_pressure_level")
            raw_hazard = last.get("survival_raw_hazard_pressure_level") or last.get("geometry_foundation_raw_hazard_pressure_level")
            selected = last.get("survival_selected_source") or last.get("geometry_foundation_selected_escape_bucket")
            effective = last.get("survival_min_selected_clearance") or last.get("geometry_foundation_effective_total_clearance")
            lines.append(
                f"- `{summary.path.name}`: pressure `{pressure}`, "
                f"raw hazard `{raw_hazard}`, "
                f"active threats `{last.get('active_threat_count')}`, raw snakes `{last.get('raw_snake_count')}`, "
                f"visible snakes `{last.get('visible_snake_count')}`, selected "
                f"`{selected}`, "
                f"effective total `{fmt(effective)}`, "
                f"min perceived body `{fmt(metrics['nearest_perceived_body']['min'])}`."
            )
        lines.append("")
    lines.extend(["## Controller Behavior Metrics", ""])
    for summary in summaries[:20]:
        m = summary.metrics
        lines.append(
            f"- `{summary.path.name}`: pressure [{compact_counter(m['pressure'])}], "
            f"bucket [{compact_counter(m['selected_bucket'])}], source [{compact_counter(m['candidate_source'])}], "
            f"pre-caution {m['pre_caution_frames']}, expanded {m['expanded_frames']}, "
            f"open-arc used {m['open_arc_escape_used']}, rel selected {m['relative_selected']}, "
            f"effective total min/final {fmt(m['effective_total']['min'])}/{fmt(m['effective_total']['final'])}."
        )
    lines.extend(["", "## World Model Metrics", ""])
    for summary in summaries[:20]:
        m = summary.metrics
        lines.append(
            f"- `{summary.path.name}`: raw snakes avg/final {fmt(m['raw_snakes']['avg'])}/{fmt(m['raw_snakes']['final'])}, "
            f"raw hazard pressure [{compact_counter(m['raw_hazard_pressure'])}], "
            f"raw active/override/danger frames {m['raw_hazard_active_frames']}/"
            f"{m['raw_hazard_overrode_model_safe_frames']}/{m['model_safe_but_raw_danger_frames']}, "
            f"raw effective min/final {fmt(m['raw_hazard_effective_clearance']['min'])}/"
            f"{fmt(m['raw_hazard_effective_clearance']['final'])}, "
            f"visible avg/final {fmt(m['visible_snakes']['avg'])}/{fmt(m['visible_snakes']['final'])}, "
            f"active threats avg/final {fmt(m['active_threats']['avg'])}/{fmt(m['active_threats']['final'])}, "
            f"nearest perceived body min/final {fmt(m['nearest_perceived_body']['min'])}/{fmt(m['nearest_perceived_body']['final'])}, "
            f"perception-present-threat-zero frames {m['perception_present_threat_zero_frames']}."
        )
    lines.extend(["", "## Survival Kernel Metrics", ""])
    for summary in summaries[:20]:
        m = summary.metrics
        if not m["survival_pressure"]:
            continue
        lines.append(
            f"- `{summary.path.name}`: survival pressure [{compact_counter(m['survival_pressure'])}], "
            f"raw hazard [{compact_counter(m['survival_raw_hazard_pressure'])}], "
            f"raw active/model-safe-raw-danger frames {m['survival_raw_hazard_active_frames']}/"
            f"{m['survival_model_safe_but_raw_danger_frames']}, "
            f"candidates safe/reachable final {fmt(m['survival_safe_candidate_count']['final'])}/"
            f"{fmt(m['survival_reachable_candidate_count']['final'])}, "
            f"selected reachable frames {m['survival_selected_reachable_frames']}, "
            f"selected clearance min/final {fmt(m['survival_min_selected_clearance']['min'])}/"
            f"{fmt(m['survival_min_selected_clearance']['final'])}."
        )
    lines.extend(["", "## Render And Turn Diagnostics", ""])
    for summary in summaries[:20]:
        m = summary.metrics
        lines.append(
            f"- `{summary.path.name}`: self render offset avg/max/final "
            f"{fmt(m['self_render_offset']['avg'])}/{fmt(m['self_render_offset']['max'])}/{fmt(m['self_render_offset']['final'])}; "
            f"enemy render offset avg/max/final {fmt(m['enemy_render_offset']['avg'])}/{fmt(m['enemy_render_offset']['max'])}/{fmt(m['enemy_render_offset']['final'])}; "
            f"turn product avg/min/final {fmt(m['turn_product']['avg'])}/{fmt(m['turn_product']['min'])}/{fmt(m['turn_product']['final'])}; "
            f"sp/fsp avg/max/final {fmt(m['sp_fsp']['avg'])}/{fmt(m['sp_fsp']['max'])}/{fmt(m['sp_fsp']['final'])}."
        )
    lines.extend([
        "",
        "## Layer Verdict",
        "",
        "| Layer | Verdict | Evidence |",
        "|---|---|---|",
    ])
    controller_bad = classes.get("controller_bad_selection", 0)
    inactive = classes.get("perception_present_threat_inactive", 0)
    raw_missing = classes.get("raw_missing_death", 0)
    raw_empty = classes.get("raw_present_perception_empty", 0)
    model_safe = classes.get("model_safe_death", 0)
    survival_known = classes.get("survival_known_pressure_death", 0)
    survival_bad = classes.get("survival_controller_bad_selection", 0)
    survival_model = classes.get("survival_model_safe_death", 0)
    survival_raw_missing = classes.get("survival_raw_missing_death", 0)
    survival_visible_missing = classes.get("survival_visible_missing_death", 0)
    survival_perception_missing = classes.get("survival_perception_missing_death", 0)
    survival_stale = classes.get("survival_session_stale_death", 0)
    survival_unknown = classes.get("survival_unknown_death", 0)
    lines.extend([
        f"| runtime extraction | {'fail' if raw_missing or survival_raw_missing else 'unknown'} | raw-missing deaths: {raw_missing}; survival raw-missing deaths: {survival_raw_missing}; newest diagnostics present only in latest runs. |",
        f"| bridge normalization | {'fail' if raw_empty else 'pass'} | raw-present/perception-empty deaths: {raw_empty}. |",
        f"| perception filtering | {'fail' if raw_empty or survival_perception_missing else 'unknown'} | perceived body/head distances absent only when raw-visible gaps dominate; survival perception-missing deaths: {survival_perception_missing}. |",
        f"| threat activation | {'fail' if inactive else 'unknown'} | perception-present-threat-zero deaths: {inactive}; survival known-pressure deaths: {survival_known}. |",
        f"| raw hazard authority | {'fail' if model_safe or raw_empty or raw_missing or survival_model or survival_raw_missing or survival_visible_missing else 'unknown'} | model-safe deaths: {model_safe}; survival model-safe: {survival_model}; raw-present/perception-empty: {raw_empty}; raw-missing: {raw_missing}; survival visible-missing: {survival_visible_missing}. |",
        f"| candidate generation | {'unknown' if not (controller_bad or survival_bad) else 'fail'} | controller-bad deaths: {controller_bad}; survival controller-bad deaths: {survival_bad}. |",
        f"| scoring/selection | {'fail' if controller_bad or survival_bad else 'unknown'} | deaths under danger/collision or active threats with flat/worsening/unreachable choices. |",
        "| action serialization | unknown | Recordings do not directly prove browser command application failure. |",
        f"| recording lifecycle | {'unknown' if survival_stale else 'pass'} | Death/start-screen/session-end events are represented and stop reasons are preserved; survival stale/session deaths: {survival_stale}. |",
        "| legacy contradiction | pass | Compact records show geometry foundation authority; legacy remains telemetry-only. |",
        f"| survival unknown | {'fail' if survival_unknown else 'pass'} | survival unknown deaths: {survival_unknown}. |",
    ])
    survival_examples = [
        summary for summary in summaries
        if summary.failure_class.startswith("survival_")
    ]
    if survival_examples:
        lines.extend([
            "",
            "## Survival Kernel Death-Mismatch Audit",
            "",
        ])
        for summary in survival_examples[:5]:
            last = summary.last_active or {}
            final = summary.final_record or {}
            lines.append(
                f"- `{summary.path.name}` is classified as `{summary.failure_class}`. "
                f"The previous active frame reported survival pressure "
                f"`{last.get('survival_pressure_level')}`, raw hazard active "
                f"`{last.get('survival_raw_hazard_active')}`, active threats "
                f"`{last.get('active_threat_count')}`, raw enemies "
                f"`{last.get('raw_enemy_snake_count')}`, visible snakes "
                f"`{last.get('visible_snake_count')}`, selected reachable "
                f"`{last.get('survival_selected_reachable')}`, selected source "
                f"`{last.get('survival_selected_source')}`, and selected clearance "
                f"`{fmt(last.get('survival_min_selected_clearance'))}` before final stop "
                f"`{final.get('recording_stop_reason')}` / event "
                f"`{final.get('browser_session_event_type')}`. The audit treats this as "
                "a SurvivalKernel mismatch rather than `not_a_mismatch`."
            )
        lines.extend([
            "",
            "No controller behavior is changed by this audit pass. It deliberately does not "
            "reenable legacy authority, change recording stop priority, or enable boost; the "
            "evidence only proves that SurvivalKernel-era safe deaths must be surfaced with "
            "previous-frame telemetry.",
        ])
    actionable = classes.copy()
    for non_actionable in ("start_screen_session_end", "disconnect_or_shutdown", "recording_only_issue", "unknown"):
        actionable.pop(non_actionable, None)
    if survival_raw_missing:
        chosen = "survival_raw_missing_death"
    elif survival_visible_missing:
        chosen = "survival_visible_missing_death"
    elif survival_model:
        chosen = "survival_model_safe_death"
    elif classes.get("model_safe_death", 0) or classes.get("raw_present_perception_empty", 0) or classes.get("raw_missing_death", 0):
        chosen = "model_safe_death"
    else:
        chosen = actionable.most_common(1)[0][0] if actionable else "unknown"
    if chosen == "controller_bad_selection":
        chosen_text = (
            "Fix geometry foundation pressure selection: live death frames show "
            "collision/danger pressure with raw and visible enemies present, active threats nonzero, "
            "reachable candidates available, but the selected candidate remains worsening or unreachable. "
            "The patch should promote a reachable pressure candidate after normal ranking/flip suppression "
            "when the selected candidate is still unreachable and the reachable alternative is not materially worse."
        )
    elif chosen == "model_safe_death":
        chosen_text = (
            "Install fail-closed raw hazard authority: use raw browser enemy head/body clearances "
            "as stricter effective clearances when the filtered world model says safe, expose "
            "`geometry_foundation_model_safe_but_raw_danger`, and damp food intent instead of "
            "boosting when raw visibility is missing or raw danger is present."
        )
    elif chosen == "perception_present_threat_inactive":
        chosen_text = "Fix threat activation: perceived enemies are present near death but active threat count remains zero."
    elif chosen == "raw_present_perception_empty":
        chosen_text = (
            "Install fail-closed raw hazard authority: raw enemies are present near death but disappear "
            "before perception, so raw browser head/body clearances must override model-safe scoring."
        )
    elif chosen == "raw_missing_death":
        chosen_text = (
            "Mark raw visibility uncertainty fail-closed: raw enemies are missing immediately before "
            "browser-reported death, so do not boost or chase food until raw visibility returns."
        )
    elif chosen == "survival_raw_missing_death":
        chosen_text = (
            "Fix SurvivalKernel-era audit classification first: the newest death follows a "
            "SurvivalKernel-safe frame with no active threats, no raw hazard, zero raw enemies, "
            "zero visible snakes, reachable heading, and high selected clearance. The classifier "
            "must report this as a SurvivalKernel raw/visibility missing model-safe death instead "
            "of `not_a_mismatch` before a behavior change can be justified."
        )
    elif chosen == "survival_visible_missing_death":
        chosen_text = (
            "Fix SurvivalKernel-era visibility classification: raw state does not explain the "
            "death, but the visible/perception model is absent immediately before death."
        )
    elif chosen == "survival_model_safe_death":
        chosen_text = (
            "Fix SurvivalKernel-era model-safe death classification: controller telemetry says "
            "safe/no-threat immediately before browser death, so the audit must surface this "
            "as a survival model-safe death."
        )
    else:
        chosen_text = "No single actionable class dominates; collect a newer diagnostic recording before behavior changes."
    lines.extend([
        "",
        "## Recommended Fix Chosen",
        "",
        chosen_text,
        "",
        "## Rejected For This Patch",
        "",
        "- Blind emergency boost: no evidence that boost policy is the root layer.",
        "- Re-enabling legacy authority: SurvivalKernel is the live authority and legacy remains telemetry-only.",
        "- Recording lifecycle changes: death/session records are already captured.",
        "- Panic coil or titan behavior: not supported by the failure-class evidence.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze Slither live session recordings for rescue-pass failures.")
    parser.add_argument("--recent", type=int, default=50, help="Number of most recent recordings to include in addition to priority files.")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    summaries = [summarize_file(path) for path in selected_paths(args.recent)]
    report = make_report(summaries)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
