# What we learned from the HK251 projects (and what is still open)

Compared on 2026-12-02: our project against the two semester-251 reports on the course Drive
(`IoT-drive/04 Assignments`: *Real-Time Temperature and Humidity Monitoring* and *RTOS-SenseHub*).
Their assignment was different (six RTOS tasks on the YoloUNO starter, no technology elements), so
we compared **engineering practice**, not features. We copied no code or data from them; the report
cites them as the source of ideas (`report/chapters/appendix.tex`, refs `hk251a`, `hk251b`).

## Gaps found and what was done

| # | They did | We had | Now |
|---|---|---|---|
| 1 | Rigorous TinyML evaluation: many random splits, confusion matrix, reliability diagram, threshold sweep, decision boundary 2D/3D, training curves | One 80/20 split in `metrics.json`, no plots, report table with `\todo` | `ml/evaluate.py`: 100 splits with a **fresh model per split** (they scored one trained model on 1000 splits, so their test rows were mostly training rows), confusion matrices and decision maps of the *flashed* weights (read from `model_weights.h`), reliability, threshold sweep, sensor-noise test, learning curve, Bayes bound. Figures in `ml/out/plots/`, numbers in `ml/out/eval_summary.json`, text in report §3.5.2 |
| 2 | Dataset logging task + `data_cleaner.py` | `collect.py` and the gateway Data tab, nothing that checks recorded rows | `ml/clean.py` (unparsable, range, warm-up, stuck runs, Hampel spikes, label conflicts) with unit tests, and a warning when random splits would leak (§3.5.1) |
| 3 | A `platformio.ini` that really builds on the YoloUNO (board JSON, pinned libs, LittleFS) | **Firmware never compiled** | Both projects build: `espressif32@6.9.0`, flash 63 % / RAM 19 % (sensor), flash 38 % (relay). Platform 8.0.0 (the one in the Lab) does *not* build `TensorFlowLite_ESP32@1.0.0`. `yolo_uno.json` committed with credit. CI: `.github/workflows/firmware.yml`, `tests.yml` |
| 4 | Wi-Fi settings page, AP/STA fall-back, BOOT button | Credentials only in `secrets.h` (recompile to change Wi-Fi) | Sensor node: setup AP `gh-sensor-setup`, `/config` form saved in flash, BOOT held 3 s forgets Wi-Fi. **Compiled only, not run on a board** |
| 5 | A Python simulator, local MQTT broker | `greenhouse-sim`, but no measurement | `greenhouse-measure` (software-in-the-loop latency, RPC round trip, restart recovery, event detection delay): `docs/measurements/` |
| 6 | Telegram bot (alerts + `/status`) | CoreIOT e-mail only (T13) | `gateway/src/greenhouse_gw/notify.py`, off by default, unit-tested with a fake HTTP layer. Not part of the score |
| 7 | Report: per-feature evaluation, "improvements and future work" | Template followed, chapter 4 empty | ML chapter filled; chapter 4 and 5 still need hardware numbers |

## Two things we deliberately did not copy

- **Dual-path device firmware** (the device tries the local broker, then falls back to CoreIOT).
  *RTOS-SenseHub* also had a small Node.js forwarding gateway; ours keeps the devices simple and
  does the bridging, AI events, web UI and OTA in one place (T08-T10, T14, T15).
- **RTOS semaphore exercises.** They belong to the HK251 brief, not to the HK261 technology list.

## Caveats worth saying out loud in the demo

- The synthetic labels come from the rule in `ml/synth.py`. The network reaches 0.908 / 0.943 /
  0.973 accuracy (fan / mist / light, mean of 100 splits) against a ceiling of 0.923 / 0.958 /
  0.979, so these numbers show that the network learned the rule, **not** that it suits a real
  greenhouse. No real data will be recorded (decision 2026-12-03), so only the on-board test can show that.
- If real data is ever recorded (not planned): each session has one label combination and
  consecutive rows are nearly identical, so evaluate with `python evaluate.py --split-mode chrono`.
- Likewise the Data tab stores one row per telemetry message, every 5 s: 15 minutes of one situation
  is about 180 rows. The learning curve says ~500+ independent rows are needed. Record 30 minutes
  per situation, or lower `PUBLISH_MS` while recording.

## Still to do on the real hardware (nobody can do this for you)

1. Flash both boards and run the checks in `docs/hardware/WALKTHROUGH.md`; check pins, LCD address,
   relay polarity, USB-CDC flag (compiled is not tested).
2. Try the Wi-Fi setup page and the BOOT-hold reset on the board.
3. Calibrate the light and soil sensors (`config.h`), check the model scores in a few clear situations and
   fill the "On the board" row of report Table 3.4. No real dataset is recorded (decision 2026-12-03). The on-board self-test (plan item 2.2)
   is not implemented yet.
4. Chapter 4 tests 1, 2, 3, 4, 8, 9, 11 (ESP-NOW latency and loss, router off, `ai_us`, alarm
   e-mail, OTA, gateway restart) need the boards and the real CoreIOT.
5. Hardware photos, screenshots, demo video, task-assignment shares, class and group codes.
6. Run the GitHub workflows once and fix whatever the Ubuntu runner reports; they have not run yet.
