// Host test for the shared ESP-NOW packet: size, validation and the relay hysteresis helper.
#include <stdio.h>
#include <string.h>
#include "../../common/espnow_proto.h"
#include "../include/decision.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

int main() {
  gh_packet_t p{};
  p.magic = GH_MAGIC; p.version = GH_PROTO_VERSION; p.group = 3;
  CHECK(gh_packet_valid((uint8_t *)&p, sizeof p, 3));
  CHECK(!gh_packet_valid((uint8_t *)&p, sizeof p, 4));
  CHECK(!gh_packet_valid((uint8_t *)&p, sizeof p - 1, 3));
  p.magic = 0; CHECK(!gh_packet_valid((uint8_t *)&p, sizeof p, 3));

  // Hysteresis: on above 0.6, off below 0.4, hold in between.
  uint8_t want = 0;
  float s1[3] = {0.7f, 0.5f, 0.1f};
  want = gh_decide(s1, want, 0);
  CHECK(want == GH_WANT_FAN);
  float s2[3] = {0.5f, 0.65f, 0.1f};
  want = gh_decide(s2, want, 0);
  CHECK(want == (GH_WANT_FAN | GH_WANT_MIST));
  float s3[3] = {0.3f, 0.45f, 0.9f};
  want = gh_decide(s3, want, 1);
  CHECK(want == (GH_WANT_MIST | GH_WANT_LIGHT | GH_WANT_ALARM));
  printf(fails ? "FAIL\n" : "PASS (proto + hysteresis)\n");
  return fails ? 1 : 0;
}
