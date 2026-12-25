const source=by('source'), search=el('input'), sourceMetric=el('select');
search.id='source-search';search.placeholder='Function, instruction, PC or source';
search.setAttribute('aria-label','Search source');
sourceMetric.setAttribute('aria-label','Instruction metric');
const pcMetrics={retirement_cycles:'Retirement-gap cycles',instructions:'Retired instructions',
  uops:'Recorded micro-ops',avg_fetch_to_commit_cycles:'Mean fetch-to-commit cycles',
  p95_fetch_to_commit_cycles:'P95 fetch-to-commit cycles'};
for(const [key,label] of Object.entries(pcMetrics)){
  const option=el('option',label);option.value=key;sourceMetric.append(option);
}
const toolbar=el('div',undefined,'toolbar'),sourceCount=el('span',undefined,'report-note');
const pcs=d.source_pcs||[], files=d.source_files||{};
const sourceView=el('select'), filePicker=el('select'), addressMode=el('select');
function options(select,label,items){
  select.setAttribute('aria-label',label);
  for(const [value,name] of items){const o=el('option',name);o.value=value;select.append(o);}
}
const addressIndex=new Map(pcs.filter(p=>/^0x[0-9a-f]+$/i.test(p.pc)).map(p=>[BigInt(p.pc),p]));
const callTargets=new Map();
for(const call of calls){
  if(!callTargets.has(call.call_pc))callTargets.set(call.call_pc,new Set());
  callTargets.get(call.call_pc).add(call.entry_pc);
}
const archiveNames=[...new Set(pcs.map(p=>p.archived_source?.file).filter(Boolean))].sort();
options(sourceView,'Code view',archiveNames.length?
  [['both','Source and assembly'],['source','Source'],['assembly','Assembly']]:[['assembly','Assembly']]);
options(filePicker,'Source file',[['','All files'],...archiveNames.map(f=>[f,f])]);
options(addressMode,'Instruction address',[['absolute','Absolute PC'],['relative','Function offset']]);
const metricDescriptions={
  retirement_cycles:'CPU cycles since the previous retirement, charged to the next retired instruction.',
  instructions:'Architectural instructions retired at this PC in the trace window.',
  uops:'Micro-ops recorded at this PC in the trace window.',
  avg_fetch_to_commit_cycles:'Arithmetic mean of measured fetch-to-commit latencies at this PC.',
  p95_fetch_to_commit_cycles:'95th percentile of measured fetch-to-commit latencies at this PC.'
};
const sourceOrder=el('select'),previousPC=el('button','Previous'),nextPC=el('button','Next');
options(sourceOrder,'Navigate by',[['metric','Highest metric'],['pc','Instruction address']]);
toolbar.append(sourceView,filePicker,search,sourceMetric,sourceOrder,addressMode,previousPC,nextPC,sourceCount);
filePicker.hidden=!archiveNames.length;
const searchMode=el('select'),metricStyle=el('select'),sourceError=el('span');
options(searchMode,'Search mode',[['text','Text'],['regex','Regular expression'],['value','Metric comparison']]);
options(metricStyle,'Metric display',[['absolute','Absolute value'],['global','Share of captured total'],['function','Share within function']]);
search.after(searchMode,sourceError);sourceMetric.after(metricStyle);sourceError.setAttribute('role','status');
searchMode.onchange=()=>showSource();metricStyle.onchange=()=>showSource(sourceField,true);
source.addEventListener('keydown',event=>{
  if((event.ctrlKey||event.metaKey)&&event.key==='f'){event.preventDefault();search.focus();search.select();}
  if(event.key==='Escape' && event.target===search){search.value='';showSource();}
});
const columns=el('details'),columnList=el('div'), hiddenColumns=new Set();
columns.append(el('summary','Columns'),columnList);toolbar.append(columns);
for(const [index,label] of [[2,'Metric'],[3,'Function'],[4,'Line']]){
  const check=el('input'),item=el('label',label);check.type='checkbox';check.checked=true;
  check.onchange=()=>{if(check.checked)hiddenColumns.delete(index);else hiddenColumns.add(index);showSource(sourceField,true);};
  item.prepend(check);columnList.append(item);
}
const freezePC=el('input'),freezeLabel=el('label','Freeze address');
freezePC.type='checkbox';freezePC.checked=true;freezeLabel.prepend(freezePC);columnList.append(freezeLabel);
freezePC.onchange=()=>source.classList.toggle('freeze-address',freezePC.checked);freezePC.onchange();
const markPC=el('button','Comment on instruction'),markers=el('select');
markers.setAttribute('aria-label','Source markers');toolbar.append(markPC,markers);
markPC.onclick=()=>source.dispatchEvent(new Event('annotatepc'));
markers.onchange=()=>{if(markers.value)jumpPC(markers.value);};
function updateSourceMarkers(notes){
  markers.replaceChildren(el('option','Source markers'));markers.firstChild.value='';
  for(const p of pcs){
    const note=notes[JSON.stringify(['pc',p.pc])];if(!note)continue;
    const option=el('option',p.pc+' '+note.split('\n')[0]);option.value=p.pc;markers.append(option);
  }
  markers.hidden=markers.length===1;
}
const resolveFile=el('input'),resolveLabel=el('label','Resolve source file'),resolveStatus=el('span');
resolveFile.type='file';resolveLabel.append(resolveFile);resolveStatus.setAttribute('role','status');
resolveLabel.hidden=!pcs.some(p=>p.archived_source?.sha256 && !files[p.archived_source.file]);
resolveFile.onchange=async()=>{
  const file=resolveFile.files[0];if(!file)return;
  try{
    const bytes=await file.arrayBuffer();
    const hash=await crypto.subtle.digest('SHA-256',bytes);
    const digest=Array.from(new Uint8Array(hash),v=>v.toString(16).padStart(2,'0')).join('');
    const matches=pcs.map(p=>p.archived_source).filter(a=>a?.sha256===digest);
    if(!matches.length)throw Error('Select the source revision recorded in this capture.');
    const lines=new TextDecoder().decode(bytes).split(/\r?\n/);
    if(lines.at(-1)==='')lines.pop();
    for(const match of matches)files[match.file]=lines;
    filePicker.value=matches[0].file;filePicker.onchange();resolveStatus.textContent='';
    resolveLabel.hidden=!pcs.some(p=>p.archived_source?.sha256 && !files[p.archived_source.file]);
  }catch(error){resolveStatus.textContent=error.message;}finally{resolveFile.value='';}
};
toolbar.append(resolveLabel,resolveStatus);
const workspace=el('div',undefined,'source-workspace'),sourceTable=el('div'),detail=el('article');
detail.id='source-detail';detail.hidden=true;sourceTable.id='assembly-list';
workspace.append(detail,sourceTable);
source.append(el('h2','Source and assembly'),toolbar,workspace);
let sourceField, selectedPC;
let matchingPCs=[],pageOffset=0;
const depend=el('details',undefined,'measure-section'), depBody=el('div');
depend.open=true;
depend.append(el('summary','Instruction register dependencies'),depBody);source.append(depend);
const dataEdges=d.instruction_navigation?.register_edges||[];
function jumpPC(pc){
  filePicker.value='';search.value=pc;tab('source');showSource('pc');
}
function codeView(){
  workspace.dataset.view=sourceView.value;
  sourceTable.hidden=sourceView.value==='source';detail.hidden=!selectedPC||sourceView.value==='assembly';
}
function updateDependencies(p){
  depBody.replaceChildren();
  const relevant=dataEdges.filter(e=>e.producer===p.pc||e.consumer===p.pc);
  depend.hidden=!relevant.length;
  if(!relevant.length)return;
  for(const dir of ['Input','Output']){
    const rows=relevant.filter(e=>(dir==='Input'?e.consumer:e.producer)===p.pc);
    if(!rows.length)continue;
    const table=grid(depBody,[dir+' register',dir==='Input'?'Producer':'Consumer','Occurrences'],
      rows.map(e=>[e.register,dir==='Input'?e.producer:e.consumer,e.count]));
    rows.forEach((e,i)=>{
      const pc=dir==='Input'?e.producer:e.consumer, btn=el('button',pc,'symbol');
      btn.onclick=()=>jumpPC(pc);table.tBodies[0].rows[i].cells[1].replaceChildren(btn);
    });
  }
}
const statSelection=new Set(),stats=el('details',undefined,'measure-section'),statsBody=el('div');
const statsToggle=el('input'),statsLabel=el('label','Select PCs for statistics');
statsToggle.type='checkbox';statsLabel.prepend(statsToggle);toolbar.append(statsLabel);
stats.append(el('summary','Selected PC statistics'),statsBody);source.append(stats);stats.hidden=true;
function updateStatistics(){
  statsBody.replaceChildren();
  const values=pcs.filter(p=>statSelection.has(p.pc)).map(p=>p[sourceMetric.value]).filter(Number.isFinite);
  if(!values.length){statsBody.append(el('p','Select measured PCs in the instruction table.'));return;}
  const sum=values.reduce((a,b)=>a+b,0);
  grid(statsBody,['Metric','Measured PCs','Minimum','Maximum','Mean across PCs'],
    [[pcMetrics[sourceMetric.value],values.length,Math.min(...values),Math.max(...values),sum/values.length]]);
}
statsToggle.onchange=()=>{stats.hidden=!statsToggle.checked;stats.open=statsToggle.checked;showSource(sourceField,true);};
let baselineLines=new Map();
function setSourceBaseline(otherPCs){
  baselineLines=new Map();
  for(const p of otherPCs){
    const a=p.archived_source;if(!a?.sha256 || !Number.isFinite(p.instructions))continue;
    const key=JSON.stringify([a.sha256,a.file,a.line]);baselineLines.set(key,(baselineLines.get(key)||0)+p.instructions);
  }
  if(selectedPC)showSource(sourceField,true);
}
function showInlineSites(p){
  const chains=d.inline_sites||{}, chain=chains[p.pc];
  if(!chain?.length)return;
  const section=el('details',undefined,'measure-section');section.open=true;
  section.append(el('summary','Inline functions'));
  const fileView=el('pre');
  const table=grid(section,['Frame (innermost first)','Location'],chain.map(f=>[f.function,f.file+':'+f.line]));
  chain.forEach((frame,i)=>{
    if(!frame.archived)return;
    const link=el('button',frame.file+':'+frame.line,'symbol');
    link.onclick=()=>{fileView.textContent=frame.file+':'+frame.line+'  '+files[frame.file][frame.line-1];};
    table.tBodies[0].rows[i].cells[1].replaceChildren(link);
  });
  section.append(fileView);
  const sites=pcs.filter(row=>chains[row.pc]?.[0].function===chain[0].function);
  const related=grid(section,['Caller chain','Instruction PC','Retired instructions'],
    sites.map(row=>[chains[row.pc].slice(1).map(f=>f.function+' ('+f.file+':'+f.line+')').join(' ← '),row.pc,row.instructions]));
  sites.forEach((row,i)=>{
    const button=el('button',row.pc,'symbol');button.onclick=()=>jumpPC(row.pc);
    related.tBodies[0].rows[i].cells[1].replaceChildren(button);
  });
  detail.append(section);
}
function sourceDetail(p){
  detail.hidden=false;detail.replaceChildren(el('h3',(p.function||p.name||'Event')+' '+(p.pc||'')));
  const archive=p.archived_source;
  if(archive){
    detail.append(el('p',archive.file||'Archived source','report-note'));
    if(baselineLines.has(JSON.stringify([archive.sha256,archive.file,archive.line])))
      detail.append(el('small','Retired instructions by line / current and baseline trace','report-note'));
    const lines=el('div',undefined,'code-lines');
    const fileLines=files[archive.file];
    const display=fileLines?fileLines.map((text,i)=>({number:i+1,text})):archive.lines||[];
    const byLine=new Map();
    for(const r of pcs)if(r.archived_source?.file===archive.file){
      const n=r.archived_source.line;
      if(!byLine.has(n))byLine.set(n,[]);
      byLine.get(n).push(r);
    }
    for(const line of display){
      const n=line.line??line.number;
      const related=byLine.get(n)||[];
      const row=el(related.length?'button':'div',undefined,'code-line');
      row.append(el('span',n,'line-number'),el('code',line.text));
      if(n===archive.line)row.setAttribute('aria-current','line');
      if(related.length){
        const counts=related.reduce((sum,p)=>sum+(p.instructions||0),0);
        const count=el('small',formatCount(counts),'line-count');count.title='Retired instructions at this line';
        row.append(count);
        const other=baselineLines.get(JSON.stringify([archive.sha256,archive.file,n]));
        if(other!=null){const peer=el('small',formatCount(other),'line-baseline');peer.title='Baseline retired instructions at this line';row.append(peer);}
        row.title='Inspect '+related.length+' recorded PCs on line '+n;
        row.onclick=()=>{search.value=archive.file+'#'+n;showSource('line');};
      }
      lines.append(row);
    }
    if(display.length){
      const tools=el('div',undefined,'toolbar'),find=el('input'),next=el('button','Next match'),matches=el('output');
      find.type='search';find.placeholder='Find text in this file';find.setAttribute('aria-label',find.placeholder);
      let hits=[],index=0;
      function revealMatch(){
        for(const row of lines.querySelectorAll('.file-match'))row.classList.remove('file-match');
        const row=hits[index];
        if(row){row.classList.add('file-match');lines.scrollTop=row.offsetTop-lines.clientHeight/2;}
        matches.textContent=find.value?(row?(index+1)+' / '+hits.length:'0 matches'):'';
      }
      find.oninput=()=>{
        const q=find.value.toLowerCase();index=0;
        hits=q?[...lines.children].filter(row=>row.querySelector('code').textContent.toLowerCase().includes(q)):[];
        next.disabled=!hits.length;revealMatch();
      };
      next.onclick=()=>{index=(index+1)%hits.length;revealMatch();};next.disabled=true;
      find.onkeydown=e=>{if(e.key==='Enter' && hits.length){e.preventDefault();next.click();}};
      tools.append(find,next,matches);detail.append(tools);
    }
    detail.append(lines);
    const mark=lines.querySelector('[aria-current=line]');
    if(mark)lines.scrollTop=mark.offsetTop-lines.clientHeight/2;
  }
  showInlineSites(p);updateDependencies(p);codeView();
  if(p.disassembly_context||p.instruction)detail.append(el('h3','Disassembly context'),el('pre',p.disassembly_context||p.instruction));
}

function pcHeatmap(table,rows,metric){
  if(rows.length<2)return;
  const strip=el('div',undefined,'pc-heatmap');
  strip.setAttribute('aria-label','Instruction heatmap');
  const count=Math.min(48,rows.length);
  const peaks=[];
  for(let i=0;i<count;i++){
    const group=rows.slice(Math.floor(i*rows.length/count),Math.floor((i+1)*rows.length/count));
    peaks.push(group.reduce((a,b)=>(a[metric]??-1)>=(b[metric]??-1)?a:b));
  }
  const max=Math.max(...peaks.map(p=>p[metric]||0));
  for(const p of peaks){
    const ratio=max?(p[metric]||0)/max:0,cell=el('button');
    cell.style.backgroundColor='hsl(30 70% '+(16+Math.sqrt(ratio)*61)+'%)';
    cell.title=p.pc+' / '+pcMetrics[metric]+' '+shown(p[metric]);cell.setAttribute('aria-label',cell.title);
    cell.onclick=()=>{const row=table.tBodies[0].rows[rows.indexOf(p)];row.click();row.scrollIntoView({block:'nearest'});};
    strip.append(cell);
  }
  sourceTable.append(strip);
}
function showSource(field, keepPC){
  sourceField=field;
  if(!keepPC)pageOffset=0;
  if(field==='pc'||field==='function')filePicker.value='';
  sourceTable.replaceChildren();
  const q=search.value.toLowerCase();
  let regex,comparison,invalid=false;
  sourceError.textContent='';
  if(!field && q){
    if(searchMode.value==='regex'){
      try{regex=new RegExp(search.value,'i');}catch(error){invalid=true;sourceError.textContent=error.message;}
    }else if(searchMode.value==='value'){
      comparison=q.trim().match(/^(>=|<=|==|=|>|<)\s*(-?\d+(?:\.\d+)?)$/);
      if(!comparison){invalid=true;sourceError.textContent='Enter a comparison such as >= 5';}
    }
  }
  const all=pcs.filter(p=>{
    if(invalid)return false;

    if(filePicker.value && p.archived_source?.file!==filePicker.value)return false;
    if(field==='function')return p.function===search.value;
    if(field==='pc')return p.pc?.toLowerCase().replace(/^0x0*/,'')===q.replace(/^0x0*/,'');
    if(field==='mnemonic')return p.instruction?.split(/\s+/)[0]===search.value;
    if(field==='line')return p.archived_source && p.archived_source.file+'#'+p.archived_source.line===search.value;
    if(comparison){
      const x=p[sourceMetric.value],limit=Number(comparison[2]);if(!Number.isFinite(x))return false;
      switch(comparison[1]){case '>':return x>limit;case '<':return x<limit;case '>=':return x>=limit;case '<=':return x<=limit;default:return x===limit;}
    }
    return [p.pc,p.function,p.instruction,p.source,p.archived_source?.file,...(p.archived_source?.lines||[]).map(l=>l.text)]
      .some(v=>typeof v==='string' && (regex?regex.test(v):v.toLowerCase().includes(q)));
  });
  const metric=sourceMetric.value;
  sourceMetric.title=metricDescriptions[metric];
  all.sort((a,b)=>sourceOrder.value==='pc'?comparePC(a.pc,b.pc):(b[metric]??-1)-(a[metric]??-1));
  matchingPCs=all;
  const index=keepPC?all.findIndex(p=>p.pc===selectedPC):-1;
  if(index>=0)pageOffset=Math.floor(index/1000)*1000;
  const rows=all.slice(pageOffset,pageOffset+1000),scale=all.reduce((n,p)=>Math.max(n,p[metric]||0),0);
  markPC.disabled=!all.length;
  previousPC.disabled=nextPC.disabled=all.length<2;
  sourceCount.textContent=rows.length+' of '+all.length+' matching PCs';
  const additive=['retirement_cycles','instructions','uops'].includes(metric);
  metricStyle.disabled=!additive;if(!additive)metricStyle.value='absolute';
  const totals=new Map();
  if(metricStyle.value!=='absolute')for(const p of pcs){
    const key=metricStyle.value==='function'?p.function:'';
    totals.set(key,(totals.get(key)||0)+(p[metric]||0));
  }
  function displayMetric(p){
    if(metricStyle.value==='absolute')return p[metric];
    const total=totals.get(metricStyle.value==='function'?p.function:'');
    return total>0&&Number.isFinite(p[metric])?(100*p[metric]/total).toFixed(2)+'%':null;
  }
  const t=grid(sourceTable,['PC','Instruction',pcMetrics[metric],'Function','Line'],
    rows.map(p=>[addressMode.value==='relative'&&Number.isSafeInteger(p.function_offset)?p.function+'+0x'+p.function_offset.toString(16):p.pc,p.instruction,displayMetric(p),p.function,p.archived_source?.line??'—']),'source-instructions');
  t.tHead.rows[0].cells[2].title=metricDescriptions[metric];
  for(const row of t.rows)for(const index of hiddenColumns)row.cells[index].hidden=true;
  function select(tr,p){
    t.querySelector('[aria-current]')?.removeAttribute('aria-current');
    tr.setAttribute('aria-current','true');selectedPC=p.pc;sourceDetail(p);
  }
  for(const [i,tr] of Array.from(t.tBodies[0].rows).entries()){
    tr.className='selectable';tr.tabIndex=0;tr.onclick=()=>select(tr,rows[i]);
    tr.onkeydown=e=>{
      if(e.target!==tr)return;
      if(e.key==='Enter')tr.click();
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();selectedPC=rows[i].pc;stepPC(e.key==='ArrowDown'?1:-1);
        sourceTable.querySelector('[aria-current=true]')?.focus();
      }
    };
    const target=rows[i].instruction?.match(/\b(0x[0-9a-f]+)\s*</i);
    const entries=callTargets.get(rows[i].pc);
    const resolved=entries?.size===1?[...entries][0]:target?.[1];
    const destination=resolved&&addressIndex.get(BigInt(resolved));
    if(destination){
      const link=el('button',rows[i].instruction,'symbol');
      link.title='Go to '+destination.pc;link.onclick=e=>{e.stopPropagation();jumpPC(destination.pc);};
      tr.cells[1].replaceChildren(link);
    }
    if(metricStyle.value==='absolute'){
      cellBar(tr.cells[2],rows[i][metric],scale,'Largest '+pcMetrics[metric].toLowerCase()+' among matching PCs');
    }else{
      const local=metricStyle.value==='function';
      cellBar(tr.cells[2],rows[i][metric],totals.get(local?rows[i].function:''),local?'Share within function':'Share of captured total');
    }
  }
  if(statsToggle.checked){
    t.tHead.rows[0].append(el('th','Statistics'));
    rows.forEach((p,i)=>{
      const check=el('input');check.type='checkbox';check.checked=statSelection.has(p.pc);
      check.setAttribute('aria-label','Include '+p.pc);
      check.onclick=e=>e.stopPropagation();
      check.onchange=()=>{if(check.checked)statSelection.add(p.pc);else statSelection.delete(p.pc);updateStatistics();};
      t.tBodies[0].rows[i].insertCell().append(check);
    });
    updateStatistics();
  }
  pcHeatmap(t,rows,metric);
  if(rows.length){
    const index=keepPC?Math.max(0,rows.findIndex(p=>p.pc===selectedPC)):0;
    select(t.tBodies[0].rows[index],rows[index]);
  }else{detail.hidden=true;depend.hidden=true;depBody.replaceChildren();detail.replaceChildren();selectedPC=null;}
}
function comparePC(a,b){if(!/^0x[0-9a-f]+$/i.test(a)||!/^0x[0-9a-f]+$/i.test(b))return String(a).localeCompare(String(b));
  const x=BigInt(a),y=BigInt(b);return x===y?0:x<y?-1:1;}
function stepPC(delta){
  const i=matchingPCs.findIndex(p=>p.pc===selectedPC);
  selectedPC=matchingPCs[(i+delta+matchingPCs.length)%matchingPCs.length].pc;
  showSource(sourceField,true);
  sourceTable.querySelector('[aria-current=true]')?.scrollIntoView({block:'nearest'});
}
previousPC.onclick=()=>stepPC(-1);nextPC.onclick=()=>stepPC(1);
sourceView.onchange=codeView;addressMode.onchange=sourceOrder.onchange=()=>showSource(sourceField,true);
filePicker.onchange=()=>{search.value='';showSource();};
search.oninput=()=>showSource();sourceMetric.onchange=()=>showSource(sourceField,true);showSource();
