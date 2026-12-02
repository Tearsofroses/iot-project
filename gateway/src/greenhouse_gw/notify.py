"""Optional alert channel: gateway events -> Telegram chat (Bot API over HTTPS, stdlib only).

Disabled unless config.yaml has `telegram.enabled: true` AND TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID
are set in .env. It complements, and does not replace, the CoreIOT notifications of T13.

    Hub._handle_events --on_event--> Notifier.push (non-blocking queue)
                                       |-> worker thread: rate limit -> sendMessage
    chat "/status" "/events" "/help" -> poll thread (getUpdates) -> reply, only from the configured chat

The HTTP layer is one injectable callable `api(method, payload, timeout) -> dict`, so the unit tests
(tests/test_notify.py) run without a token and without network.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime
from typing import Callable

from .ai import Event
from .config import TelegramConfig

log = logging.getLogger(__name__)
SEVERITY = {"info": 0, "warning": 1, "critical": 2}
ICON = {"info": "i", "warning": "!", "critical": "!!"}
Api = Callable[..., dict]


class TelegramApi:
    """Default transport: POST https://api.telegram.org/bot<token>/<method> with a JSON body."""

    def __init__(self, token: str) -> None:
        self._token = token

    def __call__(self, method: str, payload: dict, timeout: float = 15.0) -> dict:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self._token}/{method}",
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https host
            return json.loads(r.read())


def format_event(ev: Event, event_id: int | None = None) -> str:
    when = datetime.fromtimestamp(ev.ts).strftime("%Y-%m-%d %H:%M:%S")
    head = f"[{ev.severity.upper()}] {ev.node}: {ev.type}"
    tail = f"{when}" + (f"  (event #{event_id})" if event_id is not None else "")
    return f"{head}\n{ev.message}\n{tail}"


def format_status(state: dict) -> str:
    lines = [f"CoreIOT link: {'online' if state.get('cloud_online') else 'offline'}   "
             f"anomaly score: {state.get('anomaly_score', 0)}"]
    th = state.get("thresholds", {})
    lines.append(f"thresholds: max_temp {th.get('max_temp')} C, min_soil {th.get('min_soil')} %")
    for nid, n in state.get("nodes", {}).items():
        tel = n.get("telemetry", {})
        if n.get("online"):
            keys = [f"{k} {tel[k]}" for k in ("temp", "hum", "light", "soil") if k in tel]
            keys += [f"{k} {tel[k]}" for k in ("r1", "r2", "r3", "r4", "mode") if k in tel]
            lines.append(f"{nid}: online, {', '.join(keys) or 'no data yet'}")
        else:
            lines.append(f"{nid}: OFFLINE")
    return "\n".join(lines)


class Notifier:
    def __init__(self, cfg: TelegramConfig, api: Api | None = None,
                 state: Callable[[], dict] | None = None,
                 recent_events: Callable[[int], list[dict]] | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.cfg = cfg
        self.api: Api = api or TelegramApi(cfg.token)
        self.state, self.recent_events, self.clock = state, recent_events, clock
        self.min_level = SEVERITY.get(cfg.min_severity, 1)
        self._queue: queue.Queue[tuple[Event, int | None]] = queue.Queue(maxsize=200)
        self._sent: deque[float] = deque()      # send times inside the last 60 s (rate limit)
        self.suppressed = 0                     # alerts dropped by the rate limit since the last send
        self.stats = {"sent": 0, "suppressed_total": 0, "errors": 0, "commands": 0}
        self._offset = 0
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    # ---------------------------------------------------------------- outgoing alerts
    def wants(self, ev: Event) -> bool:
        return SEVERITY.get(ev.severity, 0) >= self.min_level

    def push(self, ev: Event, event_id: int | None = None) -> bool:
        """Called from Hub._handle_events: never blocks, never raises."""
        if not self.wants(ev):
            return False
        try:
            self._queue.put_nowait((ev, event_id))
        except queue.Full:
            self.stats["suppressed_total"] += 1
            return False
        return True

    def flush(self) -> int:
        """Deliver everything queued now (the worker thread calls this; tests call it directly)."""
        n = 0
        while True:
            try:
                ev, eid = self._queue.get_nowait()
            except queue.Empty:
                return n
            n += int(self._deliver(format_event(ev, eid)))

    def _deliver(self, text: str) -> bool:
        now = self.clock()
        while self._sent and now - self._sent[0] >= 60:
            self._sent.popleft()
        if len(self._sent) >= max(1, self.cfg.rate_limit_per_min):
            self.suppressed += 1
            self.stats["suppressed_total"] += 1
            return False
        if self.suppressed:
            text += f"\n(+{self.suppressed} more alert(s) held back by the rate limit)"
        if not self._send(text):
            return False
        self._sent.append(now)
        self.suppressed = 0
        self.stats["sent"] += 1
        return True

    def _send(self, text: str) -> bool:
        try:
            res = self.api("sendMessage", {"chat_id": self.cfg.chat_id, "text": text,
                                           "disable_web_page_preview": True})
            if not res.get("ok", False):
                raise RuntimeError(str(res.get("description", "not ok")))
            return True
        except Exception as e:  # noqa: BLE001 - network or bot errors must not reach the gateway
            self.stats["errors"] += 1
            log.warning("telegram sendMessage failed: %s: %s", type(e).__name__, e)
            return False

    # ---------------------------------------------------------------- incoming commands
    def handle_update(self, upd: dict) -> str | None:
        """Answer one getUpdates item; ignores every chat except the configured one."""
        msg = upd.get("message") or {}
        if str(msg.get("chat", {}).get("id", "")) != str(self.cfg.chat_id):
            return None
        words = (msg.get("text") or "").strip().split()
        if not words or not words[0].startswith("/"):
            return None
        cmd = words[0].split("@")[0].lower()
        self.stats["commands"] += 1
        if cmd == "/status" and self.state:
            reply = format_status(self.state())
        elif cmd == "/events" and self.recent_events:
            evs = self.recent_events(5)
            reply = "\n".join(f"#{e['id']} {e['severity']} {e['node']} {e['type']}: {e['message']}"
                              for e in evs) or "no events yet"
        elif cmd in ("/start", "/help"):
            reply = "Greenhouse gateway bot. Commands: /status (nodes and sensors), /events (last 5 events)."
        else:
            reply = "Unknown command. Try /help."
        self._send(reply)
        return reply

    def poll_once(self, timeout: int = 0) -> int:
        try:
            res = self.api("getUpdates", {"offset": self._offset, "timeout": timeout,
                                          "allowed_updates": ["message"]}, timeout + 10)
        except Exception as e:  # noqa: BLE001
            self.stats["errors"] += 1
            log.warning("telegram getUpdates failed: %s: %s", type(e).__name__, e)
            return -1
        items = res.get("result", []) if res.get("ok") else []
        for upd in items:
            self._offset = max(self._offset, int(upd.get("update_id", 0)) + 1)
            self.handle_update(upd)
        return len(items)

    # ---------------------------------------------------------------- threads
    def start(self) -> None:
        self._stop.clear()
        self._threads = [threading.Thread(target=self._worker, name="tg-alerts", daemon=True)]
        if self.cfg.poll_commands:
            self._threads.append(threading.Thread(target=self._poller, name="tg-commands", daemon=True))
        for t in self._threads:
            t.start()
        log.info("telegram alerts on (min severity %s, <= %d/min)", self.cfg.min_severity,
                 self.cfg.rate_limit_per_min)

    def stop(self) -> None:
        self._stop.set()

    def _worker(self) -> None:
        while not self._stop.wait(0.5):
            self.flush()

    def _poller(self) -> None:
        while not self._stop.is_set():
            if self.poll_once(timeout=20) < 0:
                self._stop.wait(10)   # back off after a network error


def build(cfg: TelegramConfig, state: Callable[[], dict], recent_events: Callable[[int], list[dict]]) -> Notifier | None:
    """Notifier for main.py, or None when the channel is off or not configured."""
    if not cfg.enabled:
        return None
    if not cfg.usable:
        log.warning("telegram.enabled is true but TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID are empty: alerts off")
        return None
    return Notifier(cfg, state=state, recent_events=recent_events)
