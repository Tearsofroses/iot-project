# Roadmap and status

Read this first when you continue the project. Design: [DESIGN.md](DESIGN.md).
CoreIOT clicks: [coreiot/SETUP.md](coreiot/SETUP.md). Ordered work list for the code:
[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md). Lab steps: [hardware/WALKTHROUGH.md](hardware/WALKTHROUGH.md).
Report: [`report/`](../report/README.md) (LaTeX; `make -C report todo` lists what is missing).

Legend: ✅ done and tested here · 🟡 written, needs the real hardware/cloud · ⬜ not started

## Status (2026-11-08)

| Part | Element | Status | Notes |
|---|---|---|---|
| TinyML data, training, export (`ml/`) | T05 | ✅ | TF 2.13; 4000 synthetic rows → 243 params, 3040 B .tflite; test accuracy fan 0.92 / mist 0.95 / light 0.98 (`ml/out/metrics.json`). Replace with recorded data. |
| C forward pass = Keras (`firmware/sensor_node/test_host`) | T04 | ✅ | `make -C firmware/sensor_node/test_host` → max diff 3.6e-7 |
| Sensor node firmware | T04 T06 T07 T14 | 🟡 | Never compiled: the cloud sandbox cannot reach the PlatformIO registry. First build on a PC may need small fixes. |
| Relay node firmware | T06 T08 | 🟡 | Same. Check relay polarity (`RELAY_ON_LEVEL`) and whether USB CDC flag fits the board. |
| Gateway (`gateway/`) | T08 T09 T10 T15 N06 | ✅ | 23 unit tests; end-to-end run with the simulator, a local broker and a fake CoreIOT broker (connect, telemetry, RPC round trip, shared attributes, events). Not yet against the real app.coreiot.io. |
| CoreIOT profiles, dashboard | T11 | ⬜ | Follow SETUP.md §2–3 |
| RuleChain | T12 | ⬜ | SETUP.md §4 |
| Alarms + notifications | T13 | ⬜ | SETUP.md §5 |
| OTA | T14 | 🟡 | Code done on node + gateway; needs SETUP.md §6 on hardware |
| Tasmota I2C sensor (optional) | T01 | ⬜ | `firmware/tasmota/README.md` |
| Report | — | 🟡 | LaTeX in `report/`, PDF built by CI (artifact + `report-latest` release). Fill `meta.tex`, screenshots, measurements (`make -C report todo`) |
| Demo video | — | ⬜ | Script at the end of REPORT_DRAFT.md |

## Next steps, in order

1. **Hardware bring-up (1 session in the lab)**
   - Copy `boards/yolo_uno.json` (see `firmware/sensor_node/boards/README.md`), create both
     `include/secrets.h`, `pio run` both projects, fix compile errors if any.
   - Check pins: light/soil ADC pins on the YoloUNO headers, LCD address (0x21 or 0x27),
     relay polarity on the C3 board.
   - Install Mosquitto on the gateway PC (`mosquitto -v`, allow port 1883 in the firewall; on
     Mosquitto 2.x add `listener 1883` + `allow_anonymous true` to mosquitto.conf).
2. **Run the gateway with `--no-cloud`**, watch both nodes appear in the web UI, test relay
   control from the gateway UI and from the node's own web page (ESP-NOW path), unplug the
   router to show ESP-NOW + TinyML still run.
3. **CoreIOT**: SETUP.md §1–5. Screenshot everything.
4. **Real data**: record ≥ 15 min per situation with the Data tab (fan needed: hair dryer /
   warm room; mist needed: dry soil; grow light: cover the sensor), retrain
   (`python ml/train.py`), flash, compare metrics with the synthetic model in the report.
5. **OTA**: SETUP.md §6 with version 1.1.0 (e.g. the model retrained in step 4 — nice story).
6. **Measurements** for chapter 4: see the test table in REPORT_DRAFT.md §4.
7. Optional extras if time remains: T01 Tasmota DHT20 (+0.5), Tasmota adapter for the relay
   board, N01 LLM assistant on the gateway (ask "why did the fan turn on?" over the event log).

## Known limitations / decisions to revisit

- ESP-NOW uses broadcast + group id, no encryption. Fine for a lab, mention it in 5.2.
- OTA via external URL over plain HTTP on the LAN; checksum is verified but there is no
  signature. HTTPS works with `setInsecure()` only.
- The gateway assumes the node ids `gh-sensor-01` / `gh-relay-01` (config.yaml → `nodes`).
- Synthetic training labels come from rules, so the model mainly reproduces them; real
  recorded data is what makes T04/T05 convincing.
