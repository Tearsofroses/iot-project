// Sensor node configuration. Secrets live in secrets.h (git-ignored, copy secrets.h.example).
#pragma once
#include "secrets.h"

#define NODE_ID "gh-sensor-01"
#define FW_TITLE "gh-sensor"
#define FW_VERSION "1.0.0"   // bump for every OTA build

#define GH_GROUP 1              // must match the relay node
#define GH_FALLBACK_CHANNEL 1   // ESP-NOW channel when no Wi-Fi AP is reachable (relay node: same)

// YoloUNO pins
#define PIN_SDA 11
#define PIN_SCL 12
#define PIN_LIGHT 1        // A0 header - check the silkscreen of your board
#define PIN_SOIL 2         // A1 header
#define PIN_NEOPIXEL 45
#define PIN_LED 48
#define LCD_ADDR 0x21      // 33, as in Lab 3
#define LIGHT_INVERT 0     // 1 if the module reads high in the dark
#define SOIL_RAW_DRY 3300  // calibrate: raw ADC in dry air
#define SOIL_RAW_WET 1300  // calibrate: raw ADC in a glass of water

#define SAMPLE_MS_DEFAULT 2000
#define PUBLISH_MS 5000
#define DEFAULT_MAX_TEMP 35.0f
#define DEFAULT_MIN_SOIL 20.0f
