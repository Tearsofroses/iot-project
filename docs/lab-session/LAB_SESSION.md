---
title: "Lab session script: assemble, test and collect evidence"
subtitle: "Smart mini-greenhouse (CO3037 course project, class CC02)"
date: "December 2026"
---

# How to use this script

We have **one lab session** to assemble both boards, test every technology element, and come
home with every photo, screenshot, log and video clip the report and the demo video need.
This script is the order of work for that session. Follow it top to bottom.

- Every step says **who** does it, **what** to do, the **check** that proves it worked, and the
  **evidence** to capture (📸). Each piece of evidence has an ID (E01, E02, ...) and a file name.
  The master list in Part 4 maps every ID to the report section or figure it fills.
- Part 5 has **copy-paste prompts for an AI coding agent** (Claude Code, Copilot, Cursor ...)
  for every step that needs code or a fix. Each prompt names the files and the "done when" check,
  so the agent does not need extra context. The same prompts are in this file on GitHub
  (`docs/lab-session/LAB_SESSION.md`), which is easier to copy from than the PDF.
- Technical detail (pins, wiring, troubleshooting) is in `docs/hardware/WALKTHROUGH.md` and
  CoreIOT clicks are in `docs/coreiot/SETUP.md`. This script points to their sections (WT §n,
  SETUP §n) instead of repeating them.

## Roles

| Code | Member | Owns | Report tasks (Task Assignment Table) |
|---|---|---|---|
| **A** | Nguyễn Duy Thành (2353101) | Sensor node (YoloUNO), TinyML, on-device web server | T04, T05, T07 |
| **B** | Châu Kiến Toàn (2353192) | Relay node, ESP-NOW link, OTA, wiring | T06, T14 |
| **C** | Nguyễn Anh Thy (2353169) | Gateway PC, Mosquitto, CoreIOT dashboard, RuleChain, alarms | T08 to T13, T15, N06 |

**Photographer rule:** whoever is *not* typing at that moment takes the photo. Use one shared
phone album or Drive folder named `lab-evidence`, and name files with the evidence ID as you go
(`E07_relay_board.jpg`), so nothing gets lost or mixed up.

**Commit rule:** each member commits their own fixes from their own GitHub account, on a branch,
and merges by pull request. The course checks that the commit history matches the Task
Assignment Table.

# Part 1: Before the lab (homework, each member at home)

Doing this at home saves about two hours in the lab. Nothing here needs the hardware.

| # | Who | Task | Done when |
|---|---|---|---|
| P1 | All | Install VS Code + PlatformIO, Git, Python ≥ 3.10 with `uv`; clone the repo | `git pull` works |
| P2 | A | **Make the sensor firmware compile** (it has never been compiled): copy `boards/yolo_uno.json` from the course starter repo, `pio run` in `firmware/sensor_node`, fix errors. *Prompt 0.1* | `pio run` ends with SUCCESS |
| P3 | B | Same for `firmware/relay_node`. *Prompt 0.1* | `pio run` ends with SUCCESS |
| P4 | C | `cd gateway && uv sync --extra dev && uv run pytest` (23 pass). Run `uv run greenhouse-sim` + `uv run greenhouse-gw --no-cloud` and open <http://localhost:8080> | UI shows simulated nodes |
| P5 | C | Create the CoreIOT account, the `gh-gateway` device (Is gateway ticked) and copy its token into `gateway/.env` (SETUP §1) | token saved |
| P6 | C | Install Mosquitto on the gateway laptop and open port 1883 in the firewall (WT §7.1) | `mosquitto -v` runs |
| P7 | B | Optional but useful: measurement support (plan item 2.1, *Prompt 2.1*), so ESP-NOW latency and loss are logged automatically | builds |
| P8 | A | Optional: print the raw soil ADC and a fixed-format Serial line (plan items 1.4, *Prompt 1.4*) | builds |
| P9 | All | Charge phones and the laptop; bring a power bank, a hair dryer (or hot-water cup), a glass of water, tape | packed |

**Bring to the lab** (WT §0): YoloUNO + data USB-C cable, YD-ESP32-C3 relay board + cable,
DHT20, LCD 16×2 I2C, light sensor, capacitive soil sensor, Grove cables/jumpers, 5 V fan,
5 V pump (or LED stand-in), LED strip, buzzer, separate 5 V supply for the loads, a 2.4 GHz
hotspot that one member can switch off on demand (needed for the router-off test), small
screwdriver for relay terminals.

**Safety:** 5 V loads only. No 220 V in the lab.

# Part 2: Run sheet (about 4 hours)

| Time | Step | A (sensor) | B (relay) | C (gateway, cloud) |
|---|---|---|---|---|
| 0:00 to 0:15 | 1 Setup | Unpack, hotspot on | Unpack | Laptop, Mosquitto, gateway running |
| 0:15 to 0:45 | 2 Sensor node | Wire + flash + calibrate | Photographer | Start CoreIOT dashboard build |
| 0:45 to 1:15 | 3 Relay node | Photographer | Wire loads + flash | Continue dashboard |
| 1:15 to 1:45 | 4 ESP-NOW + web server | Web server screenshots | Router-off test | Films the clips |
| 1:45 to 2:15 | 5 Gateway with real data | Data recording (TinyML) | Helps record | Gateway screenshots |
| 2:15 to 3:00 | 6 CoreIOT | Watches Serial | Presses buttons | Dashboard, RuleChain, alarm |
| 3:00 to 3:25 | 7 OTA | Builds 1.1.0 | Runs OTA, times it | Uploads package |
| 3:25 to 3:50 | 8 Measurements | TinyML timing | ESP-NOW loss/latency | Cloud and RPC latency |
| 3:50 to 4:00 | 9 Wrap-up | Final photos, check the evidence list (Part 4), pack | | |

If something breaks, **do not stop the whole group**: the owner fixes it (with the AI prompt for
that step) while the others continue with the next step that does not depend on it. Steps 5 and
6 only need the gateway and one node online.

# Part 3: Step by step

## Step 1. Setup (all, 15 min)

1. **C** starts the hotspot (2.4 GHz, note SSID, password and channel), connects the laptop and
   notes its IP (`ipconfig` / `ip addr`). Everyone writes the IP into `include/secrets.h` of
   both firmware projects.
2. **C** starts Mosquitto (`mosquitto -v -c mosquitto.conf`) and the gateway with the cloud on:
   `cd gateway && uv run greenhouse-gw` (without `--no-cloud`).
3. 📸 **E01** `E01_parts.jpg`: all parts laid out on the bench before wiring (used for the
   hardware list, report §2.6).
4. Write down the test environment for report §4.1: laptop OS, CPU, Python version
   (`python --version`), hotspot/router model. **E02** `E02_environment.txt`.

## Step 2. Sensor node: wire, flash, calibrate (A, 30 min) — T04, T07

1. Wire with USB **unplugged** (WT §2): DHT20 on I2C1, LCD on I2C2, light on A0, soil on A1,
   all sensors on 3.3 V.
2. 📸 **E03** `E03_sensor_wiring.jpg`: close-up of the wiring, labels visible.
3. Flash and open the monitor (WT §3): `pio run -t upload && pio device monitor`.
   - If the LCD stays blank, run an I2C scan (*Prompt 1.1*) and set `LCD_ADDR`.
4. **Check:** Serial shows Wi-Fi ok, `ESP-NOW ready`, `TFLM ready`, `Web server: ...`; LCD shows
   `T.. H.. L..`. Breathe on the DHT20: humidity rises. Cover the light sensor: L drops.
5. 📸 **E04** `E04_sensor_serial.png`: Serial monitor screenshot with the boot lines and a few
   `AI fan ... (... us ...)` lines (report §3.5.3, T04 evidence).
6. 📸 **E05** `E05_lcd.jpg`: LCD close-up with live values.
7. Calibrate soil (WT §3 "Calibrate"): raw value in air → `SOIL_RAW_DRY`, in water →
   `SOIL_RAW_WET`; light inversion if needed. Re-flash. Write the raw numbers down in
   **E06** `E06_calibration.txt`.
8. Commit `config.h` changes (A's account): `git commit -m "Calibrate soil and light"`.

## Step 3. Relay node: wire loads, flash (B, 30 min) — T06 prep

1. Power **off**. Wire loads on NO contacts (WT §4): R1 fan, R2 pump/LED, R3 LED strip,
   R4 buzzer, all on the separate 5 V supply.
2. 📸 **E07** `E07_relay_board.jpg`: relay board with the four loads connected.
3. Flash and monitor (WT §5). If Serial is silent, remove `ARDUINO_USB_CDC_ON_BOOT` (*Prompt 1.1*).
4. **Check:** each button clicks its relay and prints `Rn -> ON`; hold button 1 for 2 s: AUTO.
   If a relay is inverted, set `RELAY_ON_LEVEL LOW`.
5. 📸 **E08** `E08_relay_serial.png`: Serial screenshot of the button presses.
6. Put both boards side by side as they will appear in the demo.
   📸 **E09** `hardware_photo.jpg` (**report Figure 3.1, "Assembled prototype"**): whole
   prototype from above, good light, both boards, sensors and loads visible. Take three and keep
   the best.

## Step 4. ESP-NOW control loop and on-device web server (B leads, 30 min) — T06, T07

**Start a screen recording on the laptop and film with a phone for the whole step.** The demo
video needs these clips, and the report table needs the timestamps.

1. Relay node in AUTO. Warm the DHT20 (hair dryer on low at 30 cm, or hand).
   **Check:** `AI fan` passes 0.6, NeoPixel turns amber, R1 (fan) switches on within a second.
   Remove the heat: R1 off once the score falls below 0.4.
2. 🎥 **E10** `E10_espnow_heat.mp4`: phone clip showing the hair dryer, LCD and the fan starting.
   Note the time in the clip where the fan starts (needed for "video mm:ss" of T04 and T06).
3. Soil probe in air → R2 on. Cover the light sensor → R3 on. 🎥 **E11** `E11_soil_light.mp4`.
4. **Router-off test (most important T06 evidence):** C switches the hotspot off, B presses
   reset on both boards. Repeat the heat test. Keep it running for 10 minutes (report §4.2,
   test 2). 🎥 **E12** `E12_router_off.mp4`: show the phone with the hotspot off, then the
   fan reacting.
5. 📸 **E13** `E13_espnow_serial.png`: both Serial monitors side by side showing DECISION sent
   and `R1 -> ON` with `millis()` (report §3.3 and test 1). If *Prompt 2.1* was done, the
   telemetry also has `espnow_rtt_ms`.
6. Hotspot back on. A opens `http://gh-sensor-01.local` (or the IP from Serial) on a phone and
   on the laptop. Toggle a relay from the page.
7. 📸 **E14** `node_web.png` (**report Figure 3.2, "On-device web page"**): laptop browser
   screenshot of the page with live values. 📸 **E15** `E15_web_phone.png`: same on the
   phone.

## Step 5. Gateway with real hardware (C leads, 30 min) — T08, T09, T10, N06, T05

1. **Check:** `mosquitto_sub -t 'gh/#' -v` shows telemetry from both nodes. Gateway Overview
   shows both nodes online with real values.
2. 📸 **E16** `gateway_overview.png` (**report Figure 3.4**, replaces the simulator
   screenshot; save into `docs/img/`). 📸 **E17** `gateway_control.png` (**Figure 3.5**): Control
   tab, switch a relay and show it changed (relay goes MANUAL).
3. Gateway AI events (T09): unplug the sensor node USB for 40 s → `node_offline` event; plug it
   back. Then heat the DHT20 quickly → `spike` event. Click the event to open its snapshot chart.
   📸 **E18** `gateway_event.png` (**Figure 3.8**, N06). Note the time from unplugging to the
   event (report test 10).
4. TinyML data recording (T05, A): Data tab → choose labels → Record. Record each situation
   for at least 15 minutes if time allows (otherwise at least 5): **hot** (hair dryer, label fan),
   **dry** (probe in air, label mist), **dark** (cover the sensor, label light), **normal**.
   Download the CSV into `ml/data/`. 📸 **E19** `E19_data_tab.png`: Data tab while recording.
   Write the row counts per class in **E20** `E20_dataset.txt` (report §3.5.1).
5. Retraining is done at home after the lab (*Prompt 3.2*), not in the session.

## Step 6. CoreIOT (C leads, 45 min) — T11, T12, T13, T15

Follow SETUP §1 to §5. Most of the dashboard can be built during steps 2 to 5 with live data.

1. **T15:** Devices list shows `gh-gateway`, `gh-sensor-01`, `gh-relay-01`; the children's
   Relations tab shows "Created by gh-gateway".
   📸 **E21** `coreiot_devices.png` (**report Figure 3.3**). 📸 **E22**
   `E22_gw_telemetry.png`: gateway "Latest telemetry" tab.
2. **T11:** dashboard "Smart Greenhouse" with gauges, charts, TinyML scores, four relay switches,
   AUTO/MANUAL switch, alarm table. Toggle a relay from the dashboard and film the relay clicking.
   📸 **E23** `coreiot_dashboard.png` (**Figure 3.6**), full screen, real data on the charts.
   🎥 **E24** `E24_dashboard_rpc.mp4`: click on the dashboard switch → relay click (test 7).
   Make the dashboard public and copy the link (**E25**, goes into Submission Information).
3. **T12:** RuleChain "Greenhouse control". 📸 **E26** `coreiot_rulechain.png` (**Figure 3.7**),
   whole chain visible, zoom so node names are readable. Then trigger it: set `max_temp` lower
   than the room temperature → relay node goes to MANUAL with the fan on. 📸 **E27**
   `E27_rule_debug.png`: a rule node's debug events showing the RPC.
4. **T13:** alarm rule T > 35 °C (or temporarily T > room + 2 °C) with e-mail. Heat the sensor.
   📸 **E28** `E28_alarm_table.png`: alarm on the dashboard. 📸 **E29** `E29_alarm_email.png`:
   the e-mail on the phone, with its time. Note threshold-crossed time and e-mail time (test 8).
5. Export the dashboard and rule chain JSON into `docs/coreiot/export/` and commit them (C).

## Step 7. OTA firmware update (B leads, 25 min) — T14

1. A sets `FW_VERSION "1.1.0"` in `firmware/sensor_node/include/config.h` and builds.
2. B runs `python tools/fw_info.py firmware/sensor_node/.pio/build/yolo_uno/firmware.bin`, copies
   the `.bin` into `gateway/firmware/`.
3. C creates the OTA package on CoreIOT (SETUP §6, external URL
   `http://<gateway-ip>:8080/fw/firmware.bin`, SHA-256) and assigns it to `gh-sensor-01`.
4. **Start screen recording + stopwatch at "Assign".** Watch `fw_state` go DOWNLOADING →
   DOWNLOADED → VERIFIED → UPDATING → UPDATED, and `current_fw_version` = 1.1.0.
   🎥 **E30** `E30_ota.mp4`. 📸 **E31** `E31_ota_updated.png`: OTA widget or attributes showing
   UPDATED and 1.1.0. 📸 **E32** `E32_ota_serial.png`: Serial log of the update and reboot.
   Note the total time (test 9).
5. Negative test: package with a wrong checksum → FAILED, old firmware keeps running.
   📸 **E33** `E33_ota_failed.png`.

## Step 8. Measurements for Chapter 4 (all, 25 min)

Keep raw logs: save every Serial log and gateway log as text into `docs/measurements/`
(file names below) and commit them, so the numbers in the report can be checked.

| Test (report Table 4.1) | Who | How | Save as |
|---|---|---|---|
| 1 ESP-NOW reaction | B | 10 heat triggers, `millis()` of DECISION vs `R1 -> ON` (or `espnow_rtt_ms`) | `M1_espnow_latency.log` |
| 2 Router off | B | done in Step 4, note "yes/no for 10 min" | `M2_router_off.txt` |
| 3 ESP-NOW reliability | B | 1000 DECISIONs at 1 m, 5 m, through a wall; count STATE replies | `M3_espnow_loss.log` |
| 4 TinyML speed | A | mean/max `ai_us` over 100 runs, stack free | `M4_tinyml_timing.log` |
| 6 Cloud latency | C | gateway log time vs CoreIOT receive time, 10 samples | `M6_cloud_latency.csv` |
| 7 Dashboard RPC | C | from clip E24 (frame count) or stopwatch, 5 tries | `M7_rpc.txt` |
| 8 Alarm | C | from E29 | `M8_alarm.txt` |
| 9 OTA | B | from E30 | `M9_ota.txt` |
| 10 Gateway AI | C | from Step 5.3 | `M10_gateway_ai.txt` |
| 11 Gateway restart | C | stop and restart `greenhouse-gw`; children reconnect on CoreIOT; time it | `M11_gw_restart.txt` |

## Step 9. Wrap-up (all, 10 min)

1. Go through Part 4 and tick every evidence ID. Retake anything blurry now: the hardware will
   not be set up again.
2. 📸 **E34** `E34_team.jpg`: the three of us with the prototype (optional, for the video intro).
3. Upload everything to the shared folder before leaving.

# Part 4: Evidence checklist (maps to the report)

Where files go: names in **bold** replace a placeholder figure in the report. The
`gateway_*.png` files go into `docs/img/`, the other bold ones into `report/figures/`. Every
other file goes into `docs/evidence/` and is used in the video or for filling in numbers.
Clips go into the shared video folder, not the repo.

| ID | What | File | Report place | Who | ✓ |
|----|--------------|--------------------------|--------------------|----|--|
| E01 | Parts on the bench | `E01_parts.jpg` | §2.6 Hardware list (optional photo) | any | ☐ |
| E02 | Test environment | `E02_environment.txt` | §4.1 (laptop OS, CPU, Python, AP model) | C | ☐ |
| E03 | Sensor wiring close-up | `E03_sensor_wiring.jpg` | §3.1 | A | ☐ |
| E04 | Sensor Serial boot + AI lines | `E04_sensor_serial.png` | §3.5.3 Model Deployment (T04) | A | ☐ |
| E05 | LCD close-up | `E05_lcd.jpg` | §3.2.1, video | A | ☐ |
| E06 | Calibration numbers | `E06_calibration.txt` | §3.1 | A | ☐ |
| E07 | Relay board with loads | `E07_relay_board.jpg` | §3.1 | B | ☐ |
| E08 | Relay Serial button test | `E08_relay_serial.png` | §3.2.2 | B | ☐ |
| E09 | Assembled prototype | **`hardware_photo.jpg`** | **Figure 3.1** | any | ☐ |
| E10 | Clip: heat → fan | video | T04 and T06 "video mm:ss" in the self-assessment table | B | ☐ |
| E11 | Clip: soil and light | video | demo video | B | ☐ |
| E12 | Clip: router off, loop still works | video | T06 evidence, test 2 | B | ☐ |
| E13 | Both Serial monitors, ESP-NOW | `E13_espnow_serial.png` | §3.3, test 1 | B | ☐ |
| E14 | On-device web page (laptop) | **`node_web.png`** | **Figure 3.2**, T07 | A | ☐ |
| E15 | On-device web page (phone) | `E15_web_phone.png` | video | A | ☐ |
| E16 | Gateway Overview, real data | **`gateway_overview.png`** | **Figure 3.4**, T10 | C | ☐ |
| E17 | Gateway Control tab | **`gateway_control.png`** | **Figure 3.5** | C | ☐ |
| E18 | Gateway event + snapshot | **`gateway_event.png`** | **Figure 3.8**, T09, N06 | C | ☐ |
| E19 | Data tab recording | `E19_data_tab.png` | §3.5.1, T05 | A | ☐ |
| E20 | Row counts per class | `E20_dataset.txt` + CSV in `ml/data/` | §3.5.1, Table 3.3 | A | ☐ |
| E21 | CoreIOT device list | **`coreiot_devices.png`** | **Figure 3.3**, T15 | C | ☐ |
| E22 | Gateway latest telemetry | `E22_gw_telemetry.png` | T15 evidence | C | ☐ |
| E23 | CoreIOT dashboard | **`coreiot_dashboard.png`** | **Figure 3.6**, T11 | C | ☐ |
| E24 | Clip: dashboard switch → relay | video | T11, test 7 | C | ☐ |
| E25 | Public dashboard link | `\DashboardURL` in `meta.tex` | Submission Information | C | ☐ |
| E26 | RuleChain | **`coreiot_rulechain.png`** | **Figure 3.7**, T12 | C | ☐ |
| E27 | RuleChain debug events | `E27_rule_debug.png` | T12 evidence | C | ☐ |
| E28 | Alarm on dashboard | `E28_alarm_table.png` | T13 evidence | C | ☐ |
| E29 | Alarm e-mail | `E29_alarm_email.png` | T13 evidence, test 8 | C | ☐ |
| E30 | Clip: OTA | video | T14 "video mm:ss", test 9 | B | ☐ |
| E31 | OTA UPDATED 1.1.0 | `E31_ota_updated.png` | §3.6.3 (replaces its TODO) | B | ☐ |
| E32 | OTA Serial log | `E32_ota_serial.png` | §3.6.3 | B | ☐ |
| E33 | OTA wrong checksum FAILED | `E33_ota_failed.png` | test 9 | B | ☐ |
| E34 | Team photo | `E34_team.jpg` | video intro (optional) | any | ☐ |
| M1 to M11 | Measurement logs | `docs/measurements/` | Table 4.1 "Result" column | see Step 8 | ☐ |

**Video timestamps.** After editing the demo video, write the mm:ss where E10 (T04, T06),
E12 (T06 router off) and E30 (T14) appear into the self-assessment table in
`report/chapters/00-front.tex`.

# Part 5: Prompts for AI coding agents

How to use: open the repo in your agent (Claude Code, Copilot Chat in agent mode, Cursor),
make a branch first (`git switch -c <your-name>/<step>`), paste the prompt, review the diff,
build and test on the board yourself, then commit from **your own** account and open a PR.
Never let the agent push to `main`. Every prompt assumes the agent can read the repository.

## Before the lab

**Prompt 0.1 — make the firmware compile (A: sensor node, B: relay node)**

```text
You are working in the repository iot-project (smart mini-greenhouse, ESP32 + PlatformIO).
Goal: make firmware/<sensor_node|relay_node> compile with PlatformIO. It has never been compiled.
Context: read docs/DESIGN.md (section 5, hardware and pins), docs/IMPLEMENTATION_PLAN.md (phase 0) and firmware/<project>/platformio.ini first. The sensor node uses the board file boards/yolo_uno.json (YoloUNO ESP32-S3) and TensorFlowLite_ESP32 pinned at 1.0.0; the relay node is a YD-ESP32-C3-4IN4OUT. Shared packet definitions are in firmware/common/espnow_proto.h.
Steps: run `pio run` in the project folder, read every error, fix the code with the smallest change that keeps the design (do not remove features, do not change pins or the ESP-NOW packet layout), and run `pio run` again until it succeeds. For the sensor node also run `make -C firmware/sensor_node/test_host` and keep it passing.
Done when: `pio run` prints SUCCESS and the host tests pass. Summarise each fix in one line.
```

**Prompt 1.4 — fixed-format Serial line and raw ADC values (A)**

```text
In firmware/sensor_node, implement plan item 1.4 of docs/IMPLEMENTATION_PLAN.md: once per sensor cycle print exactly one CSV line to Serial:
ts,temp,hum,light,soil,soil_raw,light_raw,ai_fan,ai_mist,ai_light,ai_us,want
(ts = millis()). Add soil_raw and light_raw (raw analogRead values) so we can calibrate SOIL_RAW_DRY/SOIL_RAW_WET in include/config.h without editing code. Add a compile-time flag LOG_CSV (default 1) in config.h to turn the line off. Keep other log lines unchanged.
Done when: `pio run` succeeds and the host tests (make -C firmware/sensor_node/test_host) pass.
```

**Prompt 2.1 — ESP-NOW latency and loss measurement (B)**

```text
Implement plan item 2.1 of docs/IMPLEMENTATION_PLAN.md in the iot-project repo.
1. In firmware/common/espnow_proto.h add a field ack_seq to the STATE packet (the seq of the last DECISION the relay node applied) and bump GH_PROTO_VERSION.
2. In firmware/relay_node/src/main.cpp fill ack_seq when sending STATE.
3. In firmware/sensor_node/src/espnow_link.cpp record the send time of each DECISION by seq, compute the round-trip time when the matching STATE arrives, keep a rolling loss percentage over the last 100 DECISIONs, and publish espnow_rtt_ms and espnow_loss_pct in telemetry; also print them in the Serial log.
4. Add a debug command (Serial input "burst N") that sends N DECISIONs 50 ms apart and prints the number of STATE replies, for the 1000-packet reliability test.
5. Update the host test for the packet layout.
Done when: both projects build with `pio run` and the host tests pass. Do not change pins.
```

## During the lab (paste the exact error or log into the prompt)

**Prompt 1.1 — hardware bring-up fixes (A or B)**

```text
We are flashing firmware/<sensor_node|relay_node> on real hardware in the lab.
Symptom: <paste what happens and the Serial output>.
Known suspects from docs/hardware/WALKTHROUGH.md section 11 and plan item 1.1: LCD I2C address (0x21 vs 0x27), DHT20 on I2C SDA=GPIO11/SCL=GPIO12, light/soil must be ADC1 (GPIO1/GPIO2), relay polarity (RELAY_ON_LEVEL), and ARDUINO_USB_CDC_ON_BOOT on the C3 board.
First give me a 30-second test I can run to confirm the cause (for example a temporary I2C scan at boot printing every address found). Then make the minimal fix in include/config.h or platformio.ini. Do not refactor anything else. Tell me exactly what to re-flash.
```

**Prompt 2.4 — ESP-NOW keeps working when the router goes off (B)**

```text
In the iot-project repo, implement plan item 2.4 of docs/IMPLEMENTATION_PLAN.md.
Today both nodes fall back to Wi-Fi channel 1 only at boot. If the access point disappears while running, the sensor node's Wi-Fi reconnect scan can change channel and the relay node stops receiving DECISIONs. Change firmware/sensor_node/src/net.cpp and espnow_link.cpp (and the relay node if needed) so that: when Wi-Fi is lost for more than 10 s, both nodes lock the radio to channel 1 for ESP-NOW and keep the control loop working, and only rejoin the AP's channel when the AP is back (try reconnecting every 30 s without leaving the ESP-NOW channel for long). Log every channel change to Serial.
Done when: both projects build; describe the test: switch the hotspot off while running, heat the sensor, the fan relay still switches.
```

**Prompt 2.6 — gateway problems with the real CoreIOT (C)**

```text
The gateway in gateway/ (Python, ThingsBoard Gateway MQTT API, see gateway/src/greenhouse_gw/tb_gateway.py and hub.py) is now connected to the real app.coreiot.io instead of the test broker. Symptom: <paste the gateway log and what CoreIOT shows>.
Find the cause by comparing our payloads with https://thingsboard.io/docs/reference/gateway-mqtt-api/ (connect, telemetry, attributes request/response, RPC request/response). Fix the gateway with the smallest change, add or update a unit test in gateway/tests that reproduces the problem, and run `uv run pytest`. Done when: all tests pass and you tell me what to restart.
```

**Prompt 6.1 — CoreIOT RuleChain script (C)**

```text
Write the TBEL script for the "decide" Script transform node of our CoreIOT (ThingsBoard 3.x) rule chain, as described in docs/coreiot/SETUP.md section 4. Input: telemetry from device type "GH Sensor" with keys temp, hum, light, soil; metadata has shared_max_temp and shared_min_soil from the Originator attributes node. Output: an RPC message setRelay with params {"ch":1,"on":true} when temp > max_temp, {"ch":2,"on":true} when soil < min_soil, and setMode {"mode":"AUTO"} when temp < max_temp - 3. Return the message and the route (relation) names to use. Explain in two lines how to test it with the node's debug mode.
```

## After the lab

**Prompt 3.2 — retrain the TinyML model on recorded data (A)**

```text
In the iot-project repo, ml/data/ now contains CSV files we recorded in the lab with the gateway Data tab (columns temp,hum,light,soil,fan,mist,light_on). Implement phase 3 items 3.2 to 3.4 of docs/IMPLEMENTATION_PLAN.md:
1. ml/train.py: train on recorded + synthetic data (ml/synth.py) and also on recorded data only; write accuracy and F1 per output for both runs to ml/out/metrics.json.
2. Save plots to ml/out/: loss curve, accuracy curve, one confusion matrix per output (PNG, readable at 8 cm wide in a report).
3. Regenerate the model C array and firmware/sensor_node/test_host test vectors from the recorded test split; keep the host test passing.
Use the Python 3.11 TF 2.13 environment described in ml/requirements.txt.
Done when: training runs end to end, metrics.json and the PNGs exist, and `make -C firmware/sensor_node/test_host` passes. Print the table I should paste into report Table 3.3 (rows: Synthetic, Recorded, On the board).
```

**Prompt 9.1 — put the evidence into the report (any member)**

```text
In the iot-project repo, the lab evidence is now committed: report/figures/hardware_photo.jpg, node_web.png, coreiot_devices.png, coreiot_dashboard.png, coreiot_rulechain.png, docs/img/gateway_*.png, docs/evidence/*, and measurement logs in docs/measurements/.
1. Run `make -C report todo` to list every remaining [TODO] marker.
2. For each one that the evidence answers, replace the \todo{...} with the real value: Table 4.1 results from docs/measurements/ (compute mean/max where needed and say how), §4.1 environment from docs/evidence/E02_environment.txt, §3.5.1 row counts from docs/evidence/E20_dataset.txt, Table 3.3 from ml/out/metrics.json, the OTA paragraph in §3.6.3 with a figure of docs/evidence/E31_ota_updated.png.
3. Remove "replace the simulator screenshot" from the Figure 3.4 caption once the new gateway_overview.png is in place.
4. Do not invent numbers: leave a \todo{} wherever the evidence is missing and list those for me at the end.
5. Build with `make -C report` and fix any LaTeX error.
Done when: the PDF builds, and you give me the list of TODOs that are left.
```

**Prompt 9.2 — evaluation and conclusion text (any member, after 9.1)**

```text
In report/chapters/04-testing.tex (section Evaluation) and 05-conclusion.tex, replace the \todo{} markers. Compare each result in Table 4.1 with the objectives O1 to O6 in report/chapters/01-introduction.tex section 1.3: for each objective say met / partly met / not met, with the number that shows it, and the cause of any miss. Then write the "Achieved Results" section of the conclusion against the same objectives. Plain academic English, short sentences, no marketing words, only facts from the report and docs/measurements/. Build with `make -C report`.
```
