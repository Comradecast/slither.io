# Controller Authority Audit

## 1. Current HEAD / branch audited

- Repository: `C:/dev/slither.io`
- Branch: `experiment/mixed-v0.26-control-strategy-boost`
- HEAD audited: `10c3303 bridge: timeout stale playable sessions`
- Preceding relevant commits: `781da09 bridge: timeout stale start-screen suppression`, `62f1e72 controller: add fail-closed raw hazard authority`
- Worktree state before audit edits: clean

## 2. Intended active control chain

When `Config.SURVIVAL_KERNEL_ENABLED` is true, the intended active control chain is:

1. `BotController.update(...)`
2. `BotController._update_survival_kernel(...)`
3. `SurvivalKernel.candidate_headings(...)`
4. `LiveGeometryAnalyzer.analyze(...)` as a geometry helper
5. `SurvivalKernel.decide(...)`
6. `BotAction(target_angle=decision.heading, boost=decision.boost)`
7. bridge serializes `action.target_angle` to `target_x` / `target_y` and `action.boost` to `response["boost"]`
8. extension runtime applies that target vector and boost flag to the game client

Geometry foundation, legacy strategy, steering, SafetyGate fallback, and unified
heading scorer may remain available for tests or telemetry when explicitly
enabled, but must not countermand the survival kernel action.

## 3. Actual active control chain found in code

The actual code matches the intended chain for heading and boost authority.

`BotController.update(...)` returns immediately into `_update_survival_kernel(...)`
when `Config.SURVIVAL_KERNEL_ENABLED` is true, before the geometry foundation
branch and before the legacy `Strategy`, `Steering`, `SafetyGate.filter_action(...)`,
and `UnifiedHeadingScorer` path.

Inside `_update_survival_kernel(...)`, the controller:

- calls `survival_kernel.decide(...)`,
- creates `BotAction(target_angle=decision.heading, boost=decision.boost)`,
- records survival telemetry after the action is already selected,
- assigns `self.snake.target_angle` and `self.snake.boosting` from that action,
- returns that action.

No legacy subsystem is invoked in the survival path.

## 4. Heading authority table

| Layer | Active under survival kernel | Can change final heading | Evidence |
| --- | --- | --- | --- |
| `BotController.update` survival flag branch | Yes | Selects survival path only | Returns `_update_survival_kernel(...)` before geometry and legacy paths |
| `SurvivalKernel.decide` | Yes | Yes, selects final survival heading | Returns `SurvivalDecision.heading` from reachable trajectory candidates |
| `LiveGeometryAnalyzer` | Helper only | No | Produces candidate geometry for the survival kernel |
| `GeometryFoundationController` | No | No | Only reached when survival kernel is disabled |
| `SafetyGate.filter_action` | No | No | Only called in legacy path and `_legacy_controller_comparison(...)` |
| `UnifiedHeadingScorer` | No | No | Used only in legacy/comparison code, not the survival action path |
| `Strategy` / `Steering` | No | No | Active only when survival and geometry are disabled |
| Bridge | Yes, transport only | No | Converts final `action.target_angle` to a target point |
| Extension runtime | Yes, transport only | No | Applies received target vector to `window.xm` / `window.ym` |

## 5. Boost authority table

| Layer | Active under survival kernel | Can change final boost | Evidence |
| --- | --- | --- | --- |
| `SurvivalKernel.decide` | Yes | Yes, but currently always false | Returns `boost=False` |
| Geometry foundation boost invariant | No | No | Only reached when survival kernel is disabled |
| `BotController._update_escape_boost_state` | No in survival path | No | Not called by `_update_survival_kernel(...)` |
| Legacy strategy escape boost | No | No | Not invoked by survival path |
| Bridge/runtime | Yes, transport only | No | Serialize and apply `action.boost` / `data.boost` |

Important current detail: survival boost is disabled. Telemetry records
`survival_boost_requested = false`, `survival_boost_allowed = false`,
`survival_final_boost = false`, and `survival_boost_reason`.

## 6. Legacy subsystem status table

| Subsystem | Status under survival kernel | Notes |
| --- | --- | --- |
| `StrategyMode` decisions | Bypassed | Not called by `_update_survival_kernel(...)` |
| Shadow target / pressure attack / recovery modes | Bypassed | Not active authority |
| `Steering.compute(...)` | Bypassed | Not called by `_update_survival_kernel(...)` |
| `SafetyGate.filter_action(...)` | Bypassed | Not called by `_update_survival_kernel(...)` |
| `UnifiedHeadingScorer` | Bypassed | Does not override survival final heading |
| `GeometryFoundationController` | Fallback/helper only | Only active when `SURVIVAL_KERNEL_ENABLED` is false |
| `LiveGeometryAnalyzer` | Helper | Supplies trajectory geometry to survival kernel |
| Escape boost burst/cooldown | Bypassed | Survival boost is disabled |

## 6.1 Survival Kernel Behavior

`SurvivalKernel` is deliberately cowardly. It generates at least 48 headings in
normal frames, 96 under pressure, and 144 in panic/no-safe expansion. Candidate
anchors include current heading, observed movement heading, previous selected
heading, largest open arc, best radar/open direction, away/tangent headings
around the nearest hazard, and a full-circle sweep.

Every candidate is evaluated through swept trajectory geometry from
`LiveGeometryAnalyzer`, then the kernel applies hard rejection for body/head
collision, boundary danger, severe head-intercept risk, and unreachable
pressure escapes. If every candidate is rejected, it selects least-bad by safe
status, reachability, maximum minimum clearance, open-space score, low
head-intercept risk, low trap risk, and final score.

Raw hazard has direct authority. If raw hazard reports caution, danger,
collision, or uncertainty while the filtered perception model is safe, survival
pressure becomes non-safe and telemetry records
`survival_model_safe_but_raw_danger`.

Food is optional and safe-only. Food contributes only when pressure is safe,
raw hazard is inactive, clearance is comfortably high, and open space remains
healthy. Boost is disabled in this final survival-first pass.

## 7. Invariant/no-safe-candidate behavior

`SurvivalKernel.decide(...)` marks panic mode when every normal candidate has a
rejection reason. In that case it expands to the 144-heading sweep and, if
needed, selects least-bad by explicit survival ordering.

`GeometryFoundationController.decide(...)` still marks `no_safe_candidate` when
every candidate has a rejection reason, but this path is only active when
survival is disabled.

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

No contradiction was found in the active heading authority: SurvivalKernel owns
the active heading under the current config.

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
