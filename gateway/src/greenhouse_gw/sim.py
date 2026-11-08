"""Hardware-free simulator of both nodes for demos and tests of the gateway.

    greenhouse-sim --host localhost [--scenario heatwave|stuck|offline|dry] [--speed 1]

Publishes exactly what the firmware publishes (docs/DESIGN.md 6.1) and answers
the same RPCs. The relay node follows the simulated AI decisions in AUTO mode.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import time

SENSOR, RELAY = "gh-sensor-01", "gh-relay-01"


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-x))


class Greenhouse:
    def __init__(self, scenario: str | None, seed: int = 3) -> None:
        self.rng = random.Random(seed)
        self.scenario = scenario
        self.t0 = time.time()
        self.temp, self.hum, self.soil = 27.0, 65.0, 55.0
        self.relays = [0, 0, 0, 0]
        self.mode = "AUTO"
        self.want = 0

    def step(self, elapsed: float) -> dict:
        day = math.sin(2 * math.pi * (elapsed / 600.0))          # one "day" every 10 min
        target_t = 27 + 5 * day + (8 if self.scenario == "heatwave" and elapsed > 60 else 0)
        if self.relays[0]:
            target_t -= 4
        self.temp += 0.15 * (target_t - self.temp) + self.rng.gauss(0, 0.1)
        self.hum += 0.1 * ((70 - 10 * day + (10 if self.relays[1] else 0)) - self.hum) + self.rng.gauss(0, 0.3)
        self.soil += (2.0 if self.relays[1] else -0.4 - (0.8 if self.scenario == "dry" else 0)) + self.rng.gauss(0, 0.2)
        self.soil = max(0, min(100, self.soil))
        light = max(0.0, min(100.0, 50 + 50 * day + self.rng.gauss(0, 2))) + (30 if self.relays[2] else 0)
        light = min(100.0, light)
        temp = self.temp
        if self.scenario == "stuck" and elapsed > 60:
            temp = 26.0
        scores = [_sig((temp - 30) * 1.5), _sig((35 - self.soil) / 3), _sig((30 - light) / 3)]
        prev = self.want
        self.want = 0
        for k, s in enumerate(scores):
            on = s > 0.4 if prev >> k & 1 else s > 0.6
            self.want |= int(on) << k
        if temp > 35 or self.soil < 20:
            self.want |= 8
        if self.mode == "AUTO":
            self.relays = [self.want >> k & 1 for k in range(4)]
        return {"temp": round(temp, 2), "hum": round(self.hum, 2), "light": round(light, 1),
                "soil": round(self.soil, 1), "ai_fan": round(scores[0], 3), "ai_mist": round(scores[1], 3),
                "ai_light": round(scores[2], 3), "ai_want": self.want, "ai_us": 180 + self.rng.randint(0, 40),
                "rssi": -55 + self.rng.randint(-5, 5), "current_fw_version": "1.0.0"}

    def relay_state(self) -> dict:
        return {**{f"r{i + 1}": v for i, v in enumerate(self.relays)}, "mode": self.mode,
                "espnow_age_s": 2, "current_fw_version": "1.0.0"}


def main() -> None:
    import paho.mqtt.client as mqtt

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--scenario", choices=["heatwave", "stuck", "offline", "dry"])
    ap.add_argument("--period", type=float, default=5.0)
    args = ap.parse_args()
    gh = Greenhouse(args.scenario)

    clients = {}
    for node, board in ((SENSOR, "YoloUNO ESP32-S3 (sim)"), (RELAY, "YD-ESP32-C3-4IN4OUT (sim)")):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=node + "-sim")
        c.will_set(f"gh/{node}/status", "offline", qos=1, retain=True)
        c.connect(args.host, args.port)
        c.publish(f"gh/{node}/status", "online", qos=1, retain=True)
        c.publish(f"gh/{node}/attributes", json.dumps({"fw_title": node[3:-3], "fw_version": "1.0.0",
                                                       "board": board, "ip": "127.0.0.1"}))
        c.subscribe(f"gh/{node}/cmd")
        c.subscribe(f"gh/{node}/attr")
        clients[node] = c

    def on_relay(c, _u, msg):
        if not msg.topic.endswith("/cmd"):
            return
        req = json.loads(msg.payload)
        m, p, ok, err = req.get("method"), req.get("params") or {}, True, None
        if m == "setRelay" and 1 <= int(p.get("ch", 0)) <= 4:
            gh.mode = "MANUAL"
            gh.relays[int(p["ch"]) - 1] = int(bool(p.get("on")))
        elif m == "setMode" and p.get("mode") in ("AUTO", "MANUAL"):
            gh.mode = p["mode"]
        elif m != "getState":
            ok, err = False, "unknown method"
        resp = {"id": req.get("id"), "ok": ok, "result": gh.relay_state()}
        if err:
            resp["error"] = err
        c.publish(f"gh/{RELAY}/cmd/resp", json.dumps(resp))
        c.publish(f"gh/{RELAY}/telemetry", json.dumps(gh.relay_state()))

    def on_sensor(c, _u, msg):
        req = json.loads(msg.payload)
        if msg.topic.endswith("/attr"):
            print("shared attributes:", req)
            return
        c.publish(f"gh/{SENSOR}/cmd/resp", json.dumps({"id": req.get("id"), "ok": True, "result": {}}))

    clients[RELAY].on_message = on_relay
    clients[SENSOR].on_message = on_sensor
    for c in clients.values():
        c.loop_start()
    start = time.time()
    print(f"simulating {SENSOR} + {RELAY} -> {args.host}:{args.port} (scenario: {args.scenario or 'normal'})")
    try:
        while True:
            el = time.time() - start
            if args.scenario == "offline" and el > 60:
                print("scenario offline: sensor node stops sending (no LWT)")
                clients[SENSOR].loop_stop()
                clients[SENSOR].socket().close() if clients[SENSOR].socket() else None
                args.scenario = "offline-done"
            if args.scenario != "offline-done":
                clients[SENSOR].publish(f"gh/{SENSOR}/telemetry", json.dumps(gh.step(el)))
            else:
                gh.step(el)
            clients[RELAY].publish(f"gh/{RELAY}/telemetry", json.dumps(gh.relay_state()))
            time.sleep(args.period)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
