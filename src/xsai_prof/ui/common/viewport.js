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
