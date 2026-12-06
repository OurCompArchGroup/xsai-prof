# Vector add

This example adds two 65-element INT32 vectors using RVV. It demonstrates the
`program-v1` adapter. `main.c` owns input generation,
scalar correctness checks and measurement events; `kernel.c` contains the kernel.
`build.py` and the Makefile build the paired ELF and binary for each stage.

Configure the [local RTL platform](../../platforms/README.md) once. From a
checkout or unpacked source archive, use the directory containing `workload.json`.

```sh
xsai-prof doctor --workload workloads/vector-add
xsai-prof collect --workload workloads/vector-add --diagnostics trace -o run
xsai-prof open run/report.xsai-rep --no-browser -o vector-add.html
```

Run these commands from the repository or extracted source root. Collection
builds from a private source snapshot and supplies the guest SDK. Preparation and
one warmup call precede the measured two-call loop. See
[program workloads](../../docs/reference/workloads.md) for event and adapter details.
