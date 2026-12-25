# Program workloads

Each workload supplies its sources, build command, input shapes and measurement window. Both bundled examples use the `program-v1` interface.

## Minimum configuration

A workload describes the program to build and what to measure. A platform
describes where to run it. In a checkout or extracted source archive, start
with `workloads/vector-add/workload.json` and `platforms/xsai-single-core-rtl.json`.
For daily use, save a platform in the per-user config directory and pass just
`--workload /path/to/program`. A directory selects its `workload.json`; a file
selects that descriptor directly. Edit the local tool paths in the platform. Relative paths are
resolved from the JSON file that declares them. Image, ELF and harness paths in
`program` refer to the program's source snapshot.

```sh
xsai-prof doctor --workload workloads/vector-add/workload.json --platform platforms/xsai-single-core-rtl.json
xsai-prof collect --workload workloads/vector-add/workload.json --platform platforms/xsai-single-core-rtl.json --diagnostics trace --perf-repeats 2 -o run
```

Select `gemm`, `vector-add` or `vector-add-relu` by name after installation.
The last example uses `rvv-relu`. Each measured pipeline call adds two
65-element vectors and applies ReLU in place. Use `sys` to capture nesting.

A workload and platform pair defaults to two uninstrumented perf runs. Use `--diagnostics`,
`--metrics`, `--section` or `--set` to select additional measurements, and
`--stage-timeout` to limit each stage. `--dry-run` previews the same plan.
Existing combined JSON files use `--config` and retain their collection defaults.

Workload JSON for the independent RVV example:

```json
{
  "adapter": "program-v1",
  "source": "/absolute/path/to/program",
  "program": {
    "build": ["python3", "{source}/build.py", "{source}", "{mode}", "{instrument}"],
    "image": "build/program-{mode}-{instrument}.bin",
    "elf": "build/program-{mode}-{instrument}.elf",
    "trace_tables": ["lifetime"],
    "harness": ["main.c", "build.py", "Makefile"]
  },
  "workload": {
    "id": "independent-rvv-add-n65", "op": "add",
    "inputs": [
      {"shape": [65], "dtype": "i32", "layout": "row-major"},
      {"shape": [65], "dtype": "i32", "layout": "row-major"}
    ],
    "outputs": [{"shape": [65], "dtype": "i32", "layout": "row-major"}],
    "parameters": {},
    "correctness": {"reference": "scalar-integer", "input_generation": "rvv-add-v1", "rtol": 0, "atol": 0},
    "measurement": {"scope": "vector_add", "warmup": 1, "calls": 2}
  }
}
```

Run `xsai-prof init --rtl /path/to/build` to prepare the machine configuration.

The build hook receives argv without shell evaluation and runs in a private
frozen source tree. Modes are `test` or `perf`; diagnostic instrumentation is
`hpm` or `trace`. Both `none` and `perf` denote uninstrumented builds.
Generated object/config files belong in excluded `build/`, never frozen source
files. The SDK is copied into reserved `.xsai-prof/` with `workload.json` and
a generated HPM header. The original checkout is untouched.

`harness` declares stable driver files whose hashes must agree across candidates;
keep editable kernels in separate files. This declared boundary does not prove
that a new runner honors its metadata: review its reference, input generation
and window before relying on its results.

## Guest events and measurement

Each event is one line prefixed with `[xsai-prof] `, followed by JSON with
`schema="xsai-prof.events/v1"` and the configured `workload_id`:

- `kind=implementation`: nonempty `provider` and actual implementation fields.
- `kind=correctness` in test mode: `passed=1, failed=0` after checking output.
- `kind=measurement` in perf mode: positive integer `cycles, instret` deltas
  and exact configured `calls, warmup`.

Exactly one event of each required kind is accepted. Measured implementation
must match correctness implementation. Same-source perf/HPM/trace stages bind
workload, source, harness, compiler, runtime, actual implementation and RTL.
Candidate comparison can change kernel source and actual implementation, but
cannot silently change workload semantics or the harness.

The supplied `xsai_prof.h` supplies cycle/instret
reads, fences, outer ROI markers 1441/1442 in trace mode and HPM selectors.
Programs own correctness and actual-dispatch reporting. HPM needs explicit
`hpm_events` resolved against recorded RTL event coding. No FLOP/element metric
is fabricated when the program has no such definition.

The primary metric is RTL cycles per declared call. It includes loop, counter,
fence and runner overhead inside the window; preparation and warmup are excluded.
HPM has a slightly wider CSR read/control window and instrumentation: its cycles
are not the primary speedup denominator. NEMU supplies functional checks only.
Every RTL stage runs a fresh correctness gate. Program v1 supports full trace
with one outer measured ROI; nested/filtered legacy ranges are not exposed yet.

## CLI workflow

```sh
xsai-prof doctor --config workload.json
xsai-prof collect --config workload.json --dry-run -o run
xsai-prof collect --config workload.json -o run
xsai-prof status run
xsai-prof view run/report --page details --format json
xsai-prof view run/report --page source --top 30
xsai-prof diagnose run/report -o diagnosis
xsai-prof analyze run/report -o analysis
xsai-prof compare baseline/report candidate/report -o comparison
xsai-prof collect --config workload.json -o run --resume
```

For automation, use `view --format json` to read selected metrics. The
configured observer determines which hardware events are available.
