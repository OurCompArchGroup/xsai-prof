# Vector add and ReLU

The guest adds two 65-element INT32 vectors using RVV and applies ReLU to the
result in place. A separate correctness run checks every element against a
scalar reference. One warmup precedes two timed calls to `pipeline`.

Run from the checkout with a configured RTL platform.

```sh
xsai-prof sys workloads/vector-add-relu --backend rtl --trace-policy committed -o pipeline-run
xsai-prof sys view pipeline-run/report.xsai-rep --format json
```

In System, expand each pipeline call to inspect vector_add and relu. The
performance measurement covers the whole pipeline. Child intervals come
from the diagnostic trace and may overlap at return boundaries.

Waveform sampling requires a compatible platform, selectors and a capture
window covering the guest ROI. See the [sampling guide](../../docs/reference/pm-sampling.md).
