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
function incidentScope(snapshot,row,incident) {
 const when=Date.parse(incident.at), start=Date.parse(snapshot?.started_at), finish=Date.parse(snapshot?.finished_at);
 if(Number.isFinite(when)&&when<start)return 'prior';
 const proof=row?.evidence||{};
 if(row?.id==='saas_e2e'&&row.status==='PASS'&&proof.challenge_matched&&proof.transport_state==='DELIVERED'
    &&proof.request_id&&incident.request_id){
  if(incident.request_id!==proof.request_id&&incident.request_id!==proof.hub_request_id){
   if(!incident.request_id.startsWith('studio-hmk-')||proof.hub_request_id)return 'other';
  }else if(Number.isFinite(when)&&when<=Date.parse(proof.delivered_at))return 'before';
 }
 if(Number.isFinite(when)&&when>finish)return 'after';
 if(Number.isFinite(when)&&when>=start)return 'during';
 return 'unknown';
}
const incidentLabels={prior:'zarejestrowano przed testem', during:'błąd żądania w trakcie testu',
 after:'błąd żądania po teście',unknown:'błąd żądania · czas nieustalony',
 other:'błąd innego żądania',before:'błąd przed dostarczeniem'};
const currentIncident=scope=>['during','after','unknown'].includes(scope);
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
 const startup=sidebar.querySelector('#startup-status'),caption=startup.querySelector('#startup-caption'),
  detail=startup.querySelector('#startup-detail'),progress=startup.querySelector('#startup-progress'),
  retry=startup.querySelector('#startup-retry'),diagnostics=startup.querySelector('#startup-diagnostics');
 diagnostics.hidden=false;
 diagnostics.addEventListener('click',()=>open());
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
  sessionRead=null,lastSessionRun=null,sessionRenewed=false,consentedRun=null,connection=null,lastActivity=0,activityPending=false,historyRequest=0,eventRequest=0,notice='';
 let projectError='',canGoBack=false,readFailed=false;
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
 async function session(){
  if(!sessionRead)sessionRead=(async()=>{
   const abort=new AbortController(),deadline=setTimeout(()=>abort.abort(),12000);
   try{
    const reply=await fetch('/api/supervision/session',{signal:abort.signal,cache:'no-store',redirect:'error'});
    if(!reply.ok)throw Error('Nie można odczytać sesji Studio.');
    const value=(await reply.json()).token;
    if(!value)throw Error('Brak tokenu sesji Studio.');
    token=value;return value;
   }finally{clearTimeout(deadline);}
  })().finally(()=>{sessionRead=null;});
  return sessionRead;
 }
 async function request(path,body,protectedRead=false) {
  const write=body!==undefined,abort=new AbortController(),deadline=setTimeout(()=>abort.abort(),12000);
  try{
   for(let attempt=0;attempt<2;attempt++){
    const used=(protectedRead||write)?token||await session():token;
    const response=await fetch(path,{signal:abort.signal,cache:'no-store',redirect:'error',
     method:write?'POST':'GET',headers:{...(used?{'X-Lion-Token':used}:{}),...(write?{'Content-Type':'application/json'}:{})},
     body:write?JSON.stringify(body):undefined});
    const result=await response.json().catch(()=>({}));
    if(response.ok)return result;
    const stale=response.status===403&&['DEBUG_SESSION_TOKEN_REQUIRED','Brak tokenu sesji. Odśwież Studio.'].includes(result.error);
    if(stale){
     if(token===used)token=null;
     feed=null;lastActivity=0;sessionRenewed=true;
     if(!write&&protectedRead&&attempt===0)continue;
     if(write)throw Error('Sesja Studio zmieniła się. Sprawdź bieżący wynik przed kolejną decyzją.');
    }
    throw Error(result.error||'HTTP '+response.status);
   }
  }finally{clearTimeout(deadline);}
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
  if(snapshot.state==='TESTING'){
   const running=rows.find(c=>c.status==='RUNNING'), missing=rows.filter(c=>['UNKNOWN','FAIL'].includes(c.status));
   const phase=running?'trwa test '+(names[running.id]||running.id):
    snapshot.analysis?.status==='RUNNING'?'trwa analiza LOCAL':'przygotowanie lub zapis wyników';
   const unresolved=missing.map(c=>(names[c.id]||c.id)+' · '+statusLabel(c)).join(', ');
   return ['Test startowy',passed+'/'+rows.length,phase,unresolved,'praca wstrzymana'].filter(Boolean).join(' · ');
  }
  const blockers=rows.filter(c=>c.status!=='PASS').map(c=>names[c.id]||c.id);
  const scope=blockers.slice(0,2).join(', ')+(blockers.length>2?' +'+(blockers.length-2):'');
  return 'Praca wstrzymana · '+passed+'/'+rows.length+(scope?' · '+scope:'');
 }
 function showStartup() {
  const phase=studio.dataset.projectLoad, rows=snapshot?.components||[];
  const passed=rows.filter(c=>c.status==='PASS').length;
  const count=rows.length?passed+'/'+rows.length+' testów potwierdzonych':'';
  let heading='Łączenie ze Studiem',message='Odczyt stanu testów startowych…',working=true;
  if(snapshot?.state==='READY'){
   working=phase!=='error';
   heading=working?'Wczytywanie projektu':'Nie udało się otworzyć projektu';
   message=working?'Otwieranie sceny i struktury projektu…':projectError;
  }else if(snapshot?.state==='BLOCKED'){
   working=false;heading='Praca wstrzymana';
   const causes=rows.filter(row=>row.status!=='PASS').map(row=>(names[row.id]||row.id)+' · '+statusLabel(row));
   message=[count,...causes].filter(Boolean).join(' · ')||'Sprawdź przyczynę w diagnostyce.';
  }else if(snapshot?.state==='TESTING'){
   heading='Testy startowe';
   const running=rows.find(row=>row.status==='RUNNING');
   const stage=running?'Trwa test '+(names[running.id]||running.id):
    snapshot.analysis?.status==='RUNNING'?'Trwa analiza LOCAL':'Przygotowanie lub zapis wyników';
   message=[count,stage].filter(Boolean).join(' · ');
  }else if(readFailed){
   working=false;heading='Brak odczytu nadzoru';message='Studio ponowi połączenie z lokalnym serwerem.';
  }
  startup.dataset.phase=working?'working':'paused';
  update(caption,heading);update(detail,message);
  progress.hidden=!rows.length||snapshot.state==='READY';
  if(rows.length){progress.max=rows.length;progress.value=passed;}
  retry.hidden=snapshot?.state!=='READY'||phase!=='error';
  startup.querySelector('#startup-previous').hidden=retry.hidden||!canGoBack;
 }
 function gate() {
  const next=snapshot?.state||'UNKNOWN',prev=studio.dataset.supervision;
  const focused=next!=='READY'||studio.dataset.projectLoad!=='ready';
  const changed=focused!==studio.hasAttribute('data-startup-focus');
  studio.dataset.supervision=next;
  studio.toggleAttribute('data-startup-focus',focused);
  studio.inert=!focused&&document.body.classList.contains('busy');
  for(const n of studio.querySelectorAll(':scope > .topbar,:scope > .commandbar,:scope > .workspace,:scope > .console,:scope > .inspector,:scope > .statusbar'))
   n.inert=focused;
  sidebar.inert=false;
  startup.hidden=!focused;
  if(focused)showStartup();
  if(changed||prev!==next)onGateChange();
  if(prev!==next&&next==='READY')window.dispatchEvent(new Event('lion:supervision-ready'));
 }
 window.addEventListener('lion:project-load',event=>{
  projectError=event.detail.error;canGoBack=event.detail.canGoBack;gate();
 });
 function render() {
  gate(); const message=summary();
  update(toggle,message); toggle.title='Otwórz diagnostykę nadzoru';
  for(const row of snapshot?.components||[])register(row.id,names[row.id]||row.id);
  for(const [id,{b,glyph,status,name}] of buttons) {
   const row=snapshot?.components.find(c=>c.id===id),v=row?.status||'UNKNOWN';
   const issues=(feed?.incidents||[]).filter(i=>i.component_id===id);
   const incident=issues.find(i=>currentIncident(incidentScope(snapshot,row,i))) || issues[0];
   const scope=incident&&incidentScope(snapshot,row,incident);
   const requestAlert=currentIncident(scope),alarm=requestAlert&&(v!=='PASS'||id==='saas_e2e');
   const incidentTime=incident?.at?new Date(incident.at).toLocaleTimeString('pl-PL'):'';
   b.dataset.status=v; b.toggleAttribute('data-incident',alarm);b.toggleAttribute('data-request-incident',requestAlert);
   update(glyph,alarm?'!':verdict(v)[0]); update(status,statusLabel(row)+(incident&&scope!=='prior'?' · '+[incidentLabels[scope],incidentTime].filter(Boolean).join(' '):''));
   b.title=[name,statusLabel(row),row?.summary,incident && incidentLabels[scope],incident?.code,
    incident?.request_id,incident?.at && stamp(incident.at)].filter(Boolean).join(' · ');
   b.setAttribute('aria-label',b.title+'. Otwórz diagnostykę.');
  }
  showFollowUp();
  if(!modal.open)return;
  update(state,notice?message+' · '+notice:message);
  update(info,[snapshot?.run_id,stamp(snapshot?.started_at),snapshot?.error_code].filter(Boolean).join(' · '));
  retest.disabled=retesting||!snapshot||snapshot.state==='TESTING'; saasTest.disabled=retest.disabled;
  prefs.hidden=selected!=='saas_e2e';
  const rows=snapshot?.components||[], targets=selected?rows.filter(c=>c.id===selected):rows;
  const items=[];
  for(const row of targets) {
   const article=el('article'),heading=el('strong',(names[row.id]||row.id)+' · '+statusLabel(row));
   article.append(heading,el('p',row.summary || 'Oczekiwanie na wynik.'));
   if(row.id==='saas_e2e'&&row.status==='RUNNING'){
    article.append(el('p',consentedRun===snapshot?.run_id?'Przyjęto zgodę operatora. Trwa próba transportu i odczytu odpowiedzi.':
      'Trwa kontrola transportu i odczytu odpowiedzi. Szczegóły wysłania pojawią się wraz z dowodem.'));
   }
   if(row.id==='saas_e2e'&&row.status==='PASS'&&row.evidence?.challenge_matched&&row.evidence?.transport_state==='DELIVERED'){
    article.append(el('p','Wysłanie i odbiór próby potwierdzone'+(row.evidence.delivered_at?' · '+stamp(row.evidence.delivered_at):'')+'.'));
   }
   if(selected) {
    if(row.duration_ms!=null) article.append(el('small','Czas testu '+row.duration_ms+' ms'));
    if(row.evidence && Object.keys(row.evidence).length) article.append(el('pre',json(row.evidence)));
   }
   items.push(article);
  }
  const newDetail=JSON.stringify([selected,targets,consentedRun,snapshot?.run_id]);
  if(detailView!==newDetail){report.replaceChildren(...items);detailView=newDetail;}
  report.className=selected?'supervision-detail':'supervision-overview';
  const recent=(feed?.incidents||[]).filter(i=>!selected||i.component_id===selected);
  const traces=[el('h3','Błędy żądań w dzienniku procesu')];
  for(const i of recent) {
   const scope=incidentScope(snapshot,rows.find(r=>r.id===i.component_id),i);
   const d=el('details'), label=[names[i.component_id]||i.component_id||'Studio',i.code||i.event,
    incidentLabels[scope],stamp(i.at)].filter(Boolean).join(' · ');
   d.append(el('summary',label),el('pre',json({request_id:i.request_id,provider_route:i.provider_route,
    trace_id:i.trace_id,operation:i.operation,events:i.events})));
   if(currentIncident(scope))d.append(el('p','Usunięcie błędu tego żądania nie zostało potwierdzone w tym śladzie.'));
   if(/^[a-f0-9]{32}$/.test(i.trace_id||'')){
    const evidence=el('pre'), read=button('Odczytaj ślad HTTP',async()=>{
     read.disabled=true;
     try{
      const data=await request('/api/debug/events?'+new URLSearchParams({trace_id:i.trace_id,limit:'40'}),undefined,true);
      const events=(data.items||[]).filter(e=>e.details?.route).map(e=>[e.at,e.details.method,e.details.route,e.details.http_status,e.event].filter(Boolean).join(' · '));
      update(evidence,events.join('\n')||'Brak ścieżki HTTP w tym śladzie.');
     }catch(error){update(evidence,error.message);}finally{read.disabled=false;}
    });
    d.append(read,evidence);
   }
   traces.push(d);
  }
  if(!recent.length)traces.push(el('p',feed?.status==='OBSERVED'?'Brak zarejestrowanych incydentów w odczytanym okresie.':feed?.status==='PAUSED'?'Rejestrator jest wstrzymany.':'Brak odczytu rejestratora.'));
  const proof=rows.find(r=>r.id==='saas_e2e');
  const fingerprint=JSON.stringify([selected,feed,proof?.status,proof?.evidence,snapshot?.run_id,snapshot?.started_at,snapshot?.finished_at]);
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
    snapshot=valid(value)?value:null;readFailed=!snapshot;
    if(snapshot?.run_id&&(lastSessionRun!==snapshot.run_id||sessionRenewed)){
     lastSessionRun=snapshot.run_id;sessionRenewed=false;
     window.dispatchEvent(new CustomEvent('lion:supervision-session',{detail:{run_id:snapshot.run_id,state:snapshot.state}}));
    }
    render();
    if(changed && modal.open && logs.open)void loadHistory();
   }
  } catch{if(version===requestVersion){snapshot=null;readFailed=true;render();}}
  finally{
   busy=false;
   if(!document.hidden && !retesting){void readActivity(); schedule(snapshot?.state==='TESTING'?1200:10000);}
  }
 }
 async function restart(external) {
  if(retesting||snapshot?.state==='TESTING')return;
  retesting=true; readFailed=false; ++requestVersion;clearTimeout(timer); notice='';snapshot=null;render();
  try{
   const result=await request('/api/supervision/'+(external?'saas-retest':'retest'),{});
   snapshot=valid(result)?result:null;
   if(external&&snapshot?.run_id)consentedRun=snapshot.run_id;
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
