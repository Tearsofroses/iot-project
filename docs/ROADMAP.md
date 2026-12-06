# Roadmap and status

Read this first when you continue the project. Design: [DESIGN.md](DESIGN.md).
CoreIOT clicks: [coreiot/SETUP.md](coreiot/SETUP.md). Ordered work list for the code:
[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md). Lab steps: [hardware/WALKTHROUGH.md](hardware/WALKTHROUGH.md).
What we took from the semester-251 reports: [LESSONS_FROM_HK251.md](LESSONS_FROM_HK251.md).
Report: [`report/`](../report/README.md) (LaTeX; `make -C report todo` lists what is missing).

Legend: ✅ done and tested here · 🔧 builds / passes offline checks, **not run on the real hardware or cloud** · 🟡 written, needs the real hardware/cloud · ⬜ not started

## Status (2026-12-02)

| Part | Element | Status | Notes |
|---|---|---|---|
| TinyML data, training, export (`ml/`) | T05 | ✅ | TF 2.13.1; 4000 synthetic rows → 243 params, 3040 B .tflite. 100 splits (fresh model each): accuracy fan 0.908 ± 0.010, mist 0.943 ± 0.008, light 0.973 ± 0.005 (Bayes ceiling 0.923 / 0.958 / 0.979). `ml/evaluate.py` draws the figures, `ml/clean.py` cleans recorded rows, 7 tests. Trained on synthetic data only (decision 2026-12-03); the recording tools exist but the model does not use them. |
| C forward pass = Keras (`firmware/sensor_node/test_host`) | T04 | ✅ | max diff 1.8e-7; plain C over 800 rows gives the Keras confusion matrices (`python ml/host_eval.py`) |
| Lab bring-up (2026-12-06, branch `lab/2026-12-06`) | T04 T06 T08 | 🟡 | Both nodes run on hardware: Wi-Fi, MQTT, gateway + CoreIOT link, TinyML (~170 µs), ESP-NOW AUTO loop (fan off at ~29 °C, on at ~29.5 °C), gateway RPC, BOOT button. Fixes: `LIGHT_INVERT 1`; relay `WiFi.setSleep(false)` (modem sleep let only 18 % of DECISIONs through); relay module + fan powered from the YoloUNO 5 V header (the ESP32-S3 board's `5Vin` cannot drive a relay coil). Not yet done: web page, router-off, gateway events, CoreIOT dashboard/rules/alarm, OTA, measurements. Demo script: `docs/lab-session/DEMO_SCRIPT.md`. |
| Sensor node firmware | T04 T06 T07 T14 | 🔧 | **Compiles** (`espressif32@6.9.0`; yolo_uno, esp32s3, no-TFLM envs; flash 63 %, RAM 19 %). Runs on the YoloUNO (see lab row). |
| Wi-Fi set-up AP + `/config` + BOOT-hold reset, OTA rollback | T07 T14 | 🔧 | Compiled only. Check on the board (WALKTHROUGH). |
| Relay node firmware | T06 T08 | 🔧 | Compiles (flash 38 %). Check relay polarity (`RELAY_ON_LEVEL`) and the USB CDC flag. |
| Gateway (`gateway/`) | T08 T09 T10 T15 N06 | ✅ | 40 tests; end-to-end with simulator + Mosquitto 2.1.4 + a stand-in for CoreIOT. Not yet against the real app.coreiot.io. |
| Gateway measurement (`greenhouse-measure`) | report ch. 4 | ✅ (SIL) | Software-in-the-loop numbers in `docs/measurements/`; no radio, no real cloud. Finding: **no buffering while CoreIOT is down** (82 of 84 samples lost). A frozen temp/hum is reported after 60 s (objective O6 met); light/soil after 300 s. |
| Telegram alerts (`notify.py`) | extra | 🔧 | Off by default; fake-HTTP tests only, not run against the real Bot API. |
| CI | — | 🔧 | `firmware.yml`, `tests.yml` written, never run on GitHub. |
| CoreIOT profiles, dashboard | T11 | ⬜ | Follow SETUP.md §2–3 |
| RuleChain | T12 | ⬜ | SETUP.md §4 |
| Alarms + notifications | T13 | ⬜ | SETUP.md §5 |
| OTA | T14 | 🟡 | Code done on node + gateway; needs SETUP.md §6 on hardware |
| Tasmota I2C sensor (optional) | T01 | ⬜ | `firmware/tasmota/README.md` |
| Report | — | 🟡 | ch. 3 AI section and ch. 4 SIL results filled; hardware rows, screenshots, video links remain (`make -C report todo`) |
| Demo video | — | ⬜ | Script in report appendix |

## Next steps, in order

1. **Hardware bring-up (1 session in the lab)**
   - `pio run` already works for both projects (see `firmware/sensor_node/platformio.ini` for the
     platform pin; use a separate `PLATFORMIO_CORE_DIR` if the Labs use platform 8.0.0).
     Flash, then check pins (light/soil ADC, LCD 0x21 or 0x27) and relay polarity.
   - Try the Wi-Fi set-up page (`gh-sensor-setup`) and the BOOT-hold reset.
   - Mosquitto is installed on this laptop as a Windows service on localhost only; for the ESP32 add
     `listener 1883` + `allow_anonymous true` to `mosquitto.conf` and open port 1883 in the firewall.
2. **Run the gateway with `--no-cloud`**, watch both nodes appear in the web UI, test relay
   control from the gateway UI and from the node's own web page (ESP-NOW path), unplug the
   router to show ESP-NOW + TinyML still run.
3. **CoreIOT**: SETUP.md §1–5. Screenshot everything.
4. ~~Real data~~ **skipped by decision (2026-12-03)**: the model stays trained on synthetic data and the
   report says so. Still do what matters on the board: calibrate `SOIL_RAW_DRY/WET` and `LIGHT_INVERT` in
   `config.h`, then check the model scores in a few clear situations (hair dryer, covered light sensor, dry
   soil) and fill the "On the board" row of report Table 3.4.
5. **OTA**: SETUP.md §6 with version 1.1.0 (any build with a higher `FW_VERSION` will do).
6. **Measurements** for chapter 4: tests 1–4, 8, 9 and the hardware parts of 5–7, 10, 11.
7. ~~Decide O6~~ done 2026-12-03: temp/hum are reported stuck after 12 samples (60 s, `ai.stuck_window_fast`); light/soil keep 60 samples (300 s). Re-check on the board that a healthy DHT20 never triggers it (it needs 12 identical readings in a row).
8. Optional extras if time remains: store-and-forward queue in the gateway, T01 Tasmota DHT20 (+0.5),
   N01 LLM assistant on the gateway.

## Known limitations / decisions to revisit

- ESP-NOW uses broadcast + group id, no encryption. Fine for a lab, mention it in 5.2.
- OTA via external URL over plain HTTP on the LAN; checksum is verified but there is no
  signature. HTTPS works with `setInsecure()` only.
- The Wi-Fi `/config` page has no login and the password crosses the setup AP in plain HTTP.
- The gateway assumes the node ids `gh-sensor-01` / `gh-relay-01` (config.yaml → `nodes`; a node id changed on `/config` must be changed there too).
- Synthetic training labels come from rules, so the model mainly reproduces them (the Bayes ceiling
  shows it is at the limit); no real data will be recorded (decision 2026-12-03), so the report states that the model reproduces the rule and relies on the on-board check.
