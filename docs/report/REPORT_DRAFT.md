> **Superseded** by the LaTeX report in [`report/`](../../report/README.md) (2026-11-17). Kept for history; edit the `.tex` files instead.

# Report draft — Smart Mini-Greenhouse with TinyML, ESP-NOW and a CoreIOT Gateway

Draft text for the course template (`docs/course/IoTReport_Template.docx`). Section numbers
match the template. `[TODO]` marks what needs real hardware results, screenshots or names.
The report must state how AI tools were used (course rule 6): see "Use of AI tools" at the end.

---

## Cover / submission information

- Project title: **SMART MINI-GREENHOUSE: ON-DEVICE AI CLIMATE CONTROL WITH AN IOT GATEWAY ON COREIOT**
- Class / group / members / IDs / emails: [TODO]
- GitHub: https://github.com/Tearsofroses/iot-project (grant the lecturer access or make it public)
- Video: [TODO] · CoreIOT public dashboard: [TODO] · Submission date: [TODO]

## Task assignment table [TODO: split among members, total 100 %]

| No. | Member | Tasks | Share |
|---|---|---|---|
| 1 | [ ] | Sensor node firmware, TinyML (T04, T05), on-device web server (T07) | [ ] |
| 2 | [ ] | Relay node, ESP-NOW (T06), OTA (T14), hardware wiring | [ ] |
| 3 | [ ] | Gateway (T08, T09, T10, T15, N06), CoreIOT dashboard/RuleChain/alarms (T11–T13) | [ ] |

## Technology element self-assessment

| ID | Element | Pts | Done? | Section | Evidence |
|---|---|---|---|---|---|
| T04 | TinyML on device | 1.0 | Yes | 3.5.3 | video [mm:ss], Serial log, `firmware/sensor_node/src/tinyml.cpp` |
| T05 | Data collection / training / export tooling | 1.0 | Yes | 3.5.1–3.5.2 | gateway Data tab, `ml/train.py`, `ml/out/metrics.json` |
| T06 | ESP-NOW | 1.5 | Yes | 3.3 | video: router off, relays still follow the AI |
| T07 | On-device web server | 1.0 | Yes | 3.2.2 | screenshot of http://gh-sensor-01.local |
| T08 | Gateway on PC | 1.0 | Yes | 3.4 | gateway log, `gateway/` |
| T09 | AI on the gateway | 1.0 | Yes | 3.5.4 | event log, CoreIOT event telemetry |
| T10 | Gateway monitoring/control UI | 1.0 | Yes | 3.4.3 | `docs/img/gateway_*.png` (replace with real data) |
| T11 | Templates / dashboard / remote control | 1.0 | Yes | 3.6.1 | dashboard screenshot + link |
| T12 | RuleChain | 1.0 | Yes | 3.6.2 | rule chain screenshot, debug events |
| T13 | Threshold alerts | 0.5 | Yes | 3.6.2 | email/notification screenshot |
| T14 | OTA | 2.0 | Yes | 3.6.3 | video of 1.0.0 → 1.1.0 |
| T15 | CoreIOT gateway synced with local gateway | 2.0 | Yes | 3.4.2 | device list "created by gh-gateway" |
| N06 | Dashboard that detects and records events | 1.0 | Yes | 3.7 | gateway Events tab with snapshot |

Self-assessed: Technology 14/8 → 8 · Advanced 1/1.

## Abbreviations

BLE, ESP-NOW (Espressif connectionless Wi-Fi protocol), EWMA (exponentially weighted moving
average), LWT (MQTT Last Will and Testament), MQTT, OTA, RPC (remote procedure call), TFLM
(TensorFlow Lite Micro), TinyML.

---

## Chapter 1. Introduction

### 1.1 Problem statement
Small greenhouses, balcony gardens and indoor plant racks are run by people who are not there all
day. Plants need temperature, humidity, soil moisture and light within a range; outside it,
growth slows and fungal disease or wilting starts within hours [4]. Commercial climate
controllers exist for large greenhouses [4][5] but they are expensive, and cheap timer sockets
do not react to the actual conditions. Cloud-only smart home setups stop working when the
internet does, which is exactly when nobody can intervene. [TODO: add one local statistic, e.g.
from a Vietnamese agriculture source, on hobby/urban farming or crop loss from heat.]

Target users: hobby growers and small urban farms. Needs: automatic reaction within seconds,
remote monitoring and control from a phone, alerts, and safe operation offline.

### 1.2 Related solutions
| Solution | What it does | Limits |
|---|---|---|
| Commercial greenhouse controllers (e.g. Priva, Argus) [5] | Full climate control, rich sensors | Expensive, closed, for large sites |
| Smart plugs with Tasmota/Tuya + cloud rules [7] | Cheap remote relays, timer and threshold rules | Fixed thresholds, needs cloud/router, no learning |
| Research IoT farming systems [6] | Sensors + cloud dashboards | Mostly cloud-side decisions; little on-device AI |

Gap: a low-cost system that decides on the device (TinyML), keeps working without the network
(ESP-NOW), and still offers a cloud dashboard, alarms and remote updates.

### 1.3 Objectives (verified in chapter 4)
- O1: sensor-to-relay reaction < 500 ms over ESP-NOW, without Wi-Fi router.
- O2: TinyML inference < 5 ms per run on the ESP32-S3, accuracy ≥ 90 % on the test set.
- O3: telemetry visible on CoreIOT ≤ 3 s after measurement; dashboard RPC applied ≤ 2 s.
- O4: alarm notification ≤ 30 s after the threshold is crossed.
- O5: OTA update of the sensor node end-to-end ≤ 2 min, with checksum check.
- O6: gateway detects a sensor that stops or freezes within 60 s.

### 1.4 Proposed features
Use the F01–F14 table from `docs/DESIGN.md` §3 verbatim (Table 1.1).

### 1.5 Scope and limitations
Lab prototype with one sensor node and one relay board; relays drive indicator loads (lamp,
small 5 V fan, pump) rather than mains equipment; synthetic + lab-recorded training data;
no battery/solar; ESP-NOW without encryption; OTA over the LAN.

### 1.6 Report structure
[one paragraph]

## Chapter 2. System analysis

### 2.1 Overall architecture
Diagram from DESIGN.md §2 (redraw in draw.io). Model: **combined** — ESP-NOW peer link for the
control loop, plus an IoT Gateway for aggregation and the cloud. Reason: control keeps working
offline; the cloud adds monitoring, rules, alerts and OTA.

### 2.2 Functional decomposition
For each F0x: acquisition → processing → transmission → storage → display → control.
Example F02: read shared state (acquisition) → normalise and TFLM Invoke (processing) →
hysteresis decision → ESP-NOW DECISION packet (transmission) → relay applies (control) →
scores in telemetry (display on dashboard).

### 2.3 Feature layers
- 2.3.1 Sensors: DHT20 (I2C 0x38), light (ADC), soil capacitive (ADC), sampled every 2 s.
- 2.3.2 Communication: I2C; ESP-NOW broadcast (41-byte packet, DESIGN §6.2); Wi-Fi + MQTT to
  the gateway (DESIGN §6.1); MQTT ThingsBoard Gateway API to CoreIOT (§6.3); HTTP for OTA.
- 2.3.3 Gateway: Python service — local bus, CoreIOT link, RPC routing, event store, web UI.
- 2.3.4 AI: TinyML classifier on the node; EWMA z-score + rule detectors on the gateway.
- 2.3.5 Application/CoreIOT: profiles, dashboard, rule chain, alarms, notifications, OTA.

### 2.4 Feature – technology mapping
Table from DESIGN.md §4.

### 2.5 New technologies
FastAPI (Python web framework) for the gateway UI; SQLite for the event log;
Mosquitto as the local broker.

### 2.6 Hardware list
YoloUNO ESP32-S3 ×1, YD-ESP32-C3-4IN4OUT ×1, DHT20, light sensor module, soil moisture
sensor, LCD 16×2 I2C, 5 V fan / pump / LED lamp as loads, PC or Raspberry Pi as gateway.

## Chapter 3. System implementation

### 3.1 Hardware and wiring
Pin tables from DESIGN.md §5 + photo [TODO].

### 3.2 Device firmware
3.2.1 Sensor node (T04, T06, T07, T14): FreeRTOS tasks `sensors` (prio 3), `TinyML` (prio 1,
4096 B stack, 8 KB static arena as in the course), `net` (Wi-Fi, MQTT, OTA), `web`. Shared state
behind a mutex. Relay node (T06): queue from the ESP-NOW callback to `loop()`, AUTO/MANUAL
mode stored in NVS, buttons with debounce, fail-safe pump off after 60 s without decisions.

3.2.2 On-device web server (T07): page served from flash, `/api/state` JSON polled every 2 s,
`/api/relay` and `/api/mode` send ESP-NOW commands — works with no gateway. [screenshot]

### 3.3 Device-to-device communication (T06)
Packet format, broadcast + group filter, channel rule (same AP channel, fallback channel 1
when no AP), STATE replies used as acknowledgement. [TODO: latency measurement, packet loss
over 1000 packets at 1 m / 5 m / through a wall.]

### 3.4 IoT gateway (T08, T10, T15)
3.4.1 Local side: Mosquitto, topic scheme, LWT for presence.
3.4.2 CoreIOT side (T15): connect/disconnect of child devices, telemetry with timestamps,
shared-attribute sync both at start (attributes/request) and on change, RPC routing with ids and
10 s timeout, gateway-own RPC (`getEvents`). Code: `tb_gateway.py`, `hub.py`.
3.4.3 Web UI (T10): Overview, Control, Events, Data & TinyML, Firmware tabs
(`docs/img/gateway_overview.png`, `gateway_control.png`, `gateway_event.png` — taken with the
simulator; replace with real-hardware screenshots).

### 3.5 Artificial intelligence
3.5.1 Data collection: gateway Data tab (choose labels, record) / `ml/collect.py`; columns
temp, hum, light, soil + three labels. Bootstrap set: `ml/synth.py` (4000 rows, agronomy rules
with noise near the boundaries). [TODO: recorded rows per class]
3.5.2 Training: 4 → 16 → 8 → 3, ReLU/sigmoid, Adam 0.01, 120 epochs, standardised inputs;
80/20 split. Synthetic-only results: accuracy fan 0.915, mist 0.945, light 0.980; F1 0.91 /
0.91 / 0.97 (`ml/out/metrics.json`). [TODO: same table for recorded data]
3.5.3 Deployment (T04): 3040-byte float32 .tflite as a C array, TensorFlowLite_ESP32 1.0.0,
AllOpsResolver; the same weights in a plain C fallback; host test proves C = Keras
(max difference 3.6·10⁻⁷). Decision with hysteresis (on > 0.6, off < 0.4).
3.5.4 Gateway AI (T09): EWMA mean/variance per metric (α = 0.05, 20-sample warm-up),
|z| > 4 → spike; sensor stuck; fan ineffective (fan on 5 min, temperature not falling);
node offline (LWT or 30 s silence); thresholds from CoreIOT shared attributes. Events → SQLite
with a 10-minute snapshot, and → CoreIOT telemetry of `gh-gateway`.

### 3.6 CoreIOT platform
3.6.1 Profiles, dashboard (T11) — SETUP.md §2–3. 3.6.2 RuleChain (T12) and alerts (T13) —
SETUP.md §4–5. 3.6.3 OTA (T14) — DESIGN.md §8, SETUP.md §6.

### 3.7 Advanced feature N06
The gateway web app detects events (3.5.4), stores each one with the data around it, and
shows the chart of that window on click; the lecturer confirmed one web app can count for both
T10 and N06.

## Chapter 4. Measurement and testing [TODO: fill with real numbers]

| # | Scenario | Measure | Target | Result |
|---|---|---|---|---|
| 1 | ESP-NOW reaction: heat the DHT20 | time from reading to relay click (Serial timestamps both nodes) | < 500 ms | |
| 2 | Router off | relays still follow AI for 10 min | yes | |
| 3 | ESP-NOW reliability | STATE replies / DECISIONs over 1000 packets, 1 m / 5 m / wall | > 98 % | |
| 4 | TinyML | `ai_us` mean/max over 100 runs; stack high-water mark | < 5 ms | |
| 5 | TinyML accuracy | test set (synthetic vs recorded) | ≥ 90 % | 0.92/0.95/0.98 synthetic |
| 6 | Cloud latency | telemetry ts vs CoreIOT receive time | < 3 s | |
| 7 | Dashboard RPC | switch click to relay click | < 2 s | |
| 8 | Alarm | threshold crossed → email | < 30 s | |
| 9 | OTA | assign → UPDATED; wrong checksum → FAILED | < 2 min | |
| 10 | Gateway AI | unplug sensor node / freeze value | event < 60 s | unit tests pass |
| 11 | Gateway restart | devices reconnect on CoreIOT | yes | |

Automated tests already passing: gateway `uv run pytest` (23 tests), firmware host tests
`make -C firmware/sensor_node/test_host`.

## Chapter 5. Conclusion and future work
5.1 Results: [summarise against O1–O6]. 5.2 Limitations: see ROADMAP "Known limitations".
5.3 Future: ESP-NOW encryption (PMK/LMK), signed OTA, battery + deep sleep for the sensor
node, more nodes, N01 LLM assistant on the gateway, local ThingsBoard (N07), ESP32-C3 SuperMini
as a smaller sensor node.

## Chapter 6. Source code user guide
Copy README.md sections "Repository layout", "Requirements", "Quick start" and "Hardware".

## References (check formatting against the template)
[1] Espressif Systems, "ESP-NOW," ESP-IDF Programming Guide. https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-reference/network/esp_now.html
[2] ThingsBoard, "Gateway MQTT API." https://thingsboard.io/docs/reference/gateway-mqtt-api/
[3] R. David et al., "TensorFlow Lite Micro: Embedded Machine Learning for TinyML Systems," Proc. MLSys, 2021.
[4] R. R. Shamshiri et al., "Advances in greenhouse automation and controlled environment agriculture: A transition to plant factories and urban agriculture," Int. J. Agric. & Biol. Eng., vol. 11, no. 1, 2018.
[5] [TODO: a commercial greenhouse controller datasheet you actually read]
[6] M. S. Farooq, S. Riaz, A. Abid, K. Abid, M. A. Naeem, "A Survey on the Role of IoT in Agriculture for the Implementation of Smart Farming," IEEE Access, vol. 7, 2019.
[7] Tasmota documentation, https://tasmota.github.io/docs/ ; device template https://templates.blakadder.com/YD-ESP32-C3-4IN4OUT.html
[8] P. Warden, D. Situnayake, *TinyML*, O'Reilly, 2019.
[9] ThingsBoard, "OTA updates." https://thingsboard.io/docs/user-guide/ota-updates/
[10] Course material: CoreIOT introduction, TinyML on the ESP32-S3 (Week 11), Lab 3 DHT20/LCD, Lab 4 web server.

Reused parts (course rule: say what is reused): DHT20/LCD usage and the TFLM task pattern from the
course labs; ThingsBoard Gateway API from the official docs; everything else written by the group.

## Use of AI tools
[TODO: state honestly, e.g. "An AI assistant (Claude) generated the initial project skeleton,
design document, gateway code and firmware drafts; the group reviewed, built, tested on hardware,
fixed … and wrote the measurements." Every member must be able to explain their part.]

## Demo video script (5–10 min)
1. 0:00 Architecture slide, features and element list.
2. Hardware tour; LCD and NeoPixel; node web page (T07).
3. Heat the sensor → TinyML score rises → fan relay clicks (T04, T06); turn the router off and
   repeat (T06 offline).
4. Gateway UI: live data, relay control, Data tab recording + training run (T05, T08, T10).
5. CoreIOT: devices created by the gateway (T15), dashboard + remote switch (T11), rule chain
   emergency control (T12), alarm email (T13).
6. Gateway AI: freeze/unplug the sensor → event with snapshot, same event on CoreIOT (T09, N06).
7. OTA 1.0.0 → 1.1.0 with the progress states (T14).
