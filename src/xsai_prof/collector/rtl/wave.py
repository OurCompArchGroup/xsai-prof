"""Single-hart DefaultMatrixConfig HPM observer, sampled at CPU rising edges."""
import bisect
from collections import Counter, defaultdict
import ctypes
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess

from xsai_prof import reports as p
from xsai_prof.collector.capture import hpm_plan

EMU = '87ae608e4b85900cfa0c58039d113f35ecd0386ea53b540ddd5156e5576e65d9'
CODING_SHA256 = '0e11cdc1a8ebb01413f1224991cf2a2fcf937db70d4eafe81ab5b16364399463'
CSR_DELAY = {'Frontend': 7, 'backend': 5, 'MemBlock': 7, 'L2 Cache': 5}
TIED = {('Frontend', 24), ('backend', 43)}
GROUPS = [('Frontend', 3), ('backend', 11), ('MemBlock', 19), ('L2 Cache', 27)]
MONITORS = {'frontend': 'Frontend', 'backend': 'backend', 'memBlock': 'MemBlock'}


def validate_setup(receipt, events, check_tools):
    p.require(receipt.get('emulator', {}).get('sha256') == EMU,
              'HPM wave mapping requires the reviewed DefaultMatrixConfig emulator')
    p.require(shutil.which('fst2vcd') or not check_tools, 'Install fst2vcd for wave capture')
    if check_tools:
        ctypes.CDLL(os.environ.get('XSAI_PROF_FST_LIBRARY', 'libfst.so'))
    plan = hpm_plan(events, receipt)
    selected = set()
    for row in plan:
        ids = [event['id'] for event in row['events']]
        p.require(ids[0] and not any(ids[1:]) and row['operators'] == ['or']*3,
                  'Use one event per wave validation slot')
        selected.add((row['group'], ids[0]))
    p.require({group.casefold() for group, _ in GROUPS} == {group for group, _ in selected},
              'Select a validation event in each HPM group')
    p.require(all((group.casefold(), event) in selected for group, event in TIED),
              'Include the two constant mux entries Frontend/24 and backend/43')


def signal_key(scope, name):
    module = scope[-1]
    if module == 'rob' and name in ('timer', 'instrCntReg', 'retireCounter_probe'):
        return name
    if module in ('minstret', 'mcycle') and name == 'reg_ALL':
        return module
    if module.startswith('mhpmcounters_') and name == 'reg_ALL':
        return 'csr.' + str(3 + int(module.split('_')[-1]))
    if scope == ['TOP'] and name == 'clock':
        return 'clock'
    if module == 'inner_l2cache':
        match = re.fullmatch(r'io_perf_(\d+)_value', name)
        return 'L2 Cache.' + match[1] if match else None
    if module in ('inner_perfEvents_hpm', 'hpmHc'):
        group = 'L2 Cache' if module == 'hpmHc' else MONITORS.get(scope[-2])
        match = re.fullmatch(r'io_hpm_event_(\d+)', name)
        if group and match:
            return f'{group}.selector.{match[1]}'
        match = re.fullmatch(r'io_events_sets_(\d+)_value', name)
        if group and match and module != 'hpmHc':
            return group + '.' + match[1]
    if name == 'events_incr_0_value' and re.fullmatch(r'perfEvents_hpc(?:_\d+)?', module):
        group = 'L2 Cache' if scope[-2] == 'hpmHc' else MONITORS.get(scope[-3])
        if group:
            slot = module.removeprefix('perfEvents_hpc').strip('_') or '0'
            return f'{group}.selected.{slot}'
    return None


def read_wave(wave):
    """Read identifiers from this capture; decode just the selected FST handles."""
    signals = {}
    scope = []
    with subprocess.Popen(['fst2vcd', str(wave)], stdout=subprocess.PIPE) as header:
        try:
            for line in header.stdout:
                if line.startswith(b'$enddefinitions'):
                    break
                if line.startswith(b'$scope'):
                    scope.append(line.split()[2].decode())
                elif line.startswith(b'$upscope'):
                    scope.pop()
                elif line.startswith(b'$var'):
                    _, _, _, code, name, *_ = line.split()
                    key = signal_key(scope, name.decode())
                    if key:
                        p.require(key not in signals, 'Ambiguous waveform signal ' + key)
                        signals[key] = sum((byte - 32) * 94**i for i, byte in enumerate(code))
            else:
                raise ValueError('Incomplete FST hierarchy')
        finally:
            header.stdout.close()
            header.terminate()
    lib = ctypes.CDLL(os.environ.get('XSAI_PROF_FST_LIBRARY', 'libfst.so'))
    lib.fstReaderOpen.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.fstReaderOpen(os.fsencode(wave)))
    p.require(ctx.value, 'Cannot read FST')
    changes = defaultdict(list)
    invalid = set()

    @ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint32, ctypes.c_char_p)
    def record(_, stamp, handle, bits):
        try:
            changes[handle].append((stamp, int(bits, 2)))
        except ValueError:
            invalid.add(handle)
    try:
        for handle in set(signals.values()):
            lib.fstReaderSetFacProcessMask(ctx, ctypes.c_uint(handle))
        p.require(lib.fstReaderIterBlocks(ctx, record, None, None) and not invalid, 'Incomplete or unknown FST values')
    finally:
        lib.fstReaderClose(ctx)
    return {key: changes[h] for key, h in signals.items()}


class Capture:
    def __init__(self, raw):
        self.raw = raw
        timer = raw['timer']
        edges = [tick for tick, level in raw['clock'] if level == 1]
        p.require(edges == [tick for tick, _ in timer] and len(edges) >= 2, 'Missing CPU rising edges')
        self.step = edges[1] - edges[0]
        self.first, self.last = timer[0][1], timer[-1][1]
        self.origin = edges[0]
        p.require(all(tick == self.origin + i*self.step and cpu == self.first+i
                      for i, (tick, cpu) in enumerate(timer)), 'Non-contiguous ROB clock')
        self.values = {}

    def samples(self, key):
        if key not in self.values:
            changes = self.raw[key]
            p.require(changes and changes[0][0] == self.origin, 'Missing initial value for ' + key)
            values = []
            for i, (tick, value) in enumerate(changes):
                next_tick = changes[i+1][0] if i+1 < len(changes) else self.origin + self.step*(self.last-self.first+1)
                first = -((self.origin-tick)//self.step)
                end = -((self.origin-next_tick)//self.step)
                values.extend([value]*(end-first))
            p.require(len(values) == self.last-self.first+1, 'Incomplete samples for ' + key)
            self.values[key] = values
        return self.values[key]

    def total(self, key, begin, end):
        """Separate duration integral over held FST values at rising edges."""
        changes = self.raw[key]
        start = self.origin + (begin-self.first)*self.step
        stop = self.origin + (end-self.first)*self.step
        index = bisect.bisect_right(changes, (start, 2**65)) - 1
        p.require(index >= 0, 'Window starts before signal initialization')
        total = 0
        for i in range(index, len(changes)):
            tick, value = changes[i]
            if tick >= stop:
                break
            left = max(start, tick)
            right = min(stop, changes[i+1][0]) if i+1 < len(changes) else stop
            total += value * ((right-start+self.step-1)//self.step - (left-start+self.step-1)//self.step)
        return total


def collect_samples(run, wave, receipt, config):
    p.require(receipt['emulator']['sha256'] == EMU, 'HPM wave mapping requires the reviewed DefaultMatrixConfig emulator')
    encoding = json.dumps(receipt['hpm_event_coding'], sort_keys=True, separators=(',', ':')).encode()
    p.require(hashlib.sha256(encoding).hexdigest() == CODING_SHA256, 'Unexpected HPM encoding for emulator')
    capture = Capture(read_wave(wave))
    window = p.read_json(run.path / 'roi/hotspots.json')['window']
    begin, end = window['begin_commit_cycle'], window['end_commit_cycle']
    edges = [*range(begin, end, 32), end]
    first, last = capture.first, capture.last
    p.require(first < begin < end and end+24 <= last, 'Expand hpm_wave_range to cover ROI and pipeline tail')
    db_path = run.path / 'chiseldb.db'
    with sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True) as db:
        retired = Counter(t for t, in db.execute('SELECT MAX(AtCommit) FROM LifeTimeCommitTrace WHERE AtCommit>0 GROUP BY SN,PC HAVING MAX(AtCommit) BETWEEN ? AND ?', (first, last)))
    rob = capture.samples('retireCounter_probe')
    p.require(all(rob[t-first] == retired[t] for t in range(begin, end)), 'Lifetime and ROB differ within ROI')
    mask = 2**64 - 1
    for key, lag in [('instrCntReg', 0), ('minstret', 1), ('mcycle', 0)]:
        values = capture.samples(key)
        for tick in range(begin, end):
            i = tick-first+lag
            expected = 1 if key == 'mcycle' else rob[tick-first]
            p.require((values[i+1]-values[i]) & mask == expected, 'Counter disagrees at cycle '+str(tick)+': '+key)
    wave_sha = p.digest(wave)
    identity = run.path.name
    all_counters = (
        ("mcycle", "Fixed cycle counter", "cycles/cycle"),
        ("minstret", "Fixed retired instructions", "instructions/cycle"))
    groups = []
    checks = []
    plan = hpm_plan(config['hpm_events'], receipt)
    checks_by_event = {}
    for group, base in GROUPS:
        rows = [r for r in plan if r['group'] == group.casefold()]
        p.require(rows, 'Missing CSR check for ' + group)
        for r in rows:
            ids = [e['id'] for e in r['events']]
            p.require(not any(ids[1:]) and ids[0] > 0 and r['operators'] == ['or']*3, 'Use one event per validation slot')
            slot = r['counter'] - base
            selector = capture.samples(f'{group}.selector.{slot}')
            p.require(all(v == r['selector'] for v in selector[begin-first:end-first+1]), 'Selector changed inside ROI')
            key = f'{group}.{ids[0]}'
            selected = capture.samples(f'{group}.selected.{slot}')
            delay = 1
            if (group, ids[0]) in TIED:
                key = f'{group}.selected.{slot}'
                delay = 0
            elif group == 'L2 Cache':
                # CoupledL2 output passes through the MemBlock register before selection.
                delay = 2
            values = capture.samples(key)
            csr = capture.samples('csr.' + str(r['counter']))
            # Validate over the contiguous selector epoch containing the ROI.
            # Leave room for selector setup and the counter pipeline at both ends.
            before = begin-first
            while before > 0 and selector[before-1] == r['selector']:
                before -= 1
            after = end-first
            while after < last-first and selector[after+1] == r['selector']:
                after += 1
            lo, hi = before+16, after-16
            p.require(lo <= begin-first and hi >= end-first, 'Insufficient stable selector epoch')
            shadowed = (group, ids[0]) == ('L2 Cache', 136)
            if not shadowed:
                p.require(all(values[i] == selected[i+delay] for i in range(lo,hi)),
                          'Mux differs from producer for '+key)
            # From events_incr to CSR increment: three counter and two monitor
            # registers, plus two block output registers on frontend and LSU.
            lag = CSR_DELAY[group]
            p.require(all(selected[i] == ((csr[i+lag+1]-csr[i+lag]) & mask)
                          for i in range(lo,hi)), 'CSR delta differs from selected input for '+key)
            offset = lag + (1 if (group, ids[0]) in TIED else delay)
            physical = [(csr[b-first+offset]-csr[a-first+offset]) & mask for a,b in zip(edges,edges[1:])]
            check = dict(counter=r['counter'], group=group, event_id=ids[0], selector=r['selector'],
                         selected_total=sum(selected[lo:hi]), checked_cycles=hi-lo,
                         check_begin=first+lo, check_end_exclusive=first+hi, csr_delay_from_selected=lag,
                         csr_windows=physical, selector_reaches_producer=not shadowed)
            checks.append(check)
            checks_by_event[group, ids[0]] = (key, 1 if (group, ids[0]) in TIED else 0)
        series = []
        for event in receipt['hpm_event_coding']:
            event_id = event['id']
            if event['group'] != group or event_id == 0:
                continue
            key, lag = f'{group}.{event_id}', 0
            boundary = 'CoupledL2 producer output' if group == 'L2 Cache' else 'HPM monitor input'
            if (group, event_id) in TIED:
                p.require((group,event_id) in checks_by_event, 'Select constant mux entry '+key+' in hpm_events')
                key, lag = checks_by_event[group,event_id]
                boundary = 'Registered selector output (RTL constant zero)'
            values = capture.samples(key)
            counts = [sum(values[a-first+lag:b-first+lag]) for a,b in zip(edges,edges[1:])]
            total = capture.total(key, begin+lag, end+lag)
            p.require(sum(counts) == total, 'Interval sum disagrees with waveform integral for ' + key)
            series.append(dict(name=event['name'].strip(), event_id=event_id, group=group,
                               unit='events/cycle', counts=counts, total=total, boundary=boundary))
        groups.append(dict(source='HPM / '+group, event_group=group, clock='CPU cycles', hart=0,
                           period=32, begin=edges[:-1], end=edges[1:], pass_id=identity, series=series))
    counters = []
    for key, label, unit in all_counters:
        values = capture.samples(key)
        lag = int(key == 'minstret')
        deltas = [(values[b-first+lag]-values[a-first+lag]) & mask for a,b in zip(edges, edges[1:])]
        counters.append(dict(name=label, unit=unit, counts=deltas))
    fixed = dict(source='Fixed counters', hart=0, period=32, clock='CPU cycles',
                 pass_id=identity, begin=edges[:-1], end=edges[1:], series=counters)
    result = dict(schema='xsai-prof.hpm-wave/v1', pass_id=identity, groups=groups, fixed_samples=fixed, csr_checks=checks,
                  waveform_sha256=wave_sha, database_sha256=p.digest(db_path),
                  image_sha256=run.data['artifacts']['perf.bin']['sha256'], emulator_sha256=EMU,
                  capture_cycles=[first,last+1], roi=[begin,end], evidence_clock='Post-rising-edge ROB timer',
                  retired=sum(rob[begin-first:end-first]), retired_cycle_checks=end-begin,
                  retired_windows=[sum(rob[a-first:b-first]) for a,b in zip(edges,edges[1:])],
                  fixed_counters=['mcycle','minstret','ROB instrCntReg'])
    path = run.path/'hpm-samples.json'
    path.write_text(json.dumps(result, separators=(',',':'))+'\n')
    run.artifact(path)
