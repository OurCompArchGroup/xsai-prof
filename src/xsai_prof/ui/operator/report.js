// The enclosing offline document supplies the analysis, panels and table renderer.
function downloadFile(name, type, parts) {
  const url = URL.createObjectURL(new Blob(parts, {type}));
  const link = el('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

const identity = d.performance_identity || {};
const session = by('session');
session.append(el('h2', 'Capture session'));
function sessionSection(name, columns, rows) {
  if(!rows.length)return;
  const block=el('details',undefined,'measure-section');
  block.open=true;
  block.append(el('summary',name));grid(block,columns,rows);session.append(block);
}
const launch=timedWork?.measurement||{};
sessionSection('Launch Settings',['Setting','Value'],[
  ['Report',reportTitle],['Performance runs created (UTC)',context.perf_runs_created_utc?.join(', ')],['Profiler version',d.producer?.version],['Timed function',launch.scope],
  ['Calls per timing window',launch.calls],['Warmup calls',launch.warmup],['Performance repeats',d.performance?.repeat_count],
  ['Trace collection',d.collector?.mode],['CPU range',d.timeline?.focus],
  ['Diagnostic capture',d.validation?.diagnostics_bound_to_perf===false?'Independent replay':null]
].filter(([,v])=>v!=null));
sessionSection('Machine',['Property','Value'],[
  ['Platform',context.platform],['Architecture',identity.arch],['Toolchain',identity.toolchain],['Emulator threads',context.emulator_threads],
  ['Compiler',identity.compiler?.path?.split('/').pop()]
].filter(([,v])=>v!=null));
sessionSection('Processes',['Process',...(context.process_id?['PID']:[])],
  context.process?[[context.process,...(context.process_id?[context.process_id]:[])]]:[]);
sessionSection('Device Attributes',['Attribute','Value'],[
  ['Configuration',context.platform],['Cores',context.cores],['CPU frequency (MHz)',context.frequency_mhz],['DRAM frequency (MHz)',context.dram_frequency_mhz],
  ['Implementation',identity.actual_implementation?.implementation],['RVV build setting',identity.rvv_enable]
].filter(([,v])=>v!=null));
sessionSection('Collection runs',['Mode','Run'],(d.report_inputs||[]).map(r=>[r.mode,r.run?.split('/').pop()]));
const hpmGroups=(d.timeline?.sampling||[]).filter(g=>g.event_group);
sessionSection('HPM capture',['Pass','Group','Events','Clock','Period','First cycle','End (exclusive)'],
  hpmGroups.map(g=>[g.pass_id,g.event_group,g.series.length,g.clock,g.period,g.begin[0],g.end.at(-1)]));
sessionSection('Clock domains',['Domain','Unit','First event','Last event'],
  (d.timeline?.domains||[]).filter(r=>Number.isFinite(r.origin)&&Number.isFinite(r.end)).map(r=>[r.id,r.unit,r.origin,r.end]));
if((d.warnings||[]).some(w=>w.includes('SYNTHETIC')))session.prepend(el('p','Synthetic example','report-note'));

const details=by('details');
function metricSection(title,rows,description) {
  const valid=rows.filter(([,value])=>Number.isFinite(value));
  if (!valid.length) return;
  const section=el('details',undefined,'measure-section');
  section.open=true;section.append(el('summary',title));
  if(description)section.append(el('p',description,'report-note'));
  const table=grid(section,['Metric','Value','Unit'],valid);
  valid.forEach(([,value,unit],i)=>percentBar(table.tBodies[0].rows[i].cells[1],value,unit));
  details.append(section);
}
const compute=el('div');compute.id='compute';
const speedSlot=el('div'), samplingSlot=el('div'), workloadSlot=el('div');
// Sampling covers the capture; only the two result-specific slots change with the picker.
compute.append(speedSlot,samplingSlot,workloadSlot);
details.append(compute);
let selectCute;
if(cd.nodes?.length){
  const block=el('details',undefined,'measure-section');
  block.id='cute';block.open=true;
  block.append(el('summary','CUTE Instruction Dependencies'));details.append(block);
  selectCute=renderCute(block,cd);
}
function clearResultSections(){
  speedSlot.replaceChildren();workloadSlot.replaceChildren();
}
const statuses=cpu.metrics?.observed_l1_statuses;
metricSection('Memory interface statistics',[
  ['AME read-return throughput',returnedPerCycle,'B/CPU cycle'],
  ['AME read service time',mm.read_completion_latency,'CPU cycles/request'],
  ['Peak outstanding AME reads',mm.read_outstanding_max,'requests'],
  ['L1 responses flagged miss',statuses>0?100*cpu.metrics.l1_status_misses/statuses:null,'% of observed load responses']
], 'Read throughput counts payload accepted inside the interface window. L1 status includes replayed requests.');
const counters=(hpm?.counters||[]).filter(c=>c.semantic_status==='source_reviewed');
metricSection('Hardware event rates',counters.map(c=>[c.counter,c.normalization?.approx_events_per_instrumented_cycle,'events/instrumented cycle']),
  'Each event uses the cycle count from its own HPM run.');
if(d.reference_rates?.rows?.length){
  const section=el('details',undefined,'measure-section');
  section.id='independent-rates';section.open=true;
  section.append(el('summary','Independent throughput measurements'));
  grid(section,['Benchmark','Work','CPU cycles','Rate','Unit','Measurement boundary'],
    d.reference_rates.rows.map(r=>[r.name,formatCount(r.work),formatCount(r.cycles),shown(r.work/r.cycles),r.unit,r.scope]));
  details.append(section);
}
if(mem.status==='available'){
  const traffic=el('details',undefined,'measure-section');
  traffic.id='traffic-details';traffic.append(el('summary','Memory interface measurements'),memory);
  details.append(traffic);
}else memory.remove();
if(hpm?.counters?.length){hw.classList.remove('panel');by('raw').append(hw);}else hw.remove();
if(hotspots.length)details.append(functionsPane);
// Cell fills and plots keep the original numeric text for copying and sorting.
function plotRow(plot, label, value, scale, unit, tone) {
  if(unit==='%'){
    plot.classList.add('percent-plot');
    const labelCell=el('span',label),valueCell=el('span',formatCount(value)+'%','metric-value');
    cellBar(valueCell,value,scale,'Chart scale: '+formatCount(scale)+'%',tone);
    plot.append(labelCell,valueCell);
    return;
  }
  const track=el('span',undefined,'metric-track'), ink=el('i',undefined,'metric-ink');
  if (tone) ink.classList.add(tone);
  ink.style.width=(value*100/scale)+'%';
  track.setAttribute('aria-hidden','true');
  track.append(ink);
  plot.append(el('span',label),track,el('span',formatCount(value)+unit,'metric-value'));
}
function plotAxis(plot, scale, unit) {
  const axis=el('div',undefined,'metric-axis');
  for (const fraction of unit==='%'?[1,.75,.5,.25,0]:[0,.25,.5,.75,1]) {
    axis.append(el('span',formatCount(Math.round(scale*fraction))+unit));
  }
  plot.append(axis);
}

if (performanceRows.length>1) {
  for (const [col,header] of resultHeaders.entries()) {
    if (header==='ID'||header.endsWith('Throughput')||!resultValues.some(r=>Number.isFinite(r[col]))) continue;
    const scale=Math.max(0,...resultValues.map(r=>r[col]).filter(Number.isFinite));
    for (const [i,row] of Array.from(perfTable.tBodies[0].rows).entries())
      cellBar(row.cells[col],resultValues[i][col],scale,'Largest recorded value in this column');
  }
}

for (const [i,row] of Array.from(perfTable.tBodies[0].rows).entries()) {
  for (const [col,header] of resultHeaders.entries()) {
    if (header.endsWith('Throughput'))
      cellBar(row.cells[col],resultValues[i][col],100,'Throughput relative to the pipeline benchmark');
  }
}
if (resultHeaders.includes(durationHeader) && performanceRows.length===1 && comparisons.length===1 && comparisons[0].op===performanceRows[0].op) {
  const baseline=median(comparisons[0].baseline_cycles),current=performanceRows[0].median_cycles;
  cellBar(perfTable.tBodies[0].rows[0].cells[resultHeaders.indexOf(durationHeader)],current,Math.max(baseline,current),'Larger of current and baseline cycles/call');
}

function sortTable(table, values) {
  for (const [i, th] of Array.from(table.tHead.rows[0].cells).entries()) {
    const button = el('button', th.textContent, 'sort');
    th.replaceChildren(button);
    const rows = Array.from(table.tBodies[0].rows);
    button.onclick = () => {
      const direction = th.getAttribute('aria-sort') === 'ascending' ? -1 : 1;
      const sorted = rows.map((r,j) => [r,values[j][i]]).sort((a,b) => {
        if (typeof a[1] === 'number' && typeof b[1] === 'number') return direction*(a[1]-b[1]);
        return direction*String(a[1]).localeCompare(String(b[1]));
      });
      table.tHead.querySelector('[aria-sort]')?.removeAttribute('aria-sort');
      th.setAttribute('aria-sort', direction === 1 ? 'ascending' : 'descending');
      table.tBodies[0].append(...sorted.map(([row]) => row));
    };
  }
}
Array.from(perfTable.tBodies[0].rows).forEach((row,i)=>row.dataset.resultIndex=String(i));
sortTable(perfTable, resultValues);

const contextBar = el('div',undefined,'result-context');
const resultPicker = el('select');
resultPicker.setAttribute('aria-label','Measured result');
for (const [i,m] of performanceRows.entries()) {
  const option = el('option',i+' - '+resultLabel(m));
  option.value = String(i);
  resultPicker.append(option);
}
const resultFilter=el('input');resultFilter.type='search';resultFilter.placeholder='Filter results';
resultFilter.setAttribute('aria-label','Filter results');
const resultTiming=el('strong'), timeValue=el('strong');
const baselineContext=el('div',undefined,'result-context');
let headerBaseline=[];
function showBaseline(m) {
  baselineContext.replaceChildren();
  const paired=headerBaseline.find(row=>pairedResult(row,m));
  if (!paired) return;
  baselineContext.append(el('span','Baseline','current-key baseline-key'));
  field('Result',el('strong',resultLabel(m)),baselineContext);
  field('Cycles',el('strong',formatCount(median(paired.baseline_cycles))),baselineContext);
}
function field(label,value,bar=contextBar) {
  const item=el('span');item.append(el('small',label),value);bar.append(item);
}
if (performanceRows.length) {
  contextBar.append(el('span','Current','current-key'));
  field('Result',resultPicker);
  if(performanceRows.length>1)field('Filter',resultFilter);
  if(mhz>0)field('Time',timeValue);
  field('Cycles',resultTiming);
  if(context.platform)field('Platform',el('strong',context.platform));
  if(mhz>0)field('Frequency',el('strong',(mhz/1000).toFixed(2)+' GHz'));
  if(context.process)field('Process',el('strong',context.process_id?'['+context.process_id+'] '+context.process:context.process));
  if(context.cores)field('Cores',el('strong',context.cores));
}
by('nav').before(contextBar,baselineContext);
const summaryColumns=el('details'),summaryChoices=el('div',undefined,'toolbar');
summaryColumns.append(el('summary','Columns'),summaryChoices);
for(const [i,name] of resultHeaders.entries()){
  if(name==='Function Name')continue;
  const check=el('input'),label=el('label',name);
  check.type='checkbox';check.checked=true;
  check.onchange=()=>{for(const row of perfTable.rows)row.cells[i].hidden=!check.checked;};
  label.prepend(check);summaryChoices.append(label);
}
function transposeButton(){
  const button=el('button',undefined,'transpose-button');
  button.type='button';button.title='Transpose table (swap rows and columns)';
  button.setAttribute('aria-label','Transpose table');button.setAttribute('aria-pressed','false');
  return button;
}
const transpose=transposeButton(),transposedTable=el('div');
resultsToolbar.append(transpose,summaryColumns);perfTable.parentElement.after(transposedTable);
function renderTransposed(){
  if(transpose.getAttribute('aria-pressed')!=='true')return;
  transposedTable.replaceChildren();
  const rows=[...perfTable.tBodies[0].rows].filter(row=>!row.hidden);
  const fields=[...perfTable.tHead.rows[0].cells].filter(th=>!th.hidden);
  const table=grid(transposedTable,['Metric',...rows.map(row=>resultLabel(performanceRows[row.dataset.resultIndex]))],
    fields.map(th=>[resultHeaders[th.cellIndex],...rows.map(r=>r.cells[th.cellIndex].textContent)]),'summary-transposed');
  rows.forEach((row,i)=>{
    const cell=table.tHead.rows[0].cells[i+1],pick=el('button',cell.textContent,'symbol');
    pick.setAttribute('aria-pressed',String(row.dataset.resultIndex===resultPicker.value));
    pick.onclick=()=>row.click();pick.ondblclick=()=>row.ondblclick();cell.replaceChildren(pick);
  });
  fields.forEach((th,i)=>{
    const cells=table.tBodies[0].rows[i].cells;
    const sort=el('button',resultHeaders[th.cellIndex],'sort');
    sort.onclick=()=>th.querySelector('button').click();cells[0].replaceChildren(sort);
    rows.forEach((row,j)=>{
      const cell=row.cells[th.cellIndex],target=cells[j+1];
      target.replaceChildren(...[...cell.childNodes].map(n=>n.nodeType===1 && n.tagName==='BUTTON'?
        document.createTextNode(n.textContent):n.cloneNode(true)));
      target.className=cell.className;target.style.cssText=cell.style.cssText;
    });
  });
}
transpose.onclick=()=>{
  const active=transpose.getAttribute('aria-pressed')!=='true';transpose.setAttribute('aria-pressed',String(active));
  perfTable.parentElement.hidden=active;transposedTable.hidden=!active;renderTransposed();
};
new MutationObserver(renderTransposed).observe(perfTable,{subtree:true,attributes:true,childList:true});
const summaryEvidence=el('div');overview.append(summaryEvidence);
const summaryRules=__SUMMARY_RULES__;
__FINDINGS_JS__
function infoIcon(){
  const icon=el('span','i','info-icon');
  icon.setAttribute('aria-hidden','true');
  return icon;
}
function showSummaryFinding(m){
  const match=workloadFinding(d,m,timedWork);
  if(!match)return;
  const rule=summaryRules[match.id],row=el('div',undefined,'finding-detail');
  const title=el('button',rule.title,'finding-title symbol'),copy=el('div',undefined,'finding-copy');
  row.dataset.rule=match.id;
  title.title=match.node?'Inspect writeback in CUTE Instruction Dependencies':'Inspect vector configuration in Source';
  title.onclick=()=>{if(match.node){tab('cute');selectCute(match.node);}else jumpPC(match.pc);};
  copy.append(el('p',match.evidence),el('p',rule.advice.replace('{size}',match.size)));
  title.prepend(infoIcon());row.setAttribute('role','note');
  row.append(title,copy);summaryEvidence.append(el('h3','Findings'),row);
}
function updateResult() {
  const m=performanceRows[resultPicker.selectedIndex];
  if(!m)return;
  showBaseline(m);
  resultTiming.textContent=formatCount(m.median_cycles);
  if(mhz>0)timeValue.textContent=formatCount(resultDuration(m))+' µs';
  clearResultSections();
  function section(title,key) {
    const block=el('details',undefined,'measure-section');
    block.dataset.section=key;block.open=true;block.append(el('summary',title));
    (key==='sol'?speedSlot:workloadSlot).append(block);
    return block;
  }
  summaryEvidence.replaceChildren();
  if (m.throughput?.pipelines?.length) {
    const sol=section('Speed Of Light Throughput','sol');
    const streams=m.throughput.pipelines;
    const paired=headerBaseline.find(row=>pairedResult(row,m));
    const peers=new Map((paired?.pipelinePairs||[]).map(pair=>[pair.current.name,pair.baseline]));
    const strongest=items=>items.reduce((a,b)=>a.percent>=b.percent?a:b);
    const percent=value=>value.toFixed(2)+'%';
    const groups=new Map();
    for(const p of streams){
      const key=p.reference?.group||p.name;
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(p);
    }
    const titles={compute:'Compute Throughput',memory:'Memory Throughput'};
    const keys=[...new Set(['compute','memory',...groups.keys()])].filter(key=>groups.has(key));
    const compare=peers.size>0;
    const headers=[...(compare?['Result']:[]),...keys.map(key=>titles[key]||key),'Measurement window (CPU cycles)'];
    const windowCycles=t=>t?.window?t.window.end-t.window.begin:undefined;
    const current=[...(compare?['Current']:[]),...keys.map(key=>percent(strongest(groups.get(key)).percent)),formatCount(windowCycles(m.throughput))];
    const rows=[current];
    const baselineRates=keys.map(key=>{
      const items=groups.get(key);
      if(!compare||paired.baselineGroups?.[key]!==items.length||!items.every(p=>peers.has(p.name)))return null;
      return strongest(items.map(p=>peers.get(p.name))).percent;
    });
    if(compare)rows.push(['Baseline',...baselineRates.map(v=>v==null?null:percent(v)),formatCount(windowCycles(paired.baselineSamples?.throughput))]);
    const overviewTable=grid(sol,headers,rows,'sol-overview');
    if(groups.has('compute') && groups.has('memory')){
      const computeRate=strongest(groups.get('compute')).percent,memoryRate=strongest(groups.get('memory')).percent;
      if(percent(computeRate)!==percent(memoryRate)){
        const higher=memoryRate>computeRate?'Memory':'Compute';
        const finding=el('p',undefined,'sol-finding'),link=el('button',higher+' Workload Analysis','symbol');
        finding.setAttribute('role','note');
        link.onclick=()=>{const block=workloadSlot.querySelector('[data-section='+higher.toLowerCase()+']');if(block)reveal(block);};
        finding.append(infoIcon(),higher+' throughput is higher. See ',link,'.');sol.append(finding);
      }
    }

    const inspector=el('div',undefined,'sol-inspector');inspector.hidden=true;sol.append(inspector);
    const controls=el('div',undefined,'toolbar'),picker=el('select'),close=el('button','Close');
    controls.append(picker,close);
    const formula=el('div',undefined,'metric-inspect'),plot=el('div',undefined,'metric-plot');
    inspector.append(controls,formula,plot);
    const measuredFunction=resultName(m);
    const call=calls.find(c=>c.callee===measuredFunction && Number.isFinite(c.end));
    let origin;
    function selectPipeline(p){
      const items=groups.get(p.reference?.group||p.name);
      picker.replaceChildren();
      options(picker,'Measured pipeline',items.map(stream=>[stream.name,stream.name+' ('+percent(stream.percent)+')']));
      picker.value=p.name;
      picker.onchange=()=>selectPipeline(items.find(stream=>stream.name===picker.value));
      formula.replaceChildren(el('h3',p.name));
      formula.append(el('p','100 × ('+formatCount(p.count)+' / '+formatCount(p.cycles)+') / '+
        Number(p.reference_per_cycle.toPrecision(6))+' = '+percent(p.percent),'sol-equation'));
      formula.append(el('p',formatCount(p.count)+' '+p.unit+' in '+formatCount(p.cycles)+' CPU cycles.','report-note'));
      if(p.reference?.count>0 && p.reference.cycles>0)
        formula.append(el('p','Reference run on the same RTL: '+formatCount(p.reference.count)+' '+p.unit+' in '+
          formatCount(p.reference.cycles)+' CPU cycles.','report-note'));
      const links=el('div',undefined,'toolbar');
      for(const pc of p.related_pcs||[]){
        const detail=addressIndex.get(BigInt(pc));if(!detail)continue;
        const link=el('button',pc+' '+detail.instruction.split(/\s+/)[0],'symbol');
        link.title='Open instruction in Source';link.onclick=()=>jumpPC(pc);links.append(link);
      }
      if(pcs.some(pc=>pc.function===measuredFunction)){
        const inspect=el('button','Inspect '+measuredFunction+' in Source');
        inspect.onclick=()=>{tab('source');search.value=measuredFunction;showSource('function');};
        links.append(inspect);
      }
      if(call){
        const interval=el('button','Open first traced call in Timeline');
        interval.onclick=()=>openCallInterval(call);links.append(interval);
      }
      if(links.childElementCount)formula.append(links);
      plot.replaceChildren();
      for(const stream of items){
        plotRow(plot,stream.name,Number(stream.percent.toFixed(2)),100,'%');
        const peer=peers.get(stream.name);
        if(peer)plotRow(plot,stream.name+' (baseline)',Number(peer.percent.toFixed(2)),100,'%','baseline');
      }
      plotAxis(plot,100,'%');
    }
    close.onclick=()=>{inspector.hidden=true;origin.setAttribute('aria-expanded','false');origin.focus();};
    keys.forEach((key,i)=>{
      const p=strongest(groups.get(key)),col=i+Number(compare),cell=overviewTable.tBodies[0].rows[0].cells[col];
      const button=el('button',percent(p.percent),'symbol');
      button.title='Inspect '+(titles[key]||key);button.setAttribute('aria-expanded','false');
      button.onclick=()=>{
        origin?.setAttribute('aria-expanded','false');origin=button;button.setAttribute('aria-expanded','true');
        inspector.hidden=false;selectPipeline(p);
      };
      cell.replaceChildren(button);cellBar(cell,p.percent,100,'Throughput relative to the pipeline benchmark');
      if(compare)cellBar(overviewTable.tBodies[0].rows[1].cells[col],baselineRates[i],100,'Baseline throughput relative to the pipeline benchmark','baseline');
    });
  }
  showSummaryFinding(m);
  const workload=section('Compute Workload Analysis','compute');
  const hw=m.throughput?.hardware;
  function breakdown(parent,label){
    const box=el('details',undefined,'hardware-breakdown');
    box.append(el('summary',label));parent.append(box);return box;
  }
  const measures=[['Cycles per call',m.median_cycles,'cycles/call'],
    ['Retired instructions',median(m.instret),'instructions/call'],['Retired IPC',median(m.ipc),'instructions/CPU cycle'],
    ['Output throughput',medianElementRate(m),'elements/CPU cycle'],['Effective GEMM throughput',effectiveMacRate(m),'MAC/CPU cycle'],
    ['Effective add throughput',effectiveAdds(m),'adds/CPU cycle']];
  if(hw?.issue_groups){
    const groups=hw.issue_groups;
    const lane=cd.lanes?.TE,span=cd.activity?.span_cycles;
    const tracedEngine=performanceRows.length===1 && cd.status==='available' && !cd.activity.incomplete_tasks && lane && span>0;
    const ipc=median(m.ipc),indicators=[];
    if(Number.isFinite(ipc))indicators.push('Retired IPC: '+Number(ipc.toPrecision(3))+' instructions/CPU cycle (median)');
    if(tracedEngine)indicators.push('CUTE tensor engine: '+lane.active_percent.toFixed(2)+'% task-owned cycles (full task trace)');
    if(indicators.length)workload.append(el('p',indicators.join('. ')+'.','report-note'));
    const t=grid(workload,['Execution resources','Issue slots used'],groups.map(g=>[g.name,g.slot_percent.toFixed(2)+'%']));
    groups.forEach((g,i)=>cellBar(t.tBodies[0].rows[i].cells[1],g.accepted,g.ports*hw.cycles,'Accepted operations / available port cycles'));
    const portBlock=breakdown(workload,'Execution ports and RVV operations');
    portBlock.append(el('p','Issue slots used = accepted operations / (ports × '+formatCount(hw.cycles)+' CPU cycles).','report-note'));
    const ports=grid(portBlock,['Resource group','Port','Accepted operations','Issue slots used'],
      hw.issue_ports.map(p=>[p.group,p.name,p.accepted,p.issue_percent.toFixed(2)+'%']));
    hw.issue_ports.forEach((p,i)=>cellBar(ports.tBodies[0].rows[i].cells[3],p.accepted,hw.cycles,'Share of timed CPU cycles accepting input'));
    grid(portBlock,['RVV operation class','Retired µops'],Object.entries(hw.rvv_operations));
    const matrix=breakdown(workload,'CUTE tensor engine');
    matrix.append(el('p','Enabled matrix formats: '+hw.matrix_formats.join(', ')+'.','report-note'));
    if(tracedEngine){
      const t=grid(matrix,['Compute tasks','Task-owned cycles','CUTE trace span (cycles)','Share of span'],
        [[lane.complete_tasks,lane.task_interval_union_cycles,span,lane.active_percent.toFixed(2)+'%']]);
      cellBar(t.tBodies[0].rows[0].cells[3],lane.task_interval_union_cycles,span,'Share of the CUTE task trace, including warmup');
      matrix.append(el('p','From first task issue to last completion, including warmup. The tensor engine owns a task from compute issue through accumulator completion.','report-note'));
    }
  }
  const program=hw?.issue_groups?breakdown(workload,'Per-call metrics'):workload;
  grid(program,['Metric','Value','Unit'],measures.filter(([,value])=>Number.isFinite(value)));
  const paths=m.throughput?.pipelines?.filter(p=>p.reference?.group==='memory')||[];
  if(hw || paths.length){
    const memorySection=section('Memory Workload Analysis','memory');
    if(hw){
      const summary=grid(memorySection,['Cache','Hit rate'],hw.caches.map(c=>[
        c.level==='L1 data'?c.level+(c.traffic==='Load responses'?' (load)':' (store)'):c.level,
        c.accesses?c.hit_percent.toFixed(2)+'%':'No lookups']));
      hw.caches.forEach((c,i)=>{const cell=summary.tBodies[0].rows[i].cells[1];cell.title=c.traffic;
        cellBar(cell,c.hits,c.accesses,c.traffic);});
      const cache=breakdown(memorySection,'Cache requests and hits');
      const table=grid(cache,['Cache','Traffic counted','Lookups','Hits','Misses','Hit rate'],
        hw.caches.map(c=>[c.level,c.traffic,c.accesses,c.hits,c.misses,c.accesses?c.hit_percent.toFixed(2)+'%':'No lookups']));
      hw.caches.forEach((c,i)=>cellBar(table.tBodies[0].rows[i].cells[5],c.hits,c.accesses,'Hits divided by lookups'));
      const memoryPorts=breakdown(memorySection,'External memory AXI port and transfer pipelines');
      grid(memoryPorts,['Direction','Address requests','Data beats','Data beats / CPU cycle'],
        hw.external_memory_axi.map(x=>[x.direction,x.requests,x.data_beats,x.data_beats/hw.cycles]));
      grid(memoryPorts,['Transfer pipeline','Count','Unit','Per CPU cycle'],
        hw.streams.filter(p=>p.group==='memory').map(p=>[p.name,p.count,p.unit,p.rate]));
    }else grid(memorySection,['Interface','Transfers','Achieved rate / cycle','Benchmark rate / cycle','Unit'],
      paths.map(p=>[p.name,p.count,p.count/p.cycles,p.reference_per_cycle,p.unit]));
  }
  for(const row of perfTable.tBodies[0].rows)row.setAttribute('aria-current',String(row.dataset.resultIndex===resultPicker.value));
  compute.dispatchEvent(new Event('sectionschange'));
}
function resultMatches(m){
  return [resultLabel(m),m.op,m.unit].join(' ').toLowerCase().includes(resultFilter.value.toLowerCase().trim());
}
resultFilter.oninput=()=>{
  const selected=resultPicker.selectedIndex;
  for(const [i,m] of performanceRows.entries()){
    resultPicker.options[i].hidden=!resultMatches(m);
    perfTable.querySelector('[data-result-index="'+i+'"]').hidden=!resultMatches(m);
  }
  const first=performanceRows.findIndex(resultMatches);
  resultPicker.selectedIndex=selected>=0 && resultMatches(performanceRows[selected])?selected:first;
  if(resultPicker.selectedIndex>=0){updateResult();}else{
    resultTiming.textContent=timeValue.textContent='';clearResultSections();summaryEvidence.replaceChildren();
    for(const row of perfTable.tBodies[0].rows)row.setAttribute('aria-current','false');
    showBaseline(null);initializeSections();
  }
  renderMetrics();
};
resultPicker.onchange = updateResult;
updateResult();
for(const row of perfTable.tBodies[0].rows){
  row.onclick=()=>{resultPicker.value=row.dataset.resultIndex;updateResult();};
  row.ondblclick=()=>{row.click();tab('details');};
}
if (performanceRows.length>1) {
  for (const [i,row] of Array.from(perfTable.tBodies[0].rows).entries()) {
    const pick = el('button',resultLabel(performanceRows[i]),'symbol');
    row.cells[resultHeaders.indexOf('Function Name')].replaceChildren(pick);
  }
}

  const activity=d.timeline?.sampling?.find(g=>g.source==='Invocation activity');
  if(activity){
    const cycles=activity.end.reduce((sum,end,i)=>sum+end-activity.begin[i],0);
    const series=activity.series.filter(s=>s.table);
    const rates=series.map(s=>{
      const count=s.counts.reduce((a,b)=>a+b,0);
      return [s.name,count,shown(count/cycles),s.unit,
        s.capacity_per_cycle?shown(100*count/(cycles*s.capacity_per_cycle))+'% of '+s.capacity_per_cycle+' ports':'—'];
    });
    const section=el('details',undefined,'measure-section');section.open=true;
    section.append(el('summary','Issue and stall activity'));details.append(section);
    const table=grid(section,['Metric','Count','Rate','Unit','Port capacity used'],rates);
    rates.forEach((r,i)=>cellBar(table.tBodies[0].rows[i].cells[4],r[1],cycles*series[i].capacity_per_cycle,'Share of port capacity'));
    section.append(el('p',formatCount(cycles)+' CPU cycles in complete sampling windows. Stall predicates can overlap.','report-note'));
  }

const mix=new Map();
for(const p of pcs){
  if(!p.instruction||!Number.isFinite(p.instructions))continue;
  const name=p.instruction.trim().split(/\s+/)[0];
  mix.set(name,(mix.get(name)||0)+p.instructions);
}
if(mix.size){
  const block=el('details',undefined,'measure-section');block.append(el('summary','Instruction statistics'));
  const total=Array.from(mix.values()).reduce((a,b)=>a+b,0);
  const rows=[...mix].sort((a,b)=>b[1]-a[1]).map(([name,count])=>[name,count,(100*count/total).toFixed(2)+'%']);
  const table=grid(block,['Instruction','Retired at mapped PCs','Share'],rows);
  rows.forEach(([name,count],i)=>{
    const link=el('button',name,'symbol');link.onclick=()=>{tab('source');filePicker.value='';search.value=name;showSource('mnemonic');};
    table.tBodies[0].rows[i].cells[0].replaceChildren(link);
    cellBar(table.tBodies[0].rows[i].cells[2],count,total,'Share of mapped retirements');
  });details.append(block);
}
const metricRows = [];
let baselineMetricRows=[];
const baselineScopes=new Set();
const scopeOwners=new Map();
const metricScope=m=>performanceRows.some(r=>r.op===m.op && r.unit!==m.unit)?m.op+' / '+m.unit:m.op;
function pairedResult(r,m){return Boolean(m && r.op===m.op && (r.unit===m.unit ||
  (!r.unit && performanceRows.filter(other=>other.op===m.op).length===1)));}
for (const m of performanceRows) {
  const name=metricScope(m);scopeOwners.set(name,m);
  if(mhz>0) metricRows.push([name,'Duration','µs',resultDuration(m)]);
  for(const pipeline of m.throughput?.pipelines||[]){
    metricRows.push([name,pipeline.name+' count',pipeline.unit,pipeline.count],
      [name,pipeline.name+' throughput','%',pipeline.percent],
      [name,pipeline.name+' benchmark rate',pipeline.unit+'/cycle',pipeline.reference_per_cycle]);
  }
  const hw=m.throughput?.hardware;
  for(const g of hw?.issue_groups||[])metricRows.push([name,g.name+' issue slots used','%',g.slot_percent]);
  for(const p of hw?.issue_ports||[])metricRows.push([name,p.name+' accepted operations','operations',p.accepted]);
  for(const [op,n] of Object.entries(hw?.rvv_operations||{}))metricRows.push([name,'RVV '+op+' retired','µops',n]);
  for(const c of hw?.caches||[]){
    const label=c.level+' / '+c.traffic;
    metricRows.push([name,label+' hits','lookups',c.hits],[name,label+' misses','lookups',c.misses]);
    if(c.accesses)metricRows.push([name,label+' hit rate','%',c.hit_percent]);
  }
  for(const x of hw?.external_memory_axi||[])metricRows.push([name,'External AXI '+x.direction+' requests','requests',x.requests],
    [name,'External AXI '+x.direction+' data beats','beats',x.data_beats]);
  for(const group of ['compute','memory'])if(Number.isFinite(m.throughput?.[group]))
    metricRows.push([name,group==='compute'?'Compute Throughput':'Memory Throughput','% of benchmark throughput',m.throughput[group]]);
  for (const [i,v] of (m.cycles || []).entries()) {
    const scope = name+' / sample '+(i+1);scopeOwners.set(scope,m);
    metricRows.push([scope,'Cycles per call','cycles/call',v],
      [scope,'Retired instructions','instructions/call',m.instret?.[i]],
      [scope,'IPC','instructions/cycle',m.ipc?.[i]],
      [scope,'Elements per cycle','elements/cycle',elementRate(m,i)]);
  }
}
for (const [k,label] of Object.entries(ameLabels)) {
  let unit = 'requests';
  if (k.includes('bytes')) unit = 'bytes';
  if (k.includes('latency')) unit = 'CPU cycles/request';
  if (k.endsWith('_cycles')) unit = 'CPU cycles';
  metricRows.push(['AME interface',label,unit,mm[k]]);
}
for (const [k,v] of Object.entries(cpu.metrics || {})) {
  const unit = k.includes('latency') ? 'cycles' :
    k.endsWith('bytes') || k === 'read_request_bytes_source_unattributed' ? 'bytes' : 'events';
  metricRows.push(['CPU / RVV', k, unit, v]);
}
for (const c of hpm?.counters || []) metricRows.push(['HPM',c.counter,'events/call',c.normalization?.events_per_call]);
for(const group of d.timeline?.sampling||[]){
  const sampledCycles=group.end.reduce((sum,end,i)=>sum+end-group.begin[i],0);
  if(!sampledCycles)continue;
  const scope=group.source+(group.hart===undefined?'':' / hart '+group.hart)+' / '+group.clock;
  for(const metric of group.series){
    metricRows.push([scope,metric.name+' (sampled mean)',metric.unit,
      metric.counts.reduce((sum,count)=>sum+count,0)/sampledCycles]);
  }
}
for(const row of d.reference_rates?.rows||[])metricRows.push(['Independent reference',row.name,row.unit,row.work/row.cycles]);
const rawPanel = by('raw'), metricFilter = el('input'), metricTable = el('div');
metricFilter.setAttribute('aria-label','Filter metrics');
metricFilter.placeholder = 'Filter result, metric or unit';
rawPanel.append(el('h2','Measured metrics'),metricFilter,metricTable);
const metricHeaders = ['Result / scope','Metric','Unit','Value'];
function matchingMetrics() {
  const q = metricFilter.value.trim();
  let matches;
  try{
    const re=rawRegex.checked?new RegExp(q,'i'):null;
    matches=text=>re?re.test(text):text.toLowerCase().includes(q.toLowerCase());
    filterError.textContent='';
  }catch(error){filterError.textContent=error.message;return [];}
  return [...metricRows,...baselineMetricRows].filter(r=>{
    const owner=scopeOwners.get(r[0]);
    return r[3]!=null && (!owner || resultMatches(owner)) && matches(r.slice(0,3).join(' '));
  });
}
function renderMetrics() {
  metricTable.replaceChildren();inspection.replaceChildren();
  const rows=matchingMetrics();
  function inspect(cell,scope,name,unit,value){
    percentBar(cell,value,unit,baselineScopes.has(scope)?'baseline':undefined);
    const btn=el('button',shown(value),'symbol');btn.onclick=()=>{
      const base=scope.replace(/ \/ sample \d+$/,'');
      const instances=[...metricRows,...baselineMetricRows].filter(([s,n,u,v])=>n===name && u===unit && v!=null &&
        (s===scope || (scope!==base && s.replace(/ \/ sample \d+$/,'')===base)));
      inspection.replaceChildren(el('h3',name));
      const list=grid(inspection,['Result / scope','Value','Unit'],instances.map(([s,,u,v])=>[s,String(v),u]));
      instances.forEach(([s,,u,v],i)=>{
        const row=list.tBodies[0].rows[i];row.setAttribute('aria-current',String(s===scope));
        percentBar(row.cells[1],v,u,baselineScopes.has(s)?'baseline':undefined);
      });
    };cell.replaceChildren(btn);
  }
  if(rawLayout.value==='rows'){
    const table=grid(metricTable,metricHeaders,rows,'raw-metrics');
    rows.forEach(([s,n,u,v],i)=>inspect(table.tBodies[0].rows[i].cells[3],s,n,u,v));return;
  }
  const scopes=[...new Set(rows.map(r=>r[0]))], metrics=new Map();
  for(const [scope,name,unit,value] of rows){
    const key=JSON.stringify([name,unit]);
    if(!metrics.has(key))metrics.set(key,[name,unit,new Map()]);
    metrics.get(key)[2].set(scope,value);
  }
  const entries=[...metrics.values()];
  const transpose=rawTranspose.getAttribute('aria-pressed')==='true';
  const headers=transpose?['Result / scope',...entries.map(([n,u])=>n+' ['+u+']')]:['Metric','Unit',...scopes];
  const values=transpose?scopes.map(k=>[k,...entries.map(m=>m[2].get(k))]):
    entries.map(([n,u,v])=>[n,u,...scopes.map(k=>v.get(k))]);
  const table=grid(metricTable,headers,values,'raw-metrics');
  for(const [i,tr] of Array.from(table.tBodies[0].rows).entries()){
    for(const [j,cell] of Array.from(tr.cells).entries()){
      if(j<(transpose?1:2)||values[i][j]==null)continue;
      const [name,unit]=entries[transpose?j-1:i];
      inspect(cell,scopes[transpose?i:j-2],name,unit,values[i][j]);
    }
  }
}
const rawRegex=el('input'),regexLabel=el('label','Regular expression'),filterError=el('span'),inspection=el('div');
rawRegex.type='checkbox';regexLabel.prepend(rawRegex);rawRegex.onchange=()=>renderMetrics();
filterError.setAttribute('role','status');inspection.className='metric-inspect';metricTable.after(inspection);
const rawLayout=el('select'),rawTranspose=transposeButton();
rawLayout.setAttribute('aria-label','Metric layout');
for(const [value,text] of [['columns','Table'],['rows','List']]){
  const option=el('option',text);option.value=value;rawLayout.append(option);
}
metricFilter.after(rawLayout,rawTranspose,regexLabel,filterError);
rawLayout.onchange=()=>{rawTranspose.hidden=rawLayout.value==='rows';renderMetrics();};
rawTranspose.onclick=()=>{
  rawTranspose.setAttribute('aria-pressed',String(rawTranspose.getAttribute('aria-pressed')!=='true'));
  renderMetrics();
};
metricFilter.oninput = renderMetrics;
renderMetrics();
by('export-csv').onclick = () => {
  const rows = [metricHeaders,...matchingMetrics()];
  const csv = rows.map(r => r.map(v => '"'+String(v??'unavailable').replaceAll('"','""')+'"').join(',')).join('\r\n');
  downloadFile('metrics.csv','text/csv;charset=utf-8',[csv,'\r\n']);
};

const notes = JSON.parse(by('notes').textContent);
const noteScope = el('select'), editor = el('textarea'), saveNotes = el('button','Save annotated report');
noteScope.setAttribute('aria-label','Comment scope');
editor.setAttribute('aria-label','Comment');
const notePage=by('comments'), noteTree=el('div',undefined,'note-tree');
const resultKey=m=>JSON.stringify([m.op,m.unit]);
const goScope=el('button','Open location'), scopeButtons=new Map(), locations=new Map();
const reportGroup=el('div');noteTree.append(reportGroup);
const resultGroups=new Map();
function chooseResult(m){
  resultFilter.value='';resultFilter.oninput();
  resultPicker.selectedIndex=performanceRows.indexOf(m);updateResult();
}
function selectNote(key){
  noteScope.value=key;noteScope.onchange();
}
function addScope(group,key,label,description,open){
  if(open)locations.set(key,open);
  if(scopeButtons.has(key))return;
  const button=el('button',label);
  button.onclick=()=>{selectNote(key);editor.focus();};
  button.classList.toggle('has-note',Boolean(notes[key]));
  group.append(button);scopeButtons.set(key,button);
  const option=el('option',description||label);option.value=key;noteScope.append(option);
}
addScope(reportGroup,'report','Report');
for(const m of performanceRows){
  const group=el('details');group.open=performanceRows.length===1;group.append(el('summary',resultLabel(m)));
  resultGroups.set(resultKey(m),group);noteTree.append(group);
  addScope(group,resultKey(m),'Result',resultLabel(m),()=>{
    chooseResult(m);tab('overview');
  });
  const entries=[];
  if(m.throughput?.pipelines?.length)entries.push(['sol','Speed Of Light Throughput']);
  entries.push(['compute','Compute Workload Analysis']);
  if(m.throughput?.hardware || m.throughput?.pipelines?.some(p=>p.reference?.group==='memory'))entries.push(['memory','Memory Workload Analysis']);
  for(const [id,label] of entries){
    addScope(group,JSON.stringify([m.op,m.unit,id]),label,resultLabel(m)+' / '+label,()=>{
      chooseResult(m);const block=compute.querySelector('[data-section='+id+']');if(block)reveal(block);
    });
  }
}
const sectionList=el('select'),sectionBar=el('div',undefined,'toolbar section-toolbar');
sectionList.setAttribute('aria-label','Go to section');
const expand=el('button','Expand all'),collapse=el('button','Collapse all');
sectionBar.append(sectionList,expand,collapse);details.prepend(sectionBar);
const sectionBlocks=()=>[...details.querySelectorAll('details.measure-section')];
const reveal=block=>{tab('details');block.open=true;block.scrollIntoView({block:'start'});};
sectionList.onchange=()=>{if(sectionList.value)reveal(sectionBlocks()[Number(sectionList.value)]);};
expand.onclick=()=>details.querySelectorAll('details.measure-section, details.hardware-breakdown').forEach(b=>b.open=true);
collapse.onclick=()=>details.querySelectorAll('details.measure-section, details.hardware-breakdown').forEach(b=>b.open=false);
function initializeSections(){
  sectionList.replaceChildren(el('option','Go to section'));sectionList.firstChild.value='';
  const m=performanceRows[resultPicker.selectedIndex];
  sectionBlocks().forEach((block,i)=>{
    const heading=block.querySelector('summary'),label=heading.firstChild.textContent;
    const option=el('option',label);option.value=String(i);sectionList.append(option);
    const relative=Boolean(block.dataset.section);
    const id=block.dataset.section||(block.classList.contains('pm-sampling')?'sampling':label);
    const key=relative?JSON.stringify([m.op,m.unit,id]):id;
    const locate=()=>{
      if(relative && performanceRows[resultPicker.selectedIndex]!==m)chooseResult(m);
      const target=sectionBlocks().find(b=>b.dataset.note===key);if(target)reveal(target);
    };
    addScope(relative?resultGroups.get(resultKey(m)):reportGroup,key,label,relative?resultLabel(m)+' / '+label:label,locate);
    block.dataset.note=key;
    let btn=heading.querySelector('.section-actions button');
    if(!btn){
      const actions=el('span',undefined,'section-actions');btn=el('button');
      const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');icon.setAttribute('viewBox','0 0 20 16');
      const path=document.createElementNS(icon.namespaceURI,'path');path.setAttribute('d','M2 2h16v9H7l-4 3v-3H2z');
      icon.append(path);btn.append(icon);actions.append(btn);heading.append(actions);
      btn.setAttribute('aria-label','Comment on '+label);btn.title='Comment on '+label;
      btn.onclick=e=>{e.preventDefault();tab('comments');selectNote(key);editor.focus();};
    }
    btn.classList.toggle('has-note',Boolean(notes[key]));
  });
}
compute.addEventListener('sectionschange',initializeSections);
function sourceNote(pc,edit){
  const key=JSON.stringify(['pc',pc]);
  addScope(reportGroup,key,'Instruction '+pc,null,()=>jumpPC(pc));
  if(edit){tab('comments');selectNote(key);editor.focus();}
}
source.addEventListener('annotatepc',()=>{if(selectedPC)sourceNote(selectedPC,true);});
for(const key of Object.keys(notes)){
  let parts;try{parts=JSON.parse(key);}catch{}
  if(Array.isArray(parts)&&parts[0]==='pc')sourceNote(parts[1],false);
  else if(!scopeButtons.has(key))addScope(reportGroup,key,Array.isArray(parts)?parts.join(' / '):key);
}
noteScope.onchange=()=>{
  editor.value=notes[noteScope.value]||'';
  goScope.hidden=!locations.has(noteScope.value);
  for(const [key,button] of scopeButtons)button.setAttribute('aria-pressed',String(key===noteScope.value));
};
goScope.onclick=()=>locations.get(noteScope.value)?.();
editor.oninput=()=>{
  const key=noteScope.value;
  if(editor.value)notes[key]=editor.value;else delete notes[key];
  scopeButtons.get(key)?.classList.toggle('has-note',Boolean(editor.value));
  for(const block of sectionBlocks())if(block.dataset.note===key)
    block.querySelector('.section-actions button')?.classList.toggle('has-note',Boolean(editor.value));
  updateSourceMarkers(notes);
};
updateSourceMarkers(notes);
noteScope.onchange();
const noteWorkspace=el('div',undefined,'note-workspace'),noteBody=el('div');
noteBody.append(noteScope,editor,goScope,saveNotes);noteWorkspace.append(noteTree,noteBody);
notePage.append(el('h2','Report comments'),noteWorkspace);
saveNotes.onclick = () => {
  const noteBlock = by('notes').cloneNode(false);
  noteBlock.textContent = JSON.stringify(notes).replaceAll('<','\\u003c');
  const program = document.scripts[document.scripts.length-1];
  downloadFile('annotated-report.html','text/html;charset=utf-8',[
    '<!doctype html><html lang="en">',document.head.outerHTML,'<body>',initialShell,
    noteBlock.outerHTML,by('data').outerHTML,program.outerHTML,'</body></html>'
  ]);
};

const baselineFile = el('input'), comparisonStatus = el('p',undefined,'report-note'), resultTable = el('div');
baselineFile.type = 'file';
baselineFile.accept = '.html,.json,text/html,application/json';
baselineFile.setAttribute('aria-label','Open baseline report');
comparisonStatus.setAttribute('role','status');
cmp.append(el('h2','Baseline comparison'),el('label','Baseline report '),baselineFile,comparisonStatus,resultTable);
function displayComparison(rows, title, memoryChanges) {
  resultTable.replaceChildren();
  headerBaseline=rows;updateResult();
  baselineMetricRows=[];baselineScopes.clear();
  for(const m of performanceRows){
    const peer=rows.find(row=>pairedResult(row,m));
    const tr=perfTable.querySelector('[data-result-index="'+performanceRows.indexOf(m)+'"]');
    for(const cell of tr.cells)cell.querySelector('.baseline-value')?.remove();
    if(!peer)continue;
    const label=metricScope(m)+' / baseline';scopeOwners.set(label,m);baselineScopes.add(label);
    for(const [i,cycles] of peer.baseline_cycles.entries()){
      const scope=label+' / sample '+(i+1);scopeOwners.set(scope,m);
      baselineMetricRows.push([scope,'Cycles per call','cycles/call',cycles],
        [scope,'Retired instructions','instructions/call',peer.baselineSamples?.instret?.[i]],
        [scope,'IPC','instructions/cycle',peer.baselineSamples?.ipc?.[i]],
        [scope,'Elements per cycle','elements/cycle',peer.baselineSamples?.elements_per_cycle?.[i]]);

    }
    for(const {baseline} of peer.pipelinePairs||[])baselineMetricRows.push([label,baseline.name+' throughput','%',baseline.percent]);
    const fields=[[durationHeader,mhz>0 && peer.baselineFrequency>0?formatCount(median(peer.baseline_cycles)/peer.baselineFrequency)+' µs':
      mhz>0?null:formatCount(median(peer.baseline_cycles))]];
    for(const group of ['compute','memory']){
      const groupPeers=(peer.pipelinePairs||[]).filter(p=>p.current.reference.group===group);
      const total=m.throughput?.pipelines?.filter(p=>p.reference.group===group).length;
      if(total && groupPeers.length===total && peer.baselineGroups[group]===total){
        const rate=Math.max(...groupPeers.map(p=>p.baseline.percent));
        fields.push([group==='compute'?'Compute Throughput':'Memory Throughput',rate.toFixed(2)+'%',rate]);
      }
    }
    for(const [key,value,rate] of fields){
      const column=resultHeaders.indexOf(key);if(column<0||value==null)continue;
      const label=el('small','Baseline '+value,'baseline-value');tr.cells[column].append(label);
      cellBar(label,rate,100,'Baseline throughput relative to the pipeline benchmark','baseline');
    }
  }
  renderMetrics();
  if (!rows.length) return;
  resultTable.append(el('h3',title));
  const pairs=rows.map(r=>({op:metricScope(performanceRows.find(m=>m.op===r.op && (!r.unit||m.unit===r.unit))||r),current:median(r.candidate_cycles),baseline:median(r.baseline_cycles),
    speedup:r.speedup,currentSamples:r.candidate_cycles.length,baselineSamples:r.baseline_cycles.length}));
  function changePercent(current,baseline) {
    if (!Number.isFinite(current) || !Number.isFinite(baseline) || baseline===0) return null;
    return (current-baseline)*100/baseline;
  }
  function signedPercent(value) {
    return Number.isFinite(value) ? (value>0?'+':'')+value.toFixed(2)+'%' : '—';
  }
  const table=grid(resultTable,['Workload','Current cycles/call','Baseline cycles/call','Change (cycles/call)','Relative change','Speedup','Current samples','Baseline samples'],
    pairs.map(p=>[p.op,p.current,p.baseline,p.current-p.baseline,signedPercent(changePercent(p.current,p.baseline)),
      shown(p.speedup)+'×',p.currentSamples,p.baselineSamples]),'comparison-table');
  const maxCycles=Math.max(...pairs.flatMap(p=>[p.current,p.baseline]));
  if (maxCycles>0 && Number.isFinite(maxCycles)) {
    resultTable.append(el('h3','Median cycles per call'));
    const plot=el('div',undefined,'metric-plot');
    for (const [i,p] of pairs.entries()) {
      const cells=table.tBodies[0].rows[i].cells;
      const delta=changePercent(p.current,p.baseline);
      cellBar(cells[4],delta,100,'Change relative to baseline cycles',delta<0?'decrease':'increase');
      cellBar(cells[1],p.current,maxCycles,'Largest median cycles/call across both reports');
      cellBar(cells[2],p.baseline,maxCycles,'Largest median cycles/call across both reports','baseline');
      plot.append(el('div',p.op,'metric-group'));
      plotRow(plot,'Current',p.current,maxCycles,'');
      plotRow(plot,'Baseline',p.baseline,maxCycles,'','baseline');
    }
    plotAxis(plot,maxCycles,'');
    resultTable.append(plot);
  }
  const streams=rows.flatMap(r=>(r.pipelinePairs||[]).map(({current,baseline})=>[
    metricScope(r),current.name,current.percent,baseline.percent,current.percent-baseline.percent]));
  if(streams.length){
    resultTable.append(el('h3','Throughput comparison'));
    const table=grid(resultTable,['Result','Pipeline','Current (%)','Baseline (%)','Change (percentage points)'],streams,'comparison-streams');
    streams.forEach((r,i)=>{
      const cells=table.tBodies[0].rows[i].cells;
      cellBar(cells[2],r[2],100,'Current throughput relative to the pipeline benchmark');
      cellBar(cells[3],r[3],100,'Baseline throughput relative to the pipeline benchmark','baseline');
      cellBar(cells[4],r[4],100,'Difference on the 100 percentage point scale',r[4]<0?'decrease':'increase');
      cells[4].textContent=(r[4]>0?'+':'')+shown(r[4]);
      cells[4].title=cells[4].textContent+' percentage points';
    });
  }
  if (memoryChanges.length) {
    resultTable.append(el('h3','Memory interface changes'));
    const percentages=memoryChanges.map(r=>changePercent(r.candidate,r.baseline));
    const memoryTable=grid(resultTable,['Interface','Metric','Current','Baseline','Change','Relative change'],
      memoryChanges.map((r,i)=>[r.boundary,r.metric,r.candidate,r.baseline,r.delta,signedPercent(percentages[i])]));
    for (const [i,row] of Array.from(memoryTable.tBodies[0].rows).entries()) {
      cellBar(row.cells[5],percentages[i],100,'Change relative to baseline',percentages[i]<0?'decrease':'increase');
    }
  }
}
displayComparison(comparisons,d.comparison?.baseline_report?.split('/').filter(Boolean).pop() || 'Recorded baseline',changes);
function compatibleRows(other) {
  const a = d.performance_comparison, b = other?.performance_comparison;
  if (other?.schema!=='xsai-prof.analysis/v1') throw Error('Select an XSAI-Prof analysis report.');
  if (a?.schema!=='xsai-prof.perf-match/v1'||b?.schema!==a.schema||a.status!=='available'||b.status!=='available'||
      !/^[a-f0-9]{64}$/.test(a.identity_sha256)||a.identity_sha256!==b.identity_sha256)
    throw Error('Performance identities differ or this report predates baseline matching.');
  const key = m => JSON.stringify([m.op,m.unit]);
  const right = other.performance?.measurements || [], left = new Map(right.map(r=>[key(r),r]));
  if (!right.length || right.length!==left.size || left.size!==performanceRows.length ||
      new Set(performanceRows.map(key)).size!==left.size) throw Error('Workload sets differ.');
  return performanceRows.map(m=>{
    const baseline = left.get(key(m));
    if (!baseline) throw Error('Workload or execution unit differs.');
    for (const r of [m,baseline]) {
      if (!Array.isArray(r.cycles)||!r.cycles.length||!r.cycles.every(c=>Number.isFinite(c)&&c>0))
        throw Error('Performance samples must contain positive finite cycle counts.');
    }
    const pipelinePairs=[];
    for(const current of m.throughput?.pipelines||[]){
      const peer=baseline.throughput?.pipelines?.find(p=>p.name===current.name && p.unit===current.unit &&
        p.reference?.group===current.reference?.group && p.reference?.log_sha256 &&
        p.reference.log_sha256===current.reference?.log_sha256 && p.reference_per_cycle===current.reference_per_cycle);
      if(peer && Number.isFinite(peer.percent))pipelinePairs.push({current,baseline:peer});
    }
    const baselineGroups={};
    for(const p of baseline.throughput?.pipelines||[])baselineGroups[p.reference?.group]=(baselineGroups[p.reference?.group]||0)+1;
    return {op:m.op,unit:m.unit,pipelinePairs,baselineGroups,baselineSamples:baseline,baselineFrequency:other.result_context?.frequency_mhz,candidate_cycles:m.cycles,baseline_cycles:baseline.cycles,
      speedup:median(baseline.cycles)/median(m.cycles)};
  });
}
const savedBaselines=new Map(),baselinePicker=el('select'),removeBaseline=el('button','Remove baseline');
baselinePicker.setAttribute('aria-label','Active baseline');
cmp.insertBefore(baselinePicker,comparisonStatus);cmp.insertBefore(removeBaseline,comparisonStatus);
function chooseBaseline(id){
  const item=savedBaselines.get(id);
  setSourceBaseline(item?.sourcePCs||[]);
  if(item)displayComparison(item.rows,item.title,[]);
  else displayComparison(comparisons,d.comparison?.baseline_report?.split('/').filter(Boolean).pop()||'Recorded baseline',changes);
  baselinePicker.replaceChildren();
  options(baselinePicker,'Active baseline',[['','Recorded comparison'],...[...savedBaselines].map(([key,b])=>[key,b.title])]);
  baselinePicker.value=id;baselinePicker.hidden=!savedBaselines.size;removeBaseline.hidden=!item;
  comparisonStatus.textContent=item?'Uninstrumented performance comparison':'';
}
baselinePicker.onchange=()=>{++baselineRequest;chooseBaseline(baselinePicker.value);};
removeBaseline.onclick=()=>{++baselineRequest;savedBaselines.delete(baselinePicker.value);chooseBaseline('');};
baselinePicker.hidden=removeBaseline.hidden=true;
let baselineRequest = 0;
baselineFile.onchange = async () => {
  const file = baselineFile.files[0], request = ++baselineRequest;
  if (!file) return;
  try {
    const {data:other}=await readDocument(file);
    if (request!==baselineRequest) return;
    const title=other.display_title||other.label||file.name,rows=compatibleRows(other);
    const key=String(request);savedBaselines.set(key,{title,rows,sourcePCs:other.source_pcs||[]});chooseBaseline(key);
    baselineFile.value='';
  } catch (error) {
    if (request!==baselineRequest) return;
    comparisonStatus.textContent = 'Baseline rejected: '+error.message;
  }
};
const restore = el('button','Restore recorded comparison');
restore.onclick = () => {
  ++baselineRequest;baselineFile.value='';chooseBaseline('');
};
cmp.insertBefore(restore,comparisonStatus);

async function readDocument(file) {
  const text=await file.text();
  function block(id) {
    const marker='<script type="application/json" id="'+id+'">';
    const start=text.indexOf(marker), end=text.indexOf('</scr'+'ipt>',start+marker.length);
    return start>=0 && end>=0 ? JSON.parse(text.slice(start+marker.length,end)) : null;
  }
  const html=text.trimStart().startsWith('<');
  const data=html?block('data'):JSON.parse(text);
  if(data?.schema!=='xsai-prof.analysis/v1' || !Array.isArray(data.performance?.measurements))
    throw Error('Select an XSAI-Prof HTML report or analysis JSON.');
  return {data,notes:html?block('notes'):null};
}

const strip=el('div',undefined,'page-strip'), nav=by('nav'), actions=document.querySelector('.actions');
nav.before(strip);strip.append(nav,actions);
function actionMenu(name) {
  const menu=el('details'), label=el('summary',name), items=el('div');
  menu.append(label,items);actions.insertBefore(menu,by('exports'));
  return items;
}
function menuCommand(items,label,action) {
  const button=el('button',label);
  button.onclick=()=>{items.parentElement.open=false;action();};
  items.append(button);
}
const toolsMenu=actionMenu('Tools'), viewMenu=actionMenu('View');
menuCommand(toolsMenu,'Find instruction',()=>{tab('source');search.focus();});
menuCommand(toolsMenu,'Filter metrics',()=>{tab('raw');metricFilter.focus();});
menuCommand(viewMenu,'Toggle table bars',()=>document.body.classList.toggle('no-fills'));
menuCommand(viewMenu,'Execution timeline',()=>tab('timeline'));
const menus=[...actions.querySelectorAll('details')];
for (const menu of menus) {
  menu.name='report-toolbar';
  menu.addEventListener('keydown',event=>{
    if (event.key==='Escape') {menu.open=false;menu.querySelector('summary').focus();}
  });
  menu.addEventListener('click',event=>{
    if (event.target.closest('button')) menu.open=false;
  });
}
document.addEventListener('click',event=>{
  for (const menu of menus) if (!menu.contains(event.target)) menu.open=false;
});
const transposePath='M11 18H7a3 3 0 0 1-3-3V5 M1 8l3-3 3 3 M13 6h4a3 3 0 0 1 3 3v10 M17 16l3 3 3-3';
const icons=[
  [transpose,transposePath],[rawTranspose,transposePath],
  [by('tab-comparison'),'M3 6h5l4 6h8 M3 18h5l4-6 M16 8l4 4-4 4'],
  [toolsMenu.previousElementSibling,'m4 3 5 4-2 2-4-5 M8 9l11 11 M20 3a5 5 0 0 0-6 6L4 19l2 2L16 11a5 5 0 0 0 5-6l-3 3-2-2z'],
  [viewMenu.previousElementSibling,'M2 12q10-15 20 0-10 15-20 0z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0'],
  [by('exports').querySelector('summary'),'M12 3H4v18h12v-5 M11 12h11m-4-4 4 4-4 4']
];
for(const [button,path] of icons) {
  const ns='http://www.w3.org/2000/svg', svg=document.createElementNS(ns,'svg'), line=document.createElementNS(ns,'path');
  svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
  line.setAttribute('d',path);line.setAttribute('fill','none');line.setAttribute('stroke','currentColor');
  line.setAttribute('stroke-width','1.8');svg.append(line);button.prepend(svg);
}
if(window===window.top) {
  const bar=el('div'),welcome=el('section'), files=el('input'), status=el('p'), documents=[];
  const header=document.querySelector('header'),main=document.querySelector('main');
  bar.id='documents';welcome.id='document-welcome';welcome.hidden=true;
  const shell=el('div',undefined,'document-shell'),body=el('div',undefined,'document-body');
  const explorer=el('aside',undefined,'report-explorer'),reportList=el('div'),filter=el('input');
  const hide=el('button','Hide explorer'),openExplorer=el('button','Project explorer');
  openExplorer.setAttribute('aria-controls','project-explorer');explorer.id='project-explorer';
  filter.type='search';filter.placeholder='Filter reports';filter.setAttribute('aria-label','Filter reports');
  const heading=el('div',undefined,'explorer-heading');heading.append(el('strong','Project explorer'),hide);
  const loadReport=el('button','Open report…');loadReport.onclick=()=>files.click();
  explorer.append(heading,filter,reportList,loadReport);
  header.before(shell);shell.append(explorer,body);body.append(bar,welcome,header,main);
  bar.append(openExplorer);
  function setExplorer(open){
    shell.classList.toggle('explorer-open',open);openExplorer.hidden=open;
    openExplorer.setAttribute('aria-expanded',String(open));
  }
  const wide=matchMedia('(min-width:1050px)');
  wide.onchange=e=>setExplorer(e.matches);setExplorer(wide.matches);
  hide.onclick=()=>{setExplorer(false);openExplorer.focus();};
  openExplorer.onclick=()=>{setExplorer(true);filter.focus();};
  filter.oninput=()=>{for(const b of reportList.children)b.hidden=!b.textContent.toLowerCase().includes(filter.value.toLowerCase());};
  files.type='file';files.accept='.html,.json';files.setAttribute('aria-label','Open report');
  welcome.append(el('h2','Open report'),files,status);
  function documentButton(label,pane) {
    const button=el('button',label);
    let entry;
    if(pane!==welcome){
      entry=el('button',label);entry.onclick=()=>button.click();reportList.append(entry);filter.oninput();
    }
    documents.push([button,pane,entry]);openExplorer.before(button);
    button.onclick=()=>{
      for(const [tabButton,view,entry] of documents){
        const selected=button===tabButton;
        tabButton.setAttribute('aria-current',String(selected));
        view.hidden=!selected;
        if(entry)entry.setAttribute('aria-current',String(selected));
      }
      header.hidden=main.hidden;
    };
    return button;
  }
  documentButton('Welcome',welcome);
  documentButton(reportTitle,main).click();
  files.onchange=async()=>{
    try {
      const file=files.files[0];if(!file)return;
      const other=await readDocument(file);
      const frame=el('iframe',undefined,'report-document');
      frame.title=other.data.display_title||other.data.label||file.name;
      frame.setAttribute('sandbox','allow-scripts allow-downloads');
      const blocks=['notes','data'].map((id,i)=>{
        const block=by(id).cloneNode(false);
        block.textContent=JSON.stringify(i?other.data:(other.notes||{})).replaceAll('<','\\u003c');
        return block.outerHTML;
      });
      const script=document.scripts[document.scripts.length-1];
      const url=URL.createObjectURL(new Blob(['<!doctype html><html lang="en">',document.head.outerHTML,
        '<body>',initialShell,...blocks,script.outerHTML,'</body></html>'],{type:'text/html'}));
      frame.src=url;frame.onload=()=>URL.revokeObjectURL(url);
      welcome.after(frame);documentButton(frame.title,frame).click();
      status.textContent='';
    }catch(error){status.textContent=error.message;}finally{files.value='';}
  };
}
