"""Registration and dispatch for both CLI entry points."""
import json
from pathlib import Path
import sqlite3
import subprocess
import zipfile

from xsai_prof.reports import (build_report, compare_reports, normalize_spec, publish,
                               read_json, require, verify_saved_report)


def add_parser(sub):
    parser = sub.add_parser('profile', help='Offline sectioned profiling reports and baseline comparisons')
    add_commands(parser)
    return parser


def add_commands(parser):
    from xsai_prof.collector import configuration
    from xsai_prof.collector import collect
    from xsai_prof.analysis.operator import diagnose
    from xsai_prof.cli import catalog
    commands = parser.add_subparsers(dest='profile_command', required=True)
    from xsai_prof.cli import view
    view.add_parser(commands)
    from xsai_prof.cli import cute
    cute.add_parser(commands)
    configuration.add_parser(commands)
    from xsai_prof.analysis.operator import memory
    memory.add_parser(commands)
    catalog.add_parser(commands)
    from xsai_prof.collector import jobs
    jobs.add_parser(commands)
    from xsai_prof.cli import portable
    portable.add_parser(commands)
    from xsai_prof.analysis.operator import analyze
    analyze.add_parser(commands)
    from xsai_prof.analysis.operator import reference_model
    reference_model.add_parser(commands)
    from xsai_prof.analysis.operator import timeline
    timeline.add_parser(commands)
    from xsai_prof.collector import batch
    batch.add_parser(commands)
    from xsai_prof.cli import demo
    demo.add_parser(commands)
    from xsai_prof.analysis.operator.rtl import hardware
    hardware.add_parser(commands)
    collect.add_parser(commands)
    for scope in ('sys', 'op'):
        collect.add_parser(commands, scope)
    diagnose.add_parser(commands)
    report = commands.add_parser('report', help='Report verified perf runs with optional bound HPM and trace')
    report.add_argument('saved_report', type=Path, nargs='?', help='Read-only view of an existing report; no recollection')
    view.add_view_arguments(report)
    report.add_argument('--spec', type=Path, help='JSON bundle spec; paths relative to its directory')
    report.add_argument('--perf', type=Path, action='append', help='Perf run directory; repeat for independent measurements')
    report.add_argument('--hpm', type=Path)
    report.add_argument('--trace', type=Path)
    report.add_argument('--label')
    report.add_argument('--output', '-o', type=Path, help='New report directory when building; new export file when viewing')
    report.add_argument('--window', type=int, default=1)
    report.add_argument('--recompute-roi', action='store_true', help='Reanalyze raw DB/ELF into the new report directory')
    report.add_argument('--cute-warmup-tasks', type=int)
    report.add_argument('--cute-measured-tasks', type=int)
    for name in ('objdump', 'addr2line', 'readelf', 'objdump-mattr'):
        report.add_argument('--' + name)
    compare = commands.add_parser('compare', help='Compare two saved reports and revalidate original evidence')
    compare.add_argument('baseline', type=Path)
    compare.add_argument('candidate', type=Path)
    compare.add_argument('--output', '-o', type=Path, required=True)


def dispatch(args, kda):
    try:
        return dispatch_impl(args, kda)
    except (sqlite3.Error, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f'Profiling input or analysis failed: {exc}') from exc


def dispatch_impl(args, kda):
    if args.profile_command in ('view', 'open'):
        from xsai_prof.cli import view
        return view.dispatch(args, kda)
    if args.profile_command == 'init':
        from xsai_prof.collector import configuration
        return configuration.dispatch(args, kda)
    if args.profile_command == 'cute':
        from xsai_prof.cli import cute
        return cute.dispatch(args)
    if args.profile_command == 'memory':
        from xsai_prof.analysis.operator import memory
        return memory.dispatch(args, kda)
    if args.profile_command == 'model':
        from xsai_prof.analysis.operator import reference_model
        return reference_model.dispatch(args, kda)
    if args.profile_command == 'analyze':
        from xsai_prof.analysis.operator import analyze
        return analyze.dispatch(args, kda)
    if args.profile_command in ('export', 'import'):
        from xsai_prof.cli import portable
        return portable.dispatch(args, kda)
    if args.profile_command == 'status':
        from xsai_prof.collector import jobs
        return jobs.dispatch(args, kda)
    if args.profile_command == 'hardware':
        from xsai_prof.analysis.operator.rtl import hardware
        return hardware.dispatch(args, kda)
    if args.profile_command == 'demo':
        from xsai_prof.cli import demo
        return demo.dispatch(args, kda)
    if args.profile_command == 'batch':
        from xsai_prof.collector import batch
        return batch.dispatch(args, kda)
    if args.profile_command == 'timeline':
        from xsai_prof.analysis.operator import timeline
        return timeline.dispatch(args, kda)
    if args.profile_command in ('doctor', 'query'):
        from xsai_prof.cli import catalog
        return catalog.dispatch(args, kda)
    if args.profile_command == 'diagnose':
        from xsai_prof.analysis.operator import diagnose
        return diagnose.dispatch(args, kda)
    if args.profile_command == 'sys-view':
        from . import system
        return system.dispatch(args)
    if args.profile_command in ('collect', 'sys', 'op'):
        from xsai_prof.collector import collect
        return collect.dispatch(args, kda)
    elif args.profile_command == 'report':
        if args.saved_report:
            require(not any((args.spec, args.perf, args.hpm, args.trace, args.label,
                args.cute_warmup_tasks is not None, args.cute_measured_tasks is not None, args.recompute_roi,
                args.window != 1, args.objdump, args.addr2line, args.readelf, args.objdump_mattr)),
                'Saved report viewing cannot be mixed with report-building options')
            from xsai_prof.cli import view
            args.report = args.saved_report
            return view.dispatch(args, kda)
        require(args.output is not None, 'Building a report requires --output NEW_DIRECTORY')
        require(args.page == 'details' and args.format == 'text' and not any((args.metrics, args.sections,
            args.function, args.op, args.top, args.baseline)), 'View options require an existing saved report')
        require(args.window > 0, 'window must be positive')
        if args.spec:
            require(not any((args.perf, args.hpm, args.trace, args.label,
                             args.cute_warmup_tasks is not None, args.cute_measured_tasks is not None)),
                    '--spec cannot be mixed with direct run/label/CUTE options')
            spec = normalize_spec(read_json(args.spec), args.spec.resolve().parent)
        else:
            spec = {'label': args.label, 'perf': [str(v) for v in args.perf or []]}
            for mode in ('hpm', 'trace'):
                if getattr(args, mode):
                    spec[mode] = str(getattr(args, mode))
            if args.cute_warmup_tasks is not None or args.cute_measured_tasks is not None:
                require(args.cute_warmup_tasks is not None and args.cute_measured_tasks is not None,
                        'Supply both CUTE warmup and measured task counts')
                spec['cute'] = {'warmup_tasks': args.cute_warmup_tasks,
                                'measured_tasks': args.cute_measured_tasks}
            spec = normalize_spec(spec, Path.cwd())
        options = {k: getattr(args, k) for k in ('window', 'recompute_roi', 'objdump',
                   'addr2line', 'readelf', 'objdump_mattr')}
        result = publish(args.output, lambda out: build_report(spec, options, out, kda))
    else:
        a, ap = verify_saved_report(args.baseline, kda)
        b, bp = verify_saved_report(args.candidate, kda)
        result = publish(args.output, lambda _: compare_reports(a, b, (ap, bp), kda))
    print(json.dumps(result, ensure_ascii=False, indent=2))
