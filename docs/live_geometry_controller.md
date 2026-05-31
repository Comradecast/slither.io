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

## Geometry Features

The current telemetry slice computes:

- scale-aware body/head clearances beside current clearance
- angular occupancy over 32 sectors
- largest open arc
- 32-ray radar scan up to a fixed local distance for diagnostics
- body capsules between sampled body points, with point-capsule fallback for
  each sampled point
- projected enemy head disks using captured velocity when available
- turn-limited swept candidate trajectory samples at t+1, t+3, t+6, and t+10
- candidate-specific swept body/head/boundary/min clearance
- radar/open-arc values as secondary diagnostics and low-weight score inputs
- boundary forward distance
- geometry score and top candidates

Ray/radar logic is no longer treated as the primary truth source for the
geometry comparison score. A candidate with an apparently open radar ray can
still be marked blocked when the short-horizon swept path intersects inflated
body/head geometry.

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
