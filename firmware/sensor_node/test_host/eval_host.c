#define _POSIX_C_SOURCE 199309L
// Runs the firmware's C inference (gh_infer.h) over a CSV of test rows on the host.
// Input (stdin): lines "temp,hum,light,soil,fan,mist,light_on". Prints accuracy / F1 per
// output at a 0.5 threshold and the mean time per inference on this machine.
// Used by ml/host_eval.py; host timing is NOT the ESP32-S3 timing (that is ai_us on the board).
#include <stdio.h>
#include <time.h>
#include "../include/gh_infer.h"

#define MAX_ROWS 20000
static float X[MAX_ROWS][GH_N_IN];
static int Y[MAX_ROWS][GH_N_OUT];

int main(void) {
  int n = 0;
  while (n < MAX_ROWS && scanf("%f,%f,%f,%f,%d,%d,%d", &X[n][0], &X[n][1], &X[n][2], &X[n][3],
                               &Y[n][0], &Y[n][1], &Y[n][2]) == 7) n++;
  int tp[GH_N_OUT] = {0}, fp[GH_N_OUT] = {0}, fn[GH_N_OUT] = {0}, tn[GH_N_OUT] = {0};
  for (int i = 0; i < n; i++) {
    float s[GH_N_OUT];
    gh_infer_c(X[i], s);
    for (int k = 0; k < GH_N_OUT; k++) {
      int p = s[k] > 0.5f;
      if (p && Y[i][k]) tp[k]++; else if (p) fp[k]++; else if (Y[i][k]) fn[k]++; else tn[k]++;
    }
  }
  const int reps = 1000;
  volatile float sink = 0;
  struct timespec a, b;
  clock_gettime(CLOCK_MONOTONIC, &a);
  for (int r = 0; r < reps; r++)
    for (int i = 0; i < n; i++) { float s[GH_N_OUT]; gh_infer_c(X[i], s); sink += s[0]; }
  clock_gettime(CLOCK_MONOTONIC, &b);
  double ns = ((b.tv_sec - a.tv_sec) * 1e9 + (b.tv_nsec - a.tv_nsec)) / ((double)reps * n);
  const char *names[GH_N_OUT] = {"fan", "mist", "light"};
  printf("rows %d\n", n);
  for (int k = 0; k < GH_N_OUT; k++) {
    double acc = (double)(tp[k] + tn[k]) / n;
    double f1 = 2.0 * tp[k] / (2.0 * tp[k] + fp[k] + fn[k]);
    printf("%s acc %.3f f1 %.3f (tp %d fp %d fn %d tn %d)\n", names[k], acc, f1, tp[k], fp[k], fn[k], tn[k]);
  }
  printf("host ns/inference %.1f\n", ns);
  return 0;
}
