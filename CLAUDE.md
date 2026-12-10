# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

IoT course project: a smart mini-greenhouse. A YoloUNO ESP32-S3 sensor node runs a TinyML model and drives an ESP32-C3 4-relay board over ESP-NOW; a Python gateway on a PC bridges both nodes to CoreIOT (a ThingsBoard instance) through the ThingsBoard **Gateway** MQTT API. Work is graded per element (T04–T15, N06). The element codes appear throughout comments and docs, and [docs/DESIGN.md](docs/DESIGN.md) §4 maps each one to the files that implement it.

- [docs/DESIGN.md](docs/DESIGN.md) is the single source of truth for architecture, topics, payloads, RPC methods and the ESP-NOW packet. Update it when you change a message format.
- [docs/ROADMAP.md](docs/ROADMAP.md) tracks status and next steps. Read it first when continuing work, and update it when you finish something.
- `docs/course/` holds the course's original documents (PDFs, .docx template). Never edit them.

## Commands

```bash
make test                                   # all offline checks: firmware host tests + gateway pytest

# Gateway (Python >= 3.10, uv)
cd gateway
uv sync --extra dev
uv run pytest                               # full suite
uv run pytest tests/test_hub.py::test_offline_lwt_disconnects   # single test
uv run greenhouse-gw --no-cloud -v          # run without CoreIOT; web UI on :8080 (needs Mosquitto on :1883)
uv run greenhouse-sim --scenario heatwave   # fake both nodes over local MQTT (heatwave|stuck|offline|dry)

# Firmware host tests (no board): C inference == Keras outputs, packet layout + hysteresis
make -C firmware/sensor_node/test_host

# Firmware (PlatformIO)
cd firmware/sensor_node && pio run                # default env yolo_uno; needs boards/yolo_uno.json (see boards/README.md)
pio run -e esp32s3                                # generic ESP32-S3 if yolo_uno.json is missing
pio run -e yolo_uno_noTFLM                        # plain-C inference instead of TFLite Micro
cd firmware/relay_node && pio run                 # env yd_esp32_c3

# TinyML (Python 3.11 + TensorFlow 2.13, separate venv in ml/.venv)
cd ml && python synth.py && python train.py
python tools/fw_info.py <firmware.bin>            # size + SHA-256 for a CoreIOT OTA package
```

Neither firmware project has been compiled yet (see ROADMAP), so expect small compile fixes on the first real build. Each needs `include/secrets.h` copied from `secrets.h.example`. The gateway needs `config.yaml` (from `config.example.yaml`) and `.env` (holding `COREIOT_GATEWAY_TOKEN`). All of these are git-ignored.

## Architecture

Three tiers, each of which keeps working without the tiers above it:

1. **Sensor node → relay node over ESP-NOW** (`firmware/`). The sensor node reads its sensors, runs inference, and broadcasts a `gh_packet_t` DECISION. The relay node applies it in AUTO mode and answers with a STATE packet. This loop needs no router, gateway or internet. Both nodes still join the same Wi-Fi AP because ESP-NOW has to share the AP's channel.
2. **Gateway** (`gateway/`): local MQTT (`gh/<node>/...`) ↔ CoreIOT (`v1/gateway/...`), plus AI event detection, a web UI and the OTA file server.
3. **CoreIOT**: dashboard, RuleChain, alarms and OTA. This tier is configuration only, documented step by step in [docs/coreiot/SETUP.md](docs/coreiot/SETUP.md), with no code in this repo.

### Cross-cutting contracts (must stay in sync)

- **ESP-NOW packet**: [firmware/common/espnow_proto.h](firmware/common/espnow_proto.h) is shared by both PlatformIO projects through `-I ../common`. A `static_assert` pins it at 41 bytes. Any layout change means bumping `GH_PROTO_VERSION`, reflashing both boards, and updating `test_host/test_proto.cpp` and DESIGN.md §6.2. `GH_GROUP` in the two `config.h` files must match.
- **Local MQTT topics and RPC payloads** are spelled out in DESIGN.md §6.1. Three places implement them: the firmware, `gateway/src/greenhouse_gw/hub.py`, and `sim.py`, which must publish exactly what the firmware publishes.
- **Model export pipeline**: `ml/train.py` overwrites three generated files: `firmware/sensor_node/include/greenhouse_model.h` (TFLite bytes), `include/model_weights.h` (weights and normalisation mean/std) and `test_host/test_vectors.h`. Don't hand-edit them; retrain instead. The input order `[temp, hum, light, soil]` and output order `[fan, mist, light]` are fixed across training, firmware and telemetry keys (`ai_fan`, `ai_mist`, `ai_light`). Keep TF at 2.13 so the op versions match the pinned `TensorFlowLite_ESP32@1.0.0`.
- **Node IDs** `gh-sensor-01` / `gh-relay-01` are also the CoreIOT child device names. The gateway maps them to device profiles (`GH Sensor` / `GH Relay`) in `config.yaml → nodes`. Some behaviour is keyed on the profile name, for example only `GH Sensor` telemetry is fed to the recorder.

### Gateway internals (`gateway/src/greenhouse_gw/`)

- `hub.py`: `Hub` is the core. It does all routing, node online/offline tracking, pending-RPC correlation (local `id` ↔ CoreIOT request id, 10 s timeout) and history buffers. Its transports (`cloud_send`, `local_send`) and `clock` are injected, so the tests drive it with no broker (see `tests/conftest.py`, which provides a fake clock and records sent messages in `hub.cloud_sent` / `hub.local_sent`). Keep new routing logic inside `Hub` so it stays testable this way. Docs that mention `bridge.py` mean `hub.py`.
- `tb_gateway.py`: `TbGatewayProtocol` builds and parses Gateway-API messages and is unit-tested on its own. `TbGatewayLink` owns the paho connection.
- `local_bus.py`: paho client for Mosquitto.
- `ai.py`: per-node, per-metric EWMA z-score spikes plus rule events (`sensor_stuck`, `fan_ineffective`, `node_offline`, `threshold`).
- `events.py`: events stored in SQLite, each with a 10-minute data snapshot.
- `recorder.py`: labelled dataset recording.
- `web/app.py`: FastAPI JSON API plus a single static `index.html`. It also serves `/fw/<file>` for OTA and runs `ml/train.py` as a subprocess from `POST /api/train`.
- `main.py`: wires everything together. A 1 s ticker thread calls `hub.tick()`, and uvicorn serves the web app.
- CoreIOT shared attributes (`max_temp`, `min_soil`, `fw_*`) arrive on `v1/gateway/attributes`. The hub updates its AI thresholds from them and forwards them to `gh/<node>/attr`. OTA works through this path: the node sees new `fw_*` values, downloads, verifies SHA-256 and reports `fw_state` (DESIGN.md §8).

### Sensor node internals (`firmware/sensor_node/`)

The sensor node runs FreeRTOS tasks (sensors, TinyML, network, web server) that share one `AppState` (`include/app_state.h`). Access it only under `state_lock()` / `state_unlock()` or through `state_copy()`; ESP-NOW runs from callbacks. With `USE_TFLM=1` inference uses TFLite Micro, and with `USE_TFLM=0` it uses the plain-C forward pass in `include/gh_infer.h`. The host test checks that this C path matches Keras. The decision hysteresis (on > 0.6, off < 0.4) lives in `include/decision.h`. Bump `FW_VERSION` in `config.h` for every OTA build.

The relay node is a single `src/main.cpp`. Two settings there need checking on real hardware: `RELAY_ON_LEVEL` (relay polarity) and the `ARDUINO_USB_CDC_ON_BOOT` flag in `platformio.ini`.
