from greenhouse_gw.ai import Ewma, GatewayAI
from greenhouse_gw.config import AiConfig

CFG = AiConfig(warmup=5, stuck_window=10, stuck_window_fast=6, cooldown_s=60, fan_window_s=120,
               offline_after_s=30)


def feed(ai, n, start, step=5.0, **vals):
    evs = []
    for i in range(n):
        v = {k: (f(i) if callable(f) else f) for k, f in vals.items()}
        evs += ai.on_telemetry("s", v, start + i * step)
    return evs


def test_ewma_tracks_mean():
    e = Ewma(0.1)
    for _ in range(200):
        e.add(10.0)
    assert abs(e.mean - 10) < 1e-6 and e.z(10.0) == 0.0


def test_spike_detected_once_then_cooldown():
    ai = GatewayAI(CFG)
    evs = feed(ai, 40, 0, temp=lambda i: 25 + 0.2 * (i % 3), hum=60)
    assert not [e for e in evs if e.type == "spike"]
    evs = ai.on_telemetry("s", {"temp": 34.0, "hum": 60.1}, 205)
    assert [e.type for e in evs if e.metric == "temp"] == ["spike"]
    assert ai.anomaly_score() > 0.5
    assert not [e for e in ai.on_telemetry("s", {"temp": 34.5}, 210) if e.type == "spike"]


def test_sensor_stuck():
    ai = GatewayAI(CFG)
    feed(ai, 10, 0, temp=lambda i: 25 + i * 0.1)
    evs = feed(ai, 10, 100, temp=26.0)
    assert any(e.type == "sensor_stuck" and e.metric == "temp" for e in evs)


def test_temp_stuck_fires_on_exactly_the_fast_window():
    ai = GatewayAI(CFG)                                    # fast window: 6 samples
    feed(ai, 8, 0, temp=lambda i: 25 + i * 0.1)
    evs = feed(ai, 5, 100, temp=26.0)                      # the window still holds a changing value
    assert not [e for e in evs if e.type == "sensor_stuck"]
    evs = feed(ai, 1, 125, temp=26.0)                      # 6th identical sample completes it
    assert [e for e in evs if e.type == "sensor_stuck" and e.metric == "temp"]


def test_light_and_soil_keep_the_long_window():
    ai = GatewayAI(CFG)                                    # slow window: 10 samples
    evs = feed(ai, 9, 0, light=40.0, soil=55.0)
    assert not [e for e in evs if e.type == "sensor_stuck"]
    evs = feed(ai, 1, 45, light=40.0, soil=55.0)
    assert {e.metric for e in evs if e.type == "sensor_stuck"} == {"light", "soil"}


def test_default_fast_window_meets_the_60_second_objective():
    cfg = AiConfig()
    assert cfg.stuck_window_fast * 5 <= 60                 # firmware PUBLISH_MS = 5000, objective O6
    assert cfg.stuck_window > cfg.stuck_window_fast


def test_threshold_rearms_after_recovery():
    ai = GatewayAI(CFG)
    assert any(e.type == "threshold" for e in ai.on_telemetry("s", {"temp": 36.0}, 0))
    assert not any(e.type == "threshold" for e in ai.on_telemetry("s", {"temp": 36.5}, 5))
    ai.on_telemetry("s", {"temp": 30.0}, 10)
    assert any(e.type == "threshold" for e in ai.on_telemetry("s", {"temp": 36.0}, 15))
    assert any(e.type == "threshold" and e.metric == "soil" for e in ai.on_telemetry("s", {"soil": 10}, 20))


def test_fan_ineffective():
    ai = GatewayAI(CFG)
    ai.on_telemetry("s", {"temp": 31.0}, 0)
    ai.on_telemetry("r", {"r1": 1}, 0)
    ai.on_telemetry("s", {"temp": 31.5}, 130)
    evs = ai.on_telemetry("r", {"r1": 1}, 130)
    assert [e.type for e in evs] == ["fan_ineffective"]


def test_offline_by_timeout_and_back_online():
    ai = GatewayAI(CFG)
    ai.on_telemetry("s", {"temp": 25}, 0)
    assert [e.type for e in ai.tick(31)] == ["node_offline"]
    assert ai.tick(40) == []
    assert [e.type for e in ai.on_telemetry("s", {"temp": 25}, 50)] == ["node_online"]
    assert [e.type for e in ai.on_status("s", False, 60)] == ["node_offline"]
