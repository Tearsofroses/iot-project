// Wi-Fi + MQTT to the local gateway (T08 side of the node), RPC handling, OTA trigger (T14).
// Topics: docs/DESIGN.md section 6.1.
#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include "app_state.h"
#include "config.h"
#include "ota.h"

static WiFiClient s_wifi;
static PubSubClient s_mqtt(s_wifi);
static const String T_BASE = String("gh/") + NODE_ID;
static String s_fw_state;

static void publish(const String &topic, JsonDocument &doc, bool retain = false) {
  char buf[768];
  size_t n = serializeJson(doc, buf, sizeof buf);
  s_mqtt.publish(topic.c_str(), (const uint8_t *)buf, n, retain);
}

static void fill_state(JsonDocument &d) {
  AppState s = state_copy();
  if (!isnan(s.temp)) d["temp"] = roundf(s.temp * 100) / 100;
  if (!isnan(s.hum)) d["hum"] = roundf(s.hum * 100) / 100;
  d["light"] = roundf(s.light * 10) / 10;
  d["soil"] = roundf(s.soil * 10) / 10;
  d["ai_fan"] = s.score[0];
  d["ai_mist"] = s.score[1];
  d["ai_light"] = s.score[2];
  d["ai_want"] = s.want;
  d["ai_us"] = s.ai_us;
  d["ai_diff"] = s.ai_diff;
  d["relay_bits"] = s.relays;
  d["relay_link_age_s"] = s.relay_seen_ms ? (millis() - s.relay_seen_ms) / 1000 : -1;
  d["espnow_tx"] = s.espnow_tx;
  d["espnow_rx"] = s.espnow_rx;
  d["rssi"] = WiFi.RSSI();
  d["heap"] = ESP.getFreeHeap();
  d["current_fw_title"] = FW_TITLE;
  d["current_fw_version"] = FW_VERSION;
}

static void report_fw(const char *state, const char *error) {
  s_fw_state = state;
  Serial.printf("OTA %s %s\n", state, error ? error : "");
  if (!s_mqtt.connected()) return;
  JsonDocument d;
  d["fw_state"] = state;
  if (error) d["fw_error"] = error;
  d["current_fw_title"] = FW_TITLE;
  d["current_fw_version"] = FW_VERSION;
  publish(T_BASE + "/telemetry", d);
  s_mqtt.loop();
}

static void apply_attributes(JsonObjectConst a) {
  state_lock();
  if (a["max_temp"].is<float>()) g_state.max_temp = a["max_temp"];
  if (a["min_soil"].is<float>()) g_state.min_soil = a["min_soil"];
  if (a["interval_ms"].is<int>()) g_state.interval_ms = constrain(a["interval_ms"].as<int>(), 500, 60000);
  state_unlock();
  ota_on_attributes(a);
}

static void on_message(char *topic, uint8_t *payload, unsigned int len) {
  JsonDocument in;
  if (deserializeJson(in, payload, len)) return;
  String t(topic);
  if (t.endsWith("/attr")) {
    apply_attributes(in.as<JsonObjectConst>());
    return;
  }
  // RPC: {"id":..,"method":..,"params":{..}}
  JsonDocument out;
  out["id"] = in["id"];
  String method = in["method"] | "";
  bool ok = true;
  if (method == "getState") {
    JsonObject r = out["result"].to<JsonObject>();
    JsonDocument st;
    fill_state(st);
    r.set(st.as<JsonObjectConst>());
  } else if (method == "setInterval") {
    uint32_t ms = constrain((int)(in["params"]["ms"] | 2000), 500, 60000);
    state_lock();
    g_state.interval_ms = ms;
    state_unlock();
    out["result"]["ms"] = ms;
  } else if (method == "setRelay") {  // relay via ESP-NOW (normally the gateway talks to the relay node)
    espnow_send_command(in["params"]["ch"] | 0, (in["params"]["on"] | false) ? 1 : 0);
    out["result"]["sent"] = true;
  } else if (method == "reboot") {
    out["result"]["rebooting"] = true;
  } else {
    ok = false;
    out["error"] = "unknown method";
  }
  out["ok"] = ok;
  publish(T_BASE + "/cmd/resp", out);
  if (method == "reboot") {
    delay(300);
    ESP.restart();
  }
}

static void wifi_connect() {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(NODE_ID);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.printf("Wi-Fi: connecting to %s", WIFI_SSID);
  for (int i = 0; i < 30 && WiFi.status() != WL_CONNECTED; i++) {
    delay(500);
    Serial.print('.');
  }
  Serial.println(WiFi.status() == WL_CONNECTED ? " ok " + WiFi.localIP().toString() : " failed (offline mode)");
}

static bool mqtt_connect() {
  String will = T_BASE + "/status";
  if (!s_mqtt.connect(NODE_ID, nullptr, nullptr, will.c_str(), 1, true, "offline")) return false;
  s_mqtt.publish(will.c_str(), "online", true);
  s_mqtt.subscribe((T_BASE + "/cmd").c_str(), 1);
  s_mqtt.subscribe((T_BASE + "/attr").c_str(), 1);
  JsonDocument a;
  a["fw_title"] = FW_TITLE;
  a["fw_version"] = FW_VERSION;
  a["ip"] = WiFi.localIP().toString();
  a["mac"] = WiFi.macAddress();
  a["board"] = "YoloUNO ESP32-S3";
  publish(T_BASE + "/attributes", a);
  ota_report_boot(report_fw);
  Serial.println("MQTT connected to gateway");
  return true;
}

void net_task(void *) {
  wifi_connect();
  espnow_begin();  // after Wi-Fi so ESP-NOW uses the AP channel
  s_mqtt.setServer(GATEWAY_HOST, GATEWAY_MQTT_PORT);
  s_mqtt.setBufferSize(1024);
  s_mqtt.setCallback(on_message);
  uint32_t last_pub = 0, last_try = 0;
  for (;;) {
    if (WiFi.status() == WL_CONNECTED) {
      if (!s_mqtt.connected() && millis() - last_try > 5000) {
        last_try = millis();
        mqtt_connect();
      }
      s_mqtt.loop();
      if (s_mqtt.connected() && millis() - last_pub >= PUBLISH_MS) {
        last_pub = millis();
        JsonDocument d;
        fill_state(d);
        publish(T_BASE + "/telemetry", d);
      }
      if (ota_pending()) ota_run(report_fw);
    }
    vTaskDelay(pdMS_TO_TICKS(20));
  }
}
