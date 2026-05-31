# Prior Art: Public Slither.io Bots

Inspected on 2026-05-31. This document is a design survey only. Do not treat it
as an implementation patch, and do not copy code directly from public bots into
this repository without a separate license review and a deliberate reimplementation
plan.

## 1. Repository Inventory

| Repository | Status visible during inspection | License | Architecture style | Files inspected |
| --- | --- | --- | --- | --- |
| [`j-c-m/Slither.io-bot`](https://github.com/j-c-m/Slither.io-bot) | Archived on GitHub. Classic Tampermonkey userscript lineage. | MIT in `LICENSE.md`. | Single large browser-side priority cascade. Computes collision points and angular collision bins, avoids first, then food/encircle/acceleration decisions. | `bot.user.js`, `README.md`, `LICENSE.md`. |
| [`ErmiyaEskandary/Slither.io-bot`](https://github.com/ErmiyaEskandary/Slither.io-bot) | Older active-lineage fork/source family for `j-c-m`; issue history shows substantial 2016 bot work. | MIT in `LICENSE.md`. | Earlier single-userscript angular collision/food cascade, with docs for game variables and bot logic. | `bot.user.js`, `docs/game-variables.rst`, `docs/bot-logic.rst`, `README.md`, `LICENSE.md`. |
| [`khumarahn/Slither.io-bot`](https://github.com/khumarahn/Slither.io-bot) | Close fork of the Ermiya/j-c-m family. Public issue history describes a simplified circle/tail-follow method. | MIT in `LICENSE.md`. | Same userscript base, modified toward circle/tail-follow survival behavior. | `bot.user.js`, `docs/*`, `README.md`, `LICENSE.md`. |
| [`joetex/SlitherAStar`](https://github.com/joetex/SlitherAStar) | Public A* derivative; README points to the same install path and code is split by subsystem. | MIT in `LICENSE`. | Browser-side behavior tree plus grid occupancy, radar scan, food grouping, line tests, and A* pathing. | `bot.user.js`, `bot.behaviors.js`, `bot.gridsystem.js`, `bot.astar.js`, `btree-complete.js`, `docs/game-variables.csv`, `docs/game-variables.rst`, `README.md`, `LICENSE`. |

## 2. Data Usage Comparison

The older userscript bots run inside the page and read Slither.io globals
directly. They do not normalize a stable bridge schema before decision-making.

| Data family | Prior-art usage | Current repo capture |
| --- | --- | --- |
| Player head position | Direct `window.snake.xx/yy` or `window.slither.xx/yy`. | `inject.js` emits `my_snake.x/y`; `bot_bridge.py` recenters by `map_radius`. |
| Player heading | Direct `ang`, commonly `window.snake.ang` or `window.slither.ang`; older bots also use `ehang` for rendered/effective heading. | `my_snake.angle` from `window.slither.ang`; `wang` preserved as wanted heading. `ehang` is not currently captured. |
| Wanted heading | `wang` appears in variable docs and SlitherAStar samples. | `my_snake.wang`, enemy `wang`, and prey `wang` are captured. |
| Speed | `sp` is used for forward projection and boost/aggressor checks; j-c-m checks fast enemy heads with `sp > 10`; SlitherAStar projects with `window.slither.sp`. | `speed` from `sp` is captured for player, enemies, and preys. `inferred_boosting` is captured for player from speed. |
| Scale/body facts | `sc` is used to compute snake width. SlitherAStar also documents `sct` and `fam`. Some formulas use `fpsls`, `fmlts`, `sct`, `fam` for mass/length estimates. | `sc`, `sct`, and `fam` are captured on player and enemies. `bot_bridge.py` preserves them on `Snake` as `scale`, `body_part_count`, and `fractional_body`. Current behavior mostly still uses radius/mass approximations rather than direct scale-tuned envelopes. |
| Body points | Direct `pts` iteration is central in angular bots. They scan enemy snake points, skip dying points, and create collision circles. | `trail` is captured from `pts` for player and enemies. Python perception turns enemy trails into visible obstacles. |
| Foods | Direct `window.foods` with `xx`, `yy`, `sz`; food angle/distance are computed in page code. | `foods` entries capture `x`, `y`, `value`, and `source_type: "food"`. |
| Preys | SlitherAStar docs identify `preys` as moving food. | `window.preys` are folded into `foods` with `source_type: "prey"`, `is_prey`, `ang`, `wang`, and `speed`. |
| Raw page arrays | Prior art depends on `window.snakes`, `window.foods`, `window.preys`, `window.slither`, `window.snake`, and render globals. | The bridge exposes only `my_snake`, `snakes`, `foods`, `map_radius`, `control`, and optional `session_event`. Python should continue depending on normalized fields, not raw page internals. |

Important local comparison points:

- `sandbox/extension_runtime/inject.js` currently captures `sc`, `sct`, `fam`,
  `sp`, `ang`, `wang`, `pts`, `foods`, and `preys`.
- `sandbox/extension_bridge/bot_bridge.py` normalizes browser payloads into
  `Snake` and `FoodItem` instances, subtracting `map_radius` from coordinates.
- Public bots use raw `ehang`/`wehang` in some places; our bridge does not
  currently capture those fields. If later needed, capture them as telemetry
  first before behavior depends on them.

## 3. Collision and Safety Methods

### Angular Collision Bins

`j-c-m`, `ErmiyaEskandary`, and `khumarahn` all use the same core idea:

- Build `collisionPoints` from enemy heads, enemy body points, and sometimes
  boundary-related points.
- Convert each collision point into an angle relative to the player.
- Quantize that angle into `collisionAngles` using an arc size around
  `Math.PI / 8`.
- Keep the nearest collision point per angular bin.
- Use those bins to reject food acceleration or choose an avoidance turn.

This is lightweight and maps well to our existing candidate-heading telemetry.
It should be reimplemented as a Python angular occupancy feature, not copied.

### Open-Arc Selection

The classic bots infer open directions from missing/less-dangerous collision
angle bins. SlitherAStar makes this more explicit with `radarScan()`, returning
open and collision rays, plus an open percentage used for surround detection.

This maps cleanly to `UnifiedHeadingScorer` as:

- angular occupancy by sampled heading
- open-arc width and center
- nearest blocker per heading
- continuity penalty/bonus relative to current heading

It conflicts with the current strategy cascade only if it becomes another
independent override. It should instead become scorer input.

### Body/Head Collision Envelopes

Prior art uses `sc` to derive snake width:

- classic family: `getSnakeWidth(sc)` returns a scale-derived width and uses
  half width as collision radius.
- SlitherAStar has `getSnakeWidth(sc)` and separate settings for head/body
  multipliers, including `collisionSnakeHeadSizeMultiplier` and
  `collisionSnakePartSizeMultiplier`.

Our bot currently captures `sc`, `sct`, and `fam`, but mostly behaves from
derived mass/radius and obstacle radii. The reusable pattern is scale-aware
collision envelopes, with separate head and body buffers. This should first be
telemetry-only: compare current radius clearance with scale-derived clearance.

### Encircle Detection

The j-c-m bot has `checkEncircle()` in the main decision loop and treats it
alongside collision avoidance. Khumarahn's public issue history describes a
circle/tail-following survival method derived from the same family.

Our current repo already has circle-squeeze and anti-coil concepts. The useful
prior-art pattern is not the exact circle method; it is the idea that encirclement
should be detected as geometry/topology, not only as nearest-body pressure.

### Radar Scans

SlitherAStar's `collisionHelper.radarScan(angleIncrement, scanDist)` casts
radial lines through the collision grid. `bot.behaviors.js` uses
`isAlmostSurrounded` when radar open percentage falls under
`radarSurroundPercent` (0.5 by default).

This is one of the cleanest patterns to port conceptually. It can become a
Python radar feature over our existing obstacles:

- sample N headings
- project a ray or capsule for each heading
- record first collision distance and collision type
- produce `open_arc_count`, `largest_open_arc_deg`, `largest_open_arc_center`,
  `open_ray_fraction`, and `radar_nearest_collision_by_heading`

### Grid Occupancy

SlitherAStar is the main grid-based prior art:

- `collisionGrid.init(width, height, cellSize)`
- `collisionGrid.setup()` recenters the grid around the player each frame
- `addSnakes()` and `addFood()` populate the grid
- thick-line drawing marks snake bodies into cells
- `lineTest()` checks straight-line reachability
- `foodGroups` aggregate food clusters

This conflicts with a purely angular SafetyGate only if introduced as a separate
planner that fights heading scoring. It maps best as geometry features feeding
the scorer and as a later planner mode for long-horizon escape/food routing.

### A* Pathing

`joetex/SlitherAStar` embeds `javascript-astar` and calls
`collisionGrid.generatePath()` from behavior actions. It has weighted cells:
food can have attractive weight, empty cells have a default weight, and snake
cells can be near-impossible with `astarSnakeMaxWeight`.

A* is useful for medium-horizon route quality, but it is too heavy to drop into
the current controller as another final authority. A safe port would be:

1. telemetry-only grid path feasibility
2. scorer feature: path length to best open cell / food cluster
3. later replacement of some legacy food and escape cascades

### Boost Safety Logic

Classic bots use boost opportunistically:

- j-c-m/Ermiya set acceleration to avoid fast enemy heads or accelerate toward
  large food when the food angle bin is not blocked.
- SlitherAStar has behavior tree conditions/actions for sprinting to food and
  escaping surround, but the safety is grid/radar based.

Do not import this directly. Our current boost behavior is guarded by Strategy
request, Controller escape-boost logic, and SafetyGate boost checks. The prior
art suggests better boost telemetry, not a boost-policy patch.

## 4. Strategy Architecture Comparison

| Architecture | Prior art | Current repo mapping | Conflict risk |
| --- | --- | --- | --- |
| Priority cascade | j-c-m/Ermiya/khumarahn: collision first, encircle, food, acceleration. | Similar to current `Strategy.decide()` plus `SafetyGate`. | High if more special cases are added; can produce delayed yield/override interactions. |
| Angular scorer | Implicit in collision bins and food-angle checks. | Maps well to `UnifiedHeadingScorer`; can become explicit per-heading features. | Low if integrated as scorer inputs. |
| Behavior tree | SlitherAStar uses `BehaviorTree.Sequence`, conditions, and tasks in `bot.behaviors.js`. | Similar conceptual role to `StrategyMode`, but less numeric. | Medium; a behavior tree would duplicate Strategy unless Strategy is refactored around it. |
| Grid planner | SlitherAStar grid/radar/A*. | Maps to a future geometry/perception layer feeding scorer and telemetry. | Medium-high if it directly commands headings before scorer arbitration. |
| Open-space radar | SlitherAStar's radar scan. | Maps cleanly to SafetyGate/UnifiedHeadingScorer diagnostics. | Low as telemetry/scorer input. |

The cleanest alignment is geometry-first, scorer-owned heading authority:

1. Perception builds normalized entities.
2. Geometry layer computes angular bins, radar rays, clearance envelopes, and
   optional grid/path features.
3. UnifiedHeadingScorer scores candidate headings from all geometry features.
4. Strategy contributes intent/utility weights, not hard final headings.
5. SafetyGate becomes a final invariant checker and telemetry recorder.

## 5. Reusable Design Patterns

Worth porting conceptually:

- Angular collision bins with nearest obstacle per arc.
- Largest-open-arc extraction from occupied heading bins.
- Scale-aware head/body envelope using captured `sc`.
- Radar scan returning first collision distance per heading.
- Open percentage / surround pressure from radar.
- Grid occupancy as a local planning substrate.
- Straight-line `lineTest()` to food/escape targets.
- A* path feasibility and path length as telemetry before behavior.
- Food clustering by grid cells, but only after current food scoring telemetry
  can compare old vs new utility.
- Separate head and body multipliers for collision envelopes.

Do not copy code directly. MIT licenses are permissive, but our architecture is
Python/controller based, and direct JavaScript transplantation would preserve
the public bots' raw-global assumptions. Reimplement algorithms from first
principles against our `PerceptionState`, `Snake`, `FoodItem`, and telemetry
schema.

## 6. Refactor Recommendation

Recommended direction: scorer-first, geometry-first controller.

Proposed long-term shape:

1. `Perception` keeps producing normalized world state from the bridge.
2. New geometry module computes:
   - body/head clearance envelopes
   - angular occupancy bins
   - radar ray distances
   - largest open arc
   - surround/open percentage
   - optional grid occupancy and path features
3. `Strategy` becomes an intent provider:
   - preferred target
   - behavior context
   - utility biases such as food, recovery, shadow, pressure attack
4. `UnifiedHeadingScorer` owns normal heading choice, not just emergency
   overrides.
5. `SafetyGate` demotes to invariant enforcement and diagnostics:
   - never allow immediate collision
   - deny unsafe boost
   - record fallback quality

Old code to demote later, after telemetry proves replacement quality:

- scattered hard-coded heading choice branches inside `Strategy.decide()`
- duplicated collision/open-space scoring between `Strategy`, `SafetyGate`, and
  `UnifiedHeadingScorer`
- special-case controller overrides that can be expressed as scorer features
- food-only target selection that does not know route feasibility
- shadow/recovery mode heading selection that ignores radar/grid openness

Telemetry required before replacing legacy controller flow:

- angular bin occupancy for each candidate heading
- largest open arc width/center and current-heading relation
- first collision distance per radar heading
- scale-derived body/head clearance alongside current clearance
- grid line-of-sight result to selected food/recovery target
- optional A* path length and reachability to selected target
- old Strategy requested heading score vs scorer-selected heading score
- SafetyGate requested/final/fallback quality, already present
- death-window compact fields around mode, gate reason, collision chains, and
  scorer override state, already mostly present
- boost-request context and boost-denial reason before any boost behavior change

## 7. No Behavior Changes Yet

This file is documentation only. The next strategy patch should be gated by a
telemetry diff that proves which geometry signal catches live deaths earlier
than the existing Strategy/SafetyGate/UnifiedHeadingScorer stack.

