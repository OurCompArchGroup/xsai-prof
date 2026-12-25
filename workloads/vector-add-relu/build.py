"""Example-owned build hook; the profiler does not need to know this Makefile."""
import json
from pathlib import Path
import subprocess
import sys

source=Path(sys.argv[1]);mode=sys.argv[2];instrument=sys.argv[3]
w=json.loads((source/'.xsai-prof/workload.json').read_text())
assert w['op']=='add_relu' and len(w['inputs'])==2 and w['inputs'][0]==w['inputs'][1]==w['outputs'][0]
assert len(w['inputs'][0]['shape'])==1 and w['inputs'][0]['dtype']=='i32' and w['inputs'][0]['layout']=='row-major'
assert w['parameters']=={} and w['measurement']['scope']=='pipeline'
assert w['correctness']=={'reference':'scalar-integer','input_generation':'rvv-add-v1','rtol':0,'atol':0}
values={'PROBE_N':w['inputs'][0]['shape'][0],'PROBE_ID':json.dumps(w['id']),
        'PROBE_TEST':int(mode=='test'),'PROBE_WARMUP':w['measurement']['warmup'],'PROBE_CALLS':w['measurement']['calls']}
build=source/'build';build.mkdir(exist_ok=True)
(build/'probe_config.h').write_text('\n'.join('#define '+k+' '+str(v) for k,v in values.items())+'\n')
subprocess.run(['make','image','ARCH=riscv64-xs','TOOLCHAIN=LLVM','MODE='+mode,'INSTRUMENT='+instrument],cwd=source,check=True)
