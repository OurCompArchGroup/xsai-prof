# Memory traffic and latency

To record interface traffic, select a platform with a reviewed memory observer
and enable memory tracing in the collection config. This example captures
the second invocation.

```json
{
  "diagnostics": ["trace"],
  "ranges": {"invocations": [2, 2], "stages": []},
  "capture_scope": "invocation",
  "memory_trace": true
}
```

After collection, open the Memory view in the analysis report or export a
standalone report. The optional cycle range uses CPU timestamps.

```sh
xsai-prof memory run/report --output memory-report
xsai-prof memory run/report --cpu-cycle-range BEGIN END --output memory-window
```

## Measurement window

Use `full` for the outer region of interest, `invocation` for the selected
call, or `stage:NAME` for a declared stage. An interval includes its beginning
cycle and excludes its end. Request totals count requests accepted in that
interval. The decoder follows their observed responses past the end and
records requests already pending at the beginning. Source IDs pair asynchronous
AME requests with their completions. Timing alone cannot assign a request to
an instruction.

## AME interface

| Report metric | What it counts |
| --- | --- |
| Read request bytes | Requested transfer size for each accepted Get at the CUTE-to-L2 interface. The reviewed read-return path uses 64-byte Gets. |
| Write enabled bytes | Set bits in the byte-enable mask of each accepted Put. Repeated writes to one address count each time. AccessAck completes a write. |
| Read payload bytes | 64 bytes per matched, accepted return on `matrix_data_in` for requests started in the window. |
| Read completion latency | CPU cycles from Get acceptance to CUTE accepting the matching return, including queueing and consumer backpressure. |
| Outstanding reads | Peak and mean pending reads during the window, including requests already in flight. |
| Return backpressure | Cycles in the window with valid return data while the consumer is unready. A stalled beat contributes payload bytes once, on acceptance. |

The 0.5 and 0.6 observers capture AME requests and writes. Read payload,
read latency and outstanding reads require the 0.7 return observer. Unmeasured
fields appear as unavailable. Zero denotes an observed window with no
qualifying events.

## Scalar and RVV memory

The 0.6 and 0.7 observers record ordinary load-unit requests, L1 responses and
store events. Read request bytes count enabled lanes of accepted 16-byte flows,
including tail masks, speculative requests and replay attempts. Hit, miss and
replay describe the local L1 response. Local status latency measures the request
to that response in CPU cycles. A killed request may have no response.

PMA stores count enabled lanes at the store interface. Store-buffer completions
count merged cacheline masks at a later interface. Report these totals separately
to avoid double counting. Some RVV accesses can be mapped to an ELF instruction
using a unique retirement sequence number. Full lifetime capture gives the best
source coverage.

Atomics, some vector-segment paths and uncached accesses fall outside ordinary
load-unit coverage. CPU read payload, architectural load latency and DRAM traffic
remain unavailable. For an optimization comparison, select matching capture
windows and use the separate performance run for cycles per call.

See [platform and observer coverage](platforms.md) and the
[FA and GEMM case studies](case-studies.md).
