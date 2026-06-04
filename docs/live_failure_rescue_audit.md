# Live Failure Rescue Audit

- Branch: `experiment/mixed-v0.26-control-strategy-boost`
- HEAD: `781da09 bridge: timeout stale start-screen suppression`
- Recordings analyzed: 50

## Prompt 3 Stale Playable Session Findings

Inspected `20260604T015403Z_bot_control_recording.jsonl`,
`20260604T013054Z_bot_control_recording.jsonl`, and
`20260604T005403Z_bot_control_recording.jsonl`.

`20260604T015403Z_bot_control_recording.jsonl` showed the new failure class:
frames 1-17 carried a start-screen plus playable-snake contradiction that the
bounded start-screen suppression correctly tolerated. From frame 18 through
198, the contradiction cleared and the browser continued to report normal
playable state: `browser_session_event_type = null`,
`browser_start_screen_visible = false`, `browser_playing = true`,
`browser_my_snake_present = true`, `browser_game_dead_mtm_active = false`,
`browser_game_connected = true`, socket `readyState = 1`, same snake id, and
the same extension connection id. Position continued changing across 197
steps, so frozen position alone would not have caught it. Mass stayed flat at
30, `slither_dead_amt` stayed 0, `slither_alive_amt` saturated to 1, and frame
timestamps/records continued normally. Only after reload did the extension
reconnect and emit a real start-screen terminal frame with `playing = false`,
missing snake, disconnected game state, and stop reason `start_screen`.

`20260604T013054Z_bot_control_recording.jsonl` was a long normal playable run
until reload/start-screen finalization: positions changed, mass changed from 45
to 120, `alive_amt` stayed 1, `dead_amt` stayed 0, connection stayed open, and
the extension only reconnected on the terminal reload frame. This is important
negative evidence: a null session event during normal play is not suspicious by
itself.

`20260604T005403Z_bot_control_recording.jsonl` reached a native death event.
It also began with a short start-screen/playable contradiction and had a long
flat-mass period before death, then finalized on `death_event` with
`dead_mtm_active = true` and positive `slither_dead_amt`. This is the false-stop
guardrail: start-screen suppression history plus unchanged mass must not stop a
recording unless additional lifecycle evidence persists.

Prompt 3 adds browser runtime lifecycle scalars for game time/update time,
socket state, connection state, UI play/last-score visibility, slither object
identity, position/render position, mass, alive/dead amounts, heading/speed, and
render heading. The bridge adds a stale playable watchdog that can finalize with
`stale_playable_session_timeout` after at least 60 suspicious watchdog frames
and 3.0 seconds. The watchdog requires playable-looking frames plus lifecycle
inconsistency; low motion, unchanged mass, safe pressure, sparse food, or quiet
geometry do not stop recordings by themselves. Native death, `dead_mtm_active`,
real start screen with missing/non-playable snake, extension disconnect, and
bridge shutdown still finalize first. Manual recording behavior is unchanged.

## Recording Table

| Recording | Frames | Active | Duration | Mass start/end/peak | Stop | Event | Failure class |
|---|---:|---:|---:|---|---|---|---|
| `20260604T005403Z_bot_control_recording.jsonl` | 610 | 609 | 66.40 | 30.00/45.00/45.00 | death_event | death | controller_bad_selection |
| `20260603T215030Z_bot_control_recording.jsonl` | 534 | 533 | 51.23 | 30.00/60.00/60.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T201646Z_bot_control_recording.jsonl` | 1037 | 1036 | 38.09 | 30.00/30.00/30.00 | death_event | death | model_safe_death |
| `20260603T011550Z_bot_control_recording.jsonl` | 1100 | 1099 | 59.79 | 30.00/45.00/45.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording_9.jsonl` | 622 | 621 | 53.70 | 30.00/75.00/75.00 | death_event | death | controller_bad_selection |
| `20260602T233201Z_bot_control_recording_9.jsonl` | 549 | 548 | 55.01 | 30.00/45.00/45.00 | death_event | death | controller_bad_selection |
| `20260602T171308Z_bot_control_recording.jsonl` | 1472 | 1472 | 130.04 | 30.00/105.00/105.00 | - | - | unknown |
| `20260603T202531Z_bot_control_recording.jsonl` | 264 | 264 | 8.79 | 30.00/45.00/45.00 | - | - | unknown |
| `20260603T010521Z_bot_control_recording_9.jsonl` | 1997 | 1996 | 61.06 | 30.00/75.00/75.00 | death_event | death | model_safe_death |
| `20260603T010521Z_bot_control_recording_8.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T010521Z_bot_control_recording_7.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T010521Z_bot_control_recording_6.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T010521Z_bot_control_recording_5.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T010521Z_bot_control_recording_4.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T010521Z_bot_control_recording_3.jsonl` | 2 | 1 | 0.01 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T010521Z_bot_control_recording_2.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T010521Z_bot_control_recording.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording_8.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording_7.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording_6.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording_5.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording_4.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording_3.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording_2.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002336Z_bot_control_recording.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002249Z_bot_control_recording_3.jsonl` | 316 | 315 | 26.33 | 30.00/60.00/60.00 | death_event | death | controller_bad_selection |
| `20260603T002249Z_bot_control_recording_2.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002249Z_bot_control_recording.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002248Z_bot_control_recording_6.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002248Z_bot_control_recording_5.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002248Z_bot_control_recording_4.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002248Z_bot_control_recording_3.jsonl` | 2 | 1 | 0.01 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002248Z_bot_control_recording_2.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260603T002248Z_bot_control_recording.jsonl` | 2 | 1 | 0.01 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T233201Z_bot_control_recording_8.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T233201Z_bot_control_recording_7.jsonl` | 2 | 1 | 0.01 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T233201Z_bot_control_recording_6.jsonl` | 2 | 1 | 0.01 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T233201Z_bot_control_recording_5.jsonl` | 2 | 1 | 0.01 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T233201Z_bot_control_recording_4.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T233201Z_bot_control_recording_3.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T233201Z_bot_control_recording_2.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T233201Z_bot_control_recording.jsonl` | 2 | 1 | 0.00 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260602T231706Z_bot_control_recording.jsonl` | 14789 | 14788 | 710.28 | 30.00/225.00/360.00 | - | death | controller_bad_selection |
| `20260602T010316Z_bot_control_recording.jsonl` | 345 | 344 | 14.97 | 30.00/30.00/30.00 | - | - | unknown |
| `20260601T222406Z_bot_control_recording.jsonl` | 1137 | 1136 | 59.90 | 30.00/60.00/60.00 | - | - | unknown |
| `20260601T214908Z_bot_control_recording.jsonl` | 51 | 51 | 1.50 | 30.00/30.00/30.00 | - | - | unknown |
| `20260601T213101Z_bot_control_recording.jsonl` | 298 | 297 | 8.40 | 30.00/30.00/30.00 | - | - | controller_bad_selection |
| `20260601T212905Z_bot_control_recording.jsonl` | 2624 | 2623 | 116.09 | 30.00/120.00/120.00 | - | - | controller_bad_selection |
| `20260601T192734Z_bot_control_recording.jsonl` | 456 | 455 | 87.28 | 30.00/75.00/75.00 | - | - | controller_bad_selection |
| `20260601T155458Z_bot_control_recording.jsonl` | 3580 | 3579 | 369.05 | 30.00/210.00/210.00 | - | - | controller_bad_selection |

## Top Failure Classes

- `start_screen_session_end`: 34 recordings. Examples: 20260603T215030Z_bot_control_recording.jsonl, 20260603T011550Z_bot_control_recording.jsonl, 20260603T010521Z_bot_control_recording_8.jsonl
- `controller_bad_selection`: 9 recordings. Examples: 20260604T005403Z_bot_control_recording.jsonl, 20260603T002336Z_bot_control_recording_9.jsonl, 20260602T233201Z_bot_control_recording_9.jsonl
- `unknown`: 5 recordings. Examples: 20260602T171308Z_bot_control_recording.jsonl, 20260603T202531Z_bot_control_recording.jsonl, 20260602T010316Z_bot_control_recording.jsonl
- `model_safe_death`: 2 recordings. Examples: 20260603T201646Z_bot_control_recording.jsonl, 20260603T010521Z_bot_control_recording_9.jsonl

## Evidence By Dominant Class

### start_screen_session_end

- `20260603T215030Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `9`, visible snakes `9`, selected bucket `flat`, effective total `123.90`, min perceived body `-`.
- `20260603T011550Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `4`, visible snakes `4`, selected bucket `flat`, effective total `588.17`, min perceived body `-`.
- `20260603T010521Z_bot_control_recording_8.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `1`, visible snakes `1`, selected bucket `improving`, effective total `928.67`, min perceived body `-`.
- `20260603T010521Z_bot_control_recording_7.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `1`, visible snakes `1`, selected bucket `improving`, effective total `925.27`, min perceived body `-`.

### controller_bad_selection

- `20260604T005403Z_bot_control_recording.jsonl`: pressure `collision`, raw hazard `None`, active threats `1`, raw snakes `7`, visible snakes `7`, selected bucket `worsening`, effective total `-50.26`, min perceived body `5.30`.
- `20260603T002336Z_bot_control_recording_9.jsonl`: pressure `collision`, raw hazard `None`, active threats `2`, raw snakes `9`, visible snakes `9`, selected bucket `worsening`, effective total `-52.27`, min perceived body `-`.
- `20260602T233201Z_bot_control_recording_9.jsonl`: pressure `collision`, raw hazard `None`, active threats `1`, raw snakes `4`, visible snakes `4`, selected bucket `worsening`, effective total `-30.72`, min perceived body `-`.
- `20260603T002249Z_bot_control_recording_3.jsonl`: pressure `collision`, raw hazard `None`, active threats `1`, raw snakes `7`, visible snakes `7`, selected bucket `worsening`, effective total `-45.65`, min perceived body `-`.

### unknown

- `20260602T171308Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `None`, active threats `1`, raw snakes `9`, visible snakes `9`, selected bucket `flat`, effective total `86.59`, min perceived body `-`.
- `20260603T202531Z_bot_control_recording.jsonl`: pressure `None`, raw hazard `None`, active threats `None`, raw snakes `3`, visible snakes `None`, selected bucket `None`, effective total `-`, min perceived body `-`.
- `20260602T010316Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `5`, visible snakes `4`, selected bucket `worsening`, effective total `571.90`, min perceived body `-`.
- `20260601T222406Z_bot_control_recording.jsonl`: pressure `danger`, raw hazard `None`, active threats `1`, raw snakes `3`, visible snakes `3`, selected bucket `None`, effective total `5.81`, min perceived body `-`.

## Controller Behavior Metrics

- `20260604T005403Z_bot_control_recording.jsonl`: pressure [safe:564, collision:26, danger:10, caution:9], bucket [improving:386, worsening:145, flat:58, strong_escape:20], source [normal:562, movement_heading_offset:42, open_arc:3, full_circle_expanded:1, previous_heading_offset:1], pre-caution 49, expanded 89, open-arc used 3, rel selected 0, effective total min/final -75.24/-50.26.
- `20260603T215030Z_bot_control_recording.jsonl`: pressure [safe:533], bucket [improving:272, worsening:125, strong_escape:70, flat:66], source [normal:469, movement_heading_offset:63, open_arc:1], pre-caution 64, expanded 64, open-arc used 0, rel selected 0, effective total min/final 123.90/123.90.
- `20260603T201646Z_bot_control_recording.jsonl`: pressure [safe:1036], bucket [strong_escape:422, improving:392, worsening:177, flat:45], source [normal:1036], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 590.32/1545.21.
- `20260603T011550Z_bot_control_recording.jsonl`: pressure [safe:1099], bucket [strong_escape:347, worsening:337, improving:217, flat:198], source [-], pre-caution 69, expanded 69, open-arc used 0, rel selected 0, effective total min/final 112.42/588.17.
- `20260603T002336Z_bot_control_recording_9.jsonl`: pressure [safe:597, collision:11, caution:8, danger:5], bucket [worsening:234, improving:208, flat:153, strong_escape:26], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final -52.27/-52.27.
- `20260602T233201Z_bot_control_recording_9.jsonl`: pressure [safe:527, danger:9, collision:8, caution:4], bucket [improving:271, worsening:163, flat:82, strong_escape:32], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final -30.72/-30.72.
- `20260602T171308Z_bot_control_recording.jsonl`: pressure [safe:1372, caution:63, danger:19, collision:18], bucket [worsening:550, improving:384, strong_escape:348, flat:190], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final -15.86/86.59.
- `20260603T202531Z_bot_control_recording.jsonl`: pressure [safe:249], bucket [flat:79, improving:76, worsening:57, strong_escape:37], source [normal:249], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 617.30/1042.75.
- `20260603T010521Z_bot_control_recording_9.jsonl`: pressure [safe:1996], bucket [strong_escape:1384, improving:372, worsening:197, flat:43], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 580.30/2078.21.
- `20260603T010521Z_bot_control_recording_8.jsonl`: pressure [safe:1], bucket [improving:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 928.67/928.67.
- `20260603T010521Z_bot_control_recording_7.jsonl`: pressure [safe:1], bucket [improving:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 925.27/925.27.
- `20260603T010521Z_bot_control_recording_6.jsonl`: pressure [safe:1], bucket [improving:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 923.83/923.83.
- `20260603T010521Z_bot_control_recording_5.jsonl`: pressure [safe:1], bucket [flat:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 925.59/925.59.
- `20260603T010521Z_bot_control_recording_4.jsonl`: pressure [safe:1], bucket [flat:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 930.08/930.08.
- `20260603T010521Z_bot_control_recording_3.jsonl`: pressure [safe:1], bucket [worsening:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 937.73/937.73.
- `20260603T010521Z_bot_control_recording_2.jsonl`: pressure [safe:1], bucket [worsening:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 947.21/947.21.
- `20260603T010521Z_bot_control_recording.jsonl`: pressure [safe:1], bucket [worsening:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 956.06/956.06.
- `20260603T002336Z_bot_control_recording_8.jsonl`: pressure [safe:1], bucket [strong_escape:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 704.67/704.67.
- `20260603T002336Z_bot_control_recording_7.jsonl`: pressure [safe:1], bucket [strong_escape:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 692.09/692.09.
- `20260603T002336Z_bot_control_recording_6.jsonl`: pressure [safe:1], bucket [strong_escape:1], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 683.50/683.50.

## World Model Metrics

- `20260604T005403Z_bot_control_recording.jsonl`: raw snakes avg/final 6.55/7.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 6.45/7.00, active threats avg/final 0.22/1.00, nearest perceived body min/final 5.30/30.70, perception-present-threat-zero frames 478.
- `20260603T215030Z_bot_control_recording.jsonl`: raw snakes avg/final 6.58/9.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 6.46/9.00, active threats avg/final 0.04/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 514.
- `20260603T201646Z_bot_control_recording.jsonl`: raw snakes avg/final 1.70/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.70/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 693.
- `20260603T011550Z_bot_control_recording.jsonl`: raw snakes avg/final 2.12/4.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 2.09/4.00, active threats avg/final 0.06/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1036.
- `20260603T002336Z_bot_control_recording_9.jsonl`: raw snakes avg/final 8.94/9.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 8.92/9.00, active threats avg/final 0.13/2.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 573.
- `20260602T233201Z_bot_control_recording_9.jsonl`: raw snakes avg/final 4.11/4.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 4.09/4.00, active threats avg/final 0.39/1.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 347.
- `20260602T171308Z_bot_control_recording.jsonl`: raw snakes avg/final 6.20/9.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 5.95/9.00, active threats avg/final 0.10/1.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1323.
- `20260603T202531Z_bot_control_recording.jsonl`: raw snakes avg/final 1.88/3.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.81/3.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 218.
- `20260603T010521Z_bot_control_recording_9.jsonl`: raw snakes avg/final 0.83/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 0.83/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1294.
- `20260603T010521Z_bot_control_recording_8.jsonl`: raw snakes avg/final 1.00/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.00/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T010521Z_bot_control_recording_7.jsonl`: raw snakes avg/final 1.00/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.00/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T010521Z_bot_control_recording_6.jsonl`: raw snakes avg/final 1.00/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.00/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T010521Z_bot_control_recording_5.jsonl`: raw snakes avg/final 1.00/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.00/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T010521Z_bot_control_recording_4.jsonl`: raw snakes avg/final 1.00/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.00/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T010521Z_bot_control_recording_3.jsonl`: raw snakes avg/final 1.00/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.00/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T010521Z_bot_control_recording_2.jsonl`: raw snakes avg/final 1.00/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.00/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T010521Z_bot_control_recording.jsonl`: raw snakes avg/final 1.00/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.00/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T002336Z_bot_control_recording_8.jsonl`: raw snakes avg/final 3.00/3.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 3.00/3.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T002336Z_bot_control_recording_7.jsonl`: raw snakes avg/final 3.00/3.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 3.00/3.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.
- `20260603T002336Z_bot_control_recording_6.jsonl`: raw snakes avg/final 3.00/3.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 3.00/3.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1.

## Render And Turn Diagnostics

- `20260604T005403Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.09/3.43/1.28; enemy render offset avg/max/final 3.94/11.04/3.52; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T215030Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.17/7.74/0.82; enemy render offset avg/max/final 4.59/24.71/4.34; turn product avg/min/final 1.00/0.99/0.99; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T201646Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.40/32.42/17.00; enemy render offset avg/max/final 1.72/7.65/1.19; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T011550Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.18/6.03/3.54; enemy render offset avg/max/final 1.98/13.22/0.62; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T002336Z_bot_control_recording_9.jsonl`: self render offset avg/max/final 1.18/5.86/0.78; enemy render offset avg/max/final 3.98/13.13/4.62; turn product avg/min/final 1.00/0.99/0.99; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260602T233201Z_bot_control_recording_9.jsonl`: self render offset avg/max/final -/-/-; enemy render offset avg/max/final -/-/-; turn product avg/min/final -/-/-; sp/fsp avg/max/final -/-/-.
- `20260602T171308Z_bot_control_recording.jsonl`: self render offset avg/max/final -/-/-; enemy render offset avg/max/final -/-/-; turn product avg/min/final -/-/-; sp/fsp avg/max/final -/-/-.
- `20260603T202531Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.11/3.88/1.33; enemy render offset avg/max/final 2.22/6.60/4.23; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/1.01/1.01.
- `20260603T010521Z_bot_control_recording_9.jsonl`: self render offset avg/max/final 1.16/6.66/1.00; enemy render offset avg/max/final 1.34/6.42/1.35; turn product avg/min/final 1.00/0.99/0.99; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T010521Z_bot_control_recording_8.jsonl`: self render offset avg/max/final 1.62/1.62/1.62; enemy render offset avg/max/final 0.53/0.53/0.53; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T010521Z_bot_control_recording_7.jsonl`: self render offset avg/max/final 2.24/2.24/2.24; enemy render offset avg/max/final 0.72/0.72/0.72; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T010521Z_bot_control_recording_6.jsonl`: self render offset avg/max/final 3.02/3.02/3.02; enemy render offset avg/max/final 0.89/0.89/0.89; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T010521Z_bot_control_recording_5.jsonl`: self render offset avg/max/final 3.41/3.41/3.41; enemy render offset avg/max/final 0.88/0.88/0.88; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T010521Z_bot_control_recording_4.jsonl`: self render offset avg/max/final 0.00/0.00/0.00; enemy render offset avg/max/final 0.37/0.37/0.37; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T010521Z_bot_control_recording_3.jsonl`: self render offset avg/max/final 0.00/0.00/0.00; enemy render offset avg/max/final 0.56/0.56/0.56; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T010521Z_bot_control_recording_2.jsonl`: self render offset avg/max/final 0.00/0.00/0.00; enemy render offset avg/max/final 0.69/0.69/0.69; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T010521Z_bot_control_recording.jsonl`: self render offset avg/max/final 0.00/0.00/0.00; enemy render offset avg/max/final 0.74/0.74/0.74; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T002336Z_bot_control_recording_8.jsonl`: self render offset avg/max/final 2.05/2.05/2.05; enemy render offset avg/max/final 5.94/5.94/5.94; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T002336Z_bot_control_recording_7.jsonl`: self render offset avg/max/final 3.24/3.24/3.24; enemy render offset avg/max/final 8.36/8.36/8.36; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T002336Z_bot_control_recording_6.jsonl`: self render offset avg/max/final 4.15/4.15/4.15; enemy render offset avg/max/final 10.72/10.72/10.72; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.

## Layer Verdict

| Layer | Verdict | Evidence |
|---|---|---|
| runtime extraction | unknown | raw-missing deaths: 0; newest diagnostics present only in latest runs. |
| bridge normalization | pass | raw-present/perception-empty deaths: 0. |
| perception filtering | unknown | perceived body/head distances absent only when raw-visible gaps dominate. |
| threat activation | unknown | perception-present-threat-zero deaths: 0. |
| raw hazard authority | fail | model-safe deaths: 2; raw-present/perception-empty: 0; raw-missing: 0. |
| candidate generation | fail | controller-bad deaths: 9. |
| scoring/selection | fail | deaths under danger/collision or active threats with flat/worsening choices. |
| action serialization | unknown | Recordings do not directly prove browser command application failure. |
| recording lifecycle | pass | Death/start-screen/session-end events are represented and stop reasons are preserved. |
| legacy contradiction | pass | Compact records show geometry foundation authority; legacy remains telemetry-only. |

## Recommended Fix Chosen

Install fail-closed raw hazard authority: use raw browser enemy head/body clearances as stricter effective clearances when the filtered world model says safe, expose `geometry_foundation_model_safe_but_raw_danger`, and damp food intent instead of boosting when raw visibility is missing or raw danger is present.

## Rejected For This Patch

- Blind emergency boost: no evidence that boost policy is the root layer.
- Re-enabling legacy authority: current recordings are geometry-foundation controlled.
- Recording lifecycle changes: death/session records are already captured.
- Panic coil or titan behavior: not supported by the failure-class evidence.
