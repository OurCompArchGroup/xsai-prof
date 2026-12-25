"""Command-line entry point for XSAI-Prof."""
import argparse
import json
import sys
from pathlib import Path

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    aliases = {'--query-metrics': 'metrics', '--list-sections': 'sections', '--list-sets': 'sets'}
    if argv and argv[0] in aliases:
        argv = ['query', aliases[argv[0]], *argv[1:]]
    from . import routes as profile
    from xsai_prof import adapter
    parser = argparse.ArgumentParser(prog='xsai-prof', description='XSAI system and operator profiling: collect, explain and compare verified evidence',
        epilog='Discovery aliases: --query-metrics, --list-sections, --list-sets. Use collect --dry-run before RTL acquisition. Views: view REPORT --page details|source|memory --format text|json|csv.')
    from xsai_prof.version import __version__
    parser.add_argument('--version', action='version', version='xsai-prof ' + __version__)
    if argv[:2] == ['sys', 'view']:
        from .system import parser as system_parser
        parser.prog += ' sys view'
        argv = argv[2:]
        system_parser(parser)
    elif argv[:2] == ['op', 'view']:
        parser.prog += ' op view'
        argv = argv[2:]
        parser.description = 'Export the Operator workbench from a native report'
        parser.add_argument('report', type=Path)
        parser.add_argument('-o', '--output', type=Path, required=True, help='Operator HTML or a ZIP with both workbenches')
        parser.set_defaults(profile_command='open', context=None, no_browser=True)
    else:
        profile.add_commands(parser)
    args = parser.parse_args(argv)
    try:
        return profile.dispatch(args, adapter) or 0
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(json.dumps({'status': 'failed', 'error': str(exc)}), file=sys.stderr)
        return 1
