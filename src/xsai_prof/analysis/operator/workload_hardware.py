"""Timed hardware counters for the calibrated single-core DefaultMatrixConfig."""
import re

from xsai_prof import reports as p
from xsai_prof.analysis.operator.throughput import window_counts

_TILE = 'SimTop.cpu.l_soc.core_with_l2.'
_IFU = _TILE + 'core.frontend.inner.ifu'
_BACKEND = _TILE + 'core.backend.inner.'
_PORT_GROUPS = {
    'Scalar integer and control': {'intExuBlock': ('ALU0', 'ALU1', 'ALU2', 'ALU3', 'BJU0', 'BJU1', 'BJU2', 'BJU3')},
    'Scalar floating point': {'fpExuBlock': ('FEX0', 'FEX1', 'FEX2', 'FEX3', 'FEX4')},
    'RVV arithmetic and control': {'vfExuBlock': ('VFEX0', 'VFEX1', 'VFEX2', 'VFEX3', 'VFEX4')},
    'Matrix command issue': {'intExuBlock': ('MSET0', 'MRELEASE'), 'mfExuBlock': ('MEX0', 'MEX1', 'MSET1')},
}
# Commit classifications are separate from physical ports shared by several functions.
_VECTOR_OPS = {
    'Integer ALU': 'vialuF', 'Integer multiply-accumulate': 'vimac', 'Integer divide': 'vidiv',
    'Permutation': 'vppu', 'Integer processing': 'vipu', 'Floating-point ALU': 'vfalu',
    'Floating-point FMA': 'vfma', 'Floating-point divide': 'vfdiv', 'Floating-point convert': 'vfcvt',
    'Floating-point exponential': 'vfexp2',
}
_DC = _TILE + 'core.memBlock.inner.dcache.dcache.'
_FRAME = re.compile(r'^\[PERF \]\[time=\s*(\d+)\] ([^:\n]+): (\w+),\s*(\d+)', re.M)
_IF_EVENTS = ('only_0_hit', 'only_0_miss', 'hit_0_hit_1', 'hit_0_miss_1', 'miss_0_hit_1', 'miss_0_miss_1')
_AXI = 'SimTop.cpu.l_soc.zhujiang_opt.iowrp_south.chi_to_axi_0x30'
_LLC_READS = ('zj_hn_readnsd', 'zj_hn_readunique', 'zj_hn_readonce')


def instances():
    """Include every instance wired into this particular emulator."""
    yield _AXI, ('zj_axi_ar_fire', 'zj_axi_r_fire', 'zj_axi_aw_fire', 'zj_axi_w_fire')
    yield _IFU, _IF_EVENTS
    for blocks in _PORT_GROUPS.values():
        for block, ports in blocks.items():
            yield _BACKEND + block, tuple(name + '_fire_cnt' for name in ports)
    yield _BACKEND + 'ctrlBlock.rob', tuple(op + '_instr_cnt' for op in _VECTOR_OPS.values())
    for i in range(3):
        yield _DC + f'ldu_{i}', ('load_hit', 'load_miss')
    for i in range(2):
        yield _DC + f'stu_{i}', ('sta_hit', 'sta_miss')
    for i in range(8):
        yield _TILE + f'l2top.inner.l2cache.slices_{i}.mainPipe', ('a_req_hit', 'a_req_miss')
    for home in range(2):
        for port in range(2):
            yield (f'SimTop.cpu.l_soc.zhujiang_opt.hnf_{home}__hnx__frontends_{port}__decode',
                   tuple(name + suffix for name in _LLC_READS for suffix in ('', '_llc_hit')))


def hardware_window(log, window, reference, pipeline_counts=None):
    begin, end = window['begin'], window['end']
    p.require(4 < begin < end, 'Invalid hardware counter window')
    expected = set(range(begin, end, begin - 4)) | {end}
    keys = {(path, name) for path, names in instances() for name in names}
    frames = {}
    for match in _FRAME.finditer(log):
        stamp, path, name, count = match.groups()
        key = path, name
        if key in keys:
            frame = frames.setdefault(int(stamp), {})
            p.require(key not in frame, 'Duplicate hardware counter: ' + name)
            frame[key] = int(count)
    p.require(frames.keys() == expected and all(f.keys() == keys for f in frames.values()),
              'Incomplete hardware counter window or missing hardware instance')
    counts = {key: sum(frame[key] for stamp, frame in frames.items() if stamp > begin) for key in keys}
    cycles = end - begin

    def total(name):
        return sum(v for (_, event), v in counts.items() if event == name)

    def cache(level, traffic, hits, misses):
        accesses = hits + misses
        p.require(min(hits, misses) >= 0, 'Inconsistent cache outcomes: ' + level)
        return dict(level=level, traffic=traffic, accesses=accesses, hits=hits, misses=misses,
                    hit_percent=100 * hits / accesses if accesses else None)

    single_hit, single_miss, both_hit, hm, mh, both_miss = map(total, _IF_EVENTS)
    llc_hits = sum(total(name + '_llc_hit') for name in _LLC_READS)
    cache_rows = [
        cache('L1 instruction', 'Fetch lines delivered to the instruction buffer',
              single_hit + 2 * both_hit + hm + mh, single_miss + 2 * both_miss + hm + mh),
        cache('L1 data', 'Load responses', total('load_hit'), total('load_miss')),
        cache('L1 data', 'Store address lookups', total('sta_hit'), total('sta_miss')),
        cache('High-bandwidth L2', 'Channel A directory lookups (8 banks)', total('a_req_hit'), total('a_req_miss')),
        cache('Last-level cache', 'Cacheable CHI reads (NSD, Unique, Once)',
              llc_hits, sum(total(name) for name in _LLC_READS) - llc_hits),
    ]
    ports = []
    groups = []
    for group, blocks in _PORT_GROUPS.items():
        accepted = width = 0
        for block, names in blocks.items():
            for name in names:
                fires = counts[_BACKEND + block, name + '_fire_cnt']
                p.require(fires <= cycles, 'Execution port accepted more than one input per cycle')
                ports.append(dict(group=group, name=name, accepted=fires, issue_percent=100 * fires / cycles))
                accepted += fires
            width += len(names)
        groups.append(dict(name=group, accepted=accepted, ports=width, slot_percent=100 * accepted / (cycles * width)))
    vector_ops = {label: total(op + '_instr_cnt') for label, op in _VECTOR_OPS.items()}
    pipes = pipeline_counts if pipeline_counts is not None else window_counts(log, window)
    streams = []
    for key, stream in reference['pipelines'].items():
        count = pipes[key]
        # Older captures encode unsupported tile shapes and no MQMA as the same zero.
        if key == 'cute_compute' and count == 0 and total('MEX0_fire_cnt'):
            continue
        benchmark = stream['count'] / stream['cycles']
        streams.append(dict(name=stream['name'], group=stream['group'], unit=stream['unit'],
                            count=count, rate=count / cycles, benchmark=benchmark,
                            percent=100 * count / (cycles * benchmark)))
    external = [dict(direction=label, requests=total(req), data_beats=total(beat))
                for label, req, beat in [('Read', 'zj_axi_ar_fire', 'zj_axi_r_fire'),
                                        ('Write', 'zj_axi_aw_fire', 'zj_axi_w_fire')]]
    return {'cycles': cycles, 'issue_ports': ports, 'issue_groups': groups, 'rvv_operations': vector_ops,
            'matrix_formats': ['INT8 → INT32', 'FP8 → FP32', 'BF16 → FP32'], 'caches': cache_rows,
            'external_memory_axi': external, 'streams': streams}
