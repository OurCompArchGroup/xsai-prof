// Both views use the recorded window length, including the last partial window.
function sampleRate(g,m,i){
  return m.counts[i]/(g.end[i]-g.begin[i])*(m.unit==='%'?100:1);
}
function samplingGroups(groups){
  const cycles=new Set(['frontend_stall_cycle','backend_stall_cycle','amu_active_cycle',
    'amu_mte_active','amu_aml_active','amu_bml_active','amu_cml_load_active','amu_cml_store_active']);
  return groups.map(g=>({...g,series:g.series.map(m=>cycles.has(m.name)?{...m,unit:'%'}:m)}));
}
function sampleLabel(m) {
  if(m.label)return m.label;
  const labels={
    amu_active_cycle:'AMU Activity',amu_mte_active:'Matrix Compute',
    amu_aml_active:'Tile Loader 0',amu_bml_active:'Tile Loader 1',
    amu_cml_load_active:'Accumulator Load',amu_cml_store_active:'Accumulator Store',
    amu_mem_wr_req:'Matrix Memory Write Requests',amu_mem_rd_req:'Matrix Memory Read Requests',
    dispatch_stall_cycle_rob:'Dispatch Stalls: ROB Not Ready',
    frontend_stall_cycle:'Frontend Stall Cycles',backend_stall_cycle:'Backend Stall Cycles',
    dcache_req_fire:'Data Cache Requests Accepted',MEMSTALL_ANY_LOAD:'Load Stall Cycles',load_req:'Load Requests',sbuffer_req_fire:'Store Buffer Requests',
    'CPU retired instructions':'IPC','RVV retired instructions':'RVV Instructions Retired',
    l1D_write_dcache_miss:'L1D Write Miss Event',l1D_read_dcache_miss:'L1D Read Misses',
    l1D_write_dcache_access:'L1D Write Accesses',l1D_read_dcache_access:'L1D Read Accesses'
  };
  if(Object.hasOwn(labels,m.name))return labels[m.name];
  if(m.event_id==null)return m.name;
  const words={req:'Requests',rd:'Read',wr:'Write',cnt:'Count',instr:'Instructions',rob:'ROB',
    dcache:'Data Cache',icache:'Instruction Cache',alu:'ALU',rvv:'RVV',ifu:'IFU',amu:'Matrix',l2:'L2',l1D:'L1D'};
  return m.name.replace(/([a-z])([A-Z])/g,'$1 $2').split(/[_ ]+/).map(w=>
    Object.hasOwn(words,w)?words[w]:w.charAt(0).toUpperCase()+w.slice(1)).join(' ');
}
// Keep the same signal color across presets, Custom and pinned timeline tracks.
function sampleColor(m) {
  const name=m.name;
  if(name==='frontend_stall_cycle')return '#69a9d5';
  if(name==='backend_stall_cycle')return '#ef9656';
  if(/cache_miss/i.test(name))return '#dc807d';
  if(/l1D_write_dcache_access/.test(name))return '#c7a0d5';
  if(/stall/i.test(name))return '#dc887d';
  if(/cache|^l1d/i.test(name))return '#78b9bd';
  if(name==='amu_active_cycle')return '#ef9656';
  if(name==='amu_cml_store_active')return '#efa65d';
  if(/^amu_(aml|bml|cml_load)_active/.test(name))return '#86b9d4';
  if(/amu_mem_rd|^load_req/.test(name))return '#86b9d4';
  if(/amu_mem_wr|^sbuffer_req/.test(name))return '#efa65d';
  if(/^RVV /.test(name))return '#b5a0d6';
  if(/^ComputeIssue|^amu_/.test(name))return '#79cda9';
  if(/retired instructions/.test(name))return '#aebdca';
  return '#ef9656';
}
function sampleTotalUnit(m) {
  if(/^(amu_mem_(rd|wr)_req$|load_req|sbuffer_req_fire$|dcache_req_fire$)/.test(m.name))return 'requests';
  if(m.unit==='%' || /_stall_cycle$/.test(m.name))return 'cycles';
  if(/retired instructions/.test(m.name))return 'retired';
  return m.unit.split('/')[0];
}
function sampleSignal(m) {
  return m.name+(m.event_id==null?'':' #'+m.event_id);
}
function sameSampleGrid(a,b) {
  return a.clock===b.clock && a.hart===b.hart && a.pass_id && a.pass_id===b.pass_id &&
    a.begin.length===b.begin.length && a.begin.every((v,i)=>v===b.begin[i] && a.end[i]===b.end[i]);
}

// Occupancy of issued tasks, using the union of [issue, finish) on the CUTE clock.
function cuteSampleGroup(tasks) {
  const spans=[];
  for(const t of tasks.filter(t=>t.kind==='Compute' && t.end>t.begin).sort((a,b)=>a.begin-b.begin)){
    const last=spans.at(-1);
    if(last && last.end>=t.begin)last.end=Math.max(last.end,t.end);
    else spans.push({...t});
  }
  if(!spans.length)return;
  const first=tasks.reduce((v,t)=>Math.min(v,t.begin),Infinity);
  const last=tasks.reduce((v,t)=>Math.max(v,t.end),first);
  const period=32*Math.max(1,Math.ceil((last-first)/(32*4096)));
  const begin=[],end=[],counts=[];
  let j=0;
  for(let a=first;a<last;a+=period){
    const b=Math.min(last,a+period);
    while(j<spans.length && spans[j].end<=a)j++;
    let n=0;
    for(let k=j;k<spans.length && spans[k].begin<b;k++)
      n+=Math.min(b,spans[k].end)-Math.max(a,spans[k].begin);
    begin.push(a);end.push(b);counts.push(n);
  }
  return {source:'CUTE task intervals',clock:'CUTE cycles',period,begin,end,
    series:[{label:'Time with CUTE Compute Tasks in Flight',name:'ComputeIssue → ComputeWriteCFinish',counts,unit:'%'}]};
}

function samplePresets(groups,tasks) {
  const presets=new Map();
  function add(name,g,series) {
    if(!series.length)return;
    if(!presets.has(name))presets.set(name,[]);
    presets.get(name).push({...g,series,preset:name});
  }
  const cute=cuteSampleGroup(tasks);
  if(cute)add('Compute',cute,cute.series);
  for(const g of groups){
    const vector=g.series.filter(m=>m.name==='RVV retired instructions');
    add('Compute',g,vector);
  }
  for(const g of groups.filter(g=>g.event_group==='MemBlock')){
    const memory=[];
    for(const name of ['amu_mem_rd_req','amu_mem_wr_req','load_req','sbuffer_req_fire','dcache_req_fire']){
      const series=g.series.filter(m=>m.name===name);
      if(!series.length)continue;
      memory.push(combineSamples(series,sampleLabel(series[0])));
    }
    add('Memory',g,memory);
  }
  for(const g of groups.filter(g=>g.event_group==='backend')){
    const fixed=groups.find(o=>o.source==='Fixed counters' && sameSampleGrid(g,o));
    const ipc=fixed?.series.find(m=>m.name==='Fixed retired instructions');
    const stalls=g.series.filter(m=>['frontend_stall_cycle','backend_stall_cycle'].includes(m.name));
    add('Pipeline',g,ipc?[{...ipc,origin:fixed.source,label:'IPC'},...stalls]:stalls);
  }
  if(!presets.has('Pipeline')){
    for(const g of groups)add('Pipeline',g,g.series.filter(m=>m.name==='CPU retired instructions'));
  }
  for(const g of groups){
    const cache=[];
    for(const [label,pattern] of [
      ['L1D Read',/^l1D_read_dcache_(access|miss)$/],['L1D Write',/^l1D_write_dcache_(access|miss)$/],
      ['L2',/^Slice\d+_l2_cache_(access|miss)$/]]){
      const matches=g.series.filter(m=>pattern.test(m.name));
      if(!matches.length)continue;
      for(const kind of ['access','miss']){
        const series=matches.filter(m=>m.name.endsWith(kind));
        if(label==='L1D Write' && kind==='miss')continue; // Includes ordinary stores in this RTL.
        if(series.length)cache.push(combineSamples(series,label+(kind==='access'?' Accesses':' Misses')));
      }
    }
    add('Cache',g,cache);
  }
  return presets;
}
function combineSamples(series,label) {
  if(series.length===1)return series[0];
  const counts=series[0].counts.map((_,i)=>series.reduce((n,m)=>n+m.counts[i],0));
  return {label,group:series[0].group,name:series.map(sampleSignal).join(' + '),unit:series[0].unit,counts,
    total:counts.reduce((n,v)=>n+v,0),boundary:series[0].boundary};
}

// Each column retains its recorded begin, exclusive end and event numerator.
function renderSampling(host, groups, tasks, tracks) {
  if (!groups?.length) return;
  const section=el('details',undefined,'measure-section pm-sampling');
  section.open=true;
  section.append(el('summary','PM Sampling'));
  function selector(label) {
    const select=el('select');
    select.setAttribute('aria-label',label);
    select.title=label;
    return select;
  }
  const controls=el('div',undefined,'toolbar'), groupPicker=selector('Sample source');
  const metricPicker=selector('Sample metric'), secondPicker=selector('Second sample metric');
  const rangePicker=selector('Sample range');
  const presets=samplePresets(groups,tasks);
  const custom=groups.slice(),hardware=groups.filter(g=>g.event_group);
  if(hardware.length>1 && hardware.every(g=>sameSampleGrid(g,hardware[0]))){
    const series=hardware.flatMap(g=>g.series.map(m=>({...m,origin:g.source,group:g.event_group})));
    custom.push({...hardware[0],source:'All HPM events ('+series.length+')',event_group:'All',series,combined:true});
  }
  const tabs=el('div',undefined,'sample-tabs');
  let sources=groups;
  function selectPreset(name) {
    sources=presets.get(name)||custom;
    for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.textContent===name));
    groupPicker.replaceChildren();
    sources.forEach((group,i)=>{
      const option=el('option',group.source+(group.hart===undefined?'':' (hart '+group.hart+')'));
      option.value=String(i);groupPicker.append(option);
    });
    if(sources.at(-1).combined)groupPicker.selectedIndex=sources.length-1;
    groupPicker.hidden=sources.length===1;
    chooseGroup();
  }
  for(const name of [...presets.keys(),'Custom']){
    const b=el('button',name);
    b.onclick=()=>selectPreset(name);tabs.append(b);
  }
  const csv=el('button','Export samples'), plot=el('div'), caption=el('dl',undefined,'sample-fields');
  const sample=el('input'), readout=el('output');
  sample.type='range';sample.step=1;sample.setAttribute('aria-label','Sample interval');
  const zoom=el('button','Zoom in'),reset=el('button','Reset zoom');
  let zoomed=null, comparisons=[];
  const search=el('input'),locate=el('button','Show interval in Timeline');
  search.type='search';search.placeholder='Find event';search.setAttribute('aria-label','Find sample event');
  controls.append(groupPicker,rangePicker,search,metricPicker,secondPicker,zoom,reset,csv,locate);
  const details=el('details',undefined,'hardware-breakdown'),counts=el('div',undefined,'sample-counts');
  details.append(el('summary','Sample details'),caption,counts);
  if(presets.size)section.append(tabs);
  section.append(controls,plot,sample,readout,details);
  host.append(section);
  plot.className='sample-plots';
  let plotWidth=0;
  const observer=new ResizeObserver(([entry])=>{
    const width=Math.floor(entry.contentRect.width);
    if (width>0 && width!==plotWidth) {
      plotWidth=width;
      draw(true);
    }
  });
  observer.observe(plot);
  const current=()=>sources[groupPicker.selectedIndex];
  function svg(tag,attrs) {
    const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
    Object.entries(attrs).forEach(([key,value])=>node.setAttribute(key,value));
    return node;
  }
  function interval(g) {
    if(zoomed)return zoomed;
    if(rangePicker.value==='Invocation' && g.focus) {
      const begin=g.begin.findIndex(v=>v>=g.focus[0]);
      let end=begin;
      while(end<g.end.length && g.end[end]<=g.focus[1]) end++;
      return [begin,end];
    }
    return [0,g.begin.length];
  }
  function draw(keepCursor=false) {
    const g=current(), metrics=g.preset?g.series:[g.series[Number(metricPicker.value)]];
    if (!metricPicker.options.length) {
      plot.replaceChildren(el('p','No matching events.'));readout.replaceChildren();counts.replaceChildren();caption.replaceChildren();
      sample.disabled=zoom.disabled=reset.disabled=locate.disabled=true;return;
    }
    sample.disabled=locate.disabled=false;
    if(!g.preset && secondPicker.selectedIndex>0) metrics.push(comparisons[Number(secondPicker.value)]);
    const [lo,hi]=interval(g),first=g.begin[lo],last=g.end[hi-1],span=last-first;
    const width=Math.max(plotWidth,320), leftEdge=64, rightEdge=width-12;
    const x=stamp=>leftEdge+(rightEdge-leftEdge)*(stamp-first)/span;
    const markers=[];
    plot.replaceChildren();
    const maxima=metrics.map(m=>{
      let max=0;
      for(let i=lo;i<hi;i++) max=Math.max(max,sampleRate(g,m,i));
      return max;
    });
    const sharedScale=metrics.length===2 && metrics[0].unit===metrics[1].unit;
    for(const [index,m] of metrics.entries()) {
      const chart=svg('svg',{width:'100%',height:154,role:'img','aria-label':m.name+' by '+g.clock});
      const color=sampleColor(m);
      const figure=el('figure'), title=el('figcaption',sampleLabel(m)+' ('+m.unit+')');
      if(sampleLabel(m)!==sampleSignal(m)){
        const signal=el('code',sampleSignal(m));signal.title=signal.textContent;title.append(signal);
      }
      if(tracks?.supports(g)){
        const key=JSON.stringify([g.pass_id,g.clock,g.hart,m.group||m.origin||g.source,m.event_id,m.name]);
        const pin=el('button','Add to Timeline');
        const sync=()=>{pin.textContent=tracks.has(key)?'Remove from Timeline':'Add to Timeline';};
        pin.addEventListener('trackchange',sync);
        sync();
        pin.onclick=()=>tracks.toggle(key,{g,m,color});
        title.append(pin);
      }
      figure.append(title,chart);
      const maximum=m.unit==='%'?100:sharedScale?Math.max(...maxima):maxima[index];

      const y=v=>126-99*v/(maximum||1);
      for(const tick of (maximum>0?[0,.5,1]:[0])) {
        const pos=126-99*tick;
        chart.append(svg('line',{x1:leftEdge,x2:rightEdge,y1:pos,y2:pos,stroke:'#414345'}));
        const label=svg('text',{x:58,y:pos+4,'text-anchor':'end','font-size':12});
        label.textContent=Number((maximum*tick).toPrecision(3)).toString();chart.append(label);
      }
      for(const fraction of (width<600?[0,.5,1]:[0,.25,.5,.75,1])) {
        const stamp=Math.round(first+span*fraction);
        const label=svg('text',{x:x(stamp),y:146,'text-anchor':fraction===1?'end':'middle','font-size':12});
        label.textContent=formatCount(stamp);chart.append(label);
      }
      const axis=svg('text',{x:rightEdge,y:13,'text-anchor':'end','font-size':12});
      axis.textContent=g.clock;chart.append(axis);
      const segments=[];
      for(let i=lo;i<hi;i++) {
        const pen=i>lo && g.end[i-1]===g.begin[i]?'L':'M';
        segments.push(pen+x(g.begin[i])+' '+y(sampleRate(g,m,i))+' H'+x(g.end[i]));
      }
      chart.append(svg('path',{d:segments.join(' '),fill:'none',stroke:color,'stroke-width':2}));
      const marker=svg('line',{y1:22,y2:126,stroke:'#c9dbe8','stroke-width':1});
      markers.push(marker);chart.append(marker);plot.append(figure);
      chart.onpointermove=event=>{
        const point=new DOMPoint(event.clientX,event.clientY).matrixTransform(chart.getScreenCTM().inverse());
        const stamp=first+(point.x-leftEdge)*span/(rightEdge-leftEdge);
        let left=lo,right=hi;
        while(left<right){const mid=Math.floor((left+right)/2);if(g.end[mid]<=stamp)left=mid+1;else right=mid;}
        const i=left;
        if(i>=lo && i<hi && stamp>=g.begin[i]){sample.value=i;inspect();}
      };
    }
    const previous=Number(sample.value);
    sample.min=lo;sample.max=hi-1;sample.value=keepCursor?Math.max(lo,Math.min(hi-1,previous)):lo;
    zoom.disabled=hi-lo<=1;reset.disabled=zoomed===null;
    function inspect() {
      const i=Number(sample.value),left=g.begin[i],right=g.end[i];
      for(const marker of markers) {
        marker.setAttribute('x1',x(left));marker.setAttribute('x2',x(left));
      }
      readout.replaceChildren(el('span','Cycle '+formatCount(left)));
      counts.replaceChildren(el('p','Sample interval: ['+formatCount(left)+', '+formatCount(right)+')'));
      for (const m of metrics){
        readout.append(el('span',sampleLabel(m)+': '+shown(sampleRate(g,m,i))+' '+m.unit));
        counts.append(el('p',m.name+': '+formatCount(m.counts[i])+' / '+formatCount(right-left)+(m.unit==='%'?' × 100':'')+' = '+shown(sampleRate(g,m,i))+' '+m.unit));
      }
    }
    locate.hidden=!g.pass_id;
    locate.onclick=()=>{
      const i=Number(sample.value);
      tab('timeline');openRange({name:metrics[0].name,begin_commit:g.begin[i],end_commit:g.end[i]});
    };
    sample.oninput=inspect;inspect();
    const covered=g.end.slice(lo,hi).reduce((sum,end,j)=>sum+end-g.begin[lo+j],0);
    const fields=[['Source',g.preset==='Pipeline' && metrics[0].origin?'Fixed counters / Backend':g.source],['Clock',g.clock],['Samples in view',hi-lo],
      g.trigger?['Trigger',g.trigger]:['Nominal period',formatCount(g.period)+' cycles'],
      ['Observed cycles',formatCount(covered)]];
    if(g.pass_id) fields.push(['Pass',g.pass_id]);
    if(g.event_group && !g.preset) fields.push(['Group / ID',(metrics[0].group||g.event_group)+' / '+metrics[0].event_id],
      ['Observed at',metrics[0].boundary],['Capture total',formatCount(metrics[0].total)]);
    if(sharedScale) fields.push(['Vertical scale','Shared']);
    if(g.source==='Timestamped trace' && last-g.begin[hi-1]!==g.period)
      fields.push(['Final window',formatCount(last-g.begin[hi-1])+' cycles']);
    if (covered<span) fields.push(['Cycles in gaps',formatCount(span-covered)]);
    if (g.validation) fields.push(['Matching windows',g.validation.exact+'/'+g.validation.windows],
      ['Largest difference',g.validation.max_absolute_difference+' instructions']);
    caption.replaceChildren();
    for (const [label,value] of fields) {
      const field=el('div');
      field.append(el('dt',label),el('dd',value));
      caption.append(field);
    }
  }
  function chooseMetric() {
    const g=current();
    secondPicker.replaceChildren(el('option','Add a second metric'));
    comparisons=[];
    for(const other of g.combined?[g]:groups){
      const shared=other===g || (g.event_group && other.event_group && sameSampleGrid(g,other));
      if(!shared)continue;
      other.series.forEach((m,i)=>{
        if(other===g && i===Number(metricPicker.value))return;
        const option=el('option',(g.combined?m.group+' / ':other===g?'':other.event_group+' / ')+metricText(m));
        option.value=comparisons.length;comparisons.push(m);secondPicker.append(option);
      });
    }
    if(g.validation && secondPicker.options.length>1)secondPicker.selectedIndex=1;
    draw();
  }
  function metricText(m){
    const label=sampleLabel(m),raw=sampleSignal(m);
    return label===raw?label:label+' ('+raw+')';
  }
  function chooseGroup() {
    zoomed=null;
    const g=current();
    metricPicker.hidden=secondPicker.hidden=!!g.preset;
    search.hidden=!!g.preset || !g.event_group;search.value='';locate.hidden=!g.pass_id;
    function filterMetrics() {
      metricPicker.replaceChildren();
      g.series.forEach((m,i)=>{
        if(!search.value || metricText(m).toLowerCase().includes(search.value.toLowerCase())){
          const option=el('option',(g.combined?m.group+' / ':'')+metricText(m));option.value=i;metricPicker.append(option);
        }
      });
      if(g.preset)draw();else chooseMetric();
    }
    search.oninput=filterMetrics;
    rangePicker.replaceChildren(el('option','Full capture'));
    if(g.focus && g.begin.some((v,i)=>v>=g.focus[0] && g.end[i]<=g.focus[1])) {
      rangePicker.append(el('option','Invocation'));rangePicker.selectedIndex=1;
    }
    rangePicker.hidden=rangePicker.options.length===1;
    filterMetrics();
  }
  groupPicker.onchange=chooseGroup;metricPicker.onchange=chooseMetric;
  secondPicker.onchange=()=>draw(true);rangePicker.onchange=()=>{zoomed=null;draw();};
  zoom.onclick=()=>{
    const [lo,hi]=interval(current()),width=Math.ceil((hi-lo)/2);
    const left=Math.max(lo,Math.min(hi-width,Number(sample.value)-Math.floor(width/2)));
    zoomed=[left,left+width];draw(true);
  };
  reset.onclick=()=>{zoomed=null;draw(true);};
  csv.onclick=()=>{
    const g=current(),[lo,hi]=interval(g);
    const rows=[['Source','Hart','Clock','Metric','Begin (inclusive)','End (exclusive)','Count','Rate','Unit','Group','Event ID','Pass','Boundary']];
    for(const m of g.series) for(let i=lo;i<hi;i++)
      rows.push([m.origin||g.source,g.hart??'',g.clock,m.name,g.begin[i],g.end[i],m.counts[i],sampleRate(g,m,i),m.unit,m.group??(g.preset?'':g.event_group??''),m.event_id??'',g.pass_id??'',m.boundary??'']);
    downloadFile('samples.csv','text/csv;charset=utf-8',[rows.map(r=>r.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n')]);
  };
  selectPreset(presets.keys().next().value||'Custom');
}

function renderRawSamples(host, groups) {
  const section=el('details',undefined,'measure-section');
  section.id='raw-samples';section.append(el('summary','HPM window counts'));
  const controls=el('div',undefined,'toolbar'), group=el('select'), query=el('input'), cycle=el('input');
  group.setAttribute('aria-label','Raw event group');
  groups.forEach(g=>group.append(el('option',g.event_group)));
  query.type='search';query.placeholder='Event name or ID';query.setAttribute('aria-label','Raw event name or ID');
  cycle.type='number';cycle.placeholder='CPU cycle';cycle.setAttribute('aria-label','Raw CPU cycle');
  const table=el('div',undefined,'scroll'), csv=el('button','Export HPM counts'), caption=el('output');
  controls.append(group,query,cycle,csv);section.append(controls,caption,table);host.querySelector('h2')?.after(section);
  if(!section.parentNode)host.append(section);
  const columns=['Group','ID','Event','Begin','End (exclusive)','Count','Cycles','Rate','Unit','Pass'];
  function show() {
    const g=groups[group.selectedIndex], rows=[];
    const q=query.value.toLowerCase(), tick=cycle.valueAsNumber;
    for(const m of g.series) {
      if(q && !sampleLabel(m).toLowerCase().includes(q) && !m.name.toLowerCase().includes(q) && String(m.event_id)!==q)continue;
      for(let i=0;i<g.begin.length;i++){
        const a=g.begin[i],b=g.end[i];
        if(Number.isFinite(tick) && !(a<=tick && tick<b))continue;
        rows.push([g.event_group,m.event_id,m.name,a,b,m.counts[i],b-a,sampleRate(g,m,i),m.unit,g.pass_id]);
      }
    }
    caption.textContent=rows.length>150?'Showing 150 of '+formatCount(rows.length)+' matching windows':formatCount(rows.length)+' matching windows';
    table.replaceChildren();grid(table,columns,rows.slice(0,150));
    csv.onclick=()=>downloadFile('hpm-counts.csv','text/csv;charset=utf-8',[
      [columns,...rows].map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n')
    ]);
  }
  section.ontoggle=()=>{if(section.open)show();};
  group.onchange=query.oninput=cycle.oninput=show;
}
