"""Aggregate closed calls once per execution lane, including overlapping returns."""
from collections import defaultdict


def _intervals(calls):
    closed = sorted((c['begin'], c['end_exclusive']) for c in calls if c['end_exclusive'] is not None)
    first = closed[0][0] if closed else None
    right = first
    total = 0
    for begin, end in closed:
        total += max(0, end - max(begin, right))
        right = max(end, right)
    return dict(count=len(calls), incomplete=len(calls) - len(closed), begin=first,
                end_exclusive=right, span=None if first is None else right - first,
                union=total if closed else None)


def summarize(events):
    lanes = {}
    for i, row in enumerate(events):
        identity = {k: row[k] for k in ('capture_id', 'run_id', 'clock_domain', 'hart', 'thread')}
        lane = lanes.setdefault(tuple(identity.values()), dict(identity, events=[]))
        lane['events'].append(i)
    for lane in lanes.values():
        calls = [events[i] for i in lane['events'] if events[i]['source'] == 'instruction_navigation.calls']
        grouped = defaultdict(list)
        for call in calls:
            grouped[call['name']].append(call)
        functions = []
        for name, rows in grouped.items():
            durations = [r['end_exclusive'] - r['begin'] for r in rows if r['end_exclusive'] is not None]
            functions.append(dict(name=name, **_intervals(rows), minimum=min(durations, default=None),
                                  maximum=max(durations, default=None)))
        lane.update(**_intervals(calls), counts={r['name']: r['count'] for r in functions}, functions=functions)
    return list(lanes.values())
