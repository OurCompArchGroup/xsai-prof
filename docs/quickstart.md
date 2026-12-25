# Quickstart

## View reports and try the CLI

Each measured example in `examples/` has two files. Extract the ZIP
and keep both HTML files together. Open `<name>.html` for Operator or
`<name>-system.html` for System, or query the matching `.xsai-rep` with the
CLI. From the checkout on Linux with Python 3.10 or later, try the RVV capture:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
xsai-prof view examples/vector-add/vector-add.xsai-rep --metrics cycles_per_call
xsai-prof open examples/vector-add/vector-add.xsai-rep --no-browser -o rvv-add.html
```

The measured median is 446 cycles per call. Copy the exported HTML to any
machine with a browser.

## Set up a machine for RTL collection

Obtain a compatible built XSAI emulator, its matching RTL build receipt and
runtime inputs, the target AM runtime and a RISC-V toolchain. The bundled RVV
Makefile uses GNU make and invokes `riscv64-linux-gnu-gcc` for libgcc in
addition to LLVM. For trace analysis provide matching ELF symbol tools. Initialize the platform from
the RTL build after loading AM and LLVM into your environment.

```sh
xsai-prof init --rtl /path/to/rtl-build
```

Use `--rtl-config` if the receipt is stored separately.
[Platform options](../platforms/README.md) cover shared files and relocated inputs.

After initialization, run the following from the checkout. The first command
checks platform inputs. The second previews the proposed stages. The third
builds the workload, checks its results and collects measurements.

```sh
xsai-prof doctor --workload vector-add
xsai-prof collect --workload vector-add --diagnostics trace --dry-run -o run
xsai-prof collect --workload vector-add --diagnostics trace -o run
xsai-prof view run/report.xsai-rep --metrics cycles_per_call --format json
xsai-prof open run/report.xsai-rep --no-browser -o rvv-add.zip
```

The GEMM example includes its CUTE kernel and scalar correctness check.

```sh
xsai-prof collect --workload gemm --diagnostics trace -o gemm-run
```

For your own program, pass a local workload directory or descriptor file.
Its `source` may point to another checkout. Relative paths are resolved from
the descriptor that declares them. A new machine can use different local paths
for the same program and RTL build. See the [workload contract](reference/workloads.md).

## Outputs and recovery

`-o run` selects the output directory. It contains the source snapshot,
stage attempts under `run/runs/`, the verified directory `run/report/` and
the portable SQLite file `run/report.xsai-rep`. Copy that file on its own to
use `open`, `view` and `query --report` on another machine with XSAI-Prof.
The exported HTML only needs a browser. Convert an existing verified collection
with `xsai-prof export run -o saved.xsai-rep`.

Use `xsai-prof status run` to inspect an interrupted collection and repeat its
original collect command with `--resume` to continue. For another workload or
platform choose a fresh output directory.

Builds that share an AM runtime must use the same lock directory. The default
is `~/.cache/xsai-prof/locks/`. Set `XSAI_PROF_STATE_HOME` to change its parent.
The OS releases the lock when the build exits.
