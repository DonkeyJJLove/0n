/* Object operations share one selection, model history and exact provider plans. */
const $ = selector => document.querySelector(selector);
const studio = () => window.LionStudio;
const copy = value => structuredClone(value);
const api = (path, body) => studio().apiWorkbench(path, body);
const el = (tag, text, attrs = {}) => {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value === true ? '' : String(value));
  }
  return node;
};
let menu = null, contextToken = 0, menuOrigin = null, menuAnchor = null, menuObserver = null;
function closeMenu({restoreFocus=false}={}) {
  const origin=menuOrigin;contextToken++;menuObserver?.disconnect();menuObserver=null;menu?.remove();menu=null;
  if(restoreFocus)(origin?.isConnected?origin:$('#scene'))?.focus();
}
function notify(message, error = false) {
  const host = $('#status-message'); if (host) { host.textContent = message; host.dataset.error = String(error); }
}
function menuButton(label, fn, {disabled = false, reason = '', danger = false, keep = false, action = ''} = {}) {
  const button = el('button', label, {type: 'button', disabled, title: reason, class: danger ? 'danger' : '', 'data-ma-action': action || undefined});
  button.addEventListener('click', async () => {
    if (button.disabled) return;
    if (!keep) closeMenu();
    try { await fn(); } catch (error) { notify(error.message || String(error), true); }
  });
  return button;
}
function selectionArgs(selection, project) { return {project: copy(project), [selection.type === 'relation' ? 'relation_id' : 'artifact_id']: selection.id}; }
function sceneContext() { return studio()?.getSceneContext?.() || {project: studio()?.state?.project, transient: false}; }
function safeRecord(selection, project = sceneContext().project) {
  return selection?.type === 'relation' ? project?.relations.find(x => x.id === selection.id) : project?.artifacts.find(x => x.id === selection?.id);
}
const projectionReason = 'To przejściowa reprezentacja tego artefaktu. Wróć do projektu, aby zmieniać model lub przygotować jego operację; identyfikator projekcji nie jest celem projektu operatora.';
function operatorAction(scene, fn) {
  return (...args) => {
    const current = sceneContext();
    if (scene.project.metadata?.functional_space?.readonly_snapshot) throw Error('To przypięta migawka. Otwórz źródło lub zakres funkcjonalności, aby przygotować osobny plan zmiany.');
    if (scene.transient || current.transient || JSON.stringify(scene.project) !== JSON.stringify(current.project)) throw Error('Kontekst modelu zmienił się. Otwórz menu ponownie w projekcie, który chcesz zmienić.');
    return fn(...args);
  };
}
async function loadObjectActions(selection, target, token, scene) {
  const snapshot = copy(scene.project), pinnedSnapshot = Boolean(scene.project.metadata?.functional_space?.readonly_snapshot);
  try {
    const result = await api('/api/core/object/actions', selectionArgs(selection, snapshot));
    if (token !== contextToken || !menu || target !== menu) return;
    const area = $('#ma-object-actions'); if (!area) return;
    area.replaceChildren();
    for (const item of result.items || []) area.append(actionCell(menuButton(item.label || item.command_id || item.id, async () => {
      if (pinnedSnapshot || scene.transient || sceneContext().transient || JSON.stringify(snapshot) !== JSON.stringify(sceneContext().project)) throw Error('Model zmienił się od odczytu operacji. Otwórz menu ponownie.');
      if (item.kind === 'port') {
        if (typeof window.LionControlDeck?.openObjectActions !== 'function') throw Error('Odśwież Studio, aby otworzyć edytor argumentów i kontraktu relacji.');
        return window.LionControlDeck.openObjectActions({...selectionArgs(selection, snapshot), command_id: item.command_id || item.id, registry_digest: result.registry_digest});
      }
      const planned = await api('/api/core/object/plan', {...selectionArgs(selection, snapshot), command_id: item.command_id || item.id, registry_digest: result.registry_digest, arguments: item.argument_defaults || {}});
      if (sceneContext().transient || JSON.stringify(snapshot) !== JSON.stringify(sceneContext().project)) throw Error('Model zmienił się w czasie przygotowania planu. Otwórz menu ponownie; starego planu nie zastosowano.');
      if (typeof window.LionControlDeck?.openObjectPlan === 'function') window.LionControlDeck.openObjectPlan(planned);
      else showPlan(planned);
    }, {disabled: pinnedSnapshot || scene.transient || !item.callable, reason: pinnedSnapshot ? 'Operacje wykonawcze wymagają osobnego planu poza przypiętą migawką.' : scene.transient ? projectionReason : item.reason || item.connection || '', action: 'core:' + (item.operation === 'core.describe' ? 'core.describe' : item.command_id || item.id)})));
    if (!(result.items || []).length) area.append(el('p', 'Brak operacji przypisanych do tego obiektu. Zdefiniuj kontrakt i binding providera.', {class: 'ma-note'}));
    refreshPanel();
  } catch (error) {
    if (token === contextToken && menu === target) {$('#ma-object-actions')?.replaceChildren(el('p', 'Nie odczytano operacji: ' + error.message, {class: 'ma-note'}));refreshPanel();}
  }
}
function showPlan(plan) {
  const dialog = el('dialog', undefined, {class: 'ma-dialog', 'data-lion-dialog':'operation-plan', 'aria-label': 'Przypięty plan LPCL'});
  const header=el('header');header.append(el('h2', 'Plan operacji na obiekcie'));
  dialog.append(header, el('p', 'Plan kompiluje jawny program LPCL. Dopiero wybranie wykonania wywoła wskazanego providera.'), el('pre', JSON.stringify(plan, null, 2)));
  const execute = el('button', 'Wykonaj dokładny plan', {type: 'button', class: 'primary'});
  execute.disabled = !plan.execution_request;
  execute.onclick = async () => { execute.disabled = true; try { const result = await api('/api/core/dispatch', plan.execution_request); dialog.append(el('pre', JSON.stringify(result, null, 2))); } catch (error) { dialog.append(el('p', error.message)); } finally { execute.disabled = false; } };
  const close = el('button', '×', {type: 'button','aria-label':'Zamknij plan operacji'}); close.onclick = () => dialog.close();
  header.append(close);dialog.append(execute); dialog.addEventListener('close', () => {if(!dialog.dataset.selfSuspended)dialog.remove();}); document.body.append(dialog); dialog.showModal();
}
// Native buttons, selects and details form a nonmodal toolbox, not an ARIA menu.
function panelPlacement({x=0,y=0,width=344,height=580,viewport={},margin=8}={}) {
  const finite = (value, fallback) => Number.isFinite(value) ? value : fallback;
  const left = finite(viewport.left, 0), top = finite(viewport.top, 0);
  const vw = Math.max(1, finite(viewport.width, typeof innerWidth==='number'?innerWidth:1024));
  const vh = Math.max(1, finite(viewport.height, typeof innerHeight==='number'?innerHeight:768));
  const gap = Math.max(0, Math.min(finite(margin,8), (vw-1)/2, (vh-1)/2));
  const maxWidth = Math.max(1, Math.min(344, vw-2*gap));
  const maxHeight = Math.max(1, Math.min(580, vh-2*gap));
  const w = Math.max(1, Math.min(finite(width,maxWidth), maxWidth));
  const h = Math.max(1, Math.min(finite(height,maxHeight), maxHeight));
  return {left: Math.max(left+gap, Math.min(finite(x,left+gap),left+vw-gap-w)),
    top: Math.max(top+gap, Math.min(finite(y,top+gap),top+vh-gap-h)),maxWidth,maxHeight};
}
function positionPanel() {
  if (!menu || !menuAnchor) return;
  const viewport=window.visualViewport;
  const area={left:viewport?.offsetLeft||0,top:viewport?.offsetTop||0,width:viewport?.width||innerWidth,height:viewport?.height||innerHeight};
  const limits=panelPlacement({...menuAnchor,viewport:area});
  menu.style.width=limits.maxWidth+'px';
  menu.style.maxHeight=limits.maxHeight+'px';menu.style.minHeight='0px';
  const bounds=menu.getBoundingClientRect();
  const placement=panelPlacement({...menuAnchor,width:bounds.width,height:bounds.height,viewport:area});
  menu.style.left=placement.left+'px';menu.style.top=placement.top+'px';
}
function refreshPanel() {
  if (!menu) return;
  for (const group of menu.querySelectorAll('[data-ma-group]')) {
    const buttons=[...group.querySelectorAll('button')],available=buttons.filter(button=>!button.disabled).length;
    const counter=group.querySelector('.ma-group-count');
    if(counter)counter.textContent=buttons.length?`${available}/${buttons.length}`:'';
  }
  positionPanel();
}
function actionGroup(label, key, buttons=[], {open=false,danger=false}={}) {
  const group=el('details',undefined,{class:'ma-group'+(danger?' ma-danger-group':''),'data-ma-group':key});
  if(open)group.open=true;
  const heading=el('summary'),title=el('span',label),counter=el('span','',{class:'ma-group-count','aria-label':'Dostępne i wszystkie działania'});
  heading.append(title,counter); const body=el('div',undefined,{class:'ma-group-body'});
  for(const button of buttons)body.append(actionCell(button));
  group.append(heading,body);group.addEventListener('toggle',refreshPanel);return group;
}
function actionCell(button) {
  const cell=el('div',undefined,{class:'ma-action-cell'});cell.append(button);
  if(button.disabled && button.title)cell.append(el('small',button.title,{class:'ma-unavailable'}));
  return cell;
}
function assertScenePin(scene) {
  const current=sceneContext();
  if(current.transient!==scene.transient || JSON.stringify(current.project)!==JSON.stringify(scene.project))throw Error('Kontekst sceny zmienił się. Otwórz panel ponownie.');
}
function viewButton(label, action, scene, fn, {disabled=false,reason=''}={}) {
  const button=menuButton(label,async()=>{assertScenePin(scene);await fn();},{keep:true,disabled,reason});
  button.setAttribute('data-ma-nav',action);return button;
}
function revealArtifact(scene, artifactId, edges=[]) {
  assertScenePin(scene);const engine=studio().scene;
  if(engine?.nodes?.has && !engine.nodes.has(artifactId)) {
    const edge=edges.find(item=>[item.source?.artifact_id,item.target?.artifact_id].includes(artifactId));
    if(!edge || engine.setViewMode?.('relation',edge.id)===false)throw Error('Artefakt jest poza widocznym zakresem. Otwórz jego wnętrze lub relację w Nawigatorze.');
  }
  if(studio().focusArtifact?.(artifactId,{focus:true})===false)throw Error('Nie można zaznaczyć artefaktu w tej perspektywie.');
}
function revealRelation(scene, relation, {isolate=false}={}) {
  assertScenePin(scene);const engine=studio().scene;
  if(isolate || engine?.nodes?.has && ![relation.source?.artifact_id,relation.target?.artifact_id].every(id=>engine.nodes.has(id))) {
    if(engine?.setViewMode?.('relation',relation.id)===false)throw Error('Końce tej relacji nie są dostępne w bieżącym zakresie.');
  }
  if(studio().selectRelation?.(relation.id,{focus:true})===false)throw Error('Nie można zaznaczyć relacji w tej perspektywie.');
}
function graphOverview(record, selection, scene) {
  const project=scene.project,artifacts=project.artifacts||[],relations=project.relations||[],isRelation=selection?.type==='relation';
  const related=record ? isRelation ? relations.filter(edge=>edge.id===record.id) : relations.filter(edge=>[edge.source?.artifact_id,edge.target?.artifact_id].includes(record.id)) : [];
  const ids=isRelation?[record?.source?.artifact_id,record?.target?.artifact_id]:related.flatMap(edge=>[edge.source?.artifact_id,edge.target?.artifact_id]).filter(id=>id!==record?.id);
  const neighbors=[...new Set(ids)].map(id=>artifacts.find(item=>item.id===id)).filter(Boolean);
  const container=el('section',undefined,{class:'ma-overview','aria-label':'Relacje wskazanego obiektu'});
  const map=el('div',undefined,{class:'ma-map'}),svg=document.createElementNS?document.createElementNS('http://www.w3.org/2000/svg','svg'):el('svg');
  svg.setAttribute('viewBox','0 0 300 90');svg.setAttribute('aria-hidden','true');svg.setAttribute('class','ma-map-lines');
  const displayed=neighbors.slice(0,4),points=[[52,21],[248,21],[52,69],[248,69]];
  displayed.forEach((item,index)=>{const line=document.createElementNS?document.createElementNS('http://www.w3.org/2000/svg','path'):el('path');line.setAttribute('d',`M150 45 L${points[index][0]} ${points[index][1]}`);svg.append(line);});
  const diamond=document.createElementNS?document.createElementNS('http://www.w3.org/2000/svg','path'):el('path');diamond.setAttribute('d','M150 22 L172 35 L172 57 L150 70 L128 57 L128 35 Z');diamond.setAttribute('class','ma-map-core');svg.append(diamond);map.append(svg);
  const main=viewButton(isRelation?'↔':'◇','focus',scene,()=>{if(record){if(isRelation)revealRelation(scene,record);else revealArtifact(scene,record.id,related);}else studio().scene?.fit?.();},{disabled:!studio().scene});
  main.className='ma-map-center';main.setAttribute('aria-label',record?'Przybliż wskazany obiekt: '+(record.name||record.id):'Dopasuj widok sceny');map.append(main);
  displayed.forEach((item,index)=>{const endpoint=isRelation?(item.id===record.source?.artifact_id?'OD · ':'DO · '):'';const button=viewButton(endpoint+(item.name||item.id),'related-artifact',scene,()=>{
    revealArtifact(scene,item.id,related);
    closeMenu();openContext({type:'artifact',id:item.id},menuAnchor?.x||0,menuAnchor?.y||0);
  });button.className='ma-map-node ma-map-node-'+index;button.setAttribute('data-ma-target',item.id);const evidence=related.filter(edge=>[edge.source?.artifact_id,edge.target?.artifact_id].includes(item.id));button.setAttribute('title',`${endpoint}${item.name||item.id} · ${item.id}${evidence.length?' · '+evidence.map(edge=>edge.name||edge.kind||edge.id).join(', '):''}`);map.append(button);});
  container.append(map,el('p',record?`${related.length} ${isRelation?'wskazana relacja':'relacji w tym widoku'}${neighbors.length>4?' · pokazano 4 z '+neighbors.length+' sąsiadów':''}`:`${artifacts.length} artefaktów · ${relations.length} relacji w widoku`,{class:'ma-map-caption'}));
  return container;
}
function cameraControls(scene, record, selection) {
  const host=el('section',undefined,{class:'ma-camera','aria-label':'Widok i kamera'}),choices=el('select',undefined,{'data-ma-camera':'preset','aria-label':'Ustawienie kamery'});
  for(const [value,label]of [['','Kamera…'],['iso','Izometryczny'],['front','Przód'],['back','Tył'],['left','Lewo'],['right','Prawo'],['top','Góra'],['bottom','Dół']])choices.append(el('option',label,{value}));
  choices.addEventListener('change',()=>{try{assertScenePin(scene);if(choices.value)studio().scene?.preset?.(choices.value);}catch(error){notify(error.message,true);}});
  host.append(choices,viewButton('⊙ Cel','camera-focus',scene,()=>{if(record){if(selection?.type==='relation')revealRelation(scene,record);else revealArtifact(scene,record.id,scene.project.relations||[]);}else studio().scene?.fit?.();}),viewButton('▣ Dopasuj','camera-fit',scene,()=>studio().scene?.fit?.()));
  return host;
}
function openContext(selection, x, y) {
  if (!studio()?.state.project || studio().state.busy) return;
  const origin=menu?.contains(document.activeElement)?menuOrigin:document.activeElement;
  closeMenu(); const token=contextToken; menuOrigin=origin;menuAnchor={x,y};
  menu=el('div',undefined,{class:'ma-context',role:'dialog','aria-modal':'false','aria-label':'Narzędzia wskazanego obiektu',tabindex:'-1'});
  const scene=copy(sceneContext()),record=safeRecord(selection,scene.project),isRelation=selection?.type==='relation',selfView=Boolean(scene.transient);
  const pinnedView=Boolean(scene.project.metadata?.functional_space?.readonly_snapshot),subject=window.LionSelfModel?.subjectForSelection?.(selection);
  const header=el('header',undefined,{class:'ma-header'}),identity=el('div',undefined,{class:'ma-identity'});
  identity.append(el('small',isRelation?'RELACJA':record?'ARTEFAKT':'PRZESTRZEŃ PRACY',{class:'ma-eyebrow'}));
  const caption=el('strong',record?.name||record?.kind||'Projekt i scena',{class:'ma-caption','data-self-subject-bound':'true'});
  identity.append(caption,el('span',`${pinnedView?'Migawka · tylko odczyt':selfView?'Perspektywa aplikacji':'Model bieżący'}${record?.revision?' · r'+record.revision:''}`,{class:'ma-perspective'}));
  if(subject)window.LionSelfModel?.bindSubjectActions?.(caption,subject);
  const close=menuButton('×',()=>closeMenu({restoreFocus:true}),{keep:true});close.setAttribute('data-ma-nav','close');close.setAttribute('aria-label','Zamknij panel narzędzi');close.className='ma-close';header.append(identity,close);menu.append(header);
  const body=el('div',undefined,{class:'ma-body'});menu.append(body);if(subject)body.append(menuButton('Help artefaktu',()=>window.LionSelfModel.openHelp(subject.ref,subject.context)),menuButton('Relacje i źródła',()=>window.LionSelfModel.openHelp(subject.ref,subject.context,{relations:true})));body.append(graphOverview(record,selection,scene));
  const help=options=>subject?window.LionSelfModel?.openHelp(subject.ref,subject.context,options):window.LionSelfModel?.openHelpForSelection(selection,options);
  const quick=el('div',undefined,{class:'ma-quick-actions'});quick.append(menuButton(record?'? Help':'? Help sceny',()=>help(),{action:'help',reason:'Opis wskazanego obiektu i jego kontekstu.'}));
  const sourceActions=[],modelActions=[],dangerActions=[],relationActions=[];
  if(record){
    const component=record.metadata?.self_model?.component_id;
    sourceActions.push(menuButton('Zlokalizuj w interfejsie',()=>window.LionSelfModel?.locate(record.metadata?.self_model),{action:'locate',disabled:!component,reason:component?'Zlokalizuj ten komponent UI.':'Artefakt nie ma przypisanej instancji UI.'}));
    quick.append(menuButton('↔ Relacje',()=>help({relations:true}),{action:'relations'}));
  }
  if(record&&!isRelation){
    const metadata=record.metadata||{},fragment=metadata.source_workspace?.fragment||metadata.source_workspace?.deletable===false;
    const context=metadata.navigation_context||['ancestor','context_boundary'].includes(metadata.navigation_role);
    const exactSource=typeof subject?.ref==='object'&&['SOURCE_FILE','SOURCE_DIRECTORY'].includes(subject.ref.kind);
    const sourceRecord=exactSource?{...copy(record),metadata:{...copy(metadata),self_source:{path:subject.ref.id,kind:subject.ref.kind==='SOURCE_DIRECTORY'?'directory':'file'}}}:record;
    const boundSource=!metadata.self_model?.component_id&&[metadata.source_binding?.local_path,metadata.source_binding?.absolute_path,metadata.self_source?.path].some(path=>typeof path==='string'&&path.length>0);
    const sourceAvailable=Boolean(window.LionSourceExplorer)&&(!selfView||exactSource||boundSource);
    const sourceReason=selfView&&!exactSource&&!boundSource?'Brak pojedynczej tożsamości pliku. Komponent i jego pliki są odrębnymi artefaktami.':!window.LionSourceExplorer?'Eksplorator źródeł jest niedostępny.':'';
    const snapshotReason='To przypięta migawka. Przygotuj zmianę źródła albo nową rewizję zakresu.';
    const modelOptions=(action,extra={})=>({action,disabled:selfView||pinnedView||Boolean(context),reason:selfView?projectionReason:pinnedView?snapshotReason:context?'Przejdź do właściwego wnętrza obiektu kontekstu.':'',...extra});
    quick.append(menuButton('◇ Funkcjonalność',()=>window.LionFunctionalSpaces?.openForArtifact(copy(record),subject),{action:'functional-spaces',disabled:!window.LionFunctionalSpaces,reason:'Opis, stan przyszły, źródła i zadania zgodności.'}));
    quick.append(menuButton('⌘ Źródło',()=>window.LionSourceExplorer.openForArtifact(sourceRecord),{action:'source',disabled:!sourceAvailable,reason:sourceReason}));
    sourceActions.push(menuButton('Dokumentacja, kontrakt i zgodność',async()=>{
      let source_path;try{source_path=await window.LionSourceExplorer.sourcePathFor(sourceRecord);}catch(_){/* A conceptual artifact need not have one source. */}
      if(selfView&&source_path===undefined)throw Error('Nie potwierdzono źródła artefaktu; nie podmieniono go identyfikatorem projektu operatora.');
      if(!selfView)operatorAction(scene,()=>{})();
      window.LionDocumentation?.open({source_path,symbol:metadata.self_source?.qualified_name,...(!selfView?{artifact_id:record.id}:{})});
    },{action:'documentation',disabled:!window.LionDocumentation||selfView&&!sourceAvailable||pinnedView,reason:pinnedView?'Przypiętą dokumentację odczytasz w Help migawki. Bieżący edytor wymaga aktualnego źródła.':sourceReason}));
    if(metadata.candidate_path)sourceActions.push(menuButton('Sprawdź kandydacki cel importu',()=>window.LionSourceExplorer.analyze(metadata.candidate_path),{action:'candidate-source',disabled:selfView||!window.LionSourceExplorer,reason:selfView?projectionReason:'Kandydat importu nie potwierdza materialnego źródła.'}));
    modelActions.push(menuButton('Wejdź do wnętrza / analizuj plik',operatorAction(scene,()=>studio().executeAction('enter',{id:record.id})),modelOptions('enter')),
      menuButton('Metryki odległości i kątów',operatorAction(scene,()=>$('#structural-layout-button')?.click()),{action:'metrics',disabled:selfView||pinnedView,reason:selfView?projectionReason:pinnedView?'Geometria migawki jest lokalną perspektywą.':''}),
      menuButton(metadata.geometry_pinned?'Zwolnij przypiętą pozycję':'Przypnij pozycję w układzie',operatorAction(scene,()=>studio().setGeometryPinned(record.id,!metadata.geometry_pinned)),modelOptions('pin')),
      menuButton('Dodaj podobiekt do modelu',operatorAction(scene,()=>studio().executeAction('add-child',{id:record.id})),modelOptions('add-child')));
    dangerActions.push(menuButton('Usuń artefakt ze szkicu modelu…',operatorAction(scene,()=>studio().executeAction('delete-artifact',{id:record.id})),modelOptions('delete-artifact',{danger:true,reason:selfView?projectionReason:pinnedView?snapshotReason:'Usuwa obiekt ze szkicu; źródła pozostają na dysku.'})),
      menuButton('Zaplanuj usunięcie źródła / definicji…',operatorAction(scene,()=>window.LionSourceExplorer.planDeleteSource(record)),{action:'delete-source',disabled:selfView||pinnedView||context||fragment||!window.LionSourceExplorer,danger:true,reason:selfView?projectionReason:pinnedView?snapshotReason:fragment?'Fragment nie jest samodzielną definicją.':'Otwiera plan zmiany plików z możliwością przywrócenia.'}));
  }else if(record){
    relationActions.push(menuButton('Edytuj relację i kontrakt',operatorAction(scene,()=>studio().executeAction('edit-relation',{id:record.id})),{action:'edit-relation',disabled:selfView||pinnedView,reason:selfView?projectionReason:pinnedView?'Relacja pozostaje historyczna.':''}),
      menuButton('Izoluj relację i oba końce',()=>revealRelation(scene,record,{isolate:true}),{action:'isolate-relation',disabled:selfView,reason:selfView?projectionReason:''}),
      menuButton('Metryki długości i kierunku',operatorAction(scene,()=>$('#structural-layout-button')?.click()),{action:'metrics',disabled:selfView||pinnedView,reason:selfView?projectionReason:pinnedView?'Geometria migawki jest lokalną perspektywą.':''}));
    dangerActions.push(menuButton('Usuń relację ze szkicu',operatorAction(scene,()=>studio().executeAction('delete-relation',{id:record.id})),{action:'delete-relation',disabled:selfView||pinnedView||Boolean(record.metadata?.navigation_aggregate),reason:selfView?projectionReason:pinnedView?'Relacja pozostaje historyczna.':record.metadata?.navigation_aggregate?'Agregacja obejmuje relacje źródłowe; wybierz konkretną relację.':'',danger:true}));
  }
  body.append(quick);
  const blocked=[...quick.querySelectorAll('button')].filter(button=>button.disabled);
  if(blocked.length){const reasons=el('details',undefined,{class:'ma-quick-reasons'});reasons.append(el('summary',`Niedostępne działania: ${blocked.length}`));for(const button of blocked)reasons.append(el('p',button.title||button.textContent,{class:'ma-note'}));body.append(reasons);}
  body.append(cameraControls(scene,record,selection));
  if(selfView||pinnedView)body.append(el('p',pinnedView?'Migawka zachowuje historyczne źródła.':'Perspektywa aplikacji · model operatora pozostaje niezmieniony.',{class:'ma-context-note','data-ma-availability':selfView?'transient':'snapshot'}));
  if(sourceActions.length)body.append(actionGroup('Źródła i dokumentacja','source',sourceActions));
  if(modelActions.length)body.append(actionGroup('Model i geometria','model',modelActions));
  if(relationActions.length)body.append(actionGroup('Relacja i kontrakt','relations',relationActions));
  if(record){const providers=actionGroup('Operacje i kontrakty LPCL','providers'),area=el('div',undefined,{id:'ma-object-actions'});area.append(el('p','Odczyt dostępnych operacji…',{class:'ma-note'}));providers.querySelector('.ma-group-body').append(area);body.append(providers);}
  body.append(actionGroup('Przestrzeń pracy','workspace',[menuButton('Projekty i archiwum',openProjects),menuButton('Usługi i połączenia',()=>window.LionControlDeck?.open('services'))]));
  if(dangerActions.length)body.append(actionGroup('Usuwanie i plany zmian','danger',dangerActions,{danger:true}));
  const footer=el('footer',undefined,{class:'ma-footer'});footer.append(el('span','Kliknij węzeł, aby przejść do jego narzędzi.'),el('kbd','Esc'));menu.append(footer);
  menu.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();event.stopPropagation?.();closeMenu({restoreFocus:true});}});
  menu.addEventListener('toggle',refreshPanel,true);
  document.body.append(menu);refreshPanel();
  if(typeof ResizeObserver!=='undefined'){menuObserver=new ResizeObserver(positionPanel);menuObserver.observe(menu);menuObserver.observe(body);}
  quick.querySelector('button')?.focus();if(record)loadObjectActions(selection,menu,token,scene);
}
async function openProjects() {
  const dialog = el('dialog', undefined, {id: 'ma-projects', class: 'ma-dialog', 'aria-label': 'Projekty i archiwum'});
  if ($('#ma-projects')?.open) return;
  const heading = el('h2', 'Projekty i archiwum'), note = el('p', 'Archiwizacja usuwa model z aktywnej listy. Zachowuje rewizje i pliki źródłowe. Projekt startowy można archiwizować po wybraniu innego.'), rows = el('div'), status = el('p', '', {role: 'status'});
  const close = el('button', '×', {type:'button','aria-label':'Zamknij projekty (Esc)',title:'Zamknij (Esc)'}); close.onclick = () => dialog.close();
  const header=el('header');header.append(heading,close);
  dialog.append(header, note, rows, status); dialog.addEventListener('close', () => {if(!dialog.dataset.selfSuspended)dialog.remove();}); document.body.append(dialog); dialog.showModal();
  const run = fn => async () => { try { await fn(); } catch (error) { status.textContent = error.message || String(error); } };
  async function refresh() {
    const result = await api('/api/projects?include_archived=true'); rows.replaceChildren();
    for (const project of result.projects || []) {
      const row = el('div', undefined, {class: 'ma-project-row'}), text = el('div'); text.append(el('strong', project.name), el('small', `${project.archived ? 'ARCHIWUM' : 'AKTYWNY'} · r${project.revision}${result.default_project_id === project.id ? ' · STARTOWY' : ''}`)); row.append(text);
      if (!project.archived) {
        const open = el('button', 'Otwórz', {type: 'button'}); open.onclick = run(async () => { if (await studio().openSavedProject(project.id)) dialog.close(); });
        const start = el('button', 'Ustaw startowy', {type: 'button', disabled: result.default_project_id === project.id}); start.onclick = run(async () => { await api('/api/registry/default-project', {project_id: project.id}); await refresh(); }); row.append(open, start);
      }
      const archive = el('button', project.archived ? 'Przywróć model' : 'Archiwizuj model…', {type: 'button', class: project.archived ? '' : 'danger'});
      archive.onclick = run(async () => {
        if (!project.archived && project.id === studio().state.project.project_id && studio().state.dirty) throw Error('Zapisz lub odrzuć zmiany bieżącego modelu przed archiwizacją.');
        if (!project.archived && !window.confirm(`Archiwizować model „${project.name}”? Historia i pliki zostaną zachowane.`)) return;
        const response = await api('/api/projects/' + (project.archived ? 'restore-archive' : 'archive'), {project_id: project.id, expected_revision: project.revision});
        if (project.id === studio().state.project.project_id && !project.archived) {
          const active = response.projects.find(x => !x.archived && x.id !== project.id);
          if (active) await studio().openSavedProject(active.id);
        }
        await studio().refreshProjectList(); await refresh(); status.textContent = 'Zmieniono stan modelu; historia i źródła zachowane.';
      }); row.append(archive); rows.append(row);
    }
  }
  await run(refresh)();
}
function mount() {
  const button = el('button', 'Projekty / archiwum', {id: 'modeling-projects-button', type: 'button'}); button.onclick = () => openProjects().catch(error => notify(error.message, true));
  (document.querySelector('.commandbar .commands')||document.querySelector('.commandbar'))?.append(button);
  window.addEventListener('lion:contextmenu', event => openContext(event.detail.selection, event.detail.clientX, event.detail.clientY));
  $('#tree')?.addEventListener('contextmenu', event => { if(event.target.closest('input,textarea,[contenteditable=true]'))return; const row = event.target.closest('.tree-row'), control = row?.querySelector('[data-id]'); if (!control?.dataset.id) return; event.preventDefault(); studio().focusArtifact(control.dataset.id); openContext({type: 'artifact', id: control.dataset.id}, event.clientX, event.clientY); });
  document.addEventListener('pointerdown', event => { if (menu && !menu.contains(event.target) && event.button !== 2) closeMenu(); });
  document.addEventListener('keydown', event => { if ((event.key === 'ContextMenu' || event.shiftKey && event.key === 'F10') && document.activeElement === $('#scene')) { event.preventDefault(); const bounds = $('#scene').getBoundingClientRect(); openContext(studio().getSceneContext?.().selection || studio().state.selection, bounds.left + bounds.width / 2, bounds.top + bounds.height / 2); } });
  window.addEventListener('resize', positionPanel);
  window.visualViewport?.addEventListener('resize',positionPanel);
  window.visualViewport?.addEventListener('scroll',positionPanel);
  window.addEventListener('lion:selfprojection', closeMenu);
  window.addEventListener('lion:sourcechanged', event => {
    const change = event.detail || {};
    let banner = $('#ma-source-change');
    if (!banner) { banner = el('div', undefined, {id: 'ma-source-change', class: 'ma-source-change', role: 'status'}); document.querySelector('.workspace')?.insertBefore(banner, $('#canvas-wrap')); }
    if (!banner) return;
    banner.replaceChildren(el('span', `Źródło zmienione: ${change.path || 'plik'}. Bieżący model zachowuje wcześniejsze przypięcie.`));
    const open = el('button', 'Otwórz aktualne źródło', {type: 'button'});
    open.onclick = () => window.LionSourceExplorer?.open(change.path || '').catch(error => notify(error.message, true));
    const dismiss = el('button', 'Zamknij komunikat', {type:'button','data-window-control':'close'}); dismiss.onclick = () => banner.remove(); banner.append(open, dismiss);
    notify('Źródła zmienione; odczytaj nową migawkę, aby uzgodnić model i dokumentację.');
  });
  window.LionModelingActions = {openContext, closeMenu, openProjects, panelPlacement, positionPanel};
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once: true}); else mount();
