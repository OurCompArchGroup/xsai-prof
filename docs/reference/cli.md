# Profiling CLI reference

XSAI-Prof combines basic performance, hardware counters and trace analysis in a
single command-line workflow. Runtime code is in `src/xsai_prof`; installed users
invoke `xsai-prof`. See [quickstart](../quickstart.md) for installation.

## System and operator profiling

```sh
xsai-prof sys view examples/vector-add/vector-add.xsai-rep --format json
xsai-prof sys view examples/vector-add-relu/vector-add-relu.xsai-rep -o calls.html
xsai-prof op view examples/gemm/gemm.xsai-rep -o gemm.html
xsai-prof op vector-add --implementation rvv --backend rtl -o operator-run
xsai-prof sys gemm --backend rtl --implementation ame -o program-run --dry-run
xsai-prof sys /path/to/workload --trace-policy committed -o program-run
```

Both commands accept a bundled name, a workload descriptor or its directory.
Use `--platform FILE` to override the initialized platform. The only supported
collection backend is `rtl`. The implementation selects a make harness variant.
For a fixed program it must match `workload.implementation` in its descriptor.
The guest reports the actual implementation during correctness and measurement.
Legacy `collect --backend` retains its implementation selector.

`op` defaults to performance measurements. `sys` defaults to performance and a
trace over the program's full outer region of interest. One program execution
must contain all calls of interest. Explicit sets select their usual stages.
Basic and counters reports without trace data have no guest call timeline.
Both commands support `--dry-run`, `--format json` (default) and `--format text`.
A blocked plan returns 1 and prints its checks. Invalid arguments return 2.

`sys view` reads a native report offline. Use `--format json` for
`xsai-prof.system/v1` or `-o` for an additional HTML or ZIP export.
A new `sys` collection opens through `report-system.html` and links to
`report-operator.html`. The offline export above creates `calls.html` and
`calls-operator.html`. Keep the pair together. System starts on Timeline.
Statistics groups calls by function within a lane. Call Tree shows nesting,
Events filters recorded calls and ranges, and Session identifies the run and clocks.
Open Operator Summary shows the workload measurement. Follow Context or Timeline
on a call to inspect that invocation in Operator. Reloading either linked view
preserves the selection. Open System returns to the originating Timeline,
Call Tree or Events view with the same call highlighted.
Use `op view` for a standalone Operator HTML without launching a browser.
A return at cycle R closes the call at R + 1. Stage and sample ends are
already exclusive. The span runs from the first closed call's entry to the
last exclusive end. The union counts nested or overlapping cycles once.
Open calls contribute to counts only. These times describe the trace window.
Summary retains the separate performance run's measurements. A Python launch
stack identifies a call site and has no measured duration.

## Discover and select

```sh
xsai-prof --query-metrics
xsai-prof --list-sections
xsai-prof --list-sets
xsai-prof collect --config workload.json --metrics cycles_per_call --dry-run -o preview
```

Metrics describe units, scope and required collection modes. A dry run checks
prerequisites and describes stages. Configure hardware, runtime and workload
through [program adapters](workloads.md).

## Collect and inspect

```sh
xsai-prof collect --config workload.json -o run
xsai-prof status run
xsai-prof view run --page details --format json
xsai-prof view run --page source --top 30
xsai-prof analyze run/report -o analysis
xsai-prof open analysis
```

A collection stores `collection.json`, source snapshots, per-stage attempts,
logs, ELF files and optional databases under `runs/`, then a verified `report/`.
Failed attempts remain available. Resume the same inputs with `--resume`; choose
a new output for changed inputs. All output directories should be new.

## Native SQLite reports

A successful collection writes `run/report.xsai-rep`. Keep the collection
directory for resuming stages and the native file for offline use. To pack an
older collection, pass its directory or verified profile to `export`.

```sh
xsai-prof export run/report -o workload.xsai-rep
xsai-prof view workload.xsai-rep --page sampling --format csv -o samples.csv
xsai-prof view workload.xsai-rep --page comparison --baseline earlier.xsai-rep
xsai-prof query metrics --report workload.xsai-rep
xsai-prof open workload.xsai-rep --no-browser -o workload.html
xsai-prof open workload.xsai-rep --no-browser -o download.zip
```

With no output argument, `open workload.xsai-rep` writes a sibling
`workload.html` and opens it in a browser. An explicit ZIP output contains
two linked offline pages, `download.html` and `download-system.html` for the
example above. Extract both to the same directory. Exporting HTML
and viewing metrics from a native report require only the installed profiler.

SQLite retains the captured trace tables under their original names, including
PerfCCT and CUTE events where collected. `prof_run` maps each independent run
to its mode. `prof_perf` and `prof_hpm` refer to those run IDs. HPM totals above the SQLite signed integer range use exact
hexadecimal text. For example:

```sql
SELECT run_id, op, cycles_per_call FROM prof_perf;
SELECT run_id, counter, selector, total, events_per_call FROM prof_hpm;
```

`prof_artifact` indexes the run manifests, recorded logs, binaries and source
snapshots. Trace database contents live in SQLite tables. Other artifacts
use deduplicated, ordered zlib chunks in `prof_chunk`. Derived sections are
computed during packing and checked when read. The container has SQLite
application ID `0x58534149` and user version `1`. Missing capture modes remain
unavailable. Failed attempts and collection recovery state stay in the run
directory.

### Trace retention

```sh
xsai-prof collect --workload vector-add --diagnostics trace --trace-policy committed -o run
xsai-prof export run/report --trace-policy full -o all.xsai-rep
xsai-prof export run/report --trace-policy committed -o retired.xsai-rep
```

Use a policy only with a trace. The same option is available as `trace_policy`
in a combined collection configuration. Current RTL adapters produce full
lifecycle data within their capture scope. `full` (default) preserves the
recorded tables. `committed` filters a verified private copy during REP export.
It retains every UopIdx and original ID for any SN with at least one
`AtCommit > 0` row, plus associated load records. Equal PCs stay distinct.
Unretired and truncated instructions without observed retirement disappear.
Use the original DB or full REP to study speculation and window boundaries.
This option saves report space and leaves simulator work unchanged.

The `trace_retention` document in `prof_document` identifies the policy and
original DB hash. For committed exports it records source counts and derived
row counts and hashes. Each table hash covers ID-ordered rows encoded as
compact ASCII JSON arrays, one per line including a trailing newline.
`prof_artifact.sha256` remains the raw DB digest. The storage column identifies
derived tables. HPM, CUTE and precomputed analyses retain the original evidence.

## Compare and export

```sh
xsai-prof compare baseline/report candidate/report -o comparison
xsai-prof analyze candidate/report --baseline baseline/report -o analysis
xsai-prof view run --format csv -o metrics.csv
```

Comparison checks workload/hardware/build identities and uses independent perf
samples. Saved reports expose JSON, metrics/sections, checksums and HTML. Use
`export run/report -o evidence.zip` and `import evidence.zip -o restored`
for byte-preserving evidence archival and report rebuilding. To share just the
browser view, run `export workload.xsai-rep -o download.zip`.

## Offline workbench

Open the exported HTML in a browser. Summary shows duration and measured compute
and memory throughput for the selected result. Duration uses cycles per call (the median
across performance runs). Compute and memory throughput each show the highest measured
pipeline rate in that group, relative to the rate measured for that pipeline in its calibration benchmark.
Findings links a short diagnosis to its trace evidence. Serial compute and writeback
requires repeated, dependent CUTE compute/store pairs with no overlap in the native capture.
The RVV rule checks the retired vector instruction sequence in each completed call and
suggests comparing LMUL settings on the same input. Throughput percentages stay in Results.
Speed Of Light in Details shows compute and memory throughput alongside the measurement window. Click a percentage to inspect its contributing pipelines, calculation and chart. Use the section menu to
jump to memory, instruction statistics or PM Sampling. When the capture contains CUTE instructions,
Details also shows **CUTE Instruction Dependencies** below the workload sections.
Select an instruction in the graph to see its registers, phase cycles and related instructions.

Source pairs archived source lines with recorded PCs. Select a file or function,
navigate by address or metric, or follow a register producer or consumer.
Context shows CPU Call Stack, Execution Context, Function Calls and recorded XSAI Ranges. Choose **View in Timeline** for the selected call.
Selecting a call updates the stack, its enclosing stage, and the timeline interval.
Stack frames link to Source. The orange interval on the CPU activity chart locates the
selection within the capture. **Show full capture** clears the interval selection.
CUTE tasks recorded on an independent clock keep their own axis.

In **Timeline → Execution**, the CUTE track marks the longest gap between recorded task intervals in orange.
**Zoom to gap** keeps both adjacent tasks in view. Expand **Hardware events** to
inspect recorded CUTE tasks and memory events on their respective clocks.
Click **All events** to browse types and tracks with counts. Search by a friendly
label or a raw track such as `CUTELoadEvent/2`. Use arrow keys and Enter to
select a match. **Clear** restores all events in the current range. This
selector leaves Overview and PM tracks unchanged.
Session lists launch settings, machine, processes and device attributes from
the capture. Raw supports text and regular-expression filters, transposed tables,
and inspection of individual values. Export saves the filtered metrics as CSV
or the complete analysis as JSON.

Use a section's comment button or **Comment on instruction** in Source to attach
a note. In Comments, **Open location** returns to the section or instruction.
**Save annotated report** downloads a standalone HTML copy containing those notes.
In Compare, select a local analysis HTML or JSON with a compatible performance
identity. The report compares cycles per call and overlays throughput for
pipelines with matching throughput benchmarks. For paired diagnostic
deltas use `analyze --baseline REPORT`.
Use `--title` for a display title. Session retains the original capture label.

## Metric selection and filters

The three top-level discovery flags are aliases for query metrics/sections/sets.
Use `--section` or `--sections`, `--set`, and space/comma separated `--metrics`
to request supported measurements. Explicit metrics extend a selected section
or set. Shared modes execute once, not once per requested metric. HPM requests
use the configured native HPM profile/custom event selection, not arbitrary
GPU-style counter names. Native stages may record additional metrics.

Selectors can accompany --config. They replace its previous selection and
diagnostics; environment, operator, shape, backend, perf repeats and build
settings remain fixed. Trace-only ranges/capture/CUTE settings are removed
when this explicit override does not select trace; memory capture is removed
when it does not select memory. Requesting a different capture policy may
change source annotation identity; compare checks still apply.

Dry-run reads configuration and prerequisite identities. It does not create
the output bundle, take collection locks, freeze sources, compile, or run an
emulator. Exit 0 means the preview's checks passed, not measured correctness
or performance; exit 1 means a requirement is blocked. Unknown metrics are
rejected; unreviewed memory capabilities are explained rather than inferred.
Wall-time estimate stays null. Fresh stage counts include one correctness
and one measurement emulator invocation per stage; harness repetitions are
different. Resume can reuse successful stages only after full revalidation.

## Scripted output

`view` and `report REPORT` read existing verified report/collection evidence;
they never recollect. `report --spec ... -o NEW_DIRECTORY` retains the previous
report-building behavior. View -o writes a new file, while collection/analysis
-o creates a new directory. No outputs overwrite saved reports or raw runs.
Filters omit unrelated global rows instead of assigning them to a function.
`--top` is an explicit display limit. JSON records matched/shown row counts;
text announces truncation. CSV keeps unavailable numeric cells empty with an
explicit status/reason column. Comparison cycles use medians of independent
perf samples; speedup has its own dimensionless column. Missing data is not 0.

See [collection modes](collection.md) and [hardware analysis](hardware.md) for metric semantics.

For a standalone CUTE event database, use `xsai-prof cute chiseldb.db`. See
[hardware analysis](hardware.md#inspect-a-cute-event-database) for views and export formats.

## Python launch context

Record a launch immediately before dispatch in your Python runtime. The guest
symbol and its one-based occurrence select a call in the captured trace.
Count calls within the recorded window, including repeated calls to that symbol.
The Python stack records function names, file basenames and line numbers.

```python
from xsai_prof.context import launch, save_context, xsai_range

launches = []
with xsai_range("Layer 12"), xsai_range("Self Attention"):
    launches.append(launch("QKV Projection", "cute_gemm", 1))
    # Dispatch the corresponding operation here.

# Once this run produces its report:
save_context("model.xsai-rep", launches, "launches.json")
```

```sh
xsai-prof open model.xsai-rep --context launches.json -o model.html
```

Open Context and select the call to inspect its Python Call Stack and nested
XSAI Range. Python ranges describe the active scopes at dispatch. Timed guest
ranges come from RTL stage markers. Keep the JSON beside the matching native
report for future exports. HTML includes the attached context.
