# CUTE matrix multiplication

This standalone program multiplies signed INT8 matrices of shape 64 × 32
and 32 × 4. It pads the inputs into a 128 × 64 × 128 hardware tile, executes
CUTE load, multiply and store instructions and checks each logical INT32 output
against a scalar dot product. The measurement window includes two kernel calls
after one warmup. Input generation and checking happen outside that window.

```sh
xsai-prof collect --workload gemm --diagnostics trace -o gemm-run
xsai-prof open gemm-run/report.xsai-rep
```
