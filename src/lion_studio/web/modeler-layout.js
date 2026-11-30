/* Modeler chrome owns presentation only. Panels and commands retain their owners. */
import {saasReplyIndicator, clearSaasObservation, startSaasObservation, observeSaasTimeline} from './saas-indicator.js';
import {setWindowControl} from './workspace-shell.js';

const $=s=>document.querySelector(s);
const panelNames={inspector:'Niezbędnik artefaktu',sidebar:'Projekt i pliki'};
const storageKey='lion.modeler.panels.v1';
const glyphs={ok:'✓',off:'−',error:'×',unknown:'?',waiting:'◌',port:'◦'};
const labels={ok:'działa',off:'wyłączone',error:'niedostępne',unknown:'nie sprawdzono',waiting:'odczyt',port:'port'};
const narrow=()=>matchMedia('(max-width: 1279px)').matches;
let maximized=false,consoleOpen=false,polling=false,timer=null,diagnosticEpoch=0,projectionToken=null;
let preferences={inspector:false,sidebar:false},returnFocus=null;

function control(button,action,label){
 button.setAttribute('aria-label',label);button.title=label;setWindowControl(button,action);
}
function makeButton(label,fn,attrs={}){
 const b=document.createElement('button');b.type='button';b.textContent=label;
 for(const [key,value] of Object.entries(attrs))b.setAttribute(key,value);
 b.addEventListener('click',fn);return b;
}
function persist(){try{localStorage.setItem(storageKey,JSON.stringify(preferences));}catch{/* Presentation works without storage. */}}
function resize(){requestAnimationFrame(()=>{window.LionStudio?.scene?.resize();window.dispatchEvent(new CustomEvent('lion:modeler-layout'));});}
function isOpen(id){return (narrow()||maximized)?$('#'+id).classList.contains('open'):!preferences[id];}
function sync(){
 const studio=$('#studio');studio.classList.toggle('scene-maximized',maximized);studio.classList.toggle('focus-console-open',maximized&&consoleOpen);
 for(const id of Object.keys(panelNames)){
  const p=$('#'+id),open=isOpen(id),collapsed=!open;
  studio.classList.toggle(id+'-collapsed',preferences[id]);
  p.classList.toggle('modeler-panel-collapsed',collapsed);
  p.querySelector('.modeler-panel-content').inert=collapsed;
  const button=p.querySelector('[data-panel-collapse]');
  button.setAttribute('aria-expanded',String(open));control(button,open?'collapse':'expand',(open?'Zwiń: ':'Rozwiń: ')+panelNames[id]);
  p.querySelector('[data-panel-restore]').setAttribute('aria-expanded',String(open));
  const focus=$('[data-focus-panel="'+id+'"]');if(focus)focus.setAttribute('aria-pressed',String(open));
 }
 const b=$('#scene-maximize');b.setAttribute('aria-pressed',String(maximized));control(b,maximized?'restore':'maximize',maximized?'Przywróć układ modelera (Esc)':'Maksymalizuj scenę 3D');
 $('#modeler-focus-tools').hidden=!maximized;
 $('#modeler-focus-tools [data-focus-console]').setAttribute('aria-pressed',String(consoleOpen));
 $('#modeler-focus-tools [data-focus-restore]').title='Przywróć układ modelera (Esc)';
 syncConsole();resize();
}
export function showPanel(id,open=true){
 if(!(id in panelNames))return false;
 const p=$('#'+id);if(!p)return false;
 if(narrow()||maximized){
  // A drawer is deliberate and temporary; it never rewrites desktop preferences.
  if(open)for(const other of Object.keys(panelNames))if(other!==id)$('#'+other).classList.remove('open');
  p.classList.toggle('open',open);
 }else{preferences[id]=!open;persist();}
 sync();if(!open&&p.contains(document.activeElement))p.querySelector('[data-panel-restore]').focus();return true;
}
export function togglePanel(id){return showPanel(id,!isOpen(id));}
export function dismissDrawer(id){if(narrow()||maximized)return showPanel(id,false);return true;}
export function setMaximized(value){
 value=Boolean(value);if(value===maximized)return;
 const tools=$('#modeler-focus-tools');
 if(value){returnFocus=document.activeElement;for(const id of Object.keys(panelNames))$('#'+id).classList.remove('open');}
 else{for(const id of Object.keys(panelNames))$('#'+id).classList.remove('open');$('#modeler-command-menu').hidden=true;}
 maximized=value;consoleOpen=false;sync();
 if(value)tools.querySelector('button').focus();else (returnFocus?.isConnected?returnFocus:$('#scene-maximize')).focus();
}
function syncConsole(){
 const b=$('[data-action="toggle-console"]');if(!b)return;
 const collapsed=$('#studio').classList.contains('console-collapsed');
 b.setAttribute('aria-expanded',String(!collapsed));control(b,collapsed?'expand':'collapse',collapsed?'Rozwiń dziennik':'Zwiń dziennik');
}
function syncCommands(){
 const menu=$('#modeler-command-menu');menu.replaceChildren();
 const containers=['.top-actions','.commandbar'];
 for(const selector of containers)for(const group of $(selector)?.querySelectorAll('.ui-command-group')||[]){
  const section=document.createElement('section'),title=document.createElement('h3');title.textContent=group.getAttribute('aria-label')||'Narzędzia';section.append(title);
  for(const owner of group.querySelectorAll('button')){
   if(owner.dataset.action==='toggle-tree'||owner.dataset.action==='toggle-inspector')continue;
   const proxy=makeButton(owner.getAttribute('aria-label')||owner.textContent.trim(),()=>{
    // Recheck the real owner's admission/disabled state at activation time.
    if(owner.disabled||owner.closest('[inert]'))return;
    menu.hidden=true;$('#modeler-command-toggle').setAttribute('aria-expanded','false');owner.click();
   });proxy.disabled=owner.disabled;section.append(proxy);
  }
  if(section.children.length>1)menu.append(section);
 }
}

/* HTTP health, a listening port, a composer observation and inference are
   intentionally separate claims. Unknown/stale never become green. */
export function projectIndicators(runtime,debug){
 const rows=[{id:'http',name:'Studio',state:runtime||debug?'ok':'unknown',detail:'Odpowiedź HTTP Studio; nie jest dowodem wykonania misji.'}];
 for(const [id,name]of [['local_model','LOCAL'],['gateway','Gateway'],['mission_control','Misje']]){
  const service=runtime?.services?.[id],s=service?.status;
  rows.push({id,name,state:s==='CONNECTED'?'ok':s==='DISABLED'?'off':s==='UNAVAILABLE'?'error':'unknown',
   detail:name+': '+(s||'UNKNOWN')+'. Dostępność HTTP; nie potwierdza wyniku wnioskowania.'});
 }
 for(const [id,name]of [['ingress','Ingress'],['browser_bridge','Broker']]){
  const listening=debug?.runtime?.components?.[id]?.listening;
  rows.push({id,name,state:listening===true?'port':listening===false?'error':'unknown',detail:name+': '+(listening===true?'port nasłuchuje; protokół i wykonanie niepotwierdzone':listening===false?'brak nasłuchu':'brak obserwacji')});
 }
 const observed=debug?.runtime?.session?.session_observed;
 rows.push({id:'session',name:'Sesja',state:observed==='COMPOSER_OBSERVED'?'ok':observed==='AUTH_OR_UI_REQUIRED'?'error':'unknown',detail:'Sesja: '+(observed||'NOT_OBSERVED')+'. Widoczność edytora nie potwierdza odpowiedzi SaaS.'});
 const recorder=debug?.recorder;
 rows.push({id:'recorder',name:'Dziennik',state:recorder?.storage_error?'error':recorder?.enabled===true?'ok':recorder?.enabled===false?'off':'unknown',detail:'Rejestrator: '+(recorder?.storage_error|| (recorder?String(recorder.errors||0)+' błędów w zachowanym dzienniku':'brak obserwacji'))});
 const route=debug?.runtime;
 const ready=route?.status==='READY', blocked=route?.status==='BLOCKED';
 rows.push({id:'saas-route',name:'Most SaaS',state:ready?'port':blocked?'error':'unknown',
  label:ready?'dostępny lokalnie':blocked?'niedostępny':'niezweryfikowany',
  detail:ready?'Studio potwierdziło gotowość lokalnego mostu i sesji.':blocked?'Bieżąca blokada mostu: '+(route.reason||'brak kodu')+'.':'Brak bieżącej obserwacji mostu.'});
 rows.push({id:'saas',name:'SaaS E2E',...saasReplyIndicator()});
 return rows;
}
function paintIndicators(rows,{stale=false,at=null}={}){
 const host=$('#modeler-service-status');if(!host)return;
 for(const row of rows){
  const b=host.querySelector('[data-indicator="'+row.id+'"]'),state=stale?'unknown':row.state;
  const label=stale?labels.unknown:row.label||labels[state];
  b.dataset.status=state;b.querySelector('i').textContent=glyphs[state];b.querySelector('small').textContent=label;
  const description=row.detail+(stale?' Odczyt nieaktualny.':'')+(at?' Odczyt: '+new Date(at).toLocaleTimeString('pl-PL')+'.':'');
  b.title=description;b.setAttribute('aria-label',row.name+': '+label+'. '+description);
 }
 if(rows.length>1)host.dataset.currentness=stale?'STALE':at?'OBSERVED':'NOT_OBSERVED';
}
async function readProjection(path){
 const abort=new AbortController(),deadline=setTimeout(()=>abort.abort(),9000);
 try{
  if(!projectionToken){const response=await fetch('/api/state',{signal:abort.signal});if(!response.ok)throw Error('STATE_UNAVAILABLE');projectionToken=(await response.json()).token;}
  const response=await fetch(path,{headers:{'X-Lion-Token':projectionToken||''},signal:abort.signal});
  if(response.status===403)projectionToken=null;
  if(!response.ok)throw Error('HTTP_'+response.status);return await response.json();
 }
 finally{clearTimeout(deadline);}
}
async function refreshIndicators(){
 if(polling||document.hidden)return;
 // Do not compete with initial catalog hydration or an operator transaction.
 if(!window.LionStudio?.state?.project||window.LionStudio.state.busy){clearTimeout(timer);timer=setTimeout(refreshIndicators,750);return;}
 polling=true;const epoch=++diagnosticEpoch;
 try{
  const data=await Promise.allSettled([readProjection('/api/runtime/status?refresh=1'),readProjection('/api/debug/report')]);
  if(epoch!==diagnosticEpoch)return;
  const [runtime,debug]=data.map(item=>item.status==='fulfilled'?item.value:null);
  paintIndicators(projectIndicators(runtime,debug),{at:Date.now()});
 }finally{polling=false;clearTimeout(timer);timer=setTimeout(refreshIndicators,30000);}
}
function mount(){
 const studio=$('#studio');if(!studio||$('#modeler-focus-tools'))return;
 try{const p=JSON.parse(localStorage.getItem(storageKey));for(const id of Object.keys(panelNames))if(typeof p?.[id]==='boolean')preferences[id]=p[id];}catch{/* Invalid presentation data is ignored. */}
 for(const id of Object.keys(panelNames)){
  const p=$('#'+id),heading=document.createElement('header');heading.className='modeler-panel-heading';
  const h=document.createElement('h2');h.textContent=panelNames[id];heading.append(h);
  const collapse=makeButton('',()=>togglePanel(id),{'data-panel-collapse':id,'aria-controls':id+'-body'});heading.append(collapse);
  const rail=makeButton('',()=>showPanel(id,true),{'data-panel-restore':id,'aria-controls':id+'-body','aria-label':'Rozwiń: '+panelNames[id]});
  rail.className='modeler-panel-rail';const icon=document.createElement('span');icon.textContent=id==='inspector'?'◇':'☷';icon.setAttribute('aria-hidden','true');const caption=document.createElement('span');caption.textContent=id==='inspector'?'Artefakt':'Projekt · Pliki';rail.append(icon,caption);
  // Keep existing editor/tree nodes and every listener; this wrapper is never rebuilt.
  const body=document.createElement('div');body.className='modeler-panel-content';body.id=id+'-body';while(p.firstChild)body.append(p.firstChild);
  p.append(rail,heading,body);
 }
 const services=document.createElement('section');services.id='modeler-service-status';services.setAttribute('aria-label','Wskaźniki środowiska. Wybierz wskaźnik, aby otworzyć diagnostykę.');
 for(const row of projectIndicators(null,null)){
  const b=makeButton('',()=>window.LionDiagnostics?.open(),{'data-indicator':row.id,'aria-haspopup':'dialog','aria-controls':'studio-diagnostics'});
  const icon=document.createElement('i'),name=document.createElement('span'),state=document.createElement('small');icon.setAttribute('aria-hidden','true');name.textContent=row.name;b.append(icon,name,state);services.append(b);
 }
 $('#sidebar-body').prepend(services);paintIndicators(projectIndicators(null,null));
 window.addEventListener('lion:saas-indicator',()=>paintIndicators([{id:'saas',name:'SaaS E2E',...saasReplyIndicator()}],{stale:document.hidden}));
 // Remove the static caption; it never represented actual model availability.
 $('.scene-top .mode-label')?.remove();
 const max=makeButton('',()=>setMaximized(!maximized),{id:'scene-maximize','aria-controls':'canvas-wrap','aria-pressed':'false'});$('.scene-top').append(max);
 const tools=document.createElement('section');tools.id='modeler-focus-tools';tools.hidden=true;tools.setAttribute('aria-label','Manipulator ukrytych narzędzi modelera');
 tools.append(makeButton('Artefakt',()=>togglePanel('inspector'),{'data-focus-panel':'inspector','aria-controls':'inspector'}),
  makeButton('Struktura',()=>{showPanel('sidebar');$('#se-tab-structure')?.click();},{'data-focus-panel':'sidebar','aria-controls':'sidebar'}),
  makeButton('Pliki',()=>{showPanel('sidebar');$('#se-tab-files')?.click();},{'aria-controls':'sidebar'}),
  makeButton('Dziennik',()=>{consoleOpen=!consoleOpen;if(consoleOpen)studio.classList.remove('console-collapsed');sync();},{'data-focus-console':'','aria-controls':'console'}),
  makeButton('Manual',()=>$('#communication-devices-button')?.click()),makeButton('Autonomy',()=>$('#control-deck-button')?.click()),
  makeButton('Narzędzia',()=>{const menu=$('#modeler-command-menu');if(menu.hidden)syncCommands();menu.hidden=!menu.hidden;$('#modeler-command-toggle').setAttribute('aria-expanded',String(!menu.hidden));},{id:'modeler-command-toggle','aria-expanded':'false','aria-controls':'modeler-command-menu'}),
  makeButton('',()=>setMaximized(false),{'data-focus-restore':'','aria-label':'Przywróć układ modelera (Esc)'}));
 control(tools.querySelector('[data-focus-restore]'),'restore','Przywróć układ modelera (Esc)');
 const menu=document.createElement('div');menu.id='modeler-command-menu';menu.hidden=true;menu.setAttribute('aria-label','Polecenia modelera');tools.append(menu);$('#canvas-wrap').append(tools);
 studio.dataset.modelerLayout='v1';
 // The two obsolete title/label rows are one compact scene toolbar. Navigation
 // controls move to the explorer without changing their live owner or handlers.
 const nav=$('#architecture-navigation');if(nav)$('#sidebar-body').insertBefore(nav,$('#sidebar-body').querySelector('.se-sidebar-tabs'));
 $('.sidebar .panel-heading')?.remove();
 studio.addEventListener('click',event=>{if(event.target.closest('[data-action="toggle-console"]'))requestAnimationFrame(()=>{
  if(maximized&&studio.classList.contains('console-collapsed')){consoleOpen=false;sync();}else syncConsole();
 });});
 window.addEventListener('resize',()=>{for(const id of Object.keys(panelNames))$('#'+id).classList.remove('open');sync();});
 window.addEventListener('keydown',event=>{
  if(event.key!=='Escape'||event.defaultPrevented||document.querySelector('dialog[open]')||window.LionUIInspection?.state.enabled)return;
  if(window.LionStudio?.scene?.pointer)return; // A transform cancels before the layout exits.
  const handled=()=>{event.preventDefault();event.stopImmediatePropagation();};
  if(!$('#modeler-command-menu').hidden){$('#modeler-command-menu').hidden=true;$('#modeler-command-toggle').setAttribute('aria-expanded','false');handled();return;}
  const drawer=['inspector','sidebar'].find(id=>$('#'+id).classList.contains('open'));
  if(drawer){showPanel(drawer,false);handled();$('#scene').focus();return;}
  if(maximized){setMaximized(false);handled();}
 },true);
 document.addEventListener('visibilitychange',()=>{if(document.hidden){diagnosticEpoch++;paintIndicators(projectIndicators(null,null),{stale:true});clearTimeout(timer);}else refreshIndicators();});
 window.addEventListener('lion:statechange',()=>{if(!timer&&!polling)refreshIndicators();},{once:true});
 sync();if(window.LionStudio)refreshIndicators();
 window.LionModelerLayout=Object.freeze({showPanel,togglePanel,dismissDrawer,setMaximized,refreshIndicators,
  saasObservation:Object.freeze({start:startSaasObservation,read:observeSaasTimeline,clear:clearSaasObservation}),get maximized(){return maximized;},get preferences(){return {...preferences};}});
}
if(typeof document!=='undefined'){if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();}
