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
    # sensor_stuck needs this many samples with no change at all. temp and hum come from the DHT20
    # with 0.01 resolution and noise, so an exactly constant value means a frozen sensor: 12 samples
    # are 60 s at the firmware's 5 s publishing period (objective O6). light and soil are whole
    # percentages that can repeat legitimately, so they keep the long window (60 samples = 300 s).
    stuck_window_fast: int = 12
    stuck_window: int = 60
    fan_window_s: float = 300


@dataclass
class TelegramConfig:
    """Optional Telegram alert channel (notify.py). Token and chat id come from .env."""
    enabled: bool = False
    token: str = ""
    chat_id: str = ""
    min_severity: str = "warning"      # info | warning | critical
    rate_limit_per_min: int = 10       # alerts above this are counted, not sent
    poll_commands: bool = True         # answer /status and /events from the configured chat

    @property
    def usable(self) -> bool:
        return self.enabled and bool(self.token) and bool(self.chat_id)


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
    telegram: TelegramConfig = field(default_factory=TelegramConfig)


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))


def _telegram(tg: dict) -> TelegramConfig:
    return TelegramConfig(
        enabled=bool(tg.get("enabled", False)),
        token=os.environ.get("TELEGRAM_BOT_TOKEN", str(tg.get("token", ""))),
        chat_id=str(os.environ.get("TELEGRAM_CHAT_ID", tg.get("chat_id", ""))),
        min_severity=str(tg.get("min_severity", "warning")),
        rate_limit_per_min=int(tg.get("rate_limit_per_min", 10)),
        poll_commands=bool(tg.get("poll_commands", True)),
    )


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
        telegram=_telegram(raw.get("telegram") or {}),
    )
    if raw.get("nodes"):
        cfg.nodes = dict(raw["nodes"])
    base = path.parent
    cfg.db = base / st.get("db", "data/gateway.db")
    cfg.datasets = base / st.get("datasets", "data/datasets")
    cfg.firmware = base / st.get("firmware", "firmware")
    return cfg
