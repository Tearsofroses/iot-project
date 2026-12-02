"""Wiring of one gateway process: local MQTT bus + CoreIOT link + hub + 1 Hz ticker (+ Telegram).

main.py runs one Runtime until Ctrl+C; measure.py builds and restarts several of them to time the
gateway under test. The wiring is the same code in both, so the measurements describe the real thing.
"""
from __future__ import annotations

import logging
import threading

from . import notify
from .config import Config
from .events import EventStore
from .hub import Hub
from .local_bus import LocalBus
from .recorder import Recorder
from .tb_gateway import TbGatewayLink

log = logging.getLogger(__name__)


class Runtime:
    def __init__(self, cfg: Config, cloud: bool = True, telegram: bool = True) -> None:
        self.cfg = cfg
        hub_ref: dict = {}
        # handle_local / handle_cloud are looked up on every message, so a wrapper installed on the
        # hub instance (measure.py) sees all traffic.
        self.bus = LocalBus(cfg.local_host, cfg.local_port, lambda t, p: hub_ref["hub"].handle_local(t, p))
        self.link: TbGatewayLink | None = None
        if cloud and cfg.coreiot_enabled:
            if not cfg.coreiot_token:
                raise SystemExit("COREIOT_GATEWAY_TOKEN is empty: fill gateway/.env or run with --no-cloud")
            self.link = TbGatewayLink(cfg.coreiot_host, cfg.coreiot_port, cfg.coreiot_token,
                                      on_message=lambda inc: hub_ref["hub"].handle_cloud(inc),
                                      on_connected=lambda: hub_ref["hub"].on_cloud_connected())
        self.hub = Hub(cfg, EventStore(cfg.db), Recorder(cfg.datasets),
                       self.link.send if self.link else None, self.bus.send)
        hub_ref["hub"] = self.hub
        self.notifier = (notify.build(cfg.telegram, self.hub.state, lambda n: self.hub.events.list(limit=n))
                         if telegram else None)
        if self.notifier:
            self.hub.on_event = self.notifier.push
        self._stop = threading.Event()
        self._ticker = threading.Thread(target=self._tick_loop, name="hub-ticker", daemon=True)

    def start(self) -> None:
        self.bus.start()
        if self.link:
            self.link.start()
        if self.notifier:
            self.notifier.start()
        self._ticker.start()

    def stop(self) -> None:
        self._stop.set()
        if self.notifier:
            self.notifier.stop()
        if self.link:
            self.link.stop()
        self.bus.stop()

    def _tick_loop(self) -> None:
        while not self._stop.wait(1.0):
            if self.link and not self.link.connected and self.hub.cloud_online:
                self.hub.on_cloud_disconnected()
            try:
                self.hub.tick()
            except Exception:  # noqa: BLE001
                log.exception("tick failed")
