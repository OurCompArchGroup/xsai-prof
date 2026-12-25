"""Read-only selected views of verified reports for terminals and agents."""
from pathlib import Path
import json
import statistics
import webbrowser

from xsai_prof.cli import catalog
from xsai_prof.cli import output
from xsai_prof import reports as p
from xsai_prof.storage import native_report as native
from xsai_prof.collector.plan import names


def report_path(path):
    path = Path(path).resolve()
    if path.is_dir() and (path/'collection.json').is_file():
        return path/'report'
    return path


def load_profile(path, kda):
    path = report_path(path)
    if native.is_native(path):
        return native.document(path, 'profile'), path
    return p.verify_saved_report(path, kda)


def reference_manifest(report, path, kda):
    if native.is_native(path):
        return native.document(path, 'reference_manifest')
    return kda.load_run(report['inputs'][0]['run'])


def extract(value, parts, context=None):
    context = dict(context or {})
    if isinstance(value, dict):
        context.update({key: value[key] for key in ('op', 'function', 'pc', 'instruction') if key in value})
    if not parts:
        yield value, context
        return
    part, *rest = parts
    if part.endswith('[]'):
        for item in value.get(part[:-2], []) if isinstance(value, dict) else []:
            yield from extract(item, rest, context)
    elif isinstance(value, dict) and part in value:
        yield from extract(value[part], rest, context)


def view(report, directory, args, kda):
    sections = names(args.sections)
    metrics = names(args.metrics)
    p.require(not (set(sections) - catalog.SECTIONS.keys()), 'Unknown section; use query sections')
    registry = (native.document(directory, 'metrics') if native.is_native(directory)
                else catalog.catalog('metrics', report))['items']
    known = {row['name'] for row in registry}
    p.require(not (set(metrics) - known), 'Unsupported report metrics: ' + ', '.join(sorted(set(metrics)-known)))
    page_section = {'source': ['source'], 'hotspots': ['hotspots', 'rvv'], 'memory': ['memory'], 'sampling': ['sampling']}
    if args.page in page_section:
        p.require(not sections or set(sections) <= set(page_section[args.page]), 'Page and section filters conflict')
        sections = sections or page_section[args.page]
    selected = [row for row in registry if (not sections or row['section'] in sections) and
                (not metrics or row['name'] in metrics)]
    rows = []
    if args.page == 'comparison':
        p.require(args.baseline, 'Comparison page requires --baseline REPORT')
        baseline, base_dir = load_profile(args.baseline, kda)
        comparison = p.comparison_sections(baseline, report, reference_manifest(baseline, base_dir, kda),
                                          reference_manifest(report, directory, kda), kda)
        for row in comparison['performance']['measurements']:
            rows.append({'metric': 'cycles_per_call', 'section': 'performance', 'unit': 'cycles/call',
                'op': row['op'], 'baseline': statistics.median(row['baseline_cycles']),
                'candidate': statistics.median(row['candidate_cycles']),
                'value': statistics.median(row['candidate_cycles']), 'speedup': row['speedup'],
                'delta': statistics.median(row['candidate_cycles'])-statistics.median(row['baseline_cycles']),
                'status': 'available', 'reason': 'Medians of independent perf; speedup is baseline/candidate median.',
                'evidence': '/comparison/sections/performance'})
        for name, key in [('instructions_per_call', 'instret'), ('elements_per_cycle', 'elements_per_cycle')]:
            left = {m['op']: m for m in baseline['sections']['performance']['measurements']}
            for measurement in report['sections']['performance']['measurements']:
                lhs, rhs = left[measurement['op']].get(key, []), measurement.get(key, [])
                valid = bool(lhs and rhs) and all(type(v) in (int,float) for v in [*lhs,*rhs])
                a, b = (statistics.median(lhs),statistics.median(rhs)) if valid else (None,None)
                metric = next(r for r in registry if r['name']==name)
                rows.append({'metric':name,'section':'performance','unit':metric['unit'],'op':measurement['op'],
                    'baseline':a,'candidate':b,'value':b,'delta':b-a if valid else None,
                    'status':'available' if valid else 'unavailable','reason':metric['limitations'],
                    'evidence':'/comparison/sections/performance'})
        for counter in comparison.get('hpm',{}).get('counters',[]):
            resolved=counter['encoding_resolved']
            entry={'metric':'hpm_events_per_call','section':'hpm','unit':'selector-defined events/call',
                'context':'counter '+str(counter['counter']),
                'baseline':counter['baseline_per_call'] if resolved else None,
                'candidate':counter['candidate_per_call'] if resolved else None,
                'value':counter['candidate_per_call'] if resolved else None,'delta':counter['delta_per_call'],
                'status':'available' if resolved else 'unresolved','reason':'Only identical resolved RTL selectors are compared.',
                'evidence':'/comparison/sections/hpm'}
            rows.append(entry)
            dynamic='hpm.counter.'+str(counter['counter'])
            if dynamic in metrics:rows.append({**entry,'metric':dynamic})
        for function in comparison.get('trace',{}).get('functions',[]):
            a,b=function['baseline_retirement_cycles'],function['candidate_retirement_cycles']
            rows.append({'metric':'retirement_gap_cycles','section':'hotspots','unit':'cycles',
                'function':function['function'],'baseline':a,'candidate':b,'value':b,'delta':b-a,
                'status':'available','reason':'ROI retirement-gap attribution, not exclusive function time.',
                'evidence':'/comparison/sections/trace/functions'})
        mem = comparison.get('trace', {}).get('memory', {})
        for boundary, values in [('ame', mem.get('metrics', [])), ('cpu_rvv', mem.get('cpu', {}).get('metrics', []))]:
            for row in values:
                match = next((r for r in registry if r.get('json_path', '').endswith('.'+row['metric']) and r['section'] == 'memory' and
                    (('memory.cpu.' in r['json_path']) == (boundary == 'cpu_rvv'))), None)
                if match:
                    rows.append({'metric': match['name'], 'section': 'memory', 'unit': match['unit'],
                        'baseline': row['baseline'], 'candidate': row['candidate'], 'delta': row['delta'],
                        'value': row['candidate'], 'status': 'available' if row['delta'] is not None else 'unavailable',
                        'reason': match['limitations'], 'evidence': '/comparison/sections/trace/memory'})
        represented={row['metric'] for row in rows}
        for metric in selected:
            if metric['name'] not in represented:
                rows.append({'metric':metric['name'],'section':metric['section'],'unit':metric['unit'],
                    'value':None,'baseline':None,'candidate':None,'delta':None,'status':'unavailable',
                    'reason':'No comparable scalar evidence for this metric; inspect its details/source page.'})
        rows = [row for row in rows if (not sections or row['section'] in sections) and
                (not metrics or row['metric'] in metrics)]
    else:
        p.require(not args.baseline, '--baseline is used with --page comparison')
        sample_metrics = {m['name'] for m in selected if m['section']=='sampling' and m['status']=='available'}
        if sample_metrics:
            if native.is_native(directory):
                groups = native.document(directory, 'sampling')
            else:
                from xsai_prof.analysis.operator.timeline import timeline
                trace = report['sections']['trace']
                ranges = trace.get('ranges',{}).get('events',[])
                scoped = [e for e in ranges if e['kind']=='stage'] or ranges
                bounds = [min(e['begin_commit'] for e in scoped),max(e['end_commit'] for e in scoped)] if scoped else None
                groups = timeline(report,max_instructions=1,cpu_range=bounds)['sampling']
            aliases = {('Timestamped trace','CPU retired instructions'):'sampled_retirements',
                       ('RTL rolling counters','Retired instructions'):'rolling_retirements'}
            all_series = args.page=='sampling' and not metrics
            for group in groups:
                for item in group['series']:
                    name = aliases.get((group['source'],item['name']), item.get('table',item['name']))
                    if not all_series and name not in sample_metrics:
                        continue
                    event_id = item.get('event_id')
                    event = getattr(args, 'event', None)
                    if event and (event_id is None or (event.casefold() not in name.casefold() and
                            event.casefold() != f"{group['event_group']}/{event_id}".casefold())):
                        continue
                    for a,b,n in zip(group['begin'],group['end'],item['counts']):
                        cycle = getattr(args, 'cycle', None)
                        if cycle is not None and (group['clock'] not in ('CPU cycles','Aligned CPU cycles') or not a <= cycle < b):
                            continue
                        rows.append({'group':group.get('event_group'), 'event_id':event_id,
                                     'pass_id':group.get('pass_id'), 'boundary':item.get('boundary'),
                                     'section':'sampling','metric':name,'series':item['name'],'source':group['source'],
                                     'hart':group.get('hart'),'clock':group['clock'],'begin':a,'end_exclusive':b,
                                     'count':n,'unit':item['unit'],'value':n/(b-a),
                                     'status':'available','evidence':'analysis.timeline.sampling'})
        for metric in selected:
            if metric['name'] in sample_metrics or getattr(args, 'event', None) or getattr(args, 'cycle', None) is not None:
                continue
            path = metric.get('json_path')
            found = list(extract(report['sections'], path.split('.'))) if path else [(metric.get('value_per_call'), {})]
            if not found:
                found = [(None, {})]
            for value, context in found:
                status = metric['status']
                if status in ('unavailable', 'unresolved'):
                    value = None
                if value is None:
                    status = 'unavailable'
                rows.append({'metric': metric['name'], 'section': metric['section'], 'unit': metric['unit'],
                    **context, 'value': value, 'status': status,
                    'reason': metric.get('reason') or metric.get('limitations'), 'evidence': path})
    if args.function:
        rows = [row for row in rows if args.function.lower() in str(row.get('function', '')).lower()]
    if args.op:
        rows = [row for row in rows if args.op.lower() in str(row.get('op', '')).lower()]
    if getattr(args, 'format', None) == 'text' and not metrics:
        rows = [row for row in rows if row.get('value') is not None]
    matched = len(rows)
    rows = rows[:args.top] if args.top else rows
    return {'schema': 'xsai-prof.view/v1', 'label': report['label'], 'page': args.page,
        'report': str(directory), 'evidence_verified': True,
        'verification_scope': ('Evidence verified at packing; selected report documents checked on read.'
                               if native.is_native(directory) else 'Original evidence verified on read.'),
        'rows': rows,
        'selection': {'sections': sections, 'metrics': metrics, 'function': args.function, 'op': args.op,
                      'matched_rows': matched, 'shown_rows': len(rows), 'truncated': len(rows) < matched},
        'warnings': report.get('warnings', []) + (['Function/operator filters omit global rows; global totals are never attributed to a function.'] if args.function or args.op else [])}


def add_view_arguments(parser):
    parser.add_argument('--page', choices=['details', 'raw', 'source', 'hotspots', 'memory', 'sampling', 'comparison'], default='details')
    parser.add_argument('--format', choices=['text', 'json', 'csv'], default='text')
    parser.add_argument('--event', help='Sampling page: event name substring or exact group/ID')
    parser.add_argument('--cycle', type=int, help='Sampling page: window containing this CPU cycle')
    parser.add_argument('--metrics', nargs='+', action='extend')
    parser.add_argument('--section', '--sections', dest='sections', nargs='+', action='extend')
    parser.add_argument('--function', help='Substring filter on function-scoped rows only')
    parser.add_argument('--op', help='Substring filter on operator-scoped rows only')
    parser.add_argument('--top', type=int, help='Explicit row limit; truncation recorded in JSON/text')
    parser.add_argument('--baseline', type=Path)


def add_parser(commands):
    v = commands.add_parser('view', help='Read-only report view: filtered terminal, JSON or CSV without recollection')
    v.add_argument('report', type=Path)
    v.add_argument('--output', '-o', type=Path, help='New export file; stdout by default')
    add_view_arguments(v)
    op = commands.add_parser('open', help='Open an existing verified report/analysis in a browser')
    op.add_argument('report', type=Path)
    op.add_argument('-o', '--output', type=Path, help='Export a native report to standalone HTML or a ZIP with Operator and System pages')
    op.add_argument('--context', type=Path, help='Python launch context saved for this native report')
    op.add_argument('--no-browser', action='store_true', help='Print the verified local HTML location only')


def dispatch(args, kda):
    if args.profile_command == 'open':
        path = report_path(args.report)
        packed = Path(args.report) / 'report.xsai-rep'
        if (Path(args.report) / 'collection.json').is_file() and packed.is_file():
            path = packed
        if native.is_native(path):
            target = native.write_html(path, args.output, context=args.context)
            zipped = target.suffix.lower() == '.zip'
            opened = not (zipped or args.no_browser) and webbrowser.open(target.as_uri())
            print(json.dumps({'status': 'exported', 'archive' if zipped else 'html': str(target),
                              'browser_opened': opened}))
            return
        p.require(args.context is None, '--context requires a native .xsai-rep report')
        p.require(args.output is None, '--output requires a native .xsai-rep report')
        directory = path.parent if path.is_file() else path
        if (directory/'analysis.json').is_file():
            receipt = p.read_json(directory/'checksums.json')
            for name in ('analysis.json', 'index.html'):
                p.require(receipt['files'].get(name) == p.digest(directory/name), 'Analysis artifact changed: ' + name)
            analysis = p.read_json(directory/'analysis.json')
            p.require(analysis.get('schema') == 'xsai-prof.analysis/v1', 'Unsupported analysis schema')
            for item in analysis.get('report_inputs', []):
                run = Path(item['run'])
                p.require(p.digest(run/'manifest.json') == item['manifest_sha256'], 'Analysis input manifest changed')
                kda.load_run(run)
                for key in ('source_receipt', 'source_archive'):
                    if key in item:
                        p.require(p.digest(item[key]) == item[key+'_sha256'], 'Analysis source evidence changed')
        else:
            _, directory = p.verify_saved_report(path, kda)
        url = (directory/'index.html').as_uri()
        opened = False if args.no_browser else webbrowser.open(url)
        print(json.dumps({'status': 'verified', 'html': str(directory/'index.html'), 'url': url,
                          'browser_opened': opened, 'next_step': 'Open this HTML file locally; on a remote host copy/import the evidence or report.'}))
        return
    p.require(args.top is None or args.top > 0, '--top must be positive')
    p.require((args.event is None and args.cycle is None) or args.page == 'sampling',
              'Event and cycle filters require --page sampling')
    report, directory = load_profile(args.report, kda)
    data = view(report, directory, args, kda)
    columns = ['section', 'metric', 'op', 'function', 'pc', 'value', 'unit', 'status', 'reason']
    if args.page == 'sampling' or any('end_exclusive' in row for row in data['rows']):
        columns += ['source','clock','begin','end_exclusive','count','series','hart','group','event_id','pass_id','boundary']
    if args.page == 'comparison':
        columns = ['section', 'metric', 'op', 'function', 'context', 'baseline', 'candidate', 'delta', 'speedup', 'value', 'unit', 'status', 'reason']
    presentation = data
    if args.format == 'text' and not args.metrics:
        columns = [col for col in columns if col not in ('status', 'reason') and
                   any(row.get(col) is not None for row in data['rows'])]
        presentation = {**data, 'warnings': [w for w in data['warnings'] if 'SYNTHETIC' in w]}
    text = output.render(presentation, data['rows'], columns, args.format)
    if args.format == 'text' and data['selection']['truncated']:
        text += 'Showing ' + str(len(data['rows'])) + ' of ' + str(data['selection']['matched_rows']) + ' matching rows.\n'
    protected = [directory]
    if not native.is_native(directory):
        protected.extend(item['run'] for item in report['inputs'])
    if args.baseline:
        protected.append(report_path(args.baseline))
    output.emit(text, args.output, protected)
