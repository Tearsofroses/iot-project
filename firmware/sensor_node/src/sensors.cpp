// F01: DHT20 over I2C + light and soil over ADC, LCD 16x2 and NeoPixel status.
#include <Adafruit_NeoPixel.h>
#include <DHT20.h>
#include <LiquidCrystal_I2C.h>
#include <Wire.h>
#include "../../common/espnow_proto.h"
#include "app_state.h"
#include "config.h"

static DHT20 dht(&Wire);
static LiquidCrystal_I2C lcd(LCD_ADDR, 16, 2);
static Adafruit_NeoPixel pixel(1, PIN_NEOPIXEL, NEO_GRB + NEO_KHZ800);

static float adc_percent(int pin, bool invert) {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) sum += analogRead(pin);
  float pct = (sum / 8.0f) * 100.0f / 4095.0f;
  return invert ? 100.0f - pct : pct;
}

static float soil_percent() {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) sum += analogRead(PIN_SOIL);
  float raw = sum / 8.0f;
  float pct = (SOIL_RAW_DRY - raw) * 100.0f / (SOIL_RAW_DRY - SOIL_RAW_WET);
  return constrain(pct, 0.0f, 100.0f);
}

static void show(const AppState &s) {
  char l1[17], l2[17];
  snprintf(l1, sizeof l1, "T%4.1f H%3.0f L%3.0f", s.temp, s.hum, s.light);
  snprintf(l2, sizeof l2, "S%3.0f %c%c%c%c %s", s.soil, s.relays & 1 ? 'F' : '-', s.relays & 2 ? 'M' : '-',
           s.relays & 4 ? 'L' : '-', s.relays & 8 ? 'A' : '-', s.relay_mode ? "MAN" : "AUT");
  lcd.setCursor(0, 0);
  lcd.print(l1);
  lcd.setCursor(0, 1);
  lcd.print(l2);

  uint32_t c = pixel.Color(0, 40, 0);                      // green: fine
  if (s.want & GH_WANT_MIST) c = pixel.Color(0, 0, 60);    // blue: watering
  if (s.want & GH_WANT_FAN) c = pixel.Color(40, 30, 0);    // amber: cooling
  if (s.want & GH_WANT_ALARM) c = pixel.Color(80, 0, 0);   // red: alarm
  if (net_ap_mode()) c = pixel.Color(60, 0, 60);           // purple: Wi-Fi setup AP is open
  pixel.setPixelColor(0, c);
  pixel.show();
}

void sensors_task(void *) {
  Wire.begin(PIN_SDA, PIN_SCL);
  dht.begin();
  lcd.init();
  lcd.backlight();
  pixel.begin();
  pinMode(PIN_LED, OUTPUT);
  analogReadResolution(12);

  for (;;) {
    int rc = dht.read();
    float t = dht.getTemperature(), h = dht.getHumidity();
    if (rc != DHT20_OK) {
      Serial.printf("DHT20 read error %d\n", rc);
      t = h = NAN;
    }
    float light = adc_percent(PIN_LIGHT, LIGHT_INVERT);
    float soil = soil_percent();

    state_lock();
    g_state.temp = t;
    g_state.hum = h;
    g_state.light = light;
    g_state.soil = soil;
    g_state.sample_ms = millis();
    uint32_t interval = g_state.interval_ms;
    AppState snap = g_state;
    state_unlock();

    show(snap);
    digitalWrite(PIN_LED, !digitalRead(PIN_LED));
    vTaskDelay(pdMS_TO_TICKS(interval));
  }
}
