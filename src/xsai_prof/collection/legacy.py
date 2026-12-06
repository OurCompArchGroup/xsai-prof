"""Explicit compatibility adapter for the historical Makefile executable harness."""
from pathlib import Path
from xsai_prof import adapter as legacy


class LegacyWorkload:
    metric_semantics = "uninstrumented RTL cycles/run; Gop/s and peak% depend on upstream model assumptions"

    def __init__(self, args, api=legacy):
        self.args, self.api = args, api

    def capture_path(self):
        from xsai_prof.collection.capture import RECEIPT
        return Path(self.args.harness).resolve() / RECEIPT

    def lock(self):
        return self.api.harness_lock(self.args)

    def build(self, run, mode, instrument):
        return self.api.image(self.args, run, mode, instrument)

    def correctness(self, text):
        return self.api.check_correctness(text)

    def measurements(self, text):
        return self.api.performance_rows(text)

    def hpm(self, text, coding):
        return self.api.hpm_measurements(text, coding)

    def trace_tables(self):
        return ['lifetime', 'CUTE'] if self.args.backend == 'ame' else ['lifetime']

    def analyze(self, run, database, elf):
        return self.api.analyze(self.args, run, database, elf)
