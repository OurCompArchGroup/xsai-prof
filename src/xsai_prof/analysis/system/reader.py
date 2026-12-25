"""Normalize recorded guest calls and ranges without aligning unrelated clocks."""
from dataclasses import asdict

from xsai_prof.common.events import Event
from .summary import summarize


def read(path):
    from xsai_prof.storage.native_report import document
    return document(path, 'analysis')['system']


def from_analysis(data):
    trace = next((x for x in data.get('report_inputs', []) if x['mode'] == 'trace'), {})
    timeline = data.get('timeline') or {}
    capture = data.get('capture_id') or trace.get('manifest_sha256')
    events = []

    def event(row, key, parent, kind, name, begin, end, source):
        return Event(row.get('capture_id', capture),
                     row.get('run_id', trace.get('run_id', trace.get('manifest_sha256'))),
                     row.get('clock_domain', 'CPU cycles'), row.get('hart', trace.get('hart')),
                     row.get('thread', trace.get('thread')), row.get('event_id', key), parent, kind, name, begin, end, source)

    calls = (data.get('instruction_navigation') or {}).get('calls', [])
    for i, row in enumerate(calls):
        parent = row.get('parent')
        if parent is not None and (type(parent) is not int or not 0 <= parent < i):
            raise ValueError('Invalid guest call parent')
        end = row.get('end')
        if end is not None and (type(end) is not int or type(row['begin']) is not int or end < row['begin']):
            raise ValueError('Invalid guest return cycle')
        item = event(row, 'call:' + str(row.get('begin_sn', i)),
                     events[parent]['event_id'] if parent is not None else None,
                     'call', row['callee'], row['begin'], None if end is None else end + 1,
                     'instruction_navigation.calls')
        if parent is not None and any(events[parent][k] != getattr(item, k)
                                      for k in ('capture_id', 'run_id', 'clock_domain', 'hart', 'thread')):
            raise ValueError('Call parent belongs to a different execution lane')
        events.append(dict(asdict(item), duration=item.duration, index=i,
                           depth=row.get('depth', 0), begin_sn=row.get('begin_sn'), end_sn=row.get('end_sn')))
    for i, row in enumerate((data.get('ranges') or {}).get('events', [])):
        item = event(row, f'range:{i}', row.get('parent_id'), row['kind'], row.get('name') or row['kind'],
                     row['begin_commit'], row.get('end_commit'), 'ranges.events')
        events.append(dict(asdict(item), duration=item.duration, index=i))
    samples = [{'clock_domain': g.get('clock'), 'pass_id': g.get('pass_id'), 'hart': g.get('hart'),
                'period': g.get('period'), 'windows': len(g['begin']), 'source': g.get('source'),
                'begin': g['begin'][0] if g['begin'] else None,
                'end_exclusive': g['end'][-1] if g['end'] else None} for g in timeline.get('sampling', [])]
    activity = timeline.get('component_activity') or {}
    return {'schema': 'xsai-prof.system/v1', 'events': events, 'lanes': summarize(events),
            'sampling': samples, 'activity_clock': activity.get('clock'),
            'windows': [{k: w.get(k) for k in ('label', 'begin', 'end')} for w in activity.get('windows', [])]}
