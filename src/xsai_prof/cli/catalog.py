"""Discoverable XSAI metrics and collection sections; unavailable is never zero."""
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import sys

from xsai_prof.analysis.catalog import availability, catalog, metric_availability
from xsai_prof.common.metrics import METRICS, SECTIONS, SETS, selection


def doctor(config_path, kda, workload=None, platform=None, source=None):
    from xsai_prof.analysis.operator import roi
    checks = [{'name': 'python', 'status': 'available' if sys.version_info >= (3, 10) else 'unavailable',
               'detail': sys.version.split()[0]},
              {'name': 'sqlite', 'status': 'available', 'detail': sqlite3.sqlite_version},
              {'name': 'roi_analyzer', 'status': 'available' if Path(roi.__file__).is_file() else 'unavailable',
               'detail': roi.__file__}]
    tools = {name: shutil.which(name) for name in ('readelf', 'addr2line', 'objdump', 'riscv64-linux-gnu-objdump')}
    ready = all(c['status'] == 'available' for c in checks)
    result = {'schema': 'xsai-prof.doctor/v1', 'offline_ready': ready, 'checks': checks,
              'elf_tools': tools, 'rtl_collection': {'status': 'not_checked', 'reason': 'Supply --workload to check the local platform, or select a platform with --platform'},
              'limitations': ['ELF analysis additionally needs tools that decode the target ISA.',
                              'Functional simulators do not establish RTL performance.']}
    if config_path or workload or platform or source:
        from xsai_prof.collector import collect
        parser = argparse.ArgumentParser()
        commands = parser.add_subparsers(dest='command')
        collect.add_parser(commands)
        args = parser.parse_args(['collect', '--output', '.doctor-unused'])
        args.config, args.workload_file, args.platform, args.source = config_path, workload, platform, source
        try:
            config = collect.settings(args)
            identity = collect.preflight(config, kda)
            from xsai_prof.collector.configuration import target_support
            from xsai_prof import reports as profile
            result['rtl_collection'] = {'status': 'available', 'identity': identity,
                'supported_target': target_support(profile.read_json(config['rtl_config']))}
        except (RuntimeError, OSError, ValueError, KeyError) as exc:
            result['rtl_collection'] = {'status': 'unavailable', 'reason': str(exc)}
            result['rtl_collection']['next_steps'] = [
                'Check the emulator receipt, AM_HOME and LLVM_HOME from xsai-prof init.',
                'Use --workload DIR with a configured platform, or pass --config for a combined collection file.',
                'Use a reviewed observer receipt for memory_trace or scoped capture; match the actual emulator hash.']
    return result


def add_parser(commands):
    query = commands.add_parser('query', help='List metrics, sections and sets, with evidence-backed availability')
    query.add_argument('kind', choices=['metrics', 'sections', 'sets', 'events'])
    query.add_argument('--rtl-config', type=Path, help='Recorded RTL event coding for query events')
    query.add_argument('--report', type=Path, help='Optional saved report; original evidence is verified')
    query.add_argument('--format', choices=['json', 'text', 'csv'], default='text')
    query.add_argument('--filter', help='Case-insensitive name/description substring')
    query.add_argument('--section', choices=list(SECTIONS), help='Filter metric/section catalog')
    query.add_argument('--output', '-o', type=Path, help='New export file; stdout by default')
    d = commands.add_parser('doctor', help='Check offline resources; optionally preflight an RTL collection config')
    from xsai_prof.collector.collect import add_config_inputs
    add_config_inputs(d)
    d.add_argument('--output', '-o', type=Path)


def emit_catalog(result, args, protected=()):
    from xsai_prof.cli import output
    rows = result['items']
    if args.section:
        from xsai_prof import reports
        reports.require(args.kind in ('metrics', 'sections'), '--section filters metrics or sections catalogs')
        rows = [row for row in rows if row.get('section', row.get('name') if args.kind == 'sections' else None) == args.section]
    if args.filter:
        rows = [row for row in rows if args.filter.lower() in json.dumps(row, ensure_ascii=False).lower()]
    result = {**result, 'items': rows}
    columns = ['name', 'section', 'unit', 'status', 'reason'] if args.kind == 'metrics' else (
        ['name', 'event_name', 'group', 'event_id', 'semantic_status'] if args.kind == 'events' else
        ['name', 'description', 'modes', 'status', 'reason'] if args.kind == 'sections' else ['name', 'sections', 'diagnostics'])
    output.emit(output.render(result, rows, columns, args.format), args.output, protected)


def dispatch(args, kda):
    from xsai_prof import reports as profile
    if args.profile_command == 'query':
        if args.kind == 'events':
            profile.require(args.rtl_config is not None and args.report is None, 'query events requires --rtl-config and no --report')
            receipt = profile.read_json(args.rtl_config)
            from xsai_prof.analysis.operator.rtl.hardware import binding, event_definition, CONTRACT
            audit = binding(receipt)
            rows = []
            for event in receipt.get('hpm_event_coding', []):
                group = event['group'].casefold()
                name = event['name'].strip()
                definition = event_definition(name, group)
                verified = (definition and audit['status'] == 'matched' and
                            CONTRACT['coding'].get(group + '/' + str(event['id'])) ==
                            {'name': name, 'signal': event.get('signal')})
                rows.append({'name': group + '/' + str(event['id']), 'event_name': name,
                             'group': group, 'event_id': event['id'], 'signal': event.get('signal'),
                             'definition': definition,
                             'semantic_status': 'source_reviewed' if verified else 'reference_only' if definition else 'unreviewed'})
            profile.require(rows, 'RTL receipt contains no event coding')
            result = {'schema': 'xsai-prof.catalog/v1', 'kind': 'events', 'build_binding': audit,
                      'evidence_verified': False, 'scope': 'Recorded event coding; no live collection executed', 'items': rows}
            return emit_catalog(result, args, [args.rtl_config])
        profile.require(args.rtl_config is None, '--rtl-config applies only to query events')
        from xsai_prof.cli.view import report_path
        from xsai_prof.storage import native_report
        if args.report and native_report.is_native(args.report):
            result = (catalog('sets', native_report.document(args.report, 'profile')) if args.kind == 'sets'
                      else native_report.document(args.report, args.kind))
        else:
            report = profile.verify_saved_report(report_path(args.report), kda)[0] if args.report else None
            result = catalog(args.kind, report)
        return emit_catalog(result, args, [report_path(args.report)] if args.report else [])
    else:
        result = doctor(args.config, kda, args.workload_file, args.platform, args.source)
        if args.output:
            profile.require(not args.output.exists(), 'Doctor output already exists')
            profile.dump(args.output, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.profile_command == 'doctor' and (not result['offline_ready'] or result['rtl_collection']['status'] == 'unavailable'):
        return 1
