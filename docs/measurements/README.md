# Gateway measurements (software-in-the-loop)

> **SOFTWARE-IN-THE-LOOP.** Simulated nodes, two loopback Mosquitto brokers and a fake CoreIOT client
> on one PC. **No ESP32, no ESP-NOW radio, no Wi-Fi, no real app.coreiot.io.** These numbers are the
> *software floor* of the gateway. They are not lab measurements and must not be quoted as ESP-NOW,
> Wi-Fi or cloud latency. The lab and the real cloud add their own delays on top.

Produced by `greenhouse-measure` (`gateway/src/greenhouse_gw/measure.py`, plan item 2.7). Numbers are
in `summary.md` / `summary.json` (generated, never typed by hand); raw samples are in the CSV files.

| File | Content |
|---|---|
| `summary.md`, `summary.json` | N, median, mean, p95, max for every metric, plus environment and parameters |
| `telemetry_latency.csv` | per sample: node publish → gateway receive → gateway publish → broker PUBACK → cloud client receive |
| `rpc_roundtrip.csv` | per RPC: cloud request → gateway → node → gateway → cloud reply, split into four legs |
| `events.csv` | threshold event latency, stuck-sensor detection, silent-node (no LWT) detection |
| `recovery.csv` | gateway restart and cloud-broker outage: reconnect and re-announce times, samples lost |
| `telemetry_latency.png`, `rpc_roundtrip.png`, `event_detection.png`, `recovery.png` | plots of the above |

## What is real and what is simulated

| Real (the code under test) | Simulated |
|---|---|
| `Runtime` = `LocalBus` + `TbGatewayLink` + `Hub` + AI (`ai.py`) + event store, the same wiring as `greenhouse-gw` | both nodes: `sim.Greenhouse` model, answers the RPCs of `docs/DESIGN.md` 6.1, adds a `seq` counter to every telemetry message so it can be followed |
| MQTT over TCP loopback to Mosquitto 2.1.4 (QoS 0 from nodes, QoS 1 from the gateway, as in the firmware) | CoreIOT: a second Mosquitto plus a client that sends RPCs, answers attribute requests and records what arrives; no ThingsBoard, no rule chain, no internet |
| JSON encoding, thread hand-offs, paho reconnect back-off | the radio hop (ESP-NOW) and the Wi-Fi hop between ESP32 and Mosquitto |

All stamps come from one monotonic clock (`time.perf_counter`) in one process, so one-way delays are
exact. In the real system the node and CoreIOT clocks differ, so only round trips can be measured
there (use the RPC and OTA tests of chapter 4 for that).

## Reproduce

```bash
# 1. Mosquitto (one broker binary is enough; the tool starts two instances on ports 18831/18832)
winget install EclipseFoundation.Mosquitto        # Windows (done on this PC, Mosquitto 2.1.4)
sudo apt install mosquitto                        # Debian / Ubuntu / Raspberry Pi OS
# 2. run (about 4 minutes; plots need matplotlib, which is NOT a gateway dependency)
cd gateway
uv sync --extra dev
uv run --with matplotlib greenhouse-measure --out ../docs/measurements
uv run greenhouse-measure --quick --out /tmp/quick   # 20 s smoke test of the harness only
```

`--mosquitto PATH` (or env `MOSQUITTO`) points to a broker that is not on `PATH`; the Windows default
`C:\Program Files\mosquitto\mosquitto.exe` is found automatically. Defaults: 300 samples per node at
100 ms spacing (the firmware sends one every 5 s, latency does not depend on the rate at this load),
60 relay + 20 sensor RPCs, 30 threshold events, 5 stuck sensors, 5 silent nodes, 10 gateway restarts,
cloud outages of 2, 4, 6, 10 and 20 s (`--outage-s`).

## How each test works

1. **Telemetry.** 10 warm-up samples are dropped, then 300 per node. `node_to_gateway` is node publish
   to `Hub.handle_local`; `gateway_processing` is receive to the publish call; `puback` is the gateway's
   QoS 1 publish to the broker acknowledgement; `gateway_publish_to_cloud` ends when the fake cloud
   client receives it.
2. **RPC.** The fake cloud publishes `{"device","data":{"id","method","params"}}` on `v1/gateway/rpc`
   exactly like ThingsBoard; the reply is the gateway's `v1/gateway/rpc` message with the same id.
   Legs are cut at hub entry, node receipt and hub receipt of `cmd/resp`.
3. **Events.** *Threshold:* a 36.5 °C sample (limit 35 °C), then 30 °C to re-arm. *Stuck:* identical
   samples until the event, reported in samples and in milliseconds from the last sample. The rule
   needs a full window: `stuck_window_fast` = 12 samples for `temp`/`hum` (60 s at the firmware's
   5 s period) and `stuck_window` = 60 for `light`/`soil` (300 s); both are measured. *Silent node:* telemetry for 3 s and then nothing, with no MQTT
   will message, so only the `offline_after_s` (30 s) timeout can detect it.
4. **Gateway restart.** The `Runtime` is stopped and a new one is started while the nodes keep
   running. Time is measured from the start of the new process to the `v1/gateway/connect` of each
   child being acknowledged by the broker (PUBACK); the retained `online` status makes this immediate.
5. **Cloud outage.** The cloud Mosquitto process is killed, left down for the given time, then
   started again. Time is measured from the start of the broker process (it listens ~20 ms later;
   on Windows a refused loopback connect takes ~200 ms to fail, so the first successful probe is not
   used as the reference). Sensor samples published during the outage that never get a PUBACK are
   counted as lost. paho retries with a back-off that doubles from 1 s to 30 s (in a separate probe on
   this PC failed attempts were reported about 4, 6 and 8 s apart, because a refused loopback connect
   also takes ~2 s on Windows), so the wait after the broker returns is the rest of the current
   interval or the next SYN retry (~1 s on Windows). It was between 0.02 and 1.1 s in the five runs
   but can reach about 30 s; on Linux / Raspberry Pi expect different values.

## Limitations

- Loopback adds no wire time, no Wi-Fi retries and no TLS. Real latency is dominated by those, not
  by the gateway code. The cloud-side numbers say nothing about ThingsBoard's rule engine.
- One PC runs everything (gateway, 2 brokers, simulated nodes, fake cloud); the load is small but
  not zero. Windows timer resolution makes pacing between samples coarse, but the intervals being
  reported are taken from the monotonic clock, not from the pacing.
- The simulated sensor's `seq` field is a measurement aid; the real firmware has none.
- The hub does not buffer telemetry while the CoreIOT link is down (see `recovery.csv`): a real
  outage loses data on the cloud side, the local web UI and event log keep working. A store-and-forward
  queue is future work.
