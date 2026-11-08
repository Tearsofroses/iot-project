# CoreIOT setup (T11, T12, T13, T14, T15)

CoreIOT is ThingsBoard (https://app.coreiot.io). Menu names below are the ThingsBoard 3.x ones;
CoreIOT may translate some. Take a screenshot of every finished step for the report (evidence).

## 1. Gateway device (T15)

1. Entities → Devices → **+** → name `gh-gateway`, tick **Is gateway**, profile `default`
   (or create a profile `GH Gateway`). Save.
2. Open it → **Copy access token** → put it in `gateway/.env` as `COREIOT_GATEWAY_TOKEN=…`.
3. Start the gateway (`greenhouse-gw`). When a node comes online the gateway sends
   `v1/gateway/connect`, and CoreIOT creates `gh-sensor-01` / `gh-relay-01` itself with the
   profiles `GH Sensor` / `GH Relay`. Their "Relations" tab shows "Created by gh-gateway".
   Evidence: device list with the three devices, gateway "Latest telemetry" tab.

## 2. Device profiles (templates, T11)

Profiles are created automatically by the first connect; then edit them:

- `GH Sensor`: Alarm rules (§5), OTA package (§6), and default shared attributes are set per
  device (Attributes tab → Shared → add `max_temp = 35`, `min_soil = 20`, `interval_ms = 2000`).
  The gateway forwards every change to the node (`gh/<node>/attr`) and to its own AI thresholds.
- `GH Relay`: nothing special.

Relation for the rule chain: open `gh-sensor-01` → Relations → **+** → direction "From",
type `Controls`, to device `gh-relay-01`.

## 3. Dashboard "Smart Greenhouse" (T11)

Dashboards → **+** → "Smart Greenhouse". Entity aliases:
`sensor` = single entity gh-sensor-01, `relay` = single entity gh-relay-01,
`gateway` = single entity gh-gateway, `all` = device type GH Sensor + GH Relay.

| Widget (bundle) | Alias / keys | Notes |
|---|---|---|
| Analogue gauges → Temperature gauge | sensor: `temp` | |
| Digital gauges → Simple gauge ×3 | sensor: `hum`, `light`, `soil` | units % |
| Charts → Time series line chart | sensor: `temp`, `hum`, `light`, `soil` | last 1 h |
| Charts → Time series bar chart | sensor: `ai_fan`, `ai_mist`, `ai_light` | TinyML scores |
| Control widgets → Switch control ×4 | relay; RPC set method `setRelay`, params `{"ch":1,"on":value}`; get method `getState`, value parse `return data.r1 == 1;` | one per relay ch 1–4 |
| Control widgets → Switch control | relay; set `setMode`, params `{"mode": value ? "AUTO" : "MANUAL"}`; parse `return data.mode == "AUTO";` | AUTO/MANUAL |
| Cards → Entities table | all: `current_fw_version`, `rssi`, `active` | node health |
| Alarm widgets → Alarms table | all + gateway | §5 |
| Cards → Timeseries table | gateway: `event`, `event_severity`, `event_node`, `event_message` | AI events (T09) |
| Analogue gauges → Radial gauge | gateway: `anomaly_score` | 0–1 |
| Firmware → OTA update widget (if available) | sensor | shows `fw_state` |

Make the dashboard public (Dashboards → share → Make public) and put the link in the report.

## 4. RuleChain "Greenhouse control" (T12)

Rule chains → **+** → "Greenhouse control". Nodes:

1. **Input** → **Message type switch**.
2. `Post telemetry` → **Script filter** "is sensor":
   `return metadata.deviceType == "GH Sensor";`
3. True → **Originator attributes** (enrichment): shared attributes `max_temp,min_soil`
   (they appear as `metadata.shared_max_temp`, `metadata.shared_min_soil`).
4. → **Script (transform)** "decide" (TBEL):

   ```js
   var maxT = parseFloat(metadata.shared_max_temp != null ? metadata.shared_max_temp : 35);
   var minS = parseFloat(metadata.shared_min_soil != null ? metadata.shared_min_soil : 20);
   var rpc = null;
   if (msg.temp != null && msg.temp > maxT) {
     rpc = {method: "setRelay", params: {ch: 1, on: true}};
   } else if (msg.soil != null && msg.soil < minS) {
     rpc = {method: "setRelay", params: {ch: 2, on: true}};
   } else if (msg.temp != null && msg.temp < maxT - 3 && metadata.ss_emergency == "true") {
     rpc = {method: "setMode", params: {mode: "AUTO"}};
   }
   if (rpc == null) { return {msg: {}, metadata: metadata, msgType: "NO_ACTION"}; }
   return {msg: rpc, metadata: metadata, msgType: "RPC_CALL_FROM_SERVER_TO_DEVICE"};
   ```

5. → **Message type filter** `RPC_CALL_FROM_SERVER_TO_DEVICE` → **Change originator**: source
   "Related entity", direction From, relation type `Controls`, entity type Device
   (now the originator is `gh-relay-01`) → **rpc call request** (timeout 10 s).
6. Optional "remember the emergency": after the change-originator node add **Save attributes**
   (server scope) with a small transform that writes `{"emergency": msg.method == "setRelay"}` on
   the sensor, and add `emergency` (server scope → `metadata.ss_emergency`) to step 3.
7. Keep the default chain behaviour: from the Input also go to **Save timeseries** and
   **Save attributes** (copy them from the Root rule chain), otherwise telemetry is not stored.
8. Profile `GH Sensor` → Rule chain = "Greenhouse control".

Gateway AI events: the gateway device posts `event`, `event_severity`, … In the root chain add
**Script filter** `return msg.event != null && msg.event_severity == "critical";` →
**Create alarm** (type = `${event}` via the "Use message alarm data" option off; alarm type
"Gateway AI event", severity CRITICAL, details from `msg`).

Demo: raise `max_temp` on the device to below the room temperature (e.g. 25) → within one
telemetry period the fan relay clicks on, the relay node shows MANUAL; set it back to 35 → the
relay returns to AUTO. Screenshot the rule chain with "Debug mode" events.

## 5. Alarms and notifications (T13)

Device profile `GH Sensor` → Alarm rules → **Add alarm rule**:

| Alarm type | Create condition | Clear condition | Severity |
|---|---|---|---|
| High temperature | `temp` > 35, duration 30 s (or use the dynamic value: shared attribute `max_temp`) | `temp` < 33 | CRITICAL |
| Dry soil | `soil` < 20 | `soil` > 25 | MAJOR |
| Sensor node quiet | — use "Inactivity" (device profile → inactivity timeout 60 s) | | WARNING |

Notification center → Rules → **+**: trigger "Alarm", alarm types `High temperature`,
`Dry soil`, `Gateway AI event`, delivery method **Email** (and **Web**; add Telegram/Slack
if your CoreIOT tenant has them), recipients = your user. Evidence: the email / bell
notification with timestamp next to the gateway log line of the same reading.

## 6. OTA update (T14)

1. Bump `FW_VERSION` in `firmware/sensor_node/include/config.h` (e.g. `1.1.0`), `pio run`.
2. `python tools/fw_info.py firmware/sensor_node/.pio/build/yolo_uno/firmware.bin`
   → size + SHA-256. Copy the `.bin` to `gateway/firmware/gh-sensor-1.1.0.bin` (the gateway's
   Firmware tab shows the same checksum and the URL).
3. CoreIOT → Advanced features → OTA updates → **+**: title `gh-sensor`, version `1.1.0`,
   profile `GH Sensor`, type Firmware, **Use external URL** =
   `http://<gateway-LAN-IP>:8080/fw/gh-sensor-1.1.0.bin`, checksum algorithm SHA256 + checksum.
   (If your CoreIOT only allows file upload, upload it and set shared attribute `fw_url` by hand
   on the device to the gateway URL; the node only needs the `fw_*` shared attributes.)
4. Assign: device `gh-sensor-01` → Details → Firmware = gh-sensor 1.1.0 (or on the profile).
5. Watch: gateway log "attributes gh-sensor-01", node Serial `OTA DOWNLOADING…VERIFIED…UPDATING`,
   reboot, `UPDATED`, dashboard `current_fw_version = 1.1.0`. Record this for the video.
6. Negative test for the report: wrong checksum → `fw_state = FAILED`, `fw_error = checksum
   mismatch`, node keeps running 1.0.0.
