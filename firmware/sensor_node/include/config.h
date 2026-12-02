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
#undef PIN_NEOPIXEL  // the generic esp32-s3-devkitc-1 variant defines its own
#define PIN_NEOPIXEL 45
#define PIN_LED 48
#define LCD_ADDR 0x21      // 33, as in Lab 3
#define LIGHT_INVERT 0     // 1 if the module reads high in the dark
#define SOIL_RAW_DRY 3300  // calibrate: raw ADC in dry air
#define SOIL_RAW_WET 1300  // calibrate: raw ADC in a glass of water

#define PIN_BOOT 0         // BOOT button, active low

// Wi-Fi provisioning (provision.cpp): setup AP when the saved/default credentials fail
#define WIFI_STA_TIMEOUT_MS 20000  // try the station connection this long before opening the AP
#define STA_RETRY_MS 120000        // in AP mode with nobody connected, retry the station this often
#define AP_SSID "gh-sensor-setup"
#define AP_PASS "greenhouse"       // >= 8 characters; the AP is only up while the Wi-Fi is not set
#define BOOT_HOLD_MS 3000          // hold BOOT this long to forget the Wi-Fi

#define OTA_VALIDATE_TIMEOUT_MS 120000  // new OTA image must reach the gateway in this time or roll back

#define SAMPLE_MS_DEFAULT 2000
#define PUBLISH_MS 5000
#define DEFAULT_MAX_TEMP 35.0f
#define DEFAULT_MIN_SOIL 20.0f
