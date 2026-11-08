import json

from greenhouse_gw.tb_gateway import TbGatewayProtocol as P


def test_connect_and_telemetry_format():
    assert P.connect("gh-sensor-01", "GH Sensor") == ("v1/gateway/connect",
                                                       {"device": "gh-sensor-01", "type": "GH Sensor"})
    topic, body = P.telemetry("gh-sensor-01", {"temp": 25.1}, 123)
    assert topic == "v1/gateway/telemetry"
    assert body == {"gh-sensor-01": [{"ts": 123, "values": {"temp": 25.1}}]}


def test_rpc_parse_and_reply():
    raw = json.dumps({"device": "gh-relay-01",
                      "data": {"id": 7, "method": "setRelay", "params": {"ch": 1, "on": True}}}).encode()
    inc = P.parse("v1/gateway/rpc", raw)
    assert (inc.kind, inc.device, inc.request_id, inc.data["method"]) == ("rpc", "gh-relay-01", 7, "setRelay")
    assert P.rpc_reply("gh-relay-01", 7, {"r1": 1}) == ("v1/gateway/rpc",
                                                         {"device": "gh-relay-01", "id": 7, "data": {"r1": 1}})


def test_attribute_update_and_response_parse():
    inc = P.parse("v1/gateway/attributes", b'{"device":"gh-sensor-01","data":{"fw_version":"1.1.0"}}')
    assert inc.kind == "attributes" and inc.data == {"fw_version": "1.1.0"}
    inc = P.parse("v1/gateway/attributes/response", b'{"id":1,"device":"gh-sensor-01","values":{"max_temp":33}}')
    assert inc.kind == "attr_response" and inc.data == {"max_temp": 33}


def test_attributes_request_ids_increase():
    p = P()
    a, b = p.attributes_request("x")[1], p.attributes_request("x")[1]
    assert b["id"] == a["id"] + 1 and a["client"] is False and "fw_url" in a["keys"]


def test_gateway_own_rpc_and_bad_json():
    inc = P.parse("v1/devices/me/rpc/request/42", b'{"method":"getEvents","params":{}}')
    assert inc.kind == "gateway_rpc" and inc.request_id == "42"
    assert P.own_rpc_reply("42", {})[0] == "v1/devices/me/rpc/response/42"
    assert P.parse("v1/gateway/rpc", b"not json") is None


def test_own_rpc_reply_echo_is_ignored():
    # A plain broker (Mosquitto/amqtt test setup) echoes our replies on v1/gateway/rpc.
    assert P.parse("v1/gateway/rpc", b'{"device":"gh-relay-01","id":1,"data":{"r1":1}}') is None
