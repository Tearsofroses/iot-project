"""Local MQTT bus (Mosquitto) between the gateway and the ESP32 nodes."""
from __future__ import annotations

import json
import logging
import threading
from typing import Any, Callable

log = logging.getLogger(__name__)


class LocalBus:
    def __init__(self, host: str, port: int, on_message: Callable[[str, bytes], None]) -> None:
        import paho.mqtt.client as mqtt

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="gh-gateway-local")
        self.client.on_connect = self._on_connect
        self.client.on_message = lambda _c, _u, m: on_message(m.topic, m.payload)
        self.client.reconnect_delay_set(1, 10)
        self.host, self.port = host, port
        self._lock = threading.Lock()

    def _on_connect(self, client, _u, _f, rc, _p=None):
        if rc == 0:
            log.info("connected to local broker %s:%s", self.host, self.port)
            client.subscribe("gh/+/telemetry", 1)
            client.subscribe("gh/+/status", 1)
            client.subscribe("gh/+/attributes", 1)
            client.subscribe("gh/+/cmd/resp", 1)
        else:
            log.error("local broker refused: %s", rc)

    def start(self) -> None:
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()

    def send(self, topic: str, payload: Any) -> None:
        data = payload if isinstance(payload, (str, bytes)) else json.dumps(payload, separators=(",", ":"))
        with self._lock:
            self.client.publish(topic, data, qos=1)
