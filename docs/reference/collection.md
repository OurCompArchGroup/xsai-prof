# Collection modes and data flow

XSAI-Prof separates measurement and diagnostic execution stages:

| Mode | Output | Purpose |
| --- | --- | --- |
| perf | Execution log and parsed cycles/instret JSON | Independent performance per measured call |
| HPM | Counter log, selector definitions and parsed JSON | Aggregate hardware event counts |
| trace | ChiselDB, matching ELF, logs and source mapping | CPU/CUTE events and instruction-level inspection |

Cycles and instruction totals can appear in both perf and HPM. Their measurement
windows and instrumentation differ, so each retains its own identity. HPM
selectors and counter-read instructions add diagnostic overhead; trace captures
have separate configuration and storage costs. Metric selection shares native
stages where possible. Select only needed metrics to avoid unnecessary captures.

The pipeline is: configure target and workload, freeze source, build and check
correctness, collect the selected modes, parse logs/databases, then build a report.
Collection also writes a portable SQLite report.

## RTL configuration

`emulator` selects the executable. `rtl_config` identifies
its build/configuration and supported observations. `AM_HOME` and
`LLVM_HOME` select external tooling. Hardware-counter encodings and event schemas
are target-specific. Run `doctor --config workload.json` before collection.
Reviewed memory/clock interpretation checks the recorded observer identity.

Use [program workloads](workloads.md) for adapter contracts and
[supported targets](platforms.md) for observation coverage.
