# Supported target and compatibility

## XSAI single-core target

The bundled vector addition, vector addition with ReLU and INT8 matrix multiplication run on the single-core XSAI DefaultMatrixConfig target. Capture coverage depends on the enabled RTL tables.

## Per-hart analysis

When a trace contains rolling counter tables for multiple RISC-V hardware threads (harts), PM Sampling groups the counters by hart. The bundled guest measurement window, CPU/CUTE clock alignment and reviewed memory observers target single-core builds. Retirement cross-checks and invocation sampling use hart 0. End-to-end multicore collection and cross-core timeline alignment still need validation on a multicore RTL build.

## Historical memory observer

The 0.7 beta reviewed memory target is one single-core XSAI
DefaultMatrixConfig model with DRAMsim3, ChiselDB and eight emulator threads.
The original emulator SHA256 is
189681b2f3aa6fe9f51891acd9df0bb51b250305ecd970f2d0b26a619541adfd.
Source revision alone is insufficient: the recorded configuration and local
changes are retained in the build receipt. Private observers change C++
observation only, linking unchanged Verilator RTL model objects.

| Observer | Requests and writes | CPU/RVV ordinary LSU/PMA | AME read returns |
| --- | --- | --- | --- |
| Reviewed 0.5 | AME near_cute | unavailable | unavailable |
| Reviewed 0.6 | AME near_cute | available, partial coverage | unavailable |
| Reviewed 0.7 beta | AME near_cute | available, partial coverage | matrix_data_in |

Exact receipt/source/emulator identities are checked by observer.py. Use
`xsai-prof doctor --config CONFIG` to see the target match and coverage. Another
build is unreviewed even if it has the same filename or configuration label.
Ordinary collection may support it, but reviewed memory semantics do not apply.
New targets need their own protocol review and real calibration.

Provision the emulator, matching build receipt, compiler and AM runtime on the collection host. See the [platform setup](../../platforms/README.md).

## Evidence compatibility

The existing profile/v1, collection/v1 and analysis/v1 containers remain readable.
New overview and memory fields are additive. Preserve the emitting version,
checksums and original DB/ELF. Legacy captures keep unavailable read-return
metrics; no data is backfilled from request size or instruction counts.

Comparisons check workload, hardware, build/runtime and source/harness identity
according to each metric's contract. A receipt hash or producer version change
is not silently accepted as a comparable measurement. Observation-only replays
of old images explicitly retain the original independent perf identity and do
not establish new speedups. Unknown DRAM and architectural latency remain null.
