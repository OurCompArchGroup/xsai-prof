# XSAI-Prof

[English](README.md) | [简体中文](README_zh.md)

Performance profiling and analysis toolkit for XSAI. Profile workloads on XSAI RTL, inspect CPU, RVV, CUTE and memory activity in an offline browser report, or export metrics as JSON or CSV. Development version **0.9.0a1** (alpha 1). [Changelog](CHANGELOG.md)

## Open a measured report

Both examples were captured on a single-core XSAI `DefaultMatrixConfig` build. [Platform coverage](docs/reference/platforms.md)

Choose the HTML ZIP to view a report in a browser. Extract the ZIP and open
the HTML file. Choose the SQLite report to query the same capture with
`xsai-prof view` or generate a fresh browser export with `xsai-prof open`.

| Workload | Browser (HTML ZIP) | CLI (.xsai-rep) | Where to look |
| --- | --- | --- | --- |
| GEMM | [115.4 KB](examples/gemm/gemm.zip) | [23.0 MB](examples/gemm/gemm.xsai-rep) | Select the writeback finding to inspect the recorded CUTE task and its dependencies. |
| Vector add (RVV) | [118.9 KB](examples/vector-add/vector-add.zip) | [17.2 MB](examples/vector-add/vector-add.xsai-rep) | Select the vector loop finding to inspect its vector-length configuration in Source. |

Summary shows the timed function, cycles and simulated time. On calibrated RTL it also shows compute and memory throughput as percentages of each pipeline’s throughput in a calibration benchmark.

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
xsai-prof collect --workload vector-add --diagnostics trace -o run
xsai-prof view run/report.xsai-rep --metrics cycles_per_call --format json
xsai-prof open run/report.xsai-rep --no-browser -o rvv-add.zip
```

Keep `run/report.xsai-rep` on the server for analysis. Download `rvv-add.zip`,
extract the HTML and open it locally. Use an output ending in `.html` for
an uncompressed page.

`collect` runs the configured `emu`. The bundled workloads default to two independent performance measurements. Adding `--diagnostics trace` runs an additional diagnostic simulation for the timeline. Append `--dry-run` to preview the plan.

## Run your own workload

Select the bundled `gemm` and `vector-add` workloads by name. To run your own program from its existing checkout, pass the directory containing its `workload.json`.

```sh
xsai-prof collect --workload /path/to/my-kernel --diagnostics trace -o my-run
```

You can also pass the descriptor file directly. For a new workload, specify the build command, inputs, outputs and measurement scope in the descriptor, and have the program emit correctness and measurement events. [Vector add example](workloads/vector-add/workload.json) · [Workload guide](docs/reference/workloads.md)

[User documentation](docs/README.md) · [Contributing](CONTRIBUTING.md) · [MulanPSL-2.0](LICENSE)
