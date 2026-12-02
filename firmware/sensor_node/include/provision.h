// Wi-Fi provisioning (learned from the HK251 reports): credentials live in flash (NVS), a setup AP
// opens when the saved/default credentials fail, the same form is at /config in STA mode, and
// holding BOOT for BOOT_HOLD_MS forgets the Wi-Fi and reboots into the setup AP.
#pragma once
#include <Arduino.h>
#include <WebServer.h>

struct NetCfg {
  String ssid, pass, gw_host, node_id;
  uint16_t gw_port = 1883;
};

NetCfg cfg_load();                 // NVS namespace "net" on top of the secrets.h / config.h defaults
void cfg_clear();                  // forget SSID + password (gateway and node id stay)
const char *node_id();             // NVS override or NODE_ID; stable pointer, read once
void provision_routes(WebServer &s);  // GET /config, POST /config/save
void provision_tick();             // call from the web loop: performs the reboot after a save
void boot_button_task(void *);     // hold BOOT: cfg_clear() + reboot -> setup AP
