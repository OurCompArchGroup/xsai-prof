"""Inspect a CUTE event database without a collection bundle."""
from pathlib import Path

from xsai_prof.analysis.operator.rtl.cute import analyze_database
from xsai_prof.cli import output
from xsai_prof.ui.workbench import cute_html


def add_parser(commands):
    parser = commands.add_parser('cute', help='Inspect CUTE events in a ChiselDB database')
    parser.add_argument('database', type=Path)
    parser.add_argument('--view', choices=('summary', 'tables', 'units', 'lifecycle', 'dependencies', 'segments', 'estimate'))
    parser.add_argument('--format', choices=('text', 'csv', 'json', 'html'), default='text')
    parser.add_argument('-o', '--output', type=Path, help='New output file (default: stdout)')


def rows_for(data, view):
    if view == 'estimate':
        estimate = data['int8_estimate']
        return list(estimate), [estimate]
    if view == 'tables':
        return ['table', 'status', 'rows', 'events'], [
            {'table': name, **info} for name, info in data['tables'].items()]
    if view == 'lifecycle':
        columns = ['cycle', 'instruction', 'unit', 'phase', 'cycles_from_issue']
        rows = [{'cycle': p['stamp'], 'instruction': n['id'], 'unit': n['lane'],
                 'phase': p['site'], 'cycles_from_issue': p['stamp'] - n['issue']}
                for n in data['nodes'] for p in n['phases']]
        return columns, sorted(rows, key=lambda r: r['cycle'])
    if view == 'units':
        columns = ['unit', 'instruction', 'issue', 'finish', 'duration_cycles', 'status']
        return columns, [{'unit': n['lane'], 'instruction': n['id'], 'issue': n['issue'],
                          'finish': n['finish'], 'status': n['status'],
                          'duration_cycles': n['finish'] - n['issue'] if n['finish'] is not None else None}
                         for n in sorted(data['nodes'], key=lambda n: n['issue'])]
    if view == 'dependencies':
        return ['src', 'dst', 'type', 'register', 'ready', 'slack', 'status', 'latest_observed'], data['edges']
    if view == 'segments':
        return ['id', 'begin', 'end', 'nodes', 'approximate'], data['segments']
    return ['unit', 'complete_tasks', 'incomplete_tasks', 'observed_busy_union_cycles', 'active_percent',
            'overlap_cycles', 'peak_outstanding_task_intervals', 'first_peak_cycle',
            'min_duration', 'mean_duration', 'max_duration'], [
        {'unit': 'All', **data['activity']}, *({'unit': lane, **stats} for lane, stats in data['lanes'].items())]


def dispatch(args):
    data = analyze_database(args.database)
    view = args.view or 'summary'
    if args.format == 'html':
        text = cute_html(data, args.view or 'dependencies')
    else:
        columns, rows = rows_for(data, view)
        warnings = [f"{item.get('table', 'CUTE')}: {item['reason']}" for item in data['issues']]
        if view == 'dependencies' and data['nodes'] and data['dependency_order'] == 'unavailable':
            warnings.append('Allocation order unavailable for register dependency reconstruction.')
        result = {'status': data['status'], 'view': view, 'rows': rows, 'warnings': warnings}
        if args.format == 'json' and not args.view:
            result = data
        text = output.render(result, rows, columns, args.format)
    output.emit(text, args.output, protected=(args.database,))
    # Table checks also accept a valid, empty trace.
    return int(any(table['status'] in ('missing', 'invalid') for table in data['tables'].values())
               or (view == 'tables' and bool(data['issues'])))
