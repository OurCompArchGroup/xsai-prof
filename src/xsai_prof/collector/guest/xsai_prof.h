#ifndef XSAI_PROF_PROGRAM_H
#define XSAI_PROF_PROGRAM_H
/* Guest protocol v1: explicit, single-core bare-metal measurement windows.
 * No kernel/library data types are used. This header is supplied by the build
 * adapter; programs own input generation, numerical checks and completion. */
#include <stdint.h>
#include <stdio.h>
#include "xsai_prof_events.h"

#ifndef XSAI_PROF_TRACE
#define XSAI_PROF_TRACE 0
#endif
#ifndef XSAI_PROF_HPM
#define XSAI_PROF_HPM 0
#endif

static inline unsigned long xp_cycles(void) {
  unsigned long v; __asm__ volatile("rdcycle %0" : "=r"(v) :: "memory"); return v;
}
static inline unsigned long xp_instret(void) {
  unsigned long v; __asm__ volatile("rdinstret %0" : "=r"(v) :: "memory"); return v;
}
static inline void xp_fence(void) { __asm__ volatile("fence rw, rw" ::: "memory"); }
static inline void xp_init(void) {
#if XSAI_PROF_TRACE && defined(XSAI_PROF_WAVE_SELECTORS)
  XSAI_PROF_HPM_CONFIGURE;
#endif
  const unsigned long mask = 0x2002200UL;
  __asm__ volatile("csrs mstatus, %0\n\tcsrwi vcsr, 0" :: "r"(mask) : "memory");
}

#if XSAI_PROF_TRACE
#define XP_BEGIN() __asm__ volatile(".insn i 0x13, 0, x0, x0, 1441" ::: "memory")
#define XP_END() __asm__ volatile(".insn i 0x13, 0, x0, x0, 1442" ::: "memory")
#else
#define XP_BEGIN() ((void)0)
#define XP_END() ((void)0)
#endif

typedef struct {
  unsigned long cycle, instret, inhibit;
  unsigned long hpm[XSAI_PROF_HPM_COUNT + 1];
} xp_window;

static inline xp_window xp_begin(void) {
  xp_window w = {0};
  xp_fence();
#if XSAI_PROF_HPM
  const unsigned long mask = ((1UL << 29) - 1) << 3;
  __asm__ volatile("csrr %0, 0x320" : "=r"(w.inhibit));
  unsigned long stopped = w.inhibit | mask;
  __asm__ volatile("csrw 0x320, %0" :: "r"(stopped) : "memory");
  XSAI_PROF_HPM_CONFIGURE;
  XSAI_PROF_HPM_READ(w.hpm);
  unsigned long active = w.inhibit & ~mask;
  __asm__ volatile("csrw 0x320, %0" :: "r"(active) : "memory");
#endif
  w.cycle = xp_cycles(); w.instret = xp_instret();
  XP_BEGIN();
  return w;
}

static inline void xp_end(xp_window w, const char *id, unsigned long calls, unsigned long warmup) {
  xp_fence();
  XP_END();
  unsigned long cycle = xp_cycles() - w.cycle;
  unsigned long instret = xp_instret() - w.instret;
#if XSAI_PROF_HPM
  const unsigned long mask = ((1UL << 29) - 1) << 3;
  unsigned long stopped = w.inhibit | mask;
  __asm__ volatile("csrw 0x320, %0" :: "r"(stopped) : "memory");
  unsigned long end[XSAI_PROF_HPM_COUNT + 1] = {0};
  XSAI_PROF_HPM_READ(end);
  unsigned long *begin = w.hpm;
  XSAI_PROF_HPM_PRINT;
  __asm__ volatile("csrw 0x320, %0" :: "r"(w.inhibit) : "memory");
#endif
  printf("[xsai-prof] {\"schema\":\"xsai-prof.events/v1\",\"kind\":\"measurement\",\"workload_id\":\"%s\",\"calls\":%lu,\"warmup\":%lu,\"cycles\":%lu,\"instret\":%lu}\n", id, calls, warmup, cycle, instret);
}

static inline int xp_check(const char *id, int ok) {
  printf("[xsai-prof] {\"schema\":\"xsai-prof.events/v1\",\"kind\":\"correctness\",\"workload_id\":\"%s\",\"passed\":%d,\"failed\":%d}\n", id, !!ok, !ok);
  return ok ? 0 : 1;
}
#endif
