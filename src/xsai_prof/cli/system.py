"""Offline System view."""
import json
from pathlib import Path
from xsai_prof.analysis.system.reader import read


def parser(view):
    view.description = 'Read the recorded System call timeline offline'
    view.epilog = 'Use --format json for half-open intervals and per-lane summaries.'
    view.set_defaults(profile_command='sys-view')
    view.add_argument('report', type=Path)
    view.add_argument('--format', choices=['text', 'json'], default='text')
    view.add_argument('-o', '--output', type=Path, help='Write a System HTML with an adjacent -operator.html page, or a ZIP with both pages')


def _display(value):
    return '—' if value is None else value


def dispatch(args):
    result = read(args.report)
    if args.output:
        from xsai_prof.storage.native_report import write_html
        target = write_html(args.report, args.output, system=True)
        result['output'] = str(target)
        if target.suffix.lower() == '.html':
            result['operator_html'] = str(target.with_name(target.stem + '-operator.html'))
    if args.format == 'json':
        print(json.dumps(result))
        return
    if not result['lanes']:
        print('No guest calls or ranges recorded. Collect a trace to inspect calls.')
    for lane in result['lanes']:
        print(lane['clock_domain'], 'run', lane['run_id'] or '—',
              'hart', _display(lane['hart']),
              'thread', _display(lane['thread']))
        print('Calls', lane['count'], 'incomplete', lane['incomplete'], 'span', _display(lane['span']), 'union', _display(lane['union']))
        for index in lane['events']:
            e = result['events'][index]
            end = _display(e['end_exclusive'])
            print('  '*e.get('depth', 0) + e['name'], f"[{e['begin']}, {end})")
