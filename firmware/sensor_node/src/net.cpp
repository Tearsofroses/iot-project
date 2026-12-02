// Wi-Fi + MQTT to the local gateway (T08 side of the node), RPC handling, OTA trigger (T14).
// Topics: docs/DESIGN.md section 6.1.
#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include "app_state.h"
#include "config.h"
#include "ota.h"
#include "provision.h"

static WiFiClient s_wifi;
static PubSubClient s_mqtt(s_wifi);
static String T_BASE;  // "gh/<node id>", set in net_task once the node id is known
static String s_fw_state;
static NetCfg s_cfg;   // static: PubSubClient keeps the gateway host pointer
static volatile bool s_ap = false;

bool net_ap_mode() { return s_ap; }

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

// Station attempt; returns true when connected. An empty SSID (forgotten) skips it.
static bool sta_connect(uint32_t timeout_ms) {
  if (s_cfg.ssid.isEmpty()) return false;
  WiFi.begin(s_cfg.ssid.c_str(), s_cfg.pass.c_str());
  Serial.printf("Wi-Fi: connecting to %s", s_cfg.ssid.c_str());
  for (uint32_t t = 0; t < timeout_ms && WiFi.status() != WL_CONNECTED; t += 500) {
    delay(500);
    Serial.print('.');
  }
  bool ok = WiFi.status() == WL_CONNECTED;
  Serial.println(ok ? " ok " + WiFi.localIP().toString() : " failed");
  return ok;
}

// Setup AP on the ESP-NOW fallback channel, so the control loop keeps working while the user
// types the Wi-Fi in. AP_STA keeps the station interface ESP-NOW sends on.
static void start_setup_ap() {
  WiFi.disconnect();
  WiFi.setAutoReconnect(false);
  WiFi.mode(WIFI_AP_STA);
  WiFi.softAP(AP_SSID, AP_PASS, GH_FALLBACK_CHANNEL);
  s_ap = true;
  Serial.printf("Setup AP '%s' (password %s): http://%s/config  (hold BOOT %d s to forget the Wi-Fi)\n", AP_SSID,
                AP_PASS, WiFi.softAPIP().toString().c_str(), BOOT_HOLD_MS / 1000);
}

static void wifi_connect() {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(node_id());
  if (!sta_connect(WIFI_STA_TIMEOUT_MS)) start_setup_ap();
}

// In AP mode with nobody on the AP: retry the station now and then (router came back).
static void retry_station() {
  static uint32_t last = 0;
  if (!s_ap || s_cfg.ssid.isEmpty() || WiFi.softAPgetStationNum() > 0 || millis() - last < STA_RETRY_MS) return;
  last = millis();
  if (sta_connect(10000)) {
    WiFi.softAPdisconnect(true);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    s_ap = false;
    Serial.println("Setup AP closed: back on the Wi-Fi");
  } else {
    WiFi.disconnect();
    WiFi.setAutoReconnect(false);  // no background scanning: it would drop the AP page
    WiFi.softAP(AP_SSID, AP_PASS, GH_FALLBACK_CHANNEL);  // keep AP and ESP-NOW on the fallback channel
  }
}

static bool mqtt_connect() {
  String will = T_BASE + "/status";
  if (!s_mqtt.connect(node_id(), nullptr, nullptr, will.c_str(), 1, true, "offline")) return false;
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
  s_cfg = cfg_load();  // flash (NVS) over the secrets.h defaults
  T_BASE = String("gh/") + node_id();
  wifi_connect();
  espnow_begin();  // after Wi-Fi so ESP-NOW uses the AP channel (or the fallback channel in AP mode)
  s_mqtt.setServer(s_cfg.gw_host.c_str(), s_cfg.gw_port);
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
    retry_station();
    ota_confirm_boot(s_mqtt.connected());
    vTaskDelay(pdMS_TO_TICKS(20));
  }
}
