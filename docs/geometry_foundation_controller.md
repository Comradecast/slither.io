# Geometry Foundation Controller

## Purpose

`v0.33.0-geometry-foundation-controller` replaced the legacy live heading
cascade with a geometry-first controller foundation. The final rescue pass now
routes live control through `SurvivalKernel` by default, so this controller is a
fallback/helper path unless `Config.SURVIVAL_KERNEL_ENABLED` is disabled.

The active runtime path is:

```text
PerceptionState
-> GeometryFoundationController
-> swept trajectory survival scoring
-> intent bias
-> final safety invariant check
-> Action
-> telemetry receipt
```

The old StrategyMode cascade is no longer primary live heading authority when
`GEOMETRY_FOUNDATION_CONTROLLER_ENABLED` is true.

## Active Controller

Implemented in:

```text
sandbox/bot/geometry_foundation_controller.py
```

Main classes:

```text
IntentContext
TrajectoryCandidate
GeometryDecision
SafetyInvariantResult
GeometryFoundationController
```

`BotController.update()` reaches this controller only when
`Config.SURVIVAL_KERNEL_ENABLED` is false and
`Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED` is true. The survival kernel is
the default live heading authority.

## Scoring Priority

Candidate scoring is survival-first:

```text
1. include current t0 clearance before future swept samples
2. combine trusted clearance sources into effective clearance
3. project swept clearance from observed movement heading when available
4. penalize headings not reachable within the short turn horizon under pressure
5. reject collision-imminent or boundary-suicide candidates
6. min effective total clearance
7. min effective body clearance
8. min effective head clearance
9. effective boundary clearance
10. clearance trend
11. intent bias
12. turn cost
13. radar/open-arc diagnostic bias
```

Food and turn cost cannot outrank survival. Radar/open-arc values remain useful
diagnostics, but they are low-weight context rather than primary truth.
Current negative body or head clearance is treated as immediate collision
pressure even if later projected samples recover.

Effective clearance is the strictest trusted signal available:

```text
effective_body_clearance = min(
  legacy/current nearest_body_clearance,
  current scale/capsule body clearance,
  swept projected body clearance
)

effective_head_clearance = min(
  legacy/current nearest_head_clearance,
  current scale/capsule head clearance,
  swept projected head clearance
)

effective_total_clearance = min(
  effective_body_clearance,
  effective_head_clearance,
  current/swept boundary clearance
)
```

If legacy/current clearance is stricter than capsule geometry, it overrides the
optimistic geometry value for scoring, rejection, and emergency ordering.

Soft danger buffers heavily penalize candidates before they go technically
negative:

```text
BODY_DANGER_CLEARANCE = 30.0
HEAD_DANGER_CLEARANCE = 50.0
TOTAL_DANGER_CLEARANCE = 30.0
```

When `BotController` has an observed movement heading from the prior frame, the
active controller starts turn-limited swept trajectory projection from that
movement heading rather than assuming an instant snap from `my_angle` to the
candidate heading. Under caution, danger, and collision pressure, candidates
that require more than the short reachability horizon are penalized before
intent and diagnostics. Safe cruising still allows broad turns when their
clearance advantage is large enough.

During danger/collision pressure, the controller also suppresses abrupt selected
heading flips relative to the prior geometry heading unless the flip is
materially safer. This is a geometric ranking guard, not a mode or cooldown.

`pre_caution_squeeze_active` is an internal scoring condition, not a public
pressure label. When the official clearance pressure remains `safe` but
near-term body clearance has collapsed for multiple consecutive frames while
effective total clearance is still positive and local escape candidates are
weak, geometry foundation scores escape candidates with caution-like body
pressure weights. Telemetry records both facts:

```text
geometry_foundation_clearance_pressure_level = "safe"
geometry_foundation_pre_caution_squeeze_active = true
```

This does not promote render/interpolated browser position or turn-scale
diagnostics into control. Those browser diagnostics remain telemetry-only.

## Intent Bias

Intent does not command headings. It only adds modest utility after survival
scoring.

Initial intents:

```text
survive
recover
food
boundary
```

Food intent is only useful when the candidate remains safe by swept clearance.
Boundary intent biases toward improving boundary clearance. Opportunity/titan
assassin behavior is intentionally out of scope.

## Legacy Flow

The old path:

```text
StrategyMode / shadow_target / recover_after_pressure
-> Steering
-> SafetyGate fallback
-> emergency UnifiedHeadingScorer override
```

remains in the repo for tests, comparison, and diagnostics. When
`LEGACY_CONTROLLER_TELEMETRY_ENABLED` is true, `BotController` records legacy
requested/final headings and SafetyGate diagnostics, but those values do not own
the active heading.

## Safety Invariant

After geometry selection, the invariant check:

```text
denies unsafe boost
rejects collision-imminent selected candidates when a materially safer swept
fallback exists
records all-candidates-imminent emergency selection when no safe candidate exists
records whether it changed the heading
```

Boost remains conservative and uses existing boost-safety logic. This milestone
does not broaden boost aggression.

When every candidate is collision-imminent or rejected, the controller keeps
geometry authority and selects the least-bad candidate by explicit emergency
ordering:

```text
1. highest min_total_clearance
2. reachable within the short turn horizon
3. lowest turn-lag penalty
4. strongest pressure escape bucket
5. best near-term body/total clearance delta
6. best clearance_trend
7. highest min_body_clearance
8. highest min_head_clearance
9. lowest turn cost
```

Telemetry marks this with `geometry_foundation_no_safe_candidate = true` and
`geometry_foundation_invariant_reason = "all_candidates_collision_imminent"`.
Those `min_*` values are effective clearances on the active candidate.

## Enemy Intent And Pressure Escape

Enemy intent prediction is derived from normalized browser facts already in
perception. The browser does not expose raw enemy `vx` / `vy`.

```text
current_velocity = sp * [cos(ang), sin(ang)]
prediction_heading = blend_angle(ang, wang, ENEMY_WANG_BLEND)
intended_velocity = sp * [cos(prediction_heading), sin(prediction_heading)]
ENEMY_WANG_BLEND = 0.3
```

The dynamic enemy head danger envelope combines the player radius, enemy radius,
a safety margin, relative-speed lookahead, and turn-intent uncertainty. Close
heads moving away receive less penalty than heads whose intended path converges
with the reachable candidate path.

Under caution/danger/collision body pressure, candidates are bucketed by
near-term body and total clearance expansion:

```text
worsening
flat
improving
strong_escape
```

Strong reachable escapes are preferred under body pressure. Safe pressure frames
still report the bucket, but pressure escape score remains zero. Boost behavior
and legacy authority remain unchanged.

Raw browser hazard authority is fail-closed. The bridge derives raw enemy
head/body clearances from browser snake payloads before perception filtering and
passes them into `PerceptionState.raw_hazard`. Geometry scoring includes those
raw clearances as stricter effective body/head clearances, so raw danger can
turn a filtered-model `safe` frame into caution/danger/collision pressure. When
raw visibility is missing while playable, the controller records uncertainty,
does not boost, reduces food influence, and uses conservative survival/recovery
heading pressure until raw visibility returns.

If normal candidates provide no useful body escape under pre-caution,
caution, danger, or collision pressure, the controller expands candidate
generation before final ranking. The expanded set keeps the normal headings and
adds higher-resolution offsets around current movement/current/previous
selected headings, offsets around the largest open arc center, a heading away
from the nearest local body-pressure direction, and a denser full-circle sweep.
This was needed because live recordings showed frames where scoring could not
choose an improving escape because none existed in the normal candidate set.
Each candidate records its source as `normal`, `open_arc`,
`current_heading_offset`, `movement_heading_offset`,
`previous_heading_offset`, or `full_circle_expanded`, so live recordings can
separate normal candidate failure from expanded/open-arc usefulness.

Absolute positive near-term body delta was too strict for squeeze setups: a
candidate can still be the best escape if it is less negative than the normal
baseline. The controller therefore records `relative_escape` when a reachable
candidate is materially better than the best normal candidate without creating
a new public bucket label. Under pre-caution/caution/danger/collision body
pressure, reachable relative escapes can beat worsening normal candidates when
head-intercept risk, effective total clearance, turn lag, and collision status
do not veto promotion. Reachable open-arc flat or relative candidates can be
promoted over worsening normal choices for the same reason. Expanded candidates
can also be promoted when normal candidates contain no useful escape and the
expanded candidate is materially better. Safe/open conditions keep normal
selection behavior.

Under pre-caution/caution/danger/collision body pressure, worsening candidates
receive large escape penalties, flat candidates are only acceptable when no
better reachable improving candidate exists, and strong reachable escapes beat
normal improving candidates unless enemy head intercept risk is materially
worse. No-safe ordering remains least-bad and now keeps escape bucket and
relative escape value ahead of near-term delta and secondary clearance details
after total clearance and reachability.

## Telemetry

Key fields:

```text
controller_architecture = "geometry_foundation"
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
geometry_foundation_raw_hazard_active
geometry_foundation_raw_hazard_pressure_level
geometry_foundation_raw_hazard_source
geometry_foundation_raw_hazard_body_clearance
geometry_foundation_raw_hazard_head_clearance
geometry_foundation_raw_hazard_effective_clearance
geometry_foundation_raw_hazard_overrode_model_safe
geometry_foundation_model_safe_but_raw_danger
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
geometry_foundation_normal_strong_escape_candidate_count
geometry_foundation_expanded_strong_escape_candidate_count
geometry_foundation_open_arc_strong_escape_candidate_count
geometry_foundation_relative_escape_candidate_count
geometry_foundation_selected_relative_escape
geometry_foundation_expanded_best_bucket
geometry_foundation_expanded_best_near_term_body_delta
geometry_foundation_expanded_best_near_term_total_delta
geometry_foundation_expanded_best_relative_body_delta
geometry_foundation_expanded_best_relative_total_delta
geometry_foundation_best_normal_bucket
geometry_foundation_best_normal_near_term_body_delta
geometry_foundation_best_normal_near_term_total_delta
geometry_foundation_open_arc_candidate_bucket
geometry_foundation_open_arc_candidate_score
geometry_foundation_open_arc_candidate_near_term_body_delta
geometry_foundation_open_arc_candidate_near_term_total_delta
geometry_foundation_open_arc_candidate_relative_body_delta
geometry_foundation_open_arc_candidate_relative_total_delta
geometry_foundation_open_arc_promotion_active
geometry_foundation_open_arc_promotion_reason
geometry_foundation_open_arc_promoted_heading
geometry_foundation_open_arc_promotion_rejected_reason
geometry_foundation_expanded_candidate_promoted
geometry_foundation_expanded_candidate_promotion_reason
geometry_foundation_expanded_candidate_promotion_rejected_reason
geometry_foundation_expanded_promoted_heading
geometry_foundation_no_safe_relative_escape_used
geometry_foundation_no_safe_selected_candidate_source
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

Death-adjacent perception diagnostics live beside the geometry telemetry. Raw
browser enemy head/body clearances are also active geometry authority: they can
override filtered-model safe pressure, contribute to effective clearances,
dampen food intent, and expand escape generation. Runtime frames expose raw
browser enemy counts, trail point counts, and nearest raw enemy head/body
distances. The bridge preserves raw-to-visible, visible-to-perception,
perception-to-threat, and raw-to-threat drop counts in compact JSONL. Perception
adds nearest processed enemy head/body distances and processed/filter counts. On
death/session-end records, the bridge copies a small previous-active-frame
snapshot and classifies the mismatch when the browser reports death after the
model reported safe pressure and zero active threats. Recording lifecycle, boost
policy, and legacy authority remain unchanged.

When SurvivalKernel telemetry is present, death-adjacent classification uses
SurvivalKernel fields before geometry foundation fallback fields. The compact
death record preserves the previous SurvivalKernel pressure, raw hazard state,
selected reachability/source, selected clearance, raw/perceived clearances, and
candidate counts. SurvivalKernel-safe browser deaths with no raw/visible enemies,
no active threats, and no raw hazard are now reported with survival-specific
mismatch reasons such as `survival_raw_snakes_missing_before_death` or
`survival_model_safe_death`, not `not_a_mismatch`. This is audit-only and does
not restore geometry/legacy heading authority over the SurvivalKernel.

Clearance pressure is classified as `safe`, `caution`, `danger`, or
`collision`. Body thresholds are 60/30/0 units; head thresholds are 80/50/0
units. `BotController` now computes observed movement heading when it has a
previous frame position. The first frame, or a frame with no movement, records
the movement-heading fields as `None`.

Boost telemetry is diagnostic only. It records whether the selected geometry
candidate requested boost, whether the existing invariant boost-safety check
allowed that selected request, the boost-safety reason when present, the final
Action boost, and whether the request was denied by boost safety or invariant
fallback. It does not change boost policy, thresholds, scoring, or heading
selection.
