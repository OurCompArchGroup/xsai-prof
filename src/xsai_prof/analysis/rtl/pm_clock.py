"""Match single-core x86-64 DPI callback observations to the same trace database."""
from collections import defaultdict
from pathlib import Path
import re
import sqlite3


def observer_script(rolling):
    commands = ['set pagination off', 'set confirm off', 'set disable-randomization off',
                'set print thread-events off']
    writers = [(f'CUTE{kind}Event', 'XSAI_ANCHOR '+kind, '$rdi') for kind in ('Load','Compute','Store')]
    if rolling:
        writers.extend([('ipc_rolling_0','XSAI_PM_CLOCK','$rdx'),
                        ('xsai_issue_active_rolling_0','XSAI_ISSUE_CLOCK','$rdx'),
                        ('TLAEvent','XSAI_TLA_CLOCK','*(unsigned long long*)($rsp+72)')])
    for writer, label, argument in writers:
        commands.extend([f'break *{writer}_write','commands','silent',
                         f'printf "{label} %llu %llu\\n", (unsigned long long){argument}, *(unsigned long long*)&global_tick_acc',
                         'continue','end'])
    return '\n'.join([*commands, 'run', 'quit $_exitcode', ''])


def mappings(database, log):
    observations = defaultdict(list)
    with Path(log).open(errors='replace') as stream:
        for line in stream:
            match = re.search(r'(XSAI_(?:PM|ISSUE|TLA)_CLOCK|XSAI_ANCHOR (?:Load|Compute|Store)) (\d+) (\d+)', line)
            if match:
                observations[match[1]].append((int(match[2]), int(match[3])))
    result = {}
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        domains = ['rob','cute']
        for domain, label in [('issue','XSAI_ISSUE_CLOCK'),('tilelink','XSAI_TLA_CLOCK')]:
            if observations[label]:
                domains.append(domain)
        for domain in domains:
            offsets, stamps = set(), []
            sources = [('ipc_rolling_0','XSAI_PM_CLOCK','STAMP')] if domain == 'rob' else [
                (f'CUTE{kind}Event','XSAI_ANCHOR '+kind,'SEQID') for kind in ('Load','Compute','Store')]
            if domain == 'issue':
                sources = [('xsai_issue_active_rolling_0','XSAI_ISSUE_CLOCK','STAMP')]
            if domain == 'tilelink':
                sources = [('TLAEvent','XSAI_TLA_CLOCK','STAMP')]
            for table, label, key in sources:
                rows = db.execute(f'SELECT {key},STAMP FROM {table} ORDER BY ID').fetchall()
                observed = observations[label]
                if len(rows) != len(observed) or any(row[0] != anchor[0] for row,anchor in zip(rows,observed)):
                    raise ValueError('DPI observations differ from '+table)
                for (_,stamp),(_,cpu) in zip(rows,observed):
                    offsets.add(cpu-stamp)
                    stamps.append(stamp)
            if len(offsets)==1 and len(stamps)>1 and min(stamps)<max(stamps):
                result[domain] = {'offset':offsets.pop(), 'first':min(stamps), 'last':max(stamps), 'anchors':len(stamps)}
    return result
