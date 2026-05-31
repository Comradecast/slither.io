# Live Geometry Controller

## Purpose

`v0.32.0-live-geometry-controller` starts moving the bot away from repeated
death-by-death cascade patches and toward a geometry-first, scorer-first control
model.

The current production path remains:

```text
Strategy -> Steering -> SafetyGate -> emergency UnifiedHeadingScorer override
```

This milestone adds telemetry-only comparison from a new geometry controller.
It does not replace the legacy path and does not change boost authority.

## Prior-Art Concepts Used

The design is based on concepts surveyed in `docs/prior_art_slither_bots.md`:

- scale-aware snake width from browser `sc`
- separate head/body geometry envelopes
- angular occupancy sectors
- nearest blocker per sector
- largest open arc extraction
- radar-style first-collision ray scans
- open-ray fraction and surround pressure
- candidate-specific projected clearance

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
- `AngularSector`
- `RadarRay`
- `OpenArc`
- `CandidateGeometry`
- `LiveGeometryAnalysis`
- `LiveGeometryChoice`
- `LiveGeometryAnalyzer`
- `LiveGeometryController`

## Geometry Features

The first slice computes:

- scale-aware body/head clearances beside current clearance
- angular occupancy over 32 sectors
- largest open arc
- 32-ray radar scan up to a fixed local distance
- candidate-specific projected body/head clearance at t+1, t+3, t+6, and t+10
- radar open distance for each candidate
- open-arc alignment score
- boundary forward distance
- geometry score and top candidates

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

Boost diagnostics only:

```text
geometry_selected_boost_allowed
geometry_selected_boost_reason
```

## Rollout Phases

1. Telemetry-only geometry comparison.
2. Live validation against death recordings and normal cruising recordings.
3. Use geometry features inside `UnifiedHeadingScorer`.
4. Move normal heading authority to scorer-first selection.
5. Demote `SafetyGate` to invariant enforcement and diagnostics.
6. Delete or demote legacy cascade branches only after telemetry proves parity or
   improvement.

## Default Authority State

Geometry controller authority is default-off. The current implementation records:

```text
geometry_controller_authority_enabled = false
```

No heading or boost command is changed by the geometry controller in this
milestone.

## Non-Goals

This is not:

- titan-assassin behavior
- food scoring retuning
- boost aggression tuning
- another shadow-abort/cooldown threshold patch
- full A* pathfinding
- deletion of legacy Strategy/SafetyGate flow

