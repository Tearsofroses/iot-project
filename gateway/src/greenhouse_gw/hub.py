"""T08: the gateway core. Routes data between the local MQTT bus and CoreIOT.

    nodes --gh/<node>/telemetry--> Hub --v1/gateway/telemetry--> CoreIOT
    CoreIOT --v1/gateway/rpc--> Hub --gh/<node>/cmd--> node --cmd/resp--> Hub --> CoreIOT
    CoreIOT --v1/gateway/attributes--> Hub --gh/<node>/attr--> node   (thresholds, OTA)

Transport is injected (`cloud_send`, `local_send`), so the whole routing logic is
tested without brokers (tests/test_hub.py).
"""
from __future__ import annotations

import itertools
import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from .ai import METRICS, Event, GatewayAI
from .config import Config
from .events import EventStore
from .recorder import Recorder
from .tb_gateway import Incoming, TbGatewayProtocol

log = logging.getLogger(__name__)
HISTORY_LEN = 1440          # 2 h at one sample per 5 s
SNAPSHOT_S = 600            # event snapshot: 10 min of data before the event
RPC_TIMEOUT_S = 10


@dataclass
class NodeState:
    node_id: str
    profile: str
    online: bool = False
    last_seen: float = 0.0
    telemetry: dict = field(default_factory=dict)
    attributes: dict = field(default_factory=dict)
    shared: dict = field(default_factory=dict)
    cloud_connected: bool = False


@dataclass
class Pending:
    node: str
    method: str
    created: float
    cloud: tuple[str, Any] | None = None          # (tb device, tb rpc id) when CoreIOT asked
    done: threading.Event = field(default_factory=threading.Event)
    response: dict | None = None


class Hub:
    def __init__(self, cfg: Config, events: EventStore, recorder: Recorder,
                 cloud_send: Callable[[tuple[str, dict]], None] | None,
                 local_send: Callable[[str, Any], None], clock: Callable[[], float] = time.time) -> None:
        self.cfg = cfg
        self.events = events
        self.recorder = recorder
        self.cloud_send = cloud_send
        self.local_send = local_send
        self.clock = clock
        self.proto = TbGatewayProtocol()
        self.ai = GatewayAI(cfg.ai)
        self.nodes = {n: NodeState(n, p) for n, p in cfg.nodes.items()}
        self.history: dict[str, deque] = {n: deque(maxlen=HISTORY_LEN) for n in cfg.nodes}
        self.pending: dict[int, Pending] = {}
        self._ids = itertools.count(1)
        self._lock = threading.RLock()
        self._last_stats = 0.0
        self.cloud_online = False
        self.on_event: Callable[[Event, int], None] | None = None   # e.g. Telegram notifier
        self.stats = {"local_rx": 0, "cloud_tx": 0, "rpc_from_cloud": 0, "events": 0}

    # ------------------------------------------------------------------ cloud helpers
    def _cloud(self, msg: tuple[str, dict]) -> None:
        if self.cloud_send and self.cloud_online:
            try:
                self.cloud_send(msg)
                self.stats["cloud_tx"] += 1
            except Exception:  # noqa: BLE001 - never let the cloud link break local control
                log.exception("cloud send failed")

    def _cloud_connect_node(self, n: NodeState) -> None:
        self._cloud(self.proto.connect(n.node_id, n.profile))
        n.cloud_connected = True
        if n.attributes:
            self._cloud(self.proto.attributes(n.node_id, n.attributes))
        self._cloud(self.proto.attributes_request(n.node_id))

    def on_cloud_connected(self) -> None:
        with self._lock:
            self.cloud_online = True
            for n in self.nodes.values():
                n.cloud_connected = False
                if n.online:
                    self._cloud_connect_node(n)

    def on_cloud_disconnected(self) -> None:
        self.cloud_online = False

    # ------------------------------------------------------------------ local side
    def _node(self, node_id: str) -> NodeState:
        if node_id not in self.nodes:  # unknown nodes are accepted with a generic profile
            self.nodes[node_id] = NodeState(node_id, "GH Node")
            self.history[node_id] = deque(maxlen=HISTORY_LEN)
        return self.nodes[node_id]

    def handle_local(self, topic: str, payload: bytes) -> None:
        parts = topic.split("/")
        if len(parts) < 3 or parts[0] != "gh":
            return
        node_id, kind = parts[1], "/".join(parts[2:])
        if kind in ("cmd", "attr"):
            return  # our own downlink echoed back
        now = self.clock()
        with self._lock:
            self.stats["local_rx"] += 1
            n = self._node(node_id)
            if kind == "status":
                online = payload.decode(errors="ignore").strip().lower() == "online"
                self._set_online(n, online, now)
                self._handle_events(self.ai.on_status(node_id, online, now))
                return
            try:
                data = json.loads(payload or b"{}")
            except ValueError:
                log.warning("bad JSON from %s on %s", node_id, topic)
                return
            if kind == "telemetry":
                self._on_telemetry(n, data, now)
            elif kind == "attributes":
                n.attributes.update(data)
                if not n.online:
                    self._set_online(n, True, now)
                elif self.cloud_online:
                    self._cloud(self.proto.attributes(node_id, data))
            elif kind == "cmd/resp":
                self._on_response(data)

    def _set_online(self, n: NodeState, online: bool, now: float) -> None:
        if online:
            n.last_seen = now
        if n.online == online:
            return
        n.online = online
        log.info("%s is %s", n.node_id, "online" if online else "offline")
        if online and self.cloud_online:
            self._cloud_connect_node(n)
        elif not online and n.cloud_connected:
            self._cloud(self.proto.disconnect(n.node_id))
            n.cloud_connected = False

    def _on_telemetry(self, n: NodeState, data: dict, now: float) -> None:
        if not n.online:
            self._set_online(n, True, now)
        n.last_seen = now
        n.telemetry.update(data)
        self.history[n.node_id].append((now, data))
        self._cloud(self.proto.telemetry(n.node_id, data, int(now * 1000)))
        if n.profile == "GH Sensor":
            self.recorder.feed(data)
        self._handle_events(self.ai.on_telemetry(n.node_id, data, now))

    def _on_response(self, data: dict) -> None:
        try:
            rid = int(data.get("id"))
        except (TypeError, ValueError):
            return
        p = self.pending.pop(rid, None)
        if not p:
            return
        p.response = data
        p.done.set()
        if p.cloud:
            device, tb_id = p.cloud
            body = data.get("result", {}) if data.get("ok", True) else {"error": data.get("error", "failed")}
            self._cloud(self.proto.rpc_reply(device, tb_id, body))

    # ------------------------------------------------------------------ commands
    def send_command(self, node: str, method: str, params: dict | None = None,
                     cloud: tuple[str, Any] | None = None) -> Pending:
        with self._lock:
            rid = next(self._ids)
            p = Pending(node, method, self.clock(), cloud)
            self.pending[rid] = p
        self.local_send(f"gh/{node}/cmd", {"id": rid, "method": method, "params": params or {}})
        return p

    def command(self, node: str, method: str, params: dict | None = None,
                timeout: float = RPC_TIMEOUT_S) -> dict:
        """Blocking call used by the web UI."""
        p = self.send_command(node, method, params)
        if not p.done.wait(timeout):
            return {"ok": False, "error": f"{node} did not answer in {timeout:.0f} s"}
        return p.response or {"ok": False}

    # ------------------------------------------------------------------ cloud side
    def handle_cloud(self, inc: Incoming) -> None:
        with self._lock:
            if inc.kind == "rpc" and inc.device:
                self.stats["rpc_from_cloud"] += 1
                method = inc.data.get("method", "")
                params = inc.data.get("params") or {}
                if isinstance(params, str):  # dashboards sometimes send params as a JSON string
                    try:
                        params = json.loads(params)
                    except ValueError:
                        params = {"value": params}
                if inc.device not in self.nodes:
                    self._cloud(self.proto.rpc_reply(inc.device, inc.request_id, {"error": "unknown device"}))
                    return
                self.send_command(inc.device, method, params, cloud=(inc.device, inc.request_id))
            elif inc.kind in ("attributes", "attr_response") and inc.device:
                self._apply_shared(inc.device, inc.data)
            elif inc.kind == "gateway_rpc":
                self._gateway_rpc(str(inc.request_id), inc.data)

    def _apply_shared(self, device: str, data: dict) -> None:
        if device not in self.nodes or not data:
            return
        n = self.nodes[device]
        n.shared.update(data)
        if "max_temp" in data:
            self.ai.max_temp = float(data["max_temp"])
        if "min_soil" in data:
            self.ai.min_soil = float(data["min_soil"])
        self.local_send(f"gh/{device}/attr", data)

    def _gateway_rpc(self, req_id: str, msg: dict) -> None:
        method = msg.get("method")
        if method == "getEvents":
            body: dict = {"events": self.events.list(limit=10)}
        elif method == "clearEvents":
            body = {"deleted": self.events.clear()}
        elif method == "getState":
            body = self.state()
        else:
            body = {"error": f"unknown method {method}"}
        self._cloud(self.proto.own_rpc_reply(req_id, body))

    # ------------------------------------------------------------------ AI events
    def snapshot(self, node: str, now: float) -> dict:
        series = {}
        for nid in {node, *[n for n, s in self.nodes.items() if s.profile == "GH Sensor"]}:
            pts = [(ts, v) for ts, v in self.history.get(nid, []) if now - ts <= SNAPSHOT_S]
            series[nid] = {"ts": [round(ts, 1) for ts, _ in pts],
                           **{m: [v.get(m) for _, v in pts] for m in (*METRICS, "r1", "r2", "r3", "r4")
                              if any(m in v for _, v in pts)}}
        return {"from": now - SNAPSHOT_S, "to": now, "series": series}

    def _handle_events(self, evs: list[Event]) -> None:
        for ev in evs:
            eid = self.events.add(ev, self.snapshot(ev.node, ev.ts))
            self.stats["events"] += 1
            log.info("event #%d %s/%s: %s", eid, ev.node, ev.type, ev.message)
            if self.on_event:
                try:
                    self.on_event(ev, eid)
                except Exception:  # noqa: BLE001 - an alert channel must never break routing
                    log.exception("event hook failed")
            self._cloud(self.proto.own_telemetry({
                "event": ev.type, "event_severity": ev.severity, "event_node": ev.node,
                "event_message": ev.message, "event_id": eid,
                "anomaly_score": self.ai.anomaly_score()}, int(ev.ts * 1000)))

    # ------------------------------------------------------------------ periodic
    def tick(self) -> None:
        now = self.clock()
        with self._lock:
            evs = self.ai.tick(now)
            for nid in {e.node for e in evs if e.type == "node_offline"}:
                self._set_online(self.nodes[nid], False, now)
            self._handle_events(evs)
            for rid, p in list(self.pending.items()):
                if now - p.created > RPC_TIMEOUT_S:
                    del self.pending[rid]
                    if p.cloud:
                        self._cloud(self.proto.rpc_reply(p.cloud[0], p.cloud[1],
                                                         {"error": f"{p.node} timeout"}))
            if now - self._last_stats >= 10:
                self._last_stats = now
                self._cloud(self.proto.own_telemetry({
                    "anomaly_score": self.ai.anomaly_score(),
                    "nodes_online": sum(n.online for n in self.nodes.values()),
                    "events_total": self.events.count(), **self.stats}))

    # ------------------------------------------------------------------ views
    def state(self) -> dict:
        with self._lock:
            return {
                "cloud_online": self.cloud_online,
                "anomaly_score": self.ai.anomaly_score(),
                "thresholds": {"max_temp": self.ai.max_temp, "min_soil": self.ai.min_soil},
                "stats": dict(self.stats),
                "nodes": {nid: {"profile": n.profile, "online": n.online,
                                "age_s": round(self.clock() - n.last_seen, 1) if n.last_seen else None,
                                "telemetry": n.telemetry, "attributes": n.attributes,
                                "shared": n.shared} for nid, n in self.nodes.items()},
            }

    def history_of(self, node: str, seconds: float = 3600) -> dict:
        now = self.clock()
        with self._lock:
            pts = [(ts, v) for ts, v in self.history.get(node, []) if now - ts <= seconds]
        keys = sorted({k for _, v in pts for k, x in v.items() if isinstance(x, (int, float))})
        return {"ts": [ts for ts, _ in pts], **{k: [v.get(k) for _, v in pts] for k in keys}}
