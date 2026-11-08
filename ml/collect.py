"""Record labelled training rows from the local MQTT bus (T05).

Subscribes to gh/<node>/telemetry of the sensor node and appends one CSV row
per message with the labels you pass on the command line, e.g. while the fan
is clearly needed:

    python collect.py --host 192.168.1.10 --fan 1 --mist 0 --light 0 -o data/hot_day.csv

The gateway web UI (Data tab) does the same with buttons; both write the same
columns as synth.py so train.py can mix them.
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

from synth import COLUMNS


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--node", default="gh-sensor-01")
    ap.add_argument("--fan", type=int, choices=[0, 1], required=True)
    ap.add_argument("--mist", type=int, choices=[0, 1], required=True)
    ap.add_argument("--light", type=int, choices=[0, 1], required=True)
    ap.add_argument("--seconds", type=float, default=0, help="stop after this many seconds (0 = Ctrl+C)")
    ap.add_argument("-o", "--out", type=Path, required=True)
    args = ap.parse_args()

    import paho.mqtt.client as mqtt

    new = not args.out.exists()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    f = args.out.open("a", newline="")
    w = csv.DictWriter(f, fieldnames=COLUMNS)
    if new:
        w.writeheader()
    count = 0

    def on_message(_c, _u, msg):
        nonlocal count
        try:
            d = json.loads(msg.payload)
            row = {k: d[k] for k in ("temp", "hum", "light", "soil")}
        except (ValueError, KeyError):
            return
        row.update(need_fan=args.fan, need_mist=args.mist, need_light=args.light, source="recorded")
        w.writerow(row)
        f.flush()
        count += 1
        print(f"\r{count} rows", end="", flush=True)

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    c.on_message = on_message
    c.connect(args.host, args.port)
    c.subscribe(f"gh/{args.node}/telemetry")
    c.loop_start()
    start = time.time()
    try:
        while not args.seconds or time.time() - start < args.seconds:
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    c.loop_stop()
    f.close()
    print(f"\nsaved {count} rows to {args.out}")


if __name__ == "__main__":
    main()
