# PM Sampling

Open **Details → PM Sampling**. The report builds the following views from the captured events.

| View | Metrics |
| --- | --- |
| Compute | Time with at least one CUTE compute task in flight, or RVV instructions retired per cycle. Select the source when both are present. |
| Memory | Matrix read and write requests, load requests, store buffer and data cache transfers. |
| Pipeline | Instructions per cycle (IPC) and frontend and backend stalls. |
| Cache | L1D reads and read misses, L1D writes, L2 accesses and misses. Counts sum matching ports or slices within each window. |
| Custom | Search by display name, RTL name or event ID. Select a second metric to compare aligned samples. |

**Add to Timeline** places a track on its own clock in **Timeline**. Tracks share zoom and pan with the other rows on that axis. Remove a track from either page. **Show interval in Timeline** selects the current CPU window. **Export samples** saves the selected preset or custom source as CSV.

CUTE task coverage uses the union of issue-to-finish intervals on the CUTE clock over the full task capture. Pipeline IPC uses the fixed retirement counter when available. Custom also exposes CPU and RVV retirements from the instruction trace. The L1D write miss event is available in Custom because its RTL predicate counts ordinary stores.

The GEMM, vector-add and vector-add-relu examples each contain 462 HPM event series, two fixed counters and CPU/RVV retirement samples. HPM counters are sampled in 32-cycle windows; the final window retains its actual width. GEMM also contains CUTE task intervals on the CUTE clock.

The Hardware events selector uses individual task and memory records from
`timeline.events`. Search counters in Custom. A pinned metric is shared across
presets and Custom. Stall and AMU activity percentages use 100 times the
observed cycle count divided by the actual window width.

Each sample covers `[begin, end)`. Its rate is `count / (end - begin)`. The report retains the event group, ID, unit, clock, pass and capture boundary with each series. Counter curves show event counts per window; CPU and CUTE intervals retain their own event timestamps.

## Capture

For the reviewed single-hart DefaultMatrixConfig emulator, add `hpm_wave_range` to the platform or collection JSON as an inclusive pair of simulator dump cycles covering the trace ROI and 24 cycles after it. Enable trace diagnostics and select one event per HPM group in `hpm_events`. Include Frontend event 24 and backend event 43 as selector checks. The guest programs the selected events before warmup. The collector reads FST values on CPU rising edges and uses the ROB timer for cycle labels.

The collector checks retirement counts against LifeTimeCommitTrace, ROB and fixed counters, then checks HPM window sums against an independent waveform integral and programmed CSR deltas. The REP stores the HPM series and validation record for offline inspection.

The FST reader uses `fst2vcd` and the GTKWave FST library. Build the library from the Verilator checkout when needed:

```sh
cc -O2 -fPIC -shared "$FST_SRC/fstapi.c" "$FST_SRC/fastlz.c" "$FST_SRC/lz4.c" -lz -o libfst.so
export XSAI_PROF_FST_LIBRARY="$PWD/libfst.so"
```

Use the CLI to inspect one event window:

```sh
xsai-prof view REPORT --page sampling --event 'MemBlock/1' --cycle CPU_CYCLE --format csv
```

In **Timeline**, expand a group name to see individual signals. The group overlays rates on a common scale; its height represents the largest rate, not the sum. Hover over a plot to read counts and rates for the recorded interval. Click to pin the values. Each rate uses the actual window length, including the final partial window. CPU and unaligned CUTE tracks have separate rulers. Use **Context → View in Timeline** to focus on a recorded function call.

**Overview** groups instruction retirement and pipeline stalls above memory requests and cache activity. Stall percentages use the cycles in each sample. **Execution** shows function and instruction counts, while **Metrics** includes sampled CUTE compute activity. On the CUTE ruler, read the task lanes in load, compute, store order and use **Execution → Zoom to gap** to inspect idle intervals.

Timeline Overview keeps the same hardware rows across workloads. A zero baseline indicates measured inactivity. A dash indicates missing observations.
