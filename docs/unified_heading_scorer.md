# Unified Heading Scorer

## v0.31.0-unified-heading-scorer

Phase A adds a telemetry-only `UnifiedHeadingScorer`. It evaluates candidate headings with one continuous score and records what it would have selected, but current live behavior is unchanged: Strategy, Steering, SafetyGate, boost decisions, and the final browser command still follow the existing pipeline.

The scorer exists to replace rule-cascade reasoning later, after validation against official Slither.io recordings. It is intended to expose frames where boolean gates disagree, such as `final_heading_risk == 0` while body clearance remains negative or unsafe.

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
