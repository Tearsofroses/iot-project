#pragma once
#include "secrets.h"

#define NODE_ID "gh-relay-01"
#define FW_TITLE "gh-relay"
#define FW_VERSION "1.0.0"
#define GH_GROUP 1             // must match the sensor node
#define GH_FALLBACK_CHANNEL 1

// templates.blakadder.com/YD-ESP32-C3-4IN4OUT.html
static const uint8_t RELAY_PINS[4] = {4, 5, 6, 7};   // R1 fan, R2 mist, R3 grow light, R4 alarm
static const uint8_t BUTTON_PINS[4] = {0, 1, 8, 9};  // active low
#ifndef RELAY_ON_LEVEL
#define RELAY_ON_LEVEL HIGH    // external modules in low-trigger mode: build with -D RELAY_ON_LEVEL=LOW
#endif

#define PUBLISH_MS 10000
#define AUTO_FAILSAFE_MS 60000  // AUTO: no decision for this long -> mist pump off
#define LONG_PRESS_MS 2000      // hold button 1 -> back to AUTO
