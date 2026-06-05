# Live Geometry Controller

## Purpose

`v0.32.0-live-geometry-controller` moved the bot away from repeated
death-by-death cascade patches and toward a geometry-first, scorer-first control
model. `v0.33.0-geometry-foundation-controller` made that geometry foundation
an active controller. The final rescue pass now makes `SurvivalKernel` the
default live heading controller and uses `LiveGeometryAnalyzer` as a helper for
survival candidate geometry.

The legacy path was:

```text
Strategy -> Steering -> SafetyGate -> emergency UnifiedHeadingScorer override
```

That path is now retained for comparison telemetry when explicitly enabled.
The active default path is:

```text
PerceptionState
-> SurvivalKernel
-> dense candidate generation
-> LiveGeometryAnalyzer swept trajectory geometry
-> hard rejection / least-bad survival ordering
-> Action
```

Boost is disabled by default in the survival kernel.

## Prior-Art Concepts Used

The design is based on concepts surveyed in `docs/prior_art_slither_bots.md`:

- scale-aware snake width from browser `sc`
- separate head/body geometry envelopes
- angular occupancy sectors
- nearest blocker per sector
- largest open arc extraction
- radar-style first-collision ray scans as diagnostics
- open-ray fraction and surround pressure
- short-horizon swept trajectory clearance against inflated body/head geometry

The implementation re-creates these ideas in Python against normalized
`PerceptionState`; it does not copy public bot JavaScript.

## Data Inputs

The analyzer consumes:

- `PerceptionState.my_head`, `my_angle`, `my_speed`, `my_radius`, `my_scale`
- `visible_obstacles` with body positions, radius, source id, and optional scale
- `visible_snakes` with head positions, radius, speed, heading, velocity, and
  optional scale
- existing Strategy requested heading
- existing legacy final heading
- optional `UnifiedHeadingScorer` selected heading

## New Classes

Implemented in `sandbox/bot/live_geometry.py`:

- `GeometryObstacle`
- `BodyCapsule`
- `HeadDisk`
- `AngularSector`
- `RadarRay`
- `OpenArc`
- `TrajectorySample`
- `SweptTrajectoryClearance`
- `CandidateGeometry`
- `LiveGeometryAnalysis`
- `LiveGeometryChoice`
- `LiveGeometryAnalyzer`
- `LiveGeometryController`

`v0.33.0` adds `sandbox/bot/geometry_foundation_controller.py`:

- `IntentContext`
- `TrajectoryCandidate`
- `GeometryDecision`
- `SafetyInvariantResult`
- `GeometryFoundationController`

The final rescue pass adds `sandbox/bot/survival_kernel.py`:

- `SurvivalCandidate`
- `SurvivalDecision`
- `SurvivalKernel`

## Geometry Features

The current telemetry slice computes:

- scale-aware body/head clearances beside current clearance
- angular occupancy over 32 sectors
- largest open arc
- 32-ray radar scan up to a fixed local distance for diagnostics
- body capsules between sampled body points, with point-capsule fallback for
  each sampled point
- projected enemy head disks using intended velocity derived from `ang`, `wang`,
  and `sp`; the browser does not expose raw enemy `vx` / `vy`
- turn-limited swept candidate trajectory samples at t0, t+1, t+3, t+6, and t+10
- optional observed movement heading as the swept trajectory start heading
- candidate-specific swept body/head/boundary/min clearance
- radar/open-arc values as secondary diagnostics and low-weight score inputs
- boundary forward distance
- geometry score and top candidates

Ray/radar logic is no longer treated as the primary truth source for the
geometry comparison score. A candidate with an apparently open radar ray can
still be marked blocked when the short-horizon swept path intersects inflated
body/head geometry.

`v0.33.0` includes current t0 clearance in swept trajectory clearance. This
means the current head position is evaluated before future projection. A
negative current body/head clearance marks the candidate collision-imminent even
when later samples move out of the overlap. Soft danger buffers also penalize
near-zero positive clearance before it becomes negative:

```text
BODY_DANGER_CLEARANCE = 30.0
HEAD_DANGER_CLEARANCE = 50.0
TOTAL_DANGER_CLEARANCE = 30.0
```

The active geometry foundation layer then computes effective clearance from the
strictest trusted source: legacy/current nearest body or head clearance,
current scale/capsule clearance, swept projected clearance, and current/swept
boundary clearance. Effective clearance is what drives active scoring,
collision rejection, and no-safe-candidate ordering, so legacy/current
clearance can override optimistic capsule geometry. Pressure telemetry uses
body caution/danger/collision thresholds of 60/30/0 units and head thresholds
of 80/50/0 units. Boost policy is unchanged.

`v0.33.1` makes the active foundation use observed movement heading when
available for short-horizon swept projection and turn-lag scoring. Candidate
headings are still sampled broadly, but pressure frames add nearby reachable
headings around the movement/current heading, penalize unreachable escapes, and
avoid non-material heading flips relative to the prior geometry selection.

Enemy head projection now derives current velocity from `sp * [cos(ang),
sin(ang)]` and intended velocity from `sp * [cos(blend_angle(ang, wang, 0.3)),
sin(blend_angle(ang, wang, 0.3))]`. The active foundation also scores enemy
head intercept risk with a dynamic danger radius based on scale/radius,
relative speed, lookahead, and turn-intent uncertainty.

Pressure escape buckets classify near-term body/total clearance deltas as
`worsening`, `flat`, `improving`, or `strong_escape`. Under caution/danger body
pressure these buckets bias active geometry scoring toward reachable candidates
that expand clearance immediately. Safe-pressure frames keep normal scoring.
Boost policy is unchanged.

The active foundation now has an internal pre-caution squeeze response for live
recordings where public pressure is still `safe` but body clearance is
collapsing over consecutive frames. The public pressure label remains unchanged;
only escape scoring is escalated to caution-like body-pressure behavior. When
normal candidates contain no useful improving or strong body escape under
pre-caution/caution/danger/collision pressure, candidate generation expands
before final scoring. The expanded set adds high-resolution offsets around the
movement/current/previous selected headings, largest-open-arc center and its
offsets, a heading away from nearest body pressure, and a denser full-circle
sweep. This is still the same geometry foundation controller, not a grid-only
rewrite or competing controller.

Expanded geometry foundation candidates now carry source labels for normal
headings, open-arc headings, current/movement/previous-heading offsets, and the
full-circle expanded sweep. Candidate usefulness is reported separately for
normal, expanded, and open-arc sources. The controller also records
`relative_escape` for reachable candidates that are still negative in absolute
near-term body/total delta but materially less bad than the best normal
candidate. Under pre-caution/caution/danger/collision body pressure, reachable
relative or flat open-arc candidates may be promoted over worsening normal
candidates when head-intercept risk, effective total clearance, turn lag, and
collision status remain acceptable. Safe/open conditions keep normal behavior.
No-safe selection remains least-bad but now includes relative escape value and
candidate source in its diagnostics.

Render/interpolated browser position and turn-scale diagnostics remain
telemetry-only. They are not used by this candidate generation/scoring patch.
Official live Slither.io recordings remain the performance ground truth;
sandbox tests only prove the narrow invariants.

## Telemetry Fields

Controller comparison:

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
```

Scale-aware clearance:

```text
nearest_scale_body_clearance
nearest_scale_head_clearance
scale_body_clearance_delta_vs_current
scale_head_clearance_delta_vs_current
```

Angular/radar diagnostics:

```text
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
```

Each entry in `geometry_top_candidates` also includes swept candidate fields:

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

Boost diagnostics only:

```text
geometry_selected_boost_allowed
geometry_selected_boost_reason
```

Active geometry foundation telemetry:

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
geometry_foundation_open_arc_candidate_count
geometry_foundation_normal_escape_candidate_count
geometry_foundation_expanded_escape_candidate_count
geometry_foundation_open_arc_escape_candidate_count
geometry_foundation_relative_escape_candidate_count
geometry_foundation_selected_relative_escape
geometry_foundation_expanded_best_bucket
geometry_foundation_expanded_best_relative_body_delta
geometry_foundation_expanded_best_relative_total_delta
geometry_foundation_open_arc_candidate_bucket
geometry_foundation_open_arc_promotion_active
geometry_foundation_expanded_candidate_promoted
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
legacy_controller_enabled_for_telemetry
legacy_strategy_mode
legacy_requested_heading
legacy_final_heading
legacy_safety_gate_reason
geometry_vs_legacy_heading_delta
geometry_vs_legacy_score_delta
```

## Rollout Phases

1. Telemetry-only geometry comparison.
2. Live validation against death recordings and normal cruising recordings.
3. Use geometry features inside `UnifiedHeadingScorer`.
4. Move normal heading authority to geometry foundation selection.
5. Demote `SafetyGate` to invariant enforcement, diagnostics, and legacy
   comparison.
6. Delete or demote legacy cascade branches only after telemetry proves parity or
   improvement.

## Default Authority State

The old telemetry-only geometry controller still records:

```text
geometry_controller_authority_enabled = false
```

The active geometry foundation controller is enabled by default through:

```text
GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = true
```

When enabled, StrategyMode, shadow_target, recover_after_pressure, and the
legacy SafetyGate fallback no longer own the live heading decision.

If every geometry foundation candidate is collision-imminent or rejected, the
controller does not fall back to legacy authority. It marks
`geometry_foundation_no_safe_candidate = true` and selects the least-bad
candidate by highest total clearance, best clearance trend, highest body
clearance, highest head clearance, then lowest turn cost. Boost policy is still
unchanged and remains governed by the existing boost-safety check.

Those emergency ordering clearances are effective clearances. If
`BotController` has a previous frame position, it records observed movement
heading and selected-vs-observed heading error; otherwise those fields remain
`None` for offline movement-heading analysis.

## Non-Goals

This is not:

- titan-assassin behavior
- food scoring retuning
- boost aggression tuning
- another shadow-abort/cooldown threshold patch
- full A* pathfinding
- deletion of legacy Strategy/SafetyGate flow
