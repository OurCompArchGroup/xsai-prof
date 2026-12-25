"""Unified offline analysis for humans and structured consumers."""
import hashlib
import json
import shutil
from pathlib import Path
import tempfile

from xsai_prof import reports as p
from xsai_prof.ui import html_view
from xsai_prof.analysis.operator.rtl import hardware
from xsai_prof.analysis.operator import timeline


def analyze(report, kda, baseline=None, max_instructions=10000, directory=None):
    # Revalidate raw trace/ELF and compute range annotations rather than trusting
    # a prior tool version's cached derived fields.
    if report['sections']['trace']['status'] == 'available':
        with tempfile.TemporaryDirectory(prefix='xsai-analysis-') as tmp:
            report = json.loads(json.dumps(report))
            item = p.load_input(report['spec']['trace'], kda, 'trace')
            report['sections']['trace'] = p.trace_section(item, {**report['options'], 'cute': report['spec'].get('cute')}, Path(tmp))
    hw = hardware.hardware(report, kda)
    trace = report['sections']['trace']
    observations = []
    if trace['status'] == 'available':
        for row in sorted(trace['functions'], key=lambda r: r['retirement_cycles'], reverse=True)[:5]:
            observations.append({'kind': 'hotspot', 'function': row['function'], 'instructions': row['instructions'],
                'retirement_gap_cycles': row['retirement_cycles'], 'evidence': 'trace.functions',
                'interpretation': 'Source inspection priority; not exclusive function execution time.'})
    partial = [c['counter'] for c in hw['hpm']['counters'] if c['semantic_status'] != 'source_reviewed']
    ranges = trace.get('ranges', {'status': 'unavailable'})
    scoped = [e for e in ranges.get('events', []) if e['kind'] == 'stage'] or ranges.get('events', [])
    cpu_span = [min(e['begin_commit'] for e in scoped), max(e['end_commit'] for e in scoped)] if scoped else None
    instruction_timeline = timeline.timeline(report, max_instructions=max_instructions, cpu_range=cpu_span) if trace['status'] == 'available' else {'status': 'unavailable', 'events': []}
    instruction_timeline['focus'] = ('Named-stage commit span' if any(e['kind'] == 'stage' for e in scoped) else 'Selected invocation commit span') if scoped else 'Outer ROI'
    memory = {'status': 'unavailable', 'reason': 'No reviewed actual-interface capture', 'metrics': None}
    if trace['status'] == 'available':
        from xsai_prof.analysis.operator.memory import memory as memory_analysis
        from xsai_prof.collector.rtl.observer import reviewed
        if reviewed(hardware.receipt_for(report, 'trace')):
            memory = memory_analysis(report)
    result = {'schema': 'xsai-prof.analysis/v1', 'kind': 'analysis', 'label': report['label'],
        'performance': report['sections']['performance'], 'hardware': hw,
        'ranges': ranges, 'trace_status': trace['status'], 'collector': trace.get('collector'), 'memory': memory,
        'timeline': instruction_timeline,
        'source_pcs': trace.get('pcs', []),
        'comparison': p.compare_reports(baseline[0], report, (baseline[1], directory), kda) if baseline else None,
        'diagnosis': {'version': 'evidence-summary/v1', 'observations': observations,
                      'unreviewed_counters': partial, 'causal_bottleneck': None,
                      'reason': 'Trace hotspots and predicates guide experiments; causality still requires fresh performance, event predictions and ablation.'},
        'warnings': report['warnings'], 'report_inputs': report['inputs'],
        'validation': report.get('validation', {}), 'performance_identity': report.get('identity', {})}
    from xsai_prof.analysis.operator.rtl.cute import analyze_database
    result['cute_dependencies'] = analyze_database(Path(trace['run']) / 'chiseldb.db') if trace['status'] == 'available' else {'status': 'unavailable', 'nodes': [], 'edges': []}
    result['cute_dependencies']['target_identity'] = hardware.receipt_for(report, 'trace') if trace['status'] == 'available' else None
    result['cute_dependencies']['rule_status'] = 'observed-register-model; target issue arbitration not reconstructed'
    from xsai_prof.analysis.operator.navigation import inline_sites, instruction_navigation, source_files
    result['instruction_navigation'] = instruction_navigation(result)
    if trace['status'] == 'available' and item.get('source'):
        result['source_files'] = source_files(result['source_pcs'], item['source']['archive'])
    if trace['status'] == 'available':
        symbolizer = trace.get('tools', {}).get('addr2line', {}).get('path') or shutil.which('addr2line')
        result['inline_sites'] = inline_sites(result['source_pcs'], Path(trace['run']) / 'profile.elf',
                                              symbolizer, result.get('source_files', {}))
    from xsai_prof.analysis.operator.throughput import add_instruction_links
    add_instruction_links(result)
    from xsai_prof.analysis.system.reader import from_analysis
    result["system"] = from_analysis(result)
    from xsai_prof.analysis.operator.result_context import from_runs
    result['result_context'] = from_runs(report)
    from xsai_prof.analysis.operator.summary import overview
    result['overview'] = overview(result)
    from xsai_prof.version import __version__
    result['producer'] = {'version': __version__, 'analysis_sha256': p.digest(Path(__file__)),
        'overview_sha256': p.digest(Path(__file__).with_name('summary.py')),
        'cute_analysis_sha256': p.digest(Path(__file__).parent / 'rtl/cute.py')}
    return result


def add_performance_identity(data, report, kda):
    perf_runs = [kda.load_run(item['run']) for item in report['inputs'] if item['mode'] == 'perf']
    if perf_runs:
        try:
            for run in perf_runs:
                kda.compare_runs(perf_runs[0], run)
        except RuntimeError as error:
            data['performance_comparison'] = {'status': 'unavailable', 'reason': str(error)}
        else:
            identity = {k: perf_runs[0].get(k) for k in kda.PERFORMANCE_COMPARISON_FIELDS}
            identity['backend'] = report['identity'].get('backend')
            encoded = json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()
            data['performance_comparison'] = {'status': 'available', 'schema': 'xsai-prof.perf-match/v1',
                'identity_sha256': hashlib.sha256(encoded).hexdigest()}


def add_parser(commands):
    a = commands.add_parser('analyze', help='Unified offline metrics, ranges, hardware, timeline and source navigation')
    a.add_argument('report', type=Path)
    a.add_argument('--baseline', type=Path)
    a.add_argument('--reference-rates', type=Path, help='Independent benchmark inputs from the same RTL target')
    a.add_argument('--title', help='Display title for the offline report')
    a.add_argument('--output', '-o', type=Path, required=True)
    a.add_argument('--max-instructions', type=int, default=10000)


def dispatch(args, kda):
    report, directory = p.verify_saved_report(args.report, kda)
    baseline = p.verify_saved_report(args.baseline, kda) if args.baseline else None
    out = args.output.resolve()
    p.require(not out.exists() and not out.is_relative_to(directory) and
              not out.is_relative_to(p.ROOT / 'dependencies') and
              not any((x / 'manifest.json').exists() for x in (out, *out.parents)), 'Analysis output must be a new directory outside evidence/dependencies')
    data = analyze(report, kda, baseline, args.max_instructions, directory)
    add_performance_identity(data, report, kda)
    if getattr(args, 'reference_rates', None):
        from xsai_prof.analysis.operator.reference_model import reference_rates
        data['reference_rates'] = reference_rates(args.reference_rates.resolve(), report['identity']['rtl'])
    if getattr(args, 'title', None):
        data['display_title'] = args.title
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.xsai-analysis-', dir=out.parent) as tmp:
        root = Path(tmp) / 'analysis'
        root.mkdir()
        p.dump(root / 'analysis.json', data)
        from xsai_prof.ui.workbench import system_view
        (root / 'index.html').write_text(html_view(data, system='system.html'))
        (root / 'system.html').write_text(system_view(data, 'index.html'))
        p.dump(root / 'checksums.json', {'files': {n: p.digest(root / n) for n in ('analysis.json', 'index.html', 'system.html')}})
        root.rename(out)
    print(json.dumps({'status': 'passed', 'analysis': str(out / 'analysis.json'), 'html': str(out / 'index.html')}))
