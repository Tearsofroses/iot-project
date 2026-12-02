// T14: download the image from fw_url, check SHA-256, flash the other OTA slot, reboot.
// The fw_state values are the ones the ThingsBoard/CoreIOT OTA widgets understand.
#include "ota.h"
#include <HTTPClient.h>
#include <Preferences.h>
#include <Update.h>
#include <WiFi.h>
#include <WiFiClient.h>
#include <WiFiClientSecure.h>
#include <esp_ota_ops.h>
#include <mbedtls/sha256.h>
#include "config.h"

// Overrides the weak hook of the Arduino core, which would otherwise mark every new OTA image
// valid at boot. We mark it ourselves in ota_confirm_boot() once the gateway is reachable.
extern "C" bool verifyRollbackLater() { return true; }

void ota_confirm_boot(bool online) {
  static bool done = false;
  static uint32_t last = 0;
  if (done || millis() - last < 1000) return;  // reads flash: once a second is enough
  last = millis();
  const esp_partition_t *run = esp_ota_get_running_partition();
  esp_ota_img_states_t st;
  if (esp_ota_get_state_partition(run, &st) != ESP_OK || st != ESP_OTA_IMG_PENDING_VERIFY) {
    done = true;  // USB-flashed or already confirmed
    return;
  }
  if (online) {
    esp_ota_mark_app_valid_cancel_rollback();
    Serial.println("OTA: new image confirmed (gateway reachable)");
    done = true;
  } else if (millis() > OTA_VALIDATE_TIMEOUT_MS) {
    Serial.println("OTA: new image never reached the gateway, rolling back");
    esp_ota_mark_app_invalid_rollback_and_reboot();
  }
}

static String s_title, s_version, s_url, s_checksum, s_algo;
static size_t s_size = 0;
static volatile bool s_pending = false;

int ota_version_cmp(const char *a, const char *b) {
  int x[3] = {0, 0, 0}, y[3] = {0, 0, 0};
  sscanf(a, "%d.%d.%d", &x[0], &x[1], &x[2]);
  sscanf(b, "%d.%d.%d", &y[0], &y[1], &y[2]);
  for (int i = 0; i < 3; i++)
    if (x[i] != y[i]) return x[i] < y[i] ? -1 : 1;
  return 0;
}

void ota_on_attributes(JsonObjectConst a) {
  if (!a["fw_version"].is<const char *>()) return;
  s_title = a["fw_title"] | FW_TITLE;
  s_version = a["fw_version"].as<const char *>();
  s_url = a["fw_url"] | "";
  s_checksum = a["fw_checksum"] | "";
  s_algo = a["fw_checksum_algorithm"] | "SHA256";
  s_size = a["fw_size"] | 0;
  s_pending = s_title == FW_TITLE && s_url.length() && ota_version_cmp(FW_VERSION, s_version.c_str()) < 0;
  Serial.printf("OTA attributes: %s %s (%s) -> %s\n", s_title.c_str(), s_version.c_str(), s_url.c_str(),
                s_pending ? "update" : "ignore");
}

bool ota_pending() { return s_pending; }

void ota_run(const OtaReport &report) {
  s_pending = false;
  report("DOWNLOADING", nullptr);
  HTTPClient http;
  WiFiClientSecure tls;
  if (s_url.startsWith("https://")) {
    tls.setInsecure();  // demo only: pin the CA in a real product
    http.begin(tls, s_url);
  } else {
    http.begin(s_url);
  }
  http.setFollowRedirects(HTTPC_FORCE_FOLLOW_REDIRECTS);
  int code = http.GET();
  if (code != HTTP_CODE_OK) {
    report("FAILED", ("HTTP " + String(code)).c_str());
    http.end();
    return;
  }
  int len = http.getSize();
  if (!Update.begin(len > 0 ? len : UPDATE_SIZE_UNKNOWN)) {
    report("FAILED", Update.errorString());
    http.end();
    return;
  }
  mbedtls_sha256_context sha;
  mbedtls_sha256_init(&sha);
  mbedtls_sha256_starts(&sha, 0);
  WiFiClient *stream = http.getStreamPtr();
  uint8_t buf[1024];
  size_t total = 0;
  uint32_t last = millis();
  while (http.connected() && (len <= 0 || total < (size_t)len)) {
    size_t avail = stream->available();
    if (!avail) {
      if (millis() - last > 15000) break;
      delay(5);
      continue;
    }
    int n = stream->readBytes(buf, min(avail, sizeof buf));
    mbedtls_sha256_update(&sha, buf, n);
    if (Update.write(buf, n) != (size_t)n) break;
    total += n;
    last = millis();
  }
  http.end();
  uint8_t digest[32];
  mbedtls_sha256_finish(&sha, digest);
  mbedtls_sha256_free(&sha);
  if ((len > 0 && total != (size_t)len) || (s_size && total != s_size)) {
    Update.abort();
    report("FAILED", "size mismatch");
    return;
  }
  report("DOWNLOADED", nullptr);
  char hex[65];
  for (int i = 0; i < 32; i++) sprintf(hex + 2 * i, "%02x", digest[i]);
  if (s_checksum.length() && s_algo.equalsIgnoreCase("SHA256") && !s_checksum.equalsIgnoreCase(hex)) {
    Update.abort();
    report("FAILED", "checksum mismatch");
    return;
  }
  report("VERIFIED", nullptr);
  if (!Update.end(true)) {
    report("FAILED", Update.errorString());
    return;
  }
  Preferences p;
  p.begin("ota", false);
  p.putString("target", s_version);
  p.end();
  report("UPDATING", nullptr);
  delay(500);
  ESP.restart();
}

void ota_report_boot(const OtaReport &report) {
  Preferences p;
  p.begin("ota", false);
  String target = p.getString("target", "");
  if (target.length()) {
    p.remove("target");
    if (target == FW_VERSION) report("UPDATED", nullptr);
    else report("FAILED", "booted old image");
  }
  p.end();
}
