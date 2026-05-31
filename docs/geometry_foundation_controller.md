# Geometry Foundation Controller

## Purpose

`v0.33.0-geometry-foundation-controller` replaces the legacy live heading
cascade with an active geometry-first controller foundation.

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

`BotController.update()` uses this controller by default and stores the action
from `GeometryDecision` after the final invariant check.

## Scoring Priority

Candidate scoring is survival-first:

```text
1. reject collision-imminent or boundary-suicide candidates
2. min swept total clearance
3. min swept body clearance
4. min swept head clearance
5. swept boundary clearance
6. clearance trend
7. intent bias
8. turn cost
9. radar/open-arc diagnostic bias
```

Food and turn cost cannot outrank survival. Radar/open-arc values remain useful
diagnostics, but they are low-weight context rather than primary truth.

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
records whether it changed the heading
```

Boost remains conservative and uses existing boost-safety logic. This milestone
does not broaden boost aggression.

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
