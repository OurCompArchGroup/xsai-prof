"""Describe the hardware and clock of the measured performance command."""
from pathlib import Path
import re

from xsai_prof import reports


def run_context(manifest, config, log_header):
    context = {}
    configuration = config.get('configuration', {})
    if configuration.get('CONFIG'):
        context['platform'] = configuration['CONFIG']
    if configuration.get('NUM_CORES'):
        context['cores'] = configuration['NUM_CORES']
    if manifest.get('created_utc'):
        context['created_utc'] = manifest['created_utc']
    if configuration.get('EMU_THREADS'):
        context['emulator_threads'] = configuration['EMU_THREADS']
    dram = re.search(rb'^CPU_FREQ:[^\n]*?DRAM_FREQ:\s*(\d+(?:\.\d+)?)', log_header, re.MULTILINE)
    if dram and float(dram[1]) > 0:
        context['dram_frequency_mhz'] = float(dram[1])
    commands = [c for c in manifest.get('commands', []) if c.get('log') == 'perf.log'
                and c.get('exit_code') == 0 and c.get('argv')]
    if len(commands) == 1:
        context['process'] = Path(commands[0]['argv'][0]).name
        if type(commands[0].get('pid')) is int:
            context['process_id'] = commands[0]['pid']
    clock = re.search(rb'^CPU_FREQ:\s*(\d+(?:\.\d+)?)\s+DRAM_FREQ:', log_header, re.MULTILINE)
    if clock and float(clock[1]) > 0:
        context['frequency_mhz'] = float(clock[1])
    return context


def common_context(runs):
    shared = {k: v for k, v in runs[0].items() if k != 'created_utc'
              and all(run.get(k) == v for run in runs[1:])} if runs else {}
    times = [run['created_utc'] for run in runs if run.get('created_utc')]
    if times:
        shared['perf_runs_created_utc'] = times
    return shared


def from_runs(report):
    contexts = []
    for item in report.get('inputs', []):
        if item['mode'] != 'perf':
            continue
        root = Path(item['run'])
        manifest = reports.read_json(root / 'manifest.json')
        files = manifest.get('artifacts', {})
        config = {}
        for name in files:
            if name.startswith('rtl-config.') and files[name]['sha256'] == manifest.get('rtl', {}).get('config_sha256'):
                config = reports.read_json(reports.recorded_artifact(root, manifest, name))
                break
        header = b''
        if 'perf.log' in files:
            with reports.recorded_artifact(root, manifest, 'perf.log').open('rb') as log:
                header = log.read(16384)
        contexts.append(run_context(manifest, config, header))
    return common_context(contexts)
