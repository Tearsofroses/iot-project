// Turns the three model scores into relay wishes with hysteresis (host-testable).
#pragma once
#include <stdint.h>
#include "../../common/espnow_proto.h"

#define GH_ON_THRESHOLD 0.6f
#define GH_OFF_THRESHOLD 0.4f

static inline uint8_t gh_decide(const float score[3], uint8_t prev, bool alarm) {
  static const uint8_t bits[3] = {GH_WANT_FAN, GH_WANT_MIST, GH_WANT_LIGHT};
  uint8_t want = 0;
  for (int k = 0; k < 3; k++) {
    bool was = prev & bits[k];
    bool on = was ? score[k] > GH_OFF_THRESHOLD : score[k] > GH_ON_THRESHOLD;
    if (on) want |= bits[k];
  }
  if (alarm) want |= GH_WANT_ALARM;
  return want;
}
