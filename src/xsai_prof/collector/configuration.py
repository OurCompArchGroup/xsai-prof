"""Minimal collection setup and explicit supported-target discovery."""
import json
import os
import shutil
import tempfile
from pathlib import Path

from xsai_prof import reports as p


def target_support(receipt):
    from xsai_prof.collector.rtl.observer import reviewed, cpu_reviewed, ame_read_reviewed
    matched = reviewed(receipt)
    return {
        'status': 'reviewed' if matched else 'unreviewed',
        'target': 'XSAI DefaultMatrixConfig, single core, DRAMsim3' if matched else None,
        'emulator_sha256': receipt.get('emulator', {}).get('sha256'),
        'configuration': receipt.get('configuration'),
        'coverage': {'ame_requests': matched, 'ame_read_returns': ame_read_reviewed(receipt),
                     'ordinary_cpu_rvv_requests': cpu_reviewed(receipt),
                     'dram_bytes': False, 'architectural_load_latency': False},
        'reason': 'Exact reviewed receipt and observer identities match; live collection still requires external dependencies.' if matched else
                  'This receipt is outside the reviewed observer set. Generic collection can work, but reviewed memory semantics are unavailable.',
    }


def default_platform():
    home = os.environ.get('XDG_CONFIG_HOME')
    return (Path(home) if home else Path.home() / '.config') / 'xsai-prof/platform.json'


def add_parser(commands):
    init = commands.add_parser('init', help='Discover and check the RTL platform on this host')
    init.add_argument('--rtl', required=True, type=Path, help='RTL checkout, build directory, or emulator executable')
    init.add_argument('--rtl-config', type=Path, help='Matching rtl-config.json if stored separately')
    init.add_argument('--dram-config', type=Path, help='Local copy of the recorded DRAMsim3 .ini file')
    init.add_argument('--trace-db-dir', type=Path, help='Additional ChiselDB output directory for this build')
    init.add_argument('--am-home', type=Path, help='AM runtime directory (default AM_HOME)')
    init.add_argument('--llvm-home', type=Path, help='LLVM directory (default LLVM_HOME or clang on PATH)')
    init.add_argument('--output', '-o', type=Path, help='Platform JSON destination (default per-user config)')


def discover(args, kda):
    rtl = args.rtl.resolve()
    emu = next((path for path in (rtl, rtl / 'emu', rtl / 'build/emu')
                if path.is_file() and os.access(path, os.X_OK)), None)
    p.require(emu, 'Supply --rtl with an executable or a build containing emu')
    candidates = [args.rtl_config] if args.rtl_config else [emu.parent/'rtl-config.json', emu.parent.parent/'rtl-config.json']
    receipt = next((path.resolve() for path in candidates if path.is_file()), None)
    p.require(receipt, 'Supply --rtl-config with the build receipt matching this emulator')
    recorded = p.read_json(receipt)
    p.require(isinstance(recorded, dict) and recorded.get('emulator', {}).get('sha256'),
              'RTL receipt must identify the emulator')
    dram = args.dram_config.resolve() if args.dram_config else None
    if not dram:
        for item in recorded.get('runtime_inputs', []):
            path = receipt.parent / item['path']
            if path.suffix.lower() == '.ini' and not path.is_file():
                raise ValueError('Supply --dram-config with the local copy of ' + path.name)
    kda.validate_rtl_inputs(receipt, emu, dram)
    am = args.am_home or os.environ.get('AM_HOME')
    p.require(am and (Path(am)/'Makefile.app').is_file(), 'Set AM_HOME or supply --am-home with the AM runtime')
    llvm = args.llvm_home or os.environ.get('LLVM_HOME')
    if not llvm and shutil.which('clang'):
        llvm = Path(shutil.which('clang')).resolve().parent.parent
    p.require(llvm, 'Set LLVM_HOME or supply --llvm-home with the target LLVM toolchain')
    llvm = Path(llvm).resolve()
    tools = {}
    for tool in ('clang', 'llvm-objdump', 'llvm-addr2line'):
        path = llvm/'bin'/tool
        p.require(path.is_file() and os.access(path, os.X_OK), 'Missing LLVM tool: ' + str(path))
        tools[tool] = str(path)
    for name in ('make', 'riscv64-linux-gnu-gcc'):
        p.require(shutil.which(name), 'Add ' + name + ' to PATH for the bundled workloads')
    readelf = llvm/'bin/llvm-readelf'
    reader = str(readelf) if os.access(readelf, os.X_OK) else shutil.which('readelf')
    p.require(reader, 'Install readelf or llvm-readelf')
    config = {'emulator': str(emu), 'rtl_config': str(receipt),
              'environment': {'AM_HOME': str(Path(am).resolve()), 'LLVM_HOME': str(llvm)},
              'objdump': tools['llvm-objdump'], 'addr2line': tools['llvm-addr2line'], 'readelf': reader,
              'objdump_mattr': '+matrix-xuantie-0.6'}
    if dram:
        config['dram_config'] = str(dram)
    if args.trace_db_dir:
        p.require(args.trace_db_dir.is_dir(), '--trace-db-dir must be an existing directory')
        config['trace_db_dir'] = str(args.trace_db_dir.resolve())
    return config


def dispatch(args, kda):
    output = (args.output or default_platform()).absolute()
    p.require(not output.exists(), 'Platform already exists: ' + str(output))
    config = discover(args, kda)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staging = Path(tmp)/'platform.json'
        staging.write_text(json.dumps(config, indent=2) + '\n')
        os.link(staging, output)
    print(json.dumps({'status':'created','platform':str(output)}, indent=2))
