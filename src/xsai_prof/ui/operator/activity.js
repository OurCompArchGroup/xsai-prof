/* Component rows share one CPU-cycle axis. Density is scaled within each row. */
function renderActivity(host, capture, onPC, onTask, nativeTasks=[], sampleTracks=new Map(), groups) {
  const windows=capture?.windows||[];
  if (!windows.length && !nativeTasks.length) return;
  const make = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const fmt = value => value.toLocaleString('en-US');
  const sum = values => values.reduce((a,b)=>a+b,0);
  const heading = make('h2','Execution timeline');
  const controls = make('div'), panel = make('div');
  host.classList.add('activity');
  host.append(heading,controls,panel);
  const presets=groups?samplePresets(groups,nativeTasks):new Map();
  const overview=Array.isArray(groups);
  const picker=make('select');
  picker.setAttribute('aria-label','Timeline view');
  for(const name of ['Overview','Metrics','Execution']){
    picker.append(make('option',name));
  }
  function filter(){
    host.dataset.view=picker.value;
    panel.querySelectorAll('.metric-tip,.metric-cursor').forEach(node=>node.remove());
  }
  if(presets.size || overview){
    controls.append(picker);
    picker.onchange=filter;filter();
  }
  const buttons = [];
  let selectedRange=null, activeWindow=0;
  function activityChart(panel,w,unit) {
    const span = w.end-w.begin;
    const isCPU=unit==='CPU cycles';
    const axis=make('div');
    axis.className='activity-axis';
    let viewBox,start,stop;
    const tracks=[];
    const setView=cycleViewport(panel,w.begin,w.end,unit,(left,right)=>{
      if(start!==undefined)dismiss();
      start=left;stop=right;
      viewBox=[600*(left-w.begin)/span,0,600*(right-left)/span,22].join(' ');
      for (const svg of tracks) svg.setAttribute('viewBox',viewBox);
      axis.replaceChildren(...[0,.25,.5,.75,1].map(v=>make('span',fmt(Math.round(left+(right-left)*v)))));
    });
    const toolbar=panel.lastElementChild;
    if(groups){
      toolbar.prepend(make('strong',isCPU?'CPU':'CUTE Instruction Trace'));
      if(isCPU && (presets.size || overview))toolbar.firstChild.after(controls);
    }
    axis.dataset.clock=unit;panel.append(axis);
    function chart(items,color,intervals) {
      const ns='http://www.w3.org/2000/svg';
      const svg=document.createElementNS(ns,'svg');
      tracks.push(svg);
      svg.setAttribute('viewBox',viewBox);
      svg.setAttribute('preserveAspectRatio','none');
      svg.setAttribute('aria-hidden','true');
      function rect(x,width,height,title,fill=color) {
        const bar=document.createElementNS(ns,'rect');
        for (const [k,val] of Object.entries({x,y:22-height,width,height,fill})) bar.setAttribute(k,val);
        const tip=document.createElementNS(ns,'title');tip.textContent=title;bar.append(tip);svg.append(bar);
      }
      if (intervals === 'samples') {
        const max=items.reduce((peak,item)=>Math.max(peak,item.count),1);
        for (const item of items) {
          const x=600*(Math.max(w.begin,item.begin)-w.begin)/span;
          const end=Math.min(w.end,item.end);
          if(end<=w.begin || item.begin>=w.end)continue;
          const width=600*(end-Math.max(w.begin,item.begin))/span;
          const rate=item.rate;
          const tooltip=item.unit==='%'?fmt(item.count)+' cycles, '+rate.toFixed(1)+'%':
            fmt(item.count)+' '+item.unit.split('/')[0]+', '+rate.toLocaleString('en-US',{maximumFractionDigits:3})+' '+item.unit;
          rect(x,width,item.count?Math.max(1,21*item.count/max):0,tooltip+' ('+item.begin+'–'+item.end+')');
        }
      } else if (intervals) {
        for (const t of items) {
          const x=Math.max(w.begin,t.begin),end=Math.min(w.end,t.end);
          if(end>x)rect(600*(x-w.begin)/span,600*(end-x)/span,14,t.name+' ('+t.begin+'–'+t.end+')',t.color);
        }
      } else {
        const max=Math.max(1,...items);
        items.forEach((v,i)=>{if(v)rect(i*600/items.length,600/items.length,Math.max(1,21*v/max),fmt(v));});
      }
      return svg;
    }
    // Overlay only series from one sampling grid with identical units.
    const tip=make('div'), cursor=make('div');
    tip.className='metric-tip';cursor.className='metric-cursor';
    let pinned=false;
    function dismiss(){
      pinned=false;tip.classList.remove('pinned');tip.remove();cursor.remove();
    }
    function metric(parent,title,g,series,expanded=false){
      const percent=series[0].unit==='%';
      const values=series.map(m=>m.counts.map((n,i)=>sampleRate(g,m,i)));
      const peak=percent?100:Math.max(Number.EPSILON,...values.map(v=>v.reduce((a,b)=>Math.max(a,b),0)));
      const colors=series.map(sampleColor);
      const graph=chart([],null,true);
      // Draw tallest first in each interval so smaller signals stay visible.
      const paths=series.map(()=>'');
      for(let i=0;i<g.begin.length;i++){
        const a=Math.max(g.begin[i],w.begin),b=Math.min(g.end[i],w.end);
        if(b<=a)continue;
        const x=600*(a-w.begin)/span,end=600*(b-w.begin)/span;
        const order=series.map((_,j)=>j).sort((j,k)=>values[k][i]-values[j][i]);
        order.forEach((j,k)=>{
          const v=values[j][i],next=values[order[k+1]]?.[i]||0;
          if(v>next)paths[j]+='M'+x+' '+(22-21*next/peak)+'V'+(22-21*v/peak)+'H'+end+'V'+(22-21*next/peak)+'Z';
        });
      }
      paths.forEach((d,i)=>{
        const path=document.createElementNS(graph.namespaceURI,'path');
        path.setAttribute('d',d);path.setAttribute('fill',colors[i]);graph.append(path);
      });
      const rateUnit=percent?'%':series[0].unit==='instructions/cycle'?' inst/cyc':' /cyc';
      const zero=values.every(v=>v.every(n=>!n));
      const scale=zero?'0'+rateUnit:fmt(peak)+rateUnit;
      if(zero)graph.style.boxShadow='inset 0 -1px '+colors[0];
      row(parent,title,scale,graph,series.length>1?child=>{
        series.forEach(m=>metric(child,sampleLabel(m),g,[m]));
      }:null,expanded);
      const line=graph.parentElement;
      line.classList.add('metric-line');
      line.parentElement.classList.add('metric-group');
      if(series.length===1)line.firstChild.style.setProperty('--signal',colors[0]);
      line.firstChild.title=series.map(sampleSignal).join('\n');
      if(!zero)line.lastChild.append(make('small','0'));
      graph.onpointermove=e=>{
        if(pinned && tip.isConnected)return;
        if(pinned)dismiss();
        const rect=graph.getBoundingClientRect();
        const f=Math.min(.999999,Math.max(0,(e.clientX-rect.left)/rect.width));
        const cycle=Math.floor(start+f*(stop-start));
        const i=g.end.findIndex(end=>end>cycle);
        if(i<0 || g.begin[i]>cycle){dismiss();return;}
        const box=panel.getBoundingClientRect();
        cursor.style.left=(e.clientX-box.left)+'px';
        cursor.style.top=(axis.getBoundingClientRect().top-box.top)+'px';
        cursor.style.height=(panel.querySelector('.native-cute')?.offsetTop??panel.offsetHeight)-parseFloat(cursor.style.top)+'px';
        const header=make('strong',title), close=make('button','×');
        close.title='Unpin';close.onclick=dismiss;
        header.append(close);
        tip.replaceChildren(header,make('div',fmt(g.begin[i])+' – '+fmt(g.end[i])+' '+unit));
        const table=make('table');
        for(const [j,m] of series.entries()){
          const tr=table.insertRow(), label=tr.insertCell();
          label.textContent=sampleLabel(m);label.style.borderLeft='5px solid '+colors[j];
          tr.insertCell().textContent=fmt(m.counts[i]);
          tr.insertCell().textContent=fmt(values[j][i])+rateUnit;
        }
        const head=table.createTHead().insertRow();
        for(const t of ['Metric','Count',percent?'Activity':'Rate'])head.append(make('th',t));
        tip.append(table);panel.append(cursor,tip);
        tip.style.left=Math.max(0,Math.min(box.width-tip.offsetWidth,e.clientX-box.left+
          (e.clientX+tip.offsetWidth+18>box.right?-tip.offsetWidth-12:12)))+'px';
        tip.style.top=Math.max(0,e.clientY-box.top+(e.clientY+tip.offsetHeight+20>innerHeight?-tip.offsetHeight-8:8))+'px';
      };
      graph.setAttribute('aria-label',title+'; click to pin values');
      graph.removeAttribute('aria-hidden');
      graph.onpointerleave=()=>{if(!pinned)dismiss();};
      graph.onclick=e=>{
        e.preventDefault();
        if(pinned){dismiss();return;}
        graph.onpointermove(e);
        pinned=true;tip.classList.add('pinned');
      };
    }
    chart.metrics=()=>{
      const visible=key=>(presets.get(key)||[]).filter(g=>g.clock===unit &&
        g.begin.some((a,i)=>a<w.end && g.end[i]>w.begin));
      const pipeline=visible('Pipeline'), compute=visible('Compute');
      const memory=visible('Memory'), cache=visible('Cache');
      function heading(text){
        const h=make('div',text);h.className='track-section';panel.append(h);
      }
      if(!isCPU){
        for(const g of compute){
          metric(panel,'CUTE Compute Activity',g,g.series);
          panel.lastElementChild.classList.add('metrics-only');
        }
        return false;
      }
      // The layout follows the platform; samples supply values, including zero.
      function show(label,sources,match){
        let found=false;
        for(const g of sources){
          const series=g.series.filter(match);
          if(!series.length)continue;
          metric(panel,label,g,series);
          found=true;
        }
        if(!found && overview)missingRow(panel,label,true);
      }
      if(overview || pipeline.length)heading('CPU Pipeline');
      show('Instruction Throughput',pipeline,m=>sampleLabel(m)==='IPC');
      show('Frontend Stalls',pipeline,m=>m.name==='frontend_stall_cycle');
      show('Backend Stalls',pipeline,m=>m.name==='backend_stall_cycle');
      if(overview || compute.length)heading('Vector Unit (RVV)');
      show('Vector Instructions',compute,m=>m.name==='RVV retired instructions');
      if(overview){
        heading('Matrix Unit (AMU)');
        const sources=groups.filter(g=>g.clock===unit && g.begin.some((a,i)=>a<w.end && g.end[i]>w.begin));
        for(const name of ['amu_active_cycle','amu_mte_active','amu_aml_active','amu_bml_active','amu_cml_load_active','amu_cml_store_active']){
          show(sampleLabel({name}),sources,m=>m.name===name);
        }
      }
      if(overview || memory.length || cache.length)heading('Memory Subsystem');
      show('Load / Store Requests',memory,m=>/^(load_req|sbuffer_req_fire)/.test(m.name));
      show('Matrix Read / Write Requests',memory,m=>m.name.startsWith('amu_mem_'));
      show('L1 Data Cache',cache.filter(g=>g.event_group==='MemBlock'),()=>true);
      show('L2 Cache',cache.filter(g=>g.event_group==='L2 Cache'),()=>true);
      return overview || pipeline.length || compute.length;
    };
    chart.focus=(lo,hi)=>setView(lo,hi-lo);
    return chart;
  }
  function row(parent,name,value,graph,expand,open=false) {
    const box=make(expand?'details':'div');
    const line=expand?make('summary'):make('div');
    line.className='activity-line';
    const label=make('span',name);label.className='activity-name';
    line.append(label,graph||make('span'),make('span',value));
    box.classList.add('activity-row');
    box.append(line);parent.append(box);
    if(expand){
      const child=make('div');child.className='activity-children';box.append(child);
      let loaded=false;
      const load=()=>{if(box.open&&!loaded){expand(child);loaded=true;}};
      box.ontoggle=load;box.open=open;load();
    }
  }
  function missingRow(parent,name,isMetric){
    const blank=make('span');blank.className='empty-track';
    row(parent,name,'—',blank);
    const line=blank.parentElement;
    line.title=isMetric?'Counter not recorded':'No recorded task intervals';
    if(isMetric){
      line.classList.add('metric-line');
      line.parentElement.classList.add('metric-group');
    }
  }
  function stageRows(child,records,chart) {
    for(const stage of ['Load','Compute','Store']){
      const tasks=records.filter(t=>t.kind===stage);
      if(!tasks.length){
        if(overview)missingRow(child,stage,false);
        continue;
      }
      row(child,stage,tasks.length+' tasks',chart(tasks,{Load:'#74a9c7',Compute:'#71bda1',Store:'#e99754'}[stage],true),body=>{
        for(const t of tasks){
          const label=t.name+' ('+fmt(t.begin)+'–'+fmt(t.end)+')';
          if(onTask){
            const link=make('button',label);
            link.onclick=()=>onTask(t);body.append(link);
          }else if(t.phases?.length){
            const phases=make('details');
            phases.append(make('summary',label));
            for(const [site,stamp] of t.phases)phases.append(make('p',site+' at cycle '+fmt(stamp)));
            body.append(phases);
          }else body.append(make('p',label));
        }
      });
    }
  }
  function gapRow(host,tasks,w,chart,unit){
    // The latest finish tracks the union of all CUTE lanes, including nested tasks.
    const ordered=tasks.filter(t=>t.end>t.begin && t.begin<w.end && t.end>w.begin)
      .sort((a,b)=>a.begin-b.begin || a.end-b.end);
    let previous, next, last, width=0;
    for(const task of ordered){
      if(last && task.begin-last.end>width){
        previous=last;next=task;width=task.begin-last.end;
      }
      if(!last || task.end>last.end)last=task;
    }
    if(!width)return;
    const gap={name:'Longest CUTE task gap',begin:previous.end,end:next.begin,color:'#ef9656'};
    const band=chart([previous,gap,next],'#75818b',true);
    row(host,gap.name,fmt(width)+' '+unit,band);
    host.lastElementChild.classList.add('execution-only');
    const caption=make('div');caption.className='task-gap-caption execution-only';
    caption.append(make('span',previous.name+' finished at '+fmt(gap.begin)+' → '+next.name+' issued at '+fmt(gap.end)));
    const zoom=make('button','Zoom to gap');
    zoom.onclick=()=>chart.focus(Math.max(w.begin,gap.begin-width),Math.min(w.end,gap.end+width));
    caption.append(zoom);host.append(caption);
  }
  function sampleRows(parent,w,chart,clock){
    for(const [key,{g,m,color}] of sampleTracks){
      if(g.clock!==clock)continue;
      const items=[];
      for(let i=0;i<g.begin.length;i++){
        if(g.end[i]<=w.begin || g.begin[i]>=w.end)continue;
        items.push({begin:g.begin[i],end:g.end[i],count:m.counts[i],unit:m.unit,rate:sampleRate(g,m,i)});
      }
      if(!items.length)continue;
      const total=items.reduce((n,item)=>n+item.count,0);
      row(parent,sampleLabel(m),fmt(total)+' '+sampleTotalUnit(m),chart(items,color,'samples'));
      const line=parent.lastElementChild.firstElementChild;
      line.classList.add('sample-track');
      line.querySelector('.activity-name').title=sampleSignal(m);
      line.lastElementChild.title='Total for '+fmt(items[0].begin)+'–'+fmt(items.at(-1).end)+' '+clock;
      const remove=make('button','×');
      remove.title='Remove from Timeline';
      remove.setAttribute('aria-label','Remove '+sampleLabel(m)+' from Timeline');
      remove.onclick=()=>{
        sampleTracks.delete(key);updateTrackButtons();line.parentElement.remove();
      };
      line.lastElementChild.prepend(remove);
    }
  }
  function nativeChart(){
    const native=make('section');native.className='native-cute';
    if(!groups)native.append(make('h3','CUTE task intervals'));
    panel.append(native);
    if(!nativeTasks.length){
      native.classList.add('empty-trace');
      const header=make('div','CUTE Instruction Trace');header.className='track-section';
      native.append(header);
      stageRows(native,[],null);
      return;
    }
    const begin=nativeTasks.reduce((v,t)=>Math.min(v,t.begin),Infinity);
    const end=nativeTasks.reduce((v,t)=>Math.max(v,t.end),begin+1);
    const chart=activityChart(native,{begin,end},'CUTE cycles');
    chart.metrics();
    stageRows(native,nativeTasks,chart);
    gapRow(native,nativeTasks,{begin,end},chart,'CUTE cycles');
    sampleRows(native,{begin,end},chart,'CUTE cycles');
  }
  function draw(index) {
    activeWindow=index;
    const w = windows[index];
    panel.replaceChildren();
    buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)));
    const chart=activityChart(panel,w,'CPU cycles');
    const sampled=chart.metrics();
    if(selectedRange && selectedRange.begin_commit<w.end && selectedRange.end_commit>w.begin){
      const span={name:selectedRange.name||selectedRange.kind,begin:selectedRange.begin_commit,end:selectedRange.end_commit};
      chart.focus(Math.max(w.begin,span.begin),Math.min(w.end,span.end));
      row(panel,'Selected interval',fmt(span.begin)+'–'+fmt(selectedRange.returnCycle??span.end),chart([span],'#ef9656',true));
    }
    function pcTable(parent,pcs) {
      const table=make('table'),head=table.createTHead().insertRow();
      for(const title of ['PC','Instruction','Retired'])head.append(make('th',title));
      const body=table.createTBody();
      for(const [pc,asm,count] of pcs){
        const r=body.insertRow(),cell=r.insertCell();
        if(onPC){const b=make('button',pc);b.onclick=()=>onPC(pc);cell.append(b);}
        else cell.textContent=pc;
        r.insertCell().textContent=asm;r.insertCell().textContent=fmt(count);
      }
      parent.append(table);
    }
    const trace=make('div');
    if(sampled && index===0)trace.className='execution-only';
    panel.append(trace);
    row(trace,'CPU functions',fmt(sum(w.cpu))+' retired',chart(w.cpu,'#aebdca'),child=>{
      child.append(make('p','Cycles per function are charged to the next retired PC.'));
      for(const f of w.functions)row(child,f.name,fmt(f.cycles)+' cycles',chart(f.bins,'#aebdca'),body=>pcTable(body,f.pcs));
      if(w.trailing)child.append(make('p','After the last retirement: '+fmt(w.trailing)+' cycles'));
    },index>0);
    if (sum(w.rvv)>0) row(trace,'RVV instructions',fmt(sum(w.rvv))+' retired',chart(w.rvv,'#b5a0d6'),child=>{
      child.append(make('p','Vector instructions included in CPU retirement counts.'));
      for(const f of w.functions){
        const pcs=f.pcs.filter(p=>p[1].startsWith('v'));
        if(pcs.length){child.append(make('h4',f.name));pcTable(child,pcs);}
      }
    });
    if (capture.cute_aligned && w.tasks.length) {
      const heading=make('div','CUTE Instruction Trace');heading.className='track-section';
      panel.append(heading);
      stageRows(panel,w.tasks,chart);
      gapRow(panel,w.tasks,w,chart,'CPU cycles');
    }
    const channels=Object.entries(w.memory);
    const memory=w.cpu.map((_,i)=>channels.reduce((n,[,values])=>n+values[i],0));
    if (channels.length) row(panel,'Memory interfaces',fmt(sum(memory))+' events',
      chart(memory,'#d7ab6e'),child=>{
        for(const [name,values] of channels)row(child,name,fmt(sum(values))+' events',chart(values,'#d7ab6e'));
      });
    sampleRows(panel,w,chart,'CPU cycles');
    if((!capture.cute_aligned && nativeTasks.length) || (overview && !nativeTasks.length && !w.tasks?.length))nativeChart();
  }
  if(windows.length>1)windows.forEach((w,i)=>{
    const b=make('button',i===0?'Full selection':w.label+' ('+fmt(w.end-w.begin)+' cycles)');
    buttons.push(b);b.onclick=()=>draw(i);controls.append(b);
  });
  if(windows.length)draw(location.hash==='#gap'&&windows.length>1?1:0);
  else nativeChart();
  return range=>{
    selectedRange=range;
    if(windows.length)draw(range?0:activeWindow);
    else {panel.replaceChildren();nativeChart();}
  };
}
