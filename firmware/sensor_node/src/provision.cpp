// Wi-Fi provisioning: NVS storage, the /config form and the BOOT-hold reset. See provision.h.
#include "provision.h"
#include <Preferences.h>
#include <WiFi.h>
#include "app_state.h"
#include "config.h"

static uint32_t s_reboot_at = 0;

NetCfg cfg_load() {
  NetCfg c;
  c.ssid = WIFI_SSID;
  c.pass = WIFI_PASS;
  c.gw_host = GATEWAY_HOST;
  c.gw_port = GATEWAY_MQTT_PORT;
  c.node_id = NODE_ID;
  Preferences p;
  if (!p.begin("net", true)) return c;  // namespace not created yet: defaults
  // A stored (even empty) "ssid" wins over secrets.h; empty means "forgotten" -> setup AP.
  if (p.isKey("ssid")) {
    c.ssid = p.getString("ssid");
    c.pass = p.getString("pass");
  }
  if (p.isKey("gw")) c.gw_host = p.getString("gw");
  if (p.isKey("port")) c.gw_port = p.getUShort("port", c.gw_port);
  if (p.isKey("node")) c.node_id = p.getString("node");
  p.end();
  return c;
}

void cfg_clear() {
  Preferences p;
  p.begin("net", false);
  p.putString("ssid", "");
  p.putString("pass", "");
  p.end();
}

const char *node_id() {
  static String id = cfg_load().node_id;
  return id.c_str();
}

// ---------- /config page ----------
static String esc(const String &s) {  // HTML-escape a value placed inside an attribute
  String o;
  for (char ch : s) {
    if (ch == '&') o += "&amp;";
    else if (ch == '<') o += "&lt;";
    else if (ch == '"') o += "&quot;";
    else o += ch;
  }
  return o;
}

static bool valid_host(const String &h) {
  if (h.length() < 1 || h.length() > 63) return false;
  for (char ch : h)
    if (!(isalnum((unsigned char)ch) || ch == '.' || ch == '-' || ch == '_')) return false;
  return true;
}

static bool valid_node(const String &n) {
  if (n.length() < 1 || n.length() > 32) return false;
  for (char ch : n)
    if (!(islower((unsigned char)ch) || isdigit((unsigned char)ch) || ch == '-')) return false;
  return true;
}

static void send_form(WebServer &s, const char *msg, int code = 200) {
  NetCfg c = cfg_load();
  String h;
  h.reserve(2400);
  h += F("<!doctype html><html><head><meta charset=utf-8><meta name=viewport "
         "content='width=device-width,initial-scale=1'><title>Wi-Fi settings</title><style>"
         "body{font-family:system-ui,sans-serif;margin:16px;background:#f6f7f4;color:#1d2b1f;max-width:460px}"
         "label{display:block;margin:10px 0 2px;font-size:13px;color:#5b6b5d}"
         "input{width:100%;box-sizing:border-box;padding:9px;font-size:15px;border:1px solid #b8c4b5;"
         "border-radius:6px}button{margin-top:14px;padding:10px 16px;font-size:15px;border:0;"
         "border-radius:8px;background:#2f7d32;color:#fff}.m{background:#fff3cd;padding:8px;"
         "border-radius:6px}small{color:#5b6b5d}</style></head><body><h1 style='font-size:20px'>");
  h += F("Wi-Fi settings</h1><p><small>");
  if (net_ap_mode()) {
    h += F("Setup access point is on: this node is not on your Wi-Fi yet.");
  } else {
    h += F("Connected to ");
    h += esc(WiFi.SSID());
    h += ", ";
    h += WiFi.localIP().toString();
  }
  h += F("</small></p>");
  if (msg[0]) {
    h += F("<p class=m>");
    h += msg;
    h += F("</p>");
  }
  h += F("<form method=POST action=/config/save><label>Wi-Fi name (SSID)</label>"
         "<input name=ssid maxlength=32 required value=\"");
  h += esc(c.ssid);
  h += F("\"><label>Password <small>(8-63 characters; empty keeps the saved one for the same SSID)"
         "</small></label><input name=pass type=password maxlength=63 autocomplete=off>"
         "<label>Gateway IP or host (Mosquitto)</label><input name=gw maxlength=63 required value=\"");
  h += esc(c.gw_host);
  h += F("\"><label>Gateway MQTT port</label><input name=port type=number min=1 max=65535 value=\"");
  h += String(c.gw_port);
  h += F("\"><label>Node id <small>(a-z, 0-9, -; must match gateway config.yaml)</small></label>"
         "<input name=node maxlength=32 required value=\"");
  h += esc(c.node_id);
  h += F("\"><button>Save and reboot</button></form>"
         "<p><small>Hold the BOOT button for 3 s to forget the Wi-Fi and open the setup AP again.</small>"
         "</p><p><a href=/>Back to the dashboard</a></p></body></html>");
  s.send(code, "text/html", h);
}

static void save(WebServer &s) {
  NetCfg old = cfg_load();
  String ssid = s.arg("ssid"), pass = s.arg("pass"), gw = s.arg("gw"), node = s.arg("node");
  ssid.trim();
  gw.trim();
  node.trim();
  long port = s.arg("port").toInt();
  if (ssid.length() < 1 || ssid.length() > 32) return send_form(s, "SSID must be 1-32 characters.", 400);
  if (pass.length() == 0 && ssid == old.ssid) pass = old.pass;
  if (pass.length() && (pass.length() < 8 || pass.length() > 63))
    return send_form(s, "Password must be 8-63 characters (or empty for an open network).", 400);
  if (!valid_host(gw)) return send_form(s, "Gateway host: letters, digits, . - _ only.", 400);
  if (port < 1 || port > 65535) return send_form(s, "Port must be 1-65535.", 400);
  if (!valid_node(node)) return send_form(s, "Node id: a-z, 0-9 and - only (max 32).", 400);

  Preferences p;
  p.begin("net", false);
  p.putString("ssid", ssid);
  p.putString("pass", pass);
  p.putString("gw", gw);
  p.putUShort("port", (uint16_t)port);
  p.putString("node", node);
  p.end();
  Serial.printf("config saved: ssid '%s', gateway %s:%ld, node %s -> reboot\n", ssid.c_str(), gw.c_str(), port,
                node.c_str());
  s.send(200, "text/html",
         "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
         "<body style='font-family:system-ui;margin:16px'><h2>Saved</h2><p>The node reboots in 2 s and joins "
         "the Wi-Fi. If it cannot, the setup access point opens again after 20 s.</p></body>");
  s_reboot_at = millis() + 2000;
}

void provision_routes(WebServer &s) {
  s.on("/config", HTTP_GET, [&s] { send_form(s, ""); });
  s.on("/config/save", HTTP_POST, [&s] { save(s); });
}

void provision_tick() {
  if (s_reboot_at && (int32_t)(millis() - s_reboot_at) >= 0) ESP.restart();
}

// ---------- BOOT button ----------
void boot_button_task(void *) {
  pinMode(PIN_BOOT, INPUT_PULLUP);
  while (digitalRead(PIN_BOOT) == LOW) vTaskDelay(pdMS_TO_TICKS(50));  // held during boot: wait for release
  uint32_t down = 0;
  for (;;) {
    if (digitalRead(PIN_BOOT) == LOW) {
      if (!down) down = millis();
      if (millis() - down >= BOOT_HOLD_MS) {
        Serial.println("BOOT held: Wi-Fi forgotten, rebooting into the setup AP");
        cfg_clear();
        delay(300);
        ESP.restart();
      }
    } else {
      down = 0;
    }
    vTaskDelay(pdMS_TO_TICKS(50));
  }
}
