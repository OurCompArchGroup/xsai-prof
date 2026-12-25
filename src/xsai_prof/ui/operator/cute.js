function renderCute(host, data, initialView = 'dependencies') {
  const nodes = data.nodes || [], edges = data.edges || [], segments = data.segments || [];
  const byId = new Map(nodes.map(node => [node.id, node]));
  const counts = el('div', undefined, 'cute-metrics');
  for (const [name, count] of Object.entries({Instructions:nodes.length, Constraints:edges.length,
    Segments:segments.length, 'Unresolved inputs':(data.unresolved || []).length})) {
    counts.append(el('span', name + '  ' + count));
  }
  const tools = el('div', undefined, 'toolbar cute-tools');
  function choice(id, label, options) {
    const select = el('select');
    select.id = id;
    select.setAttribute('aria-label', label);
    for (const [value, text] of options) {
      const option = el('option', text);
      option.value = value;
      select.append(option);
    }
    return select;
  }
  const segment = choice('cute-segment', 'CUTE segment', [['all','All captured instructions'],
    ...segments.map(s => [String(s.id), 'Segment ' + s.id + ' (' + s.nodes.length + ' instructions)'])]);
  const search = el('input'), zoom = el('input'), reset = el('button', 'Reset');
  search.id = 'cute-search';
  search.placeholder = 'Filter ID, register or unit';
  search.setAttribute('aria-label', 'Search CUTE instructions');
  zoom.id = 'cute-zoom';
  zoom.type = 'range'; zoom.min = 1; zoom.max = 8; zoom.value = 1; zoom.step = 0.5;
  zoom.setAttribute('aria-label', 'CUTE zoom');
  const constraints=el('input'), constraintLabel=el('label','Show dependencies');
  constraints.type='checkbox';constraints.checked=initialView!=='units';constraintLabel.prepend(constraints);
  tools.append(segment,search,el('label','Zoom'),zoom);
  if(edges.length)tools.append(constraintLabel);
  tools.append(reset);
  const layout = el('div', undefined, 'cute-grid'), plot = el('div', undefined, 'cute-plot');
  const detail = el('article', undefined, 'cute-detail'), caption = el('p', undefined, 'report-note');
  plot.id = 'cute-plot'; detail.id = 'cute-detail';
  layout.append(plot, detail);
  const lifecyclePlot=el('div',undefined,'cute-plot');lifecyclePlot.id='cute-lifecycle';
  host.append(counts,tools,el('h3','Functional unit lanes'),layout,caption,
    el('h3','Instruction lifecycle'),lifecyclePlot);
  let selected = null;
  function selectNode(node) {
    selected = node.id;
    const group = segments.find(s => String(s.id) === segment.value);
    if (group && !group.nodes.includes(node.id)) segment.value = 'all';
    search.value = '';
    draw();
  }
  function showDetails(node) {
    detail.replaceChildren(el('h3', node.id + ' (' + node.lane + ')'),
      el('p', 'Issue ' + shown(node.issue) + ', finish ' + shown(node.finish) + ' (CUTE cycles)', 'report-note'));
    grid(detail, ['Register access','Registers'], [
      ['Read',Object.keys(node.reads || {}).join(', ') || '—'], ['Write',(node.writes || []).join(', ') || '—']]);
    grid(detail, ['Phase','Cycle','Cycles from issue'], node.phases.map(p => [p.site,p.stamp,p.stamp-node.issue]),'cute-phases');
    const fields = Object.entries(node.issue_fields || {});
    if (fields.length) grid(detail,['Issue field','Recorded value'],fields);
    const related = edges.filter(e => e.src === node.id || e.dst === node.id);
    detail.append(el('h3','Related constraints (' + related.length + ')'));
    for (const edge of related) {
      const outgoing = edge.src === node.id, target = outgoing ? edge.dst : edge.src;
      const button = el('button', (outgoing?'To ':'From ') + target + ' via ' + edge.register + ' (' + edge.type + ')','constraint');
      button.onclick = () => selectNode(byId.get(target));
      detail.append(button, el('div', 'Ready ' + shown(edge.ready) + ', gap ' + shown(edge.slack)
        + ' cycles. Status: ' + edge.status + (edge.latest_observed ? ' (latest observed input)' : ''), 'report-note'));
    }
  }
  function tableView(view,plot,caption) {
    if (view === 'summary') {
      const a = data.activity;
      caption.textContent = 'Task time in CUTE cycles. Percentages use the full observed issue-to-last-event span. Only complete intervals contribute active and overlap cycles.';
      plot.append(el('p','Observed span: ' + shown(a.span_cycles) + ' cycles. First peak at cycle ' + shown(a.first_peak_cycle)));
      const lanes=[['All',a],...Object.entries(data.lanes || {})];
      const table=grid(plot,['Unit','Complete','Incomplete','Active cycles','Active %','Overlap cycles','Peak tasks','Min duration','Mean duration','Max duration'],
        lanes.map(([unit,s]) => [unit,s.complete_tasks,s.incomplete_tasks,
          s.observed_busy_union_cycles,s.active_percent,s.overlap_cycles,s.peak_outstanding_task_intervals,s.min_duration,s.mean_duration,s.max_duration]));
      lanes.forEach(([,s],i)=>cellBar(table.tBodies[0].rows[i].cells[4],s.active_percent,100,'Share of observed CUTE cycles'));
    } else if (view === 'estimate') {
      const estimate = data.int8_estimate;
      caption.textContent = estimate.assumption;
      grid(plot,['Issued tile work','Value','Unit'],[
        ['Arithmetic',estimate.integer_ops,'integer operations'],
        ['Load payload',estimate.load_payload_bytes,'logical bytes'],
        ['Store payload',estimate.store_payload_bytes,'logical bytes'],
        ['Arithmetic rate',estimate.ops_per_cycle,'integer operations / CUTE cycle'],
        ['Payload rate',estimate.payload_bytes_per_cycle,'logical bytes / CUTE cycle']
      ]);
    } else if (view === 'segments') {
      caption.textContent = 'A segment opens at the first issue after the previous release and closes at the next recorded release.';
      const table = grid(plot,['Segment','First issue','Release','Instructions'],segments.map(s => [s.id,s.begin,s.end,s.nodes.length]));
      segments.forEach((s,i) => {
        const cell = table.tBodies[0].rows[i].cells[0], button = el('button','Segment ' + s.id);
        button.onclick = () => {segment.value=String(s.id); search.value=''; draw();layout.scrollIntoView({block:'start'});};
        cell.replaceChildren(button);
      });
    } else {
      grid(plot,['Event table','Status','Rows','Event counts'],Object.entries(data.tables || {}).map(([name,t]) =>
        [name,t.status,t.rows,Object.entries(t.events).map(([k,v]) => k+' '+v).join(', ')]));
      for (const issue of data.issues || []) plot.append(el('p',[issue.table,issue.reason,(issue.columns||[]).join(', ')].filter(Boolean).join(': ')));
    }
  }
  function svgElement(tag, attrs, text) {
    const element = document.createElementNS('http://www.w3.org/2000/svg',tag);
    for (const [key,value] of Object.entries(attrs)) element.setAttribute(key,String(value));
    if (text !== undefined) element.textContent = text;
    return element;
  }
  function draw() {
    plot.replaceChildren();lifecyclePlot.replaceChildren();detail.replaceChildren();caption.textContent='';
    const group = segments.find(s => String(s.id) === segment.value);
    const ids = group ? new Set(group.nodes) : null, query = search.value.trim().toLowerCase();
    const matched = nodes.filter(n => (!ids || ids.has(n.id)) && (!query ||
      [n.id,n.lane,...Object.keys(n.reads || {}),...n.writes].join(' ').toLowerCase().includes(query)));
    const index = matched.findIndex(n => n.id === selected);
    const start = Math.max(0,index - 799);
    const visible = matched.slice(start,start+800);
    caption.textContent = visible.length+' of '+matched.length+' matching instructions (CUTE cycles)';
    if (constraints.checked && edges.length) {
      const legend=el('span',undefined,'cute-legend');
      for (const [style,name] of [['setup','Setup'],['hold','Hold'],['overwrite','Overwrite'],['latest','Latest observed input']]) {
        const key=el('span',name);
        key.prepend(el('i',undefined,style));
        legend.append(key);
      }
      caption.append(legend);
    }
    if (data.dependency_order === 'unavailable' && nodes.length) {
      caption.textContent = 'Task intervals in issue order.';
    }
    if (!visible.length) {plot.append(el('p','No matching CUTE instructions.','notice')); return;}
    if (index < 0) selected = visible[0].id;
    showDetails(byId.get(selected));
    drawChart(plot,visible,false);
    drawChart(lifecyclePlot,visible,true);
  }
  function drawChart(target,visible,lifecycle){
    const rowOf = n => lifecycle ? n.id : n.lane;
    const rows = [...new Set(visible.map(rowOf))];
    const rowIndex = new Map(rows.map((name,i)=>[name,i]));
    const low = Math.min(...visible.map(n=>lifecycle?Math.min(n.issue,...n.phases.map(p=>p.stamp)):n.issue));
    const high = Math.max(...visible.map(n=>Math.max(n.issue,...n.phases.map(p=>p.stamp))));
    const width = 1200*Number(zoom.value), spacing = lifecycle ? 32 : 48;
    const height = 75+rows.length*spacing;
    const x = t=>180+(t-low)*(width-220)/Math.max(1,high-low);
    const y = n=>65+rowIndex.get(rowOf(n))*spacing;
    const svg = svgElement('svg',{width,height,role:'img','aria-label':lifecycle?'CUTE instruction lifecycle':'CUTE functional unit lanes'});
    for (let i=0;i<=8;i++) {
      const time = low+(high-low)*i/8;
      svg.append(svgElement('line',{x1:x(time),x2:x(time),y1:30,y2:height,class:'cute-axis'}),
        svgElement('text',{x:x(time),y:20,'font-size':11},Math.round(time)));
    }
    rows.forEach((r,i)=>svg.append(svgElement('text',{x:12,y:70+i*spacing,'font-size':12},r)));
    const visibleIds = new Set(visible.map(n=>n.id));
    if (!lifecycle && constraints.checked) for (const edge of edges) {
      if (!visibleIds.has(edge.src) || !visibleIds.has(edge.dst)) continue;
      const a=byId.get(edge.src), b=byId.get(edge.dst);
      const line=svgElement('path',{d:'M '+x(edge.ready??a.issue)+' '+y(a)+' L '+x(b.issue)+' '+y(b),
        class:'cute-edge '+edge.type+(edge.latest_observed?' latest':'')+([edge.src,edge.dst].includes(selected)?' focused':'')});
      line.append(svgElement('title',{},edge.type+' '+edge.register+', ready '+shown(edge.ready)+', gap '+shown(edge.slack)+' cycles'));
      svg.append(line);
    }
    const colors={Load:'#72b7e8',Compute:'#78cfab',Store:'#d5a1e3'};
    for (const n of visible) {
      const g=svgElement('g',{[lifecycle?'data-cute-lifecycle-id':'data-cute-id']:n.id,tabindex:0,role:'button','aria-label':n.id+' '+n.lane});
      const begin = lifecycle ? Math.min(n.issue,...n.phases.map(p=>p.stamp)) : n.issue;
      if (begin<n.issue) g.append(svgElement('line',{x1:x(begin),x2:x(n.issue),y1:y(n),y2:y(n),class:'cute-phase'}));
      g.append(svgElement('rect',{x:x(n.issue),y:y(n)-7,width:Math.max(5,x(n.finish??n.issue)-x(n.issue)),
        height:14,rx:3,fill:colors[n.kind],class:'cute-node'+(selected===n.id?' selected':'')}),
        svgElement('title',{},n.id+' at '+n.issue+' → '+shown(n.finish)));
      if (lifecycle) for (const phase of n.phases) {
        const mark=svgElement('line',{x1:x(phase.stamp),x2:x(phase.stamp),y1:y(n)-10,y2:y(n)+10,class:'cute-phase'});
        mark.append(svgElement('title',{},phase.site+' '+phase.stamp)); g.append(mark);
      }
      g.onclick=()=>{selected=n.id; draw();};
      g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();g.onclick();}};
      svg.append(g);
    }
    target.append(svg);
  }
  constraints.onchange = segment.onchange = search.oninput = zoom.oninput = draw;
  reset.onclick = ()=>{constraints.checked=initialView!=='units'; segment.value='all'; search.value=''; zoom.value=1; selected=null; draw();};
  draw();
  const targets={dependencies:layout,units:layout,lifecycle:lifecyclePlot};
  for(const [key,title,available] of [
    ['summary','Activity statistics',data.activity],['segments','Release segments',segments.length],
    ['tables','Event tables',Object.keys(data.tables||{}).length || data.issues?.length],
    ['estimate','Dense INT8 estimate',data.int8_estimate?.status==='estimated']]){
    if(!available)continue;
    const section=el('section'),note=el('p',undefined,'report-note');
    section.id='cute-'+key;section.append(el('h3',title));
    tableView(key,section,note);
    if(note.textContent)section.append(note);
    host.append(section);targets[key]=section;
  }
  if(initialView!=='dependencies')targets[initialView]?.scrollIntoView({block:'start'});
  return selectNode;
}
