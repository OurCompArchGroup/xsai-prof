"""Metric definitions, required observation modes and retention semantics."""
SECTIONS = {
    'performance': {'description': 'Uninstrumented RTL cycles and independent repeats', 'modes': [], 'source': 'perf manifest'},
    'hpm': {'description': 'Configured RTL HPM selectors and resolved event names', 'modes': ['hpm'], 'source': 'perf.log and saved RTL event coding'},
    'sampling': {'description': 'Timestamped activity and RTL rolling counters', 'modes':['trace'],
                 'source':'Lifetime commits, optional RTL rolling and interface tables'},
    'hotspots': {'description': 'ROI retirement-gap attribution and instruction counts', 'modes': ['trace'], 'source': 'LifeTimeCommitTrace plus paired ELF'},
    'rvv': {'description': 'RVV emitted instruction categories and mnemonics', 'modes': ['trace'], 'source': 'ROI PCs and ELF disassembly'},
    'ame': {'description': 'CUTE load/compute/store task intervals with explicit scope', 'modes': ['trace'], 'source': 'CUTELoad/Compute/Store/ReleaseEvent'},
    'source': {'description': 'PC to ELF assembly and archived source mapping', 'modes': ['trace'], 'source': 'Same-build ELF; optional verified source archive'},
    'memory': {'description': 'Actual AME and ordinary CPU/RVV memory requests, masks and status; reviewed observer required', 'modes': ['trace'], 'source': 'XSAITL plus reviewed XSAICpuLoad/XSAICpuStore/XSAISbuffer events'},
}
SETS = {'basic': ['performance'], 'counters': ['performance', 'hpm'],
        'detailed': ['performance', 'hpm', 'hotspots', 'rvv', 'ame', 'source']}
METRICS = [
    ('cycles_per_call', 'performance', 'cycles/call', 'uninstrumented independent perf calls', 'performance.measurements[].median_cycles', 'Only comparable uninstrumented RTL measurements establish speedup.'),
    ('compute_throughput', 'performance', '%', 'timed program calls', 'performance.measurements[].throughput.compute', 'Highest measured compute pipeline rate relative to its sustained stream.'),
    ('memory_throughput', 'performance', '%', 'timed program calls', 'performance.measurements[].throughput.memory', 'Highest measured memory pipeline rate relative to its sustained stream.'),
    ('instructions_per_call', 'performance', 'instructions/call', 'same perf calls', 'performance.measurements[].instret', 'Unavailable when not recorded; not a latency model.'),
    ('elements_per_cycle', 'performance', 'elements/cycle', 'harness-defined element count', 'performance.measurements[].elements_per_cycle', 'Element definition belongs to each operator harness.'),
    ('sampled_retirements', 'sampling', 'instructions/cycle', 'CPU timestamp windows between selected markers',
     'analysis.timeline.sampling', 'Includes count, inclusive start and exclusive end.'),
    ('rolling_retirements', 'sampling', 'instructions/cycle', 'ROB hardware sampler every 1,000 core cycles',
     'analysis.timeline.sampling', 'Requires an enabled and populated IPC rolling table.'),
    ('hpm_events_per_call', 'hpm', 'counter-defined events/call', 'instrumented harness measurement', 'hpm.counters[].per_run', 'Selector meaning requires saved RTL event coding; events may overlap.'),
    ('retirement_gap_cycles', 'hotspots', 'cycles', 'selected dynamic marker window', 'trace.functions[].retirement_cycles', 'Gap attribution to next retired instruction; not exclusive function runtime.'),
    ('dynamic_instructions', 'hotspots', 'instructions', 'selected dynamic marker window', 'trace.pcs[].instructions', 'Decoded from the paired ELF, not elapsed time.'),
    ('rvv_instruction_mix', 'rvv', 'instructions', 'selected dynamic marker window', 'trace.instruction_mix', 'Emitted vector instruction counts, not DRAM bytes or bandwidth.'),
    ('cute_stage_cycles', 'ame', 'CUTE timestamp cycles/task', 'explicit warmup/measured task scope', 'trace.cute.stages[].median_cycles', 'Intervals overlap; cross-clock alignment requires validated same-run anchors.'),
    ('source_location', 'source', 'file:line', 'selected ROI PCs', 'trace.pcs[].source', 'Debug information and matching archived text required; missing source is explicit.'),
    ('cpu_read_request_enabled_bytes', 'memory', 'mask-enabled request bytes', 'ordinary LoadUnit requests initiated in selected timestamp interval, including replay/speculation', 'trace.memory.cpu.metrics.demand_read_request_enabled_bytes', 'Actual enabled lanes, not read payload, unique bytes, cacheline fills or DRAM traffic.'),
    ('rvv_read_request_enabled_bytes', 'memory', 'mask-enabled request bytes', 'ordinary vector LoadUnit requests in selected timestamp interval', 'trace.memory.cpu.metrics.rvv_read_request_enabled_bytes', 'RVV request attempts; preserves replay, tails and lane masks.'),
    ('cpu_pma_store_enabled_bytes', 'memory', 'mask-enabled store bytes', 'PMA store event timestamps in selected interval, delayed two edges', 'trace.memory.cpu.metrics.pma_store_known_enabled_bytes', 'Whole-line special events have unknown bytes; separate from merged sbuffer completion masks.'),
    ('cpu_l1_status_responses', 'memory', 'status responses', 'responses paired to requests initiated in selected timestamp interval', 'trace.memory.cpu.metrics.observed_l1_statuses', 'L1 hit/miss/replay status, not observed data payload or architectural load completion.'),
    ('ame_read_requested_bytes', 'memory', 'requested bytes', 'requests initiated in selected CPU marker interval', 'trace.memory.metrics.read_requested_bytes', 'Get request size, not observed read payload or DRAM traffic.'),
    ('ame_write_payload_bytes', 'memory', 'mask-enabled bytes', 'requests initiated in selected CPU marker interval', 'trace.memory.metrics.write_payload_bytes', 'Actual Put byte enables at the AME interface, not CPU/RVV or DRAM bytes.'),
    ('ame_read_payload_bytes', 'memory', 'observed bus payload bytes', 'returns for requests initiated in selected CPU interval; followed outside end', 'trace.memory.metrics.read_payload_bytes', 'Reviewed matrix_data_in 64-byte accepted beats; not useful element bytes or DRAM traffic.'),
    ('ame_read_service_cycles', 'memory', 'CPU cycles/request', 'matched read requests initiated in selected interval', 'trace.memory.metrics.read_completion_latency', 'Mean near_cute Get to matrix_data_in acceptance, including queueing/backpressure; not instruction latency.'),
    ('ame_read_outstanding_max', 'memory', 'requests', 'selected CPU interval including entering pending reads', 'trace.memory.metrics.read_outstanding_max', 'Source-paired observed requests; full-run boundary context required.'),
    ('ame_read_return_backpressure_cycles', 'memory', 'CPU cycles', 'valid matrix_data_in cycles in selected interval', 'trace.memory.metrics.read_return_backpressure_cycles', 'Valid without ready at this interface; not a partition of execution time.'),
]


def retention(config):
    policy = config.get('trace_policy', 'full')
    return {'policy': policy, 'simulator': 'full', 'applied_at': 'export' if policy == 'committed' else 'none'}


def selection(sections=None, preset=None):
    if sections is not None and preset is not None:
        raise ValueError('Choose --sections or --set, not both')
    if preset is not None:
        if not isinstance(preset, str) or preset not in SETS:
            raise ValueError('Unknown set: ' + str(preset))
        selected = list(SETS[preset])
    else:
        if sections is not None and (not isinstance(sections, (list, tuple))):
            raise ValueError('Sections must be a list of section names')
        selected = list(sections if sections is not None else SETS['detailed'])
    if not isinstance(selected, list) or not selected or any(not isinstance(s, str) or s not in SECTIONS for s in selected) or len(set(selected)) != len(selected):
        raise ValueError('Sections must be nonempty, unique known names')
    if 'performance' not in selected:
        selected.insert(0, 'performance')
    return {'sections': selected, 'diagnostics': [m for m in ('hpm', 'trace')
            if any(m in SECTIONS[s]['modes'] for s in selected)]}
