"""Configuration: config.yaml + environment (.env) for secrets."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class AiConfig:
    offline_after_s: float = 30
    z_threshold: float = 4.0
    cooldown_s: float = 300
    max_temp: float = 35.0
    min_soil: float = 20.0
    warmup: int = 20
    stuck_window: int = 60
    fan_window_s: float = 300


@dataclass
class Config:
    local_host: str = "localhost"
    local_port: int = 1883
    coreiot_host: str = "app.coreiot.io"
    coreiot_port: int = 1883
    coreiot_token: str = ""
    coreiot_enabled: bool = True
    nodes: dict[str, str] = field(default_factory=lambda: {"gh-sensor-01": "GH Sensor", "gh-relay-01": "GH Relay"})
    web_host: str = "0.0.0.0"
    web_port: int = 8080
    db: Path = Path("data/gateway.db")
    datasets: Path = Path("data/datasets")
    firmware: Path = Path("firmware")
    ai: AiConfig = field(default_factory=AiConfig)


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))


def load(path: str | Path = "config.yaml") -> Config:
    path = Path(path)
    _load_dotenv(path.parent / ".env")
    raw = yaml.safe_load(path.read_text()) if path.exists() else {}
    raw = raw or {}
    lm, ci, web, st = (raw.get(k, {}) or {} for k in ("local_mqtt", "coreiot", "web", "storage"))
    cfg = Config(
        local_host=lm.get("host", "localhost"),
        local_port=int(lm.get("port", 1883)),
        coreiot_host=ci.get("host", "app.coreiot.io"),
        coreiot_port=int(ci.get("port", 1883)),
        coreiot_token=os.environ.get("COREIOT_GATEWAY_TOKEN", ci.get("token", "")),
        coreiot_enabled=bool(ci.get("enabled", True)),
        web_host=web.get("host", "0.0.0.0"),
        web_port=int(web.get("port", 8080)),
        ai=AiConfig(**(raw.get("ai") or {})),
    )
    if raw.get("nodes"):
        cfg.nodes = dict(raw["nodes"])
    base = path.parent
    cfg.db = base / st.get("db", "data/gateway.db")
    cfg.datasets = base / st.get("datasets", "data/datasets")
    cfg.firmware = base / st.get("firmware", "firmware")
    return cfg
