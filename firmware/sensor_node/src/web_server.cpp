// T07 / F05: on-device web server - live readings, AI scores and relay control over ESP-NOW.
// Works with no gateway and no internet: open http://gh-sensor-01.local or the IP shown on Serial.
#include <ArduinoJson.h>
#include <ESPmDNS.h>
#include <WebServer.h>
#include <WiFi.h>
#include "app_state.h"
#include "config.h"
#include "provision.h"

static WebServer server(80);

static const char PAGE[] PROGMEM = R"HTML(<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Greenhouse node</title>
<style>body{font-family:system-ui,sans-serif;margin:16px;background:#f6f7f4;color:#1d2b1f}
h1{font-size:20px}.g{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}
.c{background:#fff;border-radius:10px;padding:12px;box-shadow:0 1px 3px #0002}.v{font-size:26px;font-weight:600}
.l{color:#5b6b5d;font-size:13px}button{font-size:15px;padding:10px;border:0;border-radius:8px;width:100%;
background:#dfe6dc}button.on{background:#2f7d32;color:#fff}.bar{height:6px;background:#e5e9e3;border-radius:3px}
.bar>i{display:block;height:6px;background:#2f7d32;border-radius:3px}</style></head><body>
<h1>Greenhouse sensor node <small id="fw"></small></h1>
<div class="g">
<div class="c"><div class="l">Temperature</div><div class="v" id="temp">-</div></div>
<div class="c"><div class="l">Humidity</div><div class="v" id="hum">-</div></div>
<div class="c"><div class="l">Light</div><div class="v" id="light">-</div></div>
<div class="c"><div class="l">Soil moisture</div><div class="v" id="soil">-</div></div></div>
<h2 style="font-size:16px">AI (TinyML on this board)</h2><div class="g" id="ai"></div>
<h2 style="font-size:16px">Relays (via ESP-NOW) <small id="mode"></small></h2><div class="g" id="rel"></div>
<p class="l" id="link"></p><p class="l"><a href="/config">Wi-Fi settings</a></p>
<script>
const R=['Fan','Mist','Grow light','Alarm'],A=['Fan','Mist','Grow light'];
async function cmd(q){await fetch('/api/'+q,{method:'POST'});setTimeout(load,300)}
async function load(){const s=await (await fetch('/api/state')).json();
for(const k of['temp','hum','light','soil'])document.getElementById(k).textContent=
 s[k]==null?'-':s[k].toFixed(1)+(k=='temp'?' °C':' %');
document.getElementById('fw').textContent='v'+s.fw;
document.getElementById('ai').innerHTML=s.score.map((v,i)=>`<div class="c"><div class="l">${A[i]}</div>
<div class="v">${(v*100).toFixed(0)}%</div><div class="bar"><i style="width:${v*100}%"></i></div></div>`).join('');
document.getElementById('rel').innerHTML=R.map((n,i)=>{const on=s.relays>>i&1;
return `<div class="c"><button class="${on?'on':''}" onclick="cmd('relay?ch=${i+1}&on=${on?0:1}')">${n}: ${on?'ON':'OFF'}</button></div>`}).join('')+
`<div class="c"><button onclick="cmd('mode?m=${s.mode?0:1}')">Switch to ${s.mode?'AUTO':'MANUAL'}</button></div>`;
document.getElementById('mode').textContent=s.mode?'MANUAL':'AUTO';
document.getElementById('link').textContent='Relay node last seen '+(s.link_age_s<0?'never':s.link_age_s+' s ago')+
 ' · inference '+s.ai_us+' µs · RSSI '+s.rssi+' dBm'}
load();setInterval(load,2000)</script></body></html>)HTML";

static void handle_state() {
  AppState s = state_copy();
  JsonDocument d;
  if (!isnan(s.temp)) d["temp"] = s.temp;
  if (!isnan(s.hum)) d["hum"] = s.hum;
  d["light"] = s.light;
  d["soil"] = s.soil;
  JsonArray sc = d["score"].to<JsonArray>();
  for (float v : s.score) sc.add(v);
  d["want"] = s.want;
  d["relays"] = s.relays;
  d["mode"] = s.relay_mode;
  d["link_age_s"] = s.relay_seen_ms ? (int)((millis() - s.relay_seen_ms) / 1000) : -1;
  d["ai_us"] = s.ai_us;
  d["rssi"] = WiFi.RSSI();
  d["fw"] = FW_VERSION;
  String out;
  serializeJson(d, out);
  server.send(200, "application/json", out);
}

void web_task(void *) {
  // Start in STA mode once connected, or in setup-AP mode (the page is then at 192.168.4.1).
  while (WiFi.status() != WL_CONNECTED && !net_ap_mode()) vTaskDelay(pdMS_TO_TICKS(500));
  server.on("/", [] { server.send_P(200, "text/html", PAGE); });
  server.on("/api/state", HTTP_GET, handle_state);
  server.on("/api/relay", HTTP_POST, [] {
    int ch = server.arg("ch").toInt();
    if (ch < 1 || ch > 4) return server.send(400, "text/plain", "ch 1..4");
    espnow_send_command(ch, server.arg("on").toInt() ? 1 : 0);
    server.send(200, "application/json", "{\"ok\":true}");
  });
  server.on("/api/mode", HTTP_POST, [] {
    espnow_send_command(0, server.arg("m").toInt() ? 1 : 0);
    server.send(200, "application/json", "{\"ok\":true}");
  });
  provision_routes(server);  // /config: Wi-Fi, gateway and node id saved in flash
  server.begin();
  Serial.printf("Web server: http://%s.local  http://%s  (setup AP: http://192.168.4.1/config)\n", node_id(),
                WiFi.localIP().toString().c_str());
  bool mdns_on = false;
  for (;;) {
    if (!mdns_on && WiFi.status() == WL_CONNECTED) {  // also after the station joins later
      MDNS.begin(node_id());
      MDNS.addService("http", "tcp", 80);
      mdns_on = true;
    }
    server.handleClient();
    provision_tick();
    vTaskDelay(pdMS_TO_TICKS(5));
  }
}
