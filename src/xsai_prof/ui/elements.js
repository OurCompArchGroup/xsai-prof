const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
const shown=x=>x===undefined||x===null?'—':Array.isArray(x)?x.map(shown).join(', '):typeof x==='object'?JSON.stringify(x):typeof x==='number'&&!Number.isInteger(x)?Number(x.toFixed(4)).toLocaleString('en-US'):String(x);
function grid(parent,headers,rows,id){const scroll=el('div',undefined,'scroll'),t=el('table');if(id)t.id=id;const head=el('thead'),tr=el('tr');headers.forEach(h=>tr.append(el('th',h)));head.append(tr);const body=el('tbody');rows.forEach(row=>{const r=el('tr');row.forEach(v=>r.append(el('td',shown(v),typeof v==='number'?'number':undefined)));body.append(r);});t.append(head,body);scroll.append(t);parent.append(scroll);return t;}

function cellBar(cell, value, scale, description, tone) {
  if (!Number.isFinite(value) || !Number.isFinite(scale) || scale<=0) return;
  const percent=Math.min(100,Math.abs(value)*100/scale);
  cell.classList.add('data-bar');
  if (tone) cell.classList.add(tone);
  cell.style.setProperty('--extent',percent+'%');
  cell.title=description+' ('+(value*100/scale).toFixed(2)+'%)';
}

function percentBar(cell, value, unit, tone) {
  if(unit==='%' || unit?.startsWith('% of '))cellBar(cell,value,100,unit==='%'?'Percent':unit.slice(2),tone);
}
