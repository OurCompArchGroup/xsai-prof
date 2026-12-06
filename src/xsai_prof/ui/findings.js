// Match a repeating compute -> writeback chain on the native CUTE clock.
function serialWriteback(capture){
  if(capture?.status!=='available')return;
  const tasks=(capture.nodes||[]).filter(n=>['Compute','Store'].includes(n.kind))
    .sort((a,b)=>a.issue-b.issue);
  if(tasks.length<4 || tasks.length%2)return;
  const deps=new Set((capture.edges||[]).filter(e=>e.type==='setup' && e.status==='consistent')
    .map(e=>JSON.stringify([e.src,e.dst])));
  for(let i=0;i<tasks.length;i+=2){
    const [c,s]=tasks.slice(i,i+2);
    if(![c,s].every(n=>n.status==='available' && Number.isFinite(n.issue) &&
       Number.isFinite(n.finish) && n.finish>n.issue) || c.kind!=='Compute' || s.kind!=='Store' ||
       c.finish>s.issue || (i && tasks[i-1].finish>c.issue) || !deps.has(JSON.stringify([c.id,s.id])))return;
  }
  // Quote the last complete pair; these timestamps describe the CUTE capture, not a CPU call.
  const [c,s]=tasks.slice(-2);
  return {id:'serial-writeback',node:s,
    evidence:'Across '+tasks.length/2+' captured pairs, compute and writeback never overlapped. '+
      c.id+' took '+formatCount(c.finish-c.issue)+' CUTE cycles; '+s.id+' followed for '+
      formatCount(s.finish-s.issue)+' cycles.'};
}

// Count actual vector instruction sequences within complete calls, not mnemonic totals.
function singleVectorAdd(data,work){
  const timeline=data.timeline||{}, selection=timeline.cpu_selection;
  if(data.collector?.mode!=='full' || !selection || selection.truncated)return;
  const events=(timeline.events||[]).filter(e=>e.domain==='cpu' && ['residence','commit'].includes(e.kind))
    .sort((a,b)=>a.sn-b.sn);
  if(!events.length || events.length!==selection.instructions_in_roi)return;
  const fn=work.measurement.scope, calls=(data.instruction_navigation?.calls||[]).filter(c=>c.callee===fn);
  if(!calls.length || calls.length!==work.measurement.calls)return;
  const shape=work.outputs?.[0]?.shape;
  if(shape?.length!==1 || !Number.isSafeInteger(shape[0]) || shape[0]<=0)return;
  let rounds=0,configPC;
  for(const call of calls){
    if(!Number.isFinite(call.end_sn))return;
    const body=events.filter(e=>e.sn>=call.begin_sn && e.sn<=call.end_sn && e.function===fn);
    const vector=body.filter(e=>/^v/.test(e.name));
    const branches=body.filter(e=>{
      const target=/^b\w+\s+.*?,\s*(0x[0-9a-f]+)\b/i.exec(e.name)?.[1];
      return target && Number(target)<Number(e.pc);
    });
    if(vector.length<10 || vector.length%5 || branches.length!==vector.length/5)return;
    for(let i=0;i<vector.length;i+=5){
      const [cfg,a,b,add,store]=vector.slice(i,i+5);
      if(!/^vsetvli\s+.*\be32,\s*m1\b/.test(cfg.name) ||
          ![a,b].every(e=>/^vle32\.v\s/.test(e.name)) ||
          !/^vadd\.vv\s/.test(add.name) || !/^vse32\.v\s/.test(store.name))return;
      const branch=branches[i/5];
      if(branch.sn<=store.sn || (vector[i+5] && branch.sn>=vector[i+5].sn) ||
         (configPC && cfg.pc!==configPC))return;
      configPC=cfg.pc;rounds++;
    }
  }
  return {id:'one-vector-add',pc:configPC,
    evidence:formatCount(rounds)+' iterations across '+calls.length+' calls. Each iteration configured VL, loaded two vectors, added them and stored one vector.',
    size:shape[0]};
}

function workloadFinding(data,result,work){
  if(!work?.measurement?.scope || result.unit!=='PROGRAM' || result.op!==work.id)return;
  if(work.op==='add')return singleVectorAdd(data,work);
  // Native CUTE records cover the capture. Only attach these to a single-result
  // GEMM with matrix instructions linked to its timed function.
  if(work.op==='gemm' && data.performance.measurements.length===1 &&
     result.throughput?.pipelines?.some(p=>p.name==='CUTE INT8 matrix multiply' && p.related_pcs?.length))
    return serialWriteback(data.cute_dependencies);
}
