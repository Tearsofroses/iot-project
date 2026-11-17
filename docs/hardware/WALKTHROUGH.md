# Hardware walkthrough: from parts on the bench to a working greenhouse

A step-by-step guide for the lab session. Do the steps in order; each one ends with a check, so
when something fails you know which step broke. Take a photo or screenshot at every
📸 mark: the report needs them as evidence.

Related: pins in [`DESIGN.md` §5](../DESIGN.md#5-hardware-and-pins), CoreIOT clicks in
[`coreiot/SETUP.md`](../coreiot/SETUP.md), what to code next in
[`IMPLEMENTATION_PLAN.md`](../IMPLEMENTATION_PLAN.md).

---

## 0. What you need

| Item | Qty | Note |
|---|---|---|
| YoloUNO ESP32-S3 + USB-C cable (data, not charge-only) | 1 | sensor node |
| YD-ESP32-C3-4IN4OUT relay board + USB-C cable | 1 | relay node |
| DHT20 module (Grove or 4-pin) | 1 | I2C 0x38 |
| LCD 16×2 with I2C backpack (PCF8574) | 1 | I2C 0x21 in the course kit, 0x27 on many others |
| Analog light sensor module | 1 | |
| Capacitive soil moisture sensor v1.2/v2.0 | 1 | prefer capacitive: resistive probes corrode in days |
| Grove cables or female–female jumpers | ~12 | |
| 5 V fan, 5 V mini pump (or LED as stand-in), LED lamp/strip, buzzer | 1 each | relay loads, **low voltage only** |
| 5 V / 2 A supply for the loads (USB charger + cut USB cable, or bench supply) | 1 | separate from the boards |
| PC/laptop (or Raspberry Pi) on the same Wi-Fi | 1 | gateway |
| 2.4 GHz Wi-Fi access point or phone hotspot | 1 | ESP32 does not do 5 GHz |

> **Safety.** Do not switch mains (220 V) loads in the lab. The relays are rated for it, but the
> board has no enclosure and the demo does not need it. Use 5 V loads.

Software on the PC: VS Code + PlatformIO extension, Python ≥ 3.10 with
[uv](https://docs.astral.sh/uv/), Python 3.11 (only for retraining the model), Mosquitto, Git.

---

## 1. Know the YoloUNO pins

![YoloUNO pinout](img/yolo_uno_pinout.png)

*Pinout image: OhStem / course reference folder.*

What we use:

| Function | YoloUNO header / port | GPIO | Why this pin |
|---|---|---|---|
| I2C SDA / SCL (DHT20 + LCD) | any red **I2C1–I2C4** Grove port, or the SDA/SCL header | 11 / 12 | all I2C ports are the same bus |
| Light sensor | **A0** (yellow port "A1 - A0", signal on A0) | 1 | ADC1 channel 0: works while Wi-Fi is on |
| Soil moisture | **A1** | 2 | ADC1 channel 1 |
| NeoPixel (on board) | — | 45 | status colour |
| LED (on board, D13) | — | 48 | heartbeat |

Only ADC1 pins (GPIO 1–10) can be read while Wi-Fi runs; ADC2 pins (GPIO 11–20) return
errors with Wi-Fi on. That is why the analog sensors sit on A0/A1.

---

## 2. Wire the sensor node (USB unplugged)

1. **DHT20** → Grove port **I2C1**. With jumpers: VCC→3.3V, GND→GND, SDA→GPIO11, SCL→GPIO12.
2. **LCD** → Grove port **I2C2** (same bus, different address). Most backpacks want 5 V for
   the backlight: if the LCD is very dim on 3.3 V, power it from 5 V; the PCF8574 lines are
   fine with the board's pull-ups.
3. **Light sensor** → A0: VCC→3.3V, GND→GND, AO→A0. Use 3.3 V, not 5 V, so the output never
   exceeds the ESP32 ADC range.
4. **Soil sensor** → A1: VCC→3.3V, GND→GND, AOUT→A1.
5. Check twice that no 5 V wire goes to a signal pin. 📸 photo of the wiring.

```
YoloUNO ESP32-S3
 ├── I2C1 (GPIO11 SDA, GPIO12 SCL, 3V3, GND) ── DHT20  (0x38)
 ├── I2C2 (same bus)                         ── LCD 16x2 PCF8574 (0x21 / 0x27)
 ├── A0  GPIO1  ── light sensor AO   (3V3, GND)
 └── A1  GPIO2  ── soil sensor AOUT  (3V3, GND)
```

---

## 3. Build and flash the sensor node

1. Clone the repo and open `firmware/sensor_node` **as its own folder** in VS Code
   (PlatformIO looks for `platformio.ini` at the root of the opened folder).
2. Copy the board file: from https://github.com/nhanksd85/YoloUNO_PlatformIO (branch
   `LED_NEO_Blinky`, folder `boards/`) copy `yolo_uno.json` into
   `firmware/sensor_node/boards/`. No access to it? Use the generic env: `pio run -e esp32s3`.
3. `cp include/secrets.h.example include/secrets.h` and fill in Wi-Fi SSID/password and the
   gateway PC's IP (find it with `ipconfig` / `ip addr`).
4. Build: PlatformIO sidebar → `yolo_uno` → Build (or `pio run`). The first build downloads
   the toolchain and libraries (several minutes). Fix compile errors if any; the firmware has
   never been compiled before, so small fixes are expected. Commit them.
5. Plug in the YoloUNO. Upload: `pio run -t upload`. If the port is not found, hold **BOOT**,
   press **RST**, release BOOT, upload again.
6. Monitor: `pio device monitor` (115200). Expected first lines:
   `gh-sensor-01 gh-sensor v1.0.0`, `Wi-Fi: connecting to … ok <ip>`, `ESP-NOW ready on
   channel N`, `TFLM ready: model 3040 B …`, `Web server: http://gh-sensor-01.local …`, then
   `AI fan … mist … light … -> want 0x.. (… us, stack free … B)` lines when the scores change.

**Checks**
- LCD shows `T.. H.. L..` on line 1 and `S.. ---- AUT` on line 2. Blank LCD with backlight:
  turn the contrast screw on the backpack; still blank → wrong address (step 3 of §8).
- Breathe on the DHT20: `H` on the LCD rises within a few seconds.
- Cover the light sensor: `L` drops (if it rises, set `LIGHT_INVERT 1` in `config.h`).
- NeoPixel is green when nothing is needed. 📸 LCD photo, Serial log screenshot.

### Calibrate the soil sensor

The firmware does not print the raw ADC value yet (plan item 1.4). For calibration, add
`Serial.println(analogRead(PIN_SOIL));` at the top of the loop in `src/sensors.cpp` for one
flash, then remove it.

1. Leave the probe in dry air, note the raw value → `SOIL_RAW_DRY`.
2. Put it in a glass of water up to the line → `SOIL_RAW_WET`.
3. Edit both in `include/config.h`, re-flash. Dry air now reads ~0 %, water ~100 %.

---

## 4. Wire the relay board (power off)

The YD-ESP32-C3-4IN4OUT has four relays with screw terminals **COM / NO / NC** each, and four
inputs/buttons.

| Relay | GPIO | Load | Wire it as |
|---|---|---|---|
| R1 | 4 | fan | 5 V+ → COM, NO → fan +, fan − → 5 V GND |
| R2 | 5 | mist pump | same on R2 |
| R3 | 6 | grow light | same on R3 |
| R4 | 7 | alarm buzzer | same on R4 |

The relay is just a switch in the **+** wire of each load. Use **NO** (normally open) so a
reset or power loss turns everything off. The loads' 5 V supply is separate from the board's
supply; the relay contacts isolate them.

Board power: USB-C is enough for flashing and usually for the relay coils. If relays click
and the board resets, power it from its DC input terminal instead (check the silkscreen for
the accepted voltage range before connecting anything).

📸 photo of the relay board with loads.

---

## 5. Build and flash the relay node

1. Open `firmware/relay_node` as a folder. `cp include/secrets.h.example include/secrets.h`,
   same Wi-Fi and gateway IP as the sensor node.
2. `pio run -t upload`. To force download mode: hold the button on **GPIO9** (BOOT), press
   reset, release.
3. `pio device monitor`. Expected: `ESP-NOW ready on channel N` (N = your AP's channel).
   - No Serial output at all: the board's USB goes through a USB-UART chip, so remove
     `-D ARDUINO_USB_CDC_ON_BOOT=1` from `platformio.ini` and re-flash.

**Checks**
- Press each button: the matching relay clicks and Serial prints `R1 -> ON`. The mode switches
  to MANUAL. Hold button 1 for 2 s: back to AUTO.
- If a relay is ON when Serial says OFF, the board is active-low: set `RELAY_ON_LEVEL LOW` in
  `include/config.h`.

---

## 6. First end-to-end test without a PC: ESP-NOW (T06)

1. Power both boards (they must be on the same Wi-Fi so they share a channel).
2. Relay node in AUTO (hold button 1).
3. Warm the DHT20 with your hand or a hair dryer on low, from 30 cm.
   Expected: sensor Serial shows `AI fan` rising past 0.6 → NeoPixel amber → relay R1 clicks
   within a second. Remove the heat: R1 releases once the score drops below 0.4.
4. Dry soil probe (in air) → R2 mist on. Cover the light sensor → R3 grow light on.
5. **Router off test**: switch off the access point, then press reset on both boards. With no
   AP at start-up both nodes use channel 1 and the control loop works without any network.
   📸 video clip: router off, relay still follows the heat.
   Today the fallback only happens at boot: if the router dies while the nodes run, the
   Wi-Fi reconnect scan can move them off the shared channel. Fixing that is plan item 2.4.
6. Open `http://gh-sensor-01.local` (or the IP from Serial) on a phone on the same Wi-Fi:
   live values, AI scores, relay buttons. Toggle a relay from the page (T07). 📸 screenshot.
   `.local` names do not resolve on some Android phones: use the IP.

---

## 7. Gateway PC

1. **Mosquitto**
   - Windows: install from mosquitto.org, then create `mosquitto.conf` with
     `listener 1883` and `allow_anonymous true`, run `mosquitto -v -c mosquitto.conf`.
     Allow port 1883 in Windows Defender Firewall (inbound, private network).
   - Ubuntu: `sudo apt install mosquitto`, put the two lines in
     `/etc/mosquitto/conf.d/lab.conf`, `sudo systemctl restart mosquitto`.
   - Check from the PC: `mosquitto_sub -t 'gh/#' -v` shows both nodes' telemetry once they
     reconnect (they retry every few seconds).
2. **Gateway**
   ```bash
   cd gateway
   uv sync --extra dev && uv run pytest        # 23 tests pass
   cp config.example.yaml config.yaml
   cp .env.example .env                         # CoreIOT token later (step 8)
   uv run greenhouse-gw --no-cloud              # http://localhost:8080
   ```
3. **Checks**: Overview shows both nodes online with live values; Control tab switches relays
   (relay node goes MANUAL); unplug the sensor node → within 30 s an `node_offline` event
   appears in Events. 📸 the three tabs with real data (replace `docs/img/gateway_*.png`).

---

## 8. CoreIOT

Follow [`coreiot/SETUP.md`](../coreiot/SETUP.md) §1–6 in order: gateway device + token in
`gateway/.env`, restart `uv run greenhouse-gw` (without `--no-cloud`), check that
`gh-sensor-01` and `gh-relay-01` appear on CoreIOT by themselves (T15), then profiles,
dashboard (T11), RuleChain (T12), alarms (T13), OTA (T14). 📸 every finished step.

---

## 9. OTA rehearsal (T14)

1. In `firmware/sensor_node/include/config.h` set `FW_VERSION "1.1.0"`, build (`pio run`).
2. `python tools/fw_info.py firmware/sensor_node/.pio/build/yolo_uno/firmware.bin` → size and
   SHA-256. Copy the `.bin` into `gateway/firmware/`.
3. CoreIOT → OTA updates → package `gh-sensor` 1.1.0, external URL
   `http://<gateway-ip>:8080/fw/firmware.bin`, checksum SHA-256 from step 2. Assign it to
   `gh-sensor-01`.
4. Watch Serial and the dashboard: DOWNLOADING → DOWNLOADED → VERIFIED → UPDATING → reboot →
   UPDATED, `current_fw_version` = 1.1.0. 📸 + time it for Chapter 4.
5. Negative test: assign a package with a wrong checksum → `FAILED`, old firmware keeps running.

---

## 10. Measurements for the report (Chapter 4)

Use the table in `report/chapters/04-testing.tex`. Keep the raw logs in `docs/measurements/`
(commit them) so the numbers can be checked.

| Test | How |
|---|---|
| ESP-NOW reaction | both Serial monitors open, note `millis()` of the reading and of `R1 -> ON` (after item 2.1 of the plan, read `espnow_rtt_ms`) |
| ESP-NOW loss | 1000 DECISIONs at 1 m, 5 m, through a wall; count STATE replies |
| TinyML time | mean/max `ai_us` over 100 runs from telemetry |
| Cloud latency | gateway log timestamp vs CoreIOT "Latest telemetry" time |
| RPC | dashboard switch → relay click, phone stopwatch or video frame count |
| Alarm | heat past 35 °C → time until the e-mail arrives |

---

## 11. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Upload fails, no port | charge-only cable, or board not in download mode | data cable; hold BOOT, tap RST |
| DHT20 read error on Serial | wrong port/wires, SDA/SCL swapped | I2C scan (any Arduino I2C scanner sketch) must show 0x38 |
| LCD backlight but no text | contrast or address | turn the blue trimmer; scan shows 0x27 → set `LCD_ADDR 0x27` |
| Light or soil stuck at 0 or 100 % | wired to an ADC2 pin, or 5 V supply | use A0/A1 (GPIO1/2), 3.3 V supply |
| Relays never react to the AI | relay in MANUAL, different `GH_GROUP`, or different Wi-Fi channel | hold button 1 (AUTO); same group in both `config.h`; same AP |
| Board resets when relays switch | USB port cannot supply the coils | power the relay board from its DC input |
| Nodes not in the gateway UI | Mosquitto not reachable | firewall rule for 1883; `GATEWAY_HOST` is the PC's LAN IP, not `localhost` |
| CoreIOT shows no child devices | wrong token or the gateway runs with `--no-cloud` | copy the token of the device with **Is gateway** ticked |
| `gh-sensor-01.local` not found | mDNS blocked (Android, some Windows setups) | use the IP from Serial |
