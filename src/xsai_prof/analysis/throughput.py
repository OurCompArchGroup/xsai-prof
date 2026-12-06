"""Pipeline throughput over a single cycle-counter window on calibrated RTL."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from xsai_prof import reports as p


def calibration(rtl):
    reference = json.loads(Path(__file__).with_name('sustained_rates.json').read_text())
    return reference if all(rtl.get(k) == v for k, v in reference['rtl'].items()) else None


def measurement_window(database, cycles):
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        markers = db.execute('SELECT SN, AtFU FROM LifeTimeCommitTrace WHERE AtCommit>0 '
                             'AND (DisAsm & 0xfffff07f)=0xc0002073 ORDER BY SN').fetchall()
        timestamps = {stamp: sn for sn, stamp in markers if stamp > 5}
        pairs = [(sn, stamp, timestamps[stamp + cycles], stamp + cycles) for sn, stamp in markers
                 if stamp > 5 and stamp + cycles in timestamps and sn < timestamps[stamp + cycles]]
        if len(pairs) != 1:
            return None
        first, begin, last, end = pairs[0]
        # Count retired MQMA commands between the two guest rdcycle instructions.
        products, = db.execute('SELECT count(DISTINCT SN) FROM LifeTimeCommitTrace '
                               'WHERE AtCommit>0 AND SN>? AND SN<? AND '
                               '(DisAsm & 0xfe00707f)=0x202b', (first, last)).fetchone()
        tiles = []
        if products and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='CUTEComputeEvent'").fetchone():
            tiles = db.execute('SELECT DISTINCT MTILEM,MTILEK,MTILEN,ISFP,ISMMA FROM CUTEComputeEvent '
                               'WHERE EVENTTYPE=0').fetchall()
        return {'begin': begin, 'end': end, 'mqma_128x64x128': products if tiles == [(128,64,128,0,1)] else 0}


def dump_args(window):
    # On this emulator a periodic clean/dump appears at D+4, the final dump at C+5.
    # Check both actual printed timestamps before using any counters.
    return ['-D', str(window['begin'] - 4), '-C', str(window['end'] - 5), '--force-dump-result']


COUNTERS = {
    'rvv_int': ('.core.backend.inner.ctrlBlock.rob', 'vialuF_instr_cnt'),
    'rvv_load': ('.vlSplit_0.splitBuffer', 'out_fire_unitstride'),
    'rvv_load_1': ('.vlSplit_1.splitBuffer', 'out_fire_unitstride'),
    'rvv_store': ('.vsSplit_0.splitBuffer', 'out_fire_unitstride'),
    'rvv_store_1': ('.vsSplit_1.splitBuffer', 'out_fire_unitstride'),
    'cute_a': ('.cute.outer.MMU', 'CUTE_MMU_A_rd_request'),
    'cute_b': ('.cute.outer.MMU', 'CUTE_MMU_B_rd_request'),
    'cute_store': ('.cute.outer.MMU', 'CUTE_MMU_CStore_request'),
}


def window_counts(log, window):
    frames = {}
    pattern = r'\[PERF \]\[time=\s*(\d+)\] ([^:\n]+): (\w+),\s*(\d+)'
    events = {name for _, name in COUNTERS.values()}
    for match in re.finditer(pattern, log):
        stamp, path, name, count = match.groups()
        if name in events:
            for key, (suffix, event) in COUNTERS.items():
                if name == event and path.endswith(suffix):
                    frame = frames.setdefault(int(stamp), {})
                    p.require(key not in frame, 'Duplicate pipeline counter')
                    frame[key] = int(count)
    period = window['begin'] - 4
    expected = set(range(window['begin'], window['end'], period)) | {window['end']}
    p.require(frames.keys() == expected and
              all(frame.keys() == COUNTERS.keys() for frame in frames.values()),
              'RTL counter dumps differ from the selected guest timing window')
    counts = {key: sum(frame[key] for stamp, frame in frames.items() if stamp > window['begin'])
              for key in COUNTERS}
    return {'cute_compute': window['mqma_128x64x128'], 'cute_read': counts['cute_a'] + counts['cute_b'],
            'cute_write': counts['cute_store'], 'rvv_int': counts['rvv_int'],
            'rvv_read': counts['rvv_load'] + counts['rvv_load_1'],
            'rvv_write': counts['rvv_store'] + counts['rvv_store_1']}


def summarize(reference, window, counts):
    cycles = window['end'] - window['begin']
    streams = []
    result = {'window': window, 'pipelines': streams, 'calibration': reference['id']}
    for key, stream in reference['pipelines'].items():
        count = counts[key]
        if count <= 0:
            continue
        rate = stream['count'] / stream['cycles']
        percent = 100 * count / (cycles * rate)
        streams.append({'name': stream['name'], 'count': count, 'cycles': cycles, 'unit': stream['unit'],
                        'reference_per_cycle': rate, 'percent': percent, 'reference': stream})
        group = stream['group']
        result[group] = max(result.get(group, 0), percent)
    return result


def add_instruction_links(data):
    """Link stream classes to observed instructions in the timed guest function."""
    contract = (data.get('performance_identity') or {}).get('workload_contract') or {}
    workload = contract.get('workload') or {}
    function = (workload.get('measurement') or {}).get('scope')
    if not function:
        return
    reference = json.loads(Path(__file__).with_name('sustained_rates.json').read_text())
    patterns = {'rvv_read': r'vle(?:8|16|32|64)\.v', 'rvv_write': r'vse(?:8|16|32|64)\.v',
                'rvv_int': r'v(?:add|sub|and|or|xor)\.(?:vv|vx|vi)',
                'cute_read': r'ml(?:ae|be)8', 'cute_write': r'msce32', 'cute_compute': r'mqma'}
    instructions = [(p['pc'], p['instruction'].split()[0]) for p in data.get('source_pcs', [])
                    if p.get('function') == function and p.get('instruction', '').strip()]
    for result in data.get('performance', {}).get('measurements', []):
        if (result['op'], result['unit']) != (workload.get('id'), 'PROGRAM'):
            continue
        throughput = result.get('throughput') or {}
        if throughput.get('calibration') != reference['id']:
            continue
        for pipe in throughput.get('pipelines', []):
            for key, stream in reference['pipelines'].items():
                if pipe.get('reference') == stream and key in patterns:
                    matches = [pc for pc, op in instructions if re.fullmatch(patterns[key], op)]
                    if matches:
                        pipe['related_pcs'] = matches
                    break
