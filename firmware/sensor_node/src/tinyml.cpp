// F02 / T04: TinyML inference every sample period, then F03: decision to the relay node over ESP-NOW.
// Pattern from the Week 11 lecture: model in flash, 8 KB static arena, 4096 B task stack.
#include <Arduino.h>
#include "../../common/espnow_proto.h"
#include "app_state.h"
#include "config.h"
#include "decision.h"
#include "gh_infer.h"

#if USE_TFLM
#include <TensorFlowLite_ESP32.h>
#include "greenhouse_model.h"
#include "tensorflow/lite/micro/all_ops_resolver.h"
#include "tensorflow/lite/micro/micro_error_reporter.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/schema/schema_generated.h"

namespace {
tflite::ErrorReporter *error_reporter = nullptr;
const tflite::Model *model = nullptr;
tflite::MicroInterpreter *interpreter = nullptr;
TfLiteTensor *input = nullptr;
TfLiteTensor *output = nullptr;
constexpr int kTensorArenaSize = 8 * 1024;
alignas(16) uint8_t tensor_arena[kTensorArenaSize];
}  // namespace

static bool setupTinyML() {
  static tflite::MicroErrorReporter micro_error_reporter;
  error_reporter = &micro_error_reporter;
  model = tflite::GetModel(greenhouse_model_tflite);
  if (model->version() != TFLITE_SCHEMA_VERSION) {
    error_reporter->Report("Model schema %d, supported %d.", model->version(), TFLITE_SCHEMA_VERSION);
    return false;
  }
  static tflite::AllOpsResolver resolver;
  static tflite::MicroInterpreter static_interpreter(model, resolver, tensor_arena, kTensorArenaSize,
                                                     error_reporter);
  interpreter = &static_interpreter;
  if (interpreter->AllocateTensors() != kTfLiteOk) {
    error_reporter->Report("AllocateTensors() failed");
    return false;
  }
  input = interpreter->input(0);
  output = interpreter->output(0);
  Serial.printf("TFLM ready: model %u B, arena used %u B\n", greenhouse_model_tflite_len,
                (unsigned)interpreter->arena_used_bytes());
  return true;
}

static bool infer_tflm(const float raw[4], float out[3]) {
  float x[4];
  gh_normalise(raw, x);  // same pre-processing as ml/train.py
  for (int i = 0; i < 4; i++) input->data.f[i] = x[i];
  if (interpreter->Invoke() != kTfLiteOk) return false;
  for (int k = 0; k < 3; k++) out[k] = output->data.f[k];
  return true;
}
#endif

void tinyml_task(void *) {
#if USE_TFLM
  bool tflm_ok = setupTinyML();
#endif
  uint8_t want = 0;
  uint32_t n = 0;
  for (;;) {
    AppState s = state_copy();
    if (!isnan(s.temp) && !isnan(s.hum)) {
      float raw[4] = {s.temp, s.hum, s.light, s.soil}, score[3], ref[3];
      uint32_t t0 = micros();
#if USE_TFLM
      bool ok = tflm_ok && infer_tflm(raw, score);
      if (!ok) gh_infer_c(raw, score);
#else
      gh_infer_c(raw, score);
#endif
      uint32_t dt = micros() - t0;
      gh_infer_c(raw, ref);
      float diff = 0;
      for (int k = 0; k < 3; k++) diff = max(diff, fabsf(score[k] - ref[k]));

      bool alarm = s.temp > s.max_temp || s.soil < s.min_soil;
      want = gh_decide(score, want, alarm);

      state_lock();
      memcpy(g_state.score, score, sizeof score);
      g_state.want = want;
      g_state.ai_us = dt;
      g_state.ai_diff = diff;
      state_unlock();

      espnow_send_decision(s, want);
      if (++n % 10 == 0)
        Serial.printf("AI fan %.2f mist %.2f light %.2f -> want 0x%02x (%u us, stack free %u B)\n", score[0],
                      score[1], score[2], want, (unsigned)dt, (unsigned)uxTaskGetStackHighWaterMark(nullptr));
    }
    vTaskDelay(pdMS_TO_TICKS(s.interval_ms));
  }
}
