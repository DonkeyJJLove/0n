/* Actual source bytes are edited only through pinned, explicit broker plans.
 * The project hierarchy stays mounted when the sidebar switches to files. */
import {mountSourceEditor} from './source-editor.js';
import {mountSourceStructure} from './source-structure-view.js';
const $ = selector => document.querySelector(selector);
const state = {mode: 'structure', info: null, path: '', q: '', offset: 0, limit: 80, listing: null,
  file: null, editing: false, dirty: false, plan: null, planContext:null, receipt: null, busy: false, request: 0, timer: null, normalization: '', editorObserver: null, editor: null, structure: null, workbenchTab: 'code', effectPending:false, viewEpoch:0};
const pretty = value => JSON.stringify(value, null, 2);
const entries = value => Array.isArray(value) ? value : value?.items || [];
const qs = values => new URLSearchParams(Object.entries(values).filter(([, value]) => value !== undefined && value !== null && value !== '')).toString();
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    // input.list is a getter; HTML readonly maps to the camel-case property.
    else if (key === 'list') node.setAttribute('list', String(value));
    else if (key === 'readonly' || key === 'readOnly') node.readOnly = Boolean(value);
    else if (key === 'aria' || key.startsWith('aria-') || key === 'role' || key.startsWith('data-')) node.setAttribute(key, String(value));
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value === true ? '' : String(value));
  }
  for (const child of children.flat(Infinity)) if (child !== undefined && child !== null && child !== false) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
}
const button = (label, action, attrs = {}) => el('button', {type: 'button', onclick: () => run(action), ...attrs}, label);
const note = text => el('p', {class: 'se-note'}, text);
const actions = (...nodes) => el('div', {class: 'se-actions'}, nodes);
const json = (label, value, open = false) => el('details', {class: 'se-details', open}, el('summary', {}, label), el('pre', {}, pretty(value)));
function status(text, error = false) {
  const host = $('#se-status'); if (host) { host.textContent = text; host.classList.toggle('se-error', error); }
  const dialog = $('#se-file-status'); if (dialog && $('#source-file-dialog').open) { dialog.textContent = text; dialog.classList.toggle('se-error', error); }
}
function livePin(){return window.LionLiveSource?.binding()||null;}
function pinKey(pin){return pin?JSON.stringify([pin.project_id,pin.generation,pin.mode,pin.catalog_id]):'';}
async function observed(operation,pin,params){
  if(pin.generation) return window.LionStudio.apiWorkbench('/api/live/'+operation+'?'+qs({project_id:pin.project_id,generation:pin.generation,...params}));
  // Pre-LIVE project revisions only have a CatalogStore pin. Read that exact revision.
  const base={catalog_id:pin.catalog_id,revision:pin.catalog_revision};
  const query=(args)=>window.LionStudio.apiWorkbench('/api/architecture/query?'+qs({...base,...args}));
  async function findPath(path,kind){
    for(let offset=0;;offset+=100){
      const page=await query({q:path,kind,offset,limit:100});
      const match=page.items.find(a=>a.path===path);if(match)return match;
      if(offset+page.items.length>=page.total||!page.items.length)return null;
    }
  }
  if(operation==='files'){
    const parent=params.path?await findPath(params.path,'directory'):{id:pin.root_node};
    if(!parent?.id)throw Error('Katalog nie występuje w zapisanej rewizji.');
    const page=await query({...params,parent_id:parent.id});
    return {...page,generation:0,path:params.path,source_root:pin.source_root,items:page.items.map(row=>({
      name:row.name,kind:row.source_kind||row.kind,path:row.path,readonly:true,reason:row.source?.status,sha256:row.source?.sha256}))};
  }
  const member=await findPath(params.path,'file');
  if(!member?.source?.sha256)throw Error('W zapisanym katalogu brakuje dowodu bajtów pliku.');
  if(pin.source_root!==state.info?.source_root)throw Error('Zapisany katalog i broker wskazują różne korzenie.');
  const result=await api('read',undefined,{path:params.path});
  if(result.sha256!==member.source.sha256)throw Error('Dostępne bajty różnią się od zapisanego SHA-256.');
  return {...result,generation:0};
}
async function api(operation, body, query) {
  if (typeof window.LionStudio?.apiWorkbench !== 'function') throw new Error('Studio jeszcze się uruchamia. Poczekaj na wczytanie projektu.');
  return window.LionStudio.apiWorkbench('/api/source/' + operation + (query ? '?' + qs(query) : ''), body);
}
async function run(fn) {
  if (state.busy) return false;
  state.busy = true; document.body.classList.add('se-working');
  // An RPC must not replace a buffer that the user can still change while it
  // is in flight. Content checks below also reject programmatic stale replies.
  state.editor?.setReadOnly(true);updateButtons();
  try { return await fn(); }
  catch (error) { status(error.message || String(error), true); return false; }
  finally { state.busy = false; document.body.classList.remove('se-working');
    state.editor?.setReadOnly(!state.editing || Boolean(state.file?.readonly || state.file?.historical));updateButtons(); }
}
function updateButtons() {
  for (const node of document.querySelectorAll('[data-se-mutation]')) node.disabled = state.busy || node.dataset.seBlocked === 'true' || (state.file?.historical && node.id !== 'se-restore');
  const edit = $('#se-edit'); if (edit) edit.disabled = state.busy || Boolean(state.file?.readonly || state.file?.historical || state.file?.kind === 'directory');
  const save = $('#se-save'); if (save) save.disabled = state.busy || !state.editing || !state.dirty;
  const dirty = $('#se-dirty'); if (dirty) dirty.hidden = !state.dirty;
  const normalization=$('#se-newline');if(normalization)normalization.disabled=state.busy;
}
function canLeave() { return !state.dirty || window.confirm('Masz niezapisane zmiany tekstu pliku. Odrzucić szkic?'); }
function hidePlan() { state.plan = null;state.planContext=null; $('#se-plan')?.replaceChildren(); if(state.workbenchTab==='plan')setWorkbenchTab('code'); }
// A textarea normalizes newlines. Keep byte facts and the exact original text
// outside that display buffer so a CRLF/BOM file is never silently rewritten.
// A preview belongs to one exact file pin, editor instance and draft. It is
// never installed after an awaited response if that local context has moved.
function captureSourceContext() {
  return {file:state.file,editor:state.editor,path:state.file?.path,sha256:state.file?.sha256||state.file?.tree_digest,
    text:$('#se-editor')?.value,normalization:state.normalization,editing:state.editing,viewEpoch:state.viewEpoch};
}
function sameSourceContext(context) {
  return context.file===state.file&&context.editor===state.editor&&context.path===state.file?.path&&
    context.sha256===(state.file?.sha256||state.file?.tree_digest)&&context.text===$('#se-editor')?.value&&
    context.normalization===state.normalization&&context.editing===state.editing&&context.viewEpoch===state.viewEpoch;
}
function staleSourceResponse() {
  status('Szkic lub widok źródła zmienił się podczas oczekiwania. Zachowano bieżący tekst; przygotuj nowy plan lub ponów odczyt.',true);return false;
}
async function requestSourcePlan(args) {
  const context=captureSourceContext();const plan=await api('plan',args);
  if(!sameSourceContext(context)){hidePlan();return staleSourceResponse();}
  state.plan=plan;state.planContext=context;renderPlan();return plan;
}
function textFacts(file) {
  const raw = String(file.text ?? ''), crlf = (raw.match(/\r\n/g) || []).length;
  const rest = raw.replace(/\r\n/g, ''), lf = (rest.match(/\n/g) || []).length, cr = (rest.match(/\r/g) || []).length;
  const kinds = [crlf && 'CRLF', lf && 'LF', cr && 'CR'].filter(Boolean);
  return {encoding: file.encoding || 'UTF-8', bom: file.bom ?? raw.startsWith('\ufeff'),
    newline_mode: file.newline_mode || (kinds.length > 1 ? 'MIXED' : kinds[0] || 'NONE'),
    trailing_newline: file.trailing_newline ?? /[\r\n]$/.test(raw)};
}
function displayText(file) { return String(file.text ?? '').replace(/^\ufeff/, '').replace(/\r\n?|\n/g, '\n'); }
function draftText(file, value, normalization = '') {
  if (!normalization && value === displayText(file)) return String(file.text ?? '');
  const facts = textFacts(file), mode = normalization || facts.newline_mode;
  if (mode === 'MIXED') throw new Error('Plik ma mieszane końce wierszy. Wybierz jawnie LF albo CRLF przed przygotowaniem planu; podgląd pokaże zmianę formatu.');
  const eol = mode === 'CRLF' ? '\r\n' : mode === 'CR' ? '\r' : '\n';
  return (facts.bom ? '\ufeff' : '') + value.replace(/\r\n?|\n/g, '\n').replace(/\n/g, eol);
}
function editorPosition(value, offset) {
  const before = value.slice(0, Math.max(0, offset || 0)), lines = before.split('\n');
  return {line: lines.length, column: Array.from(lines.at(-1)).length + 1};
}
function updateEditorPosition() { state.editor?.refresh(); }
function syncGutter() { state.editor?.refresh(); }
function goToLine(line) { return state.editor?.goToLine(line); }
function updateDraft() {
  const editor = $('#se-editor'); if (!editor || !state.file) return;
  try { state.dirty = draftText(state.file, editor.value, state.normalization) !== String(state.file.text ?? ''); }
  catch (_) { state.dirty = editor.value !== displayText(state.file); }
  hidePlan(); updateButtons(); state.structure?.setDirty(state.dirty); syncGutter();
}
function codeEditor(file) {
  const facts = textFacts(file);
  const host = el('section', {id:'se-code-pane', class:'se-editor-label', 'aria-label':'Treść pliku i narzędzia edycji'},
    el('div', {id:'se-code-host', class:'se-code-host'}));
  if (facts.newline_mode === 'MIXED') host.append(el('label', {class:'se-normalization'}, 'Końce wierszy po zapisie ',
    el('select', {id: 'se-newline', 'aria-label': 'Jawna normalizacja mieszanych końców wierszy', onchange: event => { state.normalization = event.target.value; updateDraft(); }},
      el('option', {value: ''}, 'Wybierz przed zapisem'), el('option', {value: 'LF'}, 'LF'), el('option', {value: 'CRLF'}, 'CRLF'))));
  return host;
}
function disposeEditor() {
  state.editorObserver?.disconnect?.();state.editorObserver=null;
  state.editor?.destroy();state.editor=null;state.structure?.destroy();state.structure=null;
}
function setWorkbenchTab(tab) {
  state.workbenchTab=tab;
  const workspace=$('#se-workbench'), plan=$('#se-plan');
  if(workspace)workspace.hidden=tab!=='code';if(plan)plan.hidden=tab!=='plan';
  $('#se-workbench-tab-code')?.setAttribute('aria-selected',String(tab==='code'));
  $('#se-workbench-tab-plan')?.setAttribute('aria-selected',String(tab==='plan'));
  if(tab==='code')state.editor?.refresh();
}
function startEditing() {
  if(!state.file || state.file.readonly || state.file.historical || state.file.kind==='directory')return false;
  state.editing=true;setWorkbenchTab('code');state.editor?.setReadOnly(false);state.editor?.focus();updateButtons();
  status('Edytujesz szkic. Zapis wymaga podglądu planu i osobnego zastosowania.');return true;
}
function switchMode(mode, {load = true} = {}) {
  state.mode = mode; const sidebar = $('#sidebar'); if (!sidebar) return;
  sidebar.classList.toggle('se-files-mode', mode === 'files');
  $('#se-tab-structure').setAttribute('aria-selected', String(mode === 'structure'));
  $('#se-tab-files').setAttribute('aria-selected', String(mode === 'files'));
  $('#se-panel').hidden = mode !== 'files';
  if (load && mode === 'files' && !state.listing) return loadDirectory('');
}
async function ensureInfo() {
  if (!state.info) state.info = await api('info');
  $('#se-root').textContent = state.info.source_root || 'Katalog źródłowy Studio';
  $('#se-root').title = state.info.source_root || '';
  return state.info;
}
function parentPath(path) { return path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : ''; }
function baseName(path) { return path.split('/').filter(Boolean).at(-1) || 'Katalog główny'; }
async function loadDirectory(path = state.path, {offset = 0, query = state.q} = {}) {
  const ticket = ++state.request, pin=livePin(); closeMenu();
  $('#se-results').setAttribute('aria-busy', 'true'); status('Odczyt katalogu źródłowego…');
  try {
    await ensureInfo();
    const params={path,q:query,offset,limit:state.limit};
    const result=pin ? await observed('files',pin,params) : await api('list',undefined,params);
    if(pinKey(pin)!==pinKey(livePin()))return false;
    if(pin && result.generation!==pin.generation)throw Error('Odpowiedź dotyczy innej generacji.');
    if(pin && result.source_root)$('#se-root').textContent=result.source_root;
    $('#se-results').dataset.generation=pin?String(pin.generation):'';
    if (ticket !== state.request) return false;
    state.path = result.path ?? path; state.q = query; state.offset = offset; state.listing = result;
    renderDirectory(); status(`${result.total ?? entries(result).length} elementów${query ? ' dla filtra' : ''} · ${pin?(pin.mode==='HISTORY'?'historia':'na żywo')+' · g'+pin.generation:'eksploracja źródeł lokalnych'}`);
    return true;
  } catch (error) { if (ticket === state.request) status(error.message || String(error), true); return false; }
  finally { if (ticket === state.request) $('#se-results').removeAttribute('aria-busy'); }
}
function renderDirectory() {
  const crumbs = [button('⌂', () => loadDirectory('', {query: ''}), {title: 'Katalog główny źródeł'})];
  let current = ''; for (const part of state.path.split('/').filter(Boolean)) {
    current += (current ? '/' : '') + part; const path = current;
    crumbs.push(el('span', {'aria-hidden': 'true'}, '/'), button(part, () => loadDirectory(path, {query: ''})));
  }
  $('#se-breadcrumbs').replaceChildren(...crumbs); $('#se-path').value = state.path; $('#se-query').value = state.q;
  const items = entries(state.listing);
  $('#se-results').replaceChildren(...items.map(item => {
    const directory = item.kind === 'directory';
    const row = el('div', {class: 'se-file-row', role: 'listitem', 'data-se-path': item.path,
      oncontextmenu: event => { event.preventDefault(); showMenu(event, item); }});
    const open = button('', () => directory ? loadDirectory(item.path, {query: ''}) : openFile(item.path,{expected_sha256:item.sha256}),
      {class: 'se-file-name', title: `${item.path}${item.readonly ? '\nTylko odczyt: ' + (item.reason || 'Chronione źródło') : ''}`});
    open.append(el('span', {class: 'se-glyph', 'aria-hidden': 'true'}, directory ? '▸' : item.kind === 'link' ? '↗' : '◇'),
      el('span', {class: 'se-file-label'}, item.name || baseName(item.path)), item.readonly ? el('span', {class: 'se-lock', 'aria-label': 'Tylko odczyt'}, '⌑') : null);
    row.append(open, button('⋯', () => showMenuAtRow(row, item), {class: 'se-more', 'aria-label': 'Operacje: ' + (item.name || item.path)}));
    return row;
  }));
  if (!items.length) $('#se-results').append(note(state.q ? 'Brak plików dla tego zapytania. Wyczyść filtr lub przejdź do innego katalogu.' : 'Ten katalog jest pusty.'));
  const total = state.listing.total ?? items.length;
  $('#se-pagination').replaceChildren(button('←', () => loadDirectory(state.path, {offset: Math.max(0, state.offset - state.limit)}), {disabled: state.offset === 0, 'aria-label': 'Poprzednia strona'}),
    el('span', {}, total ? `${state.offset + 1}–${state.offset + items.length} / ${total}` : '0'),
    button('→', () => loadDirectory(state.path, {offset: state.offset + state.limit}), {disabled: state.offset + items.length >= total, 'aria-label': 'Następna strona'}));
}
function showDialog() { const dialog = $('#source-file-dialog'); if (!dialog.open) dialog.showModal(); state.editor?.refresh(); }
async function openFile(path, options = {}) {
  if (!canLeave()) return false;
  const prior=captureSourceContext(), pin=options.currentDisk?null:livePin(), key=pinKey(livePin());
  await ensureInfo();
  if(options.currentDisk && !options.explicitBroker && livePin()?.source_root && livePin().source_root!==state.info.source_root){
    showSourceIssue(path,'Korzeń bieżącego brokera różni się od korzenia tego projektu.');return false;
  }
  let result;
  try {result=pin ? await observed('read',pin,{path}) : await api('read', undefined, {path});}
  catch(error){
    if(!sameSourceContext(prior)||key!==pinKey(livePin()))return staleSourceResponse();
    if(!pin)throw error;
    if(state.dirty){status('Baza pliku zmieniła się. Zachowano szkic. '+error.message,true);return false;}
    showSourceIssue(path,'Brak potwierdzonych bajtów dla g'+pin.generation+'. '+error.message);return false;
  }
  if(!sameSourceContext(prior)||key!==pinKey(livePin()))return staleSourceResponse();
  if(pin && (result.generation!==pin.generation||result.status==='CONFLICT'||result.status==='UNAVAILABLE'||result.content_available===false)){
    showSourceIssue(path,'Brak potwierdzonych bajtów dla g'+pin.generation+' · '+(result.reason||result.status||'niezgodny odczyt'));return false;
  }
  if (options.expected_sha256 && result.sha256 !== options.expected_sha256) {
    showPinnedMismatch(path, options.expected_sha256, result.sha256, options.functional_space); return false;
  }
  const historical=pin?.mode==='HISTORY';
  state.file = {...result, simulation_pin:pin?{project_id:pin.project_id,generation:pin.generation,catalog_id:pin.catalog_id,catalog_revision:pin.catalog_revision,mode:pin.mode}:null, functional_space: options.functional_space,...(pin&&result.source_root&&state.info?.source_root!==result.source_root?{readonly:true,reason:'Inny korzeń niż broker zapisu'}:{}),...(historical?{historical:true,readonly:true}:{}),
    ...(pin?{live_generation:pin.generation}:{})}; state.editing = false; state.dirty = false; state.normalization = ''; hidePlan();
  renderFile(); showDialog();
  if (options.symbol) focusSymbol(options.symbol);
  else if(Number.isInteger(options.line)&&options.line>0)goToLine(options.line);
  status(result.kind === 'directory' ? 'Manifest katalogu. Żadnych zmian źródeł.' : 'Odczytano przypiętą wersję pliku. Analiza nie uruchamia jego kodu.');
  return state.file;
}
function sourceFacts(file) {
  const facts = file.kind === 'directory' ? null : textFacts(file);
  return el('dl', {id: 'se-file-facts', class: 'se-facts'}, ...[
    ['Źródło', file.path], ['SHA-256', file.sha256 || file.tree_digest || 'Brak skrótu'],
    ['Rozmiar', file.bytes === undefined ? 'Katalog' : `${file.bytes} B`],
    ['Tryb', file.historical ? 'Migawka · historyczna treść · tylko odczyt' : file.readonly ? `Tylko odczyt · ${file.reason || 'Źródło chronione'}` : 'Zmiany przez plan brokera'],
    ...(facts ? [['Format', `${facts.encoding} · ${facts.bom ? 'BOM' : 'bez BOM'} · ${facts.newline_mode} · ${facts.trailing_newline ? 'końcowy nowy wiersz' : 'bez końcowego nowego wiersza'}`],
      ['Aktualność', file.historical ? `Przypięta migawka${file.currentness ? ' · ' + file.currentness : ''}; odczyt bieżący jest osobną akcją` : 'Odczyt pliku; plan i wykonanie ponownie sprawdzają SHA-256']] : []),
  ].map(([label, value]) => el('div', {}, el('dt', {}, label), el('dd', {}, value))));
}
function refreshSourceFacts() { const host = $('#se-file-facts'); if (host && state.file) host.replaceChildren(...sourceFacts(state.file).children); }
function relationContext(context) {
  if (!context) return null;
  const relations = entries(context.relations), reasons = entries(context.reasons);
  const endpoint = value => value && typeof value === 'object' ? value.artifact_id || value.id || value.ref || '?' : value || '?';
  return el('details', {class: 'se-details se-functional-context'}, el('summary', {}, 'Relacje i zakres funkcjonalności'),
    el('p', {class: 'se-note'}, `${context.functionality_id || context.scope_id || 'Zakres'} · migawka ${context.snapshot_id || 'nieprzypięta'} · artefakt ${context.artifact_id || 'brak identyfikatora'}`),
    reasons.length ? json('Dlaczego artefakt należy do zakresu', reasons) : note('Powód przynależności nie został dołączony do tego odczytu.'),
    relations.length ? el('ul', {class: 'se-relation-list'}, relations.map(edge => el('li', {},
      el('strong', {}, `${edge.kind || edge.type || 'relacja'} · ${endpoint(edge.source || edge.source_id || edge.origin)} → ${endpoint(edge.target || edge.target_id)} `),
      el('span', {}, edge.qualification || edge.metadata?.qualification || edge.axes?.evidence || 'Kwalifikacja nieokreślona'),
      edge.description || edge.explanation ? el('p', {}, edge.description || edge.explanation) : null,
      json('Przypięcie i dowody relacji', edge)))) : note('Nie dołączono relacji do tego artefaktu. Nie oznacza to kompletnego braku zależności.'),
    note('Opisy są metadanymi zakresu, nie komentarzami dopisywanymi do kodu. Kandydaci statyczni nie dowodzą wykonania.'));
}
function renderFile() {
  const file = state.file; if (!file) return;
  $('#se-file-body').dataset.lionSourceView='file';
  disposeEditor();
  $('#se-file-title').textContent = baseName(file.path); $('#se-file-path').textContent = file.path || '/';
  $('#se-file-body').classList.remove('se-source-changed');
  const readonly = Boolean(file.readonly); const directory = file.kind === 'directory';
  const toolbar = actions(
    ...(file.path?.toLowerCase().endsWith('.py')&&file.simulation_pin?[button('Symuluj ten plik',()=>{
      if(state.dirty)throw Error('Zachowaj lub odrzuć szkic przed symulacją przypiętej wersji pliku.');
      $('#source-file-dialog').close();return window.LionStudio.executeAction('simulate',{sourceFile:true});
    },{id:'se-simulate-file'})]:[]),
    button(file.historical ? 'Odczytaj bieżący plik' : 'Odczytaj ponownie', () => openFile(file.live_path ?? file.path, {functional_space: file.functional_space,currentDisk:Boolean(file.historical)}), {id: 'se-reread', disabled: file.historical && file.live_path === null}),
    button(directory ? 'Help katalogu' : file.historical&&!file.functional_space?.snapshot_id ? 'Help bieżącego pliku' : 'Help pliku', () => file.historical && file.functional_space?.snapshot_id ?
      window.LionSelfModel.openHelp({kind:'FUNCTIONAL_OBJECT',id:file.functional_space.artifact_id||file.artifact_id,snapshot_id:file.functional_space.snapshot_id,snapshot_digest:file.functional_space.snapshot_digest},{}) :
      window.LionSelfModel.openSourceHelp(file.path, file.kind), {id: 'se-source-help',title:file.historical&&!file.functional_space?.snapshot_id?'Otwiera Help bieżącego pliku na dysku; historyczny tekst edytora zachowuje swoje przypięcie.':'Help dokładnie wskazanego źródła'}),
    button('Wnętrze na scenie', () => analyze(file.path), {id: 'se-interior', disabled: directory || file.historical}),
    button('Edytuj tekst', startEditing, {id: 'se-edit', disabled: readonly || directory}),
    button('Przygotuj zapis', prepareEdit, {id: 'se-save', 'data-se-mutation': 'true'}),
    button(directory ? 'Usuń katalog…' : 'Usuń plik…', () => planDelete(file), {id: 'se-delete', class: 'danger', disabled: readonly, 'data-se-mutation': 'true', 'data-se-blocked': String(readonly)}),
    button('Historia operacji', () => showOperations(file.path), {id: 'se-history'}));
  toolbar.classList.add('se-file-toolbar');
  toolbar.prepend(button('Otwórz plik…', () => openWorkspaceBrowser(parentPath(file.path)), {id:'se-open-file'}));
  const facts=el('details',{id:'se-facts-toggle',class:'se-details se-compact-facts'},el('summary',{},
    `${file.historical?'Migawka · tylko odczyt':readonly?'Tylko odczyt':'Odczyt źródła'} · ${directory?'katalog':textFacts(file).newline_mode} · ${file.bytes ?? '?'} B · SHA ${String(file.sha256||file.tree_digest||'').slice(0,12)}…`),sourceFacts(file));
  const tabs=el('nav',{class:'se-workbench-tabs',role:'tablist','aria-label':'Przestrzeń edytora'},
    button('Kod i mapa',()=>setWorkbenchTab('code'),{id:'se-workbench-tab-code',role:'tab','aria-controls':'se-workbench','aria-selected':'true'}),
    button('Plan i wynik',()=>setWorkbenchTab('plan'),{id:'se-workbench-tab-plan',role:'tab','aria-controls':'se-plan','aria-selected':'false'}));
  const content=directory?json('Manifest plików w katalogu',file.manifest||file,true):codeEditor(file);
  const workspace=el('div',{id:'se-workbench',class:directory?'se-workbench se-directory-workbench':'se-workbench',role:'tabpanel','aria-labelledby':'se-workbench-tab-code'},content,
    directory?null:el('aside',{id:'se-symbols',class:'se-symbols','aria-label':'Interaktywna mapa struktury i relacji'}));
  const plan=el('section',{id:'se-plan',class:'se-plan',role:'tabpanel',hidden:true,'aria-labelledby':'se-workbench-tab-plan'},note('Przygotuj zapis szkicu albo plan zmiany wybranego symbolu. Tutaj zobaczysz różnice przed zastosowaniem.'));
  $('#se-file-body').replaceChildren(...[toolbar,facts,el('p',{id:'se-dirty',class:'se-unsaved',hidden:true},'Niezapisany szkic tekstu'),tabs,workspace,plan,
    relationContext(file.functional_space),file.diagnostics?.length?json('Ograniczenia i diagnostyka analizy',file.diagnostics):null].filter(Boolean));
  if(!directory) {
    state.structure=mountSourceStructure({host:$('#se-symbols'),file,onSelect:focusSymbol,onLine:goToLine,
      onModel:symbol=>run(()=>analyze(file.path,symbol)),onDelete:symbol=>run(()=>planSymbol(symbol)),onRelation:edge=>run(()=>showRelationEvidence(edge))});
    state.editor=mountSourceEditor({host:$('#se-code-host'),value:displayText(file),readOnly:true,label:'Treść pliku '+file.path,
      onChange:updateDraft,onNavigate:view=>state.structure?.update(view),onSave:()=>run(prepareEdit)});
    state.structure.update(state.editor.getState());
  }
  setWorkbenchTab('code');updateButtons();
}
function symbolIdentity(symbol) { return `${symbol.qualified_name || symbol.name || symbol.title || ''}:${symbol.line || symbol.start_line || ''}`; }
function focusSymbol(symbol) {
  setWorkbenchTab('code');state.editor?.selectSymbol(symbol);
}
function showRelationEvidence(edge) {
  const host=$('#se-symbol-selection');if(!host)return;
  state.structure?.setMode('structure');
  host.replaceChildren(el('h4',{},'Relacja przypiętego zakresu'),json('Tożsamość i dowody',edge,true),
    note('Relacja zachowuje identyfikatory zakresu i migawki. Nie utożsamiamy jej automatycznie z podobnym identyfikatorem na innej scenie.'));
}
function sourceSymbol(symbol) { return {qualified_name: symbol.qualified_name, line: symbol.line || symbol.start_line}; }
async function analyze(path, symbol) {
  if (state.dirty) throw new Error('Przed wejściem do modelu wnętrza zapisz albo odrzuć szkic tekstu pliku. Analiza dotyczy przypiętych plików na dysku.');
  let result;
  const pin=livePin(),key=pinKey(pin);
  const sceneProject=window.LionStudio?.getSceneContext?.()?.project, sceneMeta=sceneProject?.metadata;
  const liveParent=pin?.mode==='LIVE'&&pin.generation===sceneMeta?.live_generation&&sceneMeta?.catalog_view
    ? {project_id:sceneProject.project_id,project_revision:sceneProject.revision,scope:sceneMeta.live_scope,
       generation:sceneMeta.live_generation,catalog_id:sceneMeta.catalog_view.catalog_id,catalog_revision:sceneMeta.catalog_view.revision}
    : sceneMeta?.source_model?.live_parent;
  if(pin?.mode==='HISTORY')return openFile(path);
  try {
    let verified;
    if(pin){
      verified=await observed('read',pin,{path});
      if(pinKey(livePin())!==key)return false;
      if(verified.source_root!==state.info?.source_root){return openFile(path);}
    }
    result=await api('analyze', {path, ...(symbol ? {symbol: sourceSymbol(symbol)} : {})});
    if(pinKey(livePin())!==key)return false;
    if(verified && result.sha256!==verified.sha256){showPinnedMismatch(path,verified.sha256,result.sha256);return false;}
  }
  catch (error) { showSourceIssue(path, error.message || String(error)); return false; }
  if (!result.project && (result.readonly || result.kind !== 'file')) {
    state.file = result; state.editing = false; state.dirty = false; hidePlan(); renderFile(); showDialog();
    const reason = result.reason || (result.kind === 'directory' ? 'To katalog. Otwórz plik, aby zbadać jego symbole i przepływ.' : 'Ten odczyt jest dostępny wyłącznie jako chronione źródło.');
    $('#se-file-body').prepend(note(reason)); status(reason, true); return false;
  }
  if (typeof window.LionStudio?.revealSourceArtifact !== 'function') {
    status('Analiza wnętrza jest dostępna. Scena nie udostępnia jeszcze wejścia do tego źródła.', true);
    $('#se-symbols')?.append(json('Wynik analizy wnętrza', result, true)); return result;
  }
  const dialog = $('#source-file-dialog'); const wasOpen = dialog.open;
  if (wasOpen) dialog.close();
  try {
    if(liveParent&&result.project?.metadata?.source_model)result.project.metadata.source_model.live_parent=structuredClone(liveParent);
    const opened = await window.LionStudio.revealSourceArtifact(result);
    if (opened === false && wasOpen) dialog.showModal();
  } catch (error) { if (wasOpen && !dialog.open) dialog.showModal(); throw error; }
  return result;
}
function showSourceIssue(path, reason) {
  disposeEditor();
  $('#se-file-title').textContent = 'Źródło niedostępne do modelowania'; $('#se-file-path').textContent = path;
  state.file = null; state.editing = false; state.dirty = false; state.plan = null;
  $('#se-file-body').replaceChildren(el('h3', {}, 'Powód i granice odczytu'), note(reason),
    note('Nie utworzono pustego modelu ani nie zmieniono pliku. Eksplorator pokazuje chronione źródła wraz z powodem ograniczenia.'),
    actions(button('Wybierz inny plik w edytorze',()=>openWorkspaceBrowser('')),button('Otwórz katalog nadrzędny', async () => { $('#source-file-dialog').close(); switchMode('files', {load: false}); await loadDirectory(parentPath(path)); })));
  showDialog(); status(reason, true);
}
function showPinnedMismatch(path, expected, current, context) {
  disposeEditor();
  state.file = null; state.editing = false; state.dirty = false; state.plan = null;
  $('#se-file-title').textContent = 'Źródło zmieniło wersję'; $('#se-file-path').textContent = path;
  $('#se-file-body').replaceChildren(...[
    note('Artefakt wskazuje inną wersję niż bieżący plik. Nie zastąpiono przypiętego źródła bieżącą treścią.'),
    json('Przypięcie i bieżący odczyt', {expected_sha256: expected, current_sha256: current}), relationContext(context),
    actions(button('Odczytaj bieżący plik jako osobny odczyt', () => openFile(path, {functional_space: context,currentDisk:true}))),
  ].filter(Boolean)); showDialog(); status('Przypięcie źródła jest historyczne. Odczyt bieżący wymaga osobnej akcji.', true);
}
async function prepareEdit() {
  if (!state.file || !state.editing || !state.dirty) return;
  const plan=await requestSourcePlan({kind: 'replace_text', path: state.file.path, expected_sha256: state.file.sha256,
    content: draftText(state.file, $('#se-editor').value, state.normalization)});
  if(!plan)return false;
  if (state.normalization) $('#se-plan').append(note(`Jawna normalizacja końców wierszy: ${textFacts(state.file).newline_mode} → ${state.normalization}. Zmiana dotyczy również bajtów formatu.`));
}
async function planSymbol(symbol) {
  if (state.dirty) throw new Error('Najpierw zastosuj albo odrzuć szkic tekstu. Usunięcie symbolu musi odnosić się do odczytanej wersji pliku.');
  return requestSourcePlan({kind: 'delete_symbol', path: state.file.path, expected_sha256: state.file.sha256, symbol: sourceSymbol(symbol)});
}
async function planDelete(file) {
  if (file.readonly) throw new Error('Źródło jest chronione: ' + (file.reason || 'Tylko odczyt'));
  if (state.dirty) throw new Error('Najpierw zastosuj albo odrzuć szkic tekstu.');
  let pinned = file;
  if (file.kind === 'directory' && !file.tree_digest) pinned = await api('read', undefined, {path: file.path});
  const digest = pinned.kind === 'directory' ? pinned.tree_digest : pinned.sha256;
  if (!digest) throw new Error('Brak przypiętego skrótu źródła. Odczytaj je ponownie.');
  return requestSourcePlan({kind: pinned.kind === 'directory' ? 'delete_tree' : 'delete_file', path: pinned.path, expected_sha256: digest});
}
function renderPlan() {
  const plan = state.plan; const host = $('#se-plan'); if (!host || !plan) return;
  const files = plan.preview?.files || []; const deleting = plan.kind?.startsWith('delete');
  host.replaceChildren(el('h3', {}, deleting ? 'Podgląd usunięcia źródła' : 'Podgląd zmiany źródła'),
    note('Ta operacja zmienia rzeczywiste pliki projektu. Przed zastosowaniem sprawdź ścieżki i różnice. Zmiana odczytanej wersji pliku unieważnia plan.'),
    el('p', {class: 'se-operation-summary'}, `${plan.kind} · ${plan.path} · ${files.length} plików`),
    el('ul', {class: 'se-affected'}, ...files.map(file => el('li', {}, el('code', {}, file.path), el('small', {}, `przed ${file.before_sha256 || 'brak'} → po ${file.after_sha256 || 'usunięty'}`)))),
    el('pre', {class: 'se-diff'}, typeof plan.preview?.diff === 'string' ? plan.preview.diff : pretty(plan.preview?.diff || plan.preview || {})),
    plan.impact ? json('Wpływ: kandydaci zależności i pokrycie', plan.impact, true) : null,
    plan.dependencies?.length ? json('Przypięte wersje zależności', plan.dependencies, true) : null,
    json('Przypięcie planu', {plan_id: plan.plan_id, plan_digest: plan.plan_digest, scope: plan.scope}),
    actions(button(deleting ? 'Zastosuj usunięcie plików' : 'Zastosuj zmianę plików', executePlan, {id: 'se-execute', class: deleting ? 'danger' : 'primary', 'data-se-mutation': 'true'}),
      button('Odrzuć plan', () => { hidePlan(); status('Plan odrzucony. Pliki pozostały bez zmian.'); }, {id: 'se-discard-plan'})));
  setWorkbenchTab('plan');host.scrollIntoView?.({block: 'nearest'}); status('Plan przygotowany. Źródła nie zostały jeszcze zmienione.'); updateButtons();
}
async function executePlan() {
  const plan = state.plan; if (!plan) return;
  if(!state.planContext||!sameSourceContext(state.planContext)){hidePlan();return staleSourceResponse();}
  // Lock remains active until an authoritative receipt or a failed request.
  const editor=state.editor;const file=state.file;const wasReadonly=editor?.textarea?.readOnly;
  state.effectPending=true;editor?.setReadOnly(true);let receipt;
  try {
    receipt=await api('execute', {plan_id: plan.plan_id, plan_digest: plan.plan_digest});
    if(receipt.status!=='APPLIED')throw new Error('Broker nie potwierdził zastosowania operacji. Widok i przypięcia pozostają bez zmian.');
  } catch(error) {
    if(state.editor===editor&&state.file===file)editor?.setReadOnly(Boolean(wasReadonly));throw error;
  } finally {state.effectPending=false;}

  state.receipt = receipt; state.dirty = false; state.editing = false; state.plan = null;
  if (state.file) state.file.historical = true;
  // The historical pin belongs to the original read, not the replacement draft.
  if(state.file)renderFile();
  refreshSourceFacts();
  notifySourceChange(receipt, {path: plan.path, operation: plan.kind});
  $('#se-plan').replaceChildren(el('h3', {}, 'Operacja zastosowana'), note(`${receipt.status} · ${receipt.path || plan.path}`),
    compatibilityNotice(receipt),
    json('Potwierdzenie brokera i odczyt po zmianie', receipt, true),
    actions(button('Przywróć poprzednią wersję', () => restoreReceipt(receipt), {id: 'se-restore', 'data-se-mutation': 'true'}),
      ['replace_text', 'delete_symbol'].includes(plan.kind) ? button('Odczytaj nowy model wnętrza', () => analyze(plan.path), {id: 'se-reanalyze'}) : null,
      button('Zamknij i odśwież katalog', async () => { $('#source-file-dialog').close(); await loadDirectory(parentPath(plan.path)); },{'data-window-control':'close'})));
  state.editor?.setReadOnly(true);state.structure?.refreshGuards();
  $('#se-file-body').classList.add('se-source-changed');setWorkbenchTab('plan');
  status('Broker zapisał zmianę i potwierdzenie. Widok wcześniejszej treści jest historyczny.');
  await loadDirectory(state.path);
  status('Broker potwierdził zmianę. Tekst i model sprzed operacji pozostają historyczne; ponowny odczyt jest osobną akcją.');
}
async function restoreReceipt(receipt) {
  const restored = await api('restore', {receipt_id: receipt.receipt_id, receipt_digest: receipt.receipt_digest});
  if (restored.status !== 'RESTORED') throw new Error('Broker nie potwierdził przywrócenia. Widok i przypięcia pozostają bez zmian.');
  const path = restored.path || receipt.path || state.file?.path;
  state.receipt = restored; if (state.file) state.file.historical = true;
  refreshSourceFacts();
  state.editor?.setReadOnly(true);state.structure?.refreshGuards();
  $('#se-file-body').classList.add('se-source-changed');
  notifySourceChange(restored, {path, operation: 'restore'});
  let current = null;
  // A bounded read decides which explicit follow-up is available; it never
  // replaces the historical editor or the currently displayed model.
  if (path) try { current = await api('read', undefined, {path}); } catch (_) { /* Parent exploration remains available. */ }
  let host = $('#se-plan'); if (!host) { host = el('section', {id: 'se-plan', class: 'se-plan', 'aria-label': 'Wynik przywracania źródła'}); $('#se-file-body').append(host); }
  host.replaceChildren(el('h3', {}, 'Przywrócenie potwierdzone'), json('Potwierdzenie przywrócenia', restored, true),
    compatibilityNotice(restored),
    note('Poprzednio otwarty tekst i model zachowują swoje przypięcia. Bieżące źródło odczytasz osobną akcją.'),
    actions(current?.kind === 'file' ? button('Odczytaj nowy model wnętrza', () => analyze(path), {id: 'se-reanalyze'}) : null,
      current ? button('Odczytaj bieżący tekst / manifest', () => openFile(path), {id: 'se-read-current'}) : null,
      button('Otwórz katalog nadrzędny', async () => { $('#source-file-dialog').close(); await loadDirectory(parentPath(path || '')); })));
  await loadDirectory(state.path);
  status('Przywrócono pliki zgodnie z potwierdzeniem brokera.');
  return restored;
}
function notifySourceChange(receipt, {path = receipt.path, operation = receipt.kind} = {}) {
  window.dispatchEvent(new CustomEvent('lion:sourcechanged', {detail: {receipt_id: receipt.receipt_id, status: receipt.status, path, operation, compatibility: receipt.compatibility || null}}));
}
function compatibilityNotice(receipt) {
  const observation = receipt.compatibility;
  if (!observation) return null;
  const summary = observation.summary || {}, tasks = observation.items || [];
  const uncovered = (observation.evaluations || []).reduce((sum, item) => sum + (item.uncovered_events || 0), 0);
  const incomplete = ['NEEDS_RETRY', 'PARTIAL'].includes(observation.status);
  return el('section', {class: 'se-compatibility', 'aria-label': 'Zadania zgodności po zmianie'},
    el('h4', {}, incomplete ? 'Sprawdzenie zgodności wymaga uwagi' : 'Zadania zgodności po zmianie'),
    note(`Sprawdzone zakresy: ${summary.evaluated_scopes || 0}. Wymagane zadania: ${summary.required_tasks || 0}.`),
    ...tasks.slice(0, 8).map(task => note(`${task.title || task.name} · ${task.status}`)),
    uncovered ? note(`Zmiany bez dopasowanej reguły: ${uncovered}. Uzupełnij reguły przed oceną zgodności.`) : null,
    summary.evaluated_scopes === 0 ? note('Brak pasującej bazy zakresu. Ustaw migawkę BASELINE i reguły, aby wykrywać zależne zadania.') : null,
    incomplete ? note(observation.error || `Niepełne sprawdzenie: błędy ${summary.failed_scopes || 0}, pominięte zakresy ${summary.omitted_scopes || 0}. Zapis pliku zachował swoje potwierdzenie.`) : null,
    button('Otwórz reguły i zadania zgodności', async () => {
      if (!window.LionFunctionalSpaces?.open) throw Error('Pracownia funkcjonalności jeszcze się uruchamia.');
      $('#source-file-dialog')?.close();
      return window.LionFunctionalSpaces.open({tab: 'triggers'});
    }, {id: 'se-compatibility-tasks'}));
}
async function showOperations(path) {
  if (!canLeave()) return;
  const prior=captureSourceContext();const [plans, receipts] = await Promise.all([api('plans', undefined, {path}), api('receipts', undefined, {path})]);
  if(!sameSourceContext(prior))return staleSourceResponse();
  $('#se-file-body').dataset.lionSourceView='history';
  disposeEditor();showDialog(); $('#se-file-title').textContent = 'Historia operacji'; $('#se-file-path').textContent = path || 'Źródła Studio';
  state.file = null; state.editing = false; state.dirty = false; state.plan = null;
  const receiptRows = entries(receipts).map(receipt => el('article', {class: 'se-symbol'},
    el('strong', {}, `${receipt.status || 'Potwierdzenie'} · ${receipt.path || receipt.plan_id || receipt.receipt_id}`),
    json('Przypięte potwierdzenie', receipt),
    receipt.status === 'APPLIED' ? button('Przywróć tę operację', () => restoreReceipt(receipt), {'data-se-mutation': 'true'}) : null));
  $('#se-file-body').replaceChildren(note('Historia dotyczy operacji brokera na plikach. Usunięcie artefaktu z widoku oraz usunięcie pliku są osobnymi operacjami.'),
    el('h3', {}, 'Potwierdzenia i przywracanie'), ...(receiptRows.length ? receiptRows : [note('Brak zapisanych operacji.')]), json('Przygotowane plany', plans));
}
let menu = null;
function closeMenu() { if (menu) { menu.remove(); menu = null; } }
function showMenuAtRow(row, item) { const rect = row.getBoundingClientRect(); showMenu({clientX: rect.right - 10, clientY: rect.top + 24}, item); }
function showMenu(event, item) {
  closeMenu(); const directory = item.kind === 'directory';
  const action = (label, fn, attrs = {}) => button(label, async () => { closeMenu(); await fn(); }, {role: 'menuitem', ...attrs});
  menu = el('div', {class: 'se-context-menu', role: 'menu', 'aria-label': 'Operacje na źródle ' + item.path,
    onkeydown: event => {
      const buttons = [...menu.querySelectorAll('button:not(:disabled)')]; const at = buttons.indexOf(document.activeElement);
      if (event.key === 'Escape') { event.preventDefault(); closeMenu(); }
      else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) { event.preventDefault(); const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : (at + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length; buttons[next]?.focus(); }
    }}, el('span', {class: 'se-menu-caption'}, item.path),
    action(directory ? 'Otwórz katalog' : 'Otwórz plik', () => directory ? loadDirectory(item.path, {query: ''}) : openFile(item.path)),
    action(directory ? 'Help katalogu' : 'Help pliku', () => window.LionSelfModel.openSourceHelp(item.path, item.kind)),
    directory ? action('Manifest i skrót katalogu', () => openFile(item.path)) : action('Modeluj wnętrze pliku', () => analyze(item.path),{disabled:livePin()?.mode==='HISTORY'}),
    !directory ? action('Edytuj tekst', async () => { await openFile(item.path); if (state.file && !state.file.readonly && $('#se-editor')) { startEditing(); } }, {disabled: item.readonly}) : null,
    action(directory ? 'Zaplanuj usunięcie katalogu…' : 'Zaplanuj usunięcie pliku…', async () => { const file = await openFile(item.path); if (file) await planDelete(file); }, {disabled: item.readonly, class: 'danger'}),
    action('Historia / przywracanie', () => showOperations(item.path)),
    item.readonly ? el('span', {class: 'se-menu-reason'}, item.reason || 'Źródło chronione · tylko odczyt') : null);
  document.body.append(menu); const rect = menu.getBoundingClientRect();
  menu.style.left = Math.max(8, Math.min(event.clientX, window.innerWidth - rect.width - 8)) + 'px';
  menu.style.top = Math.max(8, Math.min(event.clientY, window.innerHeight - rect.height - 8)) + 'px';
  menu.querySelector('button:not(:disabled)')?.focus();
}
function sourceCandidates(artifact) {
  const meta = artifact?.metadata || {}; const sources = entries(artifact?.sources || artifact?.payload?.sources || []);
  return [meta.self_source?.path, meta.navigation?.source_location?.path, meta.source_location?.path,
    meta.source?.path, meta.source_workspace?.path, meta.source_path, meta.path, artifact?.source_path, artifact?.path,
    ...sources.map(source => typeof source === 'string' ? source : source.path || source.file_path)].filter(value => typeof value === 'string' && value);
}
async function artifactPath(artifact) {
  await ensureInfo(); const root = String(state.info.source_root || '').replace(/\\/g, '/').replace(/\/$/, '');
  const meta = artifact?.metadata || {}; const sources = entries(artifact?.sources || artifact?.payload?.sources || []);
  // An absolute provenance locator is authoritative. A relative path from an
  // external repository must never accidentally point at a same-named file here.
  const locations = [meta.navigation?.source_location, meta.source_location, meta.source_binding, meta.source, ...sources].filter(value => value && typeof value === 'object');
  const absoluteLocators = locations.map(value => value.local_path || value.absolute_path).filter(value => typeof value === 'string' && value);
  const sourceRoot = typeof meta.source_workspace?.source_root === 'string' ? meta.source_workspace.source_root.replace(/\\/g, '/') : '';
  if ((sourceRoot.startsWith('/') || /^[a-z]:\//i.test(sourceRoot)) && meta.source_workspace?.path) absoluteLocators.push(sourceRoot.replace(/\/$/, '') + '/' + meta.source_workspace.path);
  const candidates = absoluteLocators.length ? absoluteLocators : sourceCandidates(artifact);
  for (let path of candidates) {
    path = path.replace(/\\/g, '/'); const absolute = path.startsWith('/') || /^[a-z]:\//i.test(path);
    if (absolute) {
      const windows = /^[a-z]:\//i.test(root) || root.startsWith('//'); const equal = windows ? path.toLowerCase() === root.toLowerCase() : path === root;
      if (equal) return '';
      const same = windows ? path.toLowerCase().startsWith(root.toLowerCase() + '/') : path.startsWith(root + '/');
      if (!same) continue; path = path.slice(root.length + 1);
    }
    if (path === '.') return '';
    if (!path.includes(':') && !path.split('/').some(part => part === '..' || part === '.')) return path;
  }
  throw new Error('Artefakt nie wskazuje pliku we właściwym katalogu źródeł Studio. Sprawdź pochodzenie i ścieżkę źródła.');
}
async function openForArtifact(artifact) {
  const context = spaceContext(artifact);
  if (context?.snapshot_id && context?.artifact_id) return openSnapshotSource(artifact, context);
  let path;try{path=await artifactPath(artifact);}catch(error){if(!canLeave())return false;showSourceIssue(sourceCandidates(artifact)[0]||artifact?.name||'Artefakt',error.message||String(error));return false;}
  switchMode('files', {load: false});
  await loadDirectory(parentPath(path), {query: ''}); const file = await openFile(path, {functional_space: context, expected_sha256: artifactSourceHash(artifact, path)});
  if (!file) return false;
  const symbol = artifactSymbol(artifact, file); if (symbol) focusSymbol(symbol);
  return file;
}
function spaceContext(artifact) {
  const meta = artifact?.metadata || {}, context = meta.functional_space || meta.operational_spaces;
  return context ? {...context, artifact_id: context.artifact_id || meta.artifact_registry?.artifact_id || artifact.id} : undefined;
}
function artifactSourceHash(artifact, path) {
  const meta = artifact?.metadata || {}, direct = [meta.self_source, meta.navigation?.source_location, meta.source_location, meta.source_binding, meta.source, meta.source_workspace];
  const context = spaceContext(artifact), locations = [...direct, ...entries(context?.source_pins), ...entries(artifact?.sources)].filter(value => value && typeof value === 'object');
  return context?.source_sha256 || locations.find(value => value.sha256 && (!value.path || value.path.replace(/\\/g, '/') === path))?.sha256;
}
async function openSnapshotSource(artifact, context) {
  if (!canLeave()) return false;
  const prior=captureSourceContext();
  const response = await window.LionStudio.apiWorkbench('/api/functional-spaces/snapshot-source?' + qs({snapshot_id: context.snapshot_id, artifact_id: context.artifact_id}));
  const reading = response.read || response.reading;
  if (!reading || typeof (reading.text ?? reading.content) !== 'string') throw new Error('Migawka nie udostępnia przypiętej treści tego źródła. Bieżący plik nie zostanie użyty w jej zastępstwie.');
  const file = {...reading, text: reading.text ?? reading.content, kind: reading.kind || 'file', path: reading.path || artifact.name,
    historical: true, readonly: true, reason: 'PINNED_FUNCTIONAL_SNAPSHOT', functional_space: context,
    currentness: response.currentness || reading.currentness || 'PINNED', live_path: null};
  const expected = artifactSourceHash(artifact, file.path);
  if (expected && file.sha256 !== expected) throw new Error('Treść migawki nie zgadza się z przypięciem SHA-256 artefaktu. Nie otwarto innej wersji.');
  // A snapshot from another repository can share a relative filename. Offer a
  // live reread only when the immutable reading supplies a matching root/path.
  await ensureInfo();
  const clean = value => String(value || '').replace(/\\/g, '/').replace(/\/$/, '');
  const currentRoot = clean(state.info.source_root), snapshotRoot = clean(reading.source_root || response.source_root);
  const sameRoot = /^[a-z]:\//i.test(currentRoot) || currentRoot.startsWith('//') ? currentRoot.toLowerCase() === snapshotRoot.toLowerCase() : currentRoot === snapshotRoot;
  if (snapshotRoot && sameRoot) { try { file.live_path = await artifactPath({...artifact, metadata: {...artifact.metadata, source_path: file.path}}); } catch (_) { /* Pinned read remains available. */ } }
  if(!sameSourceContext(prior))return staleSourceResponse();
  state.file = file; state.editing = false; state.dirty = false; state.normalization = ''; hidePlan(); renderFile(); showDialog();
  const symbol = artifactSymbol(artifact, file); if (symbol) focusSymbol(symbol);
  status('Odczytano dokładną treść migawki. Zmiana zakresu lub odczyt bieżący nie zmienia tego przypięcia.'); return file;
}
function artifactSymbol(artifact, file) {
  const meta = artifact?.metadata || {}; const source = meta.self_source || {};
  const qualified = source.qualified_name || meta.qualified_name || meta.navigation?.qualified_name;
  const location = meta.navigation?.source_location || meta.source_location || {};
  const provenance = entries(artifact?.sources).find(item => item && typeof item === 'object' && (item.line_start || item.line));
  const line = source.line || source.line_start || location.line_start || location.line || provenance?.line_start || provenance?.line;
  const matches = entries(file?.symbols).filter(symbol => qualified ? symbol.qualified_name === qualified && (!line || symbol.line === line) : line && symbol.line === line);
  return matches.length === 1 ? matches[0] : undefined;
}
async function inspectArtifact(artifact) {
  if (state.dirty) throw new Error('Przed wejściem do modelu wnętrza zapisz albo odrzuć szkic tekstu pliku.');
  if (spaceContext(artifact)?.snapshot_id||livePin()?.mode==='HISTORY') return openForArtifact(artifact);
  const path = await artifactPath(artifact); const qualified = artifact?.metadata?.self_source?.qualified_name || artifact?.metadata?.qualified_name;
  let symbol;
  const expected = artifactSourceHash(artifact, path);
  if (qualified || expected) {
    try { const pin=livePin();const file=pin?await observed('read',pin,{path}):await api('read', undefined, {path});
      if(pinKey(pin)!==pinKey(livePin()))return false;
      if (expected && file.sha256 !== expected) { showPinnedMismatch(path, expected, file.sha256, artifact.metadata?.functional_space); return false; }
      symbol = artifactSymbol(artifact, file); }
    catch (error) { showSourceIssue(path, error.message || String(error)); return false; }
  }
  return analyze(path, symbol);
}
async function planDeleteSource(artifact) {
  if (artifact?.metadata?.source_workspace?.fragment === true || artifact?.metadata?.source_workspace?.deletable === false) throw new Error('Ten artefakt jest projekcją fragmentu lub odwołania, nie samodzielną jednostką usuwania. Otwórz właściwą definicję albo plik i przygotuj przypięty plan zmiany.');
  const file = await openForArtifact(artifact); if (!file) return false;
  if (file.historical) throw new Error('Migawka jest tylko do odczytu. Odczytaj bieżący plik osobną akcją, aby przygotować plan zmiany.');
  const symbol = artifactSymbol(artifact, file);
  if (symbol) return planSymbol(symbol);
  const kind = artifact?.metadata?.self_source?.kind || artifact?.kind;
  if (['function', 'method', 'class', 'section'].includes(kind)) throw new Error('Nie udało się przypiąć symbolu artefaktu do aktualnego pliku. Odczytaj wnętrze ponownie; cały plik nie zostanie usunięty zamiast symbolu.');
  return planDelete(file);
}
async function reviewPlanArgs(args, context) {
  const allowed = new Set(['kind', 'path', 'expected_sha256', 'symbol', 'content', 'dependencies']);
  if (!args || typeof args !== 'object' || Array.isArray(args) || Object.keys(args).some(key => !allowed.has(key))) throw new Error('Niepoprawna propozycja planu źródła. Oczekiwane: kind, path, expected_sha256 i opcjonalnie symbol/content/dependencies.');
  if (!['replace_text', 'delete_file', 'delete_tree', 'delete_symbol'].includes(args.kind) || typeof args.path !== 'string' || typeof args.expected_sha256 !== 'string') throw new Error('Propozycja zmiany wymaga rodzaju operacji, ścieżki i przypiętego SHA-256.');
  const file = await openFile(args.path); if (!file) return false;
  const plan=await requestSourcePlan(structuredClone(args));if(!plan)return false;
  if (context) $('#se-plan').append(json('Pochodzenie propozycji', context));
  return state.plan;
}
async function openWorkspaceBrowser(path=state.path,{offset=0,query='',exploreDisk=false}={}) {
  if(!canLeave())return false;
  const prior=captureSourceContext(), scenePin=livePin(),pin=exploreDisk?null:scenePin;
  await ensureInfo();
  const params={path,limit:80,offset,q:query};
  const result=pin?await observed('files',pin,params):await api('list',undefined,params);
  if(!sameSourceContext(prior)||pinKey(scenePin)!==pinKey(livePin()))return staleSourceResponse();
  disposeEditor();state.file=null;state.editing=false;state.dirty=false;state.plan=null;
  $('#se-file-body').dataset.lionSourceView=exploreDisk?'disk-browser':'browser';$('#se-file-title').textContent='Edytor źródeł';$('#se-file-path').textContent=result.source_root||state.info.source_root||'Źródła Studio';
  const browse=(path,params={})=>openWorkspaceBrowser(path,{...params,exploreDisk});
  const read=(path,params={})=>openFile(path,{...params,currentDisk:exploreDisk,explicitBroker:exploreDisk});
  const rows=entries(result).map(item=>button((item.kind==='directory'?'▸ ':'◇ ')+(item.name||baseName(item.path)),
    ()=>item.kind==='directory'?browse(item.path):read(item.path,{expected_sha256:item.sha256}),{class:'se-browser-file',title:item.path}));
  const form=el('form',{class:'se-browser-path',onsubmit:event=>{event.preventDefault();run(()=>browse($('#se-browser-path').value.trim().replace(/\\/g,'/'),{query:$('#se-browser-query').value.trim()}));}},
    el('label',{htmlFor:'se-browser-path'},'Katalog względem źródła'),el('input',{id:'se-browser-path',value:path,placeholder:'src/lion_studio'}),el('button',{type:'submit'},'Otwórz katalog'),
    el('label',{htmlFor:'se-browser-query'},'Filtr nazwy / ścieżki'),el('input',{id:'se-browser-query',type:'search',value:query,placeholder:'np. source-explorer'}));
  const direct=el('form',{class:'se-browser-path',onsubmit:event=>{event.preventDefault();run(()=>read($('#se-browser-filepath').value.trim().replace(/\\/g,'/')));}},
    el('label',{htmlFor:'se-browser-filepath'},'Otwórz plik po ścieżce względem źródła'),el('input',{id:'se-browser-filepath',required:true,placeholder:'src/lion_studio/model.py'}),el('button',{type:'submit'},'Otwórz plik'));
  const total=result.total??rows.length;
  $('#se-file-body').replaceChildren(el('section',{id:'se-workspace-browser',class:'se-workspace-browser'},
    el('h3',{},exploreDisk?'Eksploracja bieżącego katalogu brokera':'Wybierz plik do edycji'),exploreDisk?note('Lista przedstawia dysk w chwili odczytu. Może zawierać ścieżki poza zakresem obserwacji projektu.'):null,note('Otwórz plik z katalogu źródeł. Edycja działa na szkicu; zapis wymaga przypiętego planu i podglądu różnic.'),form,
    actions(button('Katalog główny',()=>browse('')),button('↑ Katalog nadrzędny',()=>browse(parentPath(path)),{disabled:!path})),
    el('div',{class:'se-browser-files'},...rows),
    el('nav',{class:'se-map-pagination','aria-label':'Strony plików w edytorze'},button('← Poprzednie',()=>browse(path,{offset:Math.max(0,offset-80),query}),{id:'se-browser-previous',disabled:offset===0}),
      el('span',{},total?`${offset+1}–${Math.min(offset+rows.length,total)} / ${total}`:'Brak wyników'),button('Następne →',()=>browse(path,{offset:offset+80,query}),{id:'se-browser-next',disabled:offset+rows.length>=total})),direct));
  switchMode('files',{load:false});showDialog();status('Pracownia źródeł jest gotowa. Wybierz plik.');return result;
}
async function openWorkspace(options={}) {
  if(options.path)return openFile(options.path,options);
  // Reopening the workbench must preserve an uncommitted draft.
  if(state.dirty&&state.file){showDialog();setWorkbenchTab('code');state.editor?.focus();return state.file;}
  const context=window.LionStudio?.getSceneContext?.();const selection=context?.selection;
  const selected=options.artifact||(selection&&selection.type!=='relation'?context.project?.artifacts?.find(item=>item.id===selection.id):null);
  if(selected&&(sourceCandidates(selected).length||spaceContext(selected)?.snapshot_id))return openForArtifact(selected);
  if(state.file){showDialog();setWorkbenchTab('code');state.editor?.focus();return state.file;}
  return openWorkspaceBrowser(state.path);
}
function closeWorkspace() {
  if(state.effectPending){status('Trwa zapis pliku. Poczekaj na potwierdzenie brokera przed zamknięciem edytora.',true);return false;}
  if(!canLeave())return false;state.viewEpoch++;hidePlan();
  if(state.dirty&&state.file){state.dirty=false;state.editing=false;renderFile();}
  $('#source-file-dialog').close();return true;
}
function mount() {
  const sidebar = $('#sidebar'); if (!sidebar) return;
  for (const child of [...sidebar.children]) child.classList.add('se-structure-element');
  const tabs = el('div', {class: 'se-sidebar-tabs', role: 'tablist', 'aria-label': 'Tryb eksploracji'},
    button('Struktura projektu', () => switchMode('structure'), {id: 'se-tab-structure', role: 'tab', 'aria-selected': 'true', 'aria-controls': 'tree'}),
    button('Pliki', () => switchMode('files'), {id: 'se-tab-files', role: 'tab', 'aria-selected': 'false', 'aria-controls': 'se-panel'}));
  sidebar.prepend(tabs);
  sidebar.append(el('section', {id: 'se-panel', class: 'se-panel', role: 'tabpanel', 'aria-labelledby': 'se-tab-files', hidden: true},
    el('div', {class: 'se-source-heading'}, el('h2', {}, 'Źródła Studio'), el('small', {id: 'se-root'}, 'Katalog aplikacji'),
      button('Eksploruj bieżący dysk',()=>openWorkspaceBrowser('',{exploreDisk:true}),{id:'se-explore-disk'})),
    el('form', {class: 'se-filters', onsubmit: event => { event.preventDefault(); clearTimeout(state.timer); loadDirectory($('#se-path').value.trim().replace(/\\/g, '/'), {query: $('#se-query').value.trim()}); }},
      el('label', {}, 'Ścieżka względem źródeł', el('input', {id: 'se-path', value: '', placeholder: 'src/lion_studio'})),
      el('label', {}, 'Szukaj nazw / ścieżek w katalogu', el('input', {id: 'se-query', type: 'search', placeholder: 'Szukaj plików…', oninput: () => { clearTimeout(state.timer); state.timer = setTimeout(() => loadDirectory(state.path, {query: $('#se-query').value.trim()}), 300); }})),
      actions(el('button', {type: 'submit', class: 'primary'}, 'Otwórz'), button('Odśwież', () => loadDirectory(),{'data-window-control':'refresh'}), button('↑', () => loadDirectory(parentPath(state.path), {query: ''}), {'aria-label': 'Katalog nadrzędny'}))),
    el('nav', {id: 'se-breadcrumbs', class: 'se-breadcrumbs', 'aria-label': 'Ścieżka źródła'}),
    el('div', {id: 'se-results', class: 'se-results', role: 'list', 'aria-label': 'Pliki i katalogi'}, note('Wybierz tryb Pliki, aby odczytać źródła.')),
    el('div', {id: 'se-pagination', class: 'se-pagination'}), el('p', {id: 'se-status', class: 'se-status', role: 'status', 'aria-live': 'polite'}),
    actions(button('Historia zmian plików', () => showOperations(''), {class: 'se-history-all'}))));
  const dialog = el('dialog', {id: 'source-file-dialog', class: 'se-dialog', 'aria-labelledby': 'se-file-title',
    oncancel: event => { event.preventDefault();closeWorkspace(); }},
    el('header', {class: 'se-dialog-heading'}, el('div', {}, el('span', {class: 'se-eyebrow'}, 'PLIK · STRUKTURA · PLAN ZMIANY'), el('h2', {id: 'se-file-title'}, 'Źródło'), el('p', {id: 'se-file-path'})),
      button('Zamknij', closeWorkspace, {'data-window-control':'close',class: 'se-close','aria-label':'Zamknij edytor źródeł'})),
    el('div', {id: 'se-file-body', class: 'se-file-body'}), el('footer', {id: 'se-file-status', class: 'se-status', role: 'status', 'aria-live': 'polite'}));
  document.body.append(dialog);
  $('#source-editor-button')?.addEventListener('click',()=>run(()=>openWorkspace()));
  // The editor consumes its own shortcuts first. This bubble listener protects
  // app-level scene undo without swallowing the editor's local history.
  dialog.addEventListener('keydown', event => {
    if (!(event.ctrlKey || event.metaKey)) return;
    const key=event.key.toLowerCase();
    if(['f','h','g','s','z','y'].includes(key))event.stopPropagation?.();
    if(key==='g'&&$('#se-editor')){event.preventDefault();$('#se-line')?.focus();$('#se-line')?.select?.();}
    if(key==='s'){event.preventDefault();run(prepareEdit);}
  });
  document.addEventListener('pointerdown', event => { if (menu && !menu.contains(event.target)) closeMenu(); }, {capture: true});
  document.addEventListener('keydown', event => { if (event.key === 'Escape') closeMenu(); });
  window.addEventListener('beforeunload', event => { if (state.dirty) { event.preventDefault(); event.returnValue = ''; } });
  window.addEventListener('lion:basechanged',event=>{
    if(state.dirty&&event.detail?.project_id===livePin()?.project_id)
      status('Baza pliku zmieniła się do g'+event.detail.generation+'. Zachowano szkic. Przed zapisem sprawdź różnice.',true);
  });
  let lastGeneration=pinKey(livePin()), lastOwner=livePin()?.project_id;
  window.addEventListener('lion:sourcegeneration',()=>{
    const pin=livePin(),key=pinKey(pin);
    if(key===lastGeneration)return;
    const ownerChanged=lastOwner!==pin?.project_id;
    lastGeneration=key;lastOwner=pin?.project_id;
    state.request++;state.viewEpoch++;state.listing=null;closeMenu();$('#se-results').replaceChildren();
    if(ownerChanged){state.path='';state.offset=0;state.q='';}
    if($('#se-workspace-browser')&&$('#se-file-body')?.dataset.lionSourceView==='browser'&&$('#source-file-dialog')?.open&&!state.dirty)
      void run(()=>openWorkspaceBrowser($('#se-browser-path')?.value||'',{query:$('#se-browser-query')?.value||''}));
    if(state.mode==='files')void loadDirectory(state.path,{offset:state.offset,query:state.q});
    if($('#source-file-dialog')?.open && state.file && state.file.live_generation!==pin?.generation){
      status(state.dirty?'Zachowano niezapisany szkic. Baza źródłowa zmieniła generację.':'Otwarty plik jest przypięty do wcześniejszego odczytu. Możesz odczytać bieżący plik.',true);
    }
  });
  window.LionSourceExplorer = Object.freeze({openWorkspace:options=>run(()=>openWorkspace(options)),openBrowser:path=>run(()=>openWorkspaceBrowser(path)),open: (path, options = {}) => run(async () => { switchMode('files', {load: false}); await ensureInfo(); return path ? openFile(path, options) : loadDirectory(''); }),
    openForArtifact: artifact => run(() => openForArtifact(artifact)), planDeleteSource: artifact => run(() => planDeleteSource(artifact)),
    inspectArtifact: artifact => run(() => inspectArtifact(artifact)), sourcePathFor: artifactPath,
    reviewPlanArgs: (args, context) => run(() => reviewPlanArgs(args, context)),
    analyze: (path, symbol) => run(() => analyze(path, symbol)),
    simulationFile(explicit=false){
      const file=state.file;
      if((!explicit&&state.mode!=='files')||!file?.path?.toLowerCase().endsWith('.py')||!file.simulation_pin)return null;
      const pin=livePin();
      if(file.simulation_pin.project_id!==pin?.project_id)return null;
      return {...file.simulation_pin,path:file.path,sha256:file.sha256,dirty:state.dirty};
    },
    get state() { return structuredClone({mode: state.mode, path: state.path, query: state.q, busy: state.busy, dirty: state.dirty, file: state.file?.path, sha256: state.file?.sha256, plan: state.plan?.plan_id, receipt: state.receipt?.receipt_id}); }});
}
mount();
