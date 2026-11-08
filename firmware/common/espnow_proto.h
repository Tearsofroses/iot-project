// ESP-NOW packet shared by the sensor node and the relay node (T06).
// See docs/DESIGN.md section 6.2. Keep this struct identical on both sides.
#pragma once
#include <stdint.h>

#define GH_MAGIC 0x47  // 'G'
#define GH_PROTO_VERSION 1

enum gh_type : uint8_t {
  GH_DECISION = 1,  // sensor -> relay: AI decision + readings
  GH_COMMAND = 2,   // sensor -> relay: switch one relay (from the sensor node's web page)
  GH_STATE = 3,     // relay -> sensor: relay bits + mode, sent after every change and every DECISION
};

enum gh_want_bits : uint8_t {
  GH_WANT_FAN = 1 << 0,
  GH_WANT_MIST = 1 << 1,
  GH_WANT_LIGHT = 1 << 2,
  GH_WANT_ALARM = 1 << 3,
};

typedef struct __attribute__((packed)) {
  uint8_t magic;
  uint8_t version;
  uint8_t type;
  uint8_t group;
  uint32_t seq;
  float temp, hum, light, soil;
  float score[3];
  uint8_t want;
  uint8_t ch;
  uint8_t on;
  uint8_t relays;
  uint8_t mode;  // 0 AUTO, 1 MANUAL
} gh_packet_t;

static_assert(sizeof(gh_packet_t) == 41, "gh_packet_t layout changed - update both nodes");

static inline bool gh_packet_valid(const uint8_t *data, int len, uint8_t group) {
  if (len != (int)sizeof(gh_packet_t)) return false;
  const gh_packet_t *p = (const gh_packet_t *)data;
  return p->magic == GH_MAGIC && p->version == GH_PROTO_VERSION && p->group == group;
}
