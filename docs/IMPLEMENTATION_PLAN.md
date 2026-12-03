# Implementation plan: what the source code needs next

Written 2026-11-17 against the course brief (`docs/course/Project_Annoucement_IoT.pdf`,
semester 261) and the current code (`main` = bdd4669). Status per part lives in
[ROADMAP.md](ROADMAP.md); this file is the ordered work list. Hardware steps are in
[hardware/WALKTHROUGH.md](hardware/WALKTHROUGH.md), the report in [`report/`](../report/).

## Grading reminders that drive the order

- Score = min(8, Σ T) + report (≤ 2) + min(1, Σ N). We target 14 T-points, so we can lose up to
  6 and still get 8. **An element only counts with evidence** (screenshot, log, video, code).
- The two 2-point elements (**T14 OTA**, **T15 gateway sync**) and **T06 ESP-NOW** (1.5) are worth
  the most. Get them working on real hardware first.
- Commit history must show each member's work: each member commits their own items below from
  their own GitHub account, on a branch, merged by PR.
- Deadline: week 16 on LMS (report PDF, GitHub link, demo video). Check the exact date on LMS.

## Phase 0: make the code build (blocking everything else)

**Done 2026-12-02**: both projects compile (`espressif32@6.9.0`; the Lab's platform 8.0.0 breaks
TensorFlowLite_ESP32), CI written. Still never run on a board.

| # | Task | Where | Done when |
|---|---|---|---|
| 0.1 ✅ | Copy `boards/yolo_uno.json` from the course starter repo; `pio run` both projects; fix compile errors | `firmware/*` | both build with no errors |
| 0.2 ✅ | Add a **firmware CI job**: `pio run -e esp32s3` (sensor, generic board) and `pio run` (relay) on GitHub Actions; GitHub runners can reach the registry | `.github/workflows/firmware.yml` | green check on PRs |
| 0.3 ✅ | Add a **test CI job**: `make test` (gateway pytest + host tests) | `.github/workflows/tests.yml` | green check on PRs |
| 0.4 ✅ | Commit `yolo_uno.json` if its licence allows, so CI builds the real board | `firmware/sensor_node/boards/` | CI builds `yolo_uno` env |

## Phase 1: hardware bring-up fixes (expected from the first lab session)

| # | Task | Where | Element |
|---|---|---|---|
| 1.1 | Verify pins: light/soil ADC on A0/A1 = GPIO1/2, LCD address (0x21 or 0x27, run an I2C scan), relay polarity (`RELAY_ON_LEVEL`) and USB CDC flag on the C3 board | `include/config.h` both nodes | T04 T06 |
| 1.2 | Calibrate soil (`SOIL_RAW_DRY/WET`) and light (`LIGHT_INVERT`) with real readings | `sensor_node/include/config.h` | F01 |
| 1.3 | Handle a missing DHT20 or LCD without blocking the sensor task (today a missing sensor only shows as NaN and a missing LCD fails silently): I2C probe at boot, `sensor_ok` flag in telemetry | `sensors.cpp` | F01, T09 evidence |
| 1.4 | Print one Serial line per cycle in a fixed format (`ts,temp,hum,light,soil,ai_fan,ai_mist,ai_light,ai_us,want`) so logs can be pasted into the report | `tinyml.cpp` | T04 evidence |

## Phase 2: features still missing in the code

Ordered by points at risk.

| # | Task | Where | Element | Why |
|---|---|---|---|---|
| 2.1 | **ESP-NOW measurement support**: relay echoes the last DECISION `seq` in STATE (add `ack_seq` to the packet, bump `GH_PROTO_VERSION`); sensor node computes round-trip time and loss, publishes `espnow_rtt_ms`, `espnow_loss_pct` | `common/espnow_proto.h`, `espnow_link.cpp`, `relay_node/main.cpp`, host test | T06 | Chapter 4 tests 1 and 3 need numbers; today STATE cannot be matched to a DECISION |
| 2.2 | **On-board TinyML accuracy**: have `ml/train.py` also export the held-out test split with its labels (today `test_vectors.h` holds only 20 inputs with Keras outputs, for the host test), embed it, and add an RPC / web button `selfTest` that runs every vector, reports accuracy per output and mean/max `ai_us` | `tinyml.cpp`, `web_server.cpp`, `net.cpp` | T04 | Proves the model runs correctly on the device; strong evidence for the report table |
| 2.3 🔧 | **Wi-Fi provisioning in AP mode** (compiled, not run on a board; BOOT-hold reset added): if `secrets.h` credentials fail for 20 s, start an AP `gh-sensor-setup` with a form (SSID, password, gateway IP) saved in NVS; same page reachable later at `/config` | `net.cpp`, `web_server.cpp` | T07 | Removes recompiling to change Wi-Fi; matches the Lab 4 pattern; makes the demo portable |
| 2.4 | **ESP-NOW without the router**: test and fix the channel fallback on the sensor node (relay already falls back to channel 1); both must agree when the AP disappears mid-run, not only at boot | `net.cpp`, `espnow_link.cpp` | T06 | Demo step "router off" depends on it |
| 2.5 🔧 | **OTA hardening** (rollback compiled; same/older version was already rejected): reject downgrade/same version, report `fw_error` text, roll back on boot failure (`esp_ota_mark_app_valid_cancel_rollback()` after Wi-Fi + MQTT work) | `ota.cpp`, `main.cpp` | T14 | 2 points; the wrong-checksum test (Chapter 4 #9) must show FAILED cleanly |
| 2.6 | Gateway: verify against the real `app.coreiot.io` (connect, attributes request, RPC round trip, reconnect after network loss); fix any payload differences | `tb_gateway.py`, `hub.py` | T15 T08 | Only tested against a fake broker so far |
| 2.7 ✅ | Gateway: **latency logger** (`greenhouse-measure`) that records node timestamp vs gateway receive vs CoreIOT ack and RPC round trips into CSV for Chapter 4 | `gateway/src/greenhouse_gw/measure.py` | report | Chapter 4 tests 6 and 7 |
| 2.9 | Gateway: **store-and-forward** queue for telemetry while CoreIOT is unreachable (found by `greenhouse-measure`: 82 of 84 samples lost); replay with original timestamps | `tb_gateway.py`, `hub.py` | T15 | History gap on the dashboard after an outage |
| 2.8 | Gateway: forward CoreIOT alarms back into the local event log (subscribe to the gateway's own attributes or poll the REST API) so N06 shows cloud and local events together | `hub.py`, `events.py` | N06 T13 | Nice demo link between the two dashboards |

## Phase 3: data and model (T04, T05)

**Decision 2026-12-03: no real-data recording and no retraining.** 3.1, 3.2, 3.4 and 3.5 are skipped; the
model stays trained on synthetic data and the report says so. Item 1.2 (sensor calibration) is still needed.

| # | Task | Where |
|---|---|---|
| 3.1 ⏭ | Record ≥ 15 min per situation with the gateway Data tab (hot → fan, dry soil → mist, dark → light, normal) | `gateway` UI, `ml/data/` |
| 3.2 ⏭ | (`ml/evaluate.py`, `ml/clean.py` ready) Retrain on recorded + synthetic data, compare metrics with synthetic-only in the report table | `ml/train.py`, `ml/out/metrics.json` |
| 3.3 ✅ | Save training plots (loss, accuracy, confusion matrix) to `ml/out/*.png` for the report | `ml/train.py` |
| 3.4 ⏭ | Regenerate `test_vectors.h` from the recorded test split so 2.2 measures real-data accuracy | `ml/train.py`, `test_host/` |
| 3.5 ⏭ | Ship the retrained model as firmware 1.1.0 through OTA (OTA only needs a build with a higher `FW_VERSION`) | `config.h` `FW_VERSION` |

## Phase 4: CoreIOT configuration (no code, but evidence)

Follow [coreiot/SETUP.md](coreiot/SETUP.md) §1–6: gateway device, profiles, dashboard (T11),
RuleChain (T12), alarms + e-mail (T13), OTA package (T14). Export the dashboard and rule chain
JSON into `docs/coreiot/export/` so they are versioned and reviewable.

## Phase 5: optional extras (only after phases 0–4)

| Task | Points | Note |
|---|---|---|
| T01: DHT20 on Tasmota on a spare YoloUNO (`firmware/tasmota/README.md` §B) | +0.5 | No code; config + screenshots |
| Tasmota adapter in the gateway for the relay board | 0 | Only if the custom relay firmware fails |
| Relay node OTA (reuse `ota.cpp`) | 0 (T14 already counted) | Shows OTA on two device types |
| N01 LLM assistant on the gateway ("why did the fan turn on?" over the event log) | N already capped at 1 by N06 | Only if N06 is rejected |
| ESP-NOW encryption (PMK/LMK) | 0 | Removes a limitation in 5.2 |

## Suggested split (edit to match the group)

| Member | Items |
|---|---|
| 1 (sensor node, TinyML) | 0.1 sensor, 1.1–1.4, 2.2, 2.3 (Phase 3 skipped) |
| 2 (relay, ESP-NOW, OTA) | 0.1 relay, 0.2, 2.1, 2.4, 2.5, Phase 5 relay OTA |
| 3 (gateway, CoreIOT) | 0.3, 2.6–2.8, Phase 4 |

## Note on the older Drive brief

The shared course Drive also holds `IOTProject.docx`, the **HK251 (2025)** project brief
(6 tasks on the YoloUNO RTOS starter: LED/NeoPixel with semaphores, LCD states without global
variables, AP-mode web server, TinyML accuracy, CoreIOT in STA mode). It is last year's
assignment; this project follows the semester 261 announcement. The plan above still covers
the HK251 ideas that add evidence here: on-board accuracy (2.2), AP-mode provisioning (2.3),
and the LCD/NeoPixel states already in `sensors.cpp`. Confirm with the lecturer if in doubt.
