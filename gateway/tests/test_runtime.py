"""Runtime wiring (shared by greenhouse-gw and greenhouse-measure); builds objects, opens no sockets."""
import pytest

from greenhouse_gw.config import Config, TelegramConfig
from greenhouse_gw.runtime import Runtime


def cfg(tmp_path, **kw):
    return Config(db=tmp_path / "gw.db", datasets=tmp_path / "ds", firmware=tmp_path / "fw", **kw)


def test_local_only_runtime_has_no_cloud_link_and_no_notifier(tmp_path):
    rt = Runtime(cfg(tmp_path), cloud=False)
    assert rt.link is None and rt.notifier is None and rt.hub.on_event is None
    assert rt.hub.cloud_send is None and rt.hub.local_send == rt.bus.send


def test_cloud_runtime_needs_a_token(tmp_path):
    with pytest.raises(SystemExit):
        Runtime(cfg(tmp_path), cloud=True)
    rt = Runtime(cfg(tmp_path, coreiot_token="t"), cloud=True)
    assert rt.link is not None and rt.hub.cloud_send == rt.link.send


def test_telegram_is_wired_only_when_configured_and_requested(tmp_path):
    tg = TelegramConfig(enabled=True, token="1:abc", chat_id="7")
    rt = Runtime(cfg(tmp_path, telegram=tg), cloud=False)
    assert rt.notifier is not None and rt.hub.on_event == rt.notifier.push
    assert Runtime(cfg(tmp_path, telegram=tg), cloud=False, telegram=False).notifier is None
    off = TelegramConfig(enabled=True)                       # enabled but no token / chat id
    assert Runtime(cfg(tmp_path, telegram=off), cloud=False).notifier is None


def test_hub_hooks_are_looked_up_per_message(tmp_path):
    """measure.py wraps hub.handle_local on the instance; the bus must call the wrapper."""
    rt = Runtime(cfg(tmp_path), cloud=False)
    seen = []
    rt.hub.handle_local = lambda t, p: seen.append((t, p))
    rt.bus.client.on_message(None, None, type("M", (), {"topic": "gh/x/telemetry", "payload": b"{}"})())
    assert seen == [("gh/x/telemetry", b"{}")]
