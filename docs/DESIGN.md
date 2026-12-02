# Smart Mini-Greenhouse — Solution Design

This is the single source of truth for the architecture, the message formats and the mapping to
the grading elements (T01–T15, N01–N07) of the course project announcement
([docs/course/Project_Annoucement_IoT.pdf](course/Project_Annoucement_IoT.pdf)).
Status of each part and what is left to do lives in [ROADMAP.md](ROADMAP.md).

## 1. Problem and idea

Small greenhouses and indoor plant racks need the right temperature, humidity, soil moisture and
light. Doing this by hand is slow, and cheap timer-based controllers ignore what the plants
actually experience. The system measures the climate, decides locally with an on-device AI model
when to run a fan, a mist pump and a grow light, and still works when the internet is down.
The cloud (CoreIOT) gives remote monitoring, remote control, alarms and firmware updates.

## 2. Architecture (combined model: ESP-NOW peer link + IoT Gateway)

```
                 ┌──────────────────────────── CoreIOT (ThingsBoard) ────────────────────────────┐
                 │ Gateway device "gh-gateway" ── child devices gh-sensor-01, gh-relay-01 (T15)    │
                 │ Device profiles + dashboard (T11) · RuleChain (T12) · Alarms/notifications (T13) │
                 │ OTA packages by URL → shared attributes fw_* (T14)                              │
                 └──────────────▲───────────────────────────────────────┬─────────────────────────┘
                     MQTT 1883 │ v1/gateway/telemetry, connect,        │ v1/gateway/rpc,
                    (token =   │ attributes; v1/devices/me/telemetry    │ v1/gateway/attributes
                    gateway)   │                                        ▼
        ┌──────────────────────┴──────── IoT Gateway (PC / Raspberry Pi, Python) ─────────────────┐
        │ greenhouse_gw: local MQTT bridge (T08) · AI anomaly + event detection (T09)              │
        │ web UI :8080 monitoring/control + event log (T10, N06) · data recording + training (T05) │
        │ firmware file server /fw/ for OTA (T14)                                                  │
        └──────────────▲───────────────────────────────────────┬──────────────────────────────────┘
                       │ local MQTT (Mosquitto :1883)           │ gh/<node>/cmd, gh/<node>/attr
                       │ gh/<node>/telemetry, status            ▼
   ┌───────────────────┴──────────────┐   ESP-NOW (T06)   ┌──────────────────────────────────────┐
   │ Sensor node  gh-sensor-01        │ ────────────────▶ │ Relay node  gh-relay-01               │
   │ YoloUNO ESP32-S3                 │  decision packet  │ YD-ESP32-C3-4IN4OUT                   │
   │ DHT20 (I2C), light, soil (ADC)   │ ◀──────────────── │ R1 fan · R2 mist · R3 grow light ·    │
   │ TinyML (T04) · web server (T07)  │   relay state ack │ R4 alarm · 4 buttons · AUTO/MANUAL    │
   │ LCD 16x2, NeoPixel · OTA (T14)   │                   │                                       │
   └──────────────────────────────────┘                   └──────────────────────────────────────┘
```

Why combined: the ESP-NOW link keeps the greenhouse running (sensor → AI → relays) with no Wi-Fi
router, gateway or internet. The gateway adds aggregation, a second AI layer that sees history,
a local UI, and the CoreIOT link. Both nodes join the same Wi-Fi AP, so ESP-NOW and Wi-Fi share
one channel (ESP-NOW requires this).

## 3. Features

| Code | Feature (verifiable) | Device | Priority |
|---|---|---|---|
| F01 | Read temperature/humidity (DHT20, I2C) every 2 s, light and soil moisture (ADC, 0–100 %) every 2 s; show on the LCD | Sensor node | Required |
| F02 | Run a TinyML model every 2 s on [T, H, light, soil] giving three scores (need fan / need mist / need light); scores > 0.5 become relay decisions | Sensor node | Required |
| F03 | Send each decision to the relay node over ESP-NOW within 100 ms; relay node in AUTO mode applies it | Sensor → Relay | Required |
| F04 | Relay node: 4 relays, 4 local buttons (toggle + switch to MANUAL), fail-safe: pump off if no ESP-NOW packet for 60 s in AUTO | Relay node | Required |
| F05 | Sensor node web page (http://gh-sensor-01.local) shows live readings and AI scores and lets the user switch relays (sent over ESP-NOW, works without the gateway) | Sensor node | Required |
| F06 | Gateway collects telemetry from both nodes over local MQTT every 5 s and forwards it to CoreIOT as gateway child devices | Gateway | Required |
| F07 | CoreIOT dashboard: live gauges and charts, relay switches and AUTO/MANUAL switch (RPC), alarm table | CoreIOT | Required |
| F08 | RPC from CoreIOT (setRelay, setMode, getState) is routed by the gateway to the right node and the reply goes back | Gateway | Required |
| F09 | Gateway AI: streaming anomaly detection on every metric (z-score on EWMA), plus event rules: sensor stuck, sudden spike, fan ineffective, node offline; each event is stored locally and sent to CoreIOT | Gateway | Required |
| F10 | Gateway web UI (http://gateway:8080): live state, control, history chart, event log with a chart snapshot of the 10 minutes around the event | Gateway | Required |
| F11 | RuleChain "emergency control": temperature > max_temp → RPC fan on (relay node switches to MANUAL); soil < min_soil → RPC mist on; temperature back below max_temp − 3 °C → RPC setMode AUTO. AI events from the gateway become alarms | CoreIOT | Required |
| F12 | Alarm + notification (CoreIOT notification center, email/web) when T > 35 °C, soil < 20 %, or gateway AI reports a critical event | CoreIOT | Required |
| F13 | OTA: an OTA package (external URL) assigned on CoreIOT reaches the sensor node through the gateway; the node downloads, checks SHA-256, flashes and reports fw_state | Sensor node, Gateway, CoreIOT | Required |
| F14 | Data collection with labels from the gateway UI, training script producing a .tflite and C header for F02 | Gateway, PC | Required |

## 4. Element mapping (target ≈ 14 pts against the 8-point cap)

| Code | Pts | Where | Feature |
|---|---|---|---|
| T04 | 1.0 | `firmware/sensor_node/src/tinyml.cpp` | F02 |
| T05 | 1.0 | `ml/` + gateway "Data" tab | F14 |
| T06 | 1.5 | `firmware/*/src/espnow_link.cpp` | F03, F05 |
| T07 | 1.0 | `firmware/sensor_node/src/web_server.cpp` | F05 |
| T08 | 1.0 | `gateway/src/greenhouse_gw/{local_bus,bridge}.py` | F06, F08 |
| T09 | 1.0 | `gateway/src/greenhouse_gw/ai.py` | F09 |
| T10 | 1.0 | `gateway/src/greenhouse_gw/web/` | F10 |
| T11 | 1.0 | `docs/coreiot/SETUP.md` §2–3 | F07 |
| T12 | 1.0 | `docs/coreiot/SETUP.md` §4 | F11 |
| T13 | 0.5 | `docs/coreiot/SETUP.md` §5 | F12 |
| T14 | 2.0 | `firmware/sensor_node/src/ota.cpp`, gateway `/fw/`, SETUP.md §6 | F13 |
| T15 | 2.0 | `gateway/src/greenhouse_gw/tb_gateway.py` (lecturer: Gateway MQTT API counts as T15) | F06 |
| N06 | 1.0 | gateway web UI event log (lecturer: the same web app may count for T10 and N06) | F10 |
| T01 | 0.5 | optional: Tasmota on a spare YoloUNO with DHT20 (`firmware/tasmota/`) | — |

## 5. Hardware and pins

Sensor node — YoloUNO (ESP32-S3), see `firmware/sensor_node/include/config.h`:

| Signal | Pin | Note |
|---|---|---|
| I2C SDA / SCL | GPIO 11 / 12 | DHT20 at 0x38, LCD 16x2 PCF8574 at 0x21 (course Lab 3) |
| Light sensor | GPIO 1 (A0 header) | analog, verify on the board silkscreen |
| Soil moisture | GPIO 2 (A1 header) | analog, calibrate dry/wet in config.h |
| NeoPixel | GPIO 45 | status colour |
| LED | GPIO 48 | heartbeat |

Relay node — YD-ESP32-C3-4IN4OUT (from templates.blakadder.com):

| Signal | Pin |
|---|---|
| Relay 1 (fan) / 2 (mist) / 3 (grow light) / 4 (alarm) | GPIO 4 / 5 / 6 / 7 |
| Button 1–4 | GPIO 0 / 1 / 8 / 9 (active low) |

Tasmota template (alternative firmware for the relay board):
`{"NAME":"YD-ESP32-C3-4IN4OUT","GPIO":[32,33,0,0,224,225,226,227,34,35,0,0,0,0,0,0,0,0,0,0,0,0],"FLAG":0,"BASE":1}`

## 6. Message formats

### 6.1 Local MQTT (Mosquitto on the gateway, port 1883)

| Topic | Direction | Payload |
|---|---|---|
| `gh/<node>/telemetry` | node → gw | JSON object of key/values, see below |
| `gh/<node>/status` | node → gw (retained, LWT) | `online` / `offline` |
| `gh/<node>/attributes` | node → gw | client attributes, e.g. `{"fw_title":"gh-sensor","fw_version":"1.0.0","ip":"…","mac":"…"}` |
| `gh/<node>/cmd` | gw → node | `{"id":12,"method":"setRelay","params":{"ch":1,"on":true}}` |
| `gh/<node>/cmd/resp` | node → gw | `{"id":12,"ok":true,"result":{…}}` |
| `gh/<node>/attr` | gw → node | shared attributes from CoreIOT, e.g. thresholds, `fw_*` |

Sensor node telemetry: `temp` °C, `hum` %, `light` %, `soil` %, `ai_fan`, `ai_mist`, `ai_light`
(0–1 scores), `ai_us` (inference time µs), `rssi`, `heap`, `espnow_ok` (acks received), `fw_state`
(only during OTA), `current_fw_version`.

Relay node telemetry: `r1`…`r4` (0/1), `mode` (`AUTO`/`MANUAL`), `espnow_age_s`, `rssi`,
`current_fw_version`.

RPC methods (both from CoreIOT and the gateway UI):

| Node | Method | Params | Result |
|---|---|---|---|
| relay | `setRelay` | `{"ch":1..4,"on":bool}` | `{"r1":..,"r4":..,"mode":..}` |
| relay | `setMode` | `{"mode":"AUTO"|"MANUAL"}` | same |
| relay | `getState` | `{}` | same |
| sensor | `getState` | `{}` | last telemetry |
| sensor | `setInterval` | `{"ms":2000}` | `{"ms":…}` |
| sensor | `reboot` | `{}` | `{}` |

Shared attributes understood by the nodes: `max_temp`, `min_soil` (sensor node uses them for the
alarm bit), and `fw_title`, `fw_version`, `fw_url`, `fw_size`, `fw_checksum`,
`fw_checksum_algorithm` (OTA).

### 6.2 ESP-NOW packet (`firmware/common/espnow_proto.h`)

Broadcast to FF:FF:FF:FF:FF:FF on the AP channel, filtered by `magic` and `group`.

```c
typedef struct __attribute__((packed)) {
  uint8_t  magic;     // 0x47 'G'
  uint8_t  version;   // 1
  uint8_t  type;      // 1 = DECISION (sensor→relay), 2 = COMMAND (sensor→relay), 3 = STATE (relay→sensor)
  uint8_t  group;     // greenhouse id, both nodes must match
  uint32_t seq;
  float    temp, hum, light, soil;
  float    score[3];  // fan, mist, light
  uint8_t  want;      // DECISION: bit0 fan, bit1 mist, bit2 light, bit3 alarm
  uint8_t  ch;        // COMMAND: relay channel 1..4
  uint8_t  on;        // COMMAND: 0/1
  uint8_t  relays;    // STATE: bit0..3 = R1..R4
  uint8_t  mode;      // STATE: 0 AUTO, 1 MANUAL
} gh_packet_t;        // 41 bytes
```

### 6.3 CoreIOT (ThingsBoard Gateway MQTT API, broker app.coreiot.io:1883, user = gateway token)

| Topic | Use |
|---|---|
| `v1/gateway/connect` `{"device":"gh-sensor-01","type":"GH Sensor"}` | child device appears/online |
| `v1/gateway/disconnect` | node went offline (LWT) |
| `v1/gateway/telemetry` `{"gh-sensor-01":[{"ts":…,"values":{…}}]}` | child telemetry |
| `v1/gateway/attributes` (pub) `{"gh-sensor-01":{…}}` | child client attributes |
| `v1/gateway/attributes` (sub) `{"device":"…","data":{…}}` | shared attribute updates (thresholds, OTA) |
| `v1/gateway/attributes/request` / `response` | read shared attributes on start |
| `v1/gateway/rpc` (sub) `{"device":"…","data":{"id":1,"method":"…","params":{…}}}` | server-side RPC to a child |
| `v1/gateway/rpc` (pub) `{"device":"…","id":1,"data":{…}}` | RPC reply |
| `v1/devices/me/telemetry` | gateway's own telemetry: AI events (`event`, `event_severity`, `event_node`, `anomaly_score`), stats |
| `v1/devices/me/rpc/request/+` | RPC to the gateway itself (`getEvents`, `clearEvents`) |

## 7. AI design

On-device (T04): dense network, input `[temp, hum, light, soil]` standardised with the training
mean/std, `Dense(16, relu) → Dense(8, relu) → Dense(3, sigmoid)`, float32 (≈ 250 parameters,
< 4 KB model). Outputs: need fan, need mist, need grow light. Firmware applies hysteresis
(on > 0.6, off < 0.4). Run in a FreeRTOS task (stack 4096 B, arena 8 KB static, as in the Week 11
lecture). Library pinned to `tanakamasayuki/TensorFlowLite_ESP32@1.0.0` (lecturer's forum post).
A plain C fallback (`USE_TFLM=0`) runs the same weights from `model_weights.h` and is used by the
host test to prove the C code matches Keras.

Training data (T05): labelled rows recorded from the gateway's Data tab (choose a label, press
Record), or `ml/collect.py` from the command line. `ml/synth.py` makes a bootstrap dataset from
agronomy rules so the pipeline works before real data exists; the report must say which data the
final model was trained on. `ml/train.py` trains, prints per-output accuracy/F1 and a confusion
matrix, and writes `greenhouse_model.tflite`, `greenhouse_model.h` (model bytes) and
`model_weights.h` (weights + normalisation) into `firmware/sensor_node/include/`.

Gateway (T09): per node and metric an exponentially weighted mean/variance; |z| > 4 → `spike`
event. Plus rules: `sensor_stuck` (no change at all for 12 samples = 60 s on `temp`/`hum`, 60 samples = 300 s on `light`/`soil`; config `ai.stuck_window_fast` / `ai.stuck_window`), `fan_ineffective` (fan on for 5 min
but temperature not falling), `node_offline` (LWT or no data for 30 s), `threshold` (T > max_temp,
soil < min_soil). Each event: SQLite row + CoreIOT telemetry on the gateway device + an anomaly
score 0–1 for the dashboard.

## 8. OTA design (T14)

1. Build the new firmware, compute SHA-256 (`tools/fw_info.py`).
2. Host it: copy the `.bin` to `gateway/firmware/` (served at `http://<gateway>:8080/fw/<file>`) or
   a GitHub release.
3. CoreIOT → OTA updates → new package, "Use external URL", title `gh-sensor`, version `1.1.0`.
   Assign it to the device (or the GH Sensor profile). CoreIOT sets the shared attributes
   `fw_title`, `fw_version`, `fw_url`, … on the device.
4. Gateway receives the attribute update on `v1/gateway/attributes`, forwards it to
   `gh/gh-sensor-01/attr`.
5. Node compares `fw_version` with its own; if newer it reports `fw_state` = DOWNLOADING →
   DOWNLOADED → VERIFIED → UPDATING, streams the image with `HTTPClient` into `Update`, checks
   SHA-256, reboots and reports `UPDATED` with `current_fw_version`, or `FAILED` with `fw_error`.
   These are the keys the CoreIOT OTA widgets show.

## 9. Security and configuration

Wi-Fi credentials and the gateway token never go into git: `firmware/*/include/secrets.h` and
`gateway/.env` are git-ignored, with `*.example` templates committed.
