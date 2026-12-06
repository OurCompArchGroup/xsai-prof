// Navigate an integer cycle range without changing its clock or recorded data.
function cycleViewport(parent, first, last, unit, render) {
  const toolbar=document.createElement('div');
  toolbar.className='cycle-viewport';
  const span=Math.max(1,last-first);
  let left=first, width=span;
  const slider=document.createElement('input');
  slider.type='range';
  slider.min=0;slider.max=100;slider.step=1;
  slider.disabled=span===1;
  slider.setAttribute('aria-label',unit+' zoom');
  slider.oninput=()=>{
    const position=slider.value;
    resize(Math.round(span**(1-Number(position)/100)));
    slider.value=position;
  };
  function button(label,action) {
    const b=document.createElement('button');
    b.textContent=label;
    b.onclick=action;
    toolbar.append(b);
    return b;
  }
  function set(start,size) {
    width=Math.max(1,Math.min(last-first,size));
    left=Math.max(first,Math.min(last-width,Math.round(start)));
    slider.value=span>1 ? Math.round(100*(1-Math.log(width)/Math.log(span))) : 0;
    slider.setAttribute('aria-valuetext',width.toLocaleString('en-US')+' '+unit+' in view');
    earlier.disabled=left===first;
    later.disabled=left+width===last;
    zoomIn.disabled=width<=1;
    zoomOut.disabled=reset.disabled=width===last-first;
    readout.textContent=left.toLocaleString('en-US')+'–'+(left+width).toLocaleString('en-US')+' '+unit;
    render(left,left+width);
  }
  function resize(size) {
    size=Math.min(last-first,size);
    set(left+(width-size)/2,size);
  }
  const zoomOut=button('Zoom out',()=>resize(width*2));
  toolbar.append(slider);
  const zoomIn=button('Zoom in',()=>resize(Math.ceil(width/2)));
  const earlier=button('Pan left',()=>set(left-Math.ceil(width/2),width));
  const later=button('Pan right',()=>set(left+Math.ceil(width/2),width));
  const reset=button('Fit range',()=>set(first,last-first));
  const readout=document.createElement('output');
  toolbar.append(readout);
  parent.append(toolbar);
  set(first,last-first);
  return set;
}

/* Component rows share one CPU-cycle axis. Density is scaled within each row. */
function renderActivity(host, capture, onPC, onTask, nativeTasks=[]) {
  const windows=capture?.windows||[];
  if (!windows.length && !nativeTasks.length) return;
  const make = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const fmt = value => value.toLocaleString('en-US');
  const sum = values => values.reduce((a,b)=>a+b,0);
  const heading = make('h2','Component activity');
  const controls = make('div'), panel = make('div');
  host.classList.add('activity');
  host.append(heading,controls,panel);
  const buttons = [];
  let selectedRange=null, activeWindow=0;
  function activityChart(panel,w,unit) {
    const span = w.end-w.begin;
    const axis=make('div');
    axis.className='activity-axis';
    let viewBox;
    const tracks=[];
    const setView=cycleViewport(panel,w.begin,w.end,unit,(left,right)=>{
      viewBox=[600*(left-w.begin)/span,0,600*(right-left)/span,22].join(' ');
      for (const svg of tracks) svg.setAttribute('viewBox',viewBox);
      axis.replaceChildren(...[0,.25,.5,.75,1].map(v=>make('span',fmt(Math.round(left+(right-left)*v)))));
    });
    panel.append(axis);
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
      if (intervals) {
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
    chart.focus=(lo,hi)=>setView(lo,hi-lo);
    return chart;
  }
  function row(parent,name,value,graph,expand,open=false) {
    const box=make(expand?'details':'div');
    const line=expand?make('summary'):make('div');
    line.className='activity-line';
    const label=make('span',name);label.className='activity-name';
    line.append(label,graph||make('span'),make('span',value));
    box.append(line);parent.append(box);
    if(expand){
      const child=make('div');child.className='activity-children';box.append(child);
      let loaded=false;
      const load=()=>{if(box.open&&!loaded){expand(child);loaded=true;}};
      box.ontoggle=load;box.open=open;load();
    }
  }
  function stageRows(child,records,chart) {
    for(const stage of ['Load','Compute','Store']){
      const tasks=records.filter(t=>t.kind===stage);
      if (!tasks.length) continue;
      row(child,stage,tasks.length+' tasks',chart(tasks,'#79cda9',true),body=>{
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
    const band=chart([previous,gap,next],'#79cda9',true);
    row(host,gap.name,fmt(width)+' '+unit,band);
    const caption=make('div');caption.className='task-gap-caption';
    caption.append(make('span',previous.name+' finished at '+fmt(gap.begin)+' → '+next.name+' issued at '+fmt(gap.end)));
    const zoom=make('button','Zoom to gap');
    zoom.onclick=()=>chart.focus(Math.max(w.begin,gap.begin-width),Math.min(w.end,gap.end+width));
    caption.append(zoom);host.append(caption);
  }
  function nativeChart(){
    const native=make('section');native.className='native-cute';
    native.append(make('h3','CUTE task intervals'),make('p','Full CUTE capture on the CUTE clock.'));
    panel.append(native);
    const begin=nativeTasks.reduce((v,t)=>Math.min(v,t.begin),Infinity);
    const end=nativeTasks.reduce((v,t)=>Math.max(v,t.end),begin+1);
    const chart=activityChart(native,{begin,end},'CUTE cycles');
    gapRow(native,nativeTasks,{begin,end},chart,'CUTE cycles');
    stageRows(native,nativeTasks,chart);
  }
  function draw(index) {
    activeWindow=index;
    const w = windows[index];
    panel.replaceChildren();
    buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)));
    const chart=activityChart(panel,w,'CPU cycles');
    panel.append(make('p','Bar height shows the count per time bin, scaled within each row.'+
      (w.tasks?.length || nativeTasks.length?' CUTE task widths show elapsed cycles.':'')));
    if(selectedRange && selectedRange.begin_commit<w.end && selectedRange.end_commit>w.begin){
      const span={name:selectedRange.name||selectedRange.kind,begin:selectedRange.begin_commit,end:selectedRange.end_commit};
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
    row(panel,'CPU functions',fmt(sum(w.cpu))+' retired',chart(w.cpu,'#aebdca'),child=>{
      child.append(make('p','Cycles per function are charged to the next retired PC.'));
      for(const f of w.functions)row(child,f.name,fmt(f.cycles)+' cycles',chart(f.bins,'#aebdca'),body=>pcTable(body,f.pcs));
      if(w.trailing)child.append(make('p','After the last retirement: '+fmt(w.trailing)+' cycles'));
    },index>0);
    if (sum(w.rvv)>0) row(panel,'RVV instructions',fmt(sum(w.rvv))+' retired',chart(w.rvv,'#80bddb'),child=>{
      child.append(make('p','Vector instructions included in CPU retirement counts.'));
      for(const f of w.functions){
        const pcs=f.pcs.filter(p=>p[1].startsWith('v'));
        if(pcs.length){child.append(make('h4',f.name));pcTable(child,pcs);}
      }
    });
    if (capture.cute_aligned && w.tasks.length) {
      gapRow(panel,w.tasks,w,chart,'CPU cycles');
      row(panel,'CUTE',w.tasks.length+' tasks',chart(w.tasks,'#79cda9',true),
        child=>stageRows(child,w.tasks,chart));
    }
    const channels=Object.entries(w.memory);
    const memory=w.cpu.map((_,i)=>channels.reduce((n,[,values])=>n+values[i],0));
    if (channels.length) row(panel,'Memory interfaces',fmt(sum(memory))+' events',
      chart(memory,'#d7ab6e'),child=>{
        for(const [name,values] of channels)row(child,name,fmt(sum(values))+' events',chart(values,'#d7ab6e'));
      });
    if (!capture.cute_aligned && nativeTasks.length) nativeChart();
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
  };
}
