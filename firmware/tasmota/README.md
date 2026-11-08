# Tasmota options

## A. Relay board on Tasmota (instead of `relay_node/`)

The lecturer suggested Tasmota for the YD-ESP32-C3-4IN4OUT. Flash `tasmota32c3.factory.bin`
with https://tasmota.github.io/install/ (USB to serial), join the `tasmota-xxxx` AP,
set Wi-Fi, then Configuration → Other → Template, paste and tick Activate:

```
{"NAME":"YD-ESP32-C3-4IN4OUT","GPIO":[32,33,0,0,224,225,226,227,34,35,0,0,0,0,0,0,0,0,0,0,0,0],"FLAG":0,"BASE":1}
```

Relays 1–4 = GPIO 4–7, buttons 1–4 = GPIO 0, 1, 8, 9. Point MQTT at the gateway
(`Backlog MqttHost <gateway-ip>; MqttPort 1883; Topic gh-relay-01; FullTopic gh/%topic%/%prefix%/`).
The gateway then needs the Tasmota adapter (`tasmota_adapter` in `gateway/config.example.yaml`,
not written yet, see docs/ROADMAP.md): Tasmota publishes `gh/gh-relay-01/stat/POWER1` and accepts
`gh/gh-relay-01/cmnd/POWER1 ON`. With Tasmota you lose ESP-NOW (T06) on the relay side, so the
custom firmware is the default.

## B. T01 – I2C sensor on Tasmota (+0.5)

On a spare YoloUNO: flash Tasmota ESP32-S3 (course guide Tasmota_ESP32_YoloUNO, build with
`USE_AHT2x` and `USE_MQTT_THINGSBOARD`), Configuration → Module: GPIO11 = I2C SDA 1,
GPIO12 = I2C SCL 1, GPIO48 = Relay 1. `I2CScan` shows 0x38 (DHT20). MQTT to app.coreiot.io with
the device token as MqttUser (course guide Part 3). Rule example for the demo:
`Rule1 ON AHT2X#Temperature>32 DO Power1 ON ENDON ON AHT2X#Temperature<30 DO Power1 OFF ENDON`
then `Rule1 1`.
