"""T09: AI on the gateway - streaming anomaly detection and event rules.

Pure Python, no numpy, so it runs on a Raspberry Pi as is. Everything takes an
explicit timestamp so the tests can drive it.

Detectors
  spike            |z| of a value against its EWMA mean/variance > z_threshold
  sensor_stuck     a metric does not change at all for `stuck_window_fast` samples (temp, hum:
                   12 x 5 s = 60 s) or `stuck_window` samples (light, soil: 60 x 5 s = 300 s)
  fan_ineffective  fan relay on for fan_window_s but temperature did not fall
  threshold        temp > max_temp or soil < min_soil (re-armed after recovery)
  node_offline     LWT "offline" or no data for offline_after_s
Each emits an Event; `anomaly_score` (0..1) summarises the latest z-scores.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import asdict, dataclass, field

from .config import AiConfig

METRICS = ("temp", "hum", "light", "soil")
FAST_STUCK_METRICS = ("temp", "hum")   # DHT20 values never repeat exactly while the sensor works



@dataclass
class Event:
    ts: float
    node: str
    type: str
    severity: str  # info | warning | critical
    message: str
    metric: str | None = None
    value: float | None = None
    score: float | None = None
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class Ewma:
    def __init__(self, alpha: float = 0.05) -> None:
        self.alpha, self.mean, self.var, self.n = alpha, 0.0, 0.0, 0

    def z(self, x: float) -> float:
        """z-score of x against the state *before* x is added."""
        if self.n < 2 or self.var <= 1e-9:
            return 0.0
        return (x - self.mean) / math.sqrt(self.var)

    def add(self, x: float) -> None:
        self.n += 1
        if self.n == 1:
            self.mean = x
            return
        d = x - self.mean
        self.mean += self.alpha * d
        self.var = (1 - self.alpha) * (self.var + self.alpha * d * d)


class GatewayAI:
    def __init__(self, cfg: AiConfig | None = None) -> None:
        self.cfg = cfg or AiConfig()
        self.stats: dict[tuple[str, str], Ewma] = {}
        self.recent: dict[tuple[str, str], deque] = {}
        self.last_seen: dict[str, float] = {}
        self.offline: set[str] = set()
        self.active: set[tuple[str, str, str]] = set()  # (node, type, metric) currently raised
        self.last_emit: dict[tuple[str, str, str], float] = {}
        self.fan_on_since: float | None = None
        self.fan_start_temp: float | None = None
        self.last_temp: float | None = None
        self.scores: dict[str, float] = {}
        self.max_temp, self.min_soil = self.cfg.max_temp, self.cfg.min_soil

    # ---- helpers ----
    def _emit(self, out: list[Event], ev: Event, key_metric: str | None = None) -> None:
        key = (ev.node, ev.type, key_metric or ev.metric or "")
        last = self.last_emit.get(key)
        if key in self.active and last is not None and ev.ts - last < self.cfg.cooldown_s:
            return
        self.active.add(key)
        self.last_emit[key] = ev.ts
        out.append(ev)

    def _clear(self, node: str, typ: str, metric: str = "") -> None:
        self.active.discard((node, typ, metric))

    def anomaly_score(self) -> float:
        return round(max(self.scores.values(), default=0.0), 3)

    # ---- inputs ----
    def on_status(self, node: str, online: bool, ts: float) -> list[Event]:
        out: list[Event] = []
        if online:
            self.last_seen[node] = ts
            if node in self.offline:
                self.offline.discard(node)
                self._clear(node, "node_offline")
                out.append(Event(ts, node, "node_online", "info", f"{node} is back online"))
        elif node not in self.offline:
            self.offline.add(node)
            self._emit(out, Event(ts, node, "node_offline", "critical", f"{node} went offline (LWT)"))
        return out

    def tick(self, ts: float) -> list[Event]:
        """Call about once a second: detects nodes that stopped sending without an LWT."""
        out: list[Event] = []
        for node, seen in list(self.last_seen.items()):
            if node not in self.offline and ts - seen > self.cfg.offline_after_s:
                self.offline.add(node)
                self._emit(out, Event(ts, node, "node_offline", "critical",
                                      f"no data from {node} for {ts - seen:.0f} s"))
        return out

    def on_telemetry(self, node: str, values: dict, ts: float) -> list[Event]:
        out = self.on_status(node, True, ts)
        for m in METRICS:
            v = values.get(m)
            if not isinstance(v, (int, float)) or math.isnan(v):
                continue
            self._check_metric(node, m, float(v), ts, out)
        if "temp" in values and isinstance(values["temp"], (int, float)):
            self.last_temp = float(values["temp"])
        if "r1" in values:
            self._check_fan(node, bool(values["r1"]), ts, out)
        return out

    def _stuck_window(self, metric: str) -> int:
        """Samples without any change before `metric` is reported stuck (see AiConfig)."""
        return self.cfg.stuck_window_fast if metric in FAST_STUCK_METRICS else self.cfg.stuck_window

    def _check_metric(self, node: str, m: str, v: float, ts: float, out: list[Event]) -> None:
        key = (node, m)
        st = self.stats.setdefault(key, Ewma())
        z = st.z(v) if st.n >= self.cfg.warmup else 0.0
        self.scores[f"{node}.{m}"] = min(1.0, abs(z) / (1.5 * self.cfg.z_threshold))
        if abs(z) > self.cfg.z_threshold:
            self._emit(out, Event(ts, node, "spike", "warning",
                                  f"{m} jumped to {v:.1f} (mean {st.mean:.1f}, z={z:+.1f})",
                                  m, v, round(abs(z), 2)))
        else:
            self._clear(node, "spike", m)
        st.add(v)

        win = self.recent.setdefault(key, deque(maxlen=self._stuck_window(m)))
        win.append(v)
        if len(win) == win.maxlen and max(win) - min(win) < 1e-6:
            self._emit(out, Event(ts, node, "sensor_stuck", "warning",
                                  f"{m} stuck at {v:.2f} for {len(win)} samples", m, v))
        elif len(win) >= 2 and win[-1] != win[-2]:
            self._clear(node, "sensor_stuck", m)

        if m == "temp":
            if v > self.max_temp:
                self._emit(out, Event(ts, node, "threshold", "critical",
                                      f"temperature {v:.1f} °C above {self.max_temp:.1f} °C", m, v))
            elif v < self.max_temp - 1:
                self._clear(node, "threshold", m)
        if m == "soil":
            if v < self.min_soil:
                self._emit(out, Event(ts, node, "threshold", "critical",
                                      f"soil moisture {v:.1f} % below {self.min_soil:.0f} %", m, v))
            elif v > self.min_soil + 5:
                self._clear(node, "threshold", m)

    def _check_fan(self, relay_node: str, fan_on: bool, ts: float, out: list[Event]) -> None:
        if not fan_on:
            self.fan_on_since = self.fan_start_temp = None
            self._clear(relay_node, "fan_ineffective")
            return
        if self.fan_on_since is None:
            self.fan_on_since, self.fan_start_temp = ts, self.last_temp
            return
        if (ts - self.fan_on_since >= self.cfg.fan_window_s and self.fan_start_temp is not None
                and self.last_temp is not None and self.last_temp >= self.fan_start_temp):
            self._emit(out, Event(ts, relay_node, "fan_ineffective", "warning",
                                  f"fan on for {(ts - self.fan_on_since) / 60:.0f} min but temperature "
                                  f"went {self.fan_start_temp:.1f} -> {self.last_temp:.1f} °C",
                                  "temp", self.last_temp))
