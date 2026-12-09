# Smart Mini-Greenhouse — IoT course project (CoreIOT + YoloUNO ESP32-S3)

A YoloUNO sensor node runs a TinyML model on temperature, humidity, light and soil moisture and
drives a relay node (ESP32-S3 board with a 4-channel relay module in the lab, or the
YD-ESP32-C3-4IN4OUT board: fan, mist pump, grow light, alarm) over **ESP-NOW**, so the
greenhouse keeps working without a router or internet. A Python **IoT gateway** on a PC
aggregates both nodes, detects anomalies, offers a local web UI, and synchronises everything
with **CoreIOT** through the ThingsBoard Gateway MQTT API (dashboard, RuleChain, alarms, OTA).

- Design and protocol spec: [docs/DESIGN.md](docs/DESIGN.md)
- Status / what to do next: [docs/ROADMAP.md](docs/ROADMAP.md)
- CoreIOT setup steps: [docs/coreiot/SETUP.md](docs/coreiot/SETUP.md)
- What to implement next: [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)
- Hardware walkthrough (wiring, flashing, first tests): [docs/hardware/WALKTHROUGH.md](docs/hardware/WALKTHROUGH.md)
- Report (LaTeX, PDF built by CI): [report/](report/README.md); latest PDF on the
  [report-latest release](https://github.com/Tearsofroses/iot-project/releases/tag/report-latest)
- Course documents (read-only): [docs/course/](docs/course/)

Targeted elements: T04 T05 T06 T07 T08 T09 T10 T11 T12 T13 T14 T15 + N06 (≈ 14 points against the 8-point cap).

## Repository layout

```
docs/                 design, roadmap, implementation plan, hardware walkthrough, CoreIOT guide, screenshots, course PDFs
firmware/common/      ESP-NOW packet shared by both boards
firmware/sensor_node/ YoloUNO ESP32-S3 (PlatformIO): sensors, TinyML, ESP-NOW, web server, OTA
  test_host/          offline tests: C inference = Keras, packet + hysteresis
firmware/relay_node/  ESP32-S3 + relay module, or YD-ESP32-C3-4IN4OUT (PlatformIO):
                      4 relays, buttons, AUTO/MANUAL
firmware/tasmota/     Tasmota alternative for the relay board, optional T01
gateway/              Python gateway (uv): CoreIOT link, AI events, web UI, simulator, tests
ml/                   TinyML tooling: synthetic data, recording, training, export to C headers
report/               course report in LaTeX (make -C report), built to PDF by .github/workflows/report.yml
tools/fw_info.py      size + SHA-256 of a firmware image for CoreIOT OTA
```

## Requirements

- VS Code + PlatformIO; the course `boards/yolo_uno.json` (see `firmware/sensor_node/boards/README.md`)
- Python ≥ 3.10 and [uv](https://docs.astral.sh/uv/) for the gateway; Python 3.11 for `ml/` (TensorFlow 2.13)
- Mosquitto MQTT broker on the gateway PC (`listener 1883` + `allow_anonymous true` for the lab)
- A CoreIOT account

## Quick start

### 1. Gateway (no hardware needed to try it)

```bash
cd gateway
uv sync --extra dev
uv run pytest                       # 40 tests
cp config.example.yaml config.yaml  # node names, ports, thresholds
cp .env.example .env                # paste the CoreIOT gateway token (docs/coreiot/SETUP.md §1)
mosquitto -v &                      # local broker
uv run greenhouse-gw                # web UI on http://localhost:8080  (--no-cloud to skip CoreIOT)
uv run greenhouse-sim --scenario heatwave   # simulated nodes, until the boards are ready
uv run --with matplotlib greenhouse-measure --out ../docs/measurements   # software-in-the-loop latency (needs Mosquitto, ~4 min)
```

Optional Telegram alerts: set `telegram.enabled: true` in `config.yaml` and `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` in `.env`.

### 2. Firmware

```bash
cd firmware/sensor_node
cp include/secrets.h.example include/secrets.h   # Wi-Fi + gateway IP
pio run -t upload && pio device monitor          # or env esp32s3 without yolo_uno.json
make -C test_host                                # offline maths tests

cd ../relay_node
cp include/secrets.h.example include/secrets.h
pio run -e esp32s3 -t upload        # lab kit: ESP32-S3 + relay module (esp32s3_usb: native USB port)
                                    # -e yd_esp32_c3 for the YD-ESP32-C3-4IN4OUT board
```

Both nodes must join the same Wi-Fi network (ESP-NOW shares its channel). The sensor node's page
is at `http://gh-sensor-01.local`.

### 3. TinyML model

```bash
cd ml
python3.11 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python synth.py                  # the training set (the project uses synthetic data only)
python train.py                  # writes firmware/sensor_node/include/greenhouse_model.h + model_weights.h
```

Optional, not used for the deployed model: record rows from the gateway UI (Data & TinyML tab) or `python collect.py --fan 1 --mist 0 --light 0 -o data/hot.csv`.

```bash
python clean.py data/rec_*.csv -o data/clean --report out/clean_report.json --plot out/plots/dataset_overview.png
python evaluate.py --data 'data/clean/*.csv' --split-mode chrono   # recorded sessions: hold out the last 20 % of each file
python evaluate.py                                                  # synthetic: 100 random splits, a fresh model each (~9 min)
python -m pytest tests -q                                           # clean.py checks
```

`evaluate.py` writes the report figures to `ml/out/plots/` and every number to `ml/out/eval_summary.json`
(mean +- std over the splits, confusion matrices of the flashed model, Bayes bound of the synthetic labels,
sensor-noise test, learning curve). Copy the figures you use to `report/figures/`.

### 4. CoreIOT

Follow [docs/coreiot/SETUP.md](docs/coreiot/SETUP.md): gateway device, profiles, dashboard,
rule chain, alarms, OTA.

## Hardware

| Board | Connections |
|---|---|
| YoloUNO ESP32-S3 | DHT20 + LCD on I2C (SDA 11, SCL 12), light → GPIO1, soil → GPIO2, NeoPixel 45 |
| Relay node: ESP32-S3 + 4-channel relay module (lab), or YD-ESP32-C3-4IN4OUT | R1 fan GPIO4, R2 mist GPIO5, R3 grow light GPIO6, R4 alarm GPIO7 (IN1–IN4 on the module), buttons GPIO 0/1/8/9 |

## Secrets

`firmware/*/include/secrets.h`, `gateway/.env` and `gateway/config.yaml` are git-ignored. Never
commit tokens or Wi-Fi passwords.
