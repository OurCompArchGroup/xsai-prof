"""Evidence-checked instruction residence and CUTE timelines in separate clocks."""
from collections import Counter
import csv
import json
from pathlib import Path
import sqlite3
import tempfile

from xsai_prof import reports as profile
from xsai_prof.ui.timeline import html_view

LIMITATIONS = [
    'CPU instruction records contain fetch and commit timestamps when available.',
    'ROI selects instructions by dynamic SN between markers; fetch may precede the ROI begin commit timestamp.',
    'CUTE uses the explicitly recorded task scope, independently of the CPU ROI; no cross-engine clock alignment is claimed.',
    'All coordinates are recorded timestamp cycles in their own clock domain, not seconds; overlapping intervals are not additive.',
    'CPU instruction classes are derived from the recorded mnemonics.',
]


def timeline(report, function=None, max_instructions=10000, cpu_range=None, cute_stage=None, cute_task_range=None):
    profile.require(type(max_instructions) is int and 0 < max_instructions <= 100000,
                    'max-instructions must be in 1..100000')
    section = report['sections']['trace']
    profile.require(section['status'] == 'available', 'Timeline needs verified trace evidence')
    if cpu_range is not None:
        profile.require(len(cpu_range) == 2 and cpu_range[0] >= 0 and cpu_range[1] >= cpu_range[0],
                        'CPU cycle range must satisfy 0 <= begin <= end')
    profile.require(cute_stage in (None, 'load', 'compute', 'store'), 'Unknown CUTE stage')
    if cute_task_range is not None:
        profile.require(len(cute_task_range) == 2 and cute_task_range[0] >= 0 and cute_task_range[1] >= cute_task_range[0],
                        'CUTE task range must satisfy 0 <= begin <= end')
    directory = Path(section['run'])
    window = section['window']
    pcmap = {int(p['pc'], 16): p for p in section['pcs']}
    allowed = {pc for pc, p in pcmap.items() if function is None or function in p['function']}
    events = []
    missing = Counter()
    total = matched = 0
    db = directory / 'chiseldb.db'
    with sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True) as connection:
        columns = {r[1] for r in connection.execute('PRAGMA table_info(LifeTimeCommitTrace)')}
        profile.require({'SN', 'PC', 'AtCommit'} <= columns, 'Missing CPU timeline columns')
        def optional(name):
            return f'MIN(CASE WHEN {name} > 0 THEN {name} END)' if name in columns else 'NULL'
        query = f'''SELECT SN,PC,{optional('AtFetch')},{optional('AtIssueQue')},
                    {optional('AtFU')},MAX(AtCommit),COUNT(*)
                    FROM LifeTimeCommitTrace WHERE AtCommit>0 AND SN>? AND SN<?
                    GROUP BY SN,PC ORDER BY SN,PC'''
        for sn, pc, fetched, issued, fu, committed, uops in connection.execute(query, (window['begin_sn'], window['end_sn'])):
            total += 1
            profile.require(pc in pcmap, 'Timeline PC absent from verified ROI')
            if pc not in allowed or (cpu_range and not cpu_range[0] <= committed <= cpu_range[1]):
                continue
            matched += 1
            if matched > max_instructions:
                continue
            p = pcmap[pc]
            valid = fetched is not None and 0 < fetched <= committed
            if not valid:
                missing['fetch_to_commit'] += 1
            event = {'domain': 'cpu', 'track': 'RVV instructions' if p['instruction'].startswith('v') else 'Scalar / other instructions',
                     'kind': 'residence' if valid else 'commit', 'name': p['instruction'],
                     'begin': fetched if valid else committed, 'end': committed,
                     'sn': sn, 'pc': p['pc'], 'function': p['function'], 'source': p['source'], 'uops': uops,
                     'stamps': {'fetch': fetched, 'issue_queue': issued, 'functional_unit': fu, 'commit': committed}}
            for key, value in [('issue_queue', issued), ('functional_unit', fu)]:
                if value is None or value > committed or (valid and value < fetched):
                    event['stamps'][key] = None
                    missing[key] += 1
            events.append(event)
    cpu_count = len(events)
    cute = section['cute']
    if cute['status'] in ('available', 'unscoped'):
        for stage in cute['stages']:
            if cute_stage and {'load': 'CUTELoadEvent', 'compute': 'CUTEComputeEvent', 'store': 'CUTEStoreEvent'}[cute_stage] != stage['table']:
                continue
            for task in stage['tasks']:
                if cute_task_range and not cute_task_range[0] <= task['seq_id'] <= cute_task_range[1]:
                    continue
                profile.require(task['end_stamp'] >= task['begin_stamp'], 'Negative CUTE interval')
                events.append({'domain': 'cute', 'track': stage['table'] + '/' + stage['role'],
                               'kind': 'task', 'name': stage['table'], 'begin': task['begin_stamp'],
                               'end': task['end_stamp'], 'seq_id': task['seq_id'], 'role': stage['role']})
    cpu_memory = section.get('memory', {}).get('cpu', {})
    memory_shown = memory_matched = 0
    if cpu_memory.get('status') == 'available':
        for item in [*cpu_memory['requests'], *cpu_memory['store_events'], *cpu_memory['sbuffer_events']]:
            source = item.get('source') or {}
            if function and function not in source.get('function', ''):
                continue
            stamp = item['cpu_stamp']
            if cpu_range and not cpu_range[0] <= stamp <= cpu_range[1]:
                continue
            memory_matched += 1
            if memory_shown >= max_instructions:
                continue
            memory_shown += 1
            finish = item.get('response_cpu_stamp') or stamp
            events.append({'domain': 'cpu', 'track': 'LSU memory / ' + item['kind'],
                           'kind': 'memory', 'name': item['kind'], 'begin': stamp, 'end': finish,
                           'pc': item.get('pc'), 'function': source.get('function'),
                           'source': source.get('source'), 'sn': item.get('sn'),
                           'archived_source': source.get('archived_source'),
                           'disassembly_context': source.get('disassembly_context'), 'memory_event': item})
    ame_reads_matched = ame_reads_shown = 0
    actual_memory = section.get('memory', {})
    if actual_memory.get('read_returns', {}).get('status') == 'available' and function is None:
        for tx in actual_memory.get('transactions', []):
            if tx['kind'] != 'read':
                continue
            stamp = tx['request_cpu_stamp']
            if cpu_range and not cpu_range[0] <= stamp <= cpu_range[1]:
                continue
            ame_reads_matched += 1
            if ame_reads_shown >= max_instructions:
                continue
            ame_reads_shown += 1
            events.append({'domain': 'cpu', 'track': 'AME read service', 'kind': 'ame_memory',
                'name': 'matrix_data_in read', 'begin': stamp,
                'end': tx['response_cpu_stamp'] if tx['response_cpu_stamp'] is not None else stamp,
                'memory_event': tx,
                'ownership': 'Timestamp overlap only; asynchronous source ID is not an instruction PC.'})
    source_details = {int(p['pc'], 16): p for p in section['pcs']}
    for event in events:
        if event['domain'] == 'cpu' and event['kind'] not in ('memory', 'ame_memory'):
            detail = source_details[int(event['pc'], 16)]
            event['archived_source'] = detail.get('archived_source')
            event['disassembly_context'] = detail.get('disassembly_context')
    domains = []
    for name in ('cpu', 'cute'):
        chosen = [e for e in events if e['domain'] == name]
        domains.append({'id': name, 'unit': 'recorded timestamp cycles',
                        'origin': min((e['begin'] for e in chosen), default=None),
                        'end': max((e['end'] for e in chosen), default=None),
                        'scope': window if name == 'cpu' else cute.get('scope'),
                        'status': 'available' if chosen else 'unavailable',
                        'reason': None if chosen else ('No instructions match filters' if name == 'cpu' else cute.get('reason', 'No CUTE tasks match filters'))})
    from xsai_prof.analysis.operator.rtl.hardware import clock_contract
    clocks = clock_contract(report)
    if clocks['status'] == 'validated':
        mapping = clocks['mapping']
        for e in events:
            if e['domain'] == 'cute' and mapping['cute_min'] <= e['begin'] <= e['end'] <= mapping['cute_max']:
                e['cpu_aligned_begin'] = e['begin'] + mapping['offset']
                e['cpu_aligned_end'] = e['end'] + mapping['offset']
    activity = None
    sampling = []
    observer = None
    if not function and cute_stage is None and cute_task_range is None:
        from xsai_prof.analysis.operator.activity import component_activity
        bounds = cpu_range or [window.get('begin_commit_cycle'),window.get('end_commit_cycle')]
        aligned_tasks = None
        if clocks['status'] == 'validated' and cute['status'] in ('available','unscoped'):
            aligned_tasks = [{'name': e['name'][4:-5]+':'+str(e['seq_id']),
                'kind':e['name'][4:-5],'seq_id':e['seq_id'],
                'begin':e['cpu_aligned_begin'],'end':e['cpu_aligned_end']}
                for e in events if e['kind']=='task' and 'cpu_aligned_begin' in e]
        channels = {}
        if cpu_memory.get('status') == 'available':
            for name,key in [('CPU/RVV requests','requests'),('PMA stores','store_events'),('Store-buffer completions','sbuffer_events')]:
                channels[name] = (item['cpu_stamp'] for item in cpu_memory[key])
        if actual_memory.get('read_returns',{}).get('status') == 'available':
            channels['AME read requests'] = (tx['request_cpu_stamp'] for tx in actual_memory.get('transactions',[]) if tx['kind']=='read')
        if None not in bounds:
            activity = component_activity(db,pcmap,bounds,(window['begin_sn'],window['end_sn']),aligned_tasks,
                ((name,stamp) for name,stamps in channels.items() for stamp in stamps),channels)
            from xsai_prof.analysis.operator.sampling import (trace_samples, rolling_samples, dispatch_samples, tilelink_samples,
                                      retirement_triggered_samples, compare_retirements, invocation_samples)
            trace_group = trace_samples(db, bounds, (window['begin_sn'], window['end_sn']), pcmap,
                                        aligned_tasks, actual_memory)
            if trace_group:
                sampling.append(trace_group)
            sync = clocks.get('sampling_clocks', clocks.get('synchronization', {}).get('sampling_clocks', {}))
            if sync.get('issue'):
                from xsai_prof.analysis.operator.rtl.hardware import receipt_for
                issue_slots = receipt_for(report,'trace').get('issue_slots_per_cycle')
                aligned = invocation_samples(db,sync,bounds,(window['begin_sn'],window['end_sn']),pcmap,
                                             aligned_tasks,actual_memory,issue_slots)
                if aligned:
                    sampling.insert(0,aligned)
            paired = compare_retirements(db, sync.get('rob'), bounds, pcmap)
            if paired:
                sampling.insert(0, paired)
            sampling.extend(rolling_samples(db))
            sampling.extend(retirement_triggered_samples(db))
            sampling.extend(dispatch_samples(db))
            sampling.extend(tilelink_samples(db))
            manifest = profile.read_json(directory / 'manifest.json') if (directory / 'manifest.json').is_file() else {}
            artifact = manifest.get('artifacts', {}).get('hpm-samples.json')
            if artifact:
                path = directory / 'hpm-samples.json'
                profile.require(profile.digest(path) == artifact['sha256'], 'Hardware samples changed')
                observer = profile.read_json(path)
                profile.require(observer['database_sha256'] == manifest['artifacts']['chiseldb.db']['sha256'] and
                                observer['image_sha256'] == manifest['artifacts']['perf.bin']['sha256'],
                                'Hardware samples belong to a different trace')
                groups = observer.pop('groups')
                fixed = observer.pop('fixed_samples', None)
                if fixed is None and 'retired_windows' in observer:
                    hw = groups[0]
                    fixed = {key: hw[key] for key in ('hart','period','clock','pass_id','begin','end')}
                    fixed.update(source='Fixed counters', series=[
                        {'name':'Fixed retired instructions', 'unit':'instructions/cycle', 'counts':observer['retired_windows']},
                        {'name':'Fixed cycle counter', 'unit':'cycles/cycle', 'counts':[b-a for a,b in zip(hw['begin'], hw['end'])]}])
                if fixed:
                    groups.append(fixed)
                for group in groups:
                    if cpu_range:
                        keep = [i for i,(a,b) in enumerate(zip(group['begin'],group['end']))
                                if cpu_range[0] <= a and b <= cpu_range[1]]
                        if not keep:
                            continue
                        for key in ('begin','end'):
                            group[key] = [group[key][i] for i in keep]
                        for metric in group['series']:
                            metric['counts'] = [metric['counts'][i] for i in keep]
                            metric['total'] = sum(metric['counts'])
                    sampling.append(group)
    return {'schema': 'xsai-prof.timeline/v1', 'kind': 'timeline', 'label': report['label'], 'component_activity':activity, 'sampling':sampling, 'hpm_observer':observer,
            'domains': domains, 'cross_domain_alignment': clocks['status'], 'events': events,
            'clock_contract': clocks,
            'cpu_selection': {'function_contains': function, 'commit_cycle_range': cpu_range,
                              'instructions_in_roi': total, 'instructions_matched': matched,
                              'instructions_shown': cpu_count, 'truncated': matched > max_instructions,
                              'memory_events_matched': memory_matched, 'memory_events_shown': memory_shown, 'memory_events_truncated': memory_matched > memory_shown,
                              'max_instructions': max_instructions, 'missing_or_invalid_stamps': dict(missing)},
            'cute_selection': {'stage': cute_stage, 'seq_id_range': cute_task_range,
                               'scope': cute.get('scope'), 'independent_of_cpu_filters': True},
            'ame_read_selection': {'matched': ame_reads_matched, 'shown': ame_reads_shown,
                'truncated': ame_reads_matched > ame_reads_shown,
                'function_filter_supported': False,
                'reason': 'AME source IDs identify requests; no instruction ownership is inferred.'},
            'limitations': [s for s in LIMITATIONS if clocks['status'] != 'validated' or not s.startswith('CUTE uses')], 'source_pcs': [p for pc, p in pcmap.items() if pc in allowed]}


def add_parser(commands):
    p = commands.add_parser('timeline', help='Export CPU residence and CUTE task timelines with explicit clock contracts')
    p.add_argument('report', type=Path)
    p.add_argument('--output', '-o', type=Path, required=True)
    p.add_argument('--function', help='CPU function substring filter; CUTE scope remains independent')
    p.add_argument('--cute-stage', choices=['load', 'compute', 'store'])
    p.add_argument('--cute-task-range', type=int, nargs=2, metavar=('FIRST_SEQ', 'LAST_SEQ'))
    p.add_argument('--max-instructions', type=int, default=10000)
    p.add_argument('--cpu-cycle-range', nargs=2, type=int, metavar=('BEGIN', 'END'))


def dispatch(args, kda):
    report, directory = profile.verify_saved_report(args.report, kda)
    profile.require(report['sections']['trace']['status'] == 'available', 'Timeline needs verified trace evidence')
    out = args.output.resolve()
    profile.require(not out.exists(), 'Timeline output already exists')
    profile.require(not out.is_relative_to(profile.ROOT / 'dependencies'), 'Timeline must not modify dependencies')
    profile.require(not out.is_relative_to(directory) and not any((p / 'manifest.json').exists() for p in (out, *out.parents)), 'Timeline must not modify evidence')
    # Re-run the established all-PC DB/ELF pairing check, including archived ROI checks.
    with tempfile.TemporaryDirectory(prefix='xsai-timeline-check-') as temporary:
        item = profile.load_input(report['spec']['trace'], kda, 'trace')
        verified = profile.trace_section(item, {**report['options'], 'cute': report['spec'].get('cute')}, Path(temporary))
        report['sections']['trace'] = verified
        data = timeline(report, args.function, args.max_instructions, args.cpu_cycle_range,
                        getattr(args, 'cute_stage', None), getattr(args, 'cute_task_range', None))
    data['provenance'] = {'report': str(directory), 'report_sha256': profile.digest(directory / 'report.json'),
                          'trace_run': verified['run'], 'database_sha256': profile.digest(Path(verified['run']) / 'chiseldb.db'),
                          'elf_sha256': profile.digest(Path(verified['run']) / 'profile.elf')}
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.timeline-', dir=out.parent) as temporary:
        staging = Path(temporary) / 'result'
        staging.mkdir()
        profile.dump(staging / 'timeline.json', data)
        (staging / 'index.html').write_text(html_view(data))
        with (staging / 'events.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=['domain', 'track', 'kind', 'begin', 'end', 'name', 'sn', 'pc', 'function', 'source', 'seq_id'])
            writer.writeheader()
            for event in data['events']:
                writer.writerow({k: event.get(k) for k in writer.fieldnames})
        profile.dump(staging / 'checksums.json', {'files': {p.name: profile.digest(p) for p in staging.iterdir()}})
        staging.rename(out)
    print(json.dumps({'status': 'passed', 'timeline': str(out / 'timeline.json'), 'html': str(out / 'index.html'),
                      'cpu_selection': data['cpu_selection']}))
