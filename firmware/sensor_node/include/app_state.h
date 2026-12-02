// State shared between the FreeRTOS tasks of the sensor node. Guard with state_lock().
#pragma once
#include <Arduino.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

struct AppState {
  // sensors (sensor task)
  float temp = NAN, hum = NAN, light = NAN, soil = NAN;
  uint32_t sample_ms = 0;
  // AI (TinyML task)
  float score[3] = {0, 0, 0};  // fan, mist, light
  uint8_t want = 0;            // GH_WANT_* bits
  uint32_t ai_us = 0;
  float ai_diff = 0;           // |TFLM - C fallback|, proves both agree
  // relay node as last seen over ESP-NOW
  uint8_t relays = 0;
  uint8_t relay_mode = 0;      // 0 AUTO, 1 MANUAL
  uint32_t relay_seen_ms = 0;
  uint32_t espnow_tx = 0, espnow_rx = 0;
  // settings (shared attributes from CoreIOT)
  uint32_t interval_ms = 2000;
  float max_temp = 35.0f, min_soil = 20.0f;
};

extern AppState g_state;
void state_init();
void state_lock();
void state_unlock();
AppState state_copy();

// tasks / modules
void sensors_task(void *);
void tinyml_task(void *);
void net_task(void *);
void web_task(void *);
bool net_ap_mode();  // true while the Wi-Fi setup access point is up (provision.cpp / net.cpp)
bool espnow_begin();
void espnow_send_decision(const AppState &s, uint8_t want);
void espnow_send_command(uint8_t ch, uint8_t on);  // ch 1..4 relay, ch 0 = mode (on: 0 AUTO, 1 MANUAL)
