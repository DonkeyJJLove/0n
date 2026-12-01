/* One catalog binds semantic components to client-reported DOM instances.
 * Read, locate and scene projection never invoke a model or edit an operator project. */
const $ = selector => document.querySelector(selector);
const copy = value => structuredClone(value);
const pretty = value => JSON.stringify(value, null, 2);
const sessionId = 'ui-session:' + crypto.randomUUID();
const mountEpoch = String(Date.now());
let catalog = [], catalogPacket = null, observationTimer = null, observer = null, observing = false;
let scanQueued = false, helpToken = 0, projectionToken = 0, helpState = null, suspended = null, lastReport = null;
let inspectionOperation = 0;
let reportEpoch = 0, acknowledgedEpoch = -1, observedRun = null, catalogLoading = false;
const mounts = new Map();
const hostIds = new WeakMap();
const subjectBindings = new WeakMap();

const byId = id => catalog.find(item => item.component_id === id);
const api = (path, body) => window.LionStudio.apiWorkbench(path, body);
const readHelp = (operation,ref,context) => context?.project ? api('/api/help/'+operation,{ref,context}) : api('/api/help/'+operation+'?'+query({ref,context}));
const query = value => new URLSearchParams(Object.entries(value).filter(([,v]) => v !== undefined).map(([k,v]) => [k,typeof v === 'string' ? v : JSON.stringify(v)])).toString();
function el(tag, text, attrs={}) {
  const node=document.createElement(tag);
  if(text!==undefined && text!==null)node.textContent=String(text);
  for(const [key,value] of Object.entries(attrs))if(value!==undefined && value!==false && value!==null){if(key==='class')node.className=value;else node.setAttribute(key,value===true?'':String(value));}
  return node;
}
function button(text, action, attrs={}) {
  const node=el('button',text,{type:'button',...attrs});
  node.addEventListener('pointerdown',event=>event.stopPropagation());
  node.addEventListener('mousedown',event=>event.stopPropagation());
  node.addEventListener('keydown',event=>event.stopPropagation());
  node.addEventListener('click',async event=>{event.preventDefault();event.stopPropagation();const prior=node.disabled;node.disabled=true;try{await action();}catch(error){message(error.message,true);}finally{node.disabled=prior;}});
  return node;
}
function message(text,error=false){const host=($('#self-help-dialog')?.open?$('#self-help-status'):null)||$('#status-message');if(host){host.textContent=text;host.dataset.error=String(error);}}
function pendingInspection(text){
  let host=$('#self-operation-status');
  if(!host){host=el('div',null,{id:'self-operation-status',class:'self-operation-status',role:'status','aria-live':'polite'});document.body.append(host);}
  host.setAttribute('aria-busy',String(Boolean(text)));host.hidden=!text;
  host.replaceChildren();if(text)host.append(el('span',null,{class:'self-loader','aria-hidden':'true'}),el('span',text));
}
function detail(title,value,open=false){const box=el('details',null,{open});box.append(el('summary',title),el('pre',typeof value==='string'?value:pretty(value)));return box;}
function visible(host){if(!host?.isConnected || host.closest('[hidden]'))return false;const d=host.closest('dialog');if(d && !d.open)return false;return host.getClientRects().length>0 && getComputedStyle(host).visibility!=='hidden';}
function contextFor(mount){
  const st=window.LionStudio?.state||{}, p=st.project;
  const recordHost=mount?.host?.closest('[data-lion-record-id]')||mount?.host?.querySelector('[data-lion-record-id]');
  return {project_id:p?.project_id||'NO_PROJECT',...(p?{project_revision:p.revision}:{}),session_id:sessionId,
    ...(mount?{instance_ref:mount.instance_id||null,mount_id:mount.mount_id,mount_epoch:mountEpoch}:{}),
    ...(recordHost?{record_ref:{kind:recordHost.dataset.lionRecordKind,id:recordHost.dataset.lionRecordId}}:{})};
}
function inspectionTargets(node){
  if(!(node instanceof Element))return [];
  return [...mounts.values()].filter(m=>m.mounted&&m.host?.isConnected&&m.host.contains(node)&&visible(m.host))
    .sort((a,b)=>a.host===b.host?Number(b.component_id===b.host.dataset.lionComponent)-Number(a.component_id===a.host.dataset.lionComponent):a.host.contains(b.host)?1:-1)
    .map(m=>({component_id:m.component_id,name:byId(m.component_id)?.name||m.component_id,
      definition_revision:byId(m.component_id)?.definition_revision,host:m.host,mount:m}));
}
function pinInspectionTarget(node,componentId,part){
  const target=inspectionTargets(node).find(t=>t.component_id===componentId);
  if(!target)throw Error('Brak bieżącego powiązania elementu z definicją UI.');
  const item=byId(componentId),mount=target.mount,projectPin=JSON.stringify(window.LionStudio?.state?.project);
  const ref={kind:'UI_COMPONENT',id:componentId,revision:item.definition_revision};
  const element={component_id:componentId,definition_revision:item.definition_revision,
    mount_id:mount.mount_id,mount_epoch:mountEpoch,tag:part.tag,locator:part.locator,
    ...(part.role?{role:part.role}:{}),...(part.label?{label:part.label}:{}),basis:'CLIENT_REPORTED_UI_ELEMENT'};
  const current=()=>node.isConnected&&mount.mounted&&mount.host?.contains(node)&&visible(node)
    &&projectPin===JSON.stringify(window.LionStudio?.state?.project)&&item.definition_revision===byId(componentId)?.definition_revision;
  async function context(){
    if(!current())throw Error('Kontekst wskazanego elementu zmienił się. Wskaż go ponownie.');
    await report();
    if(!current())throw Error('Wskazany element nie jest już aktualny.');
    const value=contextFor(mount),record=node.closest('[data-lion-record-id]');
    delete value.record_ref;
    if(record)value.record_ref={kind:record.dataset.lionRecordKind,id:record.dataset.lionRecordId};
    return {...value,ui_element:copy(element)};
  }
  return {descriptor:{ref:copy(ref),name:item.name,ui_element:copy(element)},current,
    async perform(action){
      const operation=action==='manual'?++inspectionOperation:null;
      if(operation!==null)pendingInspection('Materializacja wskazanego elementu UI i przygotowywanie Manual…');
      try{
      const ctx=await context();if(operation!==null&&operation!==inspectionOperation)return false;
      if(action==='help')return openHelp(ref,ctx);
      if(action==='relations')return openHelp(ref,ctx,{relations:true});
      if(action==='scene')return show(ref,ctx);
      if(action!=='manual')throw Error('Nieznana akcja inspekcji.');
      const subject=await api('/api/self-model/subject?'+query({ref,context:ctx}));
      if(operation!==inspectionOperation)return false;
      if(!current())throw Error('Element zmienił się podczas odczytu. Wskaż go ponownie.');
      const selected={selection_type:'artifact',selection_origin:'CONFIGURATION',object_id:subject.artifact.id,
        label:subject.core.name,revision:subject.ref.revision||subject.artifact.revision,
        project_id:ctx.project_id,record:subject.artifact,transient:true,dirty:false,
        subject:{ref:subject.ref,context:subject.context,label:subject.core.name}};
      const opened=await window.LionCommunication.openDevelopment(selected);
      if(operation!==inspectionOperation)return false;
      if(opened!==true){message('Nie otwarto Manual dla „'+selected.label+'”. Sprawdź komunikat bieżącej operacji i ponów wskazanie.',true);return false;}
      if(document.querySelector('#control-deck[open]'))window.LionControlDeck?.close();
      return true;
      }finally{if(operation!==null&&operation===inspectionOperation)pendingInspection('');}
    }};
}

function scan(){
  scanQueued=false;if(!catalog.length)return;
  const p=window.LionStudio?.state?.project?.project_id||'NO_PROJECT';
  const seen=new Set();
  for(const item of catalog){
    let hosts=[];for(const selector of item.selectors||[])try{hosts.push(...document.querySelectorAll(selector));}catch(error){message('Nieprawidłowy selektor katalogu: '+item.component_id,true);}
    for(const host of new Set(hosts)){
      if(!hostIds.has(host))hostIds.set(host,crypto.randomUUID());
      const key=[item.component_id,p,hostIds.get(host)].join('|');seen.add(key);
      let mount=mounts.get(key);
      if(!mount){mount={component_id:item.component_id,host,mount_id:'mount:'+crypto.randomUUID(),project_id:p,mounted:true,visible:visible(host)};mounts.set(key,mount);}
      mount.host=host;mount.mounted=true;mount.visible=visible(host);
      if(!host.dataset.lionComponent)host.dataset.lionComponent=item.component_id;
    }
  }
  for(const mount of mounts.values())if(!seen.has([mount.component_id,mount.project_id,hostIds.get(mount.host)].join('|'))){mount.mounted=false;mount.visible=false;mount.host=null;}
  if(!observationTimer)observationTimer=setTimeout(()=>{observationTimer=null;report({force:false}).catch(error=>message('Obserwacja UI niedostępna: '+error.message,true));},200);
}
function scheduleScan(){if(!scanQueued){scanQueued=true;queueMicrotask(scan);}}
function supervisionFrozen(){
  const state=document.querySelector('#studio')?.dataset?.supervision;
  return !!state && state!=='READY';
}
async function report({force=true}={}){
  if(supervisionFrozen()||observing)return lastReport;
  const epoch=reportEpoch;
  observing=true;
  try{
    if(acknowledgedEpoch!==epoch){
      await window.LionStudio.apiWorkbench.ensureSession?.(observedRun!==null);
      force=true;
    }
    try{return await reportBatch(force,epoch);}
    catch(error){
      // Studio rejected this request before admitting it. Only UI presence has an
      // idempotent identity (tab, project, mount epoch, mount ID). Reobserve once
      // after credential renewal, including mounts the old process acknowledged.
      if(error.code!=='STUDIO_SESSION_RENEWED'||supervisionFrozen()||epoch!==reportEpoch)throw error;
      return await reportBatch(true,epoch);
    }
  }finally{
    observing=false;
    if(epoch!==reportEpoch&&!supervisionFrozen())scheduleScan();
  }
}
async function reportBatch(force,epoch){
  if(supervisionFrozen()||epoch!==reportEpoch)return lastReport;
  // Report current and unmounted instances. A report is client evidence only,
  // never proof that a backend worker or external SaaS action was executed.
  const signature=m=>JSON.stringify([m.mounted,m.visible]);
  const all=[...mounts.values()].filter(m=>(m.mounted||!m.reportedUnmount)&&(force||m.reportedState!==signature(m)));
  if(!all.length){acknowledgedEpoch=epoch;return lastReport;}
  // Bind acknowledgements to the state actually sent. DOM changes while a
  // request is in flight remain dirty rather than becoming false evidence.
  const sent=new Map();
  const rows=[];
  for(const projectId of new Set(all.map(m=>m.project_id))){
    const group=all.filter(m=>m.project_id===projectId);
    for(let offset=0;offset<group.length;offset+=250){
      if(supervisionFrozen()||epoch!==reportEpoch)return lastReport;
      const batch=group.slice(offset,offset+250).map(m=>({component_id:m.component_id,mount_id:m.mount_id,mounted:m.mounted,visible:m.visible}));for(const item of batch)sent.set(item.mount_id,{signature:signature(item),mounted:item.mounted});const r=await api('/api/self-model/instances',{session_id:sessionId,project_id:projectId,mount_epoch:mountEpoch,instances:batch});rows.push(...(r.items||[]));}
  }
  if(supervisionFrozen()||epoch!==reportEpoch)return lastReport;
  acknowledgedEpoch=epoch;
  for(const item of rows){const mount=all.find(m=>m.mount_id===item.mount_id),observed=sent.get(item.mount_id);if(mount&&observed){mount.instance_id=item.instance_id;mount.reportedState=observed.signature;mount.reportedUnmount=!observed.mounted&&observed.signature===signature(mount);}}
  // Tombstones have reached the server; release detached DOM references and
  // bound local cache growth while the backend retains the observation trail.
  for(const [key,mount] of mounts)if(!mount.mounted&&mount.reportedUnmount)mounts.delete(key);
  lastReport={schema:'lion.ui-instance-observations/v1',items:rows};window.dispatchEvent(new CustomEvent('lion:self-observation',{detail:copy(lastReport)}));return lastReport;
}
function suspendDialogs(){
  if(suspended)return;
  const dialogs=[...document.querySelectorAll('dialog[open]')];
  const helpDialog=$('#self-help-dialog');
  suspended={dialogs,focus:document.activeElement,help:dialogs.includes(helpDialog)?{state:helpState,nodes:[...$('#self-help-body').childNodes],title:$('#self-help-title').textContent,status:$('#self-help-status').textContent,error:$('#self-help-status').dataset.error}:null};
  // close() preserves dialog forms but removes the native top-layer blocker.
  // Persistent Studio dialogs have no close-removal handler. For ephemeral
  // dialogs, keep a detached snapshot of the real node and its field values.
  for(const dialog of dialogs){dialog.dataset.selfSuspended='true';dialog.close();}
}
function restoreDialogs(){const prior=suspended;suspended=null;if(!prior)return;const helpDialog=$('#self-help-dialog');
  if(helpDialog.open&&!prior.dialogs.includes(helpDialog))helpDialog.close();
  if(prior.help){helpToken++;helpState=prior.help.state;if(helpState)helpState.token=helpToken;$('#self-help-body').replaceChildren(...prior.help.nodes);$('#self-help-title').textContent=prior.help.title;$('#self-help-status').textContent=prior.help.status;$('#self-help-status').dataset.error=prior.help.error||'false';}
  for(const dialog of prior.dialogs){if(!dialog.isConnected)continue;delete dialog.dataset.selfSuspended;try{dialog.showModal();}catch{}}if(prior.focus?.isConnected)prior.focus.focus();}
async function show(ref,context={}){
  const token=++projectionToken,projectPin=JSON.stringify(window.LionStudio.state.project);
  await report();
  const result=await (context.project?api('/api/self-model/project',{ref,context}):api('/api/self-model/project?'+query({ref,context})));
  if(token!==projectionToken||projectPin!==JSON.stringify(window.LionStudio.state.project))return {discarded:true,reason:'PROJECTION_CONTEXT_CHANGED'};
  suspendDialogs();window.LionStudio.showSelfProjection(result);$('#scene')?.focus();return result;
}
function localizationMessage(text){let host=$('#self-localization-status');if(!host){host=el('section',null,{id:'self-localization-status',role:'status','aria-live':'polite'});host.append(el('span','',{class:'self-localization-message'}),button('×',()=>host.remove(),{'aria-label':'Zamknij wynik lokalizacji'}));$('.workspace')?.insertBefore(host,$('#canvas-wrap'));}host.querySelector('.self-localization-message').textContent=text;message(text);}
async function locate(metadata){
  const componentId=metadata?.component_id||metadata?.id||metadata;
  const exactInstance=metadata?.instance_ref||metadata?.instance_id||null;
  const item=byId(componentId);if(!item)throw Error('Tożsamość nie jest komponentem interfejsu.');
  window.LionStudio.returnSelfProjection();
  const matches=m=>m.component_id===componentId&&m.mounted&&m.host?.isConnected&&(!exactInstance||m.instance_id===exactInstance)&&(!metadata?.project_id||m.project_id===metadata.project_id)&&(!metadata?.session_id||metadata.session_id===sessionId);
  let candidates=[...mounts.values()].filter(matches);
  let mount=candidates.find(m=>m.visible);
  if(!mount&&!exactInstance){
    const nav=item.navigation||{};
    if(nav.kind==='deck')await window.LionControlDeck?.open(nav.tab);
    else if(nav.kind==='functional-spaces'){await window.LionFunctionalSpaces?.open();if(nav.tab)$('#fs-tab-'+nav.tab)?.click();}
    else if(nav.kind==='backend')await window.LionCommunication?.revealTab(nav.tab);
    else if(nav.kind==='source'){if(nav.editor)await window.LionSourceExplorer?.openWorkspace();else await window.LionSourceExplorer?.open();}
    else if(nav.kind==='workbench'){$('#architecture-workbench-button')?.click();await new Promise(resolve=>setTimeout(resolve,100));$('#wb-tab-'+nav.tab)?.click();}
    else if(nav.kind==='registry'){$('#artifact-registry-button')?.click();await new Promise(resolve=>setTimeout(resolve,100));$('#ar-tab-'+nav.tab)?.click();}
    else if(nav.kind==='registry-detail')$('#ar-detail-tab-'+nav.tab)?.click();
    else if(nav.kind==='documentation')await window.LionDocumentation?.open();
    else if(nav.kind==='console')document.querySelector('[data-console="'+nav.tab+'"]')?.click();
    else if(nav.kind==='inspector')document.querySelector('[data-action=tab][data-tab="'+nav.tab+'"]')?.click();
    else if(nav.kind==='projects')await window.LionModelingActions?.openProjects();
    else if(nav.trigger)$(nav.trigger)?.click();
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));scan();
    candidates=[...mounts.values()].filter(m=>matches(m)&&visible(m.host));mount=candidates[0];
  }
  if(!mount){localizationMessage('Brak bieżącej widocznej instancji: '+item.name+'. Definicja pozostaje dostępna; nie potwierdzono działania.');return {located:false,component_id:componentId};}
  mount.host.scrollIntoView({block:'nearest',inline:'nearest'});mount.host.classList.add('self-highlight');
  const target=mount.host.querySelector('button,input,select,textarea,[tabindex]')||mount.host;if(!target.hasAttribute('tabindex')&&!['BUTTON','INPUT','SELECT','TEXTAREA'].includes(target.tagName))target.tabIndex=-1;target.focus({preventScroll:true});
  setTimeout(()=>mount.host?.classList.remove('self-highlight'),1600);localizationMessage('Zlokalizowano '+item.name+' · obserwacja klienta, wykonanie UNKNOWN.');return {located:true,component_id:componentId};
}
function subjectForSelection(selection){
  const scene=window.LionStudio.getSceneContext();
  if(!selection)return {ref:'ui:studio.scene',context:{...contextFor(),scene_context:{project_id:scene.project?.project_id,selection:null}},label:byId('ui:studio.scene')?.name||'Scena artefaktów'};
  const record=selection.type==='relation'?scene.project?.relations.find(r=>r.id===selection.id):scene.project?.artifacts.find(a=>a.id===selection.id);
  if(!record)return subjectForSelection(null);
  const functional=record.metadata?.functional_space||scene.project.metadata?.functional_space;
  if(functional?.snapshot_id)return {ref:{kind:'FUNCTIONAL_OBJECT',id:record.id,revision:record.revision||1,snapshot_id:functional.snapshot_id,snapshot_digest:functional.snapshot_digest},context:contextFor(),label:record.name||record.kind||'Artefakt',record:copy(record)};
  const metadata=record.metadata?.self_model||{},component=metadata.component_id;
  const rawIdentity=record.identity_ref||record.metadata?.artifact_registry?.identity_ref||'',identity=typeof rawIdentity==='string'?rawIdentity:'';
  const sourceRef=metadata.source_ref||(identity.startsWith('self-ui-source:')?{kind:'SOURCE_FILE',id:identity.slice('self-ui-source:'.length)}:identity.startsWith('self-source-directory:')?{kind:'SOURCE_DIRECTORY',id:identity.slice('self-source-directory:'.length)||'.'}:null);
  const projectionMeta=scene.project.metadata?.self_model||{};
  const focusedSubject=scene.project.metadata?.initial_selection===record.id||(!metadata.instance_ref&&projectionMeta.subject_ref?.id===(component||sourceRef?.id));
  const projectedRef=scene.transient&&focusedSubject?projectionMeta.subject_ref:null;
  const ref=component||sourceRef||(projectedRef?.kind==='UI_COMPONENT'?projectedRef.id:projectedRef)||{kind:selection.type==='relation'?'RELATION':'ARTIFACT',id:record.id,revision:record.revision||1,project_id:scene.project.project_id};
  const boundContext=metadata.subject_context||(focusedSubject?projectionMeta.subject_context:{})||{};
  const operator=window.LionStudio.state.project;
  const projectRef=typeof ref==='object'&&['ARTIFACT','RELATION'].includes(ref.kind);
  const draft=projectRef&&ref.project_id===operator?.project_id?operator:scene.project;
  const pointContext=!projectRef?{...contextFor(),...boundContext,
    ...(metadata.instance_ref?{instance_ref:metadata.instance_ref}:{}),...(metadata.project_id?{project_id:metadata.project_id}:{}),...(metadata.session_id?{session_id:metadata.session_id}:{})}
    :{...contextFor(),...boundContext,project_id:ref.project_id||draft.project_id,project_revision:draft.revision,project:copy(draft),record_ref:{kind:ref.kind,id:ref.id,revision:ref.revision||record.revision||1}};
  return {ref:copy(ref),context:{...pointContext,selection_semantics:'POINTED_OBJECT'},label:record.name||record.kind||'Artefakt',record:copy(record),source:sourceRef?copy(sourceRef):null};
}
function bindSubjectActions(host,subject){
  if(!host||!subject?.ref)throw Error('Brak przedmiotu artefaktu.');
  host.setAttribute('data-self-subject-bound','true');subjectBindings.set(host,copy(subject));return host;
}
function openHelpForSelection(selection,{relations=false}={}){
  const subject=subjectForSelection(selection);return openHelp(subject.ref,subject.context,{relations});
}
function openSourceHelp(path,kind='file'){if(typeof path!=='string')throw Error('Brak ścieżki źródła.');return openHelp({kind:kind==='directory'?'SOURCE_DIRECTORY':'SOURCE_FILE',id:path},contextFor());}
function currentDescription(result){return result?.published?.description||result?.published||result?.description||null;}
function renderHelpRead(result,options){
  const host=$('#self-help-body');host.replaceChildren();
  const subject=result.subject||{},structure=result.structure||{},published=currentDescription(result);
  host.append(el('p',published?.summary||structure.summary||subject.summary||subject.name||'Rozpoznano strukturę przedmiotu; opis generowany nie jest jeszcze dostępny.',{class:'self-lead'}),
    el('p','Podstawa: '+(subject.evidence||subject.evidence_state||'SOURCE_BOUND / deklaracje źródłowe')+' · aktualność: '+(result.currentness||'UNKNOWN')+' · obserwacja UI: klient zgłasza montowanie, wykonanie backendu UNKNOWN.',{class:'self-note'}));
  if(published?.purpose||structure.purpose)host.append(el('p',published?.purpose||structure.purpose));
  if(published){const claims=el('section',null,{class:'self-published-claims'});claims.append(el('h3','Twierdzenia opisu · '+(published.epistemic_status||'UNKNOWN')));for(const claim of published.hypotheses||[]){const card=el('article',null,{class:'self-claim'});card.append(el('p',claim.text||claim.description||pretty(claim)),el('small',(claim.basis||'UNKNOWN')+' · źródła: '+(claim.source_refs||[]).join(', ')));claims.append(card);}host.append(claims);}
  const facts=el('dl',null,{class:'self-facts'});
  for(const [name,value] of [['Przedmiot',subject.id||subject.component_id||helpState.ref],['Rewizja',subject.revision||subject.definition_revision||'UNKNOWN'],['Projekt / instancja',helpState.context],['Pokrycie / ograniczenia',structure.coverage||subject.coverage||'UNKNOWN']]){const row=el('div');row.append(el('dt',name),el('dd',typeof value==='object'?pretty(value):value));facts.append(row);}host.append(facts);
  if(published)host.append(detail('Opublikowany opis i twierdzenia',published,true));else host.append(el('p','Brak opublikowanego opisu Help. Rozpoznane źródła i relacje są dostępne poniżej. Generowanie wymaga jawnego przygotowania i wysłania.',{class:'self-note'}));
  host.append(detail('Źródła i identyfikatory dowodów',structure.sources||subject.sources||subject.source_refs||[],options.relations),detail('Relacje, producenci i konsumenci',structure.relations||subject.relations||[],options.relations),detail('Pełne przypięcie i ograniczenia',subject));
  const catalogBox=el('details',null,{class:'self-component-inventory'});catalogBox.append(el('summary','Komponenty aplikacji ('+catalog.length+')'));
  const chooser=el('select',null,{id:'self-component-select','aria-label':'Komponent aplikacji'});
  for(const item of catalog)chooser.append(el('option',item.name+' · '+item.component_id,{value:item.component_id,selected:item.component_id===helpState.ref}));
  const chooserActions=el('div',null,{class:'self-flow'});chooserActions.append(chooser,button('Help komponentu',()=>openHelp(chooser.value,contextFor())),button('Pokaż komponent',()=>show(chooser.value,contextFor())),button('Zlokalizuj komponent',()=>locate(chooser.value)));catalogBox.append(chooserActions);host.append(catalogBox);
  const row=el('div',null,{class:'self-flow'});
  row.append(button('Pokaż na scenie',()=>show(helpState.ref,helpState.context)),button('Zlokalizuj UI',()=>locate(subject.component_id||helpState.ref),{disabled:typeof helpState.ref!=='string'||!byId(helpState.ref)}),button('Odczytaj ponownie',()=>openHelp(helpState.ref,helpState.context,options)),button('Historia / wycofanie',loadHistory,{id:'self-help-history'}));host.append(row);
  const flow=el('section',null,{id:'self-help-generation','aria-label':'Generowanie i publikacja Help'});
  flow.append(el('h3','Odświeżenie opisu przez SaaS'),el('p','Przygotuj przypięty kontekst i kryteria, sprawdź preflight, następnie jawnie wyślij. Odpowiedź wymaga konfrontacji i osobnej publikacji. Otwieranie Help niczego nie wysyła.',{class:'self-note'}));
  const bounds=el('div',null,{class:'self-help-bounds'});
  for(const [id,title,value,min,max] of [['attempts','Próby w tej misji',2,1,3],['seconds','Czas łącznie (s)',300,5,600],['tokens','Budżet tokenów (instrukcyjny)',8000,100,8000],['claims','Maksimum twierdzeń',12,1,30]]){const label=el('label',title),input=el('input',null,{id:'self-help-budget-'+id,type:'number',min,max,value,required:true});label.append(input);bounds.append(label);}flow.append(bounds,button('1 · Przygotuj analizę i preflight',()=>prepare(),{id:'self-help-prepare'}));
  if(result.capabilities)flow.append(detail('Dostępne zdolności i powód gotowości',result.capabilities));
  host.append(flow,el('section',null,{id:'self-help-history-body','aria-label':'Historia opisów'}));
}
async function openHelp(ref,context={},options={}){
  if(!window.LionStudio?.getSceneContext?.().transient)suspended=null;
  const token=++helpToken;helpState={ref:copy(ref),context:copy(context),token,result:null,generation:null,options};
  const dialog=$('#self-help-dialog');delete dialog.dataset.selfSuspended;$('#self-help-title').textContent='Help · '+(byId(ref)?.name||'wskazany obiekt');$('#self-help-body').replaceChildren(el('p','Odczyt struktury, źródeł i istniejącego opisu…'));message('');
  if(!dialog.open)dialog.showModal();
  try{await report();const result=await readHelp('subject',ref,context);if(token!==helpToken||!dialog.open)return;helpState.result=result;renderHelpRead(result,options);$('#self-help-close').focus();}catch(error){if(token===helpToken)message(error.message,true);}
}
async function prepare(predecessor=null){const hs=helpState,token=hs.token;let configuration;
  if(predecessor)configuration={predecessor:predecessor.id,budget:predecessor.budget,criteria:{max_claims:predecessor.criteria.max_claims},source_scope:predecessor.source_scope};
  else{const value=id=>{const n=$('#self-help-budget-'+id);if(!n.reportValidity())throw Error('Popraw budżet analizy.');return Number(n.value);};configuration={budget:{max_attempts:value('attempts'),max_seconds:value('seconds'),max_tokens:value('tokens')},criteria:{max_claims:value('claims')}};}
  const generation=await api('/api/help/prepare',{ref:hs.ref,context:hs.context,...configuration});if(token!==helpToken)return;hs.generation=generation;renderGeneration();}
function renderGeneration(){
  const hs=helpState,g=hs.generation,host=$('#self-help-generation');if(!g||!host)return;host.replaceChildren(el('h3','Proces Help · '+g.state),detail('Misja, kryteria, budżet i preflight',g,true));
  const row=el('div',null,{class:'self-flow'});
  row.append(button('2 · Wyślij dokładną analizę do SaaS',()=>generationAction('generate',{expected_epoch:g.epoch}),{id:'self-help-generate',disabled:g.state!=='PREPARED'}),button('3 · Odczytaj odpowiedź',()=>generationAction('observe'),{id:'self-help-observe'}));host.append(row);
  const candidate=el('textarea',g.candidate?pretty(g.candidate):'',{id:'self-help-candidate',rows:10,'aria-label':'Kandydat opisu Help JSON',placeholder:'Kandydat JSON pojawi się po odczycie odpowiedzi. Można jawnie przygotować poprawioną propozycję.'});host.append(candidate);
  const actions=el('div',null,{class:'self-flow'});
  if(['REJECTED','PUBLISHED'].includes(g.state)&&g.attempt<g.budget?.max_attempts)actions.append(button('Poprawiona generacja w tej samej misji',()=>prepare(g),{id:'self-help-continue'}));
  actions.append(button('4 · Konfrontuj kandydata',()=>{let value;try{value=JSON.parse(candidate.value);}catch{throw Error('Kandydat musi być poprawnym dokumentem JSON.');}return generationAction('confront',{candidate:value});},{id:'self-help-confront'}),button('5 · Opublikuj zaakceptowany opis',()=>generationAction('publish',{expected_revision:g.expected_description_revision||0}),{id:'self-help-publish',disabled:g.confrontation?.status!=='ACCEPTED'}));host.append(actions);
}
async function generationAction(action,extra={}){const hs=helpState,token=hs.token,g=hs.generation;if(!g)throw Error('Najpierw przygotuj analizę.');const result=await api('/api/help/'+action,{id:g.id,...extra});if(token!==helpToken)return;if(action==='publish'){message('Opublikowano nową rewizję opisu.');await openHelp(hs.ref,hs.context,hs.options);return;}hs.generation=result.generation||result;renderGeneration();message('Etap: '+(hs.generation.state||action));}
async function loadHistory(){const hs=helpState,token=hs.token;const result=await readHelp('history',hs.ref,hs.context);if(token!==helpToken)return;const host=$('#self-help-history-body');host.replaceChildren(el('h3','Historia opisów · wycofanie w obrębie Help'));
  for(const item of result.items||[]){const row=el('article',null,{class:'self-history-item'});row.append(detail('Rewizja '+item.revision,item),button('Przywróć opis r'+item.revision,async()=>{const current=currentDescription(hs.result);await api('/api/help/rollback',{ref:hs.ref,context:hs.context,revision:item.revision,expected_revision:current?.revision||0});if(token===helpToken)await openHelp(hs.ref,hs.context,hs.options);}));host.append(row);}
  if(!(result.items||[]).length)host.append(el('p','Nie ma jeszcze zapisanych opisów.'));
}
function auditCoverage(){
  const missing=[];
  // Every new significant section must declare an artifact binding through the
  // common constructor/catalog. The audit deliberately includes unmapped probes.
  for(const host of document.querySelectorAll('[data-lion-significant],.studio > header,.studio > nav,.studio > aside,.studio > main,.studio > section,dialog,section[id],section[aria-label],aside[id],aside[aria-label],main[id],main[aria-label]')){
    if(host.id==='self-help-dialog')continue;
    const matched=catalog.some(item=>(item.selectors||[]).some(selector=>{try{return host.matches(selector);}catch{return false;}}));
    if(!matched)missing.push({id:host.id||null,tag:host.tagName,reason:'SIGNIFICANT_UI_WITHOUT_ARTIFACT_BINDING'});
  }
  return {schema:'lion.ui-coverage-client/v1',catalog_definitions:catalog.length,semantic_boundary_rule:'Named section/aside/main, significant annotation, Studio root or dialog requires its own catalog mapping',container_exemptions:[],observed_instances:[...mounts.values()].filter(m=>m.mounted).length,missing,complete:!missing.length,limitations:['DOM client report; backend execution UNKNOWN','Virtualized data rows retain separate record identities','Closed dialogs are definitions, not visible instances']};
}
function renderSelfInspector({project,selection}){
  const host=$('#self-model-inspector');if(!host)return;
  const record=selection?.type==='relation'?project.relations.find(r=>r.id===selection.id):project.artifacts.find(a=>a.id===selection?.id);host.replaceChildren(el('h2',record?.name||'Własna aplikacja'));
  if(!record)return;
  const meta=record.metadata?.self_model||{};
  host.append(el('p',record.description||'Reprezentacja źródłowo rozpoznanego komponentu.'),el('p','Definicja, instancja i źródło mają odrębne tożsamości. Pozycja na scenie nie nadaje uprawnień.',{class:'self-note'}),button('Help',()=>openHelpForSelection(selection)),button('Zlokalizuj w UI',()=>locate(meta),{disabled:!meta.component_id}),button('Relacje i źródła',()=>openHelpForSelection(selection,{relations:true})),detail('Tożsamości i stany',record,true));
}
async function mount(){
  if(supervisionFrozen()){
    window.addEventListener('lion:supervision-ready',mount,{once:true});
    return;
  }
  const dialog=el('dialog',null,{id:'self-help-dialog','aria-labelledby':'self-help-title'}),header=el('header',null,{class:'self-help-header'});
  header.append(el('h2','Help',{id:'self-help-title'}),button('×',()=>dialog.close(),{id:'self-help-close','aria-label':'Zamknij Help'}));dialog.append(header,el('main',null,{id:'self-help-body'}),el('p','',{id:'self-help-status',role:'status','aria-live':'polite'}));document.body.append(dialog);
  dialog.addEventListener('close',()=>{if(!dialog.dataset.selfSuspended)helpToken++;});
  window.addEventListener('lion:selfselection',event=>renderSelfInspector(event.detail));
  window.addEventListener('lion:selfprojection',event=>{if(!event.detail.active){projectionToken++;restoreDialogs();}scheduleScan();});
  window.addEventListener('lion:panel-navigation',()=>{
    projectionToken++;helpToken++;
    // Explicit navigation supersedes any prior projection's modal stack.
    // Late responses may neither suspend the new panel nor restore old panels.
    if(suspended){for(const dialog of suspended.dialogs)delete dialog.dataset.selfSuspended;suspended=null;}
    });
  window.addEventListener('lion:statechange',scheduleScan);
  const resume=()=>{if(supervisionFrozen())return;if(observer)scheduleScan();else initializeCatalog();};
  window.addEventListener('lion:supervision-session',event=>{
    const run=event.detail?.run_id;
    if(typeof run!=='string'||!run||run===observedRun)return;
    observedRun=run;reportEpoch++;resume();
  });
  window.addEventListener('lion:supervision-ready',resume);
  window.LionSelfModel=Object.freeze({show,openHelp,openSourceHelp,openHelpForSelection,subjectForSelection,bindSubjectActions,inspectionTargets,pinInspectionTarget,locate,auditCoverage,scan,report,get catalog(){return copy(catalogPacket);},get observations(){return copy(lastReport);},get sessionId(){return sessionId;}});
  await initializeCatalog();
}
async function initializeCatalog(){
  if(observer||catalogLoading||supervisionFrozen())return;
  catalogLoading=true;
  try{
    catalogPacket=await api('/api/self-model/catalog');
    if(supervisionFrozen())return;
    catalog=catalogPacket.items||catalogPacket.components||[];
    const inventory=button('Model aplikacji',()=>openHelp('ui:studio.shell',contextFor()),{id:'self-model-inventory-button',title:'Przegląd artefaktów interfejsu i Help'});
    inventory.addEventListener('contextmenu',event=>{event.preventDefault();show('ui:studio.shell',contextFor()).catch(error=>message(error.message,true));});$('.top-actions')?.prepend(inventory);
    if(typeof window.setInterval==='function')window.setInterval(()=>{if(document.visibilityState!=='hidden'){scan();report().catch(error=>message('Odświeżenie obserwacji UI: '+error.message,true));}},15000);
    document.addEventListener('visibilitychange',()=>{if(document.visibilityState!=='hidden')scheduleScan();});
    observer=new MutationObserver(scheduleScan);observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','open','aria-selected','aria-labelledby','data-lion-active-tab','data-lion-inspector-tab','data-lion-modal-kind','data-lion-source-view','data-lion-view','data-lion-factory-mode']});scan();window.dispatchEvent(new Event('lion:self-model-ready'));
  }catch(error){message('Samomodelowanie: '+error.message,true);}
  finally{catalogLoading=false;}
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();
