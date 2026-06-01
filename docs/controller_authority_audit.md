# Controller Authority Audit

## 1. Current HEAD / branch audited

- Repository: `C:/dev/slither.io`
- Branch: `experiment/mixed-v0.26-control-strategy-boost`
- HEAD audited: `6d426c9 bridge: hard stop auto recordings on session end`
- Preceding relevant commits: `c80a937 bridge: auto record live game sessions`, `1a15841 bridge: log manual recording control outcomes`
- Worktree state before audit edits: clean

## 2. Intended active control chain

When `Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED` is true, the intended active control chain is:

1. `BotController.update(...)`
2. `BotController._update_geometry_foundation(...)`
3. `GeometryFoundationController.derive_intent_context(...)`
4. `GeometryFoundationController.decide(...)`
5. `GeometryFoundationController.final_safety_invariant_check(...)`
6. `BotAction(target_angle=invariant.heading, boost=invariant.boost)`
7. bridge serializes `action.target_angle` to `target_x` / `target_y` and `action.boost` to `response["boost"]`
8. extension runtime applies that target vector and boost flag to the game client

Legacy strategy, steering, safety-gate fallback, and unified heading scorer may produce telemetry under this mode, but must not countermand the geometry foundation action.

## 3. Actual active control chain found in code

The actual code matches the intended chain for heading and boost authority.

`BotController.update(...)` returns immediately into `_update_geometry_foundation(...)` when `Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED` is true, before the legacy `Strategy`, `Steering`, `SafetyGate.filter_action(...)`, and `UnifiedHeadingScorer` path.

Inside `_update_geometry_foundation(...)`, the controller:

- derives geometry intent,
- calls `geometry_foundation_controller.decide(...)`,
- runs `final_safety_invariant_check(...)`,
- creates `BotAction(target_angle=invariant.heading, boost=invariant.boost)`,
- records legacy comparison telemetry after the action is already selected,
- assigns `self.snake.target_angle` and `self.snake.boosting` from that action,
- returns that action.

The only legacy subsystem invoked in the geometry path is `_legacy_controller_comparison(...)`, and its outputs are merged into `last_decision` as legacy-prefixed telemetry fields.

## 4. Heading authority table

| Layer | Active under geometry foundation | Can change final heading | Evidence |
| --- | --- | --- | --- |
| `BotController.update` geometry flag branch | Yes | Selects geometry path only | Returns `_update_geometry_foundation(...)` before legacy path |
| `GeometryFoundationController.decide` | Yes | Yes, selects requested geometry heading | Returns `GeometryDecision.heading` from ranked trajectory candidates |
| `final_safety_invariant_check` | Yes | Yes, but only through geometry invariant fallback | Returns `SafetyInvariantResult.heading` |
| `SafetyGate.filter_action` | No | No | Only called in legacy path and `_legacy_controller_comparison(...)` |
| `UnifiedHeadingScorer` | No | No | `_unified_scorer_telemetry(...)` is used in legacy/comparison code, not the active geometry action path |
| `Strategy` / `Steering` | No | No | Active only when geometry foundation is disabled; comparison output is legacy telemetry |
| Bridge | Yes, transport only | No | Converts final `action.target_angle` to a target point |
| Extension runtime | Yes, transport only | No | Applies received target vector to `window.xm` / `window.ym` |

## 5. Boost authority table

| Layer | Active under geometry foundation | Can change final boost | Evidence |
| --- | --- | --- | --- |
| `GeometryFoundationController.decide` | Yes | Requests candidate boost | `GeometryDecision.boost` comes from selected candidate |
| `final_safety_invariant_check` | Yes | Yes, final authority | `final_boost = final_candidate.boost and boost_safety.allowed` |
| `SafetyGate.is_boost_safe` helper | Yes, as a helper | Can deny boost through invariant | Called by `_boost_safety(...)`, not via `SafetyGate.filter_action(...)` |
| `BotController._update_escape_boost_state` | Yes, state accounting | No | Called after `BotAction` is already created |
| Legacy strategy escape boost | Telemetry only | No | Runs in `_legacy_controller_comparison(...)` under geometry foundation |
| Bridge/runtime | Yes, transport only | No | Serialize and apply `action.boost` / `data.boost` |

Important current detail: `_trajectory_candidate(...)` currently builds candidates with `boost=False`, so the geometry foundation path is structurally conservative on boost unless future candidate generation starts requesting boost.

## 6. Legacy subsystem status table

| Subsystem | Status under geometry foundation | Notes |
| --- | --- | --- |
| `StrategyMode` decisions | Telemetry only | Produced by `_legacy_controller_comparison(...)` |
| Shadow target / pressure attack / recovery modes | Telemetry only | Legacy fields remain in `last_decision` for comparison |
| `Steering.compute(...)` | Telemetry only | Used to compute `legacy_requested_heading` |
| `SafetyGate.filter_action(...)` | Telemetry only | Used to compute `legacy_final_heading`, `legacy_final_boost`, and legacy gate reason |
| `UnifiedHeadingScorer` | Telemetry only in legacy/comparison path | Does not override geometry foundation final heading |
| `LiveGeometryController.telemetry(...)` legacy geometry | Telemetry only | Its fields are legacy/comparison diagnostics, not active authority |
| Escape boost burst/cooldown | State accounting only in geometry path | `_update_escape_boost_state(...)` receives final/requested boost after final action creation |

## 7. Invariant/no-safe-candidate behavior

`GeometryFoundationController.decide(...)` marks `no_safe_candidate` when every candidate has a rejection reason. In that case it sorts candidates with `_least_bad_sort_key(...)` and sets `emergency_selection_reason` to `all_candidates_collision_imminent`.

The least-bad sort key favors higher total clearance, reachable headings, lower turn-lag penalty, better clearance trend, body/head clearance, and lower turn cost. That means no-safe selection is explicit and diagnostic, not silent.

`final_safety_invariant_check(...)` can still replace the selected candidate with a materially safer top candidate when the selected candidate was rejected. It records `geometry_foundation_invariant_overridden`, `geometry_foundation_invariant_reason`, `geometry_foundation_fallback_materially_safer`, and `geometry_foundation_post_invariant_heading`.

## 8. Bridge/runtime serialization behavior

The bridge uses the final `BotAction` without reselecting:

- `target_x = my_snake_data["x"] + math.cos(action.target_angle) * 1000`
- `target_y = my_snake_data["y"] + math.sin(action.target_angle) * 1000`
- `response["boost"] = action.boost`
- `response["decision"] = runtime_decision_metadata(decision)`

The runtime applies the bridge target vector:

- `window.xm = data.target_x - window.slither.xx`
- `window.ym = data.target_y - window.slither.yy`
- `window.setAcceleration(data.boost ? 1 : 0)` behavior is implemented as explicit `1` / `0` branches

The bridge/runtime layer does not call strategy, safety gate, unified scorer, or geometry scoring. If bot control is disabled in the extension, the runtime will not apply the target/boost command even if a response contains coordinates.

## 9. Recording lifecycle interaction

Recording lifecycle code is interleaved in the bridge request handler, but it does not select heading or boost for active bot frames. For valid frames with `bot_enabled` true, the bridge calls `bot_controller.update(...)`, writes telemetry/recording records, then serializes the returned action.

Session-end auto-recording hard stops are handled before action generation and can cause the bridge to send a recording stop response and continue. That affects whether a frame receives a bot command on session-ending/death frames, but it does not change heading/boost selection for normal active frames.

The current HEAD includes auto-recording support. That is outside this authority audit except for its interaction with action serialization; no behavior change was made here.

## 10. Contradictions or risks found

No contradiction was found in the active heading authority: geometry foundation owns the active heading under the current config.

No contradiction was found in bridge/runtime action serialization: the bridge and runtime transport final action data without invoking another control subsystem.

Risk: foundation-specific boost telemetry does not currently include explicit fields named `geometry_foundation_selected_boost_allowed` or `geometry_foundation_selected_boost_reason`. Boost denial is visible through `requested_boost`, `final_boost`, and `geometry_foundation_invariant_reason`, and internally via `SafetyInvariantResult.boost_safety`. Before boost behavior work, add explicit foundation boost telemetry fields.

Risk: the extension runtime gates application on local `isBotEnabled`. A response with no target action, or a target not applied because bot control is disabled, should not be interpreted as geometry foundation choosing no heading.

## 11. Tests added/updated

Added source-lock tests in:

- `sandbox/tests/test_bot.py`
  - `test_geometry_foundation_path_owns_heading_authority_source`
  - `test_geometry_foundation_legacy_controller_is_telemetry_only_source`
  - `test_geometry_foundation_boost_authority_is_explicit_source`
- `sandbox/tests/test_geometry_foundation_controller.py`
  - `test_final_invariant_owns_geometry_boost_authority_source`
- `sandbox/tests/test_extension_bridge_source.py`
  - `test_bridge_serializes_final_action_without_reselecting_heading_or_boost`
  - `test_runtime_applies_bridge_target_vector_and_boost_without_reselecting`
  - `test_recording_lifecycle_does_not_wrap_action_serialization_source`

## 12. Recommendation for next implementation step

Before implementing enemy intent prediction, add explicit foundation boost telemetry fields for selected boost, boost safety allowed, and boost safety reason. Then implement enemy intent prediction strictly inside the geometry foundation candidate analysis/input model, preserving these authority invariants:

- geometry foundation remains the active heading owner,
- final safety invariant remains the last heading/boost authority,
- legacy subsystems remain telemetry-only while `GEOMETRY_FOUNDATION_CONTROLLER_ENABLED` is true,
- bridge/runtime continue to serialize and apply the final action unchanged.
