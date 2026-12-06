#include <riscv_vector.h>
#include <stdint.h>

void vector_add(const int32_t *a, const int32_t *b, int32_t *c, size_t n) {
  for (size_t i=0;i<n;) {
    size_t vl=__riscv_vsetvl_e32m1(n-i);
    vint32m1_t x=__riscv_vle32_v_i32m1(a+i,vl);
    vint32m1_t y=__riscv_vle32_v_i32m1(b+i,vl);
    __riscv_vse32_v_i32m1(c+i,__riscv_vadd_vv_i32m1(x,y,vl),vl);i+=vl;
  }
}
