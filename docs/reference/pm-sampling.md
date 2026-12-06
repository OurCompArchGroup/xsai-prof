# PM Sampling

Open **Details → PM Sampling**. Choose a source and metric. Add a second metric to see the same intervals on a shared vertical scale for matching units or separate scales for different units. Move the pointer over a chart or focus the slider and press an arrow key. The cursor shows the starting cycle and the rate. Open **Sample details** for the clock, period, exact interval and event counts. Export samples writes one CSV row per metric and interval in the selected source. Machine clients can read the same data under `timeline.sampling` in `analysis.json`.

The GEMM and vector-add examples show CPU and RVV retirements in 32-cycle windows, calculated from individual retirement timestamps. GEMM also records CUTE tasks on their local clock in Instruction Dependencies.

The hardware rolling sampler is experimental in 0.9.0a1. It records ROB retirements and issue/HPM events every 1,000 cycles. Validation against retirement timestamps from the same GEMM execution is pending.

## Measurement sources

| Source | Time boundary | Numerator |
| --- | --- | --- |
| Timestamped trace | Selected CPU interval, including a shorter final bin | Distinct committed SN/PC pairs, vector instructions identified by disassembly, CUTE stage residence where aligned, available interface events |
| Retirement comparison | Complete 1,000-cycle windows inside the invocation, with the registered ROB input latency applied | Hardware retirement count alongside independent lifetime records from the same execution |
| Invocation activity | Complete issue-sampler windows inside the selected invocation | CPU/RVV retirements, CUTE interval union per stage, sampled issue and stall predicates, observed CUTE TileLink traffic |
| RTL rolling counters | Fixed 1,000-cycle windows since sampler reset | Retired instructions, per-FU entries, active issue cycles, issue handshakes and five datapath HPM predicates |
| Retirement-triggered IPC | Cycle stamps from the ROB CPI writer | Actual retired instructions after accounting for carried trigger overshoot |
| Dispatch slots | Time between consecutive instruction-triggered writes | Dispatch slot count for each recorded stall reason |
| TileLink A | Local logger clock from the first through the last observed transfer at each CUTE port | Accepted Get requests and enabled Put bytes |

A sample covers `[begin, end)`. Its rate is `counts[i] / (end[i] - begin[i])`. Each group carries its clock, boundaries, units and trigger or nominal period. Sampling uses all selected evidence before applying the instruction display limit. Trace bins expand for long captures to keep the embedded trace series within 4,096 windows. Hardware counter windows retain their captured resolution. Missing fixed windows leave gaps.

CUTE residence counts the union of recorded task intervals within a stage. Different stages can overlap. The execution-stall predicate measures cycles issuing fewer than four micro-ops on the sampled target. L2 and L3 miss stall predicates refine the L1 predicate. Store and load stalls use delayed issue signals and outstanding queue state. Each predicate retains its own count. A mask-enabled byte counts an enabled request lane. AME payload return counts require the return-interface observer. DRAM bandwidth needs measurements at the memory controller.

## Collection

Run `xsai-prof query metrics` for discovery. Select `--metrics sampled_retirements` for trace-derived IPC or `--metrics rolling_retirements` for fixed-cycle hardware IPC. Use `collect --dry-run` with the target receipt to check acquisition requirements. A rolling-enabled target provides `WITH_ROLLINGDB=1` alongside ChiselDB. Periodic hardware events and instruction-triggered counters are collected in the trace run. Programmable HPM accumulators use a separate HPM run. Performance comparisons use independent correctness-gated perf runs.

On the reviewed x86-64 single-core sampling build, the receipt generator checks generated DPI signatures and counts issue inputs in the generated DataPath. During trace collection GDB observes the CPU tick at selected writer entries. The analyzer reconciles callback ordering and counts with SQLite before translating cycles. The sum of issue handshakes divided by available port-cycles gives the fraction of the physical issue ports used in the selected windows. A sustained throughput reference would require a separate matching saturation measurement.

For captures from other targets the analyzer uses their recorded clocks and available tables. Historical CPU/AME memory-observer runs provide additional request, store-buffer and read-return data. Each example identifies its capture boundary.
