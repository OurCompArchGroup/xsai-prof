#include <stdio.h>
#include <klib.h>
#include "xsai_prof.h"
#include "probe_config.h"

static int32_t a[PROBE_N], b[PROBE_N], c[PROBE_N];
void vector_add(const int32_t *, const int32_t *, int32_t *, size_t);

__attribute__((noinline)) void relu(int32_t *x, size_t n) {
  for (size_t i = 0; i < n; i++) {
    if (x[i] < 0) x[i] = 0;
  }
}

__attribute__((noinline)) void pipeline(void) {
  vector_add(a, b, c, PROBE_N);
  relu(c, PROBE_N);
  // Keep the return from relu visible in the guest call trace.
  asm volatile("" ::: "memory");
}

int main(void) {
  xp_init();
  for (int i = 0; i < PROBE_N; i++) {
    a[i] = i * 3 - 191;
    b[i] = (i * 17) % 113 - 56;
  }
  printf("[xsai-prof] {\"schema\":\"xsai-prof.events/v1\",\"kind\":\"implementation\","
         "\"workload_id\":\"%s\",\"provider\":\"mixed\",\"implementation\":\"rvv-relu\"}\n", PROBE_ID);
#if PROBE_TEST
  pipeline();
  int ok = 1;
  for (int i = 0; i < PROBE_N; i++) {
    int v = (i * 3 - 191) + ((i * 17) % 113 - 56);
    if (c[i] != (v > 0 ? v : 0)) ok = 0;
  }
  return xp_check(PROBE_ID, ok);
#else
  for (int r = 0; r < PROBE_WARMUP; r++) pipeline();
  xp_window w = xp_begin();
  for (int r = 0; r < PROBE_CALLS; r++) pipeline();
  xp_end(w, PROBE_ID, PROBE_CALLS, PROBE_WARMUP);
  return 0;
#endif
}
