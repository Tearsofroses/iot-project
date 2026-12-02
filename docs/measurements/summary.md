# Gateway measurements (software-in-the-loop)

> SOFTWARE-IN-THE-LOOP measurement: simulated nodes, loopback Mosquitto brokers and a fake CoreIOT client on one PC. No ESP32, no ESP-NOW radio, no real CoreIOT. Not lab data.

Generated 2026-12-03T00:28:37 on Windows-10-10.0.26300-SP0, Python 3.11.9, Mosquitto 2.1.4.

## Telemetry (milliseconds)

| metric | N | median | mean | p95 | max |
|---|---|---|---|---|---|
| gh-sensor-01 node to gw | 300 | 0.438 | 0.463 | 0.786 | 1.447 |
| gh-sensor-01 gw processing | 300 | 0.05 | 0.052 | 0.085 | 0.26 |
| gh-sensor-01 puback | 300 | 0.391 | 0.423 | 0.755 | 1.19 |
| gh-sensor-01 gw to cloud | 300 | 0.359 | 0.384 | 0.658 | 1.034 |
| gh-sensor-01 end to end | 300 | 0.827 | 0.9 | 1.406 | 1.949 |
| gh-sensor-01 delivered to the fake cloud | 300/300 | | | | |
| gh-relay-01 node to gw | 300 | 0.382 | 0.414 | 0.711 | 1.149 |
| gh-relay-01 gw processing | 300 | 0.039 | 0.04 | 0.068 | 0.161 |
| gh-relay-01 puback | 300 | 0.366 | 0.395 | 0.701 | 0.945 |
| gh-relay-01 gw to cloud | 300 | 0.34 | 0.369 | 0.66 | 0.872 |
| gh-relay-01 end to end | 300 | 0.76 | 0.822 | 1.351 | 1.856 |
| gh-relay-01 delivered to the fake cloud | 300/300 | | | | |

## RPC round trip (milliseconds)

| metric | N | median | mean | p95 | max |
|---|---|---|---|---|---|
| gh-relay-01.setRelay cloud to gateway | 60 | 0.377 | 0.409 | 0.736 | 0.893 |
| gh-relay-01.setRelay gateway to node | 60 | 0.393 | 0.422 | 0.706 | 0.885 |
| gh-relay-01.setRelay node to gateway | 60 | 0.296 | 0.315 | 0.516 | 0.551 |
| gh-relay-01.setRelay gateway to cloud | 60 | 0.363 | 0.381 | 0.648 | 0.749 |
| gh-relay-01.setRelay total | 60 | 1.427 | 1.526 | 2.106 | 2.461 |
| gh-relay-01.setRelay answered | 60/60 | | | | |
| gh-sensor-01.getState cloud to gateway | 20 | 0.343 | 0.374 | 0.54 | 0.613 |
| gh-sensor-01.getState gateway to node | 20 | 0.407 | 0.436 | 0.653 | 0.965 |
| gh-sensor-01.getState node to gateway | 20 | 0.174 | 0.237 | 0.418 | 0.701 |
| gh-sensor-01.getState gateway to cloud | 20 | 0.262 | 0.27 | 0.465 | 0.54 |
| gh-sensor-01.getState total | 20 | 1.305 | 1.317 | 1.907 | 2.148 |
| gh-sensor-01.getState answered | 20/20 | | | | |

## Events

| metric | N | median | mean | p95 | max |
|---|---|---|---|---|---|
| threshold: node publish -> event stored (ms) | 30 | 8.971 | 9.035 | 10.372 | 10.982 |
| threshold: node publish -> event on cloud (ms) | 30 | 9.349 | 9.393 | 10.772 | 11.241 |
| stuck temp/hum: samples until event (window 12) | 5 | 12.0 | 12.0 | 12.0 | 12 |
| stuck temp/hum: last sample -> event on cloud (ms) | 5 | 10.247 | 10.075 | 10.6 | 10.661 |
| stuck light/soil: samples until event (window 60) | 5 | 60.0 | 60.0 | 60.0 | 60 |
| stuck light/soil: last sample -> event on cloud (ms) | 5 | 10.706 | 10.314 | 11.876 | 12.162 |
| node silent, no LWT: silence -> offline event (s, limit 30 s) | 5 | 30.618 | 30.618 | 30.631 | 30.632 |

## Recovery (milliseconds)

| metric | N | median | mean | p95 | max |
|---|---|---|---|---|---|
| gateway restart x10: cloud link up | 10 | 5.216 | 11.149 | 24.167 | 26.02 |
| gateway restart: sensor announced to cloud (PUBACK) | 10 | 19.255 | 16.389 | 25.171 | 27.478 |
| gateway restart: relay announced to cloud (PUBACK) | 10 | 19.399 | 16.598 | 25.214 | 27.522 |
| gateway restart: first telemetry published | 10 | 198.995 | 199.157 | 199.84 | 199.904 |
| cloud broker outage (5 runs, mixed lengths): gateway reconnected | 5 | 1040.166 | 661.223 | 1095.246 | 1099.63 |
| cloud broker outage: both children announced | 5 | 1041.636 | 661.91 | 1095.722 | 1100.02 |

| outage length (s) | gateway reconnected (ms after broker restart) | children announced (ms) | sensor samples lost |
|---|---|---|---|
| 2 | 30.564 | 30.903 | 4/4 |
| 4 | 1040.166 | 1041.636 | 8/8 |
| 6 | 58.042 | 58.461 | 12/12 |
| 10 | 1077.711 | 1078.529 | 19/20 |
| 20 | 1099.63 | 1100.02 | 39/40 |

Telemetry that never reached the cloud broker during the 5 outages: 82 of 84 sensor samples (paho retries with a back-off that doubles from 1 s up to 30 s (TbGatewayLink); after the broker is back the gateway waits for the next scheduled attempt, so the delay is whatever is left of the current back-off interval (worst case about 30 s, see the per-run table). The hub does not buffer telemetry while the link is down).
