"""Bounded timeline summaries computed before instruction/event display limits."""
from collections import Counter, defaultdict
from pathlib import Path
import sqlite3


def component_activity(database, pcmap, bounds, sn_bounds, tasks, memory_events=(), memory_sources=()):
    """Tasks use aligned CPU timestamps; None denotes an unavailable common clock."""
    start, stop = bounds
    if stop <= start:
        return None
    selection = [('Measured range', start, stop)]
    visible = sorted((t for t in tasks or [] if t['end'] > start and t['begin'] < stop),
                     key=lambda t: (t['begin'], t['end']))
    last = None
    gaps = []
    for task in visible:
        if last and task['begin'] > last['end']:
            gaps.append((task['begin']-last['end'],last,task))
        if last is None or task['end'] > last['end']:
            last = task
    if gaps:
        _, left, right = max(gaps, key=lambda item: item[0])
        selection.append((left['name']+' → '+right['name'], left['end'], right['begin']))
    windows = []
    query = '''SELECT PC, MAX(AtCommit) AS stamp FROM LifeTimeCommitTrace
               WHERE SN>? AND SN<? AND AtCommit BETWEEN ? AND ?
               GROUP BY SN,PC ORDER BY stamp,SN'''
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        for label,lo,hi in selection:
            bins = min(120, hi-lo)
            cpu, rvv = [0]*bins, [0]*bins
            functions = defaultdict(lambda: [0]*bins)
            pcs = defaultdict(Counter)
            last = lo
            for pc, stamp in db.execute(query, (*sn_bounds,lo,hi)):
                p = pcmap.get(pc, {})
                name = p.get('function') or 'Unresolved PC'
                slot = min(bins-1,(stamp-lo)*bins//(hi-lo))
                cpu[slot] += 1
                vector = p.get('instruction','').startswith('v')
                rvv[slot] += int(vector)
                pcs[name][pc] += 1
                values = functions[name]
                # Charge each inter-retirement interval to the following PC.
                while last < stamp:
                    index = (last-lo)*bins//(hi-lo)
                    boundary = lo+((index+1)*(hi-lo)+bins-1)//bins
                    finish = min(boundary,stamp)
                    values[index] += finish-last
                    last = finish
            fn = []
            for name, values in functions.items():
                instructions = []
                for pc,count in pcs[name].most_common():
                    p = pcmap.get(pc,{})
                    instructions.append([hex(pc),p.get('instruction','unknown'),count])
                fn.append(dict(name=name,cycles=sum(values),bins=values,pcs=instructions))
            windows.append(dict(label=label,begin=lo,end=hi,cpu=cpu,rvv=rvv,
                functions=sorted(fn,key=lambda f:-f['cycles']),trailing=hi-last,
                tasks=[t for t in visible if t['begin']<hi and t['end']>lo],
                memory={name:[0]*bins for name in memory_sources}))
    for name,stamp in memory_events:
        for w in windows:
            if w['begin'] <= stamp <= w['end']:
                bins = len(w['cpu'])
                i = min(bins-1,(stamp-w['begin'])*bins//(w['end']-w['begin']))
                w['memory'][name][i] += 1
    return {'clock':'CPU cycles','cute_aligned':tasks is not None,'windows':windows}
