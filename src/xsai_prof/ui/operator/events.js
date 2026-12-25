// Build the selector from asynchronous records in the selected range only.
function hardwarePicker(render) {
  const host=el('div',undefined,'event-picker'), input=el('input');
  const list=el('div'), clear=el('button','Clear'), toggle=el('button','▾');
  input.type='search';input.id='timeline-filter';input.placeholder='All events';
  input.autocomplete='off';input.setAttribute('role','combobox');
  input.setAttribute('aria-label','Filter hardware events');
  input.setAttribute('aria-autocomplete','list');input.setAttribute('aria-controls','event-options');
  list.id='event-options';list.setAttribute('role','listbox');
  toggle.setAttribute('aria-label','Browse event types');
  host.append(input,toggle,clear,list);
  let options=[],matches=[],active=-1,selected;
  function close(){
    list.hidden=true;input.setAttribute('aria-expanded','false');
    input.removeAttribute('aria-activedescendant');
  }
  function choose(option){
    selected=option;input.value=option===options[0]?'':option.label;
    close();render(option.rows);
  }
  function highlight(i){
    if(!matches.length)return;
    active=(i+matches.length)%matches.length;
    Array.from(list.children).forEach((node,j)=>node.setAttribute('aria-selected',String(j===active)));
    const node=list.children[active];
    input.setAttribute('aria-activedescendant',node.id);
    node.scrollIntoView({block:'nearest'});
  }
  function browse(query=''){
    active=-1;input.removeAttribute('aria-activedescendant');list.replaceChildren();
    matches=options.filter(o=>o.search.includes(query.toLowerCase()));
    matches.forEach((option,i)=>{
      const node=el('div',option.label+' ('+formatCount(option.rows.length)+')');
      node.id='event-option-'+i;node.setAttribute('role','option');
      node.setAttribute('aria-selected',String(option===selected));
      node.onmousedown=e=>e.preventDefault();
      node.onclick=()=>choose(option);
      list.append(node);
    });
    if(!matches.length)list.append(el('div','No matching events.'));
    list.hidden=false;input.setAttribute('aria-expanded','true');
  }
  input.onclick=()=>{input.select();browse();};
  input.onfocus=()=>input.select();
  input.oninput=()=>{
    if(!input.value){choose(options[0]);return;}
    selected=null;browse(input.value);
    const allowed=new Set(matches.flatMap(o=>o.rows));
    render(options[0].rows.filter(e=>allowed.has(e)));
  };
  input.onkeydown=e=>{
    if(e.key==='Escape'){
      e.preventDefault();choose(selected||options[0]);return;
    }
    if(e.key==='Enter' && !list.hidden){
      e.preventDefault();if(matches.length)choose(matches[Math.max(0,active)]);return;
    }
    if(!['ArrowUp','ArrowDown'].includes(e.key))return;
    e.preventDefault();if(list.hidden)browse();
    highlight(e.key==='ArrowDown'?active+1:active<0?matches.length-1:active-1);
  };
  host.onfocusout=e=>{if(!host.contains(e.relatedTarget))close();};
  toggle.onclick=()=>{if(!list.hidden){close();return;}input.focus();browse();};
  clear.onclick=()=>choose(options[0]);
  function reset(rows){
    input.value='';close();list.replaceChildren();
    options=[];const groups=new Map();
    function add(label,rows,raw=''){
      options.push({label,rows,search:(label+' '+raw).toLowerCase()});
    }
    add('All events',rows);
    for(const e of rows){
      const name=e.domain==='cute'?e.name.replace(/^CUTE|Event$/g,''):eventStyle(e)[0];
      const label=e.domain.toUpperCase()+' → '+name;
      if(!groups.has(label))groups.set(label,[]);
      groups.get(label).push(e);
    }
    for(const [label,items] of groups){
      const tracks=new Map();
      for(const e of items){
        if(!tracks.has(e.track))tracks.set(e.track,[]);
        tracks.get(e.track).push(e);
      }
      add(label,items,tracks.size===1?items[0].track:'');
      if(tracks.size>1)for(const [track,subset] of tracks)add(label+' → '+track,subset);
    }
    selected=options[0];
  }
  return {host,reset,show(name){choose(options.find(o=>o.label==='CUTE → '+name)||options[0]);}};
}
