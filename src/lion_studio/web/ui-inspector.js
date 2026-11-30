/* Opt-in UI perception. The self-model owns identities, pins and materialization. */
const query=s=>document.querySelector(s);
let enabled=false,root=null,outline=null,hud=null,element=null,candidates=[],index=0,pinned=null;
let failure='',locked=false,busy=false,frame=0,lastPoint=null,cancelClick=false,priorFocus=null;
const node=(tag,attrs={},text)=>{const n=document.createElement(tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n;};
const own=target=>Boolean(root&&target instanceof Node&&root.contains(target));
const model=()=>window.LionSelfModel;
function meaningful(target){
  if(!(target instanceof Element)||own(target))return null;
  return target.closest('button,a[href],input,select,textarea,[role="button"]')||target;
}
function locator(target,host){
  if(target.id)return '#'+CSS.escape(target.id);
  for(const key of ['data-action','data-cd-tab','data-tab','name'])if(target.hasAttribute(key))return target.localName+'['+key+'="'+CSS.escape(target.getAttribute(key))+'"]';
  const path=[];let at=target;
  while(at&&at!==host&&path.length<6){const peers=[...(at.parentElement?.children||[])].filter(n=>n.localName===at.localName);path.unshift(at.localName+(peers.length>1?':nth-of-type('+(peers.indexOf(at)+1)+')':''));at=at.parentElement;}
  return (host.id?'#'+CSS.escape(host.id):':scope')+(path.length?' > '+path.join(' > '):'');
}
function part(){
  const candidate=candidates[index];if(!element||!candidate)return null;
  // Input values, textarea contents and arbitrary container text are never read.
  const label=element.getAttribute('aria-label')||element.getAttribute('title')||
    (/^(BUTTON|A|H[1-6])$/.test(element.tagName)?element.innerText:'')||element.localName;
  return {tag:element.localName,role:element.getAttribute('role')||(/^(BUTTON|INPUT|SELECT|TEXTAREA)$/.test(element.tagName)?element.localName:''),
    label:label.trim().replace(/\s+/g,' ').slice(0,160),locator:locator(element,candidate.host)};
}
function preview(){
  const candidate=candidates[index],value=part();if(!candidate||!value)return null;
  return {name:candidate.name,ref:{kind:'UI_COMPONENT',id:candidate.component_id,revision:candidate.definition_revision},
    ui_element:{...value,component_id:candidate.component_id,definition_revision:candidate.definition_revision,basis:'CLIENT_REPORTED_UI_ELEMENT'}};
}
function attach(target){
  const parent=target?.closest('dialog[open]')||document.querySelector('dialog:modal')||document.body;
  if(root.parentElement!==parent){try{root.hidePopover();}catch{}parent.append(root);}
  root.hidden=false;try{if(!root.matches(':popover-open'))root.showPopover();}catch{}
}
function describe(){
  const value=pinned?.descriptor||preview();
  query('#ui-inspection-name').textContent=value?.name||'Najedź na element interfejsu';
  query('#ui-inspection-ref').textContent=value?value.ref.id+' · definicja r'+value.ref.revision:'Brak przypisanej definicji UI';
  query('#ui-inspection-element').textContent=value?'<'+value.ui_element.tag+'> · '+value.ui_element.label:'';
  query('#ui-inspection-locator').textContent=value?.ui_element.locator||'';
  query('#ui-inspection-status').textContent=failure||(locked?'Wskazanie przypięte · akcje dotyczą tego elementu':'Wskazuj kursorem · kliknij, aby przypiąć');
  const chooser=query('#ui-inspection-component');chooser.replaceChildren(...candidates.map(c=>node('option',{value:c.component_id},c.name+' · '+c.component_id)));
  if(candidates[index])chooser.value=candidates[index].component_id;
  for(const b of root.querySelectorAll('[data-inspection-action]'))b.disabled=!value||busy;
}
function pick(target,{pin=false,force=false}={}){
  target=meaningful(target);if(!target)return;
  if(!force&&!pin&&element===target)return;
  failure='';element=target;candidates=model()?.inspectionTargets(target)||[];index=0;pinned=null;locked=pin;
  attach(target);
  if(pin&&candidates.length)try{pinned=model().pinInspectionTarget(element,candidates[0].component_id,part());}catch(error){failure=error.message;}
  describe();if(pin)root.querySelector('[data-inspection-action]')?.focus({preventScroll:true});
}
function paint(){
  frame=0;if(!enabled)return;
  if(element?.isConnected&&element.getClientRects().length&&candidates.length){
    const r=element.getBoundingClientRect(),x=Math.max(0,r.left),y=Math.max(0,r.top);
    outline.hidden=false;Object.assign(outline.style,{left:x+'px',top:y+'px',width:Math.max(0,Math.min(innerWidth,r.right)-x)+'px',height:Math.max(0,Math.min(innerHeight,r.bottom)-y)+'px'});
    if(r.right>innerWidth-390&&r.bottom>innerHeight-270)hud.dataset.corner='left';else hud.dataset.corner='right';
  }else outline.hidden=true;
  frame=requestAnimationFrame(paint);
}
function ensure(){
  if(root)return;
  root=node('div',{id:'ui-inspection-layer',class:'ui-inspection-layer',popover:'manual','data-lion-component':'ui:self.inspection','data-ui-inspection-overlay':'true'});
  outline=node('div',{class:'ui-inspection-outline','aria-hidden':'true'});
  hud=node('div',{class:'ui-inspection-hud',role:'region','aria-label':'Inspekcja artefaktów UI','data-corner':'right'});
  const head=node('div',{class:'ui-inspection-head'});head.append(node('strong',{},'Inspekcja UI'),node('kbd',{},'Ctrl+U'));
  const close=node('button',{type:'button','aria-label':'Wyłącz inspekcję UI (Esc)'},'×');close.addEventListener('click',()=>setEnabled(false));head.append(close);
  const chooser=node('select',{id:'ui-inspection-component','aria-label':'Definicja komponentu dla wskazanego elementu'});
  chooser.addEventListener('change',()=>{index=candidates.findIndex(c=>c.component_id===chooser.value);locked=true;pinned=model().pinInspectionTarget(element,candidates[index].component_id,part());describe();});
  const tools=node('div',{class:'ui-inspection-pick-tools'}),parent=node('button',{type:'button'},'Poziom wyżej'),again=node('button',{type:'button'},'Wskaż inny');
  parent.addEventListener('click',()=>{if(element?.parentElement)pick(element.parentElement,{pin:true,force:true});});
  again.addEventListener('click',()=>{locked=false;pinned=null;describe();});tools.append(parent,again);
  const actions=node('div',{id:'ui-inspection-actions',class:'ui-inspection-actions',role:'toolbar','aria-label':'Działania wskazanego artefaktu UI'});
  for(const [key,label] of [['manual','Manual'],['scene','Artefakt 3D'],['help','Help'],['relations','Źródła i relacje']]){
    const button=node('button',{type:'button','data-inspection-action':key},label);
    button.addEventListener('click',async()=>{
      if(busy||!candidates[index])return;busy=true;describe();
      try{
        const target=pinned||model().pinInspectionTarget(element,candidates[index].component_id,part());
        if(!target.current())throw Error('Element zmienił się. Wskaż go ponownie.');
        setEnabled(false);await target.perform(key);
      }catch(error){setEnabled(true);failure=error.message;}
      finally{busy=false;if(enabled)describe();}
    });actions.append(button);
  }
  hud.append(head,node('h3',{id:'ui-inspection-name'}),node('p',{id:'ui-inspection-ref',class:'ui-inspection-ref'}),
    node('p',{id:'ui-inspection-element'}),node('code',{id:'ui-inspection-locator'}),chooser,tools,actions,
    node('p',{id:'ui-inspection-status',role:'status','aria-live':'polite'}),node('small',{},'Element jest fragmentem wskazanej definicji. Obserwacja klienta nie potwierdza wykonania.'));
  root.append(outline,hud);
}
function setEnabled(value){
  if(enabled===value)return;enabled=value;
  document.documentElement.classList.toggle('ui-inspection-active',enabled);
  if(enabled){
    priorFocus=document.activeElement;ensure();failure='';cancelClick=false;locked=false;pinned=null;element=null;candidates=[];index=0;
    model()?.scan();attach(document.activeElement);describe();
    if(lastPoint)pick(document.elementFromPoint(lastPoint.x,lastPoint.y),{force:true});
    if(!frame)frame=requestAnimationFrame(paint);
  }else{
    cancelAnimationFrame(frame);frame=0;const restore=own(document.activeElement);
    try{root?.hidePopover();}catch{}root?.remove();
    if(restore&&priorFocus?.isConnected)priorFocus.focus({preventScroll:true});
  }
  window.dispatchEvent(new CustomEvent('lion:ui-inspection',{detail:{enabled}}));
}
window.addEventListener('keydown',event=>{
  if(event.ctrlKey&&!event.altKey&&!event.metaKey&&(event.code==='KeyU'||event.key?.toLowerCase()==='u')){
    event.preventDefault();event.stopImmediatePropagation();if(!event.repeat&&!event.isComposing)setEnabled(!enabled);return;
  }
  if(!enabled)return;
  if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();setEnabled(false);return;}
  if(own(event.target))return;
  if(['Enter',' '].includes(event.key)){event.preventDefault();event.stopImmediatePropagation();pick(document.activeElement,{pin:true,force:true});return;}
  if(event.key!=='Tab'&&!['PageUp','PageDown','Home','End','Shift','Control','Alt'].includes(event.key)){
    event.preventDefault();event.stopImmediatePropagation();
  }
},true);
window.addEventListener('pointermove',event=>{
  lastPoint={x:event.clientX,y:event.clientY};if(!enabled||own(event.target))return;
  event.stopImmediatePropagation();if(!locked)pick(event.target);
},true);
window.addEventListener('pointerdown',event=>{
  if(!enabled||own(event.target))return;event.preventDefault();event.stopImmediatePropagation();cancelClick=true;pick(event.target,{pin:true,force:true});
},true);
for(const type of ['mousedown','pointerup','dblclick','contextmenu'])window.addEventListener(type,event=>{
  if(enabled&&!own(event.target)){event.preventDefault();event.stopImmediatePropagation();}
},true);
window.addEventListener('click',event=>{
  if(cancelClick&&!own(event.target)){cancelClick=false;event.preventDefault();event.stopImmediatePropagation();return;}
  if(enabled&&!own(event.target)){event.preventDefault();event.stopImmediatePropagation();pick(event.target,{pin:true,force:true});}
},true);
window.addEventListener('lion:self-model-ready',()=>{if(enabled&&element)pick(element,{force:true});});
window.LionUIInspection=Object.freeze({toggle:()=>setEnabled(!enabled),disable:()=>setEnabled(false),
  get state(){return {enabled,locked,selection:pinned?.descriptor||preview(),candidate_count:candidates.length};}});
