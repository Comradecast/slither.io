# Live Failure Rescue Audit

- Branch: `experiment/mixed-v0.26-control-strategy-boost`
- HEAD: `ab247bd controller: cut over to survival-first kernel`
- Recordings analyzed: 22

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
| `20260605T152637Z_bot_control_recording.jsonl` | 3312 | 3311 | 102.07 | 30.00/150.00/150.00 | death_event | death | survival_raw_missing_death |
| `20260604T015403Z_bot_control_recording.jsonl` | 199 | 198 | 23.08 | 30.00/30.00/30.00 | start_screen | start_screen | start_screen_session_end |
| `20260604T013054Z_bot_control_recording.jsonl` | 1696 | 1695 | 146.94 | 45.00/120.00/120.00 | start_screen | start_screen | start_screen_session_end |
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

## Top Failure Classes

- `start_screen_session_end`: 14 recordings. Examples: 20260603T215030Z_bot_control_recording.jsonl, 20260603T011550Z_bot_control_recording.jsonl, 20260604T015403Z_bot_control_recording.jsonl
- `controller_bad_selection`: 3 recordings. Examples: 20260604T005403Z_bot_control_recording.jsonl, 20260603T002336Z_bot_control_recording_9.jsonl, 20260602T233201Z_bot_control_recording_9.jsonl
- `model_safe_death`: 2 recordings. Examples: 20260603T201646Z_bot_control_recording.jsonl, 20260603T010521Z_bot_control_recording_9.jsonl
- `unknown`: 2 recordings. Examples: 20260602T171308Z_bot_control_recording.jsonl, 20260603T202531Z_bot_control_recording.jsonl
- `survival_raw_missing_death`: 1 recordings. Examples: 20260605T152637Z_bot_control_recording.jsonl

## Evidence By Dominant Class

### start_screen_session_end

- `20260603T215030Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `9`, visible snakes `9`, selected `flat`, effective total `123.90`, min perceived body `-`.
- `20260603T011550Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `4`, visible snakes `4`, selected `flat`, effective total `588.17`, min perceived body `-`.
- `20260604T015403Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `safe`, active threats `0`, raw snakes `9`, visible snakes `9`, selected `flat`, effective total `255.83`, min perceived body `364.07`.
- `20260604T013054Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `safe`, active threats `0`, raw snakes `3`, visible snakes `3`, selected `worsening`, effective total `257.80`, min perceived body `3.48`.

### controller_bad_selection

- `20260604T005403Z_bot_control_recording.jsonl`: pressure `collision`, raw hazard `None`, active threats `1`, raw snakes `7`, visible snakes `7`, selected `worsening`, effective total `-50.26`, min perceived body `5.30`.
- `20260603T002336Z_bot_control_recording_9.jsonl`: pressure `collision`, raw hazard `None`, active threats `2`, raw snakes `9`, visible snakes `9`, selected `worsening`, effective total `-52.27`, min perceived body `-`.
- `20260602T233201Z_bot_control_recording_9.jsonl`: pressure `collision`, raw hazard `None`, active threats `1`, raw snakes `4`, visible snakes `4`, selected `worsening`, effective total `-30.72`, min perceived body `-`.

### model_safe_death

- `20260603T201646Z_bot_control_recording.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `1`, visible snakes `1`, selected `strong_escape`, effective total `1545.21`, min perceived body `-`.
- `20260603T010521Z_bot_control_recording_9.jsonl`: pressure `safe`, raw hazard `None`, active threats `0`, raw snakes `1`, visible snakes `1`, selected `strong_escape`, effective total `2078.21`, min perceived body `-`.

## Controller Behavior Metrics

- `20260604T005403Z_bot_control_recording.jsonl`: pressure [safe:564, collision:26, danger:10, caution:9], bucket [improving:386, worsening:145, flat:58, strong_escape:20], source [normal:562, movement_heading_offset:42, open_arc:3, full_circle_expanded:1, previous_heading_offset:1], pre-caution 49, expanded 89, open-arc used 3, rel selected 0, effective total min/final -75.24/-50.26.
- `20260603T215030Z_bot_control_recording.jsonl`: pressure [safe:533], bucket [improving:272, worsening:125, strong_escape:70, flat:66], source [normal:469, movement_heading_offset:63, open_arc:1], pre-caution 64, expanded 64, open-arc used 0, rel selected 0, effective total min/final 123.90/123.90.
- `20260603T201646Z_bot_control_recording.jsonl`: pressure [safe:1036], bucket [strong_escape:422, improving:392, worsening:177, flat:45], source [normal:1036], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final 590.32/1545.21.
- `20260603T011550Z_bot_control_recording.jsonl`: pressure [safe:1099], bucket [strong_escape:347, worsening:337, improving:217, flat:198], source [-], pre-caution 69, expanded 69, open-arc used 0, rel selected 0, effective total min/final 112.42/588.17.
- `20260603T002336Z_bot_control_recording_9.jsonl`: pressure [safe:597, collision:11, caution:8, danger:5], bucket [worsening:234, improving:208, flat:153, strong_escape:26], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final -52.27/-52.27.
- `20260602T233201Z_bot_control_recording_9.jsonl`: pressure [safe:527, danger:9, collision:8, caution:4], bucket [improving:271, worsening:163, flat:82, strong_escape:32], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final -30.72/-30.72.
- `20260602T171308Z_bot_control_recording.jsonl`: pressure [safe:1372, caution:63, danger:19, collision:18], bucket [worsening:550, improving:384, strong_escape:348, flat:190], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final -15.86/86.59.
- `20260605T152637Z_bot_control_recording.jsonl`: pressure [-], bucket [-], source [-], pre-caution 0, expanded 0, open-arc used 0, rel selected 0, effective total min/final -/-.
- `20260604T015403Z_bot_control_recording.jsonl`: pressure [safe:198], bucket [worsening:95, improving:73, strong_escape:25, flat:5], source [normal:177, movement_heading_offset:21], pre-caution 25, expanded 25, open-arc used 0, rel selected 0, effective total min/final 255.83/255.83.
- `20260604T013054Z_bot_control_recording.jsonl`: pressure [safe:1618, collision:43, caution:17, danger:17], bucket [worsening:567, improving:539, flat:313, strong_escape:276], source [normal:1511, movement_heading_offset:110, open_arc:74], pre-caution 240, expanded 282, open-arc used 0, rel selected 0, effective total min/final -104.88/257.80.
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

## World Model Metrics

- `20260604T005403Z_bot_control_recording.jsonl`: raw snakes avg/final 6.55/7.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 6.45/7.00, active threats avg/final 0.22/1.00, nearest perceived body min/final 5.30/30.70, perception-present-threat-zero frames 478.
- `20260603T215030Z_bot_control_recording.jsonl`: raw snakes avg/final 6.58/9.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 6.46/9.00, active threats avg/final 0.04/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 514.
- `20260603T201646Z_bot_control_recording.jsonl`: raw snakes avg/final 1.70/1.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.70/1.00, active threats avg/final 0.00/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 693.
- `20260603T011550Z_bot_control_recording.jsonl`: raw snakes avg/final 2.12/4.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 2.09/4.00, active threats avg/final 0.06/0.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1036.
- `20260603T002336Z_bot_control_recording_9.jsonl`: raw snakes avg/final 8.94/9.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 8.92/9.00, active threats avg/final 0.13/2.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 573.
- `20260602T233201Z_bot_control_recording_9.jsonl`: raw snakes avg/final 4.11/4.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 4.09/4.00, active threats avg/final 0.39/1.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 347.
- `20260602T171308Z_bot_control_recording.jsonl`: raw snakes avg/final 6.20/9.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 5.95/9.00, active threats avg/final 0.10/1.00, nearest perceived body min/final -/-, perception-present-threat-zero frames 1323.
- `20260605T152637Z_bot_control_recording.jsonl`: raw snakes avg/final 1.34/0.00, raw hazard pressure [-], raw active/override/danger frames 0/0/0, raw effective min/final -/-, visible avg/final 1.34/0.00, active threats avg/final 0.00/0.00, nearest perceived body min/final 810.46/1551.53, perception-present-threat-zero frames 2464.
- `20260604T015403Z_bot_control_recording.jsonl`: raw snakes avg/final 7.07/9.00, raw hazard pressure [safe:198], raw active/override/danger frames 0/0/0, raw effective min/final 255.83/255.83, visible avg/final 7.07/9.00, active threats avg/final 0.00/0.00, nearest perceived body min/final 364.07/364.07, perception-present-threat-zero frames 198.
- `20260604T013054Z_bot_control_recording.jsonl`: raw snakes avg/final 4.64/3.00, raw hazard pressure [safe:1618, collision:43, caution:17, danger:17], raw active/override/danger frames 77/16/0, raw effective min/final -104.88/257.80, visible avg/final 4.58/3.00, active threats avg/final 0.06/0.00, nearest perceived body min/final 3.48/366.40, perception-present-threat-zero frames 1594.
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

## Survival Kernel Metrics

- `20260605T152637Z_bot_control_recording.jsonl`: survival pressure [safe:3311], raw hazard [safe:3311], raw active/model-safe-raw-danger frames 0/0, candidates safe/reachable final 50.00/33.00, selected reachable frames 3311, selected clearance min/final 701.32/19248.82.

## Render And Turn Diagnostics

- `20260604T005403Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.09/3.43/1.28; enemy render offset avg/max/final 3.94/11.04/3.52; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T215030Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.17/7.74/0.82; enemy render offset avg/max/final 4.59/24.71/4.34; turn product avg/min/final 1.00/0.99/0.99; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T201646Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.40/32.42/17.00; enemy render offset avg/max/final 1.72/7.65/1.19; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T011550Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.18/6.03/3.54; enemy render offset avg/max/final 1.98/13.22/0.62; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260603T002336Z_bot_control_recording_9.jsonl`: self render offset avg/max/final 1.18/5.86/0.78; enemy render offset avg/max/final 3.98/13.13/4.62; turn product avg/min/final 1.00/0.99/0.99; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260602T233201Z_bot_control_recording_9.jsonl`: self render offset avg/max/final -/-/-; enemy render offset avg/max/final -/-/-; turn product avg/min/final -/-/-; sp/fsp avg/max/final -/-/-.
- `20260602T171308Z_bot_control_recording.jsonl`: self render offset avg/max/final -/-/-; enemy render offset avg/max/final -/-/-; turn product avg/min/final -/-/-; sp/fsp avg/max/final -/-/-.
- `20260605T152637Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.12/15.65/1.38; enemy render offset avg/max/final 1.64/11.73/0.92; turn product avg/min/final 0.99/0.98/0.98; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260604T015403Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.07/2.66/1.48; enemy render offset avg/max/final 3.58/13.05/3.92; turn product avg/min/final 1.00/1.00/1.00; sp/fsp avg/max/final 0.98/0.98/0.98.
- `20260604T013054Z_bot_control_recording.jsonl`: self render offset avg/max/final 1.20/5.99/0.87; enemy render offset avg/max/final 2.84/13.22/0.84; turn product avg/min/final 0.99/0.98/0.98; sp/fsp avg/max/final 0.98/0.98/0.98.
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

## Layer Verdict

| Layer | Verdict | Evidence |
|---|---|---|
| runtime extraction | fail | raw-missing deaths: 0; survival raw-missing deaths: 1; newest diagnostics present only in latest runs. |
| bridge normalization | pass | raw-present/perception-empty deaths: 0. |
| perception filtering | unknown | perceived body/head distances absent only when raw-visible gaps dominate; survival perception-missing deaths: 0. |
| threat activation | unknown | perception-present-threat-zero deaths: 0; survival known-pressure deaths: 0. |
| raw hazard authority | fail | model-safe deaths: 2; survival model-safe: 0; raw-present/perception-empty: 0; raw-missing: 0; survival visible-missing: 0. |
| candidate generation | fail | controller-bad deaths: 3; survival controller-bad deaths: 0. |
| scoring/selection | fail | deaths under danger/collision or active threats with flat/worsening/unreachable choices. |
| action serialization | unknown | Recordings do not directly prove browser command application failure. |
| recording lifecycle | pass | Death/start-screen/session-end events are represented and stop reasons are preserved; survival stale/session deaths: 0. |
| legacy contradiction | pass | Compact records show geometry foundation authority; legacy remains telemetry-only. |
| survival unknown | pass | survival unknown deaths: 0. |

## Survival Kernel Death-Mismatch Audit

- `20260605T152637Z_bot_control_recording.jsonl` is classified as `survival_raw_missing_death`. The previous active frame reported survival pressure `safe`, raw hazard active `False`, active threats `0`, raw enemies `0.0`, visible snakes `0`, selected reachable `True`, selected source `open_arc`, and selected clearance `19248.82` before final stop `death_event` / event `death`. The audit treats this as a SurvivalKernel mismatch rather than `not_a_mismatch`.

No controller behavior is changed by this audit pass. It deliberately does not reenable legacy authority, change recording stop priority, or enable boost; the evidence only proves that SurvivalKernel-era safe deaths must be surfaced with previous-frame telemetry.

## Recommended Fix Chosen

Fix SurvivalKernel-era audit classification first: the newest death follows a SurvivalKernel-safe frame with no active threats, no raw hazard, zero raw enemies, zero visible snakes, reachable heading, and high selected clearance. The classifier must report this as a SurvivalKernel raw/visibility missing model-safe death instead of `not_a_mismatch` before a behavior change can be justified.

## Rejected For This Patch

- Blind emergency boost: no evidence that boost policy is the root layer.
- Re-enabling legacy authority: SurvivalKernel is the live authority and legacy remains telemetry-only.
- Recording lifecycle changes: death/session records are already captured.
- Panic coil or titan behavior: not supported by the failure-class evidence.
