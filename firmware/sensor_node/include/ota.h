// T14: OTA through CoreIOT shared attributes (fw_title, fw_version, fw_url, fw_checksum...).
#pragma once
#include <ArduinoJson.h>
#include <functional>

using OtaReport = std::function<void(const char *state, const char *error)>;

void ota_on_attributes(JsonObjectConst attrs);  // call from the MQTT callback (only stores the request)
bool ota_pending();
void ota_run(const OtaReport &report);          // call from the network task; reboots on success
void ota_report_boot(const OtaReport &report);  // after reboot: report UPDATED once
int ota_version_cmp(const char *a, const char *b);
