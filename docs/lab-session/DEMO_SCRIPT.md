# Demo video script and photo checklist

For the three of us (A = sensor node and TinyML, B = relay node, ESP-NOW and OTA,
C = gateway and CoreIOT). Evidence IDs (E01 ...) are the ones in
[LAB_SESSION.md](LAB_SESSION.md) Part 4.

What the course asks for (Project Announcement §4): a **5 to 10 minute video showing each
claimed feature working in practice**, with the link in the report. An element only earns
points with evidence, so every T-code we claim must be visible on screen, and the narration
should say the code out loud. Each member narrates their own part: the oral exam checks that
each of us can explain our own work.

## Part 1: Photo checklist (hardware as built on 2026-12-06)

Take each photo in good light, from straight above or straight on, with the labels readable.
Take two or three and keep the sharpest.

| # | Photo | What must be readable | ID / report place |
|---|---|---|---|
| 1 | Sensor node wiring, close-up | DHT20 on the SCL/SDA/3.3/G header, LCD on Grove I2C2, light sensor AO on A0, the A1 wire standing in for the soil probe | E03, §3.1 |
| 2 | LCD close-up | `T.. H.. L..` on line 1, `S.. ---- AUT` on line 2 | E05, §3.2.1 |
| 3 | Relay module, input side | Labels `DC+ DC- IN1..IN4` with their wires, jumpers S1 to S4 on **High + Com**, `PWR` LED lit | E07, §3.1 |
| 4 | Relay module, output side | Fan on **NO1 / COM1** (`NO2 COM2 NC2 NO1 COM1 NC1` labels visible) | E07 |
| 5 | Relay ESP32-S3 board | Wires on GPIO 4, 5, 6, 7 and GND, USB cable in the **COM** port | E07 |
| 6 | YoloUNO bottom header (G / 5V / S) | Module DC+ and fan COM1 on the **5V** row, fan black on the **G** row | §3.1 (explains the power fix, see below) |
| 7 | Fan running with `LED1` lit | Short 5 s clip is better than a photo | E07, video |
| 8 | Whole prototype from above | Both boards, sensors, relay module, fan, all in one frame | **E09 `hardware_photo.jpg` = Figure 3.1** |
| 9 | Team with the prototype | optional | E34, video intro |

Screenshots (laptop, not phone camera):

| # | Screenshot | ID |
|---|---|---|
| 10 | Sensor Serial: boot lines + a few `AI fan ... (... us ...)` lines | E04 |
| 11 | Relay Serial: BOOT press `R1 -> OFF`, `mode -> MANUAL`, hold `mode -> AUTO` | E08 |
| 12 | Both Serial monitors side by side: AI decision and `R1 -> ON` | E13 |
| 13 | Node web page on laptop and on phone (`http://10.99.164.3`) | E14 (Figure 3.2), E15 |
| 14 | Gateway Overview, Control tab, an event with its snapshot | E16, E17, E18 (Figures 3.4, 3.5, 3.8) |
| 15 | CoreIOT device list, dashboard, rule chain, alarm, alarm e-mail | E21, E23, E26, E28, E29 |
| 16 | OTA: UPDATED 1.1.0, Serial log, wrong-checksum FAILED | E31, E32, E33 |

**Hardware differs from the report draft. Photograph it and mention it in §3.1:** the relay node
is an ESP32-S3 board (YD-ESP32-S3, N8R2) driving an external 4-channel relay module, not the
YD-ESP32-C3 relay board. The module and the fan are powered from the YoloUNO's 5 V header,
because the ESP32-S3 board's `5Vin` pin cannot supply the relay coil (it collapsed as soon as a
relay switched on).

## Part 2: Before you press record

- [ ] Hotspot on (2.4 GHz). Laptop on the hotspot, IP still `10.99.164.232`. Turn off
      auto-connect to other networks: `nmcli connection modify HCMUT-MEETING connection.autoconnect no`.
- [ ] Mosquitto and `uv run greenhouse-gw` running (cloud on). Both nodes online at <http://localhost:8080>.
- [ ] Relay node in **AUTO** (hold BOOT 2 s). Fan running (room above 30 °C) or stopped.
- [ ] Browser tabs in this order: gateway UI, node web page, CoreIOT device list, CoreIOT
      dashboard, CoreIOT rule chain, e-mail inbox.
- [ ] Two Serial monitors open side by side, large font (`pio device monitor -f time`).
- [ ] Screen recorder on the laptop (OBS or GNOME screen recorder) and a phone on a stand
      filming the hardware. Clap once at the start of both recordings so you can sync them.
- [ ] Props: hair dryer (or hand), cold can in a plastic bag, a jumper wire for A1.
- [ ] OTA prepared: 1.1.0 build in `gateway/firmware/`, package created on CoreIOT but **not
      yet assigned**.
- [ ] Each scene below has been tried once without recording. If a scene fails, leave it out
      of the video and out of the self-assessment table rather than faking it.

## Part 3: Shooting script (about 9 minutes)

Each scene says what to film, what to do, and what to say. The spoken lines are suggestions;
say them in your own words, in English or Vietnamese, but keep the T-codes.

### Scene 1 (0:00 to 0:40). Introduction (any member)

- **Show:** title slide, then the architecture figure (report Figure 2.1).
- **Say:** "This is our smart mini-greenhouse. A YoloUNO sensor node runs a TinyML model and
  controls a relay node directly over ESP-NOW. A Python gateway on the laptop bridges both nodes
  to CoreIOT. The loop keeps working when the gateway or the internet is gone. We claim T04 to
  T15 and N06; the codes appear on screen as we show each one."

### Scene 2 (0:40 to 1:20). Hardware tour (A, then B)

- **Show (phone):** slow pan over the prototype, then the LCD close-up.
- **A says:** "The sensor node reads a DHT20 over I2C, a light sensor on A0 and soil moisture on
  A1. The LCD shows temperature, humidity, light, soil and the relay mode."
- **B says:** "The relay node is an ESP32-S3 driving four relays: fan, mist pump, grow light and
  alarm. The fan is on relay 1."

### Scene 3 (1:20 to 2:40). TinyML decides, ESP-NOW switches the fan (A, then B). **T04, T06**

- **Show:** split screen, phone video of the DHT20 and fan + both Serial monitors.
- **Do:** start with the fan **on** (room above 30 °C). Hold the cold can near the DHT20 until
  the LCD shows about 28.5 °C: the relay clicks off. Remove the can and warm the sensor with the
  hair dryer on low from 30 cm: at about 30 °C the relay clicks on.
- **A says:** "Every two seconds the model takes temperature, humidity, light and soil and
  outputs three scores. It runs in about 170 microseconds on the ESP32-S3. Above 0.6 the fan is
  wanted, below 0.4 it is not; the gap stops the relay from chattering. That is T04."
- **B says:** "The decision goes straight to the relay node over ESP-NOW, without the router or
  the gateway. Here the relay switches about a second after the score crosses. That is T06."
- **Note the mm:ss** where the fan starts: it goes into the self-assessment table for T04 and T06.

### Scene 4 (2:40 to 3:30). Router off, the loop still works (B, C). **T06**

- **Show:** the phone screen with the hotspot switched **off**, then the hardware.
- **Do:** C switches the hotspot off. B presses reset on both boards (with no access point
  they start on channel 1). Repeat the cold/warm test.
- **B says:** "The hotspot is off, so there is no Wi-Fi, no gateway and no cloud. The sensor
  node and the relay node still talk over ESP-NOW and the fan still follows the model."
- **Note the mm:ss** for T06 (router off). Hotspot back on afterwards, wait until both nodes
  are online in the gateway UI.

### Scene 5 (3:30 to 4:10). On-device web page (A). **T07**

- **Show:** phone browser at `http://10.99.164.3`, then the same page on the laptop.
- **Do:** show the live values and AI scores, switch relay 1 from the page, show the relay
  clicking.
- **A says:** "The sensor node serves its own web page, so you can watch and control the
  greenhouse from a phone on the same Wi-Fi, without any server. The switch goes over ESP-NOW
  too. That is T07."

### Scene 6 (4:10 to 5:10). Local gateway UI (C, then A). **T08, T10, T05**

- **Show:** <http://localhost:8080>: Overview, Control, Data tab.
- **Do:** Overview with both nodes online; Control tab, switch relay 2 and show the relay
  node goes to MANUAL, then back to AUTO; Data tab, show the recording and training controls.
- **C says:** "The gateway on this laptop collects both nodes over MQTT, sends everything to
  CoreIOT and passes CoreIOT's commands back to the nodes. That is T08. This page is its local
  monitoring and control interface, T10."
- **A says:** "From the Data tab we can record labelled data and start training; the script
  exports the model as a C array for the firmware. That is our TinyML tooling, T05. The model
  on the board was trained on synthetic data, as the report explains."

### Scene 7 (5:10 to 6:50). CoreIOT (C). **T15, T11, T12, T13**

- **T15 (show device list):** "Only the gateway device was created by hand. `gh-sensor-01` and
  `gh-relay-01` were created automatically by our gateway and stay in sync with it."
- **T11 (show dashboard, then the phone camera on the relay):** flip the fan switch on the
  dashboard; the relay clicks. "This dashboard is built from device profiles. The switch sends
  an RPC through CoreIOT and our gateway to the relay node."
- **T12 (show rule chain):** lower `max_temp` below room temperature; the rule chain switches
  the fan on and the relay node goes to MANUAL. "This rule chain is the cloud's safety rule: if
  it gets too hot it overrides the local decision."
- **T13 (show alarm table, then the e-mail on the phone):** "When the temperature passes the
  threshold CoreIOT raises an alarm and sends this e-mail." Set `max_temp` back afterwards.

### Scene 8 (6:50 to 7:40). Gateway AI events (C). **T09, N06**

- **Show:** gateway Events tab, then the same event on CoreIOT.
- **Do:** unplug the **relay** node's USB (not the YoloUNO: it powers the relay module and the
  fan); within a few seconds a `node_offline` event appears. Open it to show the 10-minute data
  snapshot. Plug it back in (`node_online`). The `sensor_stuck` event for soil (the A1 wire
  reads a constant 100 %) is a second real example to show.
- **C says:** "The gateway runs its own anomaly detection: spikes, a stuck sensor, a fan that
  does not cool, a node going offline. Each event is stored with a snapshot of the data before
  it and sent to CoreIOT. That is T09, and the event dashboard is N06."

### Scene 9 (7:40 to 8:50). OTA update (B). **T14**

- **Show:** CoreIOT OTA page, the dashboard's firmware widget, and the sensor node's Serial.
- **Package (built 2026-12-06):** URL `http://10.99.164.232:8080/fw/gh-sensor-1.1.0.bin`, SHA-256
  `51eb26e05732b2cb969fd56281d04dd3c2e796dfba458b1de3a555b3b545f72e`, 1246416 bytes. Rebuild it if the
  sensor firmware changes (bump `FW_VERSION`, `pio run`, `python tools/fw_info.py`).
- **Do:** assign package 1.1.0 to `gh-sensor-01`; let the states run DOWNLOADING → DOWNLOADED
  → VERIFIED → UPDATING → UPDATED; show `current_fw_version` 1.1.0 and the reboot in Serial.
- **B says:** "CoreIOT tells the node a new firmware exists. The node downloads it from the
  gateway, checks the SHA-256, installs it and reboots. If the new firmware does not reach the
  gateway within two minutes it rolls back. That is T14."
- **Note the mm:ss** for T14. Cut the waiting time if it is long, but keep the state changes.

### Scene 10 (8:50 to 9:15). Wrap-up (any member)

- **Show:** the whole prototype running, fan on.
- **Say:** "That is every element we claim: TinyML and ESP-NOW on the devices, a gateway with
  its own AI and UI, and CoreIOT for the dashboard, rules, alerts and OTA. The code, the report
  and these logs are on GitHub."

## Part 4: After recording

1. Write the mm:ss of Scenes 3 (T04, T06), 4 (T06 router off) and 9 (T14) into the
   self-assessment table in `report/chapters/00-front.tex`.
2. Upload the video (unlisted is fine), put the link in `\VideoURL` in `report/meta.tex`.
3. Check the video is under 10 minutes and every claimed T-code appears on screen.
