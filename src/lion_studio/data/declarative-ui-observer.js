/* Trusted observer in Electron isolated world 999. No generated expressions. */
(() => {
  const query = selector => [...document.querySelectorAll(selector)];
  const text = value => {
    if (typeof value === 'string' && value.length > 1000) throw Error('observation text budget');
    return value;
  };
  const element = selector => {
    const rows = query(selector);
    if (rows.length !== 1) throw Error('selector must identify exactly one element: ' + selector);
    return rows[0];
  };
  const measure = assertion => {
    const rows = query(assertion.selector);
    if (assertion.property === 'count') return rows.length;
    if (assertion.property === 'visible') {
      if (rows.length !== 1) return false;
      const style = getComputedStyle(rows[0]), box = rows[0].getBoundingClientRect();
      return style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity) > 0
        && box.width > 0 && box.height > 0;
    }
    const node = element(assertion.selector);
    if (assertion.property === 'text') return text(node.textContent);
    if (assertion.property === 'value') return text(node.value);
    if (assertion.property === 'attribute') return text(node.getAttribute(assertion.name));
    if (assertion.property === 'style') return text(getComputedStyle(node).getPropertyValue(assertion.name));
    if (assertion.property.startsWith('rect.')) {
      const value = node.getBoundingClientRect()[assertion.property.slice(5)];
      if (!Number.isFinite(value)) throw Error('invalid rectangle observation');
      return value;
    }
    throw Error('unsupported observation');
  };
  const point = selector => {
    const node = element(selector);
    node.scrollIntoView({block:'nearest', inline:'nearest'});
    const box = node.getBoundingClientRect();
    if (box.width <= 0 || box.height <= 0) throw Error('target is not a visible input surface');
    const x = Math.round(box.left + box.width / 2), y = Math.round(box.top + box.height / 2);
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) throw Error('target outside viewport');
    const hit = document.elementFromPoint(x, y);
    if (!hit || (hit !== node && !node.contains(hit))) throw Error('target is obscured');
    return {x,y};
  };
  const input = (selector,value) => {
    const node = element(selector);
    if (!(node instanceof HTMLInputElement || node instanceof HTMLTextAreaElement || node instanceof HTMLSelectElement))
      throw Error('input requires a native input, textarea or select');
    if (node.disabled || node.readOnly) throw Error('input is not editable');
    node.focus(); node.value = value;
    node.dispatchEvent(new Event('input',{bubbles:true}));
    node.dispatchEvent(new Event('change',{bubbles:true}));
  };
  const landmarks=()=>{
    const nodes=[...document.body.querySelectorAll('*')].filter(n=>!['SCRIPT','STYLE','LINK','META','OPTION'].includes(n.tagName));
    const selector=node=>{
      const parts=[];
      for(let n=node;n&&n!==document.body;n=n.parentElement){
        if(n.id&&document.querySelectorAll('#'+CSS.escape(n.id)).length===1){parts.unshift('#'+CSS.escape(n.id));break;}
        const tag=n.tagName.toLowerCase(),siblings=[...n.parentElement.children].filter(x=>x.tagName===n.tagName);
        parts.unshift(tag+(siblings.length>1?':nth-of-type('+(siblings.indexOf(n)+1)+')':''));
      }
      return parts.join(' > ');
    };
    return {schema:'lion.observed-ui-landmarks/v1',phase:'INITIAL_DOM',total:nodes.length,complete:nodes.length<=64,
      items:nodes.slice(0,64).map(node=>{const r=node.getBoundingClientRect(),style=getComputedStyle(node);
        const label=(node.getAttribute('aria-label')||(['BUTTON','SUMMARY','LABEL','H1','H2','H3'].includes(node.tagName)?node.textContent:'')).trim();
        return {selector:selector(node),tag:node.tagName.toLowerCase(),role:node.getAttribute('role'),
          label:label.slice(0,100),label_complete:label.length<=100,
          visible:style.display!=='none'&&style.visibility!=='hidden'&&Number(style.opacity)>0&&r.width>0&&r.height>0,
          rect:{x:Math.round(r.x),y:Math.round(r.y),width:Math.round(r.width),height:Math.round(r.height)}};}),
      qualification:'OBSERVED_DOM_INDEX;NO_INPUT_VALUES;NO_ACTION_OR_ACCEPTANCE_PROOF'};
  };
  const methods={measure,point,input,landmarks,focus:selector=>element(selector).focus(),
    exists:selector=>query(selector).length>0,
    viewport:()=>({width:innerWidth,height:innerHeight})};
  globalThis.__lionUI = {...methods,dispatch:(name,args)=>{
    try{if(!Object.hasOwn(methods,name))throw Error('unknown observer method');
      return {ok:true,value:methods[name](...args)};
    }catch(error){return {ok:false,error:{type:error.name,reason:String(error.message).slice(0,500)}};}
  }};
  return true;
})();
