const by=id=>document.getElementById(id);
const report=JSON.parse(by('data').textContent), system=report.system;
by('title').textContent=report.label;
by('version').textContent=report.version||'';
document.title=report.label+' — XSAI Profiler System';
const tabs={timeline:'Timeline',statistics:'Statistics',tree:'Call Tree',events:'Events',session:'Session'};
const operatorFile=document.querySelector('header .peer').getAttribute('href');
const isCall=e=>e.source==='instruction_navigation.calls';
const eventKey=e=>(isCall(e)?'call':'range')+'='+e.index;
const targets=new Map();
let selected=null;
function visit(key){
  if(!Object.hasOwn(tabs,key))key='timeline';
  for(const name of Object.keys(tabs)){
    by(name).classList.toggle('active',name===key);
    by('tab-'+name).setAttribute('aria-selected',String(name===key));
  }
  const query=selected?'?'+eventKey(selected):'';
  history.replaceState(null,'','#'+key+query);
}
for(const [key,label] of Object.entries(tabs)){
  const button=el('button',label);
  button.id='tab-'+key;
  button.setAttribute('role','tab');
  button.setAttribute('aria-controls',key);
  by(key).setAttribute('aria-labelledby',button.id);
  button.onclick=()=>visit(key);
  by('nav').append(button);
}
by('nav').onkeydown=e=>{
  const buttons=Array.from(by('nav').querySelectorAll('button'));
  const i=buttons.indexOf(e.target);
  if(i<0 || !['Home','End','ArrowRight','ArrowLeft'].includes(e.key))return;
  const next=e.key==='Home'?0:e.key==='End'?buttons.length-1:(i+(e.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;
  e.preventDefault();buttons[next].focus();buttons[next].click();
};
function links(e,origin='timeline'){
  const actions=el('span',undefined,'links');
  function link(page,label){
    const a=el('a',label);
    a.href=operatorFile+'#'+page+'?'+eventKey(e)+(origin==='timeline'?'':'&from='+origin);
    a.title='Open '+e.name+' in Operator '+label;
    a.onclick=()=>{selected=e;visit(origin);};
    actions.append(a);
  }
  if(isCall(e))link('context','Context');
  if(e.end_exclusive!=null && e.clock_domain==='CPU cycles')link('timeline','Timeline');
  return actions;
}
function section(id,title){
  const host=el('section',undefined,'lane');
  host.append(el('h2',title));
  by(id).append(host);
  return host;
}
function pick(button,e,action){
  button.type='button';
  button.onclick=()=>{selected=e;visit('timeline');action(e);};
}
function renderLane(lane,index){
  const title=['Lane '+(index+1),lane.clock_domain,lane.hart==null?'':'Hart '+lane.hart,
    lane.thread==null?'':'Thread '+lane.thread].filter(Boolean).join(', ');
  const rows=lane.events.map(i=>system.events[i]);
  const calls=rows.filter(isCall);
  const host=section('timeline',title);
  const metrics=el('dl',undefined,'stats');
  for(const [name,value] of [['Calls',lane.count],['Incomplete',lane.incomplete],['First entry',lane.begin],
    ['End (exclusive)',lane.end_exclusive],['Call span',lane.span],['Union',lane.union]]){
    const field=el('div');field.append(el('dt',name),el('dd',shown(value)));metrics.append(field);
  }
  host.append(metrics);
  const first=rows.reduce((a,e)=>Math.min(a,e.begin),Infinity);
  const last=rows.reduce((a,e)=>Math.max(a,e.end_exclusive??e.begin),first);
  const bars=new Map(), records=new Map(), entries=new Map(), selection=el('div',undefined,'selection');
  let fit, left, right;
  function select(e){
    for(const [item,b] of bars)b.setAttribute('aria-pressed',String(item===e));
    for(const [item,tr] of records)tr.setAttribute('aria-current',String(item===e));
    for(const [item,nodes] of entries)for(const node of nodes)node.setAttribute('aria-current',String(item===e));
    selection.replaceChildren(el('strong',e.name),el('span','['+e.begin+', '+shown(e.end_exclusive)+')'),
      el('span',e.duration==null?'Incomplete':e.duration+' cycles'),links(e));
    if(fit && (e.begin<left || (e.end_exclusive??e.begin)>right))fit(first,last-first);
  }
  function track(label,cls){
    const line=el('div',undefined,'track'),rail=el('div',undefined,cls);
    line.append(el('span',label),rail);host.append(line);
    return rail;
  }
  if(last>first){
    const controls=el('div',undefined,'controls');host.append(controls);
    const axis=track('Cycle','axis'), rails=new Map(), colors=new Map();
    const palette=['#83b6da','#79c1ad','#e6ae72','#bfa4dd','#e39199'];
    for(const e of rows){
      if(e.duration==null || e.duration===0)continue;
      const label=isCall(e)?'Depth '+e.depth:e.kind;
      if(!rails.has(label))rails.set(label,track(label,'rail'));
      if(!colors.has(e.name))colors.set(e.name,palette[colors.size%palette.length]);
      const bar=el('button',e.name+' ('+e.duration+')','interval');
      bar.title=e.name+' ['+e.begin+', '+e.end_exclusive+')';
      bar.setAttribute('aria-label',bar.title);
      bar.style.setProperty('--color',colors.get(e.name));
      pick(bar,e,select);rails.get(label).append(bar);bars.set(e,bar);
    }
    fit=cycleViewport(controls,first,last,lane.clock_domain,(lo,hi)=>{
      left=lo;right=hi;axis.replaceChildren();
      const ticks=Math.min(4,hi-lo);
      for(let i=0;i<=ticks;i++)axis.append(el('span',shown(lo+Math.round((hi-lo)*i/ticks))));
      for(const [e,bar] of bars){
        const start=Math.max(e.begin,lo),end=Math.min(e.end_exclusive,hi);
        bar.hidden=end<=start;
        bar.style.left=100*(start-lo)/(hi-lo)+'%';
        bar.style.width=100*Math.max(0,end-start)/(hi-lo)+'%';
      }
    });
  }
  host.append(selection);
  const table=grid(host,['Call or range','Start','End (exclusive)','Duration','Operator'],
    rows.map(e=>[e.name,e.begin,e.end_exclusive,e.duration,'']));
  const events=section('events',title);
  const log=grid(events,['Name','Kind','Start','End (exclusive)','Duration','Event ID','Parent ID','Operator'],
    rows.map(e=>[e.name,e.kind,e.begin,e.end_exclusive,e.duration,e.event_id,e.parent_id,'']));
  rows.forEach((e,i)=>{
    const tr=table.tBodies[0].rows[i],item=log.tBodies[0].rows[i];
    const button=el('button',e.name,'symbol');pick(button,e,select);
    tr.cells[0].style.paddingLeft=10+16*(e.depth||0)+'px';
    tr.cells[0].replaceChildren(button);tr.cells[4].append(links(e));
    item.cells[7].append(links(e,'events'));item.dataset.filter=(e.name+' '+e.kind).toLowerCase();
    records.set(e,tr);
    entries.set(e,[item]);
    targets.set(eventKey(e),{event:e,select,rows:{timeline:tr,events:item}});
  });

  const stats=section('statistics',title);
  stats.append(el('p','Durations include nested calls. The union counts each covered cycle once and excludes incomplete calls.','report-note'));
  grid(stats,['Function','Calls','Incomplete','Minimum','Maximum','Union'],
    lane.functions.map(f=>[f.name,f.count,f.incomplete,f.minimum,f.maximum,f.union]));
  const tree=section('tree',title),parents=new Map();
  if(!calls.length)tree.append(el('p','No guest calls recorded.','report-note'));
  for(const e of calls){
    const node=el('details'),summary=el('summary',e.name);
    summary.append(el('span',shown(e.duration)+' cycles','tree-duration'));
    node.open=true;
    const detail=el('div',undefined,'tree-row'),go=el('button','Locate','symbol');
    pick(go,e,select);
    detail.append(go,el('span','['+e.begin+', '+shown(e.end_exclusive)+')'),links(e,'tree'));
    node.append(summary,detail);
    (parents.get(e.parent_id)||tree).append(node);
    parents.set(e.event_id,node);
    entries.get(e).push(summary);
    targets.get(eventKey(e)).rows.tree=summary;
  }
  select(rows[0]);
  const session=section('session',title),identity=el('dl');
  for(const [key,value] of [['Capture',lane.capture_id],['Run',lane.run_id],['Clock',lane.clock_domain],
    ['Hart',lane.hart],['Thread',lane.thread]])identity.append(el('dt',key),el('dd',shown(value)));
  session.append(identity);
}
system.lanes.forEach(renderLane);
if(!system.lanes.length){
  for(const key of Object.keys(tabs))by(key).append(el('p','No guest calls or ranges recorded. Collect a complete program trace to inspect calls.','report-note'));
}
if(system.sampling.length)grid(section('session','Recorded samples'),
  ['Source','Clock','Hart','Period','Windows','Start','End (exclusive)'],
  system.sampling.map(g=>[g.source,g.clock_domain,g.hart,g.period,g.windows,g.begin,g.end_exclusive]));
for(const cell of document.querySelectorAll('td,dd'))if(cell.textContent==='—')cell.title='Not recorded or incomplete';
by('filter').oninput=()=>{
  let count=0;
  for(const row of by('events').querySelectorAll('[data-filter]')){
    row.hidden=!row.dataset.filter.includes(by('filter').value.trim().toLowerCase());
    if(!row.hidden)count++;
  }
  by('matches').textContent=count+' events';
};
by('filter').oninput();

function navigate(){
  const [page,query]=location.hash.slice(1).split('?');
  const target=targets.get(query);
  selected=target?.event;
  visit(page);
  if(target && Object.hasOwn(tabs,page)){
    target.select(target.event);
    target.rows[page]?.scrollIntoView({block:'nearest'});
  }
}
navigate();
window.addEventListener('hashchange',navigate);
