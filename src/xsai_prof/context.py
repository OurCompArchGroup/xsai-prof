"""Capture Python launch sites and nested XSAI ranges for an offline report."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
from pathlib import Path
import traceback

_ranges = ContextVar('xsai_ranges', default=())


@contextmanager
def xsai_range(name):
    """Mark a model phase in the current Python execution context."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError('Range name must be a nonempty string')
    token = _ranges.set((*_ranges.get(), name))
    try:
        yield
    finally:
        _ranges.reset(token)


def launch(operator, callee, occurrence):
    """Record a launch; occurrence is one-based among calls to this guest symbol."""
    if type(occurrence) is not int or occurrence < 1 or not all(
            isinstance(s, str) and s.strip() for s in (operator, callee)):
        raise ValueError('Specify operator, guest symbol and positive call number')
    return dict(operator=operator, callee=callee, occurrence=occurrence,
                ranges=list(_ranges.get()),
                frames=[[f.name, Path(f.filename).name, f.lineno]
                        for f in traceback.extract_stack()[:-1]])


def _bind(analysis, launches):
    calls = analysis.get('instruction_navigation', {}).get('calls', [])
    by_symbol = {}
    for call in calls:
        by_symbol.setdefault(call['callee'], []).append(call)
    if not isinstance(launches, list) or not launches:
        raise ValueError('Expected a nonempty list of launches')
    for entry in launches:
        if not isinstance(entry, dict):
            raise ValueError('Invalid launch')
        n = entry.get('occurrence')
        frames, ranges = entry.get('frames'), entry.get('ranges')
        if not (type(n) is int and n > 0 and isinstance(frames, list) and
                isinstance(ranges, list) and all(isinstance(v, str) and v.strip()
                for v in [entry.get('operator'), entry.get('callee'), *ranges]) and
                all(isinstance(f, list) and len(f) == 3 and isinstance(f[0], str)
                    and isinstance(f[1], str) and type(f[2]) is int for f in frames)):
            raise ValueError('Invalid launch fields')
        matches = by_symbol.get(entry['callee'], [])
        if n > len(matches) or 'launch' in matches[n-1]:
            raise ValueError(f"Missing or duplicate guest call: {entry['callee']} #{n}")
        matches[n-1]['launch'] = entry


def save_context(report, launches, output):
    """Bind launch metadata to the exact native report produced by a run."""
    from .storage.native_report import document
    from .reports import digest
    report = Path(report)
    _bind(document(report, 'analysis'), launches)
    with Path(output).open('x', encoding='utf-8') as stream:
        json.dump(dict(report=digest(report), launches=launches), stream)


def attach_context(analysis, report, path):
    from .reports import digest
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(data, dict) or data.get('report') != digest(report):
        raise ValueError('Launch context belongs to a different report')
    _bind(analysis, data.get('launches'))
