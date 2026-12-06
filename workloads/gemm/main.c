#include <klib.h>
#include "xsai_prof.h"
#include "probe_config.h"

static int8_t a[128][64] __attribute__((aligned(64)));
static int8_t b[128][64] __attribute__((aligned(64)));
static int32_t c[128][128] __attribute__((aligned(64)));
void cute_gemm(const int8_t *, const int8_t *, int32_t *);

int main(void) {
    xp_init();
    for (int m = 0; m < PROBE_M; ++m)
        for (int k = 0; k < PROBE_K; ++k)
            a[m][k] = (m + 3*k) % 17 - 8;
    for (int n = 0; n < PROBE_N; ++n)
        for (int k = 0; k < PROBE_K; ++k)
            b[n][k] = (2*n + k) % 13 - 6;
    printf("[xsai-prof] {\"schema\":\"xsai-prof.events/v1\",\"kind\":\"implementation\",\"workload_id\":\"%s\",\"provider\":\"xsai-prof\",\"implementation\":\"cute-i8-i32\"}\n", PROBE_ID);
#if PROBE_TEST
    cute_gemm(a[0], b[0], c[0]);
    for (int m = 0; m < PROBE_M; ++m) {
        for (int n = 0; n < PROBE_N; ++n) {
            int32_t sum = 0;
            for (int k = 0; k < PROBE_K; ++k)
                sum += (int32_t)a[m][k] * b[n][k];
            if (sum != c[m][n])
                return xp_check(PROBE_ID, 0);
        }
    }
    return xp_check(PROBE_ID, 1);
#else
    for (int i = 0; i < PROBE_WARMUP; ++i)
        cute_gemm(a[0], b[0], c[0]);
    xp_window w = xp_begin();
    for (int i = 0; i < PROBE_CALLS; ++i)
        cute_gemm(a[0], b[0], c[0]);
    xp_end(w, PROBE_ID, PROBE_CALLS, PROBE_WARMUP);
    return 0;
#endif
}
