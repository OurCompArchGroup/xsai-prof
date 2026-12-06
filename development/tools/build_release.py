#!/usr/bin/env python3
"""Build sdist -> wheel offline and record artifacts; never publish or push."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(output):
    output = output.resolve()
    if output.exists():
        raise RuntimeError('Release output must be a new directory')
    output.mkdir(parents=True)
    log_path = output / 'build.log'
    commands = []
    with log_path.open('w') as log, tempfile.TemporaryDirectory(prefix='xsai-prof-release-') as tmp:
        temp = Path(tmp)

        def run(command, cwd):
            commands.append({'argv': command, 'cwd': str(cwd)})
            subprocess.run(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, check=True)

        run([sys.executable, '-m', 'development.tools.package_build', str(output)], ROOT)
        sdist = next(output.glob('*.tar.gz'))
        unpacked = temp / 'source'
        unpacked.mkdir()
        with tarfile.open(sdist) as archive:
            for member in archive.getmembers():
                target = (unpacked / member.name).resolve()
                if not target.is_relative_to(unpacked) or member.issym() or member.islnk():
                    raise RuntimeError('Unsafe source distribution member')
            if hasattr(tarfile, 'data_filter'):
                archive.extractall(unpacked, filter='data')
            else:
                archive.extractall(unpacked)
        source = next(unpacked.iterdir())
        run([sys.executable, '-m', 'pip', 'wheel', '.', '--no-deps', '--no-build-isolation',
             '--no-index', '-w', str(output)], source)
    wheel = next(output.glob('*.whl'))
    with zipfile.ZipFile(wheel) as archive:
        members = {name: hashlib.sha256(archive.read(name)).hexdigest()
                   for name in archive.namelist() if not name.endswith('/')}
        required = ['xsai_prof/cli.py', 'xsai_prof/native_report.py', 'xsai_prof/collection/configuration.py', 'xsai_prof/analysis/ame_memory.py',
                    'xsai_prof/analysis/activity.py', 'xsai_prof/ui/activity.css', 'xsai_prof/ui/activity.js',
                    'xsai_prof/ui/report.js', 'xsai_prof/ui/tables.css', 'xsai_prof/ui/sampling.js', 'xsai_prof/analysis/sampling.py',
                    'xsai_prof/analysis/rtl/pm_clock.py',
                    'xsai_prof/analysis/roi.py', 'xsai_prof/resources/docs/quickstart.md',
                    'xsai_prof/collection/workload.py', 'xsai_prof/collection/rtl.py',
                    'xsai_prof/collection/guest/xsai_prof.h',
                    'xsai_prof/resources/platforms/xsai-single-core-rtl.json',
                    'xsai_prof/resources/workloads/vector-add/workload.json',
                    'xsai_prof/resources/workloads/gemm/workload.json',
                    'xsai_prof/resources/workloads/gemm/main.c', 'xsai_prof/resources/workloads/gemm/kernel.c',
                    'xsai_prof/resources/workloads/vector-add/kernel.c',
                    'xsai_prof/resources/workloads/gemm/build.py',
                    'xsai_prof/resources/workloads/gemm/Makefile',
                    'xsai_prof/resources/docs/reference/workloads.md',
                    'xsai_prof/resources/docs/README.md',
                    'xsai_prof/ui/workbench.html', 'xsai_prof/ui/elements.js', 'xsai_prof/ui/cute.js',
                    'xsai_prof/ui/cute.css', 'xsai_prof/commands/cute.py']
        license_files = [name for name in members
                         if name.endswith(('.dist-info/LICENSE', '.dist-info/licenses/LICENSE'))]
        if len(license_files) != 1 or members[license_files[0]] != digest(ROOT / 'LICENSE'):
            raise RuntimeError('Project license missing or changed in wheel')
        if any(name.startswith('xsai_prof/kda_') or name == 'xsai_prof/xsai_kda.py'
               for name in members):
            raise RuntimeError('Obsolete runtime modules in wheel')
        if not all(name in members for name in required):
            raise RuntimeError('Release resources missing from wheel')
    result = {'schema': 'xsai-prof.release/v1', 'status': 'built',
        'publication': 'not_published', 'python': sys.version.split()[0], 'commands': commands,
        'artifacts': {path.name: digest(path) for path in (sdist, wheel, log_path)},
        'wheel_members': members,
        'validation': 'Build integrity only. See the independent software/install/RTL acceptance records.'}
    (output / 'release.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'status': 'built', 'output': str(output), 'artifacts': result['artifacts']}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    build(args.output)
