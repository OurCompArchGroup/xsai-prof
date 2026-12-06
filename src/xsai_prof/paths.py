"""Separate installed code/resources from external, writable workspaces."""
import os
from pathlib import Path

CODE = Path(__file__).resolve().parent
SOURCE_ROOT = CODE.parents[1] if CODE.parent.name == 'src' else CODE.parent
SOURCE_TREE = CODE == SOURCE_ROOT / 'src/xsai_prof' and (SOURCE_ROOT / 'pyproject.toml').is_file()
ROOT = Path(os.environ.get('XSAI_PROF_ROOT', str(SOURCE_ROOT if SOURCE_TREE else Path.cwd()))).resolve()
ADAPTER = CODE / 'adapter.py'

def runtime_locks():
    return Path(os.environ.get('XSAI_PROF_STATE_HOME', str(Path.home() / '.cache/xsai-prof'))) / 'locks'
