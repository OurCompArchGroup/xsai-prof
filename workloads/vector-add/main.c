#include <stdio.h>
#include <klib.h>
#include "xsai_prof.h"
#include "probe_config.h"

static int32_t a[PROBE_N], b[PROBE_N], c[PROBE_N];
void vector_add(const int32_t *, const int32_t *, int32_t *, size_t);
int main(void) {
  xp_init();
  for(int i=0;i<PROBE_N;i++){a[i]=i*3-191;b[i]=(i*17)%113-56;}
  printf("[xsai-prof] {\"schema\":\"xsai-prof.events/v1\",\"kind\":\"implementation\",\"workload_id\":\"%s\",\"provider\":\"independent-rvv-add\",\"implementation\":\"rvv-e32m1\"}\n",PROBE_ID);
#if PROBE_TEST
  vector_add(a,b,c,PROBE_N);int ok=1;
  for(int i=0;i<PROBE_N;i++)if(c[i]!=(i*3-191)+((i*17)%113-56))ok=0;
  return xp_check(PROBE_ID,ok);
#else
  for(int r=0;r<PROBE_WARMUP;r++)vector_add(a,b,c,PROBE_N);
  xp_window w=xp_begin();
  for(int r=0;r<PROBE_CALLS;r++)vector_add(a,b,c,PROBE_N);
  xp_end(w,PROBE_ID,PROBE_CALLS,PROBE_WARMUP);return 0;
#endif
}
