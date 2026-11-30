/* Durable functional definitions and pinned graph cuts share the Studio client.
 * This panel edits definitions, never source bytes or the operator's project. */
const $ = selector => document.querySelector(selector);
const copy = value => structuredClone(value);
const pretty = value => JSON.stringify(value, null, 2);
const state = {items: [], scopes: [], functionalityId: '', scopeId: '', draft: null, dirty: false, busy: false,
  tab: 'catalog', catalog: [], catalogTotal: 0, catalogQuery: '', catalogKind: '', describedOnly: false, selectedArtifactId: '', artifactDetail: null, artifactContext: null, compatibilityReceipt: null, descriptionDraft: null, descriptionDirty: false, rules: [], tasks: [], evaluation: null, ruleDraft: null, changes: [], bundle: null, changeDraft: '[]', changeTitle: 'Zmiana funkcjonalności', changeDirty: false, snapshots: [], snapshot: null, preview: false, comparison: null, compendium: null, seedsFound: [], membership: null};
const bookmarkKey = 'lion.functional-spaces.view.v2';
const artifactNames = new Map();
const cleanText = value => typeof value === 'string' ? value : '';
const shortRef = value => String(value || '').length > 36 ? String(value).slice(0, 18) + '…' + String(value).slice(-8) : String(value || '');
const kindLabels = {file:'Plik', source_file:'Plik źródłowy', source_fragment:'Fragment źródła', ui_component_definition:'Element interfejsu', FUNCTIONALITY:'Funkcjonalność', SCOPE:'Zakres'};
const kindLabel = value => kindLabels[value] || value || 'Artefakt';
const artifactName = (id, fallback) => artifactNames.get(id)?.name || fallback || shortRef(id);
function rememberArtifact(item) { if (item?.id || item?.artifact_id) artifactNames.set(item.id || item.artifact_id, item); }
function textList(values, empty = 'Nie opisano.') { return values?.length ? el('ul', {class:'fs-text-list'}, values.map(value => el('li', {}, typeof value === 'string' ? value : value.title || value.description || value.name || value.reason || 'Pozycja'))) : note(empty); }
function metric(label, value) { return el('div', {class:'fs-metric'}, el('strong', {}, value ?? '—'), el('span', {}, label)); }
function explanation(title, text, fallback = 'Uzupełnij opis w tej perspektywie.') { return el('section', {class:'fs-detail-section'}, el('h3', {}, title), note(text || fallback)); }
let searchToken = 0, bookmarkedSnapshot = null, sharedAnalysis = null, sharedAnalysisToken = 0;
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else if (['value', 'checked', 'disabled', 'hidden', 'open', 'tabIndex', 'type'].includes(key)) node[key] = value;
    else node.setAttribute(key, String(value));
  }
  for (const child of children.flat(Infinity)) if (child !== null && child !== undefined && child !== false) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
}
const note = text => el('p', {class: 'fs-note'}, text);
const row = (...children) => el('div', {class: 'fs-actions'}, children);
const button = (label, fn, attrs = {}) => el('button', {type: 'button', onclick: () => run(fn), ...attrs}, label);
const json = (title, value, open = false) => el('details', {class: 'fs-json', open}, el('summary', {}, title), el('pre', {}, pretty(value)));
const field = (label, control, hint) => el('label', {class: 'fs-field'}, el('span', {}, label), control, hint ? el('small', {}, hint) : null);
const input = (id, value, attrs = {}) => el('input', {id, value: value ?? '', ...attrs});
const select = (id, options, value, attrs = {}) => el('select', {id, ...attrs}, options.map(([id, label]) => el('option', {value: id, selected: String(id) === String(value) ? '' : undefined}, label)));
const identity = item => item?.artifact_id || item?.id || item?.identity_ref;
const seedId = seed => typeof seed === 'string' ? seed : seed?.artifact_id;
const hasSeed = id => (state.draft?.seeds || []).some(seed => seedId(seed) === id);
function resetChanges() { state.changes = []; state.bundle = null; state.changeDraft = '[]'; state.changeDirty = false; }
const definition = id => [...state.items, ...state.scopes].find(item => item.id === id);
function message(text, error = false) { $('#fs-status').textContent = text; $('#fs-status').classList.toggle('fs-error', error); }
async function api(operation, args = {}) {
  if (typeof window.LionStudio?.apiWorkbench !== 'function') throw Error('Studio jeszcze się uruchamia.');
  return window.LionStudio.apiWorkbench('/api/functional-spaces/' + operation, args);
}
function remember() {
  try { localStorage.setItem(bookmarkKey, pretty({functionalityId: state.functionalityId, scopeId: state.scopeId, snapshotId: state.preview ? null : state.snapshot?.id, tab: state.tab, selectedArtifactId: state.selectedArtifactId})); } catch (_) { /* Presentation remains usable without browser storage. */ }
}
function canLeave() { return !(state.dirty || state.changeDirty || state.descriptionDirty) || window.confirm('Opis artefaktu, zakres lub pakiet zmian ma niezapisany szkic. Odrzucić go i zmienić kontekst?'); }
async function run(fn) {
  if (state.busy) return;
  state.busy = true; $('#fs-content').inert = true; $('#fs-progress').hidden = false;
  try { return await fn(); } catch (error) { message(error.message || String(error), true); return false; }
  finally { state.busy = false; $('#fs-content').inert = false; $('#fs-progress').hidden = true; $('#fs-dirty').hidden = !(state.dirty || state.changeDirty || state.descriptionDirty); }
}
function markDirty() { state.dirty = true; $('#fs-dirty').hidden = false; }
function updateDraft(key, value) { state.draft[key] = value; markDirty(); }
function profileDefaults(profile = {}) { return {relation_kinds: [], direction: 'BOTH', max_depth: 2, max_nodes: 100, exclude_ids: [], ...copy(profile)}; }
function draftFor(item) { return {...copy(item), seeds: copy(item.seeds || []), profile: profileDefaults(item.profile)}; }
function descriptionDefaults(value = {}) {
  const d = value.description || value;
  return {present: cleanText(d.present), purpose: cleanText(d.purpose), future: cleanText(d.future), responsibilities: copy(d.responsibilities || []), inputs: copy(d.inputs || []), outputs: copy(d.outputs || []), compatibility: copy(d.compatibility || []), tags: copy(d.tags || []), generation: {number: 1, predecessor_id: '', goal: '', acceptance_criteria: [], ...copy(d.generation || {})}};
}
function modelReadonly(){return Boolean(state.artifactContext?.snapshot_id || state.artifactDetail?.context?.currentness==='CLIENT_DRAFT_NOT_PERSISTED');}
function updateDescription(key, value) { if(modelReadonly())return;state.descriptionDraft[key] = value; state.descriptionDirty = true; $('#fs-dirty').hidden = false; }
function updateGeneration(key, value) { if(modelReadonly())return;state.descriptionDraft.generation[key] = value; state.descriptionDirty = true; $('#fs-dirty').hidden = false; }
function descriptionText(id, value, onchange, rows = 3) { const control = el('textarea', {id, rows, ...((id.startsWith('fs-description-') || id.startsWith('fs-generation-')) && modelReadonly()?{readonly:''}:{}), oninput: event => onchange(event.target.value)}); control.value = value || ''; return control; }
function lines(value) { return String(value).split(/\r?\n/).map(text => text.trim()).filter(Boolean); }
function arrayField(label, id, values, update, hint) { return field(label, descriptionText(id, (values || []).join('\n'), value => update(lines(value)), 3), hint || 'Jedna pozycja w wierszu.'); }
async function loadCatalog() {
  const result = await api('catalog.list', {q: state.catalogQuery, kind: state.catalogKind, described_only: state.describedOnly, limit: 100, offset: 0});
  state.catalog = result.items || []; state.catalogTotal = result.total ?? state.catalog.length; state.catalog.forEach(rememberArtifact);
}
function sceneArtifactContext() {
  const shared = window.LionCommunication?.captureContext?.();
  if (shared && shared.selection_type === 'artifact') return shared;
  const scene = window.LionStudio?.getSceneContext?.() || window.LionStudio?.state || {}, selection = scene.selection;
  if (!['artifact','face'].includes(selection?.type)) return {selection_type: selection?.type || null};
  const record = scene.project?.artifacts?.find(item => item.id === (selection.artifact_id || selection.id));
  return {selection_type: 'artifact', record, artifact_id: record?.metadata?.artifact_registry?.artifact_id || record?.metadata?.functional_space?.artifact_id || null, project_id: scene.project?.project_id, object_id: record?.id, dirty:!scene.transient && Boolean(window.LionStudio?.state?.dirty), project:scene.project, snapshot_id: record?.metadata?.functional_space?.snapshot_id, snapshot_digest: record?.metadata?.functional_space?.snapshot_digest};
}
async function resolveArtifact(context) {
  const explicit = typeof context === 'object' && Object.hasOwn(context, 'artifact_id');
  const pinned = typeof context === 'string' ? context : explicit ? context.artifact_id : canonicalRecordId(context?.record);
  let args;
  if (pinned && !(context?.dirty && context?.project && context?.object_id && !context?.snapshot_id)) args = {artifact_id:pinned};
  else if (context?.project_id && context?.object_id) {
    args = {project_id:context.project_id, object_id:context.object_id, ...(context.dirty && context.project ? {project:copy(context.project)} : {})};
  } else throw Error('Wybierz artefakt na scenie albo w bazie. Relację analizujesz przez jej artefakty końcowe.');
  const result = await api('catalog.resolve', args), resolved = result.artifact || result.item || result;
  rememberArtifact(resolved);
  return resolved.artifact_id || resolved.id || result.artifact_id || pinned;
}
async function loadArtifact(id, context = null) {
  const result = await api('catalog.analyze', {artifact_id: id, ...(context?.dirty && context.project && !context.snapshot_id ? {project:copy(context.project)} : {}), ...(context?.snapshot_id ? {snapshot_id:context.snapshot_id, snapshot_digest:context.snapshot_digest} : {})});
  state.artifactDetail = result; state.selectedArtifactId = result.artifact?.id || result.artifact_id || id; state.artifactContext = context || null;
  if(context?.dirty && context.project && !context.snapshot_id){const node=context.project.artifacts?.find(item=>item.id===id || item.metadata?.artifact_registry?.artifact_id===id);state.artifactContext={...copy(context),artifact_id:node?.metadata?.artifact_registry?.artifact_id || null,object_id:node?.id,record:node};}
  rememberArtifact(result.artifact); state.descriptionDraft = descriptionDefaults(result.profile || {}); state.descriptionDirty = false;
  state.membership = {items: result.memberships?.items || result.memberships || []};
  for(const edge of result.relations?.items || []) rememberArtifact(edge.other_artifact);
  const memberships=state.membership.items, matching=memberships.find(item=>(item.scope?.id || item.scope_id)===state.scopeId) || memberships[0];
  const scopeId=matching?.scope?.id || matching?.scope_id;
  if(scopeId && definition(scopeId)){
    if(state.scopeId!==scopeId || !state.draft){state.scopeId=scopeId;state.functionalityId=definition(scopeId).functionality_id;state.draft=draftFor(definition(scopeId));state.dirty=false;resetChanges();await loadSnapshots();}
    const baseline=(context?.snapshot_id && state.snapshots.find(item=>item.id===context.snapshot_id)) || state.snapshots.find(item=>item.snapshot_role==='BASELINE' && item.intent==='AS_IS') || state.snapshots.find(item=>item.intent==='AS_IS');
    if(baseline && (!state.snapshot || !state.snapshot.members?.some(item=>identity(item)===state.selectedArtifactId))){state.snapshot=(await api('snapshot',{snapshot_id:baseline.id})).snapshot;state.preview=false;}
  }
  render(); remember(); return result;
}
async function selectArtifact(id, context = null, {guard = true} = {}) {
  if (guard && !canLeave()) return false;
  await loadArtifact(id, context); state.tab = 'current'; render(); message('Analiza: ' + artifactName(state.selectedArtifactId) + '. Opis, źródła, relacje i wymagania używają tej samej tożsamości.');
}
async function performArtifactAnalysis(context) {
  if (!canLeave()) return false;
  const selected = context || sceneArtifactContext();
  if (selected.selection_type && selected.selection_type !== 'artifact') throw Error('Zaznacz artefakt. Relacja ma osobną tożsamość i nie jest wpisem bazy artefaktów.');
  window.dispatchEvent(new CustomEvent('lion:panel-navigation',{detail:{panel:'functional-spaces'}}));
  const dialog = $('#functional-spaces'); if (!dialog.open) dialog.showModal();
  await loadList(); await loadCatalog(); const id = await resolveArtifact(selected); await selectArtifact(id, selected, {guard:false}); return true;
}
async function analyzeArtifact(context) { return run(()=>performArtifactAnalysis(context)); }
async function analyzeSelection() { return analyzeArtifact(sceneArtifactContext()); }
async function analyzeSelectionInOperation() { return performArtifactAnalysis(sceneArtifactContext()); }
function artifactHeader() {
  const host = $('#fs-artifact-context'); if (!host) return;
  const artifact = state.artifactDetail?.artifact;
  host.replaceChildren(artifact ? el('div', {class:'fs-context-identity'}, el('span', {class:'fs-context-icon','aria-hidden':'true'}, '◇'), el('div', {}, el('small', {}, 'ARTEFAKT ANALIZY'), el('strong', {}, artifact.name || artifactName(state.selectedArtifactId)), el('span', {}, `${kindLabel(artifact.kind)} · rewizja ${artifact.revision ?? '—'}`))) : el('div', {class:'fs-context-identity'}, el('span', {class:'fs-context-icon','aria-hidden':'true'}, '◇'), el('div', {}, el('strong', {}, 'Wybierz artefakt do analizy'), el('span', {}, 'Zaznacz go na scenie lub znajdź w bazie poniżej.'))),
    row(button('Analizuj zaznaczony na scenie', analyzeSelectionInOperation, {id:'fs-analyze-selection',class:'primary'}), ...(artifact ? [button('Odśwież analizę', async () => { if (canLeave()) await loadArtifact(state.selectedArtifactId, state.artifactContext); }, {'data-window-control':'refresh',id:'fs-refresh-artifact'})] : [])));
  if(state.artifactContext?.dirty && !state.artifactContext.snapshot_id)host.append(note('Analiza dokładnego szkicu projektu. Wpis kanoniczny i jego opis nie są automatycznie zapisywane.'));
  if (state.artifactContext?.snapshot_id) host.append(note('Analiza przypiętej migawki. Źródło i relacje zachowują wybraną wersję historyczną.'));
}
function renderCatalog() {
  const host = $('#fs-panel');
  const search = input('fs-catalog-query', state.catalogQuery, {type:'search',placeholder:'Nazwa, opis, ścieżka lub tożsamość',oninput:event => {state.catalogQuery=event.target.value;},onkeydown:event => {if(event.key==='Enter'){event.preventDefault();run(async()=>{await loadCatalog();renderCatalog();});}}});
  const kinds = [...new Set(state.catalog.map(item => item.kind).filter(Boolean))].sort();
  host.replaceChildren(el('div', {class:'fs-section-title'}, el('div', {}, el('h2', {}, 'Baza opisanych artefaktów'), note('Kod, dokumentacja, elementy UI i zakresy mają wspólną tożsamość. Otwórz wpis, aby przeanalizować jego rolę oraz kolejne generacje.')), el('span', {class:'fs-count'}, `${state.catalogTotal} wpisów`)),
    el('form', {class:'fs-catalog-filters',onsubmit:event=>{event.preventDefault();run(async()=>{await loadCatalog();renderCatalog();});}}, search,
      select('fs-catalog-kind', [['','Wszystkie rodzaje'], ...kinds.map(kind=>[kind,kindLabel(kind)])], state.catalogKind,{onchange:event=>{state.catalogKind=event.target.value;run(async()=>{await loadCatalog();renderCatalog();});}}),
      el('label', {class:'fs-check'}, input('fs-catalog-described', '', {type:'checkbox',checked:state.describedOnly,onchange:event=>{state.describedOnly=event.target.checked;run(async()=>{await loadCatalog();renderCatalog();});}}), 'Z zapisanym opisem'), el('button',{type:'submit',id:'fs-search-catalog'},'Szukaj')),
    el('div', {class:'fs-catalog-list'}, ...state.catalog.map(item=>el('article',{class:'fs-catalog-row','data-fs-catalog':item.id}, el('div',{class:'fs-catalog-summary'}, el('strong',{},item.name || artifactName(item.id)), el('span',{},kindLabel(item.kind)+(item.source?.path?' · '+item.source.path:'')), note(item.summary || (typeof item.description==='string'?item.description:item.description?.present || item.description?.purpose) || 'Brak opisu roli — otwórz analizę i uzupełnij.')), el('span',{class:'fs-badge '+(item.described?'is-described':'is-unclaimed')},item.described?'Opis zapisany':'Do opisania'), button('Analizuj',()=>selectArtifact(item.id),{'data-fs-analyze':item.id})))));
  if(!state.catalog.length) host.append(el('section',{class:'fs-empty'},el('h3',{},'Brak wpisów dla tego filtra'),note('Wyczyść filtr lub dodaj istniejące pliki do wspólnego rejestru.'),button('Dodaj pliki źródłowe',()=>{$('#fs-catalog-index').open=true;$('#fs-catalog-paths').focus();},{id:'fs-catalog-add-sources'})));
  if(state.catalogTotal>state.catalog.length) host.append(note(`Pokazano pierwsze ${state.catalog.length} wpisów. Zawęź wyszukiwanie, aby znaleźć kolejne artefakty.`));
  host.append(el('details',{id:'fs-catalog-index',class:'fs-card fs-rule-form'},el('summary',{},'＋ Dodaj istniejące pliki do bazy'),field('Ścieżki plików kodu, dokumentacji lub testów',descriptionText('fs-catalog-paths','',()=>{},3),'Jedna ścieżka w wierszu, względem katalogu źródeł Studio. Odczyt obserwuje pliki; nie zmienia ich treści.'),button('Odczytaj i dodaj do bazy',indexCatalogSources,{id:'fs-catalog-index-sources'})));
}
async function indexCatalogSources(){const paths=lines($('#fs-catalog-paths').value);if(!paths.length)throw Error('Podaj ścieżki istniejących plików.');const result=await api('index-sources',{paths});(result.items || []).forEach(rememberArtifact);await loadCatalog();renderCatalog();message(`Dodano lub odczytano ${result.items?.length || 0} plików.${result.omissions?.length?' Pominięto '+result.omissions.length+' wskazań.':''}`);if(result.omissions?.length)$('#fs-panel').append(json('Pominięte ścieżki',result.omissions,true));}
function requireArtifact(host) {
  if(state.artifactDetail?.artifact) return true;
  host.replaceChildren(el('section',{class:'fs-empty'},el('h2',{},'Analiza konkretnego artefaktu'),note('Najpierw wskaż artefakt. Dostępne będą opis aktualnej roli, model przyszłości, generacje i zadania zgodności.'),row(button('Analizuj zaznaczony na scenie',analyzeSelectionInOperation,{class:'primary'}),button('Wybierz z bazy',()=>{state.tab='catalog';render();},{id:'fs-choose-catalog'}))));return false;
}
async function saveDescription() {
  const artifact=state.artifactDetail?.artifact; if(!artifact)throw Error('Wybierz artefakt.');
  if(state.artifactContext?.snapshot_id || state.artifactDetail.context?.currentness==='CLIENT_DRAFT_NOT_PERSISTED')throw Error('Ten widok analizuje przypięty stan lub niezapisany szkic. Otwórz wpis z bazy, aby zmienić bieżący profil.');
  const result=await api('catalog.describe',{artifact_id:state.selectedArtifactId,description:copy(state.descriptionDraft),expected_revision:state.artifactDetail.profile?.revision || 0,expected_artifact_revision:artifact.revision});
  state.artifactDetail.profile=result.profile || result; state.descriptionDirty=false; await loadCatalog();render();message('Zapisano opis artefaktu. Opis bieżący, przyszłość i generacja tworzą jeden profil.');
}
function profileSaveRow(){return row(button('Zapisz opis i model artefaktu',saveDescription,{id:'fs-save-description',class:'primary',disabled:!!state.artifactContext?.snapshot_id || state.artifactDetail?.context?.currentness==='CLIENT_DRAFT_NOT_PERSISTED'}),button('Odrzuć szkic opisu',async()=>{if(canLeave())await loadArtifact(state.selectedArtifactId,state.artifactContext);},{id:'fs-discard-description',disabled:!state.descriptionDirty}),...(modelReadonly()?[button('Otwórz bieżący wpis do edycji',()=>selectArtifact(state.artifactContext?.artifact_id || state.selectedArtifactId),{id:'fs-open-live-profile',disabled:state.artifactDetail?.context?.currentness==='CLIENT_DRAFT_NOT_PERSISTED' && !state.artifactContext?.artifact_id})]:[]));}
function relationCards(relations, pinnedContext = state.artifactContext?.snapshot_id ? {snapshot_id:state.artifactContext.snapshot_id,snapshot_digest:state.artifactContext.snapshot_digest} : state.artifactContext?.dirty ? copy(state.artifactContext) : null) {
  const values=Array.isArray(relations)?relations:relations?.items || [];
  if(!values.length)return note('W rejestrze nie zapisano relacji tego artefaktu. Brak relacji nie potwierdza braku zależności w kodzie.');
  const activeScene=window.LionStudio?.getSceneContext?.() || window.LionStudio?.state || {};
  return el('div',{class:'fs-relation-list'},values.map(edge=>{
    const source=edgeEndpoint(edge.source || edge.source_id),target=edgeEndpoint(edge.target || edge.target_id);if(edge.other_artifact)rememberArtifact(edge.other_artifact);
    const other=edge.other_artifact?.id || (source===state.selectedArtifactId?target:target===state.selectedArtifactId?source:null),choices=other?[other]:[source,target].filter(Boolean);
    const knownEdge=activeScene.project?.relations?.some(item=>item.id===edge.id),historicalOutside=edge.other_artifact?.kind==='BOUNDARY_PIN';
    return el('article',{class:'fs-relation-row'},el('span',{class:'fs-badge'},edge.kind || edge.relation_kind || 'Relacja'),el('span',{},artifactName(source)+' → '+artifactName(target)),edge.description?note(edge.description):null,el('small',{},edge.qualification==='CANDIDATE'?'Kandydat':edge.qualification==='PROPOSED'?'Propozycja':'Relacja w rejestrze'),
      row(...choices.map(id=>button('Analizuj '+artifactName(id),()=>selectArtifact(id,pinnedContext),{'data-fs-related-artifact':id,disabled:historicalOutside && !!pinnedContext,title:historicalOutside?'Końcowy artefakt jest poza tą migawką.':''})),...(knownEdge && window.LionStudio?.selectRelation?[button('Zaznacz relację na scenie',async()=>{const selected=window.LionStudio.selectRelation(edge.id);if(selected!==false)$('#functional-spaces').close();},{'data-fs-select-edge':edge.id})]:[])));
  }));
}
function evidenceSections(evidence) {
  const groups=[['code','Kod i struktura'],['documentation','Dokumentacja'],['tests','Źródła testów'],['contracts','Kontrakty'],['dependencies','Zależności i kandydaci']];
  return el('section',{class:'fs-card'},el('h3',{},'Podstawa analizy'),note('Obserwacje struktury i zarejestrowane powiązania. Źródło testu nie jest wynikiem jego uruchomienia.'),el('div',{class:'fs-evidence-groups'},groups.map(([key,title])=>el('details',{class:'fs-evidence-group',open:(evidence[key] || []).length>0 && key==='code'},el('summary',{},`${title} · ${(evidence[key] || []).length}`),...(evidence[key] || []).map(item=>el('article',{class:'fs-evidence-item'},el('strong',{},item.name || item.path || artifactName(item.artifact_id) || item.id || title),note([item.path,item.line?'wiersz '+item.line:null].filter(Boolean).join(' · ')),el('span',{class:'fs-badge'},item.qualification==='STATIC_CANDIDATE'?'Kandydat ze źródła':item.basis==='REGISTERED_RELATION'?'Zarejestrowana relacja':item.historical?'Źródło historyczne':'Źródło / przypięcie'),item.currentness?note(item.currentness):null,item.symbols?.length?textList(item.symbols.slice(0,8).map(symbol=>`${symbol.name || symbol.kind} · wiersz ${symbol.line || symbol.start_line || '?'}`)):null))))),
    (evidence.gaps || []).length?el('div',{class:'fs-evidence-gaps'},el('h4',{},'Nieustalone elementy'),textList(evidence.gaps)):null);
}
function mountSharedAnalysis(host){
  const token=sharedAnalysisToken,artifact=state.artifactDetail?.artifact,context=state.artifactContext||{};
  if(!artifact)return;
  Promise.all([import('./artifact-analysis.js'),import('./branch-development.js')]).then(async([module,branch])=>{
    const client=branch.createBranchClient((path,body)=>window.LionStudio.apiWorkbench(path,body));
    const historical=Boolean(context.snapshot_id),ref=historical?
      {kind:'FUNCTIONAL_OBJECT',id:artifact.id,snapshot_id:context.snapshot_id,snapshot_digest:context.snapshot_digest}:context.project_id&&context.object_id?
      {kind:'ARTIFACT',id:context.object_id}:{kind:'REGISTRY',id:artifact.id};
    let subject;
    try{subject=await client.resolveSelection(ref,{...(ref.kind==='ARTIFACT'?{project_id:context.project_id,...(context.dirty&&context.project?{project:context.project}:{})}:{}),...(historical?{snapshot_id:context.snapshot_id,snapshot_digest:context.snapshot_digest}:{})},historical?'HISTORY':'PANEL');}
    catch(error){if(token===sharedAnalysisToken&&host.isConnected)host.textContent=error.message;return;}
    if(token!==sharedAnalysisToken||!host.isConnected)return;
    sharedAnalysis=module.mountArtifactAnalysis({host,client,getSubject:()=>subject,getContext:()=>ref.kind==='ARTIFACT'?{project_id:context.project_id,...(context.dirty&&context.project?{project:context.project}:{})}:{},readOnly:historical});
  }).catch(error=>{if(token===sharedAnalysisToken&&host.isConnected)host.textContent='Analiza niedostępna: '+error.message;});
}
function renderCurrent() {
  const host=$('#fs-panel');if(!requireArtifact(host))return;
  const detail=state.artifactDetail,artifact=detail.artifact,d=state.descriptionDraft,source=detail.source || {},evidence=detail.evidence || {},relations=Array.isArray(detail.relations)?detail.relations:detail.relations?.items || [],memberships=Array.isArray(detail.memberships)?detail.memberships:detail.memberships?.items || [];
  host.replaceChildren(el('h2',{},'Aktualna rola i zależności'),el('div',{class:'fs-metrics'},metric('Rewizja artefaktu',artifact.revision),metric('Relacje',relations.length),metric('Zakresy funkcjonalne',memberships.length),metric('Opis',['STALE_ARTIFACT_REVISION','STALE_SOURCE','SOURCE_UNAVAILABLE','SOURCE_COVERAGE_INCOMPLETE'].includes(detail.profile?.currentness)?'Wymaga przeglądu':detail.profile?.revision?'Zapisany':'Do uzupełnienia')),
    el('div',{class:'fs-detail-columns'},el('section',{class:'fs-card'},field('Co ten artefakt robi teraz?',descriptionText('fs-description-present',d.present,value=>updateDescription('present',value),4)),field('Cel / odpowiedzialność',descriptionText('fs-description-purpose',d.purpose,value=>updateDescription('purpose',value),2)),arrayField('Odpowiedzialności','fs-description-responsibilities',d.responsibilities,value=>updateDescription('responsibilities',value))),
      el('section',{class:'fs-card'},el('h3',{},'Źródło i pochodzenie'),note(source.path || artifact.sources?.[0]?.path || 'Brak potwierdzonego przypięcia do pliku.'),note(({SOURCE_SNAPSHOT:'Źródło odczytane',PIN_ONLY:'Dostępne przypięcie źródła',UNAVAILABLE:'Źródło niedostępne',EXTERNAL_PIN_ONLY:'Źródło poza aktywnym katalogiem',HISTORICAL_SOURCE_NOT_FROZEN:'Migawka nie zachowuje bajtów źródła'})[source.status] || source.status || ''),...(detail.profile?.changed_sources?.length?[note('Źródła wymagające przeglądu: '+detail.profile.changed_sources.map(item=>typeof item==='string'?item:item.path || item.artifact_id).join(', '))]:[]),...(source.path?[button('Otwórz PLIK · STRUKTURA · PLAN ZMIANY',()=>openCurrentSource(),{id:'fs-open-current-source'})]:[]),el('h3',{},'Wejścia i wyjścia'),arrayField('Wejścia','fs-description-inputs',d.inputs,value=>updateDescription('inputs',value)),arrayField('Wyjścia','fs-description-outputs',d.outputs,value=>updateDescription('outputs',value)))),profileSaveRow(),
    evidenceSections(evidence),el('section',{class:'fs-card'},el('h3',{},'Relacje i zależności'),relationCards(relations)),el('section',{class:'fs-card'},el('h3',{},'Przynależność do funkcjonalności'),...memberships.map(item=>el('div',{class:'fs-membership-row'},el('div',{},el('strong',{},item.functionality?.name || definition(item.functionality_id)?.name || item.scope?.name || definition(item.scope_id)?.name || 'Zakres funkcjonalny'),note(item.scope?.name || definition(item.scope_id)?.name || '')),item.snapshot_id?button('Otwórz przypięty zakres',async()=>{await chooseScope(item.scope?.id || item.scope_id,{guard:false});await chooseSnapshot(item.snapshot_id);},{'data-fs-membership':item.snapshot_id}):null)),!memberships.length?note('Artefakt nie ma jeszcze utrwalonej przynależności. Możesz dodać go do istniejącego zakresu.'):null,button('Dodaj do wybranego zakresu',addSelectedToScope,{id:'fs-add-analysis-to-scope',disabled:!state.scopeId})),
    el('details',{class:'fs-technical'},el('summary',{},'Pochodzenie analizy i identyfikatory'),note(state.selectedArtifactId),note('Opis jest deklaracją operatora. Zapisane relacje i obserwacje źródła nie są dowodem uruchomienia funkcji.'),json('Dowody i obserwacje',evidence),json('Dane właściciela', {source,knowledge:detail.knowledge || [],actions:detail.actions || []})));
  const analysisHost=el('div',{id:'fs-artifact-analysis'});host.append(analysisHost);mountSharedAnalysis(analysisHost);
}
async function openCurrentSource(){
  if(!window.LionSourceExplorer?.openForArtifact)throw Error('Eksplorator źródeł jeszcze się uruchamia.');
  let record=copy(state.artifactDetail.artifact);
  if(state.artifactContext?.snapshot_id){const snapshot=(await api('snapshot',{snapshot_id:state.artifactContext.snapshot_id})).snapshot;if(snapshot.digest!==state.artifactContext.snapshot_digest)throw Error('Pin migawki zmienił się.');const member=snapshot.members.find(item=>identity(item)===state.selectedArtifactId);if(!member?.source?.content_ref)throw Error('Ta migawka nie zawiera zamrożonego źródła artefaktu.');record=memberArtifact(member,snapshot);}
  const opened=await window.LionSourceExplorer.openForArtifact(record);if(opened!==false)$('#functional-spaces').close();
}
async function addSelectedToScope(){const id=state.selectedArtifactId;if(!id || !state.scopeId)throw Error('Wybierz artefakt i zakres.');await chooseScope(state.scopeId);if(!hasSeed(id))state.draft.seeds.push(id);markDirty();state.tab='scope';render();message('Dodano artefakt do szkicu zakresu. Zapisz definicję, a potem utrwal nową migawkę.');}
function renderFuture(){const host=$('#fs-panel');if(!requireArtifact(host))return;const d=state.descriptionDraft;host.replaceChildren(el('h2',{},'Model przyszłości artefaktu'),note('Cel przyszłej wersji jest opisem planowanym. Aktualny opis i historia pozostają oddzielnie dostępne.'),el('section',{class:'fs-card'},field('Docelowe zachowanie i struktura',descriptionText('fs-description-future',d.future,value=>updateDescription('future',value),6)),arrayField('Warunki zachowania kompatybilności','fs-description-compatibility',d.compatibility,value=>updateDescription('compatibility',value),'Wymagania dotyczące kontraktów, danych, użytkowników lub zależnych artefaktów. Jedno wymaganie w wierszu.')),profileSaveRow(),row(button('Zaplanuj zadania zgodności',async()=>{await loadCompatibility();state.tab='triggers';render();},{id:'fs-future-compatibility'}),button('Przejdź do generacji',()=>{state.tab='generation';render();},{id:'fs-future-generation'})),explanation('Weryfikacja przyszłego stanu','Zadania łączą wymagania z testami, dokumentacją, kontraktami i przeglądem. Zamknięcie zadania wymaga wskazania dowodu.'));}
function renderGeneration(){const host=$('#fs-panel');if(!requireArtifact(host))return;const d=state.descriptionDraft.generation;host.replaceChildren(el('h2',{},'Generacje i kryteria przyjęcia'),note('Generacja opisuje następną realizację tej samej odpowiedzialności. Nie tworzy automatycznie nowego pliku ani nie uruchamia modelu.'),el('section',{class:'fs-card'},el('div',{class:'fs-fields'},field('Numer planowanej generacji',input('fs-generation-number',d.number,{type:'number',min:1,max:100000,disabled:modelReadonly(),oninput:event=>updateGeneration('number',Number(event.target.value))})),field('Artefakt poprzednika',input('fs-generation-predecessor',d.predecessor_id,{placeholder:'Kanoniczna tożsamość, jeśli istnieje',disabled:modelReadonly(),oninput:event=>updateGeneration('predecessor_id',event.target.value)}))),field('Cel generacji',descriptionText('fs-generation-goal',d.goal,value=>updateGeneration('goal',value),4)),arrayField('Kryteria przyjęcia','fs-generation-acceptance',d.acceptance_criteria,value=>updateGeneration('acceptance_criteria',value),'Jedno sprawdzalne kryterium w wierszu.')),profileSaveRow(),row(button('Pokaż zadania generacji',async()=>{await loadCompatibility();state.tab='triggers';render();},{id:'fs-generation-tasks'}),button('Historia przypiętych stanów',()=>{state.tab='history';render();},{id:'fs-generation-history'})));}
async function loadCompatibility(){if(state.artifactDetail?.context?.currentness==='CLIENT_DRAFT_NOT_PERSISTED'){state.rules=[];state.tasks=[];return;}const args=state.selectedArtifactId?{artifact_id:state.selectedArtifactId}:{};const [rules,tasks]=await Promise.all([api('compatibility.rules',args),api('compatibility.tasks',args)]);state.rules=rules.items || [];state.tasks=tasks.items || [];}
function snapshotContainsSelected(){return !state.selectedArtifactId || Boolean(state.snapshot?.members?.some(member=>identity(member)===state.selectedArtifactId));}
async function evaluateCompatibility(){
  if(!state.snapshot || state.preview)throw Error('Wybierz utrwaloną migawkę zakresu w zakładce Migawki. Ocena porówna jej przypięte źródła ze stanem aktualnym.');
  if(!snapshotContainsSelected())throw Error('Wybrana migawka nie obejmuje analizowanego artefaktu. Wybierz jego zakres lub dodaj go do zakresu i ustaw bazę zgodności.');
  const intent=$('#fs-trigger-intent')?.value || 'AS_IS';
  const result=await api('compatibility.evaluate',{snapshot_id:state.snapshot.id,...(state.selectedArtifactId?{artifact_id:state.selectedArtifactId}:{}),intent,...(intent!=='AS_IS' && state.selectedArtifactId ? {proposed_changes:[{artifact_id:state.selectedArtifactId,change_kind:'ARTIFACT_CHANGED',description:intent==='GENERATION'?state.descriptionDraft?.generation?.goal || 'Planowana generacja':state.descriptionDraft?.future || 'Planowana zmiana modelu'}]} : {}),generation:intent==='AS_IS'?0:state.descriptionDraft?.generation?.number || 1,persist:true});
  state.evaluation=result;await loadCompatibility();renderTriggers();message(`Ocena zakończona. Zdarzenia: ${result.events?.length || 0}; zadania: ${result.items?.length || 0}.`);
}
function ruleBody(rule){return Object.fromEntries(['id','name','description','enabled','artifact_ids','paths','relation_kinds','events','tasks'].filter(key=>rule[key]!==undefined).map(key=>[key,copy(rule[key])]));}
async function toggleRule(rule){await api('compatibility.save-rule',{rule:{...ruleBody(rule),enabled:!rule.enabled},expected_revision:rule.revision});await loadCompatibility();renderTriggers();message(rule.enabled?'Wyłączono regułę. Istniejące zadania pozostają w historii.':'Włączono regułę zgodności.');}
async function editRule(rule){state.ruleDraft=copy(rule);renderTriggers();$('#fs-compatibility-rule-editor').open=true;$('#fs-rule-name').focus();}
async function saveRule(){
  const title=$('#fs-rule-name').value.trim(),paths=lines($('#fs-rule-paths').value),taskTitle=$('#fs-rule-task-title').value.trim();if(!title || !taskTitle)throw Error('Podaj nazwę reguły i zadanie po zmianie.');
  const base=state.ruleDraft,task={...(base?.tasks?.[0]?copy(base.tasks[0]):{}),key:base?.tasks?.[0]?.key || 'compatibility-review',title:taskTitle,kind:$('#fs-rule-task-kind').value,description:$('#fs-rule-task-description').value};
  const rule={...(base?ruleBody(base):{}),name:title,enabled:base?.enabled ?? true,events:[$('#fs-rule-event').value],paths,artifact_ids:base?copy(base.artifact_ids || []):state.selectedArtifactId?[state.selectedArtifactId]:[],tasks:[task]};
  if(!paths.length&&!rule.artifact_ids.length)throw Error('Wskaż artefakt albo dokładne ścieżki plików.');await api('compatibility.save-rule',{rule,expected_revision:base?.revision || 0});state.ruleDraft=null;await loadCompatibility();renderTriggers();message('Zapisano regułę zgodności. Ocena zmiany utworzy zadania dla pasujących zdarzeń.');
}
async function updateTask(task,status){
  const ref=document.getElementById('fs-task-proof-'+task.id)?.value?.trim(),description=document.getElementById('fs-task-evidence-description-'+task.id)?.value?.trim(),result=document.getElementById('fs-task-result-'+task.id)?.value;
  if(status==='DONE' && (!ref || !description))throw Error('Wskaż dowód i opisz wykonane sprawdzenie.');
  if(ref && !description)throw Error('Opisz, co potwierdza wskazany dowód.');
  if(task.kind==='TEST' && ref && !result)throw Error('Wybierz wynik zgłaszanego testu.');
  if(task.kind==='TEST' && status==='DONE' && result!=='PASS')throw Error('Zakończenie zadania testowego wymaga jawnego wyniku PASS. Wynik FAIL lub BLOCKED zapisz w zadaniu w toku.');
  await api('compatibility.update-task',{id:task.id,expected_revision:task.revision,status,...(ref?{evidence:[{kind:task.kind==='TEST'?'TEST_RESULT':'MANUAL_REVIEW',ref,description,...(task.kind==='TEST'?{result}:{})}]}:{})});await loadCompatibility();renderTriggers();
}
function renderTriggers(){const host=$('#fs-panel'),artifact=state.artifactDetail?.artifact,draft=state.ruleDraft,template=draft?.tasks?.[0],isDraft=state.artifactDetail?.context?.currentness==='CLIENT_DRAFT_NOT_PERSISTED';const statuses={OPEN:'Do wykonania',IN_PROGRESS:'W toku',DONE:'Zakończone',WAIVED:'Odstąpiono'};host.replaceChildren(el('h2',{},'Reguły zgodności i zadania po zmianie'),note(artifact?`Kontekst: ${artifact.name || artifactName(artifact.id)}. Reguła łączy zdarzenie zmiany z obowiązkiem sprawdzenia zależności.`:'Wybierz artefakt, aby filtrować reguły i zadania. Możesz też utworzyć regułę dla dokładnych ścieżek.'),isDraft?note('Analizujesz niezapisany szkic. Zapisz projekt, aby przypisać reguły do trwałych tożsamości; analiza szkicu nie tworzy reguł dla zapisanej wersji.'):null,el('div',{class:'fs-metrics'},metric('Reguły',state.rules.length),metric('Otwarte zadania',state.tasks.filter(task=>['OPEN','IN_PROGRESS'].includes(task.status)).length),metric('Migawka odniesienia',state.snapshot&&!state.preview?'Wybrana':'Wybierz')),
    el('section',{class:'fs-card'},el('h3',{},'Sprawdź zmiany względem migawki'),note(!snapshotContainsSelected()?'Wybrana migawka nie obejmuje analizowanego artefaktu. Wybierz jego zakres lub dodaj artefakt do zakresu.':state.snapshot&&!state.preview?`${definition(state.scopeId)?.name || 'Zakres'} · ${state.snapshot.created_at || 'przypięty stan'}`:'Wybierz migawkę w historii zakresu. Reguły nie tworzą domniemanej bazy odniesienia.'),row(field('Ocena dla',select('fs-trigger-intent',[['AS_IS','Stanu aktualnego'],['TARGET','Modelu przyszłości'],['GENERATION','Generacji']],'AS_IS')),button('Ustaw bazę zgodności',captureCompatibilityBaseline,{id:'fs-set-compatibility-baseline',disabled:!state.scopeId || state.dirty}),button('Wykryj zmiany i utwórz zadania',evaluateCompatibility,{id:'fs-evaluate-compatibility',class:'primary',disabled:!state.snapshot || state.preview || !snapshotContainsSelected()}),button('Odśwież reguły i zadania',async()=>{await loadCompatibility();renderTriggers();},{'data-window-control':'refresh',id:'fs-refresh-compatibility'}))),
    el('section',{class:'fs-card'},el('h3',{},'Reguły dla tego kontekstu'),...state.rules.map(rule=>el('article',{class:'fs-rule-row'},el('strong',{},rule.name),note((rule.events || []).join(', ')+' · '+(rule.enabled?'aktywna':'wyłączona')),textList((rule.tasks || []).map(task=>task.title)),row(button(rule.enabled?'Wyłącz regułę':'Włącz regułę',()=>toggleRule(rule),{'data-fs-toggle-rule':rule.id}),...((rule.tasks || []).length===1 && (rule.events || []).length===1?[button('Edytuj regułę',()=>editRule(rule),{'data-fs-edit-rule':rule.id})]:[])),el('details',{class:'fs-technical'},el('summary',{},'Zakres reguły'),textList([...(rule.paths || []),...(rule.artifact_ids || []).map(id=>artifactName(id))])))),!state.rules.length?note('Nie ma zapisanej reguły. Dodaj obowiązek testu, aktualizacji dokumentacji lub przeglądu kontraktu.'):null),
    el('details',{id:'fs-compatibility-rule-editor',class:'fs-card fs-rule-form',open:!!draft || !state.rules.length},el('summary',{},draft?'Edytuj regułę zadania po zmianie':'＋ Utwórz regułę zadania po zmianie'),field('Nazwa reguły',input('fs-rule-name',draft?.name || '',{placeholder:'Np. Zachowaj kontrakt brokera'})),field('Zdarzenie',select('fs-rule-event',[['SOURCE_CHANGED','Zmiana zawartości pliku'],['ARTIFACT_CHANGED','Zmiana artefaktu w rejestrze'],['RELATION_CHANGED','Zmiana relacji']],draft?.events?.[0] || 'SOURCE_CHANGED')),field('Dodatkowe ścieżki plików',descriptionText('fs-rule-paths',(draft?.paths || []).join('\n'),()=>{},2),'Dokładne ścieżki względem źródeł. Wybrany artefakt jest automatycznie zakresem reguły.'),el('div',{class:'fs-fields'},field('Zadanie po zmianie',input('fs-rule-task-title',template?.title || '',{placeholder:'Np. Sprawdź wymianę wiadomości'})),field('Rodzaj zadania',select('fs-rule-task-kind',[['TEST','Test'],['CONTRACT','Kontrakt'],['DOCUMENTATION','Dokumentacja'],['REVIEW','Przegląd'],['GENERATION','Generacja']],template?.kind || 'TEST'))),field('Sposób sprawdzenia',descriptionText('fs-rule-task-description',template?.description || '',()=>{},3)),row(button(draft?'Zapisz rewizję reguły':'Zapisz regułę',saveRule,{id:'fs-save-compatibility-rule',class:'primary',disabled:isDraft}),...(draft?[button('Anuluj edycję reguły',()=>{state.ruleDraft=null;renderTriggers();},{id:'fs-cancel-rule-edit'})]:[]))),
    el('section',{class:'fs-card'},el('h3',{},'Zadania wynikające ze zmian'),...state.tasks.map(task=>el('article',{class:'fs-task-row','data-fs-task':task.id},el('div',{class:'fs-section-title'},el('strong',{},task.title),el('span',{class:'fs-badge'},statuses[task.status] || task.status)),note(task.description || ''),task.target_path || task.target_artifact_id?note('Dotyczy: '+(task.target_path || artifactName(task.target_artifact_id))):null,note(({PLANNED_NOT_OBSERVED:'Planowane — zmiana jeszcze niezaobserwowana',CURRENT_OBSERVATION:'Zgodne z ostatnią obserwacją',RULE_CHANGED:'Reguła zmieniła się — wymaga ponownej oceny',SOURCE_CHANGED_AGAIN:'Plik ponownie zmieniony — wymaga ponownej oceny',ARTIFACT_CHANGED_AGAIN:'Artefakt ponownie zmieniony — wymaga ponownej oceny',RELATION_CHANGED_AGAIN:'Relacja ponownie zmieniona — wymaga ponownej oceny'})[task.currentness] || task.currentness || ''),note(`${task.kind || 'REVIEW'} · ${task.intent || 'AS_IS'} · generacja ${task.generation || 1}`),...(task.evidence?.length?[textList(task.evidence.map(item=>`${item.ref || ''}${item.description?' — '+item.description:''}`))]:[]),...(['DONE','WAIVED'].includes(task.status)?[]:[field('Dowód sprawdzenia',input('fs-task-proof-'+task.id,'',{placeholder:'Identyfikator raportu, testu lub przeglądu'})),field('Opis wykonanego sprawdzenia',descriptionText('fs-task-evidence-description-'+task.id,'',()=>{},2),'To jest zgłoszenie operatora. Aplikacja nie uruchamia testu na podstawie tego pola.'),...(task.kind==='TEST'?[field('Zgłaszany wynik testu',select('fs-task-result-'+task.id,[['','Wybierz wynik'],['PASS','PASS — zaliczony'],['FAIL','FAIL — niezaliczony'],['BLOCKED','BLOCKED — zablokowany']],''))]:[]),row(button(task.status==='IN_PROGRESS'?'Zapisz dowód / wynik w toku':'Rozpocznij',()=>updateTask(task,'IN_PROGRESS'),{'data-fs-task-start':task.id}),button('Zakończ ze wskazanym dowodem',()=>updateTask(task,'DONE'),{'data-fs-task-done':task.id,disabled:task.currentness==='PLANNED_NOT_OBSERVED',title:task.currentness==='PLANNED_NOT_OBSERVED'?'Zadanie przyszłej zmiany wymaga jej zaobserwowania.':''}))]))),!state.tasks.length?note('Brak zadań dla tego kontekstu. Zapisz regułę, a następnie oceń stan względem migawki.'):null));
    if(state.evaluation?.uncovered_events?.length)host.append(el('section',{class:'fs-card fs-uncovered'},el('h3',{},'Zmiany bez reguł zgodności'),note('Dla '+state.evaluation.uncovered_events.length+' zdarzeń nie utworzono obowiązków. Uzupełnij reguły, aby objąć je analizą.'),textList(state.evaluation.uncovered_events.map(event=>`${artifactName(event.artifact_id)} · ${event.change_kind}`))));
    if(state.evaluation)host.append(el('details',{class:'fs-technical'},el('summary',{},'Ostatnia ocena zmian'),note(`${state.evaluation.events?.length || 0} wykrytych zdarzeń`),json('Zdarzenia i podsumowanie',{events:state.evaluation.events,summary:state.evaluation.summary})));
}
async function loadList({preserve = true} = {}) {
  const result = await api('list'); state.items = result.items || []; state.scopes = result.scopes || [];
  if (!preserve || !state.items.some(item => item.id === state.functionalityId)) state.functionalityId = state.items[0]?.id || '';
  const scopes = state.scopes.filter(item => item.functionality_id === state.functionalityId);
  if (!preserve || !scopes.some(item => item.id === state.scopeId)) state.scopeId = scopes[0]?.id || '';
  renderLibrary();
}
async function chooseFunction(id) {
  if (!canLeave()) return false;
  state.functionalityId = id; state.scopeId = state.scopes.find(item => item.functionality_id === id)?.id || '';
  state.membership = null; resetChanges(); state.snapshot = null; state.comparison = null; state.compendium = null;
  if (state.scopeId) await chooseScope(state.scopeId, {guard: false}); else { state.draft = draftFor(definition(id)); state.dirty = false; render(); }
}
async function chooseScope(id, {guard = true} = {}) {
  if (guard && !canLeave()) return false;
  const result = await api('get', {id}); state.scopeId = id; state.functionalityId = result.definition.functionality_id;
  state.draft = draftFor(result.definition); state.dirty = false; resetChanges(); state.snapshot = null; state.preview = false; state.comparison = null; state.compendium = null; state.tab = 'scope';
  await loadSnapshots(); render(); remember();
}
async function loadSnapshots() {
  state.snapshots = state.scopeId ? (await api('snapshots', {scope_id: state.scopeId})).items || [] : [];
}
function renderLibrary() {
  const host = $('#fs-library'); if (!host) return;
  host.replaceChildren(el('h3', {}, 'Warsztat artefaktu'),button('Baza artefaktów',async()=>{await loadCatalog();state.tab='catalog';render();},{id:'fs-library-catalog',class:'fs-function-button','aria-current':String(state.tab==='catalog')}),
    note('1. Wybierz artefakt\n2. Opisz rolę i przyszłość\n3. Określ zadania po zmianie'),
    el('h3',{class:'fs-library-heading'},'Zakresy funkcjonalne'),note('Wspólny zbiór kodu, opisów, kontraktów i testów.'),
    ...state.items.map(item => {
      const group = el('section', {class: 'fs-function'});
      group.append(button(item.name, () => chooseFunction(item.id), {class: 'fs-function-button', 'data-fs-function': item.id, 'aria-current': String(item.id === state.functionalityId)}));
      if (item.id === state.functionalityId) group.append(...state.scopes.filter(scope => scope.functionality_id === item.id).map(scope => button(`${scope.name} · r${scope.revision}`, () => chooseScope(scope.id), {class: 'fs-scope-button', 'data-fs-scope': scope.id, 'aria-current': String(scope.id === state.scopeId)})));
      return group;
    }), button('＋ Funkcjonalność', () => beginDefinition('FUNCTIONALITY'), {id: 'fs-new-function'}),
    button('＋ Zakres funkcjonalności', () => beginDefinition('SCOPE'), {id: 'fs-new-scope', disabled: !state.functionalityId}));
  if (!state.items.length) host.append(note('Zakres pozwala przypiąć współpracujące artefakty i porównywać ich stany w czasie.'));
}
function render() {
  renderLibrary();
  const functionItem = definition(state.functionalityId), scopeItem = definition(state.scopeId);
  $('#fs-context').textContent = functionItem ? `${functionItem.name}${scopeItem ? ' / ' + scopeItem.name : ''}` : 'Wspólne zakresy kodu, opisów, kontraktów i historii';
  $('#fs-dirty').hidden = !(state.dirty || state.changeDirty || state.descriptionDirty);
  artifactHeader();
  $('#fs-tabs').replaceChildren(...[['catalog', 'Baza artefaktów'], ['current', 'Stan aktualny'], ['future', 'Przyszłość'], ['generation', 'Generacje'], ['triggers', 'Reguły i zadania'], ['scope', 'Definicja zakresu'], ['members', 'Artefakty i relacje'], ['history', 'Migawki'], ['diff', 'Różnicowanie'], ['compendium', 'Kompendium'], ['changes', 'Pakiety zmian']].map(([key, label]) => button(label, async () => {
    state.tab = key; if (key === 'catalog') await loadCatalog(); if (key === 'triggers') await loadCompatibility(); if (key === 'changes') await loadChanges(); if (key === 'history') await loadSnapshots(); if (key === 'compendium' && state.snapshot && !state.preview) await loadCompendium(); renderTab(); remember();
  }, {id: 'fs-tab-' + key, role: 'tab', 'aria-selected': String(state.tab === key), 'aria-controls': 'fs-panel', 'data-fs-area': ['catalog','current','future','generation','triggers'].includes(key) ? 'artifact' : 'scope'})));
  renderTab();
}
function renderTab() {
  sharedAnalysisToken++;sharedAnalysis?.destroy();sharedAnalysis=null;
  for (const tab of $('#fs-tabs').children) { const active = tab.id === 'fs-tab-' + state.tab; tab.setAttribute('aria-selected', String(active)); tab.tabIndex = active ? 0 : -1; }
  $('#fs-panel').setAttribute('aria-labelledby', 'fs-tab-' + state.tab);
  ({catalog:renderCatalog,current:renderCurrent,future:renderFuture,generation:renderGeneration,triggers:renderTriggers,scope: renderDefinition, members: renderMembers, history: renderHistory, diff: renderDiff, compendium: renderCompendium, changes: renderChanges}[state.tab] || renderCatalog)();
}
function beginDefinition(kind) {
  if (!canLeave()) return;
  if (kind === 'SCOPE' && !state.functionalityId) throw Error('Najpierw zapisz funkcjonalność.');
  resetChanges(); state.snapshot = null; state.snapshots = []; state.comparison = null; state.compendium = null;
  state.draft = draftFor({kind, name: '', purpose: '', description: '', ...(kind === 'SCOPE' ? {functionality_id: state.functionalityId} : {}), intent: 'AS_IS', lifecycle: 'DRAFT'});
  state.dirty = false; state.tab = 'scope'; state.seedsFound = []; render();
}
function renderDefinition() {
  const host = $('#fs-panel'), draft = state.draft;
  if (!draft) { host.replaceChildren(el('h2', {}, 'Przestrzenie funkcjonalności'), note('Zapisz odpowiedzialność systemu, wybierz artefakty początkowe i reguły przejścia po relacjach. Każda migawka zachowa dokładne wersje członków i wyjaśnienie zakresu.'), button('Zbuduj przykład Broker', bootstrap, {id: 'fs-bootstrap-empty', class: 'primary'})); return; }
  const scope = draft.kind === 'SCOPE';
  const nameControl = input('fs-name', draft.name, {required: true, maxlength: 180, oninput: event => updateDraft('name', event.target.value)});
  const purpose = el('textarea', {id: 'fs-purpose', rows: 3, oninput: event => updateDraft('purpose', event.target.value)}); purpose.value = draft.purpose || '';
  const description = el('textarea', {id: 'fs-description', rows: 2, oninput: event => updateDraft('description', event.target.value)}); description.value = draft.description || '';
  const form = el('form', {id: 'fs-definition-form', onsubmit: event => { event.preventDefault(); run(saveDefinition); }},
    el('h2', {}, scope ? 'Definicja zakresu operacyjnego' : 'Odpowiedzialność funkcjonalności'),
    note(draft.id ? `${draft.id} · r${draft.revision} · zapis z kontrolą oczekiwanej rewizji` : 'Nowa definicja. Zapis utworzy trwałą tożsamość w rejestrze.'),
    field('Nazwa', nameControl), field('Cel / odpowiedzialność', purpose), field('Opis', description),
    el('div', {class: 'fs-fields'}, field('Intencja', select('fs-intent', [['AS_IS', 'Stan odczytany'], ['CANDIDATE', 'Kandydat'], ['TARGET', 'Cel']], draft.intent, {onchange: event => updateDraft('intent', event.target.value)})),
      field('Cykl życia', select('fs-lifecycle', [['DRAFT', 'Szkic'], ['ACTIVE', 'Aktywny'], ['SUPERSEDED', 'Zastąpiony']], draft.lifecycle, {onchange: event => updateDraft('lifecycle', event.target.value)}))));
  if (scope) {
    const profile = draft.profile;
    form.append(el('h3', {}, 'Artefakty początkowe'), el('div', {id: 'fs-seeds', class: 'fs-seeds'}),
      row(input('fs-seed-query', '', {type: 'search', placeholder: 'Nazwa, ID albo ścieżka w bazie artefaktów', 'aria-label': 'Szukaj artefaktów początkowych'}), button('Szukaj w bazie', searchSeeds, {id: 'fs-find-seeds'}), button('Dodaj zaznaczony artefakt', addSceneSeed, {id: 'fs-add-selection'})), el('div', {id: 'fs-seed-results'}), el('details', {class: 'fs-json'}, el('summary', {}, 'Dodaj do bazy wskazane pliki kodu, dokumentacji lub testów'), field('Ścieżki względem katalogu źródeł Studio', el('textarea', {id: 'fs-index-paths', rows: 3, placeholder: 'src/lion_studio/server.py\ndocs/model/README.md'}), 'Jedna ścieżka w wierszu. Jawny odczyt obserwuje istniejące pliki i przypisuje im tożsamości; nie zmienia ich treści.'), button('Odczytaj i zaindeksuj pliki', indexSources, {id: 'fs-index-sources'}), el('div', {id: 'fs-index-result'})),
      el('h3', {}, 'Przejścia po relacjach'), el('div', {class: 'fs-fields'},
        field('Rodzaje relacji', input('fs-relation-kinds', profile.relation_kinds.join(', '), {placeholder: 'Puste = wszystkie dopuszczone relacje', oninput: event => { profile.relation_kinds = splitValues(event.target.value); markDirty(); }}), 'Nazwy z rejestru, oddzielone przecinkami. Kandydaci pozostają oddzielną warstwą.'),
        field('Kierunek', select('fs-direction', [['BOTH', 'W obie strony'], ['OUT', 'Wychodzące'], ['IN', 'Przychodzące']], profile.direction, {onchange: event => { profile.direction = event.target.value; markDirty(); }})),
        field('Głębokość', input('fs-depth', profile.max_depth, {type: 'number', min: 0, max: 8, oninput: event => { profile.max_depth = Number(event.target.value); markDirty(); }})),
        field('Limit członków', input('fs-limit', profile.max_nodes, {type: 'number', min: 1, max: 300, oninput: event => { profile.max_nodes = Number(event.target.value); markDirty(); }}))),
      field('Wykluczone tożsamości', input('fs-exclusions', profile.exclude_ids.join(', '), {placeholder: 'ID lub identity_ref, oddzielone przecinkami', oninput: event => { profile.exclude_ids = splitValues(event.target.value); markDirty(); }}), 'Wykluczenie z zakresu zachowuje artefakt w rejestrze i plik na dysku.'));
  }
  form.append(row(el('button', {type: 'submit', id: 'fs-save', class: 'primary'}, draft.id ? 'Zapisz nową rewizję' : 'Zapisz definicję'),
    button('Odczytaj zapisaną rewizję', () => chooseScope(state.scopeId), {id: 'fs-reload', disabled: !scope || !state.scopeId}),
    ...(scope ? [button('Edytuj funkcjonalność', () => { if (!canLeave()) return; state.draft = draftFor(definition(state.functionalityId)); state.dirty = false; renderDefinition(); }, {id: 'fs-edit-function'})] : [])));
  host.replaceChildren(form);
  if (scope) { renderSeeds(); renderSeedResults(); host.append(el('section', {class: 'fs-card'}, el('h3', {}, 'Rozwiąż zapisany zakres'),
    note('Podgląd odczytuje przypięty indeks. Migawka archiwizuje jego wynik, powody przynależności, granice i pokrycie.'),
    row(button('Podgląd aktualnego zakresu', preview, {id: 'fs-preview', disabled: !draft.id}),
      field('Rola migawki', select('fs-snapshot-role', [['CHECKPOINT', 'Punkt kontrolny'], ['BASELINE', 'Baza zgodności'], ['CANDIDATE', 'Kandydat'], ['TARGET', 'Cel']], 'CHECKPOINT')),
      button('Utrwal migawkę', capture, {id: 'fs-capture', class: 'primary', disabled: !draft.id})),
    note('Przed podglądem albo utrwaleniem zapisz szkic definicji. Zapisana migawka jest niezależna od kamery i filtrów sceny.'))); }
}
function splitValues(value) { return [...new Set(String(value).split(/[\n,]/).map(item => item.trim()).filter(Boolean))]; }
function renderSeeds() {
  $('#fs-seeds').replaceChildren(...(state.draft.seeds || []).map(seed => { const id = seedId(seed), item=artifactNames.get(id); return el('div', {class: 'fs-seed'}, el('div',{class:'fs-seed-label'},el('strong',{},artifactName(id)),el('small',{},[typeof seed === 'object' ? seed.role || 'MEMBER' : kindLabel(item?.kind),item?.source?.path].filter(Boolean).join(' · ')),el('details',{class:'fs-seed-ref'},el('summary',{},'Tożsamość'),el('code',{},id))), row(button('Analizuj',()=>selectArtifact(id),{'data-fs-seed-analyze':id}),button('Usuń', () => { state.draft.seeds = state.draft.seeds.filter(value => seedId(value) !== id); markDirty(); renderSeeds(); }, {'aria-label': 'Usuń z zakresu ' + artifactName(id)}))); }));
  if (!state.draft.seeds.length) $('#fs-seeds').append(note('Wybierz co najmniej jeden istniejący artefakt z bazy.'));
}
async function searchSeeds() {
  const token = ++searchToken, query = $('#fs-seed-query').value;
  const result = await window.LionStudio.apiWorkbench('/api/registry/query?' + new URLSearchParams({q: query, limit: '30'}));
  if (token !== searchToken) return;
  state.seedsFound = result.items || []; state.seedsFound.forEach(rememberArtifact); renderSeedResults(); message(`Odczytano ${state.seedsFound.length} z ${result.total ?? state.seedsFound.length} wyników. Wybierasz rzeczywiste tożsamości z rejestru.`);
}
async function indexSources() {
  const paths = [...new Set($('#fs-index-paths').value.split(/\r?\n/).map(path => path.trim()).filter(Boolean))];
  if (!paths.length) throw Error('Podaj istniejące ścieżki plików względem katalogu źródeł.');
  const result = await api('index-sources', {paths});
  state.seedsFound = result.items || []; state.seedsFound.forEach(rememberArtifact); renderSeedResults();
  $('#fs-index-result').replaceChildren(json('Odczytane pliki i pominięcia', {count: state.seedsFound.length, omissions: result.omissions || []}, true));
  message('Zaindeksowano ' + state.seedsFound.length + ' plików. Wybierz ich tożsamości z listy artefaktów początkowych.');
}
function renderSeedResults() {
  const host = $('#fs-seed-results'); if (!host) return;
  host.replaceChildren(...state.seedsFound.map(item => button(`${item.name || artifactName(item.id)} · ${kindLabel(item.kind)}`, () => { if (!hasSeed(item.id)) state.draft.seeds.push(item.id); markDirty(); renderSeeds(); renderSeedResults(); }, {class: 'fs-search-result', disabled: hasSeed(item.id)})));
}
function canonicalRecordId(record) { return record?.metadata?.functional_space?.artifact_id || record?.metadata?.artifact_registry?.artifact_id || record?.identity_ref || record?.metadata?.artifact_registry?.identity_ref || record?.id; }
async function addSceneSeed() {
  const context=sceneArtifactContext();
  if(context.selection_type!=='artifact')throw Error('Zaznacz artefakt w scenie albo wyszukaj go w bazie.');
  if(context.dirty && !context.artifact_id)throw Error('Ten artefakt jest częścią niezapisanego szkicu. Najpierw zapisz projekt, aby zakres otrzymał trwałą tożsamość.');
  const id=await resolveArtifact(context.dirty?{artifact_id:context.artifact_id}:context);
  if(!hasSeed(id))state.draft.seeds.push(id);markDirty();renderSeeds();
}
async function saveDefinition() {
  const draft = state.draft; if (!draft?.name?.trim()) throw Error('Podaj nazwę definicji.');
  if (draft.kind === 'SCOPE' && !draft.seeds.length) throw Error('Wybierz co najmniej jeden istniejący artefakt początkowy.');
  const value = {kind: draft.kind, name: draft.name.trim(), purpose: draft.purpose || '', description: draft.description || '', owner: draft.owner || '', intent: draft.intent, lifecycle: draft.lifecycle,
    ...(draft.id ? {id: draft.id} : {}), ...(draft.kind === 'SCOPE' ? {functionality_id: draft.functionality_id, seeds: draft.seeds, profile: draft.profile} : {})};
  const result = await api('save', {definition: value, expected_revision: draft.revision || 0});
  // CAS failure leaves the current controls and complete draft intact.
  state.draft = draftFor(result.definition); state.dirty = false;
  if (draft.kind === 'FUNCTIONALITY') { state.functionalityId = result.definition.id; state.scopeId = ''; } else state.scopeId = result.definition.id;
  await loadList(); render(); remember(); message(`Zapisano ${result.definition.name} · r${result.definition.revision}.`);
}
function ensureSavedScope() {
  if (state.dirty) throw Error('Zapisz szkic definicji przed odczytem zakresu.');
  if (state.changeDirty) throw Error('Przygotuj pakiet zmian albo odrzuć jego szkic przed zmianą migawki.');
  if (!state.scopeId || state.draft?.kind !== 'SCOPE') throw Error('Wybierz zapisany zakres.');
}
async function preview() {
  ensureSavedScope(); const result = await api('preview', {scope_id: state.scopeId, expected_revision: state.draft.revision});
  resetChanges(); state.snapshot = result.snapshot; state.preview = true; state.compendium = null; state.tab = 'members'; render();
  message('Podgląd aktualnego indeksu. Utrwal migawkę, aby otworzyć ją na scenie, porównać lub przekazać do binda.');
}
async function capture(roleOverride) {
  ensureSavedScope(); const role = typeof roleOverride === 'string' ? roleOverride : $('#fs-snapshot-role')?.value || 'CHECKPOINT';
  const result = await api('capture', {scope_id: state.scopeId, expected_revision: state.draft.revision, snapshot_role: role, ...(state.preview && state.snapshot?.scope_id === state.scopeId && state.snapshot.snapshot_role === role ? {expected_digest: state.snapshot.digest} : {})});
  resetChanges(); state.snapshot = result.snapshot; state.preview = false; state.compendium = null; await loadSnapshots(); state.tab = 'members'; render(); remember();
  message('Utrwalono migawkę ' + state.snapshot.id + '. Poprzednie migawki pozostają dostępne.');
}
async function captureCompatibilityBaseline(){ensureSavedScope();const result=await api('preview',{scope_id:state.scopeId,expected_revision:state.draft.revision,snapshot_role:'BASELINE',intent:'AS_IS'});state.snapshot=result.snapshot;state.preview=true;await capture('BASELINE');state.tab='triggers';await loadCompatibility();render();message('Ustawiono bazę zgodności tego zakresu. Kolejne punkty kontrolne nie zastępują tej bazy automatycznie.');}
function snapshotInfo() {
  const snapshot = state.snapshot; if (!snapshot) return note('Wykonaj podgląd albo wybierz zapisaną migawkę w historii.');
  (snapshot.members || []).forEach(rememberArtifact);
  return el('div', {class: 'fs-snapshot-info'}, el('strong', {}, state.preview ? 'PODGLĄD · aktualny odczyt' : 'PRZYPIĘTA MIGAWKA'),
    el('div',{class:'fs-metrics'},metric('Artefakty',snapshot.members?.length || 0),metric('Relacje',snapshot.relations?.length || 0),metric('Granice',snapshot.boundary_edges?.length || 0),metric('Pokrycie',snapshot.coverage?.complete?'Pełne w granicach indeksu':'Częściowe / ograniczone')),
    note(`${definition(snapshot.scope_id)?.name || 'Zakres'} · ${snapshot.intent || ''} · ${snapshot.snapshot_role || ''}`),
    json('Pokrycie, limity i pominięcia', snapshot.coverage || {}),el('details',{class:'fs-technical'},el('summary',{},'Identyfikator i pin migawki'),el('code',{},snapshot.id),el('code',{},snapshot.digest)));
}
function renderMembers() {
  const host = $('#fs-panel'), snapshot = state.snapshot;
  host.replaceChildren(snapshotInfo()); if (!snapshot) return;
  host.append(row(button('Otwórz na scenie', openScene, {id: 'fs-open-scene', disabled: state.preview}), button('Utwórz bind z tej migawki', async () => { if (!window.LionCommunication?.bindSnapshot) throw Error('Sekcja komunikacji jeszcze się uruchamia.'); const opened = await window.LionCommunication.bindSnapshot(state.snapshot.id); if (opened !== false) $('#functional-spaces').close(); }, {id: 'fs-bind-snapshot', disabled: state.preview}), button('Kompendium', async () => { await loadCompendium(); state.tab = 'compendium'; renderTab(); }, {id: 'fs-open-compendium', disabled: state.preview})),
    el('div', {class: 'fs-members'}, ...(snapshot.members || []).map(memberCard)),
    el('section',{class:'fs-card'},el('h3',{},`Relacje wewnątrz zakresu (${snapshot.relations?.length || 0})`),relationCards(snapshot.relations || [], state.preview?null:{snapshot_id:snapshot.id,snapshot_digest:snapshot.digest})),
    json(`Granice zakresu (${snapshot.boundary_edges?.length || 0})`, snapshot.boundary_edges || [], Boolean(snapshot.boundary_edges?.length)),
    json('Kandydaci i proponowane relacje - oddzielna warstwa', {candidates: snapshot.candidates || [], proposed_edges: snapshot.proposed_edges || []}),
    json('Wektor przypiętych źródeł', snapshot.source_version_vector || []));
}
function memberCard(member) {
  const id = identity(member), source = member.source;
  const card = el('article', {class: 'fs-member', 'data-fs-member': id}, el('h3', {}, member.name || id), el('span', {class:'fs-badge'}, `Rewizja ${member.revision}`),
    note(`${member.kind || 'artifact'} · ${member.role || 'członek'}${source?.path ? ' · ' + source.path : ''}`),
    el('div',{class:'fs-membership-reasons'},el('h4',{},'Dlaczego w zakresie'),textList((member.reasons || []).map(reason=>reason.reason==='SEED'?'Wskazany jako artefakt początkowy':reason.description || reason.reason || reason.kind || 'Połączenie w zakresie'))), json('Przypięta wersja i pochodzenie', {digest: member.digest, source, sources: member.sources || []}));
  card.append(button('Analizuj ten artefakt',()=>selectArtifact(id, state.preview ? null : {snapshot_id:state.snapshot.id,snapshot_digest:state.snapshot.digest}),{'data-fs-member-analyze':id}));
  if (source?.path) card.append(row(button('PLIK · STRUKTURA · PLAN ZMIANY', () => openSource(member), {'data-fs-source': id, disabled: state.preview || !source.content_ref, title: state.preview ? 'Najpierw utrwal migawkę.' : !source.content_ref ? 'Ta migawka zachowuje pin, ale nie ma zamrożonych bajtów źródła.' : ''}),
    button('Przygotuj zmianę źródła', () => openSource(member), {'data-fs-plan': id, disabled: state.preview || !source.content_ref, title: 'Otwórz dokładne źródło i użyj Edytuj tekst → Przygotuj zapis. Wykonanie pozostaje w istniejącym brokerze plików.'})));
  const snapshot = state.snapshot;
  card.append(button(member.kind?.startsWith('ui_component') ? 'Help definicji UI w migawce' : 'Help artefaktu w migawce', () => {
    if (!window.LionSelfModel?.openHelp) throw Error('Help jeszcze się uruchamia.');
    return window.LionSelfModel.openHelp({kind: 'FUNCTIONAL_OBJECT', id, snapshot_id: snapshot.id, snapshot_digest: snapshot.digest, revision: member.revision}, {});
  }, {'data-fs-help': id, disabled: state.preview, title: state.preview ? 'Najpierw utrwal migawkę, aby odczytać jej historyczny Help.' : 'Help zachowuje tożsamość i dokładne przypięcie migawki.'}));
  return card;
}
function edgeEndpoint(value) { return typeof value === 'string' ? value : value?.artifact_id || value?.id; }
function memberArtifact(member, snapshot = state.snapshot) {
  const source = member.source, id = identity(member);
  const sourcePin = source?.path ? {...source, ...(source.source_root ? {local_path: source.source_root.replace(/[\\/]$/, '') + '/' + source.path} : {})} : null;
  return {id, name: member.name || id, kind: member.kind, revision: member.revision, identity_ref: member.identity_ref,
    sources: sourcePin ? [sourcePin, ...(member.sources || [])] : copy(member.sources || []),
    metadata: {...copy(member.artifact?.metadata || {}), artifact_registry: {artifact_id: id, identity_ref: member.identity_ref, revision: member.revision, digest: member.digest},
      ...(sourcePin ? {source_binding: sourcePin, self_source: {path: source.path, sha256: source.sha256}} : {}),
      functional_space: {functionality_id: snapshot.functionality_id, scope_id: snapshot.scope_id, snapshot_id: snapshot.id, snapshot_digest: snapshot.digest,
        artifact_id: id, artifact_revision: member.revision, source_pins: sourcePin ? [sourcePin] : copy(member.sources || []), source: sourcePin,
        reasons: copy(member.reasons || []), relations: copy((snapshot.relations || []).filter(edge => [edgeEndpoint(edge.source), edgeEndpoint(edge.target)].includes(id)))}}};
}
async function openSource(member) {
  if (!window.LionSourceExplorer?.openForArtifact) throw Error('Eksplorator źródeł jeszcze się uruchamia.');
  const opened = await window.LionSourceExplorer.openForArtifact(memberArtifact(member));
  if (opened !== false) $('#functional-spaces').close();
  return opened;
}
async function openScene() {
  if (state.preview) throw Error('Utrwal podgląd jako migawkę przed otwarciem sceny.');
  const result = await api('project', {snapshot_id: state.snapshot.id});
  if (!result.project?.artifacts) throw Error('Nie odczytano projekcji migawki.');
  if (window.LionStudio.getSceneContext?.().transient) window.LionStudio.returnSelfProjection?.();
  const opened = await window.LionStudio.openArchitectureView(result.project, {preserveReturn: true});
  if (opened !== false) $('#functional-spaces').close(); remember(); updateSceneContext();
  return opened;
}
async function chooseSnapshot(id) {
  if (!canLeave()) return false;
  const result = await api('snapshot', {snapshot_id: id}); resetChanges(); state.snapshot = result.snapshot; state.preview = false; state.compendium = null; state.comparison = null; state.tab = 'members'; render(); remember();
  message('Otworzono przypiętą migawkę ' + id + '.');
}
function renderHistory() {
  const host = $('#fs-panel');
  host.replaceChildren(el('h2', {}, 'Niezmienne migawki zakresu'), note('Zmiana definicji, kodu albo relacji nie przepisuje starszych migawek.'),
    button('Odśwież historię', async () => { await loadSnapshots(); renderHistory(); }, {'data-window-control':'refresh',id: 'fs-refresh-history'}),
    ...state.snapshots.map(snapshot => el('article', {class: 'fs-member'}, button(`${snapshot.created_at || snapshot.id} · ${snapshot.snapshot_role || 'CHECKPOINT'}`, () => chooseSnapshot(snapshot.id), {'data-fs-snapshot': snapshot.id}),
      note(snapshot.id), note(`${snapshot.member_count ?? snapshot.members?.length ?? snapshot.coverage?.selected_artifacts ?? '?'} artefaktów · ${snapshot.intent || ''}`), el('code', {}, snapshot.digest))));
  if (!state.snapshots.length) host.append(note('Ten zakres nie ma jeszcze zapisanej migawki. Utrwal pierwszy punkt kontrolny w zakładce Definicja i zakres.'));
}
function renderDiff() {
  const host = $('#fs-panel'), options = state.snapshots.map(item => [item.id, `${item.snapshot_role || 'CHECKPOINT'} · ${item.created_at || item.id}`]);
  const before = state.comparison?.before_id || options[options.length - 1]?.[0], after = state.comparison?.after_id || state.snapshot?.id || options[0]?.[0];
  host.replaceChildren(el('h2', {}, 'Różnicowanie przestrzeni funkcjonalności'), note('Porównanie przypiętych migawek rozdziela członkostwo, zawartość, relacje i metadane. Przesunięcie obiektu na scenie pozostaje zmianą widoku.'),
    el('div', {class: 'fs-fields'}, field('Migawka A - odniesienie', select('fs-before', options, before)), field('Migawka B', select('fs-after', options, after))),
    button('Porównaj A → B', async () => { if (!$('#fs-before').value || !$('#fs-after').value) throw Error('Utrwal i wybierz dwie migawki.'); const result = await api('compare', {before_id: $('#fs-before').value, after_id: $('#fs-after').value}); state.comparison = result.comparison; renderDiff(); }, {id: 'fs-compare', disabled: !options.length}));
  if (state.comparison) {
    const comparison = state.comparison, dimensions = comparison.dimensions || comparison;
    for (const [key, title] of [['membership', 'Członkostwo'], ['content', 'Zawartość i wersje'], ['relations', 'Relacje'], ['evidence', 'Podstawa i dowody'], ['currentness', 'Aktualność źródeł'], ['boundary_edges', 'Granice zakresu'], ['candidates', 'Kandydaci'], ['proposed_edges', 'Relacje proponowane'], ['metadata', 'Metadane / intencja'], ['layout', 'Perspektywa i geometria']]) {
      const value = dimensions[key]; if (value !== undefined) host.append(json(title, value, true));
    }
    host.append(json('Pełny wynik i przypięcia porównania', comparison));
  }
}
async function loadCompendium() {
  if (!state.snapshot || state.preview) throw Error('Wybierz zapisaną migawkę do kompendium.');
  const result = await api('compendium', {snapshot_id: state.snapshot.id}); state.compendium = result.compendium;
}
function renderCompendium() {
  const host = $('#fs-panel'), value = state.compendium;
  host.replaceChildren(el('h2', {}, value?.title || 'Kompendium funkcjonalności'),
    note('Kompendium wynika z tej samej migawki co scena i edytor. Każdy element zachowuje tożsamość, wersję i pochodzenie.'),
    button('Odczytaj kompendium migawki', async () => { await loadCompendium(); renderCompendium(); }, {id: 'fs-load-compendium', disabled: !state.snapshot || state.preview}));
  if (!value) return;
  const download = (format) => {
    const content = format === 'json' ? pretty(value) : value.markdown;
    const href = URL.createObjectURL(new Blob([content || ''], {type: format === 'json' ? 'application/json;charset=utf-8' : 'text/markdown;charset=utf-8'}));
    const link = document.createElement('a'); link.href = href; link.download = `kompendium-${value.digest.slice(0, 16)}.${format === 'json' ? 'json' : 'md'}`;
    link.click(); setTimeout(() => URL.revokeObjectURL(href), 0);
  };
  host.append(row(button('Pobierz kompendium Markdown', () => download('md'), {id: 'fs-export-compendium-md'}),
    button('Pobierz kompendium JSON', () => download('json'), {id: 'fs-export-compendium-json'})));
  host.append(note(value.purpose || ''), el('code', {}, `${value.snapshot_id} · ${value.digest}`),
    ...(value.sections || []).map(section => el('section', {class: 'fs-card'}, el('h3', {}, section.title || section.key), ...(section.items || []).map(memberCard))),
    el('section', {class: 'fs-card'}, el('h3', {}, 'Ograniczenia i nieznane elementy'), ...(value.limitations || []).map(note)), json('Pokrycie kompendium', value.coverage || {}));
}
async function loadChanges() {
  state.changes = (await api('changes.list', state.snapshot && !state.preview ? {snapshot_id: state.snapshot.id} : {})).items || [];
}
async function addChangeSource() {
  if (!state.snapshot || state.preview) throw Error('Wybierz przypiętą migawkę.');
  const artifactId = $('#fs-change-source').value; if (!artifactId) throw Error('Wybierz plik z migawki.');
  const reading = (await api('snapshot-source', {snapshot_id: state.snapshot.id, artifact_id: artifactId})).read;
  if (typeof reading?.text !== 'string') throw Error('Migawka nie udostępnia tekstu tego źródła.');
  const changes = JSON.parse(state.changeDraft);
  if (!Array.isArray(changes)) throw Error('Lista zmian musi być tablicą JSON.');
  if (changes.some(change => change.artifact_id === artifactId)) throw Error('Ten artefakt jest już na liście. Zmień jego treść w szkicu.');
  if (changes.length >= 16) throw Error('Pakiet może obejmować najwyżej 16 plików.');
  changes.push({artifact_id: artifactId, content: reading.text}); state.changeDraft = pretty(changes); state.changeDirty = true; $('#fs-dirty').hidden = false; state.bundle = null; renderChanges();
}
async function planChanges() {
  if (!state.snapshot || state.preview) throw Error('Wybierz przypiętą migawkę.');
  const changes = JSON.parse(state.changeDraft);
  if (!Array.isArray(changes) || !changes.length || changes.length > 16) throw Error('Podaj od 1 do 16 zmian.');
  const result = await api('changes.plan', {snapshot_id: state.snapshot.id, title: state.changeTitle, changes});
  state.bundle = result.bundle; state.changeDirty = false; await loadChanges(); renderChanges(); message('Przygotowano pakiet istniejących planów. Przejrzyj zmiany przed wykonaniem.');
}
async function bundleAction(operation) {
  const bundle = state.bundle; if (!bundle) throw Error('Wybierz pakiet zmian.');
  const result = await api('changes.' + operation, {id: bundle.id, expected_revision: bundle.revision});
  state.bundle = result.bundle; state.compatibilityReceipt=result.compatibility || null; await loadChanges(); renderChanges();
  if (result.runtime_effect && result.runtime_effect !== 'NONE') for (const step of state.bundle.steps || []) window.dispatchEvent(new CustomEvent('lion:sourcechanged', {detail: {path: step.path, bundle_id: state.bundle.id, status: state.bundle.status}}));
  message(`Pakiet ${state.bundle.id}: ${state.bundle.status}. Potwierdzenia i ewentualne błędy są dostępne poniżej.`);
}
function renderChanges() {
  const host = $('#fs-panel'), pinned = state.snapshot && !state.preview;
  const choices = (state.snapshot?.members || []).filter(member => member.source?.path && member.source?.content_ref).map(member => [identity(member), member.source.path]);
  const draft = el('textarea', {id: 'fs-change-draft', rows: 12, spellcheck: 'false', oninput: event => { state.changeDraft = event.target.value; state.changeDirty = true; $('#fs-dirty').hidden = false; }}); draft.value = state.changeDraft;
  host.replaceChildren(el('h2', {}, 'Pakiety zmian funkcjonalności'),
    note('Szkic wiąże nową treść z artefaktami przypiętej migawki. Backend przygotowuje istniejące plany SourceWorkspace i zachowuje ich digesta oraz potwierdzenia. Wykonanie odbywa się kolejno; wynik częściowy pozostaje jawny.'),
    field('Nazwa zmiany', input('fs-change-title', state.changeTitle, {oninput: event => { state.changeTitle = event.target.value; state.changeDirty = true; $('#fs-dirty').hidden = false; }})),
    row(field('Plik przypiętej migawki', select('fs-change-source', choices, choices[0]?.[0])), button('Dodaj tekst migawki do szkicu', addChangeSource, {id: 'fs-add-change-source', disabled: !pinned || !choices.length})),
    field('Zmiany - JSON [{artifact_id, content}]', draft, 'Edytuj content albo przygotuj pojedynczą zmianę w edytorze PLIK · STRUKTURA · PLAN ZMIANY. Limit: 16 plików. Hashe bazowe pochodzą z migawki.'),
    row(button('Przygotuj pakiet i pokaż różnice', planChanges, {id: 'fs-plan-changes', class: 'primary', disabled: !pinned}), button('Odśwież pakiety', async () => { await loadChanges(); renderChanges(); }, {'data-window-control':'refresh',id: 'fs-refresh-changes'}), button('Odrzuć szkic pakietu', async () => { if (!canLeave()) return; resetChanges(); await loadChanges(); renderChanges(); }, {id: 'fs-discard-changes'})),
    el('h3', {}, 'Zapisane pakiety'), ...(state.changes || []).map(bundle => button(`${bundle.title || bundle.id} · ${bundle.status} · r${bundle.revision}`, async () => { state.bundle = (await api('changes.get', {id: bundle.id})).bundle; renderChanges(); }, {'data-fs-bundle': bundle.id, class: 'fs-search-result'})));
  const bundle = state.bundle; if (!bundle) return;
  host.append(el('section', {class: 'fs-card'}, el('h3', {}, `${bundle.title || 'Pakiet'} · ${bundle.status}`), note(`${bundle.id} · r${bundle.revision} · ${bundle.atomicity || 'kolejne plany właściciela'}`),
    ...(bundle.meta_sbom_wait ? [
      el('h4', {}, 'Pakiet czeka na decyzję META-SBOM'),
      note('Sprawdź skróty w Autonomy → META-SBOM. Po dopuszczeniu wszystkich wymaganych wniosków uruchom ponownie tę samą operację pakietu.'),
      ...(bundle.meta_sbom_wait.plans || []).map(item => el('p', {}, item.path, el('br', {}), el('code', {}, item.digest)))
    ] : []),
    ...(bundle.steps || []).map(step => json(step.path, {artifact_id: step.artifact_id, expected_sha256: step.expected_sha256, plan_id: step.plan_id, plan_digest: step.plan_digest, preview: step.preview}, true)),
    row(button('Wykonaj dokładnie ten pakiet', () => bundleAction('execute'), {id: 'fs-execute-changes', class: 'primary', disabled: state.changeDirty || !['PLANNED', 'PARTIAL'].includes(bundle.status)}),
      button('Przywróć zmienione pliki', () => bundleAction('restore'), {id: 'fs-restore-changes', disabled: !['APPLIED', 'PARTIAL', 'RESTORE_PARTIAL'].includes(bundle.status) || !bundle.receipts?.length}),
      button('Uzgodnij potwierdzenia i stan', () => bundleAction('reconcile'), {id: 'fs-reconcile-changes'})),
    json('Potwierdzenia wykonania', bundle.receipts || [], true), json('Potwierdzenia przywracania', bundle.restore_receipts || []), json('Błędy i rozbieżności', bundle.errors || [], Boolean(bundle.errors?.length))));
  if(state.compatibilityReceipt)host.append(compatibilityNotice(state.compatibilityReceipt));
}

function compatibilityNotice(value){
  const tasks=value.items || value.tasks || (value.results || []).flatMap(result=>result.items || []),count=value.summary?.required_tasks ?? value.summary?.open_tasks ?? tasks.length;
  return el('section',{class:'fs-card'},el('h3',{},`Zgodność po zmianie · ${count} zadań`),note(value.status || value.qualification || 'Wynik obserwacji zgodności jest dostępny niezależnie od wykonania plików.'),textList(tasks.map(task=>task.title)),value.errors?.length?textList(value.errors.map(error=>error.message || error.error || String(error))):null,button('Otwórz reguły i zadania',async()=>{await loadCompatibility();state.tab='triggers';render();},{id:'fs-open-compatibility-results'}));
}
async function bootstrap() {
  if (!canLeave()) return false;
  const result = await api('bootstrap-broker'); state.functionalityId = result.functionality.id; state.scopeId = result.scope.id; state.draft = draftFor(result.scope); state.dirty = false;
  resetChanges(); state.snapshot = result.snapshot; state.preview = false; state.membership = null; state.comparison = null; state.compendium = null; state.tab = 'members';
  await loadList(); await loadSnapshots(); await loadCatalog(); render(); remember(); message('Broker: zapisano funkcjonalność, zakres i migawkę opartą na rzeczywistych artefaktach Studio.');
}
async function openForArtifact(record, subject) {
  const ref=subject?.ref || subject,scene=window.LionStudio?.getSceneContext?.() || window.LionStudio?.state || {},pin=record?.metadata?.artifact_registry || {},functional=record?.metadata?.functional_space || {};
  return analyzeArtifact({selection_type:'artifact',record,subject,artifact_id:pin.artifact_id || functional.artifact_id || record?.identity_ref || (ref?.kind==='FUNCTIONAL_OBJECT'?ref.id:null),project_id:ref?.project_id || scene.project?.project_id,object_id:record?.id,project:scene.project,dirty:!scene.transient && Boolean(window.LionStudio?.state?.dirty),snapshot_id:ref?.snapshot_id || functional.snapshot_id,snapshot_digest:ref?.snapshot_digest || functional.snapshot_digest});
}
async function open(options = {}) {
  window.dispatchEvent(new CustomEvent('lion:panel-navigation',{detail:{panel:'functional-spaces'}}));
  const dialog = $('#functional-spaces'); if (!dialog.open) dialog.showModal();
  return run(async () => {
    await loadList(); await loadCatalog();
    if(options.artifact_id){const id=await resolveArtifact(options);await selectArtifact(id,options);}
    if (options.scope_id && definition(options.scope_id) && options.scope_id !== state.scopeId) { if (await chooseScope(options.scope_id) === false) return false; }
    else if (!state.draft && state.scopeId) await chooseScope(state.scopeId, {guard: false});
    if (options.snapshot_id && options.snapshot_id !== state.snapshot?.id) { if (await chooseSnapshot(options.snapshot_id) === false) return false; }
    else if (!state.snapshot && bookmarkedSnapshot && state.snapshots.some(item => item.id === bookmarkedSnapshot)) { await chooseSnapshot(bookmarkedSnapshot); bookmarkedSnapshot = null; }
    else if(!options.artifact_id && !options.scope_id && !options.snapshot_id){const selected=sceneArtifactContext();if(selected.selection_type==='artifact' && (selected.artifact_id || selected.record)){const id=await resolveArtifact(selected);await selectArtifact(id,selected);}else{state.tab='catalog';render();}}
    else render();
    if(options.tab && ['catalog','current','future','generation','triggers','scope','members','history','diff','compendium','changes'].includes(options.tab)){state.tab=options.tab;if(options.tab==='triggers')await loadCompatibility();if(options.tab==='history')await loadSnapshots();if(options.tab==='changes')await loadChanges();render();}
    message('Baza, opis, źródła i zadania używają wspólnej tożsamości artefaktu.');
  });
}
function updateSceneContext() {
  const project = window.LionStudio?.state?.project, context = project?.metadata?.functional_space;
  const bar = $('#functional-space-navigation'); if (!bar) return;
  bar.hidden = !context;
  if (!context) return;
  bar.replaceChildren(el('div', {}, el('strong', {}, context.name || project.name || 'Przestrzeń funkcjonalności'), el('small', {}, `Przypięta migawka · ${context.snapshot_id || ''}`)),
    el('button', {type: 'button', id: 'fs-open-context', onclick: () => open({scope_id: context.scope_id, snapshot_id: context.snapshot_id})}, 'Zakres / relacje / kompendium'),
    button('← Poprzednia perspektywa', () => window.LionStudio.returnSourceView(), {id: 'fs-return-view'}));
}
function mount() {
  try { const bookmark = JSON.parse(localStorage.getItem(bookmarkKey) || '{}'); for (const key of ['functionalityId', 'scopeId']) if (typeof bookmark[key] === 'string') state[key] = bookmark[key]; if (typeof bookmark.snapshotId === 'string') bookmarkedSnapshot = bookmark.snapshotId; } catch (_) {}
  const dialog = el('dialog', {id: 'functional-spaces', 'aria-labelledby': 'fs-title'},
    el('header', {class: 'fs-header'}, el('div', {}, el('span', {class: 'eyebrow'}, 'BAZA ARTEFAKTÓW · FUNKCJE · ZGODNOŚĆ · GENERACJE'), el('h1', {id: 'fs-title'}, 'Przestrzenie funkcjonalności'), el('p', {id: 'fs-context'})),
      el('span', {id: 'fs-dirty', hidden: true}, 'Niezapisany szkic'), el('button', {id: 'fs-close', type: 'button', 'aria-label': 'Zamknij przestrzenie funkcjonalności', onclick: () => { if (canLeave()) dialog.close(); }}, '×')),
    el('div', {class: 'fs-toolbar'}, button('Przykład Broker', bootstrap, {id: 'fs-bootstrap'}), button('Odśwież bazę', async () => { await loadList(); await loadCatalog(); render(); }, {'data-window-control':'refresh',id: 'fs-refresh'}),
      el('span', {id: 'fs-status', role: 'status', 'aria-live': 'polite'}, 'Wybierz artefakt i opisz jego aktualną rolę, przyszłość oraz wymagania zgodności.'), el('span', {id: 'fs-progress', hidden: true}, 'Odczytywanie…')),
    el('div', {id: 'fs-content', class: 'fs-layout'}, el('aside', {id: 'fs-library', 'aria-label': 'Funkcjonalności i zakresy'}),
      el('main', {class: 'fs-workspace'}, el('section',{id:'fs-artifact-context','aria-label':'Artefakt analizy'}), el('nav', {id: 'fs-tabs', role: 'tablist', 'aria-label': 'Perspektywy przestrzeni funkcjonalności'}), el('section', {id: 'fs-panel', role: 'tabpanel'}))));
  dialog.addEventListener('cancel', event => { if (!canLeave()) event.preventDefault(); });
  dialog.addEventListener('keydown', event => {
    if (!event.target.closest('#fs-tabs') || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    const tabs = [...$('#fs-tabs').children], index = tabs.indexOf(document.activeElement), next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    event.preventDefault(); tabs[next]?.focus(); tabs[next]?.click();
  });
  document.body.append(dialog); $('#functional-spaces-button')?.addEventListener('click', () => open());
  window.addEventListener('beforeunload', event => { if (state.dirty || state.changeDirty || state.descriptionDirty) { event.preventDefault(); event.returnValue = ''; } });
  window.addEventListener('lion:statechange', updateSceneContext); window.addEventListener('lion:sourcechanged', event => { if(event.detail?.compatibility)state.compatibilityReceipt=copy(event.detail.compatibility); if (dialog.open){message('Źródło zmieniło się. Przypięta migawka zachowuje wcześniejsze bajty. Odśwież zadania zgodności, aby odczytać wynik obserwacji.');if(event.detail?.compatibility && state.tab==='changes' && !document.getElementById('fs-open-compatibility-results'))$('#fs-panel').append(compatibilityNotice(event.detail.compatibility));} });
  window.LionFunctionalSpaces = Object.freeze({resolveContext:resolveArtifact,open, openForArtifact, analyzeArtifact, analyzeSelection, canonicalRecordId, get state() { return copy(state); }});
  render(); updateSceneContext();
}
mount();
