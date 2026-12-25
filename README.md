# XSAI-Prof

[English](README.md) | [Simplified Chinese](README_zh.md)

Performance profiling and analysis toolkit for XSAI. Profile workloads on XSAI RTL, inspect CPU, RVV, CUTE, memory and HPM activity in an offline browser report, or export metrics as JSON or CSV. Development version **0.9.0a1** (alpha 1). [Changelog](CHANGELOG.md)

## Open a measured report

All three examples were captured on a single-core XSAI `DefaultMatrixConfig` build. [Platform coverage](docs/reference/platforms.md)

Choose the HTML ZIP to view a report in a browser. Extract both files into the same directory. Open `<name>.html` for **Operator** or
`<name>-system.html` for **System**. Each page links to the other. Choose the SQLite report to query the same capture with
`xsai-prof view` or generate a fresh browser export with `xsai-prof open`.

| Workload | Browser (HTML ZIP) | CLI (.xsai-rep) | Where to look |
| --- | --- | --- | --- |
| GEMM | [165.6 KB](examples/gemm/gemm.zip) | [3.9 MB](examples/gemm/gemm.xsai-rep) | Open Timeline → Matrix Read / Write Requests to compare matrix reads and writes. |
| Vector add (RVV) | [164.1 KB](examples/vector-add/vector-add.zip) | [2.5 MB](examples/vector-add/vector-add.xsai-rep) | Compare CPU Pipeline and Vector Unit (RVV) in Timeline. |
| Vector add + ReLU | [183.2 KB](examples/vector-add-relu/vector-add-relu.zip) | [2.5 MB](examples/vector-add-relu/vector-add-relu.xsai-rep) | Open System → Call Tree to inspect both pipeline calls and their vector_add and relu children. |

Summary shows the timed function, cycles and simulated time. On calibrated RTL it also shows compute and memory throughput as percentages of each pipeline’s throughput in a calibration benchmark.

## Inspect a program or an operator

From the checkout, start with a measured System report. This command requires no simulator.

```sh
bin/xsai-prof sys view examples/vector-add-relu/vector-add-relu.xsai-rep -o calls.html
```

By default, `sys` traces guest calls in the program’s measured region and `op` measures operator performance. Open `calls.html` for System and keep `calls-operator.html` beside it. In System, select a call and follow **Context** or **Timeline** into Operator. In Vector add + ReLU, Summary measures the full pipeline at 490 cycles per invocation. Child intervals come from the separate trace run.

In the vector add example, the two calls overlap by one cycle. **Union** counts that cycle once, giving 590 cycles. Selecting a call leaves the workload measurements in Summary unchanged.

**Details → PM Sampling** exports counters and adds tracks to Timeline. **Timeline → Hardware events** filters individual tasks and memory events by type or recorded track.

All three examples retain all micro-ops of retired instruction sequence numbers. The default collection policy keeps the full trace. [System and operator commands](docs/reference/cli.md#system-and-operator-profiling)

## Run your first workload

From the checkout on Linux with Python 3.10 or later:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

On a server with a prepared `xsai-env`, load it in your shell. For a fresh checkout, clone `https://github.com/OurCompArchGroup/xsai-env`, run `make init-force` in that checkout to initialize its submodules, and use `make llvm` if you need to build the target LLVM toolchain. The bundled workloads also require `make` and `riscv64-linux-gnu-gcc` on PATH.

```bash
source /path/to/xsai-env/env.sh
xsai-prof init --rtl "$NOOP_HOME"
```

`xsai-env` sets `$NOOP_HOME` to the RTL checkout. This command expects an executable `build/emu` in that checkout. If the emulator is elsewhere, pass its path to `--rtl`. Place the matching `rtl-config.json` beside the executable or one directory above it. On success, `init` saves the verified RTL and toolchain paths to your user configuration, normally `~/.config/xsai-prof/platform.json`, and prints the file location. Subsequent runs use it automatically.

For a separately stored receipt, add `--rtl-config /path/to/rtl-config.json` to init. A team can share one generated file with `--platform`. [Platform setup](platforms/README.md)

```sh
xsai-prof doctor --workload vector-add
xsai-prof op vector-add --backend rtl --implementation rvv --dry-run -o operator-run
xsai-prof sys gemm --backend rtl --trace-policy committed --dry-run -o system-run
xsai-prof collect --workload vector-add --diagnostics trace -o run
xsai-prof view run/report.xsai-rep --metrics cycles_per_call --format json
xsai-prof open run/report.xsai-rep --no-browser -o rvv-add.zip
```

Keep `run/report.xsai-rep` on the server for analysis. Download `rvv-add.zip`,
extract the HTML and open it locally. Use an output ending in `.html` for
an uncompressed page.

`collect` runs the configured `emu`. The bundled workloads default to two independent performance measurements. Adding `--diagnostics trace` runs an additional diagnostic simulation for the timeline. Append `--dry-run` to preview the plan.

## Run your own workload

Select the bundled `gemm`, `vector-add` and `vector-add-relu` workloads by name. To run your own program from its existing checkout, pass the directory containing its `workload.json`.

```sh
xsai-prof collect --workload /path/to/my-kernel --diagnostics trace -o my-run
```

You can also pass the descriptor file directly. For a new workload, specify the build command, inputs, outputs and measurement scope in the descriptor, and have the program emit correctness and measurement events. [Vector add example](workloads/vector-add/workload.json) | [Workload guide](docs/reference/workloads.md)

## Development

Under `src/xsai_prof/`, `common/events.py` and `common/metrics.py` define shared events and metrics. Program and operator analysis live in `analysis/system/` and `analysis/operator/`. See [source organization](CONTRIBUTING.md#source-organization) and [commit messages](CONTRIBUTING.md#commit-messages).

[User documentation](docs/README.md) | [Contributing](CONTRIBUTING.md) | [MulanPSL-2.0](LICENSE)
