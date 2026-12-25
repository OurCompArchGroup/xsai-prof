"""Replay a timed program image to read its pipeline counters."""
from pathlib import Path
import tempfile

from xsai_prof import reports
from xsai_prof.analysis.operator.throughput import calibration, dump_args, measurement_window, summarize, window_counts
from xsai_prof.analysis.operator.workload_hardware import hardware_window
from xsai_prof.collector.workload import events


def collect(run, command, env, perf_text):
    reference = calibration(run.data['rtl'])
    if not reference:
        return
    measurement = events(perf_text, 'measurement')
    with tempfile.TemporaryDirectory(prefix='sol-', dir=run.path) as tmp:
        directory = Path(tmp)
        (directory / 'build').mkdir()
        env = dict(env, NOOP_HOME=str(directory))
        # Replay the exact timing image. Keep both original and replay logs.
        replay = [str(v) for v in command]
        if '--dramsim3-outdir' in replay:
            pos = replay.index('--dramsim3-outdir')
            del replay[pos:pos+2]
        def invoke(phase, extra):
            dram = directory / phase
            dram.mkdir()
            return run.command(replay + ['--dramsim3-outdir', str(dram), *extra],
                               'throughput-' + phase, cwd=directory, env=env)

        log = invoke('lifetime', ['--dump-db', '--dump-select-db', 'lifetime CUTE'])
        reports.require('HIT GOOD TRAP' in log and events(log, 'measurement') == measurement,
                        'Timing image replay differs from performance run')
        db, = (directory / 'build').glob('*.db')
        window = measurement_window(db, measurement['cycles'])
        if window is None:
            return
        log = invoke('counters', dump_args(window))
    counts = window_counts(log, window)
    result = summarize(reference, window, counts)
    result['hardware'] = hardware_window(log, window, reference, counts)
    run.data['measurements'][0]['throughput'] = result
