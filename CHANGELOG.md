# Changelog

## 0.9.0a1 (unreleased)

### Collection and reports

- Add `op` and `sys` acquisition commands, offline `op view` and `sys view`, and separate Operator and System HTML pages. Extract both pages from each ZIP to follow links between them.
- Add a measured vector-add-relu workload with two nested call sequences, per-function statistics and links to Operator Context and Timeline.
- Support full and committed REP retention with provenance. All three measured examples now use committed exports.
- Filter Hardware events by recorded type and track with counts and keyboard search. PM Sampling and Timeline share window rates.

- Save a capture as a single SQLite report (`.xsai-rep`). Query it on the command line, compare runs, or export a standalone HTML page or ZIP for offline viewing.
- Run the bundled INT8 GEMM and RVV vector addition by name. Both ship with kernel sources and a scalar correctness check. Each example includes a measured report and its HTML export.
- Configure the server once with `xsai-prof init --rtl`. The collector reads the saved platform and accepts a workload directory or descriptor. Existing combined configurations still work with `--config`.

### Analysis

- Show simulated duration, clock, platform and process for each result. Summary and Details report calibrated CUTE and RVV compute and memory throughput.

- Zoom and pan across CPU, RVV, CUTE and memory activity in the timeline. Individual event tracks display the visible cycle range in their recorded clock domain.
- Browse Compute, Memory, Pipeline and Cache presets in PM Sampling. Search 462 HPM events by label, RTL name or ID in Custom, and add selected tracks to the execution timeline.

- Inspect CUTE task overlap, register dependencies and operand read, compute and writeback events in the HTML timeline. Use `xsai-prof cute` to inspect a standalone ChiselDB capture.
- View function and instruction hotspots for the full capture, an invocation or a stage. Inspect source and assembly side by side.
- Navigate from guest calls to their call sites and timeline intervals. Inspect register producers and consumers in complete retirement traces.
- Annotate a section or instruction and reopen its location from a saved HTML report. Inspect transposed metric tables, individual samples and matched throughput baselines.
- Compare issue, retirement and interface activity in aligned sampling windows and export the values as CSV.
- Read ROB and issue/HPM counters at 1,000-cycle intervals.

### Compatibility

- Internal Python modules now live under `xsai_prof.common`, `xsai_prof.collector`, `xsai_prof.storage`, `xsai_prof.analysis`, `xsai_prof.cli` and `xsai_prof.ui`. Scripts importing those modules directly may need updated imports.

## 0.8.1b1

- Packaged the collector, analyzer, CLI and offline viewer together and added installation checks to CI.

## 0.8.0b1 (2026-10-29)

- Added CLI discovery for metrics and sections, collection plans with `--dry-run`, and a common `-o` option for output paths.
- Added report filtering and text, JSON and CSV export. Offline memory views retain asynchronous events when an instruction display limit applies.

## 0.7.0b1 (2026-10-28)

- Added AME read-return payload, service latency and outstanding-request metrics for supported captures. Older captures report these metrics as unavailable.
- Added platform initialization and coverage checks with `xsai-prof doctor`. Portable imports retain the separate performance and diagnostic measurements.

## 0.6.0

- Added CPU and RVV memory request tracing, byte masks, L1 status, PMA stores and store-buffer completions.

## 0.5.0

- Added instruction lifetime capture scopes and AME read-request and write observations at the CUTE interface.
