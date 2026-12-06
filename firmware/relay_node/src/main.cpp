// Relay node (gh-relay-01) - YD-ESP32-C3-4IN4OUT.
// AUTO: follows the TinyML decisions from the sensor node over ESP-NOW (T06).
// MANUAL: follows RPC from the gateway / CoreIOT (T08, T11) and the local buttons.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "config.h"
#include "espnow_proto.h"

enum Mode : uint8_t { AUTO = 0, MANUAL = 1 };

static bool relays[4] = {false, false, false, false};
static Mode mode = AUTO;
static uint32_t last_decision_ms = 0;
static uint32_t espnow_rx = 0;
static bool dirty = true;  // publish state soon
static QueueHandle_t rx_queue;
static WiFiClient wifi;
static PubSubClient mqtt(wifi);
static const String T_BASE = String("gh/") + NODE_ID;
static const uint8_t BROADCAST[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static Preferences prefs;

static uint8_t relay_bits() {
  uint8_t b = 0;
  for (int i = 0; i < 4; i++) b |= relays[i] << i;
  return b;
}

static void set_relay(int idx, bool on) {
  if (relays[idx] == on) return;
  relays[idx] = on;
  digitalWrite(RELAY_PINS[idx], on ? RELAY_ON_LEVEL : !RELAY_ON_LEVEL);
  Serial.printf("R%d -> %s\n", idx + 1, on ? "ON" : "OFF");
  dirty = true;
}

static void set_mode(Mode m) {
  if (mode == m) return;
  mode = m;
  prefs.putUChar("mode", m);
  Serial.printf("mode -> %s\n", m == AUTO ? "AUTO" : "MANUAL");
  dirty = true;
}

// ---------- ESP-NOW ----------
static void send_state() {
  gh_packet_t p = {};
  p.magic = GH_MAGIC;
  p.version = GH_PROTO_VERSION;
  p.group = GH_GROUP;
  p.type = GH_STATE;
  p.relays = relay_bits();
  p.mode = mode;
  esp_now_send(BROADCAST, (const uint8_t *)&p, sizeof p);
}

static void enqueue(const uint8_t *data, int len) {
  if (gh_packet_valid(data, len, GH_GROUP)) xQueueSend(rx_queue, data, 0);
}
#if ESP_ARDUINO_VERSION_MAJOR >= 3
static void on_recv(const esp_now_recv_info_t *, const uint8_t *d, int n) { enqueue(d, n); }
#else
static void on_recv(const uint8_t *, const uint8_t *d, int n) { enqueue(d, n); }
#endif

static void handle_packet(const gh_packet_t &p) {
  espnow_rx++;
  if (p.type == GH_DECISION) {
    last_decision_ms = millis();
    if (mode == AUTO) {
      set_relay(0, p.want & GH_WANT_FAN);
      set_relay(1, p.want & GH_WANT_MIST);
      set_relay(2, p.want & GH_WANT_LIGHT);
      set_relay(3, p.want & GH_WANT_ALARM);
    }
  } else if (p.type == GH_COMMAND) {
    if (p.ch == 0) {
      set_mode(p.on ? MANUAL : AUTO);
    } else if (p.ch <= 4) {
      set_mode(MANUAL);  // a manual switch would be overwritten by the next AI decision otherwise
      set_relay(p.ch - 1, p.on);
    }
  } else {
    return;
  }
  send_state();
}

static void espnow_begin() {
  if (WiFi.status() != WL_CONNECTED) {
    esp_wifi_set_promiscuous(true);
    esp_wifi_set_channel(GH_FALLBACK_CHANNEL, WIFI_SECOND_CHAN_NONE);
    esp_wifi_set_promiscuous(false);
  }
  if (esp_now_init() != ESP_OK) {
    Serial.println("ESP-NOW init failed");
    return;
  }
  esp_now_register_recv_cb(on_recv);
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, BROADCAST, 6);
  esp_now_add_peer(&peer);
  Serial.printf("ESP-NOW ready on channel %d\n", (int)WiFi.channel());
}

// ---------- MQTT to the gateway ----------
static void publish(const String &topic, JsonDocument &d, bool retain = false) {
  char buf[512];
  size_t n = serializeJson(d, buf, sizeof buf);
  mqtt.publish(topic.c_str(), (const uint8_t *)buf, n, retain);
}

static void fill_state(JsonObject o) {
  for (int i = 0; i < 4; i++) o["r" + String(i + 1)] = relays[i] ? 1 : 0;
  o["mode"] = mode == AUTO ? "AUTO" : "MANUAL";
}

static void publish_telemetry() {
  JsonDocument d;
  fill_state(d.to<JsonObject>());
  d["espnow_age_s"] = last_decision_ms ? (long)((millis() - last_decision_ms) / 1000) : -1;
  d["espnow_rx"] = espnow_rx;
  d["rssi"] = WiFi.RSSI();
  d["current_fw_title"] = FW_TITLE;
  d["current_fw_version"] = FW_VERSION;
  publish(T_BASE + "/telemetry", d);
}

static void on_message(char *topic, uint8_t *payload, unsigned int len) {
  if (!String(topic).endsWith("/cmd")) return;
  JsonDocument in, out;
  if (deserializeJson(in, payload, len)) return;
  out["id"] = in["id"];
  String m = in["method"] | "";
  bool ok = true;
  if (m == "setRelay") {
    int ch = in["params"]["ch"] | 0;
    if (ch >= 1 && ch <= 4) {
      set_mode(MANUAL);
      set_relay(ch - 1, in["params"]["on"] | false);
    } else {
      ok = false;
      out["error"] = "ch must be 1..4";
    }
  } else if (m == "setMode") {
    String v = in["params"]["mode"] | "";
    if (v == "AUTO" || v == "MANUAL") set_mode(v == "AUTO" ? AUTO : MANUAL);
    else { ok = false; out["error"] = "mode must be AUTO or MANUAL"; }
  } else if (m != "getState") {
    ok = false;
    out["error"] = "unknown method";
  }
  out["ok"] = ok;
  fill_state(out["result"].to<JsonObject>());
  publish(T_BASE + "/cmd/resp", out);
  send_state();
}

static void mqtt_connect() {
  String will = T_BASE + "/status";
  if (!mqtt.connect(NODE_ID, nullptr, nullptr, will.c_str(), 1, true, "offline")) return;
  mqtt.publish(will.c_str(), "online", true);
  mqtt.subscribe((T_BASE + "/cmd").c_str(), 1);
  JsonDocument a;
  a["fw_title"] = FW_TITLE;
  a["fw_version"] = FW_VERSION;
  a["ip"] = WiFi.localIP().toString();
  a["mac"] = WiFi.macAddress();
  a["board"] = "YD-ESP32-C3-4IN4OUT";
  publish(T_BASE + "/attributes", a);
  dirty = true;
}

// ---------- buttons ----------
static void poll_buttons() {
  static bool last[4] = {true, true, true, true};
  static uint32_t down_ms[4] = {0, 0, 0, 0};
  for (int i = 0; i < 4; i++) {
    bool level = digitalRead(BUTTON_PINS[i]);
    if (level == last[i]) continue;
    delay(15);  // debounce
    if (digitalRead(BUTTON_PINS[i]) != level) continue;
    last[i] = level;
    if (!level) {
      down_ms[i] = millis();
    } else if (i == 0 && millis() - down_ms[i] > LONG_PRESS_MS) {
      set_mode(AUTO);
      send_state();
    } else {
      set_mode(MANUAL);
      set_relay(i, !relays[i]);
      send_state();
    }
  }
}

void setup() {
  Serial.begin(115200);
  for (int i = 0; i < 4; i++) {
    pinMode(RELAY_PINS[i], OUTPUT);
    digitalWrite(RELAY_PINS[i], !RELAY_ON_LEVEL);
    pinMode(BUTTON_PINS[i], INPUT_PULLUP);
  }
  prefs.begin("relay", false);
  mode = (Mode)prefs.getUChar("mode", AUTO);
  rx_queue = xQueueCreate(8, sizeof(gh_packet_t));

  WiFi.mode(WIFI_STA);
  WiFi.setHostname(NODE_ID);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  // Modem power save keeps the radio asleep between AP beacons, so ESP-NOW broadcasts and
  // MQTT RPCs were missed (18 % of DECISIONs delivered, RPC replies ~7 s). Keep it awake.
  WiFi.setSleep(false);
  for (int i = 0; i < 30 && WiFi.status() != WL_CONNECTED; i++) delay(500);
  Serial.printf("%s v%s, Wi-Fi %s %s\n", NODE_ID, FW_VERSION, WiFi.status() == WL_CONNECTED ? "ok" : "offline",
                WiFi.localIP().toString().c_str());
  espnow_begin();
  mqtt.setServer(GATEWAY_HOST, GATEWAY_MQTT_PORT);
  mqtt.setCallback(on_message);
}

void loop() {
  gh_packet_t p;
  while (xQueueReceive(rx_queue, &p, 0) == pdTRUE) handle_packet(p);
  poll_buttons();

  if (mode == AUTO && relays[1] && last_decision_ms && millis() - last_decision_ms > AUTO_FAILSAFE_MS) {
    Serial.println("fail-safe: no decision from the sensor node, pump off");
    set_relay(1, false);
  }

  static uint32_t last_try = 0, last_pub = 0;
  if (WiFi.status() == WL_CONNECTED) {
    if (!mqtt.connected() && millis() - last_try > 5000) {
      last_try = millis();
      mqtt_connect();
    }
    mqtt.loop();
    if (mqtt.connected() && (dirty || millis() - last_pub > PUBLISH_MS)) {
      dirty = false;
      last_pub = millis();
      publish_telemetry();
    }
  }
  delay(10);
}
