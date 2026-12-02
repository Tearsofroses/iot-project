// Sensor node (gh-sensor-01) - YoloUNO ESP32-S3.
// Tasks: sensors (DHT20/ADC/LCD), TinyML (T04), network (Wi-Fi + MQTT to the gateway, OTA T14),
// web server (T07). ESP-NOW (T06) runs from callbacks. See docs/DESIGN.md.
#include <Arduino.h>
#include "app_state.h"
#include "config.h"
#include "provision.h"

AppState g_state;
static SemaphoreHandle_t s_lock;

void state_init() { s_lock = xSemaphoreCreateMutex(); }
void state_lock() { xSemaphoreTake(s_lock, portMAX_DELAY); }
void state_unlock() { xSemaphoreGive(s_lock); }
AppState state_copy() {
  state_lock();
  AppState c = g_state;
  state_unlock();
  return c;
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.printf("\n%s %s v%s\n", node_id(), FW_TITLE, FW_VERSION);
  state_init();
  g_state.interval_ms = SAMPLE_MS_DEFAULT;
  g_state.max_temp = DEFAULT_MAX_TEMP;
  g_state.min_soil = DEFAULT_MIN_SOIL;

  xTaskCreate(sensors_task, "sensors", 4096, nullptr, 3, nullptr);
  xTaskCreate(tinyml_task, "TinyML", 4096, nullptr, 1, nullptr);  // 4096 B as in the Week 11 lecture
  xTaskCreate(net_task, "net", 8192, nullptr, 2, nullptr);        // Wi-Fi, ESP-NOW, MQTT, OTA
  xTaskCreate(web_task, "web", 6144, nullptr, 1, nullptr);
  xTaskCreate(boot_button_task, "boot", 3072, nullptr, 1, nullptr);  // hold BOOT: forget the Wi-Fi
}

void loop() { vTaskDelay(portMAX_DELAY); }
