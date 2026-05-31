# Unified Heading Scorer

## v0.31.0-unified-heading-scorer

Phase A added a telemetry-only `UnifiedHeadingScorer`. It evaluates candidate headings with one continuous score and records what it would have selected.

Phase B enables a narrow emergency-control handoff. Current behavior still begins with Strategy, Steering, and SafetyGate. Normal cruising remains controlled by that existing path. After SafetyGate chooses its final heading, the scorer may override heading only during collision-pressure emergencies and only when its selected score is materially better.

The scorer exists to replace rule-cascade reasoning later, after validation against official Slither.io recordings. It is intended to expose and now narrowly respond to frames where boolean gates disagree, such as `final_heading_risk == 0` while body clearance remains negative or unsafe.

The scorer samples 32 headings around the full circle plus current, requested, and final SafetyGate headings. It records compact telemetry for the selected heading, current/requested/final scores, final-heading agreement, best reason, and the top three candidates.

Scoring terms:

```text
open_space_score
body_clearance_score
head_clearance_score
boundary_score
projected_collision_score
enemy_head_intercept_risk
turn_cost_penalty
collision_chain_penalty
```

Named constants in `UnifiedHeadingScorer` weight these terms. Negative or very low clearance is penalized even when the existing heading evaluator reports `collision_risk == 0`.

This is not titan assassin behavior, hunting/intercept geometry, boost-policy tuning, food scoring, or threat-corridor tuning.

## v0.31.1-unified-scorer-emergency-control

Emergency heading override is active only when one of these collision-pressure signals is present:

```text
projected_collision_chain_length >= 3
tactical_collision_chain_length >= 3
shadow_abort_active == true
nearest_body_clearance < 0
nearest_head_clearance < 0
final_heading_risk >= 1.0
safety_gate_reason == projected_collision
safety_gate_reason == tactical_lookahead_collision
```

The scorer may override only when:

```text
unified_scorer_selected_score > unified_scorer_final_score + 50.0
```

When active, the scorer controls heading only. Boost remains the SafetyGate-selected boost value. `final_heading` records the applied heading, while `unified_scorer_original_final_heading` records the pre-override SafetyGate heading.

Additional telemetry:

```text
unified_scorer_override_active
unified_scorer_override_reason
unified_scorer_score_delta
unified_scorer_original_final_heading
unified_scorer_applied_heading
unified_scorer_override_frames_count
```

The next live validation question is whether `nearest_body_clearance` improves, or at least degrades more slowly, after scorer override activates. If clearance still worsens under scorer control, do not expand control; recalibrate scorer weights first.

## v0.31.2-candidate-trajectory-clearance

A live emergency-control recording showed heading diversity collapse: top scorer candidates repeatedly locked into a tiny arc near the current heading. The scorer was over-relying on turn cost because all candidates shared the same current/global clearance values.

The scorer now adds candidate-specific projected clearance over short horizons:

```text
t+1 frame
t+3 frames
t+6 frames
```

For each heading it records projected body clearance, projected head clearance, minimum projected clearances, projected clearance trend, and a `trajectory_clearance_score`. This lets emergency scoring prefer headings that improve clearance instead of choosing the lowest-turn heading when all current clearances are already bad.

Additional diversity telemetry:

```text
unified_scorer_candidate_count
unified_scorer_heading_span
unified_scorer_top_heading_span
unified_scorer_unique_top_headings
unified_scorer_score_spread
unified_scorer_clearance_score_spread
unified_scorer_turn_cost_spread
```

Compact top candidates now include:

```text
min_projected_body_clearance
min_projected_head_clearance
trajectory_clearance_score
```

Emergency control scope remains unchanged. Boost policy remains unchanged. Future live validation should check that candidate count remains much larger than three, top candidates do not stay locked to a tiny heading arc, `trajectory_clearance_score` differs across candidates, and `nearest_body_clearance` improves or degrades more slowly after scorer override activates.

## v0.31.3-negative-clearance-margin

The generic emergency score margin remains `50.0`. Negative body-clearance recovery now has a narrower lower-margin path:

```text
nearest_body_clearance < 0
best scorer reason == negative_body_clearance
score_delta >= 20.0
selected min_projected_body_clearance >= final min_projected_body_clearance + 1.5
```

This lower-margin path is not a global threshold reduction. It only applies when the selected heading is both better by score and objectively better by projected body clearance. The override reason is `negative_body_clearance_projected_improvement`.

Additional telemetry:

```text
unified_scorer_negative_clearance_override_active
unified_scorer_projected_body_clearance_improvement
unified_scorer_negative_clearance_score_margin
unified_scorer_min_projected_clearance_improvement
```

Normal cruising remains unchanged. Boost policy remains unchanged. This is not titan assassin behavior and not threat-corridor tuning.
