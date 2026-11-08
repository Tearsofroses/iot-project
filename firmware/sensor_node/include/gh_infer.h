// Plain C forward pass of the greenhouse model (same weights as the .tflite).
// Used when USE_TFLM=0 and by test_host/ to check the firmware maths against Keras.
#pragma once
#include <math.h>
#include "model_weights.h"

static inline void gh_dense(const float *in, int n_in, const float *w, const float *b, int n_out,
                            float *out, int relu) {
  for (int j = 0; j < n_out; j++) {
    float acc = b[j];
    for (int i = 0; i < n_in; i++) acc += in[i] * w[i * n_out + j];  // Keras kernel is [in][out]
    out[j] = relu ? (acc > 0.f ? acc : 0.f) : acc;
  }
}

static inline void gh_normalise(const float raw[GH_N_IN], float out[GH_N_IN]) {
  for (int i = 0; i < GH_N_IN; i++) out[i] = (raw[i] - GH_MEAN[i]) / GH_STD[i];
}

// raw = {temp, hum, light, soil}; scores = {fan, mist, light} in 0..1
static inline void gh_infer_c(const float raw[GH_N_IN], float scores[GH_N_OUT]) {
  float x[GH_N_IN], h1[GH_N_H1], h2[GH_N_H2], z[GH_N_OUT];
  gh_normalise(raw, x);
  gh_dense(x, GH_N_IN, GH_W1, GH_B1, GH_N_H1, h1, 1);
  gh_dense(h1, GH_N_H1, GH_W2, GH_B2, GH_N_H2, h2, 1);
  gh_dense(h2, GH_N_H2, GH_W3, GH_B3, GH_N_OUT, z, 0);
  for (int k = 0; k < GH_N_OUT; k++) scores[k] = 1.f / (1.f + expf(-z[k]));
}
