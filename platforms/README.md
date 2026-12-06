# Set up an RTL platform

Load the target toolchain and AM runtime environment on the server. Initialize
once per machine or RTL build:

```sh
xsai-prof init --rtl /path/to/rtl-build
xsai-prof doctor --workload gemm
xsai-prof collect --workload vector-add -o run
```

`--rtl` accepts a checkout containing `build/emu`, its build directory, or the
emulator executable itself. Place the matching `rtl-config.json` beside the
executable or one directory above it. For a separate receipt, pass
`--rtl-config /path/to/rtl-config.json`.

Init discovers AM from `AM_HOME`, LLVM from `LLVM_HOME` or `clang` on PATH, and
the symbol tools from the selected LLVM installation. Use `--am-home` or
`--llvm-home` to select them explicitly. Both bundled builds also use GNU make
and `riscv64-linux-gnu-gcc` from PATH.

The generated file is saved to `~/.config/xsai-prof/platform.json` or the
corresponding location under `XDG_CONFIG_HOME`. To share a platform use
`init -o /shared/platform.json` and pass `--platform /shared/platform.json` to
doctor or collect. Paths in a hand-edited platform are relative to its directory.

Runtime input paths in the build receipt resolve relative to the receipt.
When moving a build, `--dram-config PATH` selects a local copy of the recorded
DRAMsim3 .ini. The profiler verifies its contents and passes it to the simulator.
For a build that writes ChiselDB to a different directory from the executable,
set `--trace-db-dir DIR`. For HPM collection add the selectors for the RTL
build to the platform's `hpm_events` array. See the [template](xsai-single-core-rtl.json).
