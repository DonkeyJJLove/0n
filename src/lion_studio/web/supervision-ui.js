import {mountConnection} from './canonical-connection.js';

const names = {studio:'Studio', local:'LOCAL', gateway:'Gateway', missions:'Misje', ingress:'Ingress',
 broker:'Broker', session:'Sesja', journal:'Dziennik', saas_bridge:'Most SaaS', saas_e2e:'SaaS E2E'};
const verdicts = {
 PENDING:['·','w kolejce'], RUNNING:['◌','test w toku'], PASS:['✓','potwierdzono'],
 FAIL:['×','błąd'], UNKNOWN:['?','brak potwierdzenia'], DISABLED:['−','wyłączona']
};
function el(tag, text, cls) {
 const n=document.createElement(tag);
 if (text!==undefined) n.textContent=text;
 if (cls) n.className=cls;
 return n;
}
function button(label, fn) {
 const n=el('button',label);
 n.type='button';
 n.addEventListener('click',fn);
 return n;
}
function labelled(label, child) {
 const n=el('label',label);
 child.setAttribute('aria-label',label);
 n.append(child);
 return n;
}
function stamp(value) {
 const date=new Date(value);
 return value && Number.isFinite(date.getTime()) ? date.toLocaleString('pl-PL') : '—';
}
function verdict(status) { return verdicts[status] || verdicts.UNKNOWN; }
const saasFollowUp = {
 OPERATOR_DIAGNOSTIC_SEND_REQUIRED: {label:'oczekuje na zgodę', action:'Wyślij próbę do SaaS', send:true},
 EXACT_NO_ATTEMPT: {label:'próba niewysłana', action:'Wyślij próbę do SaaS', send:true},
 CHALLENGE_EXPIRED: {label:'próba wygasła', action:'Wyślij nową próbę do SaaS', send:true},
 AWAITING_EXACT_READBACK: {label:'oczekuje na odpowiedź', action:'Odczytaj odpowiedź SaaS', send:false}
};
function followUp(row) {
 return row?.id==='saas_e2e' && row.status==='UNKNOWN' ? saasFollowUp[row.evidence?.reason] : null;
}
function statusLabel(row) {
 return followUp(row)?.label || verdict(row?.status)[1];
}
function incidentScope(row, incident) {
 if(row?.id!=='saas_e2e' || row.status!=='PASS')return 'active';
 const proof=row.evidence || {};
 if(!proof.challenge_matched || proof.transport_state!=='DELIVERED' || !proof.request_id || !incident.request_id)return 'active';
 if(incident.request_id!==proof.request_id && incident.request_id!==proof.hub_request_id) {
  // Older receipts carry only the Studio request ID. The hub's alias may still refer to that request.
  return incident.request_id.startsWith('studio-hmk-') && !proof.hub_request_id ? 'active' : 'other';
 }
 const at=Date.parse(incident.at), delivery=Date.parse(proof.delivered_at);
 return Number.isFinite(at) && Number.isFinite(delivery) && at<delivery ? 'before' : 'active';
}
const incidentLabels={active:'incydent', other:'błąd innego żądania', before:'błąd przed dostarczeniem'};
function json(value) { return JSON.stringify(value,null,2); }
function update(node,value) { if(node.textContent!==value) node.textContent=value; }
function listOptions(select, entries, value) {
 const fragment=document.createDocumentFragment();
 for(const [id,title] of entries) {
  const option=el('option',title); option.value=id; fragment.append(option);
 }
 select.replaceChildren(fragment); select.value=value;
}
export function mountSupervision(sidebar,onGateChange) {
 const studio=document.querySelector('#studio'), toggle=document.querySelector('#supervision-toggle');
 const compact=el('section'); compact.id='modeler-service-status';
 compact.setAttribute('aria-label','Wyniki testów elementów Studio');
 sidebar.insertBefore(compact,sidebar.querySelector('.modeler-panel-content'));
 const modal=el('dialog',undefined,'debug-dialog'); modal.id='supervision-dialog';
 modal.dataset.lionComponent='ui:studio.supervision'; modal.setAttribute('aria-labelledby','supervision-title');
 const title=el('h2','Nadzór Studio'); title.id='supervision-title';
 const close=button('Zamknij',()=>modal.close()),header=el('header',undefined,'debug-head'); header.append(title,close);
 const prefs=el('fieldset',undefined,'supervision-prefs'), autoSaas=el('input'),prefStatus=el('span');
 autoSaas.type='checkbox';autoSaas.disabled=true;
 const prefLabel=el('label');prefLabel.append(autoSaas,document.createTextNode('Testuj SaaS E2E przy każdym starcie'));
 prefStatus.setAttribute('role','status');
 prefs.append(el('legend','Próba SaaS przy uruchomieniu'),prefLabel,el('small','Po włączeniu Studio wyśle jedną testową wiadomość w osobnej rozmowie przy każdym starcie.'),prefStatus);
 const state=el('p',undefined,'supervision-state'); state.setAttribute('role','status');
 const info=el('p',undefined,'supervision-meta'), component=el('select'),report=el('section'), activity=el('section');
 const analysis=el('details'), analysisBody=el('pre'); analysis.append(el('summary','Analiza modelu LOCAL'),analysisBody);
 const connections=el('div'), logs=el('details'), history=el('select'), logInfo=el('p'), events=el('pre');
 logs.append(el('summary','Lokalne dzienniki testów'),labelled('Przebieg',history),logInfo,events);
 const controls=el('div',undefined,'debug-controls');
 const retest=button('Powtórz testy',()=>restart(false));
 const saasTest=button('Wyślij próbę do SaaS i powtórz testy',()=>restart(true));
 saasTest.title='Tworzy osobną rozmowę diagnostyczną i wysyła jedną próbę bez treści projektu.';
 controls.append(retest,saasTest,button('Zgodność ze źródłami',()=>window.LionLiveSource?.open()),button('Ślady aplikacji',()=>window.LionDiagnostics?.open()));
 modal.append(header,state,controls,info,labelled('Element',component),report,prefs,activity,analysis,logs,connections);
 document.body.append(modal);
 let prefVersion=0,activityView='',detailView='';
 let snapshot=null,feed=null,selected='',timer,requestVersion=0,busy=false,retesting=false,token=null,
  connection=null,lastActivity=0,activityPending=false,historyRequest=0,eventRequest=0,notice='';
 const buttons=new Map();
 function register(id,name) {
  if(buttons.has(id))return;
  const b=button('',()=>open(id)), glyph=el('i'),label=el('span',name),status=el('small');
  glyph.setAttribute('aria-hidden','true'); b.dataset.indicator=id;
  b.setAttribute('aria-controls',modal.id); b.setAttribute('aria-haspopup','dialog');
  b.append(glyph,label,status); compact.append(b); buttons.set(id,{b,glyph,status,name});
  listOptions(component,[['','Wszystkie elementy'],...Array.from(buttons,([key,row])=>[key,row.name])],selected);
 }
 for(const [id,name] of Object.entries(names)) register(id,name);
 const actionLabel=el('span'), shortcut=button('',()=>{
  const action=followUp(snapshot?.components.find(row=>row.id==='saas_e2e'));
  if(snapshot?.state!=='BLOCKED'||!action)return;
  open('saas_e2e');
  void restart(action.send);
 });
 const arrow=el('i','→');arrow.setAttribute('aria-hidden','true');
 shortcut.append(arrow,actionLabel,el('small','i powtórz testy'));
 function showFollowUp() {
  const action=followUp(snapshot?.components.find(row=>row.id==='saas_e2e'));
  if(snapshot?.state!=='BLOCKED'||!action){shortcut.remove();return;}
  update(actionLabel,action.action);
  shortcut.title=action.send?saasTest.title:'Ponownie sprawdza istniejące żądanie diagnostyczne SaaS.';
  if(!shortcut.isConnected)compact.append(shortcut);
 }
 async function request(path,body,protectedRead=false) {
  const abort=new AbortController(), deadline=setTimeout(()=>abort.abort(),12000);
  try {
   if ((protectedRead||body!==undefined)&&!token) {
    const response=await fetch('/api/supervision/session',{signal:abort.signal,cache:'no-store'});
    if (!response.ok) throw Error('Nie można odczytać sesji Studio.');
    token=(await response.json()).token;
    if(!token) throw Error('Brak tokenu sesji Studio.');
   }
   const response=await fetch(path,{signal:abort.signal,cache:'no-store',redirect:'error',
    method:body===undefined?'GET':'POST',headers:{...(token?{'X-Lion-Token':token}:{}),
    ...(body===undefined?{}:{'Content-Type':'application/json'})},body:body===undefined?undefined:JSON.stringify(body)});
   if(response.status===403) token=null;
   if(!response.ok) throw Error((await response.json().catch(()=>({}))).error||'HTTP '+response.status);
   return await response.json();
  } finally {clearTimeout(deadline);}
 }
 function valid(s) {
  return ['READY','BLOCKED','TESTING'].includes(s?.state) && Array.isArray(s.components) &&
   (s.state!=='READY'||(typeof s.run_id==='string' && !!s.run_id &&
     s.components.length>0 && new Set(s.components.map(c=>c.id)).size===s.components.length &&
     s.components.every(c=>typeof c.id==='string' && c.status==='PASS')));
 }
 function summary() {
  const rows=snapshot?.components||[], passed=rows.filter(c=>c.status==='PASS').length;
  if(!snapshot) return 'Brak odczytu nadzoru · praca wstrzymana';
  if(snapshot.state==='READY') return 'Studio gotowe · '+passed+'/'+rows.length+' testów';
  if(snapshot.state==='TESTING') return 'Test startowy · '+passed+'/'+rows.length+' · praca wstrzymana';
  const blockers=rows.filter(c=>c.status!=='PASS').map(c=>names[c.id]||c.id);
  const scope=blockers.slice(0,2).join(', ')+(blockers.length>2?' +'+(blockers.length-2):'');
  return 'Praca wstrzymana · '+passed+'/'+rows.length+(scope?' · '+scope:'');
 }
 function gate() {
  const next=snapshot?.state||'UNKNOWN',prev=studio.dataset.supervision;
  studio.dataset.supervision=next;
  // Only inspection and supervised recovery are reachable while the work surfaces are frozen.
  for(const n of studio.querySelectorAll(':scope > .topbar,:scope > .commandbar,:scope > .workspace,:scope > .console,:scope > .inspector'))
   n.inert=next!=='READY';
  sidebar.inert=false;
  if(prev!==next) {
   onGateChange();
   if(next==='READY') window.dispatchEvent(new Event('lion:supervision-ready'));
  }
 }
 function render() {
  gate(); const message=summary();
  update(toggle,message); toggle.title='Otwórz diagnostykę nadzoru';
  for(const row of snapshot?.components||[])register(row.id,names[row.id]||row.id);
  for(const [id,{b,glyph,status,name}] of buttons) {
   const row=snapshot?.components.find(c=>c.id===id),v=row?.status||'UNKNOWN';
   const issues=(feed?.incidents||[]).filter(i=>i.component_id===id);
   const incident=issues.find(i=>incidentScope(row,i)==='active') || issues[0];
   const scope=incident && incidentScope(row,incident), alarm=scope==='active';
   b.dataset.status=v; b.toggleAttribute('data-incident',alarm);
   update(glyph,alarm?'!':verdict(v)[0]); update(status,statusLabel(row)+(incident?' · '+incidentLabels[scope]:''));
   b.title=[name,statusLabel(row),row?.summary,incident && incidentLabels[scope],incident?.code,
    incident?.request_id,incident?.at && stamp(incident.at)].filter(Boolean).join(' · ');
   b.setAttribute('aria-label',b.title+'. Otwórz diagnostykę.');
  }
  showFollowUp();
  if(!modal.open)return;
  update(state,notice?message+' · '+notice:message);
  update(info,[snapshot?.run_id,stamp(snapshot?.started_at),snapshot?.error_code].filter(Boolean).join(' · '));
  retest.disabled=retesting||snapshot?.state==='TESTING'; saasTest.disabled=retest.disabled;
  prefs.hidden=selected!=='saas_e2e';
  const rows=snapshot?.components||[], targets=selected?rows.filter(c=>c.id===selected):rows;
  const items=[];
  for(const row of targets) {
   const article=el('article'),heading=el('strong',(names[row.id]||row.id)+' · '+statusLabel(row));
   article.append(heading,el('p',row.summary || 'Oczekiwanie na wynik.'));
   if(selected) {
    if(row.duration_ms!=null) article.append(el('small','Czas testu '+row.duration_ms+' ms'));
    if(row.evidence && Object.keys(row.evidence).length) article.append(el('pre',json(row.evidence)));
   }
   items.push(article);
  }
  const newDetail=JSON.stringify([selected,targets]);
  if(detailView!==newDetail){report.replaceChildren(...items);detailView=newDetail;}
  report.className=selected?'supervision-detail':'supervision-overview';
  const recent=(feed?.incidents||[]).filter(i=>!selected||i.component_id===selected);
  const traces=[el('h3','Ostatnie incydenty')];
  for(const i of recent) {
   const scope=incidentScope(rows.find(r=>r.id===i.component_id),i);
   const d=el('details'), label=[names[i.component_id]||i.component_id||'Studio',i.code||i.event,
    scope!=='active' && incidentLabels[scope],stamp(i.at)].filter(Boolean).join(' · ');
   d.append(el('summary',label),el('pre',json({request_id:i.request_id,provider_route:i.provider_route,
    trace_id:i.trace_id,operation:i.operation,events:i.events})));
   traces.push(d);
  }
  if(!recent.length)traces.push(el('p',feed?.status==='OBSERVED'?'Brak zarejestrowanych incydentów w odczytanym okresie.':feed?.status==='PAUSED'?'Rejestrator jest wstrzymany.':'Brak odczytu rejestratora.'));
  const proof=rows.find(r=>r.id==='saas_e2e');
  const fingerprint=JSON.stringify([selected,feed,proof?.status,proof?.evidence]);
  if(activityView!==fingerprint){activity.replaceChildren(...traces);activityView=fingerprint;}
  const a=snapshot?.analysis;
  update(analysisBody,a ? [verdict(a.status)[1],a.summary,json(a.evidence||{})].filter(Boolean).join('\n') : 'Brak analizy.');
 }
 async function loadEvents() {
  const n=++eventRequest,id=history.value;
  events.textContent='';
  if(!id)return;
  update(logInfo,id===snapshot?.run_id?snapshot.log_file||'':id);
  try {
   const result=await request('/api/supervision/events?run_id='+encodeURIComponent(id),undefined,true);
   if(n===eventRequest)update(events,(result.events||[]).map(e=>json(e)).join('\n\n')||'Brak wpisów.');
  } catch(e){if(n===eventRequest)update(events,'Odczyt dziennika nie powiódł się. '+e.message);}
 }
 async function loadHistory() {
  const n=++historyRequest;
  try {
   const out=await request('/api/supervision/history',undefined,true);
   if(n!==historyRequest)return;
   const opts=(out.runs||[]).map(r=>[r.run_id,stamp(r.started_at)+' · '+r.state+' · '+r.run_id]);
   if(snapshot?.run_id&&!opts.some(([id])=>id===snapshot.run_id))opts.unshift([snapshot.run_id,'Bieżący test']);
   const prev=history.value;
   listOptions(history,opts,opts.some(([id])=>id===prev)?prev:opts[0]?.[0]||'');
   await loadEvents();
  } catch(e){if(n===historyRequest)update(events,'Odczyt historii nie powiódł się. '+e.message);}
 }
 async function readActivity(force=false) {
  if(activityPending||(!force && (Date.now()-lastActivity<10000 || (!modal.open&&!compact.getClientRects().length))))return;
  activityPending=true;lastActivity=Date.now();
  try {feed=await request('/api/supervision/activity',undefined,true);}
  catch{feed=null;}finally{activityPending=false;render();}
 }
 function schedule(delay) {
  clearTimeout(timer);
  if(!document.hidden)timer=setTimeout(refresh,delay);
 }
 async function refresh() {
  if(busy||retesting||document.hidden)return;
  busy=true; const version=requestVersion;
  try {
   const value=await request('/api/supervision',undefined,true);
   if(version===requestVersion){
    const changed=snapshot?.run_id!==value?.run_id || snapshot?.state!==value?.state;
    snapshot=valid(value)?value:null;render();
    if(changed && modal.open && logs.open)void loadHistory();
   }
  } catch{if(version===requestVersion){snapshot=null;render();}}
  finally{
   busy=false;
   if(!document.hidden && !retesting){void readActivity(); schedule(snapshot?.state==='TESTING'?1200:10000);}
  }
 }
 async function restart(external) {
  if(retesting||snapshot?.state==='TESTING')return;
  retesting=true; ++requestVersion;clearTimeout(timer); notice='';snapshot=null;render();
  try{
   const result=await request('/api/supervision/'+(external?'saas-retest':'retest'),{});
   snapshot=valid(result)?result:null;
  }catch(e){notice='Brak potwierdzenia uruchomienia testu. '+e.message;}
  finally{retesting=false;render(); if(logs.open)void loadHistory();schedule(250);}
 }
 async function preference(write) {
  const version=++prefVersion;
  autoSaas.disabled=true;
  const before=autoSaas.checked;
  try {
   const result=await request('/api/supervision/preferences',write===undefined?undefined:{auto_saas:write},true);
   if(version!==prefVersion)return;
   if(typeof result.auto_saas!=='boolean')throw Error('Niepoprawna odpowiedź Studio.');
   autoSaas.checked=result.auto_saas;
   autoSaas.disabled=false;
   update(prefStatus,write===undefined?'':'Zapisano ustawienie.');
  } catch(e) {
   if(version!==prefVersion)return;
   if(write!==undefined)autoSaas.checked=!before;
   update(prefStatus,'Brak potwierdzenia ustawienia. '+e.message);
  }
 }
 autoSaas.addEventListener('change',()=>preference(autoSaas.checked));
 function open(id='') {
  selected=id; component.value=id; notice='';
  if(!modal.open)modal.showModal();
  render(); void readActivity(true); if(id==='saas_e2e')void preference();
 }
 toggle.addEventListener('click',()=>open());
 component.addEventListener('change',()=>{selected=component.value;render();if(selected==='saas_e2e')void preference();});
 history.addEventListener('change',loadEvents);
 logs.addEventListener('toggle',()=>{if(logs.open)void loadHistory();});
 const setup=el('details'), setupHeader=el('summary','Sprawdź lub uruchom połączenie SaaS / LOCAL');
 setup.append(setupHeader,connections); modal.append(setup);
 setup.addEventListener('toggle',()=>{if(setup.open&&!connection){connection=mountConnection(connections);connection.open();}});
 modal.addEventListener('close',()=>{if(connection){connection.destroy();connection=null;}setup.open=false;});
 document.addEventListener('visibilitychange',()=>{
  clearTimeout(timer);++requestVersion;
  if(!document.hidden){snapshot=null;render();void refresh();}
 });
 render();void refresh();
 return {refresh};
}
