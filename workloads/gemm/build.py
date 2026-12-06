"""Example-owned build hook; the profiler does not need to know this Makefile."""
import json
from pathlib import Path
import subprocess
import sys

source=Path(sys.argv[1]);mode=sys.argv[2];instrument=sys.argv[3]
w=json.loads((source/'.xsai-prof/workload.json').read_text())
m, k = w['inputs'][0]['shape']
kb, n = w['inputs'][1]['shape']
assert w['op'] == 'gemm' and kb == k and w['outputs'][0]['shape'] == [m, n]
assert 0 < m <= 128 and 0 < k <= 64 and 0 < n <= 128
assert [(t['dtype'], t['layout']) for t in w['inputs'] + w['outputs']] == [
    ('i8', 'row-major'), ('i8', 'column-major'), ('i32', 'row-major')]
assert w['measurement']['scope'] == 'cute_gemm'
assert w['correctness'] == {'reference':'scalar-integer','input_generation':'gemm-i8-v1','rtol':0,'atol':0}
values={'PROBE_M':m,'PROBE_K':k,'PROBE_N':n,'PROBE_ID':json.dumps(w['id']),
        'PROBE_TEST':int(mode=='test'),'PROBE_WARMUP':w['measurement']['warmup'],'PROBE_CALLS':w['measurement']['calls']}
build=source/'build';build.mkdir(exist_ok=True)
(build/'probe_config.h').write_text('\n'.join('#define '+k+' '+str(v) for k,v in values.items())+'\n')
subprocess.run(['make','image','ARCH=riscv64-xs','TOOLCHAIN=LLVM','MODE='+mode,'INSTRUMENT='+instrument],cwd=source,check=True)
