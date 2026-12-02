"""Telegram alert channel: fake HTTP layer only, no token, no network."""
import json
import urllib.request

import pytest

from greenhouse_gw import config as config_mod
from greenhouse_gw import notify
from greenhouse_gw.ai import Event
from greenhouse_gw.config import TelegramConfig
from greenhouse_gw.notify import Notifier

CHAT = "4242"


class FakeApi:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.updates: list[dict] = []
        self.fail = False

    def __call__(self, method, payload, timeout=15.0):
        if self.fail:
            raise OSError("network down")
        self.calls.append((method, payload))
        if method == "getUpdates":
            return {"ok": True, "result": [u for u in self.updates if u["update_id"] >= payload["offset"]]}
        return {"ok": True, "result": {}}

    @property
    def texts(self):
        return [p["text"] for m, p in self.calls if m == "sendMessage"]


def ev(sev="critical", typ="threshold", node="gh-sensor-01", msg="temperature 36.2 C above 35.0 C", ts=1_700_000_000.0):
    return Event(ts, node, typ, sev, msg)


def make(clock=None, **kw):
    api = FakeApi()
    cfg = TelegramConfig(enabled=True, token="SECRET-TOKEN", chat_id=CHAT, **kw)
    n = Notifier(cfg, api, state=lambda: STATE, recent_events=lambda k: EVENTS[:k],
                 clock=clock or (lambda: 1_700_000_000.0))
    return n, api


STATE = {"cloud_online": True, "anomaly_score": 0.12, "thresholds": {"max_temp": 35.0, "min_soil": 20.0},
         "nodes": {"gh-sensor-01": {"online": True, "telemetry": {"temp": 27.5, "hum": 61, "soil": 44}},
                   "gh-relay-01": {"online": False, "telemetry": {}}}}
EVENTS = [{"id": 7, "severity": "critical", "node": "gh-sensor-01", "type": "threshold", "message": "hot"}]


def test_only_warning_and_above_are_sent_to_the_configured_chat():
    n, api = make()
    assert n.push(ev("critical"), 11) and n.push(ev("warning", "spike")) and not n.push(ev("info", "node_online"))
    assert n.flush() == 2
    assert [p["chat_id"] for m, p in api.calls] == [CHAT, CHAT]
    assert "[CRITICAL] gh-sensor-01: threshold" in api.texts[0] and "event #11" in api.texts[0]
    assert all("SECRET-TOKEN" not in t for t in api.texts)       # the token never appears in a message


def test_min_severity_critical_drops_warnings():
    n, api = make(min_severity="critical")
    assert not n.push(ev("warning", "spike")) and n.push(ev("critical"))
    n.flush()
    assert len(api.texts) == 1


def test_rate_limit_holds_back_alerts_and_reports_them_later():
    t = [1000.0]
    n, api = make(clock=lambda: t[0], rate_limit_per_min=3)
    for i in range(5):
        n.push(ev(msg=f"alert {i}"))
    assert n.flush() == 3 and len(api.texts) == 3 and n.suppressed == 2
    t[0] += 61
    n.push(ev(msg="later"))
    n.flush()
    assert "later" in api.texts[-1] and "+2 more alert(s)" in api.texts[-1] and n.suppressed == 0


def test_api_failure_is_swallowed_and_counted():
    n, api = make()
    api.fail = True
    n.push(ev())
    assert n.flush() == 0 and n.stats["errors"] == 1
    api.fail = False
    n.push(ev())
    assert n.flush() == 1 and n.stats["sent"] == 1


def test_status_command_only_from_the_configured_chat():
    n, api = make()
    api.updates = [
        {"update_id": 5, "message": {"chat": {"id": 999}, "text": "/status"}},        # stranger
        {"update_id": 6, "message": {"chat": {"id": int(CHAT)}, "text": "/status"}},
        {"update_id": 7, "message": {"chat": {"id": int(CHAT)}, "text": "/events@gh_bot"}},
        {"update_id": 8, "message": {"chat": {"id": int(CHAT)}, "text": "hello"}},    # not a command
    ]
    assert n.poll_once() == 4
    assert len(api.texts) == 2
    assert "gh-sensor-01: online, temp 27.5, hum 61, soil 44" in api.texts[0]
    assert "gh-relay-01: OFFLINE" in api.texts[0] and "CoreIOT link: online" in api.texts[0]
    assert "#7 critical gh-sensor-01 threshold: hot" in api.texts[1]
    assert n._offset == 9
    assert n.poll_once() == 0          # offset advanced: nothing is answered twice


def test_poll_error_returns_minus_one():
    n, api = make()
    api.fail = True
    assert n.poll_once() == -1


def test_hub_event_reaches_notifier(hub, clock):
    n, api = make()
    hub.on_event = n.push
    for i in range(5):
        clock.t += 5
        hub.handle_local("gh/gh-sensor-01/telemetry", json.dumps({"temp": 30 + i * 0.1}).encode())
    clock.t += 5
    hub.handle_local("gh/gh-sensor-01/telemetry", json.dumps({"temp": 36.2}).encode())
    n.flush()
    assert any("threshold" in t and "36.2" in t for t in api.texts)


def test_a_failing_hook_does_not_break_the_hub(hub, clock):
    def boom(_ev, _id):
        raise RuntimeError("bot exploded")
    hub.on_event = boom
    hub.handle_local("gh/gh-sensor-01/status", b"offline")
    assert any(e["type"] == "node_offline" for e in hub.events.list())


def test_config_disabled_by_default_and_env_overrides(tmp_path, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert not config_mod.load(tmp_path / "none.yaml").telegram.usable
    (tmp_path / "c.yaml").write_text("telegram:\n  enabled: true\n  min_severity: critical\n")
    assert config_mod.load(tmp_path / "c.yaml").telegram.usable is False     # enabled but no secrets
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "55")
    tg = config_mod.load(tmp_path / "c.yaml").telegram
    assert tg.usable and tg.chat_id == "55" and tg.min_severity == "critical"
    assert notify.build(tg, lambda: {}, lambda k: []) is not None
    assert notify.build(TelegramConfig(), lambda: {}, lambda k: []) is None


def test_default_transport_builds_bot_url(monkeypatch):
    seen = {}

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"ok": true, "result": []}'

    def fake_urlopen(req, timeout):
        seen["url"], seen["body"], seen["timeout"] = req.full_url, json.loads(req.data), timeout
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = notify.TelegramApi("123:abc")("sendMessage", {"chat_id": "1", "text": "hi"}, 5)
    assert out["ok"] and seen["url"] == "https://api.telegram.org/bot123:abc/sendMessage"
    assert seen["body"] == {"chat_id": "1", "text": "hi"} and seen["timeout"] == 5


@pytest.mark.parametrize("text", ["/help", "/start", "/nonsense"])
def test_help_and_unknown_commands(text):
    n, api = make()
    reply = n.handle_update({"update_id": 1, "message": {"chat": {"id": CHAT}, "text": text}})
    assert reply and api.texts == [reply]
