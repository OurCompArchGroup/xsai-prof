"""CUTE lifecycle and observed register constraints, using stable sequence IDs.

XSAI-Prof pairs task events and applies TaskController register hazard rules.
"""
from collections import Counter, defaultdict
from pathlib import Path
import sqlite3

from xsai_prof.analysis.operator.rtl.ame_activity import activity

TABLES = {'Load': ('CUTELoadEvent', 1, 2), 'Compute': ('CUTEComputeEvent', 0, 3),
          'Store': ('CUTEStoreEvent', 0, 1)}


def fifo_instances(rows, issue_type, finish_type):
    """Split one FIFO slot at completions only when each lifetime is unambiguous."""
    result, current = [], []
    seen = set()
    for row in rows:
        phase = row['EVENTTYPE']
        if type(phase) is not int or phase in seen or (phase != issue_type and phase != 0 and issue_type not in seen):
            return None
        current.append(row)
        seen.add(phase)
        if phase == finish_type:
            result.append(current)
            current, seen = [], set()
    if current:
        result.append(current)
    return result


def read_database(path):
    nodes, issues, releases, inventory = [], [], [], {}
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        conn.row_factory = sqlite3.Row
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for kind, (table, issue_type, finish_type) in TABLES.items():
            entry = {'status': 'missing', 'rows': None, 'events': {}}
            inventory[table] = entry
            if table not in tables:
                issues.append({'table': table, 'reason': 'Missing table'})
                continue
            cols = {r[1] for r in conn.execute(f'PRAGMA table_info({table})')}
            has_sequence = 'SEQID' in cols
            instance_key = 'SEQID' if has_sequence else 'FIFOIDX'
            needed = {'ID', instance_key, 'STAMP', 'EVENTTYPE', 'SITE'} | ({'AREG', 'BREG', 'CREG'} if kind == 'Compute' else {'REGID', 'ISACC'} | ({'NEEDMASK'} if kind == 'Load' else set()))
            if not needed <= cols:
                entry['status'] = 'invalid'
                issues.append({'table': table, 'reason': 'Missing columns', 'columns': sorted(needed-cols)})
                continue
            counts = Counter()
            groups = defaultdict(list)
            for row in conn.execute(f'SELECT * FROM {table} ORDER BY STAMP,ID'):
                counts[str(row['SITE'])] += 1
                groups[row[instance_key]].append(dict(row))
            entry.update(status='available', rows=sum(counts.values()), events=dict(counts))
            instances = []
            for key, rows in groups.items():
                if has_sequence:
                    instances.append((key, rows))
                else:
                    batches = fifo_instances(rows, issue_type, finish_type)
                    if batches is None or type(key) is not int:
                        issues.append({'table': table, 'fifo': key, 'reason': 'Ambiguous FIFO slot lifetime'})
                    else:
                        instances.extend((None, batch) for batch in batches)
            for seq, rows in instances:
                phases = defaultdict(list)
                if (has_sequence and type(seq) is not int) or any(type(r['STAMP']) is not int or r['STAMP'] < 0 or
                                               type(r['EVENTTYPE']) is not int or not isinstance(r['SITE'], str)
                                               for r in rows):
                    issues.append({'table': table, 'seq_id': seq, 'reason': 'Invalid event fields'})
                    continue
                for row in rows:
                    phases[row['EVENTTYPE']].append(row)
                issue = phases[issue_type]
                if len(issue) != 1 or any(len(v) != 1 for v in phases.values()):
                    issues.append({'table': table, 'seq_id': seq, 'reason': 'Ambiguous or missing issue/phase'})
                    continue
                row = issue[0]; start = row['STAMP']
                finish = phases.get(finish_type, [])
                end = finish[0]['STAMP'] if finish else None
                if end is not None and end < start:
                    issues.append({'table': table, 'seq_id': seq, 'reason': 'Finish precedes issue'})
                    continue
                if any(r['STAMP'] < start for r in rows if r['EVENTTYPE'] != 0 or kind != 'Load') or (end is not None and any(r['STAMP'] > end for r in rows)):
                    issues.append({'table': table, 'seq_id': seq, 'reason': 'Phase outside instruction interval'})
                    continue
                operands = needed - {'ID', instance_key, 'STAMP', 'EVENTTYPE', 'SITE'}
                if any(type(row[key]) is not int for key in operands):
                    issues.append({'table': table, 'seq_id': seq, 'reason': 'Invalid register or mask'})
                    continue
                reads, writes = {}, []
                if kind == 'Compute':
                    lane = 'TE'
                    for field, phase in [('AREG', 1), ('BREG', 2)]:
                        stamp = phases.get(phase, [])
                        reads.setdefault('AB'+str(row[field]), []).append(stamp[0]['STAMP'] if stamp else None)
                    reads['C'+str(row['CREG'])] = [end]
                    writes = ['C'+str(row['CREG'])]
                else:
                    reg = ('C' if row['ISACC'] else 'AB') + str(row['REGID'])
                    lane = ('CML-load' if row['ISACC'] else 'AML' if row.get('NEEDMASK', 0)&1 else 'BML') if kind == 'Load' else 'CML-store' if row['ISACC'] else 'AB-store'
                    if kind == 'Load':
                        writes = [reg]
                    else:
                        reads[reg] = [end]
                instance = str(seq) if has_sequence else f"fifo{row['FIFOIDX']}:{row['ID']}"
                nodes.append({'id': f'{kind}:{instance}', 'kind': kind, 'seq_id': seq,
                    'lane': lane, 'issue': start, 'finish': end, 'reads': reads, 'writes': writes,
                    'issue_fields': {key: row[key] for key in ('FIFOIDX', 'SLOTID', 'MTILEM', 'MTILEN', 'MTILEK',
                        'ROW', 'COLUMN', 'ISFP', 'ISMMA', 'TRANSPOSE', 'NEEDMASK') if key in row},
                    'phases': [{'site': r['SITE'], 'event_type': r['EVENTTYPE'], 'stamp': r['STAMP']} for r in rows],
                    'status': 'available' if end is not None else 'partial'})
        if 'CUTEReleaseEvent' in tables:
            columns = {r[1] for r in conn.execute('PRAGMA table_info(CUTEReleaseEvent)')}
            if {'EVENTTYPE', 'STAMP'} <= columns:
                distribution = dict(conn.execute('SELECT EVENTTYPE, COUNT(*) FROM CUTEReleaseEvent GROUP BY EVENTTYPE'))
                inventory['CUTEReleaseEvent'] = {'status': 'available', 'rows': sum(distribution.values()),
                                                  'events': distribution}
                for release in conn.execute('SELECT STAMP FROM CUTEReleaseEvent WHERE EVENTTYPE=0 ORDER BY STAMP'):
                    if type(release['STAMP']) is int and release['STAMP'] >= 0:
                        releases.append(release)
                    else:
                        issues.append({'table': 'CUTEReleaseEvent', 'reason': 'Invalid release timestamp'})
            else:
                inventory['CUTEReleaseEvent'] = {'status': 'invalid', 'rows': None, 'events': {}}
                issues.append({'table': 'CUTEReleaseEvent', 'reason': 'Missing STAMP or EVENTTYPE'})
        else:
            inventory['CUTEReleaseEvent'] = {'status': 'optional table absent', 'rows': None, 'events': {}}
    return nodes, issues, releases, inventory


def constraints(nodes):
    writers, readers, edges, unresolved = {}, defaultdict(list), [], []
    def edge(src, dst, kind, reg, ready):
        edges.append({'src': src['id'], 'dst': dst['id'], 'type': kind, 'register': reg,
                      'ready': ready, 'slack': dst['issue']-ready if ready is not None else None,
                      'status': 'unresolved' if ready is None else 'consistent' if ready <= dst['issue'] else 'timing-conflict'})
    # SEQID follows allocation order; issue order can differ under oldest-ready issue.
    for node in sorted(nodes, key=lambda n: n['seq_id']):
        for reg in node['reads']:
            if reg in writers:
                edge(writers[reg], node, 'setup', reg, writers[reg]['finish'])
            else:
                unresolved.append({'node': node['id'], 'register': reg, 'reason': 'Producer outside observed events'})
        for reg in node['writes']:
            if reg in writers and reg not in node['reads']:
                edge(writers[reg], node, 'overwrite', reg, writers[reg]['finish'])
            for reader, ready in readers[reg]:
                edge(reader, node, 'hold', reg, ready)
            readers[reg] = []
            writers[reg] = node
        for reg, stamps in node['reads'].items():
            # A read-modify-write is represented by its writer completion.
            if reg not in node['writes']:
                readers[reg].append((node, max(stamps) if all(s is not None for s in stamps) else None))
    latest = {}
    for item in edges:
        if item['ready'] is not None:
            dst = item['dst']
            latest[dst] = max(item['ready'], latest.get(dst, item['ready']))
    for item in edges:
        item['latest_observed'] = item['ready'] is not None and item['ready'] == latest[item['dst']]
    return edges, unresolved


def dense_int8_estimate(nodes, span, issues):
    """Logical issued work assuming dense INT8 operands and INT32 accumulators."""
    result = {'assumption': 'Dense INT8 A/B, INT32 C; two integer operations per MAC. '
              'MTILEK is the INT8 reduction extent in this event layout. '
              'Payload is the logical tile size, independent of bus traffic.',
              'status': 'unavailable', 'span_cycles': span, 'integer_ops': None,
              'load_payload_bytes': None, 'store_payload_bytes': None,
              'ops_per_cycle': None, 'payload_bytes_per_cycle': None}
    if not nodes or issues or not span:
        return result
    ops, loads, stores = 0, 0, 0
    for node in nodes:
        fields = node['issue_fields']
        if node['kind'] == 'Compute':
            dims = [fields.get(key) for key in ('MTILEM', 'MTILEN', 'MTILEK')]
            if fields.get('ISFP') != 0 or fields.get('ISMMA') != 1 or any(type(v) is not int or v < 0 for v in dims):
                return result
            m, n, k = dims
            ops += 2 * m * n * k
        else:
            rows, cols = fields.get('ROW'), fields.get('COLUMN')
            if any(type(v) is not int or v < 0 for v in (rows, cols)):
                return result
            if node['kind'] == 'Load':
                mask = fields.get('NEEDMASK')
                if mask not in (1, 2, 4):
                    return result
                loads += rows * cols * (4 if mask == 4 else 1)
            else:
                stores += rows * cols * (4 if node['lane'] == 'CML-store' else 1)
    result.update(status='estimated', integer_ops=ops, load_payload_bytes=loads,
                  store_payload_bytes=stores, ops_per_cycle=ops / span,
                  payload_bytes_per_cycle=(loads + stores) / span)
    return result


def analyze_database(path, scope='whole captured CUTE trace'):
    nodes, issues, releases, inventory = read_database(path)
    seen = set()
    ambiguous = set()
    for node in nodes:
        if node['seq_id'] is None:
            continue
        if node['seq_id'] in seen:
            ambiguous.add(node['seq_id'])
        seen.add(node['seq_id'])
    if ambiguous:
        issues.append({'reason': 'Sequence IDs reused across instruction kinds; allocation order unresolved', 'seq_ids': sorted(ambiguous)})
    ordered = not ambiguous and all(n['seq_id'] is not None for n in nodes)
    edges, unresolved = constraints(nodes) if ordered else ([], [])
    segments = []
    lower = None
    for release in releases:
        end = release['STAMP']
        selected = [n for n in nodes if (lower is None or n['issue'] > lower) and n['issue'] <= end]
        if selected:
            segments.append({'id': len(segments)+1, 'begin': min(n['issue'] for n in selected),
                             'end': end, 'nodes': [n['id'] for n in selected], 'approximate': True})
        lower = end
    groups = defaultdict(list)
    for node in nodes:
        groups[node['lane']].append(node)
    # The denominator includes idle gaps and is expressed in the CUTE clock.
    begin = min((n['issue'] for n in nodes), default=None)
    end = max((p['stamp'] for n in nodes for p in n['phases']), default=None)
    span = end - begin if begin is not None else None

    def statistics(tasks):
        intervals = [(n['issue'], n['finish']) for n in tasks if n['finish'] is not None]
        lengths = [stop - start for start, stop in intervals]
        measured = activity(intervals)
        busy = measured['task_interval_union_cycles']
        return {**measured, 'observed_busy_union_cycles': busy,
                'complete_tasks': len(intervals), 'incomplete_tasks': len(tasks) - len(intervals),
                'active_percent': 100 * busy / span if span and intervals else None,
                'min_duration': min(lengths, default=None), 'max_duration': max(lengths, default=None),
                'mean_duration': sum(lengths) / len(lengths) if lengths else None}

    lanes = {lane: statistics(tasks) for lane, tasks in sorted(groups.items())}
    summary = {**statistics(nodes), 'begin': begin, 'end': end, 'span_cycles': span}
    if not nodes and issues:
        summary = dict.fromkeys(summary)
    if not nodes:
        status = 'unavailable'
    elif issues or not ordered or any(n['finish'] is None or any(None in times for times in n['reads'].values()) for n in nodes):
        status = 'partial'
    else:
        status = 'available'
    return {'schema': 'xsai-prof.cute-dependencies/v1', 'status': status,
            'dependency_order': 'allocation sequence' if ordered and nodes else 'unavailable',
            'tables': inventory, 'activity': summary, 'int8_estimate': dense_int8_estimate(nodes, span, issues),
            'scope': scope, 'clock_domain': 'cute', 'nodes': nodes, 'edges': edges,
            'unresolved': unresolved, 'issues': issues, 'segments': segments, 'lanes': lanes,
            'semantics': 'Observed register constraints in allocation order. Operand overwrite uses read completion; task intervals and release-delimited segments retain the captured CUTE scope. Resource arbitration is not reconstructed.',
            'reference': 'XSAI TaskController waitComplete/waitReadA/waitReadB rules'}
