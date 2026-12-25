"""Source and call navigation from archived code and ordered guest retirements."""
from collections import Counter
import hashlib
from pathlib import PurePosixPath
import re
import subprocess
import zipfile


def source_files(pcs, archive):
    files = {}
    wanted = {a['file']: a['sha256'] for pc in pcs if (a := pc.get('archived_source')) and a.get('sha256')}
    with zipfile.ZipFile(archive) as zipped:
        for name, digest in wanted.items():
            data = zipped.read(name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('Archived source differs from instruction mapping: ' + name)
            files[name] = data.decode(errors='replace').splitlines()
    return files


def inline_sites(pcs, elf, addr2line, files):
    """Resolve measured PCs in one DWARF lookup, preserving innermost-first order."""
    if not pcs or not addr2line:
        return {}
    addresses = {int(row['pc'], 16): row['pc'] for row in pcs}
    result = subprocess.run([addr2line, '-a', '-f', '-i', '-C', '-e', str(elf)],
                            input=''.join(f'0x{pc:x}\n' for pc in addresses),
                            capture_output=True, text=True, errors='replace')
    if result.returncode:
        return {}
    chains = {}
    for block in re.split(r'(?m)^(?=0x[0-9a-fA-F]+$)', result.stdout):
        lines = block.splitlines()
        if len(lines) < 5 or len(lines) % 2 == 0 or not re.fullmatch(r'0x[0-9a-fA-F]+', lines[0]):
            continue
        pc = addresses.get(int(lines[0], 16))
        frames = []
        for function, location in zip(lines[1::2], lines[2::2]):
            match = re.fullmatch(r'(.+):(\d+)(?: \(discriminator \d+\))?', location)
            if not match or function == '??' or int(match[2]) == 0:
                break
            path, number = match[1], int(match[2])
            names = [name for name in files if name == path or path.endswith('/' + name)]
            frame = {'function': function, 'file': PurePosixPath(path).name, 'line': number}
            if len(names) == 1 and number <= len(files[names[0]]):
                frame.update(file=names[0], archived=True)
            frames.append(frame)
        else:
            if pc is not None:
                chains[pc] = frames
    return chains


GPRS = ['zero','ra','sp','gp','tp','t0','t1','t2','s0','s1',
        *('a'+str(i) for i in range(8)), *('s'+str(i) for i in range(2,12)), 't3','t4','t5','t6']
REG = re.compile(r'\b(?:' + '|'.join(GPRS) + r'|fp|[xv](?:[12]?\d|3[01]))\b')
WRITE_FIRST = set('add addi addw addiw sub subw mul mulw div divu rem and andi or ori xor xori '
                  'sll slli srl srli sra srai slt sltu slti sltiu sh1add sh2add sh3add neg negw '
                  'mv li lui auipc sext.w zext.w ld lw lwu lh lhu lb lbu'.split())
READ_ONLY = set('sb sh sw sd beq bne blt bltu bge bgeu beqz bnez blez bgez bltz bgtz jr'.split())


def operand_access(instruction, vector_sew):
    text = instruction.partition('<')[0].strip()
    parts = text.split(None, 1)
    op, operands = (parts + ['', ''])[:2]
    regs = [GPRS[int(r[1:])] if r.startswith('x') else 's0' if r == 'fp' else r
            for r in REG.findall(operands)]
    if op in WRITE_FIRST and regs:
        return regs[1:], regs[:1]
    if op in READ_ONLY or op in ('msetcfg', 'msettilek', 'msettilem', 'msettilen',
                                  'mlae8', 'mlbe8', 'msce32', 'mqma', 'mzero.acc', 'msyncreset', 'mrelease', 'macquire'):
        # CUTE tile and accumulator dependencies are recorded by the CUTE analyzer.
        return regs, []
    if op in ('jal', 'jalr', 'call'):
        if ',' in operands and regs:
            return regs[1:], regs[:1]
        return regs, ['ra']
    if op == 'ret':
        return ['ra'], []
    if op in ('j','nop','fence','fence.i'):
        return [], []
    if op in ('vsetvli','vsetivli') and regs:
        return regs[1:], regs[:1]
    if vector_sew and 'v0.t' not in operands and regs:
        if op == f'vle{vector_sew}.v' or re.fullmatch(r'v(?:add|sub|and|or|xor)\.(?:vv|vx|vi)', op):
            return regs[1:], regs[:1]
        if op == f'vse{vector_sew}.v':
            return regs, []
    return None


def instruction_navigation(data):
    timeline = data.get('timeline') or {}
    selection = timeline.get('cpu_selection') or {}
    events = sorted((e for e in timeline.get('events', []) if e.get('domain') == 'cpu'
                     and e.get('kind') in ('commit','residence') and e.get('sn') is not None),
                    key=lambda e: e['sn'])
    if (not events or selection.get('instructions_in_roi') != len(events)
            or len({e['sn'] for e in events}) != len(events)
            or len({e.get('hart', 0) for e in events}) != 1
            or selection.get('truncated') or (data.get('collector') or {}).get('mode') != 'full'):
        return {}
    writers, edges, stack, calls = {}, Counter(), [], []
    vector_sew = None
    for i, e in enumerate(events):
        asm, pc = e['name'], e['pc']
        op = asm.split()[0] if asm else ''
        if op.startswith('vset'):
            config = re.search(r'\be(8|16|32|64),\s*m1\b', asm)
            vector_sew = config.group(1) if config else None
            # The next vector configuration can change group width and lane coverage.
            writers = {k: v for k,v in writers.items() if not k.startswith('v')}
        access = operand_access(asm, vector_sew)
        if access is None:
            writers.clear()
            vector_sew = None
        else:
            reads, writes = access
            for reg in sorted(set(reads) & writers.keys()):
                edges[writers[reg], pc, reg] += 1
            for reg in writes:
                if reg != 'zero':
                    writers[reg] = pc
        if i + 1 >= len(events):
            continue
        following = events[i + 1]
        if op in ('jal','jalr','call') and access and access[1] == ['ra']:
            call = {'caller': e['function'], 'call_pc': pc, 'callee': following['function'],
                    'entry_pc': following['pc'], 'begin': following['end'], 'begin_sn': following['sn'], 'depth': len(stack),
                    'parent': stack[-1] if stack else None}
            calls.append(call)
            stack.append(len(calls) - 1)
        elif op in ('ret','jr') and stack and (op == 'ret' or asm.strip() == 'jr ra'):
            caller = calls[stack[-1]]
            if (e['function'] == caller['callee'] and following['function'] == caller['caller']
                    and int(following['pc'],16)-int(caller['call_pc'],16) in (2,4)):
                caller['end'] = e['end']
                caller['end_sn'] = e['sn']
                stack.pop()
            else:
                stack.clear()
    return {'calls': calls, 'register_edges': [
        {'producer': a, 'consumer': b, 'register': reg, 'count': count}
        for (a,b,reg),count in edges.items()]}
