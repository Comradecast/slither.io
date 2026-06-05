# Slither.io Browser Bridge Reference and Schema Cleanup Notes

> Validation status: checked against the current repo at `C:\dev\slither.io` on 2026-05-31.
> The original content below is retained. Validation and gap notes are marked with `Repo validation`, `Repo note`, or `Implementation note`.
> This document is a human-readable reference, not the strict machine-readable schema contract. A future `docs/browser_bridge_schema.generated.json` should be treated as the generated source of truth once it exists.

## Document Scope

This file intentionally separates three different kinds of information:

* **Current implementation:** fields and commands that exist in the repo today.
* **Derived bot concepts:** perception, strategy, SafetyGate, and telemetry concepts built from the bridge data.
* **Planned schema cleanup:** recommended generated schema, missing telemetry fields, and naming improvements.

## Purpose

The browser is where the live Slither.io game exists. The Python bot does not naturally know where the player is, where enemy snakes are, where food is, or whether a collision is about to happen. The browser-side extension exists to expose that live game state to Python in a structured way.

The browser side is not the “brain” of the bot. It is the sensor and actuator layer.

The Python side remains responsible for:

* perception processing
* threat classification
* food scoring
* strategy mode selection
* safety gate override logic
* steering choice
* boost policy
* telemetry logging
* testable bot behavior

The browser side is responsible for:

* reading game state from the Slither.io page
* converting page objects into a stable JSON frame
* sending that frame to Python
* receiving steering/boost commands
* applying those commands back into the page

---

# 1. Current Implementation

This section describes what the repo actually does today.

## 1.1 Actual Browser-to-Python Frame

`sandbox/extension_runtime/inject.js` sends a JSON object to `ws://localhost:8765`. The current top-level keys are:

The fields in this section are the current bridge contract, not necessarily the raw Slither.io internal variable names. Python code should depend on these normalized bridge fields, not on page internals directly.

| Field | Current status | Notes |
| --- | --- | --- |
| `my_snake` | Current | Object when alive; `null` in a death/session event frame. |
| `snakes` | Current | List of other visible snakes. The player snake is excluded. |
| `foods` | Current | List of food pellets and preys, with preys tagged by `is_prey`. |
| `map_radius` | Current | Usually `window.grd || 40000`; Python recenters coordinates around this. |
| `playing` | Current | Top-level page playing flag when available, used as an early session-end signal. |
| `alive` | Current | Top-level player liveness flag when the browser exposes an explicit boolean; otherwise `null`. |
| `dead` | Current | Top-level player dead flag when a player object is present; otherwise `null`. |
| `my_snake_present` | Current | Explicit boolean stating whether the runtime found the player snake object. |
| `my_snake_id` | Current | Explicit browser snake id for the player object when present, or the last known id on a terminal death packet. |
| `session_event_type` | Current | Explicit scalar session transition type, such as `death`; `null` on normal frames. |
| `session_state_reason` | Current | Optional scalar reason for a session-state packet, such as `player_not_alive`. |
| `start_screen_visible` | Current | Explicit DOM-derived flag for visible start/login UI; diagnostic unless backed by missing snake, `playing == false`, `dead_mtm_active`, or another hard session-end signal. |
| `login_visible` | Current | DOM visibility for `#login`. |
| `play_visible` | Current | DOM visibility for `#playh`. |
| `lastscore_visible` | Current | DOM visibility for `#lastscore`. |
| `game_dead_mtm` | Current | Raw game death-transition timestamp marker when available. Values `>= 0` indicate the game has entered its death transition. |
| `game_dead_mtm_active` | Current | Boolean derived from `game_dead_mtm >= 0`. |
| `browser_game_time`, `browser_game_frame_time`, `browser_game_last_update_time` | Current | Runtime clock/update scalars used to distinguish advancing play from stale session state. |
| `game_connected` | Current | Raw game server connection flag when available. |
| `game_want_play` | Current | Raw game play-request flag when available. |
| `game_login_fr`, `game_login_iv`, `game_lb_fr` | Current | Raw login/death fade state values used to diagnose transition timing. |
| `game_socket_ready_state` | Current | Raw game websocket `readyState` when available. |
| `slither_dead_amt`, `slither_alive_amt` | Current | Raw player snake death/alive animation amounts when available. |
| `browser_slither_exists`, `browser_slither_id` | Current | Explicit player-object presence and id diagnostics. |
| `browser_slither_x`, `browser_slither_y`, `browser_slither_render_x`, `browser_slither_render_y` | Current | Logic and rendered player-object coordinates, or `null` when unavailable. |
| `browser_slither_mass`, `browser_slither_dir`, `browser_slither_ang`, `browser_slither_wang`, `browser_slither_sp`, `browser_slither_tsp`, `browser_slither_ehang`, `browser_slither_wehang` | Current | Scalar player lifecycle/motion diagnostics copied from browser runtime facts; telemetry-only. |
| `browser_ui_start_screen_visible`, `browser_ui_play_visible`, `browser_ui_login_visible`, `browser_ui_lastscore_visible`, `browser_ui_play_or_lastscore_visible` | Current | Explicit UI visibility facts used by recording lifecycle diagnostics. |
| `browser_gsc`, `browser_view_xx`, `browser_view_yy` | Current | Camera/render diagnostics normalized by `inject.js`; telemetry-only. |
| `browser_view_render_available` | Current | Boolean stating whether camera scale and view center were numeric enough to derive render diagnostics. |
| `browser_visible_min_x`, `browser_visible_max_x`, `browser_visible_min_y`, `browser_visible_max_y` | Current | Approximate visible world bounds derived from view center, browser viewport, and render scale when available; telemetry-only. |
| `recording_protocol_version` | Current | Top-level recording/session diagnostics protocol version, mirrored from `client_runtime`. |
| `control` | Current | Bot enabled, recording enabled, and behavior mode. |
| `session_event` | Optional current | Used for death events during recording. |

### `my_snake`

Current fields emitted by `inject.js`:

| Field | Meaning |
| --- | --- |
| `id` | Browser snake id. |
| `x`, `y` | Raw Slither world position. |
| `render_x`, `render_y` | Telemetry-only rendered/interpolated position, derived as logic `x/y` plus numeric `fx/fy`; `null` when offsets are unavailable. |
| `render_offset_x`, `render_offset_y`, `render_offset_distance` | Telemetry-only difference between rendered and logic position. |
| `fx`, `fy` | Raw numeric interpolation offsets when available; otherwise `null`. |
| `angle` | Current heading from `window.slither.ang`. |
| `wang` | Wanted heading from `window.slither.wang`. |
| `ehang`, `wehang` | Visual/render heading diagnostics when available; telemetry-only. |
| `angle_to_ehang_delta`, `wang_to_wehang_delta` | Wrapped angle deltas comparing logic headings to visual/render headings. |
| `ehang_available`, `wehang_available` | Booleans stating whether visual/render heading values were numeric. |
| `speed` | Current browser speed from `window.slither.sp`. |
| `ssp`, `fsp`, `msp`, `tsp` | Speed-band diagnostics exposed by the page when numeric; telemetry-only. |
| `boost_ratio_sp_to_fsp`, `boost_ratio_tsp_to_fsp` | Telemetry-only ratios, computed as `speed / fsp` and `tsp / fsp` when denominators are numeric and positive. |
| `speed_band_available` | True when `fsp` and either `msp` or `ssp` are numeric. |
| `scang`, `spang` | Turn-physics scale diagnostics when numeric; telemetry-only. |
| `turn_physics_available`, `turn_physics_scale_product` | True/product when both `scang` and `spang` are numeric. |
| `sc` | Raw browser snake scale, when numeric. |
| `sct` | Raw browser body/segment count, when numeric. |
| `fam` | Raw browser fractional body progress, when numeric. |
| `dead` | Browser dead flag, normalized to boolean. |
| `alive` | Browser alive flag when explicitly false, otherwise `null`. |
| `playing` | Raw `window.playing` boolean, when available. |
| `control_x`, `control_y` | Current browser input vector from `window.xm` / `window.ym`. |
| `control_heading` | Derived input heading from `atan2(window.ym, window.xm)`. |
| `inferred_boosting` | Boolean inferred from speed greater than `6.5`. |
| `mass` | Current mass estimate from `sct * 15`, otherwise `15`. |
| `trail` | List of body points from `window.slither.pts`, each with `x` and `y`. |

### `snakes`

Current enemy snake fields emitted by `inject.js`:

| Field | Meaning |
| --- | --- |
| `id` | Enemy snake id. |
| `x`, `y` | Raw enemy head position. |
| `render_x`, `render_y`, `render_offset_x`, `render_offset_y`, `render_offset_distance` | Enemy rendered/interpolated position diagnostics, derived the same way as player fields; telemetry-only. |
| `fx`, `fy` | Enemy interpolation offsets when numeric; otherwise `null`. |
| `angle` | Current enemy heading. |
| `wang` | Enemy wanted heading. |
| `ehang`, `wehang`, `angle_to_ehang_delta`, `wang_to_wehang_delta`, `ehang_available`, `wehang_available` | Enemy visual/render heading diagnostics; enemy-intent prediction still uses existing `ang`/`wang` inputs. |
| `speed` | Enemy speed. |
| `ssp`, `fsp`, `msp`, `tsp`, `boost_ratio_sp_to_fsp`, `boost_ratio_tsp_to_fsp`, `speed_band_available` | Enemy speed-band diagnostics; telemetry-only. |
| `scang`, `spang`, `turn_physics_available`, `turn_physics_scale_product` | Enemy turn-physics diagnostics; telemetry-only. |
| `sc` | Raw browser snake scale, when numeric. |
| `sct` | Raw browser body/segment count, when numeric. |
| `fam` | Raw browser fractional body progress, when numeric. |
| `mass` | Enemy mass estimate from `sct * 15`, otherwise `15`. |
| `dead` | Browser dead flag. |
| `trail` | Enemy body points from `s.pts`, each with `x` and `y`. |

### `foods`

Current food fields emitted by `inject.js`:

| Field | Meaning |
| --- | --- |
| `x`, `y` | Raw food/prey position. |
| `value` | Food size or prey value. |
| `source_type` | `food` or `prey`. |
| `is_prey` | Optional boolean for entries sourced from `window.preys`. |
| `ang` | Optional prey heading, when numeric. |
| `wang` | Optional prey wanted heading, when numeric. |
| `speed` | Optional prey speed from `p.sp`, when numeric. |

### `control`

Current control fields emitted by `inject.js`:

| Field | Meaning |
| --- | --- |
| `bot_enabled` | Whether Python should drive the snake. |
| `recording_enabled` | Whether session recording should be active. |
| `behavior_mode` | `normal` or `shadow`. |

## 1.2 Python Bridge Normalization

`sandbox/extension_bridge/bot_bridge.py` converts the raw browser payload into sandbox objects before calling `BotController.update()`:

* `my_snake` becomes a `Snake`.
* `snakes` become enemy `Snake` objects.
* `foods` become `FoodItem` objects.
* Coordinates are shifted by subtracting `map_radius`.
* Dead enemy snakes are filtered out.
* Trail points become `Vector2` body segments.
* Raw live scale/body facts are preserved on `Snake` as `scale`, `body_part_count`, `fractional_body`, and `playing`.
* Food/prey source and motion facts are preserved on `FoodItem` as `source_type`, `is_prey`, `angle`, `wanted_heading`, and `speed`.

Live bridge overrides currently set:

```text
Config.WORLD_RADIUS = map_radius
Config.AI_VISION_RADIUS = 3000.0
Config.AI_THREAT_VISION_RADIUS = 6500.0
Config.BASE_RADIUS = 40.0
```

Implementation note: `AI_THREAT_VISION_RADIUS` is not declared in `sandbox/config.py`; it is dynamically attached during live bridge execution.

Implementation note: `sc`, `sct`, `fam`, `playing`, and prey motion fields are captured as raw live facts first. Using them to change collision envelopes, clearance risk, strategy selection, or SafetyGate behavior belongs in a later telemetry/risk-scoring pass.

## 1.3 Actual Python-to-Browser Command

The current response from `bot_bridge.py` can include:

| Field | Meaning |
| --- | --- |
| `target_x`, `target_y` | Browser-space target point 1000 units along the selected heading. |
| `boost` | Whether the browser should call `window.setAcceleration(1)`. |
| `decision` | Debug/telemetry metadata from `BotController.last_decision`. |
| `bot_enabled` | Echoed current bot state. |
| `recording_enabled` | Echoed current recording state. |
| `recording_source` | Current or just-finished recording source: `auto`, `manual`, or `null`. |
| `recording_started` | True on responses that started a recording. |
| `recording_stopped` | True on responses that finalized a recording. |
| `recording_stop_reason` | Finalization reason, such as `death_event`, `dead_mtm_active`, `snake_id_changed`, `start_screen`, `start_screen_stale_playable_timeout`, or `stale_playable_session_timeout`. |
| `recording_snake_id` | Browser snake id for the active auto-recorded session. |
| `observe_only` | True when bot control is disabled. |
| `behavior_mode` | Echoed current behavior mode. |
| `recording_path` | Active or just-finalized recording path when available. |

Session recording is automatic by default. The bridge starts an auto recording
when a playable `my_snake` frame arrives and no manual recording override is
active. It immediately finalizes auto recordings before normal bot decision work
on the first hard session-end signal: `session_event.type == "death"`,
`my_snake.dead == true`, `my_snake.alive == false`, `my_snake.playing == false`,
top-level `playing == false`, missing `my_snake` after an active session, or a
real snake id change. It also finalizes active auto recordings when the
extension websocket disconnects or when the bridge shuts down, appending a final
`session_end` event with reason `extension_disconnected` or `bridge_shutdown`.
F3/manual recording remains available as a debug override; while manual
recording is active, auto recording does not start or stop that manual session,
and extension disconnect does not unexpectedly finalize it.

Every compact JSONL frame now preserves scalar browser/session/liveness
diagnostics at top level: recording source/id/status, browser `playing`,
`alive`, `dead`, `my_snake_present`, `my_snake_id`, session event type/reason,
start-screen DOM visibility (`start_screen_visible`, `login_visible`,
`play_visible`, `lastscore_visible`), raw game session markers (`game_dead_mtm`,
`game_dead_mtm_active`, `game_connected`, `game_want_play`, game/update time,
login fade state, game websocket ready state, UI play/last-score visibility,
and snake alive/dead animation amounts), payload
liveness/session-event presence flags, extension connection id, and recording
protocol version. These fields are intentionally not hidden only in nested debug
structures so failed live runs can show whether the browser reported a live
snake, reported an explicit terminal state, entered the game death transition,
returned to the start screen while snake globals looked stale, omitted liveness,
or disconnected before a terminal packet arrived.

`dead_mtm` remains a session/recording transition diagnostic only. Values
`>= 0` indicate the live page has entered a death transition, but this marker is
not a geometry, heading, boost, or strategy input.

Compact JSONL also preserves scalar render/turn/speed diagnostics for the
player as `browser_self_*` fields, plus enemy aggregate summaries such as
render-diagnostics count, render-available count, max/average render offset,
turn-physics availability and products, speed-band availability and boost
ratios, and visual-heading deltas. Full per-enemy diagnostic fields remain in
the raw frame data stored by bridge telemetry/session records; compact JSONL is
kept to scalar summaries.

The new render and turn fields are observability only. `render_x/render_y` are
derived from logic position plus interpolation offsets (`x + fx`, `y + fy`) and
are `null` when either offset is unavailable. `ehang/wehang` are visual/render
heading diagnostics, `ssp/fsp/msp/tsp` are speed-band diagnostics, and
`scang/spang` are turn-physics diagnostics. None of these fields currently
alter bot control, heading selection, geometry scoring, enemy-intent
prediction, pressure buckets, or boost policy. Future work may compare logic
geometry against render geometry before promoting any field into controller
behavior.

`start_screen_visible` alone does not finalize an active auto recording when a
playable `my_snake` with the active recording snake id is still present. In
that overlap/stale-DOM state, the bridge suppresses the start-screen auto-stop
and records `recording_start_screen_candidate`,
`recording_start_screen_stop_suppressed`, and
`recording_start_screen_stop_suppression_reason = "playable_snake_present"`.
This prevents repeated short false recordings while the page reports both a
playable snake and visible start-screen DOM.

That suppression is now bounded. If `start_screen_visible` or a
`start_screen` session event continues to appear while the same playable snake
is still present for more than 30 suppressed frames or more than 2.0 seconds,
the bridge finalizes the active auto recording with
`recording_stop_reason = "start_screen_stale_playable_timeout"` and appends a
final `session_end` event with the same reason. Compact recordings and bridge
responses expose `recording_start_screen_suppressed_frame_count`,
`recording_start_screen_suppressed_elapsed`,
`recording_start_screen_stale_timeout_active`, and
`recording_start_screen_stale_timeout_reason`. This keeps 1-2 frame
start-screen contradictions suppressed while preventing indefinite recording
hangs after visual death when the page keeps reporting stale playable-snake
state.

Start-screen suppression alone was not enough for the later stale playable
class: in `20260604T015403Z_bot_control_recording.jsonl`, the contradiction
cleared after spawn, then the page continued to emit playable frames after
visual death with no start screen, no `death` event, no missing snake, and
`playing == true`. The bridge now tracks a separate stale playable watchdog for
active auto recordings. It records `recording_playable_frame_count`,
`recording_mass_unchanged_frames`, `recording_low_motion_frames`,
`recording_game_time_stale_frames`, `recording_lifecycle_uncertain_frames`,
`recording_stale_playable_score`, `recording_stale_playable_reason`,
`recording_stale_playable_frame_count`, and
`recording_stale_playable_elapsed`.

The stale watchdog is intentionally composite. It never finalizes just because
mass is unchanged, movement is low, enemies are absent, food is sparse, or
geometry pressure is safe. It requires a playable-looking frame plus lifecycle
evidence such as UI play/last-score visibility, a non-open game socket,
`game_connected == false`, positive `slither_dead_amt`, stale game time, missing
lifecycle facts, or a recently cleared start-screen contradiction, with
mass/low-motion only as supporting evidence. If that suspicious state persists
for at least 60 watchdog frames and 3.0 seconds, the bridge appends a final
`session_end` event and finalizes with
`recording_stop_reason = "stale_playable_session_timeout"`.

Hard session-end signals still have priority over the stale watchdog:
`death_event`, `dead_mtm_active`, missing snake, `playing == false`, real start
screen with missing/non-playable snake, extension disconnect, and bridge
shutdown finalize first. Manual recordings remain user-controlled and are not
closed by the auto-recording watchdog.

Compact JSONL now also records the active survival-first controller telemetry
when `SurvivalKernel` owns the frame:

```text
survival_kernel_enabled
survival_kernel_selected
survival_selected_heading
survival_selected_source
survival_selected_reachable
survival_selected_rejection_reason
survival_pressure_level
survival_candidate_count
survival_reachable_candidate_count
survival_rejected_candidate_count
survival_safe_candidate_count
survival_panic_mode
survival_open_space_heading
survival_raw_hazard_active
survival_raw_hazard_pressure_level
survival_model_safe_but_raw_danger
survival_raw_body_clearance
survival_raw_head_clearance
survival_nearest_raw_body_clearance
survival_nearest_raw_head_clearance
survival_nearest_perceived_body_clearance
survival_nearest_perceived_head_clearance
survival_min_selected_clearance
survival_selected_open_space_score
survival_selected_trap_risk
survival_selected_head_intercept_risk
survival_food_score_applied
survival_legacy_bypassed
survival_boost_requested
survival_boost_allowed
survival_final_boost
survival_boost_reason
survival_top_candidates
```

`survival_top_candidates` is capped to five scalar candidate summaries. These
fields are controller telemetry only; recording lifecycle still does not stop
based on geometry danger.

Geometry danger telemetry does not itself stop recordings. Fields such as
collision-imminent, no-safe-candidate, negative clearance, or collision pressure
remain bot-risk diagnostics only; recording finalization still requires an
authoritative browser/session signal, stale playable lifecycle timeout, snake id
change, extension disconnect, or bridge shutdown.

`inject.js` applies the command by setting:

```text
window.xm = target_x - window.slither.xx
window.ym = target_y - window.slither.yy
window.setAcceleration(boost ? 1 : 0)
```

## 1.4 Actual Decision Telemetry and Remaining Gaps

`BotController.last_decision` currently includes:

```text
strategy_mode
defensive_reason
target_position
requested_heading
final_heading
requested_boost
final_boost
shadow_target_id
shadow_distance_error
shadow_target_heading
shadow_target_boosting
shadow_requested_boost
safety_gate_overridden
safety_gate_reason
nearest_body_clearance
nearest_head_clearance
requested_heading_risk
final_heading_risk
fallback_materially_safer
projected_collision_chain_length
tactical_collision_chain_length
requested_heading_quality
final_heading_quality
safetygate_fallback_quality
active_threat_count
visible_food_count
visible_snake_count
raw_snake_count
raw_enemy_snake_count
browser_raw_snake_count
browser_raw_enemy_snake_count
browser_raw_enemy_trail_point_count
browser_nearest_raw_enemy_head_distance
browser_nearest_raw_enemy_body_distance
browser_nearest_raw_enemy_id
browser_nearest_raw_enemy_body_id
geometry_foundation_raw_hazard_active
geometry_foundation_raw_hazard_pressure_level
geometry_foundation_raw_hazard_source
geometry_foundation_raw_hazard_body_clearance
geometry_foundation_raw_hazard_head_clearance
geometry_foundation_raw_hazard_effective_clearance
geometry_foundation_raw_hazard_overrode_model_safe
geometry_foundation_model_safe_but_raw_danger
raw_to_visible_snake_drop_count
visible_to_perception_snake_drop_count
perception_to_threat_drop_count
raw_to_threat_drop_count
perception_nearest_enemy_head_distance
perception_nearest_enemy_body_distance
perception_nearest_enemy_body_snake_id
perception_nearest_enemy_head_snake_id
death_mismatch_detected
death_mismatch_reason
death_mismatch_previous_model_pressure
death_mismatch_previous_active_threat_count
death_mismatch_previous_raw_enemy_count
death_mismatch_previous_nearest_raw_enemy_distance
death_mismatch_previous_nearest_perceived_enemy_distance
death_previous_survival_kernel_enabled
death_previous_survival_pressure_level
death_previous_survival_raw_hazard_active
death_previous_survival_raw_hazard_pressure_level
death_previous_survival_model_safe_but_raw_danger
death_previous_survival_selected_reachable
death_previous_survival_selected_source
death_previous_survival_min_selected_clearance
death_previous_survival_nearest_raw_body_clearance
death_previous_survival_nearest_raw_head_clearance
death_previous_survival_nearest_perceived_body_clearance
death_previous_survival_nearest_perceived_head_clearance
death_previous_survival_candidate_count
death_previous_survival_safe_candidate_count
death_previous_survival_reachable_candidate_count
recording_start_screen_suppressed_frame_count
recording_start_screen_suppressed_elapsed
recording_start_screen_stale_timeout_active
recording_start_screen_stale_timeout_reason
closing_threat_count
persistent_threat_count
recent_missing_threat_count
reacquired_threat_count
```

`v0.33.0-geometry-foundation-controller` makes geometry foundation the active
heading architecture. The legacy Strategy/SafetyGate/UnifiedScorer cascade is
retained only for comparison telemetry when enabled:

```text
controller_architecture
geometry_foundation_enabled
geometry_foundation_selected_heading
geometry_foundation_selected_score
geometry_foundation_selected_reason
geometry_foundation_survival_score
geometry_foundation_intent_score
geometry_foundation_turn_cost_score
geometry_foundation_min_body_clearance
geometry_foundation_min_head_clearance
geometry_foundation_min_boundary_clearance
geometry_foundation_min_total_clearance
geometry_foundation_clearance_trend
geometry_foundation_collision_imminent
geometry_foundation_current_body_clearance
geometry_foundation_current_head_clearance
geometry_foundation_current_boundary_clearance
geometry_foundation_current_total_clearance
geometry_foundation_current_clearance_included
geometry_foundation_effective_body_clearance
geometry_foundation_effective_head_clearance
geometry_foundation_effective_boundary_clearance
geometry_foundation_effective_total_clearance
geometry_foundation_clearance_model_delta
geometry_foundation_legacy_body_clearance_used
geometry_foundation_legacy_head_clearance_used
geometry_foundation_effective_clearance_source
geometry_foundation_clearance_pressure_level
geometry_foundation_pre_caution_squeeze_active
geometry_foundation_pre_caution_squeeze_reason
geometry_foundation_pre_caution_negative_body_delta_frames
geometry_foundation_pre_caution_negative_total_delta_frames
geometry_foundation_clearance_collapse_rate
geometry_foundation_escape_generation_expanded
geometry_foundation_escape_generation_reason
geometry_foundation_selected_candidate_source
geometry_foundation_selected_candidate_was_expanded
geometry_foundation_selected_candidate_was_open_arc
geometry_foundation_normal_candidate_count
geometry_foundation_expanded_candidate_count
geometry_foundation_relative_escape_candidate_count
geometry_foundation_selected_relative_escape
geometry_foundation_expanded_best_bucket
geometry_foundation_expanded_best_relative_body_delta
geometry_foundation_expanded_best_relative_total_delta
geometry_foundation_open_arc_candidate_bucket
geometry_foundation_open_arc_promotion_active
geometry_foundation_expanded_candidate_promoted
geometry_foundation_expanded_escape_candidate_count
geometry_foundation_expanded_strong_escape_candidate_count
geometry_foundation_open_arc_escape_heading
geometry_foundation_open_arc_escape_used
geometry_foundation_no_safe_candidate
geometry_foundation_emergency_selection_reason
geometry_foundation_observed_movement_heading
geometry_foundation_selected_vs_observed_heading_error
geometry_foundation_selected_heading_reachable
geometry_foundation_turn_lag_pressure
geometry_foundation_turn_limited_heading
geometry_foundation_effective_command_heading
geometry_foundation_heading_error_from_observed
geometry_foundation_heading_error_from_current
geometry_foundation_max_reachable_turn
geometry_foundation_reachable_within_horizon
geometry_foundation_turn_lag_penalty
geometry_foundation_enemy_intent_enabled
geometry_foundation_enemy_wang_blend
geometry_foundation_enemy_head_intercept_risk
geometry_foundation_enemy_head_intercept_penalty
geometry_foundation_enemy_head_intercept_count
geometry_foundation_enemy_head_closing_count
geometry_foundation_max_enemy_turn_intent_angle
geometry_foundation_enemy_prediction_source
geometry_foundation_pressure_escape_bucket
geometry_foundation_selected_escape_bucket
geometry_foundation_pressure_escape_score
geometry_foundation_near_term_body_clearance_delta
geometry_foundation_near_term_total_clearance_delta
geometry_foundation_body_escape_candidate_count
geometry_foundation_strong_escape_candidate_count
geometry_foundation_reachable_candidate_count
geometry_foundation_reachability_limited
geometry_foundation_least_bad_reachability_used
geometry_foundation_previous_selected_heading
geometry_foundation_selected_heading_delta
geometry_foundation_heading_flip_suppressed
geometry_foundation_heading_flip_reason
geometry_foundation_top_candidates
geometry_foundation_rejected_count
geometry_foundation_post_invariant_heading
geometry_foundation_invariant_overridden
geometry_foundation_invariant_reason
geometry_foundation_fallback_materially_safer
geometry_foundation_selected_boost_requested
geometry_foundation_selected_boost_allowed
geometry_foundation_boost_safety_reason
geometry_foundation_final_boost
geometry_foundation_boost_denied
geometry_foundation_boost_denial_reason
legacy_controller_enabled_for_telemetry
legacy_strategy_mode
legacy_requested_heading
legacy_final_heading
legacy_safety_gate_reason
geometry_vs_legacy_heading_delta
geometry_vs_legacy_score_delta
```

The geometry foundation boost fields are scalar recording diagnostics. They
show selected candidate boost intent, boost-safety allowance/reason, final
Action boost, and denial reason without changing boost policy or heading
authority.

Enemy intent fields are derived from `ang`, `wang`, and `sp`; the browser does
not expose raw enemy `vx` / `vy`. The default wanted-heading blend is
`ENEMY_WANG_BLEND = 0.3`. Pressure escape fields report near-term body/total
clearance expansion buckets used by the active geometry foundation under
caution/danger body pressure. Candidate source and relative escape fields
separate normal, expanded, and open-arc usefulness in compact recordings.
`relative_escape` means a reachable candidate is materially less bad than the
best normal baseline even when its absolute near-term delta is still negative.
Open-arc and expanded promotion telemetry records pressure-only promotions and
rejection reasons. Boost behavior is unchanged.

Death-adjacent visibility diagnostics are diagnostic-only. Runtime packets
record raw browser snake/body counts and nearest raw enemy head/body distances;
the bridge records raw-to-visible, visible-to-perception, and
perception-to-threat drop counts; perception records nearest processed enemy
head/body distances. When a death/session-end record follows a previous active
frame that reported safe pressure and zero active threats, the compact record
adds `death_mismatch_*` fields and a small `death_previous_*` snapshot. These
fields distinguish missing runtime objects, bridge/perception drops, and raw
objects present but not classified as active threats. They do not change
controller scoring, boost, heading selection, or recording lifecycle.

SurvivalKernel-era death mismatch classification treats `survival_pressure_level`
and `survival_raw_hazard_active` as the primary pressure model when those fields
are present. A browser death immediately after a SurvivalKernel-safe frame with
zero or missing raw/visible enemies and zero or missing active threats is now
classified as a mismatch instead of `not_a_mismatch`. Survival-specific reasons
include `survival_model_safe_death`,
`survival_raw_snakes_missing_before_death`,
`survival_visible_snakes_missing_before_death`,
`survival_no_active_threats_before_death`, and
`survival_safe_with_unknown_cause`. Final death records also copy the previous
SurvivalKernel pressure, raw hazard, selected reachability/source, clearance,
and candidate-count fields listed above.

Compact `geometry_foundation_top_candidates` records are capped and include:

```text
heading
boost
min_body_clearance
min_head_clearance
min_boundary_clearance
min_total_clearance
clearance_trend
collision_imminent
current_body_clearance
current_head_clearance
current_boundary_clearance
current_total_clearance
current_clearance_included
effective_body_clearance
effective_head_clearance
effective_boundary_clearance
effective_total_clearance
clearance_model_delta
legacy_body_clearance_used
legacy_head_clearance_used
effective_clearance_source
clearance_pressure_level
survival_score
intent_score
turn_cost_score
total_score
rejection_reason
observed_movement_heading
turn_limited_heading
effective_command_heading
heading_error_from_observed
heading_error_from_current
max_reachable_turn
reachable_within_horizon
turn_lag_penalty
turn_lag_pressure
enemy_head_intercept_risk
enemy_head_intercept_penalty
enemy_head_intercept_count
enemy_head_closing_count
max_enemy_turn_intent_angle
enemy_prediction_source
pressure_escape_bucket
pressure_escape_score
near_term_body_clearance_delta
near_term_total_clearance_delta
relative_body_clearance_delta
relative_total_clearance_delta
relative_escape
candidate_source
candidate_was_expanded
candidate_was_open_arc
```

`v0.33.0-geometry-foundation-effective-clearance` includes the current head
position as t0 in swept trajectory clearance and then uses the strictest trusted
clearance source for active scoring: legacy/current nearest clearance,
current scale/capsule clearance, swept projected clearance, and boundary
clearance. Current negative body/head clearance is an immediate
collision-imminent condition even if future samples recover. The controller
records no-safe-candidate emergencies when all candidates are
collision-imminent or rejected, and chooses the least-bad candidate by effective
total clearance, clearance trend, effective body clearance, effective head
clearance, then turn cost. `BotController` records observed movement heading
after it has a previous frame position; otherwise movement-heading fields are
`None`. Geometry foundation remains active default and boost policy is
unchanged.

`v0.33.1-geometry-foundation-turn-reachability` uses observed movement heading
as the short-horizon swept trajectory start when it is available. Compact
recording now carries top-level and candidate-level reachability fields so
official-game deaths can distinguish “selected a clear theoretical arc” from
“selected a heading the snake could not physically reach in time.”

`v0.32.0-live-geometry-controller` also adds telemetry-only geometry comparison
fields. These do not change heading or boost authority:

```text
legacy_requested_heading
legacy_final_heading
geometry_controller_authority_enabled
geometry_selected_heading
geometry_selected_score
geometry_agrees_with_legacy_final
geometry_score_delta_vs_legacy_final
geometry_selected_reason
geometry_top_candidates
geometry_swept_selected_min_clearance
geometry_swept_selected_body_clearance
geometry_swept_selected_head_clearance
geometry_swept_selected_boundary_clearance
geometry_swept_selected_clearance_trend
geometry_swept_selected_collision_imminent
geometry_swept_legacy_min_clearance
geometry_swept_legacy_clearance_trend
geometry_swept_score_delta_vs_legacy
geometry_radar_clearance_disagreement
nearest_scale_body_clearance
nearest_scale_head_clearance
scale_body_clearance_delta_vs_current
scale_head_clearance_delta_vs_current
geometry_open_sector_count
geometry_blocked_sector_count
geometry_open_fraction
geometry_surround_pressure
geometry_largest_open_arc_deg
geometry_largest_open_arc_center
geometry_current_heading_in_open_arc
geometry_requested_heading_in_open_arc
geometry_final_heading_in_open_arc
geometry_radar_open_distance_selected
geometry_radar_open_distance_requested
geometry_radar_open_distance_final
geometry_radar_best_heading
geometry_radar_best_open_distance
geometry_selected_boost_allowed
geometry_selected_boost_reason
```

`v0.32.0-live-geometry-controller` now treats radar/open-arc values as
diagnostics and low-weight candidate context. The primary geometry comparison is
short-horizon swept trajectory clearance against inflated body capsules and
projected head disks. Compact `geometry_top_candidates` records include:

```text
swept_min_body_clearance
swept_min_head_clearance
swept_min_boundary_clearance
swept_min_total_clearance
swept_clearance_trend
swept_collision_imminent
swept_recovery_score
radar_open_but_swept_blocked
```

`bot_bridge.py` records these fields into compact session telemetry when a decision exists. Several broader strategy/perception fields remain planned until future controller, strategy, perception, or SafetyGate outputs populate them. Examples include:

```text
immediate_threat_count
medium_threat_count
far_threat_count
gap_width_best
trap_basin_id
```

### Repo note: telemetry completeness is the current blocker

The live official game is now the only valid performance reference. Sandbox validation can still test narrow logic invariants, but it should not be treated as proof that the bot will survive or improve in the official game.

Because of that, live recording quality is the current blocker. The bot cannot be reliably improved from official-game deaths unless each recorded frame explains what the bot saw, what it requested, what SafetyGate changed, and whether the fallback was actually safer.

The highest-priority Phase B telemetry fields now populated by the controller/SafetyGate path are:

| Field | Priority | Purpose |
| --- | --- | --- |
| `nearest_body_clearance` | Critical | Shows whether death pressure came from nearby passive body geometry. |
| `nearest_head_clearance` | Critical | Separates body-wall danger from head-on/intercept danger. |
| `requested_heading_risk` | Critical | Measures how unsafe the strategy-requested heading was before SafetyGate. |
| `final_heading_risk` | Critical | Measures whether the final applied heading was actually safer. |
| `fallback_materially_safer` | Critical | Prevents silent bad SafetyGate fallbacks from hiding inside generic override telemetry. |
| `projected_collision_chain_length` | Critical | Shows whether projected-collision overrides are accumulating into a stuck/death chain. |
| `tactical_collision_chain_length` | High | Tracks repeated tactical lookahead failures separately from projected-collision failures. |
| `immediate_threat_count` | High | Captures close-range pressure that may require local clearance behavior. |
| `medium_threat_count` | High | Captures enclosure/gap pressure without confusing it with immediate collision risk. |
| `far_threat_count` | High | Captures large-body enclosure pressure before it becomes local panic. |
| `gap_width_best` | Medium | Helps explain whether the bot had a usable escape lane. |
| `trap_basin_id` | Medium | Helps detect repeated re-entry into the same local failure basin. |

These fields are for diagnosing official-game recordings. They do not prove sandbox performance, tune strategy, change boost policy, or implement titan assassin behavior.

Remaining telemetry work should continue before additional strategy changes.

Suggested milestone framing:

```text
v0.29.0-live-telemetry-ground-truth
```

Goal:

```text
Make official-game session recordings detailed enough that every death can be diagnosed from telemetry without relying on sandbox scenario fidelity.
```

## 1.5 Actual Strategy Modes

Current `StrategyMode` enum values are:

```text
wander
seek_food
avoid_boundary
avoid_threat
recover_after_pressure
pressure_attack
contested_scavenge
shadow_target
```

Terms such as immediate body clearance, pressure escape, anti-coil escape, circle squeeze counter, terminal clearance, and fallback quality should be treated as behaviors, defensive reasons, safety decisions, or planned telemetry unless they are explicitly added to the enum.

---

# 2. Derived Bot Concepts and Existing Notes

The sections below preserve the original conceptual explanation and validation notes. They explain why the bridge exists and how the bot uses the data, but they should not be read as an exact current schema contract.

## 2.1 Browser-Side Layers

### 2.1.1 Slither.io page world

This is the actual game page. It owns the real game objects.

This includes:

* the player snake
* enemy snakes
* food pellets
* visible map area
* canvas rendering state
* game tick state
* input handling
* camera/view transform
* session/life state

The page world is the only place where the real live game state exists.

---

### 2.1.2 Injected script

The injected script runs inside or alongside the Slither.io page and reads the page’s JavaScript-accessible state.

In our project this is conceptually represented by:

```text
sandbox/extension_runtime/inject.js
```

Its job is to read browser/game state and produce a bot-readable snapshot.

It should avoid making strategic decisions. Its role is extraction and command application.

---

### 2.1.3 Extension bridge

The extension bridge moves data between the page and the local Python process.

In our project this is conceptually tied to:

```text
sandbox/extension_bridge/bot_bridge.py
```

The bridge exists because the page cannot directly call Python by itself in a clean way.

The bridge handles communication such as:

* browser frame → Python bot
* Python action → browser page
* connection status
* heartbeat / liveness
* debug telemetry
* failure detection

---

### 2.1.4 Python bot

The Python side consumes the browser frame and produces a command.

The important Python layers are roughly:

```text
sandbox/bot/perception.py
sandbox/bot/strategy.py
sandbox/bot/steering.py
sandbox/bot/controller.py
```

The Python bot should only depend on the cleaned bridge schema, not random raw page variables.

> Repo validation: These four Python files exist. The live browser bridge currently sends raw frame keys named `my_snake`, `snakes`, `foods`, `map_radius`, `control`, and optional `session_event`, then `sandbox/extension_bridge/bot_bridge.py` normalizes them into sandbox objects before calling `BotController.update()`.

---

## 2.2 Main Categories of Browser-Exposed Data

The browser exposes several major categories that matter to the bot.

### 2.2.1 Player snake data

This is the most important data. It describes our own snake.

Likely exposed or derivable fields include:

| Category                | Meaning                                  | Bot Use                                           |
| ----------------------- | ---------------------------------------- | ------------------------------------------------- |
| player id / snake id    | Current controlled snake identity        | Detect death, respawn, session change             |
| alive/dead state        | Whether the player is still active       | Stop/recover/reset logic                          |
| head position           | Player head x/y in world coordinates     | Core navigation                                   |
| body segments           | Player body points                       | Self-collision awareness, future path constraints |
| current angle           | Direction snake is currently facing      | Turn planning                                     |
| intended / target angle | Direction game is trying to steer toward | Steering verification                             |
| speed                   | Current movement speed                   | Collision projection                              |
| boost state             | Whether boost is active                  | Boost policy                                      |
| length / mass / score   | Snake growth state                       | Validation metrics                                |
| radius / scale / size   | Collision envelope approximation         | Safety buffer calculations                        |

The bot mostly needs:

```text
self.x
self.y
self.angle
self.speed
self.body
self.length/mass
self.alive
self.snake_id
```

The most critical of these are position, angle, speed, body geometry, and snake identity.

---

### 2.2.2 Enemy snake data

Enemy snake data is the core of threat avoidance.

Likely exposed or derivable fields include:

| Category              | Meaning                                     | Bot Use                    |
| --------------------- | ------------------------------------------- | -------------------------- |
| enemy id              | Unique snake identity                       | Tracking, debugging        |
| enemy head position   | Enemy head x/y                              | Head-on collision risk     |
| enemy body points     | Enemy body geometry                         | Wall/body collision risk   |
| enemy angle           | Enemy facing direction                      | Intercept prediction       |
| enemy speed           | Movement speed                              | Closing threat detection   |
| enemy length / size   | Approximate danger footprint                | Far-threat filtering       |
| alive/visible state   | Whether snake is active and nearby          | Ignore stale entities      |
| distance to player    | Derived from positions                      | Threat ranking             |
| closing speed         | Derived from velocity and relative position | Determines active pressure |
| forward cone relation | Whether threat lies ahead                   | Immediate avoidance        |

The bot uses enemy data for:

* immediate collision avoidance
* projected collision detection
* head-on intercept avoidance
* corridor/threat wall detection
* medium enclosure detection
* far large-snake awareness
* anti-coil behavior
* terminal clearance logic

The current project specifically added layered threat perception:

```text
immediate threat awareness
medium enclosure/gap awareness
far large-snake/body awareness
```

This means not all enemy data is treated equally. The bot samples or filters differently depending on distance and threat type.

---

### 2.2.3 Enemy body segment data

Enemy body segments are often more dangerous than heads during dense-field play.

Important body-related data:

| Data                       | Meaning                                    | Bot Use                       |
| -------------------------- | ------------------------------------------ | ----------------------------- |
| body point x/y             | Segment position                           | Collision envelope            |
| distance from player       | How close the body is                      | Immediate danger trigger      |
| segment density            | How many body points are nearby            | Squeeze/trap detection        |
| body direction / curve     | Approximate wall shape                     | Escape lane scoring           |
| nearest body clearance     | Distance to nearest body wall              | Immediate body clearance mode |
| projected future clearance | Whether current heading will hit body soon | SafetyGate decision           |

This category became especially important in the recent `v0.28.0` candidate work.

The major lesson from recent runs was:

> The bot was sometimes treating the situation as a broad enclosure problem when the real immediate hazard was a nearby passive body segment.

That is why `Immediate body clearance` was added and prioritized above broader medium/far threat logic.

---

### 2.2.4 Food data

Food data is used for growth, but it must be lower priority than survival.

Likely exposed or derivable fields:

| Data               | Meaning                                    | Bot Use            |
| ------------------ | ------------------------------------------ | ------------------ |
| food x/y           | Pellet position                            | Food targeting     |
| food size/value    | Pellet reward estimate                     | Food scoring       |
| food color/type    | Mostly cosmetic unless special food exists | Debug/optional     |
| distance to food   | Derived                                    | Scoring            |
| angle to food      | Derived                                    | Steering target    |
| safety around food | Derived from threats nearby                | Avoid greed deaths |

The current architecture intentionally separates:

```text
food vision radius
threat vision radius
```

This was added because the bot needs to see large enclosing snakes farther away without becoming greedy for far-away food.

Current known live bridge config direction:

```text
AI_VISION_RADIUS = 3000.0
AI_THREAT_VISION_RADIUS = 6500.0
```

> Repo note: This is only true during live bridge execution. `sandbox/config.py` declares `AI_VISION_RADIUS = 400.0` and does not declare `AI_THREAT_VISION_RADIUS`. `sandbox/extension_bridge/bot_bridge.py` dynamically sets `Config.AI_VISION_RADIUS = 3000.0` and `Config.AI_THREAT_VISION_RADIUS = 6500.0` for live browser frames. These are live bridge overrides, not base config values.

The purpose is:

* keep food targeting local
* expand threat awareness farther outward
* avoid steering toward food that is not relevant yet
* detect large snake bodies early enough to avoid enclosure

---

### 2.2.5 Camera and world transform data

The game uses world coordinates internally, but the player sees a rendered canvas.

The browser may expose or allow derivation of:

| Data                   | Meaning                        | Bot Use                     |
| ---------------------- | ------------------------------ | --------------------------- |
| canvas width/height    | Render area                    | Input coordinate conversion |
| camera center          | Current viewport center        | Screen/world conversion     |
| scale/zoom             | World-to-screen ratio          | Mouse steering conversion   |
| map size/radius        | World boundary information     | Boundary avoidance          |
| player screen position | Where player appears on canvas | Command targeting           |
| device pixel ratio     | Browser rendering scale        | Correct input coordinates   |

This matters because the bot chooses a desired heading in world-space, but the browser usually applies steering through screen-space input behavior.

So the bridge needs to convert:

```text
desired world heading → browser input target
```

or directly set the page’s target direction if the page exposes a usable control variable.

---

### 2.2.6 Game/session state

Session state is needed for validation and crash/death detection.

Relevant browser-exposed or derivable information:

| Data              | Meaning                         | Bot Use                   |
| ----------------- | ------------------------------- | ------------------------- |
| current snake id  | Identity of current life        | Detect death/respawn      |
| previous snake id | Last known identity             | Compare for session break |
| alive flag        | Whether controlled snake exists | Stop or reset             |
| frame count       | Number of frames processed      | Validation metrics        |
| timestamp         | Time of frame                   | Telemetry                 |
| FPS / tick timing | Game update stability           | Debug latency             |
| connection status | Whether bridge/game is alive    | Fail-safe behavior        |
| score/mass        | Run progress                    | Live validation result    |
| leaderboard/rank  | Optional performance data       | Debug/metrics only        |

Snake ID change is especially important.

In our telemetry, a snake ID change has been used as a strong signal that the prior snake died or the session reset.

---

## 2.3 Browser-Exposed Control Surface

The bot does not only read from the browser. It also sends commands back.

### 2.3.1 Steering command

The main control command is direction.

The Python bot outputs something equivalent to:

```text
desired_heading
```

The browser side applies it as either:

* mouse target position
* page-level direction variable
* synthetic input movement
* direct steering update, depending on bridge implementation

The browser does not decide where to go. It only applies the command.

---

### 2.3.2 Boost command

The second major control command is boost.

The Python bot may output:

```text
use_boost = true/false
boost_reason = optional string
```

Boost should be controlled carefully because it can:

* help escape a collision
* worsen overshoot
* increase turn-radius problems
* waste mass
* cause death if used into a bad lane

Recent architecture keeps boost policy separate from older safety-gate steering layers.

---

### 2.3.3 Reset / reconnect / heartbeat commands

The browser bridge may also expose operational controls such as:

| Command               | Purpose                             |
| --------------------- | ----------------------------------- |
| heartbeat             | Confirm browser connection is alive |
| reconnect             | Restore bridge after reload         |
| reload extension/page | Manual recovery                     |
| pause bot             | Stop sending active commands        |
| resume bot            | Continue command loop               |
| debug dump            | Capture raw frame data              |

These are not gameplay strategy controls, but they matter for reliability.

---

## 2.4 Data the Bot Should Treat as Stable

The bot should depend on a cleaned schema, not raw Slither.io internals.

Stable bot-facing data should include:

```text
frame_id
timestamp
player
visible_food
visible_snakes
visible_threats
canvas/view info
session/alive info
```

A good stable frame shape would look conceptually like:

```json
{
  "frame_id": 12345,
  "timestamp": 1234567890.0,
  "player": {
    "id": "player-snake-id",
    "alive": true,
    "x": 1000.0,
    "y": 2000.0,
    "angle": 1.57,
    "speed": 5.75,
    "mass": 120.0,
    "body": []
  },
  "snakes": [],
  "food": [],
  "view": {
    "canvas_width": 1920,
    "canvas_height": 1080,
    "scale": 1.0
  }
}
```

The exact field names may differ in our current implementation, but this is the conceptual contract.

> Repo validation: The exact field names do differ. The actual browser-to-Python payload emitted by `sandbox/extension_runtime/inject.js` uses `my_snake`, `snakes`, `foods`, `map_radius`, and `control`, not `frame_id`, `player`, `visible_food`, `visible_snakes`, or `view`. Player data includes `id`, `x`, `y`, `angle`, `wang`, `speed`, `sc`, `sct`, `fam`, `playing`, `control_x`, `control_y`, `control_heading`, `inferred_boosting`, `mass`, and `trail`. Enemy snake data includes `id`, `x`, `y`, `angle`, `wang`, `speed`, `sc`, `sct`, `fam`, `mass`, `dead`, and `trail`. Food data includes `x`, `y`, `value`, `source_type`, optional `is_prey`, and optional prey motion fields `ang`, `wang`, and `speed`.

---

## 2.5 Data the Bot Should Not Trust Blindly

Some browser-exposed information can be unstable or misleading.

### 2.5.1 Raw game variable names

Slither.io may use minified or unstable variable names.

These can change when the site updates.

The bridge should isolate Python from those names.

Bad dependency:

```text
Python strategy depends on raw page variable name
```

Better dependency:

```text
Injected JS maps raw page variable → stable JSON field
```

---

### 2.5.2 Render-only state

Anything based only on visual rendering can be lossy.

Examples:

* canvas pixels
* visual color
* animation artifacts
* screen-only positions
* temporary draw effects

The bot should prefer world-space game objects where possible.

---

### 2.5.3 Stale objects

Browser arrays may contain objects that are:

* offscreen
* dead
* not fully initialized
* temporarily missing fields
* visually present but logically stale

The bridge should filter or tag questionable objects.

---

### 2.5.4 Far-away noise

Far threat visibility is useful, but raw far-body data can flood the strategy layer.

That is why the current project moved toward:

```text
near = high fidelity
medium = enclosure/gap logic
far = sampled large-snake awareness
```

The bot should not treat every far body point like an immediate collision threat.

---

## 2.6 Current Bot-Relevant Browser Exposure by System

### 2.6.1 Perception

Browser data needed by perception:

* player position
* player angle
* player speed
* player body
* food positions
* food values/sizes
* enemy heads
* enemy body segments
* enemy speeds/headings if available
* camera/world transform
* frame timing
* alive/session state

Perception turns raw browser data into:

* nearest food
* best food target
* highest threat
* active threat count
* closing threat count
* immediate threat count
* medium enclosure data
* far enclosure data
* nearest body clearance
* projected collision candidates

---

### 2.6.2 Strategy

Strategy does not need raw browser internals.

It needs processed perception.

Browser-derived data used by strategy includes:

* whether a threat is immediately dangerous
* whether current heading is unsafe
* whether a lane is opening/closing
* whether the bot is trapped or being squeezed
* whether a recent escape basin should be avoided
* whether food is safe enough to pursue
* whether terminal clearance should activate
* whether immediate body clearance should override broader logic

Current known strategy modes include or imply:

```text
seek_food
avoid_threat
recover_after_pressure
medium enclosure avoidance
far enclosure awareness
immediate body clearance
terminal clearance break
stuck escape / replanning
anti-coil / squeeze counter behavior
```

> Repo note: Current concrete `StrategyMode` enum values are `wander`, `seek_food`, `avoid_boundary`, `avoid_threat`, `recover_after_pressure`, `pressure_attack`, `contested_scavenge`, and `shadow_target`. The listed items above are partly implemented as `defensive_reason` values or strategy behaviors rather than enum modes.

---

### 2.6.3 SafetyGate

SafetyGate uses browser-derived geometry to decide whether the strategy’s chosen heading is safe.

It checks things like:

* projected collision
* tactical lookahead collision
* enemy head intercept
* body collision envelope
* whether fallback heading is materially safer
* whether the requested heading should be preserved

A key recent correction:

> If the sampled fallback is not materially safer than the requested heading, SafetyGate should not blindly snap to an arbitrary fallback.

This matters because a bad fallback can kill the snake even when the strategy chose a better escape heading.

> Implementation note: `SafetyGate.filter_action()` evaluates the requested heading, selected final heading, and fallback comparison metadata for telemetry. It emits `requested_heading_quality`, `final_heading_quality`, and `safetygate_fallback_quality` through `BotController.last_decision` without changing the chosen heading.

---

### 2.6.4 Controller

Controller turns the final bot decision into browser action.

Browser-facing command fields likely include:

```text
heading
boost
reason/debug label
```

Controller also records telemetry such as:

```text
strategy_mode
strategy_reason
gate_reason
requested_heading
final_heading
use_boost
active_threat_count
closing_threat_count
visible_snake_count
visible_food_count
```

> Repo validation: The live command returned to the browser is currently `target_x`, `target_y`, `boost`, and `decision`. The injected script applies this by setting `window.xm`, `window.ym`, and `window.setAcceleration()`. `BotController.last_decision` records strategy mode/reason, requested/final heading and boost, safety gate result, active/closing/persistent/recent/reacquired threat counts, visible food/snake counts, Phase B heading-quality telemetry, clearances, fallback material-safety, and projected/tactical collision chain lengths.
>
> Implementation note: Compact recording flattens `nearest_head_clearance`, `requested_heading_risk`, `final_heading_risk`, `fallback_materially_safer`, and `tactical_collision_chain_length` as top-level JSONL keys for live recording analysis. This is telemetry plumbing only; it does not change strategy behavior or implement titan assassin behavior.
>
> v0.30.0-live-safetygate-shadow-abort: A live death recording showed sustained `shadow_target` while SafetyGate repeatedly reported `projected_collision`, negative clearance, and high final heading risk. Controller now aborts `shadow_target` into recovery when `projected_collision_chain_length >= 12` and any of `nearest_body_clearance < 0`, `nearest_head_clearance < 0`, or `final_heading_risk >= 1.0` is true. The abort adds a short cooldown and records `shadow_abort_active`, `shadow_abort_reason`, and `shadow_abort_cooldown_remaining` for compact live recordings. This is a live-telemetry safety patch, not titan assassin behavior, hunting/intercept geometry, food scoring, boost policy, or threat-corridor tuning.
>
> v0.31.1-unified-scorer-emergency-control: Compact recording also includes emergency scorer override telemetry: `unified_scorer_override_active`, `unified_scorer_override_reason`, `unified_scorer_score_delta`, `unified_scorer_original_final_heading`, `unified_scorer_applied_heading`, and `unified_scorer_override_frames_count`. The scorer can override heading only during collision-pressure emergencies when its score beats the SafetyGate final heading by more than 50 points; boost policy remains unchanged.
>
> v0.31.2-candidate-trajectory-clearance: Compact recording adds scorer diversity and projected-clearance diagnostics: `unified_scorer_candidate_count`, `unified_scorer_heading_span`, `unified_scorer_top_heading_span`, `unified_scorer_unique_top_headings`, `unified_scorer_score_spread`, `unified_scorer_clearance_score_spread`, and `unified_scorer_turn_cost_spread`. Top candidates also include minimum projected body/head clearance and `trajectory_clearance_score`.
>
> v0.31.3-negative-clearance-margin: Compact recording adds negative-clearance lower-margin diagnostics: `unified_scorer_negative_clearance_override_active`, `unified_scorer_projected_body_clearance_improvement`, `unified_scorer_negative_clearance_score_margin`, and `unified_scorer_min_projected_clearance_improvement`. The generic scorer override margin remains 50 points; the lower margin only applies when projected body clearance improves.

---

## 2.7 Telemetry Exposed Through the Browser Bridge

The browser bridge feeds live telemetry into Python logging.

Important telemetry categories:

### 2.7.1 Frame identity

```text
frame number
timestamp
session id
snake id
alive/dead state
```

### 2.7.2 Player state

```text
position
angle
speed
mass/score
boost state
```

### 2.7.3 World visibility

```text
visible snakes
visible food
visible body segments
active threats
closing threats
immediate threats
medium threats
far threats
```

### 2.7.4 Bot decision

```text
strategy mode
strategy reason
requested heading
safety gate result
final heading
boost decision
boost reason
```

### 2.7.5 Failure analysis

```text
projected_collision count
enemy_head_intercept count
tactical_lookahead_collision count
terminal clearance frames
snake id change
mass at death
frame of death
```

This is why the browser bridge is so important. Without this telemetry, we would only know that the snake died, not why.

> Implementation note: Compact session recording now receives Phase B fields such as `nearest_body_clearance`, `nearest_head_clearance`, `requested_heading_risk`, `final_heading_risk`, `fallback_materially_safer`, `projected_collision_chain_length`, `tactical_collision_chain_length`, `requested_heading_quality`, `final_heading_quality`, and `safetygate_fallback_quality` from `BotController.last_decision`. Broader strategy/perception fields such as `immediate_threat_count`, `medium_threat_count`, `far_threat_count`, `gap_width_best`, and `trap_basin_id` remain planned.

---

## 2.8 Why the Browser Exposure Matters More Than OCR

A screenshot can show the game visually, but it does not reliably expose:

* exact world coordinates
* true enemy body geometry
* internal speed
* exact angle
* stable snake identity
* offscreen/far snake bodies
* food value
* collision prediction
* frame-by-frame strategy cause

OCR/computer vision would force the bot to guess.

The browser bridge lets the bot reason from structured state.

That is why the debug extension is central to the project.

---

# 3. Planned Schema Cleanup and Recommended Improvements

The Markdown file should remain a readable explanation of the bridge and how the bot uses it. The strict contract should eventually live in a generated schema file.

However, generated schema work is not the immediate performance blocker. The immediate blocker is that several live recording fields are already anticipated by `bot_bridge.py`, but are not yet populated by `BotController.last_decision`, perception, strategy, or SafetyGate.

## 3.1 Current development rule

The official Slither.io game is the only valid performance reference.

The sandbox may still be used for narrow logic tests, such as:

* a heading-risk scorer ranks one heading safer than another
* SafetyGate does not select a fallback that is mathematically worse than the requested heading
* strategy state transitions occur after a defined number of repeated collision-chain frames
* perception derives the expected nearest-body clearance from a fixed geometry fixture

The sandbox should not be used to claim live performance improvement.

Invalid conclusion:

```text
The scenario passed in sandbox, so the bot should survive better live.
```

Valid conclusion:

```text
This isolated logic invariant passed, so the implementation behaves as expected for that fixed geometry.
```

## 3.2 Priority order

Current recommended priority order:

```text
1. Populate live telemetry gaps.
2. Canonicalize live bridge config.
3. Iterate on strategy and SafetyGate behavior using official-game recordings.
4. Add generated schema tooling after the live telemetry fields are stable.
```

## 3.3 Live telemetry completion

Phase B populates the missing decision and risk fields that are already useful to compact recording. Remaining listed fields are still planned where the owning subsystem does not yet emit them.

Recommended minimum live-frame telemetry:

```text
snake_id
mass
strategy_mode
defensive_reason
requested_heading
final_heading
requested_boost
final_boost
safety_gate_overridden
safety_gate_reason
nearest_body_clearance
nearest_head_clearance
requested_heading_risk
final_heading_risk
fallback_materially_safer
projected_collision_chain_length
tactical_collision_chain_length
active_threat_count
closing_threat_count
immediate_threat_count
medium_threat_count
far_threat_count
visible_snake_count
visible_food_count
gap_width_best
trap_basin_id
```

These fields should be populated as close as possible to the code that actually knows the answer:

| Field family | Likely owner |
| --- | --- |
| nearest clearances | Perception or SafetyGate threat evaluation |
| requested/final heading risk | SafetyGate |
| fallback material improvement | SafetyGate fallback selection |
| projected/tactical collision chains | Controller or SafetyGate state |
| immediate/medium/far threat counts | Perception |
| gap/trap basin data | Strategy or defensive scoring layer |
| final command fields | Controller |

## 3.4 Canonical live bridge config

The live bridge currently overrides several config values during browser execution. That is acceptable for experimentation, but it should be made explicit because live-game tuning is now canonical.

Recommended cleanup:

* declare `AI_THREAT_VISION_RADIUS` in `sandbox/config.py`, or move live-only values into a dedicated live bridge config object
* document that official-game tuning uses the live bridge values
* avoid treating sandbox defaults as official performance settings
* keep food vision and threat vision separate

Current live values to preserve as the official-game baseline unless changed intentionally:

```text
Config.WORLD_RADIUS = map_radius
Config.AI_VISION_RADIUS = 3000.0
Config.AI_THREAT_VISION_RADIUS = 6500.0
Config.BASE_RADIUS = 40.0
```

## 3.5 Generated schema work

A generated schema file is still useful, but it should follow the live telemetry completion work.

This Markdown file should continue to cover:

```text
docs/browser_exposed_state.md
```

Recommended Markdown sections:

```text
1. Raw page variables read by inject.js
2. Clean JSON fields emitted by inject.js
3. Fields consumed by bot_bridge.py
4. Fields consumed by Perception
5. Fields consumed by Strategy
6. Fields consumed by SafetyGate
7. Fields emitted into telemetry logs
8. Fields sent back to browser as commands
9. Deprecated fields
10. Fields planned but not currently used
```

Recommended generated schema source of truth:

```text
docs/browser_bridge_schema.generated.json
```

Recommended debug command:

```text
python -m sandbox.tools.dump_browser_schema
```

The tool should capture one live frame, then output:

* every top-level browser frame field
* every nested player field
* every nested enemy snake field
* every nested food field
* every command field returned to the browser
* nullability
* observed types
* sample values
* whether Python currently uses the field
* whether compact recording currently emits the field
* whether the field is current, deprecated, or planned

> Implementation note: `docs/browser_bridge_schema.generated.json` and `sandbox.tools.dump_browser_schema` are recommended future files/tools and do not currently exist.
>
> They should not block `v0.29.0-live-telemetry-ground-truth`.

---

## 3.6 Suggested Stable Browser-to-Python Contract

A clean long-term contract should look like this:

```text
Browser page
  ↓
Injected JS extracts raw page state
  ↓
Injected JS normalizes into stable frame schema
  ↓
Extension bridge sends frame to Python
  ↓
Python Perception builds tactical model
  ↓
Strategy selects desired action
  ↓
SafetyGate validates action
  ↓
Controller sends final command
  ↓
Browser applies steering/boost
```

The browser-facing schema should remain boring and stable.

The Python bot should never need to know whether Slither.io internally named something `snake.xx`, `snake.yy`, `foods`, `os`, `gsc`, or anything else.

The bridge should hide that.

---

# 4. Short Version

The browser exposes everything the bot needs to survive and navigate:

* our snake
* enemy snakes
* enemy body geometry
* food
* camera/world transform
* canvas/input state
* game/session state
* frame timing
* score/mass
* death/session transitions
* command hooks for steering and boost

The bot should not directly depend on raw Slither.io internals.

It should depend on a cleaned browser bridge schema.

The extension is the translator between the messy page world and the testable Python bot.
