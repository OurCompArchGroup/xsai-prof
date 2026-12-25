"""Setuptools build hooks for the XSAI-Prof distribution."""
import argparse
from pathlib import Path

from setuptools.build_meta import build_sdist
from setuptools.command.build_py import build_py


class BuildProfiler(build_py):
    def run(self):
        super().run()
        docs = Path(self.build_lib) / 'xsai_prof/resources/docs'
        for source in sorted(Path('docs').rglob('*.md')):
            target = docs / source.relative_to('docs')
            target.parent.mkdir(parents=True, exist_ok=True)
            self.copy_file(str(source), str(target))
        assets = Path(self.build_lib) / 'xsai_prof/resources'
        for directory, names in (
            ('workloads/gemm', ('workload.json', 'README.md', 'main.c', 'kernel.c', 'Makefile', 'build.py')),
            ('workloads/vector-add-relu', ('workload.json', 'README.md', 'build.py', 'Makefile', 'main.c', 'kernel.c')),
            ('workloads/vector-add', ('workload.json', 'README.md', 'build.py', 'Makefile', 'main.c', 'kernel.c')),
            ('platforms', ('xsai-single-core-rtl.json', 'README.md')),
        ):
            target = assets / directory
            target.mkdir(parents=True, exist_ok=True)
            for name in names:
                self.copy_file(str(Path(directory) / name), str(target / name))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Build the source distribution.")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build_sdist(str(args.output.resolve()))
