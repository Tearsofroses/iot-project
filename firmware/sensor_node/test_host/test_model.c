// Host test: the C forward pass must match the Keras outputs exported by ml/train.py.
// Run: make -C firmware/sensor_node/test_host
#include <math.h>
#include <stdio.h>
#include "../include/gh_infer.h"
#include "test_vectors.h"

int main(void) {
  float worst = 0.f;
  for (int v = 0; v < GH_N_VECTORS; v++) {
    float s[GH_N_OUT];
    gh_infer_c(&TV_IN[v * GH_N_IN], s);
    for (int k = 0; k < GH_N_OUT; k++) {
      float d = fabsf(s[k] - TV_OUT[v * GH_N_OUT + k]);
      if (d > worst) worst = d;
    }
  }
  printf("max |C - Keras| over %d vectors = %g\n", GH_N_VECTORS, worst);
  if (worst > 1e-4f) { printf("FAIL\n"); return 1; }
  printf("PASS\n");
  return 0;
}
