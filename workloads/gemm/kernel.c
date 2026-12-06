#include <stdint.h>

/* One physical CUTE tile. B is packed by column so both load strides are K. */
__attribute__((noinline))
void cute_gemm(const int8_t *a, const int8_t *b, int32_t *c) {
    const long rows = 128, depth = 64, columns = 128;
    const long i8 = 2, i32 = 4, token = 1;
    __asm__ volatile(
        ".insn r 0x2b, 4, 64, x0, x0, x0\n\t"   /* Reset completion token. */
        ".insn r 0x2b, 0, 33, x0, %[i8], x0\n\t"
        ".insn r 0x2b, 0, 33, x1, %[i8], x0\n\t"
        ".insn r 0x2b, 0, 33, x4, %[i32], x0\n\t"
        ".insn r 0x2b, 0, 17, x0, %[m], x0\n\t"
        ".insn r 0x2b, 0, 9, x0, %[k], x0\n\t"
        ".insn r 0x2b, 0, 25, x0, %[n], x0\n\t"
        ".insn r 0x2b, 3, 0, x4, x0, x0\n\t"    /* Zero acc0. */
        "fence rw,rw\n\t"
        ".insn r 0x2b, 1, 0, x0, %[a], %[k]\n\t"
        ".insn r 0x2b, 1, 8, x1, %[b], %[k]\n\t"
        ".insn r 0x2b, 2, 0, x4, x0, x1\n\t"   /* acc0 += tr0 * tr1. */
        ".insn r 0x2b, 1, 17, x4, %[c], %[stride]\n\t"
        ".insn r 0x2b, 4, 72, x0, x0, x0\n\t"
        ".insn r 0x2b, 4, 80, x0, %[token], x0\n\t"
        "fence rw,rw"
        :: [m]"r"(rows), [k]"r"(depth), [n]"r"(columns), [a]"r"(a),
           [b]"r"(b), [c]"r"(c), [stride]"r"(columns * sizeof(*c)),
           [i8]"r"(i8), [i32]"r"(i32), [token]"r"(token) : "memory");
}
