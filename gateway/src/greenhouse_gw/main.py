"""Entry point: greenhouse-gw --config config.yaml"""
from __future__ import annotations

import argparse
import logging
import threading
import time

import uvicorn

from . import config as config_mod
from .events import EventStore
from .hub import Hub
from .local_bus import LocalBus
from .recorder import Recorder
from .tb_gateway import TbGatewayLink
from .web.app import create_app


def main() -> None:
    ap = argparse.ArgumentParser(description="Greenhouse IoT gateway")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--no-cloud", action="store_true", help="run without CoreIOT (local only)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config_mod.load(args.config)
    log = logging.getLogger("greenhouse_gw")

    hub_ref: dict = {}
    bus = LocalBus(cfg.local_host, cfg.local_port, lambda t, p: hub_ref["hub"].handle_local(t, p))

    link = None
    if cfg.coreiot_enabled and not args.no_cloud:
        if not cfg.coreiot_token:
            raise SystemExit("COREIOT_GATEWAY_TOKEN is empty: fill gateway/.env or run with --no-cloud")
        link = TbGatewayLink(cfg.coreiot_host, cfg.coreiot_port, cfg.coreiot_token,
                             on_message=lambda inc: hub_ref["hub"].handle_cloud(inc),
                             on_connected=lambda: hub_ref["hub"].on_cloud_connected())

    hub = Hub(cfg, EventStore(cfg.db), Recorder(cfg.datasets), link.send if link else None, bus.send)
    hub_ref["hub"] = hub
    bus.start()
    if link:
        link.start()

    def ticker() -> None:
        while True:
            if link and not link.connected and hub.cloud_online:
                hub.on_cloud_disconnected()
            try:
                hub.tick()
            except Exception:  # noqa: BLE001
                log.exception("tick failed")
            time.sleep(1)

    threading.Thread(target=ticker, daemon=True).start()
    cfg.firmware.mkdir(parents=True, exist_ok=True)
    app = create_app(hub, cfg.firmware, cfg.datasets)
    log.info("web UI on http://%s:%s", cfg.web_host, cfg.web_port)
    uvicorn.run(app, host=cfg.web_host, port=cfg.web_port, log_level="warning")


if __name__ == "__main__":
    main()
