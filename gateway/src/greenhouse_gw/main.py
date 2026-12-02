"""Entry point: greenhouse-gw --config config.yaml"""
from __future__ import annotations

import argparse
import logging

import uvicorn

from . import config as config_mod
from .runtime import Runtime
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

    rt = Runtime(cfg, cloud=not args.no_cloud)
    rt.start()
    hub = rt.hub

    cfg.firmware.mkdir(parents=True, exist_ok=True)
    app = create_app(hub, cfg.firmware, cfg.datasets)
    log.info("web UI on http://%s:%s", cfg.web_host, cfg.web_port)
    uvicorn.run(app, host=cfg.web_host, port=cfg.web_port, log_level="warning")


if __name__ == "__main__":
    main()
