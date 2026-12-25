"""Program workload protocol. RTL execution never guesses a library's layout."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys

if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from xsai_prof import reports as p
from xsai_prof.analysis.operator import roi
from xsai_prof import adapter as core

ADAPTERS = ('program-v1',)
PREFIX = '[xsai-prof] '


GUEST = Path(__file__).with_name('guest')


def sdk_header():
    return GUEST / 'xsai_prof.h'


def program_config(config, base):
    p.require(config['adapter'] in ADAPTERS, 'Unknown workload adapter')
    p.require(config.get('source'), 'Program collection requires source')
    config['source'] = os.path.abspath(base / config['source'])
    p.require(not any(config.get(k) is not None for k in ('harness', 'backend', 'rvv_enable', 'ranges', 'cute', 'max_runs')),
              'Program adapters do not accept legacy make harness/backend/range options')
    p.require(config.get('capture_scope', 'full') == 'full', 'Program v1 supports full capture with an explicit outer ROI')
    p.require(not config.get('kernel') and config.get('case') is None, 'Use workload metadata for program selection')
    program = config.get('program')
    p.require(isinstance(program, dict) and set(program) <= {'build', 'image', 'elf', 'trace_tables', 'harness'}, 'Invalid program descriptor')
    build = program.get('build')
    p.require(isinstance(build, list) and build and all(isinstance(v, str) and v for v in build), 'program.build requires an argv list, not a shell string')
    for key in ('image', 'elf'):
        value = program.get(key)
        p.require(isinstance(value, str) and value and not Path(value).is_absolute() and '..' not in Path(value).parts, 'Program artifact must remain inside the source snapshot')
    tables = program.get('trace_tables', ['lifetime'])
    p.require(isinstance(tables, list) and tables and len(tables) == len(set(tables)) and set(tables) <= {'lifetime', 'CUTE'} and 'lifetime' in tables, 'Invalid trace_tables')
    program['trace_tables'] = tables
    workload = config.get('workload')
    required = {'id', 'op', 'inputs', 'outputs', 'parameters', 'correctness', 'measurement'}
    p.require(isinstance(workload, dict) and required <= set(workload), 'Workload needs id, op, tensors, parameters, correctness and measurement')
    p.require(isinstance(workload['id'], str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', workload['id']), 'Invalid workload id')
    p.require(isinstance(workload['op'], str) and workload['op'] and isinstance(workload['parameters'], dict), 'Workload op and parameters are required')
    for key in ('inputs', 'outputs'):
        p.require(isinstance(workload[key], list) and workload[key], key + ' must describe tensors')
        for tensor in workload[key]:
            p.require(isinstance(tensor, dict) and {'shape', 'dtype', 'layout'} <= set(tensor), 'Tensor needs shape, dtype and layout')
            p.require(isinstance(tensor['shape'], list) and all(type(v) is int and v > 0 for v in tensor['shape']), 'Tensor shape must be positive integers')
            p.require(all(isinstance(tensor[k], str) and tensor[k] for k in ('dtype', 'layout')), 'Tensor dtype and layout must be nonempty strings')
    gate, measure = workload['correctness'], workload['measurement']
    p.require(isinstance(gate, dict) and {'reference', 'input_generation', 'rtol', 'atol'} <= set(gate), 'Correctness needs reference, input_generation, rtol, atol')
    for key in ('rtol', 'atol'):
        p.require(type(gate[key]) in (int, float) and math.isfinite(gate[key]) and gate[key] >= 0, 'Invalid tolerance')
    p.require(isinstance(measure, dict) and {'scope', 'warmup', 'calls'} <= set(measure), 'Measurement needs scope, warmup and calls')
    p.require(type(measure['calls']) is int and 1 <= measure['calls'] <= 1000000 and type(measure['warmup']) is int and 0 <= measure['warmup'] <= 1000000, 'Invalid measured/warmup calls')
    p.require(isinstance(measure['scope'], str) and measure['scope'], 'Measurement scope is required')
    return config


def preflight(config):
    source = Path(config['source'])
    p.require(source.is_dir(), 'Program source unavailable: ' + str(source))
    if 'hpm' in config.get('diagnostics', []):
        p.require(config.get('hpm_events'), 'Program HPM requires explicit hpm_events')
    resource_files = {'xsai_prof.h': sdk_header()}
    return {'adapter': config['adapter'], 'version': 1, 'contract': 'xsai-prof.events/v1',
            'implementation_sha256': p.digest(Path(__file__)),
            'resources': {name: p.digest(path) for name, path in resource_files.items()}}


def prepare(source, config):
    destination = source / '.xsai-prof'
    p.require(not destination.exists(), 'Source reserves .xsai-prof for generated SDK inputs')
    destination.mkdir()
    shutil.copy2(sdk_header(), destination / 'xsai_prof.h')
    plan = []
    if 'hpm' in config['diagnostics'] or config.get('hpm_wave_range'):
        p.require(config.get('hpm_events'), 'Program HPM requires explicit hpm_events')
        from xsai_prof.collector.capture import hpm_plan
        plan = hpm_plan(config['hpm_events'], p.read_json(config['rtl_config']))
    lines = ['#ifndef XSAI_PROF_EVENTS_H', '#define XSAI_PROF_EVENTS_H', '#define XSAI_PROF_HPM_COUNT ' + str(len(plan))]
    if config.get('hpm_wave_range'):
        lines.append('#define XSAI_PROF_WAVE_SELECTORS 1')
    for row in plan:
        lines.append(f'#define XSAI_PROF_CONFIG_{row["counter"]} 0x{row["selector"]:x}ULL')
    bodies = {
        'CONFIGURE': [f'__asm__ volatile("csrw {0x320+r["counter"]}, %0" :: "r"(XSAI_PROF_CONFIG_{r["counter"]}) : "memory");' for r in plan],
        'READ(values)': [f'__asm__ volatile("csrr %0, {0xb00+r["counter"]}" : "=r"((values)[{i}]));' for i,r in enumerate(plan)],
        'PRINT': [f'printf("[xsai-prof-hpm] counter={r["counter"]} event=custom_{r["counter"]} config=0x%lx total=%lu per_run=%lu\\n", (unsigned long)XSAI_PROF_CONFIG_{r["counter"]}, (unsigned long)(end[{i}]-begin[{i}]), (unsigned long)((end[{i}]-begin[{i}])/calls));' for i,r in enumerate(plan)]}
    for name, body in bodies.items():
        lines.append('#define XSAI_PROF_HPM_' + name + ' do { ' + ' '.join(body) + ' } while (0)')
    (destination / 'xsai_prof_events.h').write_text('\n'.join(lines + ['#endif', '']))
    p.dump(destination / 'workload.json', config['workload'])
    p.dump(destination / 'adapter.json', {'adapter': config['adapter'], 'version': 1, 'program': config['program']})
    return {'adapter': config['adapter'], 'sdk': 'xsai-prof.events/v1', 'hpm_plan': plan}


def events(text, kind):
    rows = []
    for line in text.splitlines():
        if line.startswith(PREFIX):
            try:
                row = json.loads(line[len(PREFIX):])
            except ValueError as exc:
                raise RuntimeError('Malformed xsai-prof event') from exc
            p.require(isinstance(row, dict) and row.get('schema') == 'xsai-prof.events/v1', 'Unsupported program event schema')
            if row.get('kind') == kind:
                rows.append(row)
    p.require(len(rows) == 1, 'Expected exactly one program ' + kind + ' event')
    return rows[0]


class ProgramWorkload:
    metric_semantics = 'Uninstrumented RTL cycle delta per declared call, including runner loop/counter/fence overhead; prepare and warmup excluded.'

    def __init__(self, args, config):
        self.args, self.config = args, config
        self.source = Path(args.harness).resolve()

    def capture_path(self):
        return None

    def lock(self):
        directory = self.source / 'build'
        directory.mkdir(exist_ok=True)
        return (directory / '.xsai-kda.lock').open('a')

    def build(self, run, mode, instrument):
        values = {'source': str(self.source), 'mode': mode, 'instrument': instrument}
        program = self.config['program']
        command = [value.format(**values) for value in program['build']]
        env = {**os.environ, 'XSAI_PROF_MODE': mode, 'XSAI_PROF_INSTRUMENT': instrument, 'XSAI_PROF_SDK': str(self.source/'.xsai-prof')}
        from xsai_prof.paths import runtime_locks
        locks = runtime_locks(); locks.mkdir(parents=True, exist_ok=True)
        with (locks / '.image-build.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run.command(command, 'build-' + mode, cwd=self.source, env=env)
        paths = []
        for key, suffix in [('image', '.bin'), ('elf', '.elf')]:
            original = (self.source / program[key].format(**values)).resolve()
            p.require(original.is_relative_to(self.source) and original.is_file(), 'Program artifact missing/outside source: ' + str(original))
            paths.append(run.artifact(original, mode + suffix))
        if instrument == 'trace':
            encodings = roi.elf_instruction_encodings(paths[1], self.config.get('objdump'), self.config.get('objdump_mattr'))
            p.require(all(((i << 20) | 0x13) in encodings.values() for i in (1441,1442)), 'Program trace ELF lacks outer ROI markers')
        return paths

    def correctness(self, text):
        row = events(text, 'correctness')
        p.require(row.get('workload_id') == self.config['workload']['id'] and row.get('passed') == 1 and row.get('failed') == 0, 'Program correctness failed or workload differs')
        self.correctness_selection = self.selection(text)
        return {'passed': 1, 'failed': 0, 'reported_skipped': 0, 'contract': 'xsai-prof.events/v1'}

    def selection(self, text):
        selection = events(text, 'implementation')
        p.require(selection.get('workload_id') == self.config['workload']['id'] and isinstance(selection.get('provider'), str) and selection['provider'], 'Program implementation identity missing')
        return selection

    def measurements(self, text):
        row = events(text, 'measurement'); workload = self.config['workload']
        p.require(row.get('workload_id') == workload['id'] and row.get('calls') == workload['measurement']['calls'] and row.get('warmup') == workload['measurement']['warmup'], 'Program workload id or call counts differ')
        for key in ('cycles', 'instret'):
            p.require(type(row.get(key)) is int and row[key] > 0, 'Program counters must be positive integer deltas')
        selection = self.selection(text)
        if hasattr(self, 'correctness_selection'):
            p.require(selection == self.correctness_selection, 'Measured implementation differs from correctness implementation')
        self.run.data['actual_implementation'] = selection
        return [{'op': workload['id'], 'unit': 'PROGRAM', 'cycles_per_run': row['cycles']/row['calls'],
                 'instret_per_run': row['instret']/row['calls'], 'ipc': row['instret']/row['cycles'], 'elements_per_cycle': None}]

    def hpm(self, text, coding):
        rows = core.hpm_measurements(text, coding)
        for row in rows:
            row['per_run'] = row['total'] / self.config['workload']['measurement']['calls']
        return rows

    def trace_tables(self):
        return self.config['program']['trace_tables']

    def analyze(self, run, database, elf):
        return core.analyze(self.args, run, database, elf)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--mode', choices=['perf', 'hpm', 'trace'], required=True)
    parser.add_argument('--runs', type=Path, required=True)
    parser.add_argument('--noop-home', type=Path)
    args = parser.parse_args(); config = p.read_json(args.config); config = config.get('config', config)
    values = dict(harness=str(args.source), runs=str(args.runs), kernel=config['workload']['id'], case=None,
        backend='program', mode=args.mode, noop_home=str(args.noop_home or config['noop_home']),
        rtl_config=config['rtl_config'], emulator=config.get('emulator') if not args.noop_home else None,
        trace_db_dir=config.get('trace_db_dir'), dram_config=config.get('dram_config'), fork=False, window=1, top=30,
        isolate_outputs=bool(args.noop_home), memory_trace=config.get('memory_trace', False), trace_scope='full')
    values.update({k:config.get(k) for k in ('objdump','addr2line','readelf','objdump_mattr')})
    ns = argparse.Namespace(**values); run = core.Run(ns, 'rtl'); adapter = ProgramWorkload(ns, config); adapter.run = run
    env = config['environment']
    compiler = Path(env['LLVM_HOME'])/'bin/clang' if config['toolchain'] == 'LLVM' else Path(shutil.which('riscv64-linux-gnu-gcc'))
    harness = config['program'].get('harness', [])
    p.require(isinstance(harness, list) and all(isinstance(v,str) and not Path(v).is_absolute() and '..' not in Path(v).parts for v in harness), 'Invalid harness files')
    files = [args.source/v for v in harness] + [v for v in (args.source/'.xsai-prof').rglob('*') if v.is_file()]
    p.require(all(v.is_file() for v in files), 'Declared harness file missing')
    run.data.update(workload_contract={'adapter':config['adapter'],'version':1,'workload':config['workload'],'program':config['program']},
        arch=config['arch'], toolchain=config['toolchain'], compiler={'path':str(compiler),'sha256':p.digest(compiler)},
        runtime_source=core.source_identity(Path(env['AM_HOME'])),
        build_environment={k:env.get(k) for k in ('AM_HOME','LLVM_HOME','RISCV','MARCH')},
        build_overrides={k:env.get(k) for k in env if k not in ('AM_HOME','LLVM_HOME','RISCV','MARCH')},
        rvv_enable=None, test_harness={str(v.relative_to(args.source)):p.digest(v) for v in files})
    run.save()
    try:
        from xsai_prof.collector.rtl import execute
        execute(ns,run,adapter); run.finish()
    except BaseException as exc:
        run.data.update(status='failed',error=str(exc));run.save();raise


if __name__ == '__main__':
    main()
