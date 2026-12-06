# Hardware and CUTE analysis

```sh
xsai-prof hardware report -o hardware-analysis
xsai-prof timeline report -o timeline
xsai-prof analyze report -o analysis
```

Hardware reports associate HPM selectors with reviewed RTL predicates and source
excerpts. Event counts may overlap; inspect predicates before combining counts.
Rates use the corresponding diagnostic run and its own measurement window.

CPU/RVV instruction timestamps come from the CPU lifetime trace. CUTE events use
their recorded task clock. A reviewed same-run synchronization observer can establish
an offset; otherwise the views retain separate domains.

## Existing phase analysis

Load allocation-to-issue and issue-to-finish, compute issue-to-A-read/B-read/C-write,
and store issue-to-finish are paired by sequence and event site. Compute intervals
share their issue timestamp and overlap. Each phase retains missing-data status.

## Inspect a CUTE event database

Use `xsai-prof cute` with a ChiselDB file from a simulator run. No ELF or
collection manifest is required. The default table summarizes the entire
captured CUTE trace. A full profiling report also provides CPU context, memory
interface observations and workload identity.

```sh
xsai-prof cute chiseldb.db --view tables
xsai-prof cute chiseldb.db
xsai-prof cute chiseldb.db --view lifecycle
xsai-prof cute chiseldb.db --view units --format csv -o units.csv
xsai-prof cute chiseldb.db --format json -o cute.json
xsai-prof cute chiseldb.db --view dependencies --format html -o cute.html
```

All views also support CSV and JSON. With no view selected, JSON includes
all instructions, issue fields, phase timestamps, register edges and table
diagnostics. The offline HTML puts functional unit lanes, instruction lifecycles and the recorded tables on one page. The HTML view option positions the page at the requested section. Select a segment
to inspect its instructions. The table check reports missing columns or
event tables with a nonzero exit status. The release table is optional. If only FIFO slot IDs are recorded, XSAI-Prof
pairs unambiguous lifetimes within each slot. Register constraints require
allocation sequence IDs. Ambiguous slot reuse appears in the diagnostics.

Activity uses complete task intervals from issue up to finish. The active
share divides their union by the span from first issue to last observed task
event. Overlap counts each cycle with two or more tasks once. The peak gives
the largest number of outstanding tasks and the first cycle at that level.
Issue fields preserve recorded tile dimensions, FIFO indices and operand
flags when available.

Use `--view estimate` to inspect a dense INT8 scenario with INT32 accumulators.
Each issued MMA contributes `2 × MTILEM × MTILEN × MTILEK` integer operations.
In the supported INT8 event layout, MTILEK already records the reduction extent.
A/B tiles contribute one logical byte per element and accumulator tiles contribute
four. Rates use the observed CUTE span. For accepted interface bytes use the
[memory report](memory.md); for measured reference throughput use `xsai-prof model`.

## CUTE Explorer

The explorer groups events by instruction kind and sequence ID, keeping exact
phase names and timestamps. Register constraints use allocation order:

- setup: a prior writer produces an operand;
- hold: an earlier reader must release a register before overwrite;
- overwrite: prior writes complete before a subsequent write.

A/B compute readers release at their respective read-finish timestamps. C
accumulation uses write completion; stores release on recorded completion.
Missing producers and phases are retained as unresolved inputs. The graph shows
observed register relationships. Bright edges mark the latest recorded readiness
for each instruction, including ties. The gap to issue is reported in CUTE cycles. Release-delimited segments are approximate invocation groups.

Functional-unit lanes show task intervals. Interval-union duration avoids double
counting overlapping intervals. Logical matrix payload, measured interface traffic
and cache/DRAM traffic are distinct quantities. Peak rates require target metadata.

The [supported platforms](platforms.md) list the capture capabilities for each RTL build.

## Speed Of Light Throughput

Summary lists the timed function, duration and the highest measured pipeline
percentage in each group. Speed Of Light in Details shows those percentages and the duration of the counter window in CPU cycles. Select a percentage to open the highest measured pipeline in that group. The pipeline picker exposes the count, calculation and benchmark rate for each stream. A value of 100% means the workload matched the rate measured by that pipeline’s calibration benchmark on the same RTL. The time column uses the
simulated CPU clock printed by DRAMsim3. Cycles and time are per call.

On the calibrated single-core DefaultMatrixConfig build, the compute group
covers INT8 CUTE MQMA with 128 × 64 × 128 physical tiles and RVV integer ALU
retirements. The memory group covers CUTE MMU operand reads and accumulator
writes, and RVV unit-stride split requests. A load or store can produce several
split requests. For mixed programs, each group takes the maximum across its
recorded pipelines. Cache and DRAM bandwidth are separate measurement points.

The program collector replays the performance image to locate its two timing
reads in the retirement trace. It checks the cycle delta against the guest
measurement, then replays the same image with counter dumps at those timestamps.
The first dump clears the counters. Subsequent dumps cover the timed calls.
The report retains the commands, logs, window, counts and calibration. Multiple
performance repeats use the window closest to the median cycle count. One
uniquely identifiable timing window and a matching emulator and configuration
enable this analysis.

The matrix stream measures the extra time for 32 more physical tiles in a
64-tile batch. CUTE read and write streams measure 16 additional batches using
the same operands and a warmed accumulator. RVV references issue 4,096
independent e32,m1 adds, loads or stores with four lanes and aligned operands.
Their unit-stride counter rates describe loads and stores at the vector splitter.
Rates, units and reference log digests ship in the calibration table.

### Execution units and cache hierarchy

On the calibrated DefaultMatrixConfig build, Details uses the same hardware
tables for every timed program. The counter window covers the timed calls.
Compute shows retired IPC and four physical issue-port groups: scalar integer
and control, scalar floating point, RVV arithmetic and control, and matrix
commands. Group issue-slot usage divides accepted operations by port count
times elapsed CPU cycles. The 23 input ports are disjoint; matrix setup and
release ports in the integer block count toward matrix commands. Load/store
ports and cycles spent inside the tensor engine are outside this denominator.
Open the port breakdown for the individual handshakes and RVV arithmetic
retirements by functional class. Open CUTE tensor engine for the supported
matrix formats and, when traced, its task-owned cycles including warmup.
Raw exposes port counts and aggregate percentages for filtering and export.

Memory lists L1 instruction lines delivered to the instruction buffer, L1 data
load responses and store address lookups, TileLink channel A lookups across all
eight shared L2 banks, and last-level directory lookups for cacheable ReadNotSharedDirty,
ReadUnique and ReadOnce transactions. Each hit rate divides total hits by total
lookups for that row. No lookups leaves the rate undefined. The CUTE and RVV
transfer rows below the cache table use their own interface request counts.

The external memory AXI port counts accepted read and write addresses and data
beats separately at the CHI-to-AXI bridge. A beat is a bus transfer; partial
writes and burst sizes matter when converting it to payload bytes.
