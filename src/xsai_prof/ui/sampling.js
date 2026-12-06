// Each column retains its recorded begin, exclusive end and event numerator.
function renderSampling(host, groups) {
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
  groups.forEach((group,i)=>{
    const option=el('option',group.source.replace(' \u00b7 TileLink A',' (TileLink A)')+(group.hart===undefined?'':' (hart '+group.hart+')'));
    option.value=String(i);
    groupPicker.append(option);
  });
  const csv=el('button','Export samples'), plot=el('div'), caption=el('dl',undefined,'sample-fields');
  const sample=el('input'), readout=el('output');
  sample.type='range';sample.step=1;sample.setAttribute('aria-label','Sample interval');
  const zoom=el('button','Zoom in'),reset=el('button','Reset zoom');
  let zoomed=null;
  controls.append(groupPicker,rangePicker,metricPicker,secondPicker,zoom,reset,csv);
  const details=el('details',undefined,'hardware-breakdown'),counts=el('div',undefined,'sample-counts');
  details.append(el('summary','Sample details'),caption,counts);
  groupPicker.hidden=groups.length===1;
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
  const current=()=>groups[groupPicker.selectedIndex];
  const rate=(g,m,i)=>m.counts[i]/(g.end[i]-g.begin[i]);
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
    const g=current(), metrics=[g.series[metricPicker.selectedIndex]];
    if(secondPicker.selectedIndex>0) metrics.push(g.series[Number(secondPicker.value)]);
    const [lo,hi]=interval(g),first=g.begin[lo],last=g.end[hi-1],span=last-first;
    const width=Math.max(plotWidth,320), leftEdge=64, rightEdge=width-12;
    const x=stamp=>leftEdge+(rightEdge-leftEdge)*(stamp-first)/span;
    const markers=[];
    plot.replaceChildren();
    const maxima=metrics.map(m=>{
      let max=0;
      for(let i=lo;i<hi;i++) max=Math.max(max,rate(g,m,i));
      return max;
    });
    const sharedScale=metrics.length===2 && metrics[0].unit===metrics[1].unit;
    for(const [index,m] of metrics.entries()) {
      const chart=svg('svg',{width:'100%',height:154,role:'img','aria-label':m.name+' by '+g.clock});
      const color=index?'#94c6df':'#efa160';
      const figure=el('figure'), title=el('figcaption',m.name+' ('+m.unit+')');
      figure.append(title,chart);
      const maximum=sharedScale?Math.max(...maxima):maxima[index];
      if(maxima[index]===0) title.append(' — no events in view');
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
        segments.push(pen+x(g.begin[i])+' '+y(rate(g,m,i))+' H'+x(g.end[i]));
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
        readout.append(el('span',m.name+': '+shown(rate(g,m,i))+' '+m.unit));
        counts.append(el('p',m.name+': '+formatCount(m.counts[i])+' / '+formatCount(right-left)+' = '+shown(rate(g,m,i))+' '+m.unit));
      }
    }
    sample.oninput=inspect;inspect();
    const covered=g.end.slice(lo,hi).reduce((sum,end,j)=>sum+end-g.begin[lo+j],0);
    const fields=[['Source',g.source],['Clock',g.clock],['Samples in view',hi-lo],
      g.trigger?['Trigger',g.trigger]:['Nominal period',formatCount(g.period)+' cycles'],
      ['Observed cycles',formatCount(covered)]];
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
    g.series.forEach((m,i)=>{
      if(i!==metricPicker.selectedIndex) {
        const option=el('option',m.name);option.value=i;secondPicker.append(option);
      }
    });
    if(g.validation && secondPicker.options.length>1)secondPicker.selectedIndex=1;
    draw();
  }
  function chooseGroup() {
    zoomed=null;
    const g=current();
    metricPicker.replaceChildren(...g.series.map(m=>el('option',m.name)));
    rangePicker.replaceChildren(el('option','Full capture'));
    if(g.focus && g.begin.some((v,i)=>v>=g.focus[0] && g.end[i]<=g.focus[1])) {
      rangePicker.append(el('option','Invocation'));rangePicker.selectedIndex=1;
    }
    rangePicker.hidden=rangePicker.options.length===1;
    chooseMetric();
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
    const rows=[['Source','Hart','Clock','Metric','Begin (inclusive)','End (exclusive)','Count','Rate','Unit']];
    for(const m of g.series) for(let i=lo;i<hi;i++)
      rows.push([g.source,g.hart??'',g.clock,m.name,g.begin[i],g.end[i],m.counts[i],rate(g,m,i),m.unit]);
    downloadFile('samples.csv','text/csv;charset=utf-8',[rows.map(r=>r.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n')]);
  };
  chooseGroup();
}
