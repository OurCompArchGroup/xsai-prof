"""Resolve metric availability from a verified report."""
from pathlib import Path

from xsai_prof.common.metrics import METRICS, SECTIONS, SETS, selection
from xsai_prof.storage.trace import has_rolling_samples


def availability(section, report):
    if report is None:
        return 'requires_evidence', 'No report supplied; capability is not a measured value'
    if section == 'performance':
        return report['sections']['performance']['status'], None
    block = report['sections']['hpm' if section == 'hpm' else 'trace']
    if block['status'] != 'available':
        return 'unavailable', block.get('reason', 'Evidence missing')
    if section == 'ame':
        cute = block['cute']
        return cute['status'], cute.get('reason') or (None if cute['status'] == 'available' else 'Task scope absent')
    if section == 'memory':
        memory = block.get('memory', {})
        status = memory.get('status', 'unavailable')
        return status, (None if status == 'available' else memory.get('reason', 'No reviewed actual-interface capture'))
    if section == 'source':
        if not any(p.get('archived_source') for p in block['pcs']):
            return 'partial', 'ELF mapping available; verified archived source text may be absent'
    if section == 'hpm' and not block['encoding_resolved']:
        return 'partial', 'Some selectors are unresolved; do not infer hardware event meaning'
    return 'available', None


def metric_availability(name, section, report):
    status, reason = availability(section, report)
    if report is None or status == 'unavailable':
        return status, reason
    if name in ('compute_throughput', 'memory_throughput'):
        key = name.split('_')[0]
        if not any(key in m.get('throughput', {}) for m in report['sections']['performance']['measurements']):
            return 'unavailable', 'Requires a calibrated RTL pipeline window.'
    if name == 'rolling_retirements':
        database = Path(report['sections']['trace']['run']) / 'chiseldb.db'
        if not has_rolling_samples(database):
            return 'unavailable', 'No recorded ROB rolling sample.'
    memory_metrics = {
        'ame_read_payload_bytes': 'read_payload_bytes', 'ame_read_service_cycles': 'read_completion_latency',
        'ame_read_outstanding_max': 'read_outstanding_max',
        'ame_read_return_backpressure_cycles': 'read_return_backpressure_cycles'}
    cpu_metrics = {'cpu_read_request_enabled_bytes': 'demand_read_request_enabled_bytes',
        'rvv_read_request_enabled_bytes': 'rvv_read_request_enabled_bytes',
        'cpu_pma_store_enabled_bytes': 'pma_store_known_enabled_bytes',
        'cpu_l1_status_responses': 'observed_l1_statuses'}
    if name in memory_metrics or name in cpu_metrics:
        block = report['sections']['trace'].get('memory', {})
        if name in cpu_metrics:
            block = block.get('cpu', {})
        key = (memory_metrics if name in memory_metrics else cpu_metrics)[name]
        if block.get('status') != 'available' or block.get('metrics', {}).get(key) is None:
            return 'unavailable', 'Required reviewed interface metric was not observed; missing is not zero'
    if name in ('instructions_per_call', 'elements_per_cycle'):
        key = 'instret' if name == 'instructions_per_call' else 'elements_per_cycle'
        values = [v for m in report['sections']['performance']['measurements'] for v in m.get(key, [])]
        if not values or all(v is None for v in values):
            return 'unavailable', 'Metric was not recorded by the performance harness'
        if any(v is None for v in values):
            return 'partial', 'Some performance repeats lack this metric'
    if name == 'source_location':
        mapped = [p.get('source') not in (None, '', 'N/A', '??:0', '??:?') for p in report['sections']['trace']['pcs']]
        if not any(mapped):
            return 'unavailable', 'No source line mapping in the recorded ELF'
        if not all(mapped):
            return 'partial', 'Some ROI PCs lack source line mapping'
    return status, reason


def catalog(kind, report=None):
    if kind == 'sets':
        rows = [{'name': name, 'sections': parts, 'diagnostics': selection(preset=name)['diagnostics']}
                for name, parts in SETS.items()]
    elif kind == 'sections':
        rows = [{'name': name, **data, 'status': availability(name, report)[0],
                 'reason': availability(name, report)[1]} for name, data in SECTIONS.items()]
    else:
        rows = [{'name': name, 'section': section, 'source': SECTIONS[section]['source'],
                 'unit': unit, 'scope': scope, 'json_path': path, 'limitations': limitation,
                 'required_modes': ['perf', *SECTIONS[section]['modes']],
                 'status': metric_availability(name, section, report)[0], 'reason': metric_availability(name, section, report)[1]}
                for name, section, unit, scope, path, limitation in METRICS]
        if report and report['sections']['hpm']['status'] == 'available':
            for c in report['sections']['hpm']['counters']:
                resolved = c['encoding_resolved']
                rows.append({'name': 'hpm.counter.' + str(c['counter']), 'section': 'hpm',
                             'source': 'Recorded RTL HPM coding', 'unit': 'selector-defined events/call',
                             'scope': 'instrumented measured harness', 'selector': c['config'],
                             'events': c['rtl_event_names'], 'operators': c['operators'],
                             'printed_label': c['upstream_label'],
                             'printed_label_matches_rtl': c.get('upstream_label_matches_rtl'),
                             'explanation_command': 'xsai-prof hardware REPORT --output NEW_DIR',
                             'status': 'available' if resolved else 'unresolved',
                             'reason': None if resolved else 'RTL event selector not decoded',
                             'value_per_call': c['per_run'] if resolved else None})
    return {'schema': 'xsai-prof.catalog/v1', 'kind': kind, 'evidence_verified': report is not None, 'items': rows}
