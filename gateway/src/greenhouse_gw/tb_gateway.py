"""T15: ThingsBoard / CoreIOT Gateway MQTT API.

`TbGatewayProtocol` only builds and parses messages (unit-tested without a
broker); `TbGatewayLink` owns the paho connection to app.coreiot.io.
Reference: https://thingsboard.io/docs/reference/gateway-mqtt-api/
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger(__name__)

T_CONNECT = "v1/gateway/connect"
T_DISCONNECT = "v1/gateway/disconnect"
T_TELEMETRY = "v1/gateway/telemetry"
T_ATTRIBUTES = "v1/gateway/attributes"
T_ATTR_REQUEST = "v1/gateway/attributes/request"
T_ATTR_RESPONSE = "v1/gateway/attributes/response"
T_RPC = "v1/gateway/rpc"
T_ME_TELEMETRY = "v1/devices/me/telemetry"
T_ME_ATTRIBUTES = "v1/devices/me/attributes"
T_ME_RPC_REQ = "v1/devices/me/rpc/request/"
T_ME_RPC_RESP = "v1/devices/me/rpc/response/"

SUBSCRIPTIONS = [T_RPC, T_ATTRIBUTES, T_ATTR_RESPONSE, T_ME_RPC_REQ + "+"]
OTA_KEYS = ["fw_title", "fw_version", "fw_url", "fw_size", "fw_checksum", "fw_checksum_algorithm"]
SHARED_KEYS = ["max_temp", "min_soil", "interval_ms", *OTA_KEYS]


@dataclass
class Incoming:
    kind: str  # "rpc" | "attributes" | "attr_response" | "gateway_rpc"
    device: str | None
    data: dict
    request_id: int | str | None = None


class TbGatewayProtocol:
    def __init__(self) -> None:
        self._attr_req_id = 0

    @staticmethod
    def connect(device: str, profile: str) -> tuple[str, dict]:
        return T_CONNECT, {"device": device, "type": profile}

    @staticmethod
    def disconnect(device: str) -> tuple[str, dict]:
        return T_DISCONNECT, {"device": device}

    @staticmethod
    def telemetry(device: str, values: dict, ts_ms: int | None = None) -> tuple[str, dict]:
        ts_ms = ts_ms if ts_ms is not None else int(time.time() * 1000)
        return T_TELEMETRY, {device: [{"ts": ts_ms, "values": values}]}

    @staticmethod
    def attributes(device: str, values: dict) -> tuple[str, dict]:
        return T_ATTRIBUTES, {device: values}

    def attributes_request(self, device: str, keys: list[str] = SHARED_KEYS) -> tuple[str, dict]:
        self._attr_req_id += 1
        return T_ATTR_REQUEST, {"id": self._attr_req_id, "device": device, "client": False,
                                "keys": keys}

    @staticmethod
    def rpc_reply(device: str, rpc_id: Any, data: dict) -> tuple[str, dict]:
        return T_RPC, {"device": device, "id": rpc_id, "data": data}

    @staticmethod
    def own_telemetry(values: dict, ts_ms: int | None = None) -> tuple[str, dict]:
        if ts_ms is None:
            return T_ME_TELEMETRY, values
        return T_ME_TELEMETRY, {"ts": ts_ms, "values": values}

    @staticmethod
    def own_rpc_reply(request_id: str, data: dict) -> tuple[str, dict]:
        return T_ME_RPC_RESP + str(request_id), data

    @staticmethod
    def parse(topic: str, payload: bytes) -> Incoming | None:
        try:
            msg = json.loads(payload or b"{}")
        except ValueError:
            log.warning("bad JSON on %s", topic)
            return None
        if topic == T_RPC:
            # {"device": "...", "data": {"id": 1, "method": "...", "params": {...}}}
            data = msg.get("data", {})
            if not isinstance(data, dict) or "method" not in data:
                return None  # our own reply echoed back by a plain MQTT broker
            return Incoming("rpc", msg.get("device"), data, data.get("id"))
        if topic == T_ATTRIBUTES:
            # {"device": "...", "data": {"max_temp": 33}}
            return Incoming("attributes", msg.get("device"), msg.get("data", {}))
        if topic == T_ATTR_RESPONSE:
            # {"id": 1, "device": "...", "values": {...}} (several keys) or "value" (one key)
            data = msg.get("values") or ({"value": msg["value"]} if "value" in msg else {})
            return Incoming("attr_response", msg.get("device"), data, msg.get("id"))
        if topic.startswith(T_ME_RPC_REQ):
            return Incoming("gateway_rpc", None, msg, topic.rsplit("/", 1)[-1])
        return None


class TbGatewayLink:
    """paho connection to CoreIOT as the gateway device (username = access token)."""

    def __init__(self, host: str, port: int, token: str, on_message: Callable[[Incoming], None],
                 on_connected: Callable[[], None] | None = None) -> None:
        import paho.mqtt.client as mqtt

        self.proto = TbGatewayProtocol()
        self._on_message = on_message
        self._on_connected = on_connected
        self.connected = False
        self._lock = threading.Lock()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="gh-gateway")
        self.client.username_pw_set(token)
        self.client.on_connect = self._connect_cb
        self.client.on_disconnect = self._disconnect_cb
        self.client.on_message = self._message_cb
        self.client.reconnect_delay_set(1, 30)
        self.host, self.port = host, port

    def start(self) -> None:
        self.client.connect_async(self.host, self.port, keepalive=60)
        self.client.loop_start()

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()

    def send(self, msg: tuple[str, dict], qos: int = 1) -> None:
        topic, payload = msg
        with self._lock:
            self.client.publish(topic, json.dumps(payload, separators=(",", ":")), qos=qos)

    def _connect_cb(self, client, _userdata, _flags, reason_code, _props=None):
        if reason_code != 0:
            log.error("CoreIOT refused the connection: %s (check the gateway token)", reason_code)
            return
        self.connected = True
        log.info("connected to CoreIOT %s:%s", self.host, self.port)
        for t in SUBSCRIPTIONS:
            client.subscribe(t, qos=1)
        if self._on_connected:
            self._on_connected()

    def _disconnect_cb(self, *_args):
        self.connected = False
        log.warning("disconnected from CoreIOT, retrying")

    def _message_cb(self, _client, _userdata, msg):
        inc = self.proto.parse(msg.topic, msg.payload)
        if inc:
            self._on_message(inc)
