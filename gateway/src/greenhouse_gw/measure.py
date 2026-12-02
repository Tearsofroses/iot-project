"""greenhouse-measure: software-in-the-loop timing of the gateway, for report chapter 4.

    uv run --with matplotlib greenhouse-measure --out ../docs/measurements

WHAT THIS IS: the real gateway code (Runtime = LocalBus + TbGatewayLink + Hub) running on this PC
between two loopback Mosquitto brokers: a "local" one with simulated nodes (sim.Greenhouse) and a
"cloud" one with a fake CoreIOT client. WHAT IT IS NOT: no ESP32, no ESP-NOW radio, no Wi-Fi, no
real app.coreiot.io. The numbers are the software floor of the gateway; the lab and the cloud add
their own latency on top. Every output file says so.

Measured (all times from one monotonic clock, `time.perf_counter`):
  telemetry  node publish -> gateway receives -> gateway publishes -> broker PUBACK -> cloud client receives
  rpc        cloud setRelay/getState -> gateway -> node cmd -> node reply -> gateway -> cloud reply
  events     threshold / stuck sensor -> event stored and pushed to the cloud; node silent (no LWT) -> offline event
  restart    gateway process restarted: time until both child devices are announced to the cloud again
  outage     cloud broker killed for a few seconds: reconnect time and telemetry lost meanwhile
Files written to --out: telemetry_latency.csv, rpc_roundtrip.csv, events.csv, recovery.csv, summary.json,
summary.md and (with matplotlib) four PNG plots.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import platform
import random
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

import paho.mqtt.client as mqtt

from . import tb_gateway as tb
from .config import Config
from .runtime import Runtime
from .sim import RELAY, SENSOR, Greenhouse

SCOPE = ("SOFTWARE-IN-THE-LOOP measurement: simulated nodes, loopback Mosquitto brokers and a fake "
         "CoreIOT client on one PC. No ESP32, no ESP-NOW radio, no real CoreIOT. Not lab data.")
now = time.perf_counter


def ms(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round((b - a) * 1000.0, 3)


def stats(values: list) -> dict:
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"n": 0}

    def q(p: float) -> float:
        pos = (len(v) - 1) * p
        lo = int(math.floor(pos))
        hi = min(lo + 1, len(v) - 1)
        return v[lo] + (v[hi] - v[lo]) * (pos - lo)

    r = lambda x: round(x, 3)  # noqa: E731
    return {"n": len(v), "mean": r(statistics.fmean(v)), "median": r(q(0.5)), "p95": r(q(0.95)),
            "max": r(v[-1]), "min": r(v[0]), "std": r(statistics.pstdev(v))}


# ============================================================================ brokers
def find_mosquitto(explicit: str | None) -> str:
    for c in (explicit, os.environ.get("MOSQUITTO"), shutil.which("mosquitto"),
              r"C:\Program Files\mosquitto\mosquitto.exe", "/usr/sbin/mosquitto", "/opt/homebrew/sbin/mosquitto"):
        if c and Path(c).exists():
            return str(c)
    raise SystemExit("mosquitto not found. Install it (Windows: winget install EclipseFoundation.Mosquitto; "
                     "Debian/Pi: sudo apt install mosquitto) or pass --mosquitto PATH.")


class Broker:
    def __init__(self, exe: str, port: int, workdir: Path, name: str) -> None:
        self.exe, self.port, self.name = exe, port, name
        self.conf = workdir / f"{name}.conf"
        self.conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\npersistence false\n"
                             "log_type error\n")
        self.proc: subprocess.Popen | None = None

    def start(self) -> float:
        """Spawn the broker, wait until it listens, return the spawn time (perf_counter).

        The spawn time is the reference for recovery timings: on Windows a refused loopback connect
        takes ~200 ms to fail, so the moment the probe succeeds can be later than the first client
        that got in."""
        t_spawn = now()
        self.proc = subprocess.Popen([self.exe, "-c", str(self.conf)], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        end = time.time() + 10
        while time.time() < end:
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                return t_spawn
            except OSError:
                time.sleep(0.02)
        raise SystemExit(f"{self.name} broker did not open port {self.port}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


# ============================================================================ simulated nodes
def _client(cid: str, port: int, will: str | None = None) -> mqtt.Client:
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
    if will:
        c.will_set(will, "offline", qos=1, retain=True)
    return c


class Nodes:
    """The two firmware nodes of docs/DESIGN.md 6.1, publishing a `seq` counter so every message can
    be followed through the gateway. (The real firmware has no `seq`; the gateway forwards it as is.)"""

    def __init__(self, port: int, seed: int) -> None:
        self.port = port
        self.gh = Greenhouse(None, seed)
        self.lock = threading.Lock()
        self.seq = {SENSOR: 0, RELAY: 0}
        self.t_pub: dict[tuple[str, int], float] = {}
        self.t_cmd_rx: dict[int, float] = {}
        self.clients: dict[str, mqtt.Client] = {}
        self.period = 0.5
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def connect(self) -> None:
        for node in (SENSOR, RELAY):
            c = _client(node + "-measure", self.port, will=f"gh/{node}/status")
            c.on_message = self._on_cmd(node)
            c.connect("127.0.0.1", self.port)
            c.loop_start()
            c.publish(f"gh/{node}/status", "online", qos=1, retain=True)
            c.publish(f"gh/{node}/attributes", json.dumps({"fw_title": node[3:-3], "fw_version": "1.0.0",
                                                          "board": "simulated"}))
            c.subscribe(f"gh/{node}/cmd", qos=1)
            self.clients[node] = c
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        for c in self.clients.values():
            c.loop_stop()
            c.disconnect()

    def _on_cmd(self, node: str):
        def cb(c, _u, msg):
            t = now()
            req = json.loads(msg.payload)
            rid = req.get("id")
            self.t_cmd_rx[rid] = t
            ok, err = True, None
            if node == RELAY:
                m, p = req.get("method"), req.get("params") or {}
                with self.lock:
                    if m == "setRelay" and 1 <= int(p.get("ch", 0)) <= 4:
                        self.gh.mode = "MANUAL"
                        self.gh.relays[int(p["ch"]) - 1] = int(bool(p.get("on")))
                    elif m == "setMode" and p.get("mode") in ("AUTO", "MANUAL"):
                        self.gh.mode = p["mode"]
                    elif m != "getState":
                        ok, err = False, "unknown method"
                    state = self.gh.relay_state()
                resp = {"id": rid, "ok": ok, "result": state}
                if err:
                    resp["error"] = err
                c.publish(f"gh/{RELAY}/cmd/resp", json.dumps(resp))
                c.publish(f"gh/{RELAY}/telemetry", json.dumps(state))
            else:
                c.publish(f"gh/{SENSOR}/cmd/resp", json.dumps({"id": rid, "ok": True, "result": {}}))
        return cb

    def _pub(self, node: str, values: dict, tag: bool) -> float:
        if tag:
            self.seq[node] += 1
            values = {**values, "seq": self.seq[node]}
        payload = json.dumps(values)
        t = now()
        if tag:
            self.t_pub[(node, self.seq[node])] = t
        self.clients[node].publish(f"gh/{node}/telemetry", payload)   # QoS 0, like PubSubClient
        return t

    def publish_custom(self, node: str, values: dict) -> float:
        return self._pub(node, values, tag=False)

    def _loop(self) -> None:
        n, nxt = 0, now()
        while not self._stop.is_set():
            n += 1
            with self.lock:
                sensor, relay = self.gh.step(n * 5.0), self.gh.relay_state()   # one virtual 5 s per sample
            self._pub(SENSOR, sensor, tag=True)
            self._pub(RELAY, relay, tag=True)
            nxt += self.period
            time.sleep(max(0.0, nxt - now()))


class ExtraNode:
    """A throw-away node id for the stuck / offline tests (no LWT: it just stops talking)."""

    def __init__(self, node: str, port: int) -> None:
        self.node = node
        self.c = _client(node + "-measure", port)
        self.c.connect("127.0.0.1", port)
        self.c.loop_start()

    def publish(self, values: dict) -> float:
        payload = json.dumps(values)
        t = now()
        self.c.publish(f"gh/{self.node}/telemetry", payload)
        return t

    def close(self) -> None:
        self.c.loop_stop()
        self.c.disconnect()


# ============================================================================ fake CoreIOT
class FakeCloud:
    """Plays CoreIOT for the Gateway MQTT API: records what arrives, sends RPCs, answers attribute requests."""

    def __init__(self, port: int) -> None:
        self.cond = threading.Condition()
        self.tel_rx: dict[tuple[str, int], float] = {}
        self.events: list[tuple[float, str, str]] = []
        self.rpc_rx: dict[tuple[str, int], float] = {}
        self._ids = iter(range(1000, 10**9))
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="fake-coreiot")
        self.c.username_pw_set("fake-gateway-token")
        self.c.reconnect_delay_set(0.1, 0.5)
        self.c.on_connect = lambda c, *_a: [c.subscribe(t, 1) for t in ("v1/gateway/#", "v1/devices/me/#")]
        self.c.on_message = self._on_message
        self.c.connect("127.0.0.1", port)
        self.c.loop_start()

    def stop(self) -> None:
        self.c.loop_stop()
        self.c.disconnect()

    def _on_message(self, c, _u, msg) -> None:
        t = now()
        try:
            body = json.loads(msg.payload)
        except ValueError:
            return
        with self.cond:
            if msg.topic == tb.T_TELEMETRY:
                for dev, arr in body.items():
                    seq = arr[0]["values"].get("seq")
                    if seq is not None:
                        self.tel_rx[(dev, seq)] = t
            elif msg.topic == tb.T_ME_TELEMETRY:
                vals = body.get("values", body)
                if "event" in vals:
                    self.events.append((t, vals.get("event_node", ""), vals["event"]))
            elif msg.topic == tb.T_RPC and "id" in body and "method" not in body.get("data", {}):
                self.rpc_rx[(body["device"], body["id"])] = t
            elif msg.topic == tb.T_ATTR_REQUEST:
                c.publish(tb.T_ATTR_RESPONSE, json.dumps({"id": body["id"], "device": body["device"],
                                                          "values": {"max_temp": 35.0, "min_soil": 20.0}}), qos=1)
            self.cond.notify_all()

    def rpc(self, device: str, method: str, params: dict, timeout: float = 5.0) -> tuple[int, float, float | None]:
        rid = next(self._ids)
        msg = json.dumps({"device": device, "data": {"id": rid, "method": method, "params": params}})
        t0 = now()
        self.c.publish(tb.T_RPC, msg, qos=1)
        end = t0 + timeout
        with self.cond:
            while (device, rid) not in self.rpc_rx and now() < end:
                self.cond.wait(max(0.0, end - now()))
            return rid, t0, self.rpc_rx.get((device, rid))

    def wait_event(self, node: str, typ: str, after: float, timeout: float) -> float | None:
        end = now() + timeout
        with self.cond:
            while True:
                for t, n, ty in self.events:
                    if n == node and ty == typ and t >= after:
                        return t
                left = end - now()
                if left <= 0:
                    return None
                self.cond.wait(left)


# ============================================================================ taps on the gateway under test
class Tap:
    """Time stamps taken inside the gateway process. attach() is called for every Runtime (restarts)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.gw_rx: dict[tuple[str, int], float] = {}           # telemetry reaches Hub.handle_local
        self.gw_resp: dict[int, float] = {}                      # node cmd/resp reaches the hub (hub rid)
        self.gw_cloud_rx: dict[tuple[str, int], float] = {}      # cloud RPC reaches Hub.handle_cloud
        self.rid_to_tb: dict[int, tuple[str, int]] = {}
        self.pub: dict[tuple[str, str, object], tuple[float, float | None]] = {}   # (kind, dev, seq) -> (t_pub, t_ack)
        self.connects: list[tuple[str, float, float | None]] = []                   # (device, t_pub, t_ack)
        self.link_up: list[float] = []
        self.stored: list[tuple[float, str, str, int]] = []   # (t, node, type, telemetry msgs received from node so far)
        self.count: dict[str, int] = {}
        self._pending: dict[tuple[int, int], tuple[tuple, float]] = {}
        self._early: dict[tuple[int, int], float] = {}

    def attach(self, rt: Runtime) -> None:
        hub, link = rt.hub, rt.link
        ol, oc, occ, oadd = hub.handle_local, hub.handle_cloud, hub.on_cloud_connected, hub.events.add

        def local(topic: str, payload: bytes) -> None:
            t = now()
            if topic.endswith("/telemetry"):
                with self.lock:
                    node = topic.split("/")[1]
                    self.count[node] = self.count.get(node, 0) + 1
                    if b'"seq"' in payload:
                        self.gw_rx[(node, json.loads(payload)["seq"])] = t
            elif topic.endswith("/cmd/resp"):
                with self.lock:
                    self.gw_resp[json.loads(payload).get("id")] = t
            ol(topic, payload)

        def cloud(inc) -> None:
            t = now()
            with hub._lock:  # noqa: SLF001 - learn which hub request id this cloud RPC became
                before = set(hub.pending)
                oc(inc)
                new = set(hub.pending) - before
            if inc.kind == "rpc":
                with self.lock:
                    self.gw_cloud_rx[(inc.device, inc.request_id)] = t
                    for rid in new:
                        self.rid_to_tb[rid] = (inc.device, inc.request_id)

        def up() -> None:
            with self.lock:
                self.link_up.append(now())
            occ()

        def add(ev, snapshot=None):
            eid = oadd(ev, snapshot)
            with self.lock:
                self.stored.append((now(), ev.node, ev.type, self.count.get(ev.node, 0)))
            return eid

        hub.handle_local, hub.handle_cloud, hub.on_cloud_connected, hub.events.add = local, cloud, up, add
        if not link:
            return
        cid, opub = id(link.client), link.client.publish

        def publish(topic, payload=None, qos=0, retain=False, properties=None):
            key = None
            if topic in (tb.T_TELEMETRY, tb.T_CONNECT):
                body = json.loads(payload)
                if topic == tb.T_CONNECT:
                    key = ("connect", body["device"], None)
                else:
                    for dev, arr in body.items():
                        if "seq" in arr[0]["values"]:
                            key = ("tel", dev, arr[0]["values"]["seq"])
            t = now()
            info = opub(topic, payload, qos, retain, properties)
            if key:
                with self.lock:
                    early = self._early.pop((cid, info.mid), None)
                    if early is not None:
                        self._finish(key, t, early)
                    else:
                        self._pending[(cid, info.mid)] = (key, t)
            return info

        def on_publish(_c, _u, mid, *_a) -> None:
            t = now()
            with self.lock:
                rec = self._pending.pop((cid, mid), None)
                if rec is None:
                    self._early[(cid, mid)] = t
                else:
                    self._finish(rec[0], rec[1], t)

        link.client.publish, link.client.on_publish = publish, on_publish

    def _finish(self, key: tuple, t_pub: float, t_ack: float) -> None:
        if key[0] == "connect":
            self.connects.append((key[1], t_pub, t_ack))
        else:
            self.pub[key] = (t_pub, t_ack)


# ============================================================================ the measurement run
class Run:
    def __init__(self, a: argparse.Namespace) -> None:
        self.a = a
        self.tmp = Path(tempfile.mkdtemp(prefix="gh-measure-"))
        exe = find_mosquitto(a.mosquitto)
        self.exe = exe
        self.local_b = Broker(exe, a.local_port, self.tmp, "local")
        self.cloud_b = Broker(exe, a.cloud_port, self.tmp, "cloud")
        self.tap = Tap()
        self.cfg = Config(local_host="127.0.0.1", local_port=a.local_port, coreiot_host="127.0.0.1",
                          coreiot_port=a.cloud_port, coreiot_token="measure-token", db=self.tmp / "gateway.db",
                          datasets=self.tmp / "datasets", firmware=self.tmp / "fw")
        self.rt: Runtime | None = None
        self.nodes: Nodes | None = None
        self.cloud: FakeCloud | None = None
        self.out: dict = {}
        self.csv: dict[str, tuple[list[str], list[list]]] = {}

    # ---- lifecycle
    def new_gateway(self) -> Runtime:
        rt = Runtime(self.cfg, cloud=True, telegram=False)
        self.tap.attach(rt)
        rt.start()
        self.rt = rt
        return rt

    def setup(self) -> None:
        print(f"brokers: local :{self.a.local_port}, cloud :{self.a.cloud_port} ({self.exe})")
        self.local_b.start()
        self.cloud_b.start()
        self.cloud = FakeCloud(self.a.cloud_port)
        self.nodes = Nodes(self.a.local_port, self.a.seed)
        self.nodes.connect()
        self.new_gateway()
        self.wait(lambda: {SENSOR, RELAY} <= {d for d, _, a in self.tap.connects if a}, 15, "children on cloud")

    def teardown(self) -> None:
        for fn in (lambda: self.nodes.stop(), lambda: self.rt.stop(), lambda: self.cloud.stop(),
                   self.local_b.stop, self.cloud_b.stop):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def wait(cond, timeout: float, what: str) -> None:
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return
            time.sleep(0.005)
        raise SystemExit(f"timeout waiting for {what}")

    # ---- a) telemetry
    def telemetry(self) -> None:
        a, n = self.a, self.nodes
        print(f"[1/6] telemetry: {a.samples} samples per node at {a.period * 1000:.0f} ms")
        n.period = a.period
        first = {k: n.seq[k] + 11 for k in (SENSOR, RELAY)}          # 10 warm-up samples are discarded
        last = {k: first[k] + a.samples - 1 for k in first}
        self.wait(lambda: min(n.seq.values()) >= max(last.values()) + 1, a.samples * a.period * 3 + 20, "samples")
        n.period = 0.5
        time.sleep(1.0)
        rows, per_node = [], {}
        for node in (SENSOR, RELAY):
            seg = {k: [] for k in ("node_to_gw", "gw_processing", "puback", "gw_to_cloud", "end_to_end")}
            ok = 0
            for seq in range(first[node], last[node] + 1):
                t0 = n.t_pub[(node, seq)]
                t1 = self.tap.gw_rx.get((node, seq))
                tp, ta = self.tap.pub.get(("tel", node, seq), (None, None))
                t2 = self.cloud.tel_rx.get((node, seq))
                r = [node, seq, ms(t0, t1), ms(t1, tp), ms(tp, ta), ms(tp, t2), ms(t0, t2)]
                ok += t2 is not None
                for k, v in zip(seg, r[2:]):
                    seg[k].append(v)
                rows.append(r)
            per_node[node] = {"delivered": f"{ok}/{a.samples}", **{k + "_ms": stats(v) for k, v in seg.items()}}
        self.csv["telemetry_latency.csv"] = (["node", "seq", "node_to_gateway_ms", "gateway_processing_ms",
                                              "puback_ms", "gateway_publish_to_cloud_ms", "end_to_end_ms"], rows)
        self.out["telemetry"] = per_node

    # ---- b) RPC
    def rpc(self) -> None:
        a, n, c, tap = self.a, self.nodes, self.cloud, self.tap
        print(f"[2/6] RPC: {a.rpcs} relay + {a.sensor_rpcs} sensor round trips")
        jobs = [(RELAY, "setRelay", {"ch": i % 4 + 1, "on": (i // 4) % 2 == 0}) for i in range(a.rpcs)]
        jobs += [(SENSOR, "getState", {}) for _ in range(a.sensor_rpcs)]
        random.Random(a.seed).shuffle(jobs)
        sent = []
        for dev, method, params in jobs:
            rid, t0, t_rx = c.rpc(dev, method, params)
            sent.append((dev, method, rid, t0, t_rx))
            time.sleep(random.uniform(0.03, 0.12))
        rows, groups = [], {}
        for dev, method, rid, t0, t_rx in sent:
            rid_hub = next((h for h, k in tap.rid_to_tb.items() if k == (dev, rid)), None)
            g, tn, tr = tap.gw_cloud_rx.get((dev, rid)), n.t_cmd_rx.get(rid_hub), tap.gw_resp.get(rid_hub)
            r = [dev, method, rid, ms(t0, g), ms(g, tn), ms(tn, tr), ms(tr, t_rx), ms(t0, t_rx), int(t_rx is not None)]
            rows.append(r)
            groups.setdefault(f"{dev}.{method}", []).append(r)
        self.csv["rpc_roundtrip.csv"] = (["device", "method", "cloud_rpc_id", "cloud_to_gateway_ms",
                                          "gateway_to_node_ms", "node_to_gateway_ms", "gateway_to_cloud_ms",
                                          "total_ms", "answered"], rows)
        self.out["rpc"] = {k: {"answered": f"{sum(r[8] for r in v)}/{len(v)}",
                               **{name + "_ms": stats([r[i] for r in v if r[8]])
                                  for name, i in (("cloud_to_gateway", 3), ("gateway_to_node", 4),
                                                  ("node_to_gateway", 5), ("gateway_to_cloud", 6), ("total", 7))}}
                           for k, v in groups.items()}

    # ---- c) events
    def events(self) -> None:
        a, n, c, tap, ev = self.a, self.nodes, self.cloud, self.tap, []
        print(f"[3/6] events: {a.thresholds} threshold, {a.stuck} stuck, {a.offline} offline (no LWT)")
        stored, pushed = [], []
        for i in range(a.thresholds):
            t0 = n.publish_custom(SENSOR, {"temp": 36.5, "hum": 55.0, "light": 60.0, "soil": 50.0})
            t_rx = c.wait_event(SENSOR, "threshold", t0, 3.0)
            t_st = next((t for t, nd, ty, _ in list(tap.stored) if nd == SENSOR and ty == "threshold" and t >= t0), None)
            stored.append(ms(t0, t_st))
            pushed.append(ms(t0, t_rx))
            ev.append(["threshold", i + 1, ms(t0, t_st), ms(t0, t_rx), "temp 36.5 > max_temp 35"])
            n.publish_custom(SENSOR, {"temp": 30.0, "hum": 55.0, "light": 60.0, "soil": 50.0})   # re-arm
            time.sleep(0.25)
        def run_stuck(prefix: str, values: dict, win: int):
            """a.stuck throw-away nodes that publish one constant reading until sensor_stuck fires"""
            lat_list, sample_list = [], []
            for k in range(a.stuck):
                node = ExtraNode(f"gh-test-{prefix}-{k + 1}", a.local_port)
                times = []
                for _ in range(win + 15):
                    times.append(node.publish(values))
                    time.sleep(0.02)
                    if c.wait_event(node.node, "sensor_stuck", times[0], 0.0):
                        break
                t_rx = c.wait_event(node.node, "sensor_stuck", times[0], 2.0)
                node.close()
                cnt = next((n_ev for _, nd, ty, n_ev in list(tap.stored) if nd == node.node and ty == "sensor_stuck"), 0)
                lat = ms(times[cnt - 1], t_rx) if t_rx and 0 < cnt <= len(times) else None   # from the sample that completed the window
                lat_list.append(lat)
                sample_list.append(cnt)
                ev.append(["sensor_stuck", k + 1, None, lat,
                           f"{'/'.join(values)}: event after {cnt} identical samples received (window {win})"])
            return lat_list, sample_list

        win = self.cfg.ai.stuck_window_fast          # temp / hum
        stuck_lat, stuck_samples = run_stuck("stuck", {"temp": 26.0, "hum": 60.0}, win)
        win_slow = self.cfg.ai.stuck_window          # light / soil
        slow_lat, slow_samples = run_stuck("stuckls", {"light": 50.0, "soil": 40.0}, win_slow)
        offline = []
        if a.offline:
            nodes = [ExtraNode(f"gh-test-off-{k + 1}", a.local_port) for k in range(a.offline)]
            last = [0.0] * len(nodes)
            for rep in range(6):                      # 3 s of normal traffic, phases spread over a second
                for k, nd in enumerate(nodes):
                    last[k] = nd.publish({"temp": 25.0 + rep * 0.1 + k * 0.01, "hum": 60.0 + rep})
                time.sleep(0.5 + 0.17 * rep / 6)
            limit = self.cfg.ai.offline_after_s + 20
            for k, nd in enumerate(nodes):
                t_rx = c.wait_event(nd.node, "node_offline", last[k], max(1.0, limit - (now() - last[k])))
                offline.append(None if t_rx is None else round(t_rx - last[k], 3))
                ev.append(["node_offline", k + 1, None, None if t_rx is None else round((t_rx - last[k]) * 1000, 1),
                           f"silent without LWT, offline_after_s={self.cfg.ai.offline_after_s:g}"])
                nd.close()
        self.csv["events.csv"] = (["event", "run", "stored_ms", "cloud_ms", "note"], ev)
        self.out["events"] = {
            "threshold": {"node_publish_to_event_stored_ms": stats(stored), "node_publish_to_cloud_ms": stats(pushed)},
            "sensor_stuck": {"metrics": "temp,hum", "stuck_window_samples": win,
                             "samples_until_event": stats(stuck_samples),
                             "last_sample_to_cloud_ms": stats(stuck_lat)},
            "sensor_stuck_light_soil": {"metrics": "light,soil", "stuck_window_samples": win_slow,
                                        "samples_until_event": stats(slow_samples),
                                        "last_sample_to_cloud_ms": stats(slow_lat)},
            "node_offline_no_lwt": {"configured_offline_after_s": self.cfg.ai.offline_after_s,
                                    "silence_to_cloud_event_s": stats(offline)}}

    # ---- d) gateway restart
    def restart(self) -> None:
        a, tap = self.a, self.tap
        print(f"[4/6] gateway restart x{a.restarts}")
        rows = []
        for i in range(a.restarts):
            self.rt.stop()
            time.sleep(0.3)
            n_up, n_conn = len(tap.link_up), len(tap.connects)
            t0 = now()
            self.new_gateway()
            self.wait(lambda: {SENSOR, RELAY} <= {d for d, _, ack in tap.connects[n_conn:] if ack}, 20, "children after restart")
            t_up = next(t for t in tap.link_up[n_up:])
            conn = {d: (tp, ta) for d, tp, ta in tap.connects[n_conn:] if ta}
            first_tel = self.first_telemetry_after(t0)
            rows.append(["gateway_restart", i + 1, ms(t0, t_up), ms(t0, conn[SENSOR][1]), ms(t0, conn[RELAY][1]),
                         ms(t0, first_tel), "", ""])
            time.sleep(0.5)
        self.csv["recovery.csv"] = (["scenario", "run", "link_up_ms", "sensor_announced_ms", "relay_announced_ms",
                                     "first_telemetry_ms", "outage_s", "telemetry_lost_in_outage"], rows)
        self.out["gateway_restart"] = {"runs": a.restarts, "definition": "ms after the new gateway process starts",
                                       "cloud_link_up_ms": stats([r[2] for r in rows]),
                                       "sensor_announced_to_cloud_ms": stats([r[3] for r in rows]),
                                       "relay_announced_to_cloud_ms": stats([r[4] for r in rows]),
                                       "first_telemetry_published_ms": stats([r[5] for r in rows])}

    def first_telemetry_after(self, t0: float) -> float | None:
        end = time.time() + 10
        while time.time() < end:
            ts = [tp for (k, _, _), (tp, _) in list(self.tap.pub.items()) if k == "tel" and tp >= t0]
            if ts:
                return min(ts)
            time.sleep(0.01)
        return None

    # ---- e) cloud outage
    def outage(self) -> None:
        a, tap, n = self.a, self.tap, self.nodes
        durations = [float(x) for x in str(a.outage_s).split(",") if x.strip()]
        print(f"[5/6] cloud broker outage, durations {durations} s")
        rows = []
        for i, dur in enumerate(durations):
            n_up, n_conn = len(tap.link_up), len(tap.connects)
            t_down = now()
            self.cloud_b.stop()
            time.sleep(dur)
            t_back = self.cloud_b.start()
            self.wait(lambda: len(tap.link_up) > n_up and {SENSOR, RELAY} <= {d for d, _, ack in tap.connects[n_conn:] if ack},
                      90, "reconnect after outage")
            t_link = next(t for t in tap.link_up[n_up:] if t >= t_back)
            t_ack = max(ta for d, _, ta in tap.connects[n_conn:] if ta)
            window = [k for k, t in list(n.t_pub.items()) if k[0] == SENSOR and t_down <= t < t_back]
            lost = sum(1 for k in window if ("tel", SENSOR, k[1]) not in tap.pub or tap.pub[("tel", SENSOR, k[1])][1] is None)
            rows.append(["cloud_outage", i + 1, ms(t_back, t_link), None, ms(t_back, t_ack), None, dur, f"{lost}/{len(window)}"])
            time.sleep(1.0)
        old = self.csv["recovery.csv"]
        self.csv["recovery.csv"] = (old[0], old[1] + rows)
        self.out["cloud_outage"] = {
            "runs": len(rows),
            "definition": "ms after the cloud broker process is (re)started; it accepts connections ~20 ms later",
            "per_run": [{"outage_s": r[6], "gateway_reconnected_ms": r[2], "children_announced_ms": r[4],
                         "sensor_samples_never_reached_broker": r[7]} for r in rows],
            "gateway_reconnected_ms": stats([r[2] for r in rows]),
            "children_announced_ms": stats([r[4] for r in rows]),
            "sensor_samples_in_outage_window": sum(int(r[7].split("/")[1]) for r in rows),
            "never_reached_cloud_broker": sum(int(r[7].split("/")[0]) for r in rows),
            "note": "paho retries with a back-off that doubles from 1 s up to 30 s (TbGatewayLink); after the broker "
                    "is back the gateway waits for the next scheduled attempt, so the delay is whatever is left of "
                    "the current back-off interval (worst case about 30 s, see the per-run table). The hub does "
                    "not buffer telemetry while the link is down"}

    # ---- output
    def write(self, out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        for name, (head, rows) in self.csv.items():
            with (out / name).open("w", newline="", encoding="utf-8") as f:
                f.write(f"# {SCOPE}\n")
                w = csv.writer(f)
                w.writerow(head)
                w.writerows(rows)
        summary = {"scope": SCOPE, "generated": datetime.now().isoformat(timespec="seconds"),
                   "environment": environment(self.exe), "parameters": {k: v for k, v in vars(self.a).items()
                                                                        if k not in ("out", "mosquitto")},
                   **self.out}
        (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        (out / "summary.md").write_text(markdown(summary), encoding="utf-8")
        try:
            plots(self, out)
        except ImportError:
            print("matplotlib not installed: PNG plots skipped (run with: uv run --with matplotlib greenhouse-measure)")


def environment(exe: str) -> dict:
    ver = ""
    try:
        ver = subprocess.run([exe, "-h"], capture_output=True, text=True, timeout=5).stdout.splitlines()[0]
    except Exception:  # noqa: BLE001
        pass
    return {"os": platform.platform(), "cpu": platform.processor(), "cores": os.cpu_count(),
            "python": sys.version.split()[0], "paho_mqtt": mqtt.__version__ if hasattr(mqtt, "__version__") else "2.x",
            "broker": ver.replace("mosquitto version", "Mosquitto").split(" terminating")[0] or "mosquitto",
            "transport": "TCP loopback 127.0.0.1, MQTT 3.1.1, QoS 0 nodes / QoS 1 gateway"}


def markdown(s: dict) -> str:
    def row(name, d, unit="ms"):
        return (f"| {name} | {d['n']} | {d['median']} | {d['mean']} | {d['p95']} | {d['max']} |"
                if d.get("n") else f"| {name} | 0 | - | - | - | - |")
    head = "| metric | N | median | mean | p95 | max |\n|---|---|---|---|---|---|"
    L = [f"# Gateway measurements (software-in-the-loop)\n\n> {SCOPE}\n",
         f"Generated {s['generated']} on {s['environment']['os']}, Python {s['environment']['python']}, "
         f"{s['environment']['broker']}.\n", "## Telemetry (milliseconds)\n", head]
    for node, d in s["telemetry"].items():
        for k in ("node_to_gw", "gw_processing", "puback", "gw_to_cloud", "end_to_end"):
            L.append(row(f"{node} {k.replace('_', ' ')}", d[k + "_ms"]))
        L.append(f"| {node} delivered to the fake cloud | {d['delivered']} | | | | |")
    L += ["\n## RPC round trip (milliseconds)\n", head]
    for k, d in s["rpc"].items():
        for seg in ("cloud_to_gateway", "gateway_to_node", "node_to_gateway", "gateway_to_cloud", "total"):
            L.append(row(f"{k} {seg.replace('_', ' ')}", d[seg + "_ms"]))
        L.append(f"| {k} answered | {d['answered']} | | | | |")
    e = s["events"]
    L += ["\n## Events\n", head,
          row("threshold: node publish -> event stored (ms)", e["threshold"]["node_publish_to_event_stored_ms"]),
          row("threshold: node publish -> event on cloud (ms)", e["threshold"]["node_publish_to_cloud_ms"]),
          row(f"stuck temp/hum: samples until event (window {e['sensor_stuck']['stuck_window_samples']})",
              e["sensor_stuck"]["samples_until_event"]),
          row("stuck temp/hum: last sample -> event on cloud (ms)", e["sensor_stuck"]["last_sample_to_cloud_ms"]),
          row(f"stuck light/soil: samples until event (window {e['sensor_stuck_light_soil']['stuck_window_samples']})",
              e["sensor_stuck_light_soil"]["samples_until_event"]),
          row("stuck light/soil: last sample -> event on cloud (ms)",
              e["sensor_stuck_light_soil"]["last_sample_to_cloud_ms"]),
          row(f"node silent, no LWT: silence -> offline event (s, limit {e['node_offline_no_lwt']['configured_offline_after_s']:g} s)",
              e["node_offline_no_lwt"]["silence_to_cloud_event_s"])]
    g, o = s["gateway_restart"], s["cloud_outage"]
    L += ["\n## Recovery (milliseconds)\n", head,
          row(f"gateway restart x{g['runs']}: cloud link up", g["cloud_link_up_ms"]),
          row("gateway restart: sensor announced to cloud (PUBACK)", g["sensor_announced_to_cloud_ms"]),
          row("gateway restart: relay announced to cloud (PUBACK)", g["relay_announced_to_cloud_ms"]),
          row("gateway restart: first telemetry published", g["first_telemetry_published_ms"]),
          row(f"cloud broker outage ({o['runs']} runs, mixed lengths): gateway reconnected", o["gateway_reconnected_ms"]),
          row("cloud broker outage: both children announced", o["children_announced_ms"]),
          "\n| outage length (s) | gateway reconnected (ms after broker restart) | children announced (ms) | sensor samples lost |\n|---|---|---|---|",
          *[f"| {p['outage_s']:g} | {p['gateway_reconnected_ms']} | {p['children_announced_ms']} | "
            f"{p['sensor_samples_never_reached_broker']} |" for p in o["per_run"]],
          f"\nTelemetry that never reached the cloud broker during the {o['runs']} outages: "
          f"{o['never_reached_cloud_broker']} of {o['sensor_samples_in_outage_window']} sensor samples "
          f"({o['note']}).\n"]
    return "\n".join(L)


def plots(run: Run, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tag = "software-in-the-loop: simulated nodes, loopback brokers, no radio"
    s = run.out

    def col(name, i):
        return [r[i] for r in run.csv[name][1] if r[i] is not None]

    # 1 telemetry
    rows = run.csv["telemetry_latency.csv"][1]
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for node, color in ((SENSOR, "#1f77b4"), (RELAY, "#d95f02")):
        v = [r[6] for r in rows if r[0] == node and r[6] is not None]
        ax[0].hist(v, bins=40, alpha=0.65, label=f"{node} (median {statistics.median(v):.1f} ms)", color=color)
    ax[0].set(xlabel="end-to-end latency (ms)", ylabel="samples", title="Telemetry: node publish -> cloud client")
    ax[0].legend()
    segs = ("node_to_gw", "gw_processing", "gw_to_cloud")
    labels = ("node -> gateway", "gateway processing", "gateway publish -> cloud")
    left = 0.0
    for sg, lb, color in zip(segs, labels, ("#4c78a8", "#f58518", "#54a24b")):
        m = s["telemetry"][SENSOR][sg + "_ms"]["mean"]
        ax[1].barh([SENSOR], [m], left=left, height=0.35, label=f"{lb}: {m:.2f} ms", color=color)
        left += m
    ax[1].set(xlabel="mean time (ms)", title="Where the time goes (sensor node, mean)", ylim=(-0.5, 1.3))
    ax[1].legend(loc="upper right", fontsize=8)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.text(0.5, 0.015, tag, ha="center", va="bottom", fontsize=9, style="italic")
    fig.savefig(out / "telemetry_latency.png", dpi=150)
    plt.close(fig)

    # 2 rpc
    rpc = [r for r in run.csv["rpc_roundtrip.csv"][1] if r[8]]
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for dev, color in ((RELAY, "#d95f02"), (SENSOR, "#1f77b4")):
        v = [r[7] for r in rpc if r[0] == dev]
        if v:
            ax[0].hist(v, bins=25, alpha=0.65, color=color, label=f"{dev} (median {statistics.median(v):.1f} ms, n={len(v)})")
    ax[0].set(xlabel="cloud request -> cloud reply (ms)", ylabel="RPCs", title="RPC round trip")
    ax[0].legend()
    left = 0.0
    for name, i, color in (("cloud -> gateway", 3, "#4c78a8"), ("gateway -> node", 4, "#f58518"),
                           ("node -> gateway", 5, "#e45756"), ("gateway -> cloud", 6, "#54a24b")):
        m = statistics.fmean(r[i] for r in rpc)
        ax[1].barh(["all RPCs"], [m], left=left, height=0.35, label=f"{name}: {m:.2f} ms", color=color)
        left += m
    ax[1].set(xlabel="mean time (ms)", title="Where the time goes (mean)", ylim=(-0.5, 1.5))
    ax[1].legend(loc="upper right", fontsize=8)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.text(0.5, 0.015, tag, ha="center", va="bottom", fontsize=9, style="italic")
    fig.savefig(out / "rpc_roundtrip.png", dpi=150)
    plt.close(fig)

    # 3 events
    e = s["events"]
    fig, ax = plt.subplots(1, 3, figsize=(13, 3.8))
    ax[0].hist(col("events.csv", 3)[: run.a.thresholds], bins=20, color="#4c78a8")
    ax[0].set(xlabel="ms", ylabel="events", title="Threshold event: publish -> cloud")
    st, sl = e["sensor_stuck"], e["sensor_stuck_light_soil"]
    ax[1].bar(["temp/hum\nevent at", "temp/hum\nwindow", "light/soil\nevent at", "light/soil\nwindow"],
              [st["samples_until_event"].get("median", 0), st["stuck_window_samples"],
               sl["samples_until_event"].get("median", 0), sl["stuck_window_samples"]],
              color=["#f58518", "#bbbbbb", "#f58518", "#bbbbbb"])
    ax[1].set(title="Stuck sensor: the event needs a full window", ylabel="samples")
    off = [r[3] / 1000 for r in run.csv["events.csv"][1] if r[0] == "node_offline" and r[3] is not None]
    ax[2].plot(range(1, len(off) + 1), off, "o", color="#e45756")
    ax[2].axhline(e["node_offline_no_lwt"]["configured_offline_after_s"], ls="--", color="grey", label="offline_after_s")
    ax[2].set(xlabel="run", ylabel="seconds of silence", title="Silent node (no LWT) -> offline event", ylim=(28, 33))
    ax[2].legend()
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.text(0.5, 0.015, tag, ha="center", va="bottom", fontsize=9, style="italic")
    fig.savefig(out / "event_detection.png", dpi=150)
    plt.close(fig)

    # 4 recovery
    rec = run.csv["recovery.csv"][1]
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.8))
    g = [r for r in rec if r[0] == "gateway_restart"]
    ax[0].plot([r[1] for r in g], [r[2] for r in g], "o", label="cloud link up")
    ax[0].plot([r[1] for r in g], [max(r[3], r[4]) for r in g], "s", label="both nodes announced (PUBACK)")
    ax[0].set(xlabel="restart #", ylabel="ms after process start", title="Gateway restart")
    ax[0].legend()
    o = [r for r in rec if r[0] == "cloud_outage"]
    ax[1].plot([r[6] for r in o], [r[2] for r in o], "o", ms=8, label="gateway reconnected")
    ax[1].plot([r[6] for r in o], [r[4] for r in o], "s", ms=5, label="both nodes announced")
    ax[1].set(xlabel="cloud broker outage length (s)", ylabel="ms after the broker restarts",
              title="Cloud outage: wait for the next back-off attempt")
    ax[1].legend()
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.text(0.5, 0.015, tag, ha="center", va="bottom", fontsize=9, style="italic")
    fig.savefig(out / "recovery.png", dpi=150)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="measurements", help="folder for CSV, JSON, Markdown and PNG files")
    ap.add_argument("--samples", type=int, default=300, help="telemetry samples per node (default 300)")
    ap.add_argument("--period", type=float, default=0.1, help="seconds between samples (the firmware uses 5)")
    ap.add_argument("--rpcs", type=int, default=60, help="relay RPCs (setRelay)")
    ap.add_argument("--sensor-rpcs", type=int, default=20, help="sensor RPCs (getState)")
    ap.add_argument("--thresholds", type=int, default=30)
    ap.add_argument("--stuck", type=int, default=5)
    ap.add_argument("--offline", type=int, default=5, help="silent nodes; 0 skips the 30 s wait")
    ap.add_argument("--restarts", type=int, default=10)
    ap.add_argument("--outage-s", default="2,4,6,10,20", help="comma list: one cloud outage per length (s); empty skips")
    ap.add_argument("--local-port", type=int, default=18831)
    ap.add_argument("--cloud-port", type=int, default=18832)
    ap.add_argument("--mosquitto", default=None, help="path to the mosquitto executable")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--quick", action="store_true", help="tiny run to check the harness (not for the report)")
    a = ap.parse_args()
    if a.quick:
        a.samples, a.rpcs, a.sensor_rpcs, a.thresholds, a.stuck, a.offline, a.restarts, a.outage_s = 30, 6, 2, 3, 1, 0, 2, "3"
    run = Run(a)
    try:
        run.setup()
        run.telemetry()
        run.rpc()
        run.events()
        run.restart()
        run.outage()
        print("[6/6] writing", a.out)
        run.write(Path(a.out))
    finally:
        run.teardown()
    print(json.dumps({k: v for k, v in run.out.items() if k in ("telemetry",)}, indent=1)[:2000])


if __name__ == "__main__":
    main()
