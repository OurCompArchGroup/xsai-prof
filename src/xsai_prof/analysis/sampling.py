"""Time-resolved XSAI measurements. All intervals are half-open."""
from pathlib import Path
import re
import sqlite3


def trace_samples(database, bounds, sn_bounds, pcmap, tasks, memory, period=32):
    """Bin full evidence before timeline display caps. Use CPU-cycle timestamps."""
    begin, end = bounds
    if end <= begin:
        return None
    if type(period) is not int or period <= 0:
        raise ValueError('Trace sample period must be a positive integer')
    # Bound the embedded series for long-running workloads. Record the actual period.
    period = max(period, (end - begin + 4095) // 4096)
    edges = [*range(begin, end, period), end]
    count = len(edges) - 1
    series = []

    def metric(name, unit):
        counts = [0] * count
        series.append({'name': name, 'unit': unit, 'counts': counts})
        return counts

    def record(counts, stamp, amount=1):
        if begin <= stamp < end:
            counts[(stamp - begin) // period] += amount

    retired = metric('CPU retired instructions', 'instructions/cycle')
    vector = metric('RVV retired instructions', 'instructions/cycle')
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        query = '''SELECT PC, MAX(AtCommit) FROM LifeTimeCommitTrace
                   WHERE SN > ? AND SN < ? AND AtCommit > 0 GROUP BY SN, PC'''
        for pc, stamp in db.execute(query, sn_bounds):
            record(retired, stamp)
            if pcmap.get(pc, {}).get('instruction', '').startswith('v'):
                record(vector, stamp)

    if tasks is not None:
        for stage in ('Load', 'Compute', 'Store'):
            active = metric('CUTE '+stage+' interval coverage', 'cycles/cycle')
            cursor = begin
            for start, stop in sorted((t['begin'], t['end']) for t in tasks if t['kind'] == stage):
                start, stop = max(start, cursor), min(stop, end)
                if stop <= start:
                    continue
                cursor = stop
                while start < stop:
                    index = (start - begin) // period
                    boundary = min(edges[index+1], stop)
                    active[index] += boundary - start
                    start = boundary

    def covers_window(section):
        scope = section.get('scope', {})
        first, last = scope.get('begin_cpu_stamp'), scope.get('end_cpu_stamp_exclusive')
        return (first is None or first <= begin) and (last is None or end <= last)

    if memory.get('status') == 'available' and covers_window(memory):
        requests = metric('AME read requests', 'requests/cycle')
        writes = metric('AME write payload', 'B/cycle')
        for tx in memory.get('transactions', []):
            if tx['kind'] == 'read':
                record(requests, tx['request_cpu_stamp'])
            elif tx['kind'] == 'write':
                record(writes, tx['request_cpu_stamp'], tx['write_payload_bytes'])
    returns = memory.get('read_returns', {})
    if returns.get('status') == 'available' and covers_window(memory):
        payload = metric('AME accepted read payload', 'B/cycle')
        for beat in returns['accepted_in_interval']:
            record(payload, beat['cpu_stamp'], beat['payload_bytes'])
        blocked = metric('AME backpressured return channels', 'channel-cycles/cycle')
        for beat in returns.get('backpressured_in_interval', []):
            record(blocked, beat['cpu_stamp'])
    cpu = memory.get('cpu', {})
    if cpu.get('status') == 'available' and covers_window(cpu):
        for label, key in [('LSU read attempts','requests'), ('PMA store events','store_events'),
                           ('Store buffer completions','sbuffer_events')]:
            values = metric(label, 'events/cycle')
            for event in cpu[key]:
                record(values, event['cpu_stamp'])
        scalar = metric('Scalar demand read enabled bytes', 'B/cycle')
        rvv = metric('RVV demand read enabled bytes', 'B/cycle')
        for req in cpu['requests']:
            flags = req.get('flags') or {}
            if req['metadata_valid'] and not flags['prefetch'] and flags['has_rob_entry']:
                if not flags['is_vector'] or flags['vector_active']:
                    record(rvv if flags['is_vector'] else scalar, req['cpu_stamp'], req['enabled_bytes'])
        stores = metric('PMA known store bytes', 'B/cycle')
        for event in cpu['store_events']:
            if event['enabled_bytes'] is not None:
                record(stores, event['cpu_stamp'], event['enabled_bytes'])
    return {'source':'Timestamped trace', 'clock':'CPU cycles', 'period':period,
            'begin':edges[:-1], 'end':edges[1:], 'series':series}


def rolling_samples(database):
    """Read fixed-cycle rolling counters independently of instruction-triggered counters."""
    groups = {}
    pattern = re.compile(r'(ipc|ipc_futype_\w+|xsai_(?:issue_slot_fires|issue_active|exec_stall_cycle|memstall_(?:store|l[123]miss)))_rolling_(\d+)')
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            match = pattern.fullmatch(table)
            if not match:
                continue
            points = list(db.execute(f'SELECT XAXISPT,YAXISPT FROM "{table}" ORDER BY XAXISPT'))
            if not points:
                continue
            # These particular RTL observers emit one completed interval every 1000 cycles.
            # A missing row leaves a gap; its successor still describes exactly 1000 cycles.
            ends = tuple(x for x,_ in points)
            if any(type(x) is not int or x < 1000 or x%1000 for x in ends) or len(set(ends)) != len(ends):
                raise ValueError('Invalid 1000-cycle endpoints in '+table)
            if any(type(v) is not int or v<0 for _,v in points):
                raise ValueError('Invalid event count in '+table)
            name, hart = match.groups()
            group = groups.setdefault((hart, ends), {'source':'RTL rolling counters', 'hart':int(hart),
                'clock':'Core cycles since sampler reset', 'period':1000, 'begin':[x-1000 for x in ends],
                'end':list(ends), 'series':[]})
            unit = 'entries/cycle' if name.startswith('ipc_futype_') else 'cycles/cycle'
            if name == 'ipc':
                unit = 'instructions/cycle'
            if name == 'xsai_issue_slot_fires':
                unit = 'micro-ops/cycle'
            label = {'ipc':'Retired instructions', 'xsai_issue_slot_fires':'Issued micro-ops',
                     'xsai_issue_active':'Issue-active cycles', 'xsai_exec_stall_cycle':'Cycles issuing fewer than four micro-ops',
                     'xsai_memstall_store':'Store stall predicate'}.get(name)
            if label is None:
                label = (name.removeprefix('xsai_memstall_').upper()+' stall predicate'
                         if name.startswith('xsai_') else 'Retired '+name.removeprefix('ipc_futype_')+' entries')
            group['series'].append({'name':label, 'unit':unit, 'counts':[v for _,v in points], 'table':table})
    return list(groups.values())


def dispatch_samples(database):
    """Use logger cycle stamps for the instruction-triggered dispatch counters."""
    groups = {}
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            match = re.fullmatch(r'td_(\w+)_rolling_(\d+)', table)
            if not match:
                continue
            reason, hart = match.groups()
            rows = db.execute(f'SELECT STAMP,XAXISPT,YAXISPT FROM "{table}" ORDER BY ID')
            intervals, counts = [], []
            previous = None
            for stamp, credit, slots in rows:
                if min(stamp, credit, slots) < 0:
                    raise ValueError('Negative dispatch observation in '+table)
                if previous is not None:
                    start, prev_credit = previous
                    if stamp <= start or credit <= prev_credit:
                        raise ValueError('Nonmonotonic dispatch observation in '+table)
                    # The trigger retains a small superscalar retirement overshoot.
                    # A jump of two quanta or more indicates a missing observation.
                    if 1000 <= credit - prev_credit < 2000:
                        intervals.append((start, stamp))
                        counts.append(slots)
                previous = stamp, credit
            if intervals:
                group = groups.setdefault((hart, tuple(intervals)), {
                    'source': 'Dispatch slots', 'hart': int(hart), 'clock': 'Dispatch logger cycles',
                    'trigger': '1,000 retired instructions', 'begin': [a for a,b in intervals],
                    'end': [b for a,b in intervals], 'series': []})
                group['series'].append({'name': reason, 'table': table, 'counts': counts, 'unit': 'slots/cycle'})
    return list(groups.values())


def tilelink_samples(database, period=1000):
    """Keep each observed TileLink interface on its own logger clock."""
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'TLAEvent','TLDEvent'} <= names:
            return []
        groups = []
        for site, first, last in db.execute('SELECT SITE,MIN(STAMP),MAX(STAMP) FROM TLAEvent GROUP BY SITE'):
            if not re.fullmatch(r'TLA_near_cute_channel\d+', site or ''):
                continue
            # Get and Put share the A-channel clock; restrict coverage to recorded edges.
            step = max(period, (last-first+4096)//4096)
            begins = list(range(first, last+1, step))
            gets, writes = [0]*len(begins), [0]*len(begins)
            for stamp, opcode, mask in db.execute('SELECT STAMP,OPCODE,MASK FROM TLAEvent WHERE SITE=?', (site,)):
                index = (stamp-first)//step
                if opcode == 4:
                    gets[index] += 1
                elif opcode in (0, 1):
                    writes[index] += (mask & ((1<<64)-1)).bit_count()
            groups.append({'source': site.removeprefix('TLA_').replace('_',' ')+' (TileLink A)',
                           'clock':'Interface logger cycles', 'period':step, 'begin':begins,
                           'end':[*begins[1:],last+1], 'series':[
                               {'name':'Accepted Get requests', 'unit':'requests/cycle', 'counts':gets},
                               {'name':'Accepted Put enabled bytes', 'unit':'B/cycle', 'counts':writes}]})
        return groups


def retirement_triggered_samples(database):
    """Use the CPI logger's cycle count and remove carried retirement credits."""
    groups = []
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            match = re.fullmatch(r'cpi_rolling_(\d+)', table)
            if not match:
                continue
            begins, ends, counts = [], [], []
            prev_credit, prev_carry, prev_stamp = 0, 0, None
            for stamp, credit, cycles in db.execute(f'SELECT STAMP,XAXISPT,YAXISPT FROM "{table}" ORDER BY ID'):
                carry = credit - prev_credit - 1000
                if cycles <= 0 or stamp < cycles or (prev_stamp is not None and stamp <= prev_stamp):
                    raise ValueError('Invalid CPI sample in '+table)
                if 0 <= carry < 1000 and prev_carry is not None:
                    if prev_stamp is not None and stamp-cycles != prev_stamp:
                        raise ValueError('CPI logger clock discontinuity in '+table)
                    begins.append(stamp-cycles)
                    ends.append(stamp)
                    counts.append(1000+carry-prev_carry)
                prev_stamp, prev_credit = stamp, credit
                prev_carry = carry if 0 <= carry < 1000 else None
            if counts:
                groups.append({'source':'Retirement-triggered IPC', 'clock':'ROB logger cycles',
                               'hart':int(match.group(1)), 'trigger':'1,000 retired instructions',
                               'begin':begins, 'end':ends, 'series':[
                                   {'name':'Retired instructions', 'unit':'instructions/cycle',
                                    'counts':counts, 'table':table}]})
    return groups


def compare_retirements(database, clock, bounds, pcmap):
    """Pair the ROB latch with independent lifetime commits for complete ROI windows."""
    if not clock:
        return None
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        windows = []
        for stamp, count in db.execute('SELECT STAMP,YAXISPT FROM ipc_rolling_0 ORDER BY ID'):
            # The ROB feeds the sampler with last cycle's registered commit count.
            end = stamp + clock['offset'] - 1
            if bounds[0] <= end-1000 and end <= bounds[1]:
                windows.append((end-1000,end,count))
        if not windows:
            return None
        starts = {begin:i for i,(begin,_,_) in enumerate(windows)}
        first = windows[0][0]
        cpu, rvv = [0]*len(windows), [0]*len(windows)
        for pc, tick in db.execute('''SELECT PC,MAX(AtCommit) FROM LifeTimeCommitTrace
            WHERE AtCommit > 0 GROUP BY SN,PC HAVING MAX(AtCommit)>=? AND MAX(AtCommit)<?''',
                                   (first,windows[-1][1])):
            index = starts.get(first+(tick-first)//1000*1000)
            if index is not None:
                cpu[index] += 1
                if pcmap.get(pc,{}).get('instruction','').startswith('v'):
                    rvv[index] += 1
    hardware = [count for _,_,count in windows]
    return {'source':'Retirement comparison', 'hart':0, 'clock':'CPU cycles',
            'period':1000, 'begin':[begin for begin,_,_ in windows], 'end':[end for _,end,_ in windows],
            'validation':{'windows':len(cpu), 'exact':sum(x==y for x,y in zip(cpu,hardware)),
                          'max_absolute_difference':max(abs(x-y) for x,y in zip(cpu,hardware)),
                          'registered_delay_cycles':1, 'observed_clock_offset':clock['offset']},
            'series':[{'name':name,'counts':counts,'unit':'instructions/cycle'} for name,counts in [
                ('ROB retired instructions',hardware), ('Lifetime retired instructions',cpu),
                ('Lifetime RVV instructions',rvv)]]}


def invocation_samples(database, clocks, bounds, sn_bounds, pcmap, tasks, memory, issue_slots):
    """Correlate complete issue-sampler windows to the other same-run observers."""
    issue = clocks.get('issue')
    if not issue:
        return None
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        rows = db.execute('SELECT STAMP FROM xsai_issue_active_rolling_0 ORDER BY ID')
        stamps = [stamp for stamp, in rows if bounds[0] <= stamp+issue['offset']-1000
                  and stamp+issue['offset'] <= bounds[1]]
        if not stamps or len(stamps)>4096 or any(b-a!=1000 for a,b in zip(stamps,stamps[1:])):
            return None
        begin, end = stamps[0]+issue['offset']-1000, stamps[-1]+issue['offset']
        # Match the hardware issue counter intervals for this correlated group.
        group = trace_samples(database,(begin,end),sn_bounds,pcmap,tasks,memory,period=1000)
        group.update(source='Invocation activity', clock='Aligned CPU cycles', hart=0)
        table_labels = {'issue_active':'Issue-active cycles','issue_slot_fires':'Issued micro-ops',
                        'exec_stall_cycle':'Cycles issuing fewer than four micro-ops',
                        'memstall_store':'Store stall predicate', 'memstall_l1miss':'L1 miss stall predicate',
                        'memstall_l2miss':'L2 miss stall predicate','memstall_l3miss':'L3 miss stall predicate'}
        for name, label in table_labels.items():
            table = f'xsai_{name}_rolling_0'
            rows = db.execute(f'SELECT STAMP,YAXISPT FROM {table} WHERE STAMP BETWEEN ? AND ? ORDER BY STAMP',
                              (stamps[0],stamps[-1])).fetchall()
            if [stamp for stamp,_ in rows]!=stamps:
                continue
            metric = {'name':label, 'unit':'cycles/cycle','counts':[count for _,count in rows],'table':table}
            if name=='issue_slot_fires':
                metric['unit']='micro-ops/cycle'
                if issue_slots:
                    metric['capacity_per_cycle']=issue_slots
                    metric['capacity_basis']='Issue ports in the generated DataPath'
            group['series'].append(metric)
        tl = clocks.get('tilelink')
        if tl:
            gets, puts = [0]*len(stamps), [0]*len(stamps)
            for site,stamp,opcode,mask in db.execute('''SELECT SITE,STAMP,OPCODE,MASK FROM TLAEvent
                    WHERE STAMP>=? AND STAMP<?''',(begin-tl['offset'],end-tl['offset'])):
                if re.fullmatch(r'TLA_near_cute_channel\d+', site or ''):
                    index = (stamp+tl['offset']-begin)//1000
                    if opcode == 4:
                        gets[index] += 1
                    elif opcode in (0,1):
                        puts[index] += (mask & ((1<<64)-1)).bit_count()
            group['series'].extend([{'name':'CUTE TileLink Get requests','unit':'requests/cycle','counts':gets},
                                    {'name':'CUTE TileLink Put enabled bytes','unit':'B/cycle','counts':puts}])
    return group
