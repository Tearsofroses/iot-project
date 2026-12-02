// T06: ESP-NOW link to the relay node. Broadcast on the current Wi-Fi channel, filtered by GH_GROUP.
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "../../common/espnow_proto.h"
#include "app_state.h"
#include "config.h"

static const uint8_t BROADCAST[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static uint32_t s_seq = 0;

static void handle(const uint8_t *data, int len) {
  if (!gh_packet_valid(data, len, GH_GROUP)) return;
  const gh_packet_t *p = (const gh_packet_t *)data;
  if (p->type != GH_STATE) return;
  state_lock();
  g_state.relays = p->relays;
  g_state.relay_mode = p->mode;
  g_state.relay_seen_ms = millis();
  g_state.espnow_rx++;
  state_unlock();
}

#if ESP_ARDUINO_VERSION_MAJOR >= 3
static void on_recv(const esp_now_recv_info_t *, const uint8_t *data, int len) { handle(data, len); }
#else
static void on_recv(const uint8_t *, const uint8_t *data, int len) { handle(data, len); }
#endif

bool espnow_begin() {
  if (WiFi.status() != WL_CONNECTED) {  // no AP: both nodes meet on the fallback channel
    esp_wifi_set_promiscuous(true);
    esp_wifi_set_channel(GH_FALLBACK_CHANNEL, WIFI_SECOND_CHAN_NONE);
    esp_wifi_set_promiscuous(false);
  }
  if (esp_now_init() != ESP_OK) {
    Serial.println("ESP-NOW init failed");
    return false;
  }
  esp_now_register_recv_cb(on_recv);
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, BROADCAST, 6);
  peer.channel = 0;  // current channel
  peer.encrypt = false;
  if (!esp_now_is_peer_exist(BROADCAST)) esp_now_add_peer(&peer);
  Serial.printf("ESP-NOW ready on channel %d, MAC %s\n", (int)WiFi.channel(), WiFi.macAddress().c_str());
  return true;
}

static void send(gh_packet_t &p) {
  p.magic = GH_MAGIC;
  p.version = GH_PROTO_VERSION;
  p.group = GH_GROUP;
  p.seq = ++s_seq;
  if (esp_now_send(BROADCAST, (const uint8_t *)&p, sizeof p) == ESP_OK) {
    state_lock();
    g_state.espnow_tx++;
    state_unlock();
  }
}

void espnow_send_decision(const AppState &s, uint8_t want) {
  gh_packet_t p = {};
  p.type = GH_DECISION;
  p.temp = s.temp;
  p.hum = s.hum;
  p.light = s.light;
  p.soil = s.soil;
  memcpy(p.score, s.score, sizeof p.score);
  p.want = want;
  send(p);
}

void espnow_send_command(uint8_t ch, uint8_t on) {
  gh_packet_t p = {};
  p.type = GH_COMMAND;
  p.ch = ch;
  p.on = on;
  send(p);
}
