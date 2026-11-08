import json
import threading


def tel(hub, node, values):
    hub.handle_local(f"gh/{node}/telemetry", json.dumps(values).encode())


def test_node_online_connects_child_device_and_forwards_telemetry(hub):
    hub.handle_local("gh/gh-sensor-01/status", b"online")
    tel(hub, "gh-sensor-01", {"temp": 25.0, "hum": 60})
    topics = [t for t, _ in hub.cloud_sent]
    assert topics[0] == "v1/gateway/connect"
    assert hub.cloud_sent[0][1] == {"device": "gh-sensor-01", "type": "GH Sensor"}
    assert "v1/gateway/attributes/request" in topics
    t, body = hub.cloud_sent[-1]
    assert t == "v1/gateway/telemetry" and body["gh-sensor-01"][0]["values"]["temp"] == 25.0


def test_offline_lwt_disconnects(hub):
    hub.handle_local("gh/gh-relay-01/status", b"online")
    hub.handle_local("gh/gh-relay-01/status", b"offline")
    assert ("v1/gateway/disconnect", {"device": "gh-relay-01"}) in hub.cloud_sent
    assert any(e["type"] == "node_offline" for e in hub.events.list())


def test_cloud_rpc_routed_to_node_and_reply_returned(hub):
    hub.handle_local("gh/gh-relay-01/status", b"online")
    from greenhouse_gw.tb_gateway import Incoming
    hub.handle_cloud(Incoming("rpc", "gh-relay-01", {"id": 99, "method": "setRelay",
                                                      "params": {"ch": 2, "on": True}}, 99))
    topic, cmd = hub.local_sent[-1]
    assert topic == "gh/gh-relay-01/cmd" and cmd["method"] == "setRelay" and cmd["params"]["ch"] == 2
    hub.handle_local("gh/gh-relay-01/cmd/resp",
                     json.dumps({"id": cmd["id"], "ok": True, "result": {"r2": 1}}).encode())
    assert hub.cloud_sent[-1] == ("v1/gateway/rpc", {"device": "gh-relay-01", "id": 99, "data": {"r2": 1}})


def test_cloud_rpc_string_params_and_unknown_device(hub):
    from greenhouse_gw.tb_gateway import Incoming
    hub.handle_cloud(Incoming("rpc", "gh-relay-01", {"id": 1, "method": "setMode",
                                                      "params": '{"mode":"AUTO"}'}, 1))
    assert hub.local_sent[-1][1]["params"] == {"mode": "AUTO"}
    hub.handle_cloud(Incoming("rpc", "nope", {"id": 2, "method": "x"}, 2))
    assert hub.cloud_sent[-1][1]["data"] == {"error": "unknown device"}


def test_rpc_timeout_replies_error(hub, clock):
    from greenhouse_gw.tb_gateway import Incoming
    hub.handle_cloud(Incoming("rpc", "gh-relay-01", {"id": 5, "method": "getState"}, 5))
    clock.t += 11
    hub.tick()
    assert ("v1/gateway/rpc", {"device": "gh-relay-01", "id": 5,
                               "data": {"error": "gh-relay-01 timeout"}}) in hub.cloud_sent


def test_shared_attributes_forwarded_and_thresholds_applied(hub):
    from greenhouse_gw.tb_gateway import Incoming
    hub.handle_cloud(Incoming("attributes", "gh-sensor-01",
                              {"max_temp": 31, "fw_version": "1.1.0", "fw_url": "http://gw/fw/a.bin"}))
    assert hub.local_sent[-1] == ("gh/gh-sensor-01/attr",
                                  {"max_temp": 31, "fw_version": "1.1.0", "fw_url": "http://gw/fw/a.bin"})
    assert hub.ai.max_temp == 31


def test_event_stored_with_snapshot_and_sent_to_cloud(hub, clock):
    for i in range(5):
        clock.t += 5
        tel(hub, "gh-sensor-01", {"temp": 30 + i * 0.1, "soil": 50})
    clock.t += 5
    tel(hub, "gh-sensor-01", {"temp": 36.2, "soil": 50})
    evs = hub.events.list()
    assert any(e["type"] == "threshold" for e in evs)
    full = hub.events.get(evs[0]["id"])
    assert len(full["snapshot"]["series"]["gh-sensor-01"]["temp"]) == 6
    own = [b for t, b in hub.cloud_sent if t == "v1/devices/me/telemetry"]
    assert own and own[-1]["values"]["event"] in ("threshold", "spike")


def test_blocking_command_for_web_ui(hub):
    def answer():
        while not hub.local_sent:
            pass
        cmd = hub.local_sent[-1][1]
        hub.handle_local("gh/gh-relay-01/cmd/resp", json.dumps({"id": cmd["id"], "ok": True}).encode())
    threading.Thread(target=answer).start()
    assert hub.command("gh-relay-01", "getState", timeout=2)["ok"] is True


def test_recorder_gets_sensor_rows(hub):
    hub.recorder.start("t", 1, 0, 0)
    tel(hub, "gh-sensor-01", {"temp": 30, "hum": 50, "light": 70, "soil": 40})
    tel(hub, "gh-relay-01", {"r1": 1})
    st = hub.recorder.stop()
    assert st["rows"] == 1
    assert hub.recorder.datasets()[0]["rows"] == 1


def test_gateway_rpc_get_events(hub):
    from greenhouse_gw.tb_gateway import Incoming
    hub.handle_local("gh/gh-sensor-01/status", b"offline")
    hub.handle_local("gh/gh-sensor-01/status", b"online")
    hub.handle_local("gh/gh-sensor-01/status", b"offline")
    hub.handle_cloud(Incoming("gateway_rpc", None, {"method": "getEvents"}, "3"))
    t, body = hub.cloud_sent[-1]
    assert t == "v1/devices/me/rpc/response/3" and body["events"]
