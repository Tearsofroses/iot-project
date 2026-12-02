import pytest

from greenhouse_gw.config import AiConfig, Config
from greenhouse_gw.events import EventStore
from greenhouse_gw.hub import Hub
from greenhouse_gw.recorder import Recorder


class Clock:
    def __init__(self, t: float = 1_700_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def hub(tmp_path, clock):
    cfg = Config(ai=AiConfig(warmup=5, stuck_window=10, stuck_window_fast=6, cooldown_s=60, fan_window_s=120))
    cloud, local = [], []
    h = Hub(cfg, EventStore(":memory:"), Recorder(tmp_path / "ds"), cloud.append,
            lambda t, p: local.append((t, p)), clock=clock)
    h.cloud_sent, h.local_sent = cloud, local
    h.on_cloud_connected()
    return h
