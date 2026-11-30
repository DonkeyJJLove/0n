/* LION architecture workbench. Repository inspection is explicit and read only;
   generation traces are simulations. Text from repositories is always DOM text. */
const W = {
  tab: 'architecture', catalogs: [], catalog: null, detail: null,
  offset: 0, limit: 75, parent: null, query: '', kind: '', layer: '',
  busy: false, token: '', repositories: [], inspected: null,
  process: null, savedProcesses: [], simulation: null, request: 0, scope: null,
  sourceInteriorOrigin: false, includeArchived: false,
};
const $ = selector => document.querySelector(selector);
const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === 'class') node.className = value;
    else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
    else if (key === 'text') node.textContent = value;
    else if (key === 'value') node.value = value;
    else if (value !== null && value !== undefined && value !== false) node.setAttribute(key, value === true ? '' : String(value));
  }
  for (const child of children.flat(Infinity)) if (child !== null && child !== undefined) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
};
const button = (label, action, attrs = {}) => el('button', {type: 'button', onclick: () => run(action), ...attrs}, label);
const json = value => JSON.stringify(value, null, 2);
const count = value => Number.isFinite(Number(value)) ? Number(value).toLocaleString('pl-PL') : '—';
const cell = (label, value) => el('div', {class: 'wb-fact'}, el('dt', {}, label), el('dd', {}, value === null || value === undefined || value === '' ? 'UNKNOWN / brak deklaracji' : String(value)));
const field = (label, input, hint) => el('label', {class: 'wb-field'}, el('span', {}, label), input, hint ? el('small', {}, hint) : null);
const input = (id, value = '', type = 'text') => el('input', {id, type, value});
const opts = (values, selected = '') => values.map(([value, label]) => el('option', {value, selected: String(value) === String(selected)}, label));
const summaryOf = result => result.summary || result.catalog || result;
function message(text, error = false) {
  const status = $('#wb-status'); status.textContent = text; status.classList.toggle('wb-error', error);
}
async function run(action) {
  if (W.busy) return;
  W.busy = true; $('#wb-body').setAttribute('aria-busy', 'true'); $('#wb-progress').hidden = false;
  try { await action(); } catch (error) {
    message(error.message || String(error), true);
    if (error.issues) $('#wb-error-details').replaceChildren(el('summary', {}, 'Szczegóły walidacji'), el('pre', {}, json(error.issues)));
  } finally { W.busy = false; $('#wb-body').removeAttribute('aria-busy'); $('#wb-progress').hidden = true; }
}
async function api(path, body) {
  if (typeof window.LionStudio?.apiWorkbench === 'function') return window.LionStudio.apiWorkbench(path, body);
  if (body !== undefined && !W.token) W.token = (await api('/api/state')).token;
  const response = await fetch(path, {method: body === undefined ? 'GET' : 'POST', headers: body === undefined ? {} : {'Content-Type': 'application/json', 'X-Lion-Token': W.token}, body: body === undefined ? undefined : JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) { const error = new Error(data.error || `HTTP ${response.status}`); error.issues = data.issues || data.diagnostics; throw error; }
  return data;
}
function queryString(values) { return new URLSearchParams(Object.entries(values).filter(([, value]) => value !== null && value !== undefined)).toString(); }
function download(name, value) {
  const url = URL.createObjectURL(new Blob([json(value)], {type: 'application/json;charset=utf-8'}));
  const link = el('a', {href: url, download: name}); document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function safeLink(url) {
  try { const parsed = new URL(url); if (['https:', 'http:'].includes(parsed.protocol)) return el('a', {href: parsed.href, target: '_blank', rel: 'noopener noreferrer'}, 'Otwórz dokładne miejsce w Git ↗'); } catch (_) { /* local or absent URI */ }
  return el('span', {class: 'wb-muted'}, 'Brak publicznego odnośnika do tego źródła.');
}
function mount() {
  const dialog = el('dialog', {id: 'architecture-workbench', class: 'wb-dialog', 'aria-labelledby': 'wb-title'},
    el('header', {class: 'wb-header'}, el('div', {}, el('span', {class: 'wb-eyebrow'}, 'LION · MODEL WIELU REPOZYTORIÓW'), el('h1', {id: 'wb-title'}, 'Architektura i ewolucja')),
      button('×', close, {id:'wb-close','aria-label':'Zamknij architekturę (Esc)',title:'Zamknij (Esc)'})),
    el('nav', {class: 'wb-tabs', role: 'tablist', 'aria-label': 'Perspektywa modelowania'},
      ...[['architecture', 'Struktura i semantyka'], ['repositories', 'Repozytoria / Git'], ['processes', 'Proces i generacje']].map(([id, title]) => button(title, () => changeTab(id), {id: 'wb-tab-' + id, role: 'tab', 'aria-controls': 'wb-body', 'aria-selected': id === W.tab, tabindex: id === W.tab ? 0 : -1, 'data-wb-tab': id}))),
    el('div', {id: 'wb-progress', class: 'wb-progress', hidden: true}, 'Trwa operacja…'),
    el('main', {id: 'wb-body', class: 'wb-body', role: 'tabpanel', 'aria-labelledby': 'wb-tab-architecture'}),
    el('footer', {class: 'wb-footer'}, el('p', {id: 'wb-status', role: 'status', 'aria-live': 'polite'}, 'Wybierz katalog architektury lub zaindeksuj repozytorium.'), el('details', {id: 'wb-error-details'})));
  document.body.append(dialog);
  dialog.addEventListener('cancel', event => { if (W.busy) { event.preventDefault(); message('Operacja trwa. Poczekaj na jej wynik.'); } });
  dialog.addEventListener('close', () => $('#architecture-workbench-button')?.focus());
  $('.wb-tabs').addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault(); const tabs = [...$('.wb-tabs').querySelectorAll('[role=tab]')]; let i = tabs.indexOf(document.activeElement);
    i = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (i + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    tabs[i].focus(); tabs[i].click();
  });
  $('#architecture-workbench-button').addEventListener('click', () => { W.sourceInteriorOrigin = false; dialog.showModal(); run(async () => { await loadCatalogs(); await changeTab(W.tab); }); });
}
function close() { $('#architecture-workbench').close(); }
async function changeTab(tab) {
  W.tab = tab; $('#wb-error-details').replaceChildren();
  for (const item of $('.wb-tabs').querySelectorAll('[role=tab]')) { const active = item.dataset.wbTab === tab; item.setAttribute('aria-selected', active); item.tabIndex = active ? 0 : -1; }
  $('#wb-body').setAttribute('aria-labelledby', 'wb-tab-' + tab);
  if (tab === 'architecture') { renderArchitecture(); if (W.catalog) await loadNodes(); }
  if (tab === 'repositories') renderRepositories();
  if (tab === 'processes') { renderProcesses(); if (W.catalog && !W.process) await loadProcess(); }
}
async function loadCatalogs(preferredId) {
  const result = await api('/api/architecture/catalogs' + (W.includeArchived ? '?include_archived=true' : '')); W.catalogs = result.catalogs || [];
  const wanted = preferredId || W.catalog?.catalog_id;
  W.catalog = W.catalogs.find(item => item.catalog_id === wanted) || W.catalogs[0] || null;
}
async function selectCatalog(id) {
  W.catalog = W.catalogs.find(item => item.catalog_id === id) || null;
  resetCatalogScope(); W.process = null; W.simulation = null;
  await changeTab(W.tab);
}
function resetCatalogScope(parent = null) {
  W.parent = parent; W.scope = null; W.detail = null; W.offset = 0; W.query = ''; W.kind = ''; W.layer = '';
  // Invalidate an older asynchronous query before rendering a fresh selection.
  W.request += 1;
}
async function resetCatalogView(parent = null) {
  resetCatalogScope(parent); renderArchitecture(); await loadNodes();
}
function catalogLocalRoot() {
  const repository = W.catalog?.repositories?.find(item => item.local_path || item.path);
  return repository?.local_path || repository?.path;
}
async function reindexCurrentCatalog() {
  const path = catalogLocalRoot();
  if (!path) { await changeTab('repositories'); message('Podaj pełną ścieżkę katalogu do indeksowania.'); return; }
  W.inspected = await api('/api/repositories/inspect', {path});
  await changeTab('repositories');
  message('Wybierz jawnie przypięty Git lub bieżące pliki lokalne, a następnie zaindeksuj katalog.');
}
function catalogPicker(id = 'wb-catalog') {
  const select = el('select', {id, 'aria-label': 'Katalog architektury', onchange: event => run(() => selectCatalog(event.target.value))},
    ...opts(W.catalogs.map(item => [item.catalog_id, `${item.archived ? '[ARCHIWUM] ' : ''}${item.name} (${count(item.node_count)} elementów)`]), W.catalog?.catalog_id));
  if (!W.catalogs.length) select.append(el('option', {}, 'Brak katalogów — zaindeksuj repozytorium'));
  return select;
}
function requireEditableCatalog() {
  if (!W.catalog) throw new Error('Najpierw wybierz katalog.');
  if (W.catalog.archived) throw new Error('Model jest w archiwum. Najpierw przywróć go do edycji; historia i źródła pozostają dostępne.');
}
async function changeCatalogArchive() {
  if (!W.catalog) throw new Error('Najpierw wybierz katalog.');
  const selected = W.catalog, restoring = Boolean(selected.archived);
  if (!window.confirm(restoring ? `Przywrócić model „${selected.name}” do aktywnej edycji?` : `Archiwizować model „${selected.name}”? Zniknie z listy aktywnych modeli. Historia zostanie zachowana, a pliki źródłowe pozostaną bez zmian.`)) return;
  const result = await api('/api/architecture/' + (restoring ? 'restore-archive' : 'archive'), {catalog_id: selected.catalog_id, expected_revision: selected.revision});
  W.includeArchived = true;
  await loadCatalogs(summaryOf(result).catalog_id || selected.catalog_id);
  resetCatalogScope(); W.process = null; W.simulation = null;
  renderArchitecture(); if (W.catalog) await loadNodes();
  message(restoring ? 'Przywrócono model. Poprzednie rewizje pozostały w historii.' : 'Model przeniesiono do archiwum. Możesz go przywrócić; pliki źródłowe i historia pozostały zachowane.');
}
function renderArchitecture() {
  const controls = el('div', {class: 'wb-catalog-bar'}, field('Projekt / katalog architektury', catalogPicker()),
    button('Otwórz katalog w 3D', openCatalogScene, {id: 'wb-open-catalog-scene', disabled: !W.catalog}), button('Nowy model ręczny', newManualCatalog), button('Dodaj warstwę', addLayer, {disabled: !W.catalog || W.catalog.archived}), button('Zapisz edycje 3D do katalogu', mergeView, {id: 'wb-merge-view', disabled: !W.catalog || W.catalog.archived}), button('Historia', showHistory, {disabled: !W.catalog}), button('JSON katalogu', editCatalog, {id: 'wb-catalog-json-button', disabled: !W.catalog}), button('Importuj model JSON', importCatalog), button('Eksportuj katalog', exportCatalog, {disabled: !W.catalog}),
    button('Odśwież katalogi', async () => { await loadCatalogs(); resetCatalogScope(); renderArchitecture(); if (W.catalog) await loadNodes(); },{'data-window-control':'refresh'}),
    button(W.catalog?.archived ? 'Przywróć model z archiwum' : 'Archiwizuj model', changeCatalogArchive, {id: 'wb-catalog-archive', class: 'wb-archive-button', disabled: !W.catalog}),
    el('label', {class: 'wb-archive-toggle'}, el('input', {id: 'wb-include-archived', type: 'checkbox', checked: W.includeArchived, onchange: event => run(async () => { W.includeArchived = event.target.checked; await loadCatalogs(); resetCatalogScope(); renderArchitecture(); if (W.catalog) await loadNodes(); })}), 'Pokaż modele z archiwum'));
  const context = el('p', {class: 'wb-note'}, 'Drzewo zawierania, warstwy opisu i relacje procesu są niezależne. Katalog przechowuje pełny model; scena 3D otwiera wybrany, ograniczony wycinek.');
  const archivedNotice = W.catalog?.archived ? el('p', {id: 'wb-archived-notice', class: 'wb-archive-notice', role: 'status'}, 'ARCHIWUM · model do odczytu. Możesz przeglądać strukturę, historię i źródła, eksportować model lub przywrócić go do edycji. Archiwizacja nie usuwa plików.') : null;
  const filters = el('form', {id: 'wb-filter-form', class: 'wb-filters', onsubmit: event => { event.preventDefault(); run(async () => { W.query = $('#wb-query').value; W.kind = $('#wb-kind').value; W.layer = $('#wb-layer').value; W.offset = 0; await loadNodes(); }); }},
    field('Szukaj nazwy, ID lub ścieżki', input('wb-query', W.query, 'search')),
    field('Rodzaj', el('select', {id: 'wb-kind'}, ...opts([['', 'Wszystkie rodzaje'], ...Object.keys(W.catalog?.kinds || {}).sort().map(value => [value, `${value} (${count(W.catalog.kinds[value])})`])], W.kind))),
    field('Warstwa', el('select', {id: 'wb-layer'}, ...opts([['', 'Wszystkie warstwy'], ...(W.catalog?.layers || []).map(item => [item.id, `${item.name || item.id} (${count(item.count)})`])], W.layer))),
    el('button', {type: 'submit', class: 'primary'}, 'Szukaj'), button('Cały katalog', () => resetCatalogView(), {id: 'wb-reset-catalog'}),
    button('Korzenie drzewa', () => resetCatalogView(''), {id: 'wb-root-catalog'}));
  const summary = W.catalog ? el('div', {class: 'wb-stats'}, ...[
    ['Elementy', W.catalog.node_count], ['Relacje', W.catalog.relation_count], ['Repozytoria', W.catalog.repository_count], ['Rewizja katalogu', W.catalog.revision ?? 1]
  ].map(([label, value]) => el('span', {}, label + ': ', el('strong', {}, count(value))))) : el('p', {class: 'wb-empty'}, 'Zacznij od zakładki Repozytoria / Git albo utwórz model ręczny.');
  const coverage = el('details', {class: 'wb-coverage'}, el('summary', {}, 'Pokrycie i dostępność repozytoriów'), el('pre', {}, json({coverage: W.catalog?.coverage || {}, repositories: W.catalog?.repositories || []})));
  const emptyCatalog = W.catalog && !W.catalog.node_count ? el('div', {class: 'wb-empty', role: 'alert'},
    el('strong', {}, W.catalog.coverage?.status === 'UNKNOWN' ? 'Poprzednie indeksowanie nie odczytało źródeł.' : 'Ten katalog nie zawiera obiektów.'),
    el('p', {}, (W.catalog.coverage?.diagnostics || []).join('; ') || 'Zaindeksuj folder lokalny albo wybierz dostępny stan Git.'),
    button('Ponów indeksowanie źródła', reindexCurrentCatalog)) : null;
  $('#wb-body').replaceChildren(controls, context, ...(archivedNotice ? [archivedNotice] : []), summary, ...(emptyCatalog ? [emptyCatalog] : []), coverage, filters,
    el('div', {class: 'wb-architecture-layout'}, el('section', {class: 'wb-node-list-panel', 'aria-label': 'Elementy katalogu'},
      el('div', {id: 'wb-scope', class: 'wb-scope'}), el('div', {id: 'wb-node-list', class: 'wb-node-list'}), el('div', {id: 'wb-pagination', class: 'wb-pagination'})),
      el('section', {id: 'wb-node-detail', class: 'wb-node-detail', 'aria-label': 'Opis i relacje elementu'}, el('h2', {}, 'Wybierz element'), el('p', {class: 'wb-muted'}, 'Zobaczysz przypięte źródło, rolę semantyczną, relacje i możliwość edycji.'))));
  if (W.detail) renderNodeDetail();
}
async function loadNodes() {
  if (!W.catalog) return;
  const request = ++W.request;
  const result = await api('/api/architecture/query?' + queryString({catalog_id: W.catalog.catalog_id, q: W.query, kind: W.kind, layer: W.layer, parent_id: W.parent, offset: W.offset, limit: W.limit}));
  if (request !== W.request || W.tab !== 'architecture') return;
  const items = result.items || [];
  $('#wb-scope').replaceChildren(el('strong', {}, W.parent === null ? 'Wszystkie poziomy' : W.parent === '' ? 'Korzenie drzewa' : 'Wnętrze: ' + (W.scope?.name || W.parent)),
    ...(W.parent ? [button('↑ Rodzic', async () => { const detail = await api('/api/architecture/node?' + queryString({catalog_id: W.catalog.catalog_id, node_id: W.parent})); const ancestor = detail.ancestors?.at(-1); W.parent = ancestor?.id || ''; W.scope = ancestor || null; W.offset = 0; await loadNodes(); })] : []));
  $('#wb-node-list').replaceChildren(...items.map(node => el('div', {class: 'wb-node-row' + (W.detail?.node.id === node.id ? ' selected' : '')},
    button(node.name || node.id, () => selectNode(node.id), {class: 'wb-node-title', title: node.path || node.id, 'data-node-id': node.id}),
    el('span', {class: 'wb-node-kind'}, node.kind || 'artefakt'),
    el('small', {class: 'wb-node-path'}, node.path || node.id),
    (node.child_count || 0) > 0 ? button('Wnętrze · ' + count(node.child_count), () => enterNode(node), {class: 'wb-enter'}) : null)));
  if (!items.length) $('#wb-node-list').append(el('div', {class: 'wb-empty'},
    el('p', {}, W.catalog.node_count ? 'Brak elementów dla tych filtrów lub zakresu.' : 'Brak zaindeksowanych obiektów. Sprawdź diagnostykę źródła powyżej.'),
    W.catalog.node_count ? button('Wyczyść filtry i pokaż cały katalog', () => resetCatalogView()) : button('Ponów indeksowanie źródła', reindexCurrentCatalog)));
  $('#wb-pagination').replaceChildren(button('← Poprzednie', async () => { W.offset = Math.max(0, W.offset - W.limit); await loadNodes(); }, {disabled: W.offset === 0}),
    el('span', {}, result.total ? `${count(W.offset + 1)}–${count(W.offset + items.length)} z ${count(result.total)}` : '0 wyników'),
    button('Następne →', async () => { W.offset += W.limit; await loadNodes(); }, {disabled: !result.has_more && W.offset + items.length >= result.total}));
  message(`Katalog ${W.catalog.name}: ${count(result.total)} elementów dla bieżących filtrów.`);
}
async function enterNode(node) { W.parent = node.id; W.scope = node; W.offset = 0; W.query = ''; W.kind = ''; W.layer = ''; renderArchitecture(); await loadNodes(); }
async function selectNode(id) {
  W.detail = await api('/api/architecture/node?' + queryString({catalog_id: W.catalog.catalog_id, node_id: id}));
  renderNodeDetail();
  for (const row of $('#wb-node-list').children) row.classList.toggle('selected', row.querySelector('.wb-node-title')?.dataset.nodeId === id);
}
function renderNodeDetail() {
  const {node, ancestors = [], incoming = [], outgoing = []} = W.detail; const source = node.source || {}; const semantic = node.semantic || {};
  const breadcrumbs = el('nav', {class: 'wb-breadcrumbs', 'aria-label': 'Przodkowie elementu'}, button('Korzenie', async () => { W.parent = ''; W.scope = null; W.offset = 0; await loadNodes(); }), ...ancestors.map(item => button(item.name || item.id, () => enterNode(item))));
  const actions = el('div', {class: 'wb-inline-actions'}, button('Pokaż wnętrze', () => enterNode(node)), button('Dodaj podobiekt', () => addNode(node), {disabled: W.catalog?.archived}), button('Dodaj relację', () => addRelation(node), {disabled: W.catalog?.archived}));
  const viewForm = el('form', {class: 'wb-view-form', onsubmit: event => { event.preventDefault(); run(openView); }},
    field('Głębokość', el('input', {id: 'wb-view-depth', type: 'number', min: 0, max: 20, value: 2})),
    field('Limit brył', el('input', {id: 'wb-view-limit', type: 'number', min: 1, max: 450, value: 150})),
    el('button', {type: 'submit', class: 'primary'}, 'Otwórz wycinek w 3D'));
  const facts = el('dl', {class: 'wb-facts'}, cell('ID', node.id), cell('Rodzaj', node.kind), cell('Warstwy', (node.layer_ids || []).join(', ')), cell('Rola semantyczna', semantic.role), cell('Kwalifikacja', semantic.qualification || source.status), cell('Repozytorium', node.repository_id || source.repo_id), cell('Ścieżka w repozytorium', source.path || node.path), cell('Commit', source.commit), cell('Drzewo Git', source.tree), cell('Blob Git', source.blob), cell('Wiersze', source.line_start ? `${source.line_start}–${source.line_end || source.line_start}` : null), cell('Plik lokalny', source.local_path), cell('SHA-256 pliku', source.sha256));
  const editor = el('details', {class: 'wb-json-details'}, el('summary', {}, 'Edytuj pełny opis elementu'),
    el('p', {class: 'wb-note'}, 'Edycja dotyczy modelu. Przypięte źródło Git opisuje zaobserwowany kod; zmieniona rola pozostaje deklaracją autora.'),
    field('Element — JSON', el('textarea', {id: 'wb-node-json', class: 'wb-json', rows: 16, spellcheck: 'false', value: json(node), readonly: W.catalog?.archived})),
    button('Zapisz opis elementu', saveNode, {class: 'primary', disabled: W.catalog?.archived}));
  delete $('#wb-node-detail').dataset.lionView;
  $('#wb-node-detail').replaceChildren(breadcrumbs, el('div', {class: 'wb-detail-heading'}, el('div', {}, el('span', {class: 'wb-eyebrow'}, node.design?.kind || node.kind), el('h2', {}, node.design?.name || node.name || node.id))),
    ...((node.design?.description || semantic.description || node.description) ? [el('p', {}, node.design?.description || semantic.description || node.description)] : []), actions, viewForm, facts, safeLink(source.url),
    renderRelations('Relacje wychodzące', outgoing, W.detail.outgoing_total), renderRelations('Relacje przychodzące', incoming, W.detail.incoming_total), editor);
}
function renderRelations(title, relations, total) {
  return el('section', {class: 'wb-relations'}, el('h3', {}, `${title} (${count(total ?? relations.length)})`),
    ...relations.slice(0, 100).map(relation => {
      const source = typeof relation.source === 'object' ? relation.source.artifact_id || relation.source.id : relation.source;
      const target = typeof relation.target === 'object' ? relation.target.artifact_id || relation.target.id : relation.target;
      const other = source === W.detail.node.id ? target : source;
      return el('div', {class: 'wb-relation'}, el('strong', {}, relation.kind), button(other || 'Brak końca relacji', () => selectNode(other), {class: 'wb-link'}), el('small', {}, relation.qualification || 'DECLARED'),
        el('details', {}, el('summary', {}, 'Kontrakt relacji'), el('pre', {}, json(relation))));
    }), relations.length === 0 ? el('p', {class: 'wb-muted'}, 'Brak relacji w tym kierunku.') : null,
    total > relations.length ? el('p', {class: 'wb-muted'}, 'Pełny zbiór relacji dostępny w eksporcie katalogu.') : null);
}
async function getCatalog() { if (!W.catalog) throw new Error('Najpierw wybierz katalog.'); const result = await api('/api/architecture/catalog?' + queryString({catalog_id: W.catalog.catalog_id})); return result.catalog || result; }
async function updateCatalog(catalog) {
  requireEditableCatalog();
  const result = await api('/api/architecture/update', {catalog_id: W.catalog.catalog_id, catalog, expected_revision: W.catalog.revision ?? catalog.revision ?? 1});
  await loadCatalogs(summaryOf(result).catalog_id || W.catalog.catalog_id); return result;
}
async function saveNode() {
  const node = JSON.parse($('#wb-node-json').value); if (node.id !== W.detail.node.id) throw new Error('Identyfikator istniejącego elementu musi pozostać taki sam.');
  const catalog = await getCatalog(); const index = catalog.nodes.findIndex(item => item.id === node.id); if (index < 0) throw new Error('Element nie istnieje w tej rewizji katalogu.');
  catalog.nodes[index] = node; await updateCatalog(catalog); await selectNode(node.id); await loadNodes(); message('Zapisano opis w nowej rewizji katalogu.');
}
async function openView() {
  const result = await api('/api/architecture/view', {catalog_id: W.catalog.catalog_id, node_id: W.detail.node.id, depth: Number($('#wb-view-depth').value), max_nodes: Number($('#wb-view-limit').value)});
  if (typeof window.LionStudio?.openArchitectureView !== 'function') throw new Error('Ta wersja sceny nie udostępnia importu wycinków architektury. Odśwież całą stronę po aktualizacji.');
  const accepted = await window.LionStudio.openArchitectureView(result.project || result, {preserveReturn: W.sourceInteriorOrigin});
  if (accepted !== false) $('#architecture-workbench').close();
}
async function openCatalogScene() {
  if (!W.catalog?.node_count) throw new Error('Katalog nie zawiera obiektów. Najpierw zaindeksuj źródło.');
  const roots = await api('/api/architecture/query?' + queryString({catalog_id: W.catalog.catalog_id, parent_id: '', limit: 2}));
  // A single source root opens its contents immediately, rather than one opaque
  // repository block. Multiple independent roots retain the federation level.
  const nodeId = roots.total === 1 ? roots.items[0].id : null;
  const result = await api('/api/architecture/navigate', {catalog_id: W.catalog.catalog_id, revision: W.catalog.revision,
    node_id: nodeId, mode: 'design', limit: 120});
  const accepted = await window.LionStudio.openArchitectureView(result.project, {preserveReturn: W.sourceInteriorOrigin});
  if (accepted !== false) close();
}
async function exportCatalog() { const catalog = await getCatalog(); download((catalog.catalog_id || 'lion-architecture').replace(/[^a-z0-9_.-]/gi, '_') + '.json', catalog); message('Wyeksportowano pełny katalog architektury.'); }
async function editCatalog() {
  const catalog = await getCatalog();
  $('#wb-node-detail').replaceChildren(el('h2', {}, 'Pełna definicja katalogu'), el('p', {class: 'wb-note'}, 'Definicja obejmuje wszystkie elementy, warstwy, relacje i procesy. Zapis jest walidowany i tworzy nową rewizję.'),
    field('Katalog architektury — JSON', el('textarea', {id: 'wb-catalog-json', class: 'wb-json', rows: 26, value: json(catalog), spellcheck: 'false', readonly: W.catalog.archived})),
    el('div', {class: 'wb-inline-actions'}, button('Zapisz pełną definicję', async () => {
      const edited = JSON.parse($('#wb-catalog-json').value);
      if (edited.catalog_id !== W.catalog.catalog_id) throw new Error('Identyfikator istniejącego katalogu musi pozostać taki sam.');
      await updateCatalog(edited); W.detail = null; renderArchitecture(); await loadNodes(); message('Zapisano nową rewizję całego katalogu.');
    }, {class: 'primary', id: 'wb-save-catalog-json', disabled: W.catalog.archived}), button('Anuluj', async () => { renderArchitecture(); await loadNodes(); })));
}
async function showHistory() {
  $('#wb-node-detail').dataset.lionView='history';
  if (!W.catalog) throw new Error('Najpierw wybierz katalog.');
  const result = await api('/api/architecture/history?' + queryString({catalog_id: W.catalog.catalog_id}));
  $('#wb-node-detail').replaceChildren(el('h2', {}, 'Historia katalogu'), el('p', {class: 'wb-note'}, 'Przywrócenie zapisuje wybraną wersję jako nową rewizję. Poprzednie wpisy pozostają w historii.'),
    ...(result.history || []).slice().reverse().map(item => el('article', {class: 'wb-stage'}, el('strong', {}, `Rewizja ${item.revision}`), el('small', {}, item.created_at), el('p', {}, item.reason), el('small', {}, item.sha256),
      button('Przywróć tę wersję', async () => {
        requireEditableCatalog();
        const restored = await api('/api/architecture/restore', {catalog_id: W.catalog.catalog_id, revision: item.revision, expected_revision: W.catalog.revision});
        await loadCatalogs(summaryOf(restored).catalog_id || W.catalog.catalog_id); W.detail = null; W.process = null; W.simulation = null; renderArchitecture(); await loadNodes(); message('Przywrócono treść rewizji ' + item.revision + ' jako nową rewizję katalogu.');
      }, {disabled: W.catalog.archived || item.revision === W.catalog.revision}))));
}
async function mergeView() {
  requireEditableCatalog();
  const project = window.LionStudio?.state?.project; const view = project?.metadata?.catalog_view;
  if (!view?.catalog_id) throw new Error('Najpierw otwórz wycinek katalogu w scenie 3D i wprowadź w nim zmiany.');
  const result = await api('/api/architecture/merge-view', {catalog_id: view.catalog_id, project, expected_revision: view.revision});
  if (typeof window.LionStudio?.setArchitectureRevision === 'function') window.LionStudio.setArchitectureRevision(summaryOf(result).revision);
  await loadCatalogs(summaryOf(result).catalog_id || view.catalog_id); await selectCatalog(W.catalog.catalog_id);
  message('Zapisano edycje semantyczne i nowe elementy ze sceny 3D w katalogu. Usunięcia ze sceny nie usuwają źródeł archiwalnych.');
}
async function addLayer() {
  requireEditableCatalog();
  renderInlineEditor('Nowa warstwa opisu', {id: 'design', name: 'Projekt', dimension: 'description'}, async values => {
    const catalog = await getCatalog(); catalog.layers ||= [];
    if (catalog.layers.some(layer => layer.id === values.id)) throw new Error('Warstwa o takim ID już istnieje.');
    catalog.layers.push({id: values.id, name: values.name, dimension: values.dimension, qualification: 'DECLARED'});
    await updateCatalog(catalog); renderArchitecture(); await loadNodes(); message('Dodano niezależną warstwę. Przypisz jej ID w opisie wybranych elementów.');
  }, {id: 'Identyfikator warstwy', name: 'Nazwa', dimension: 'Wymiar opisu (np. description, abstraction, process)'});
}
function importCatalog() {
  const picker = el('input', {type: 'file', accept: '.json,application/json', hidden: true}); document.body.append(picker);
  picker.addEventListener('change', () => run(async () => { try { const file = picker.files[0]; if (!file) return; if (file.size > 64 * 1024 * 1024) throw new Error('Plik przekracza limit 64 MB.'); const catalog = JSON.parse(await file.text()); const result = await api('/api/architecture/import', {catalog}); await loadCatalogs(summaryOf(result).catalog_id); await selectCatalog(W.catalog.catalog_id); message('Zaimportowano katalog architektury.'); } finally { picker.remove(); } }));
  picker.addEventListener('cancel', () => picker.remove()); picker.click();
}
async function newManualCatalog() {
  renderInlineEditor('Nowy model ręczny', {name: 'Nowa architektura', root_name: 'Aplikacja'}, async values => {
    const id = 'manual:' + (globalThis.crypto?.randomUUID?.() || Date.now().toString(36));
    const catalog = {schema: 'lion.architecture/v1', catalog_id: id, name: values.name, repositories: [], layers: [{id: 'design', name: 'Projekt', dimension: 'description', qualification: 'DECLARED'}],
      nodes: [{id: id + ':root', name: values.root_name, kind: 'concept', parent_id: null, layer_ids: ['design'], source: {status: 'UNMAPPED'}, semantic: {role: 'application', qualification: 'DECLARED'}, metadata: {}}], relations: [], processes: [], coverage: {qualification: 'DECLARED'}, sources: []};
    const result = await api('/api/architecture/import', {catalog}); await loadCatalogs(summaryOf(result).catalog_id || id); await selectCatalog(W.catalog.catalog_id); message('Utworzono ręczny model architektury.');
  }, {name: 'Nazwa modelu', root_name: 'Nazwa obiektu głównego'});
}
function renderInlineEditor(title, defaults, save, labels = {}) {
  const host = W.tab === 'architecture' ? $('#wb-node-detail') : $('#wb-process-output');
  const form = el('form', {class: 'wb-inline-editor', onsubmit: event => { event.preventDefault(); run(async () => { const values = Object.fromEntries(new FormData(form)); await save(values); }); }}, el('h2', {}, title),
    ...Object.entries(defaults).map(([key, value]) => field(labels[key] || key, el('input', {name: key, value, required: key !== 'description'}))),
    el('div', {class: 'wb-inline-actions'}, el('button', {type: 'submit', class: 'primary'}, 'Zapisz w modelu'), button('Anuluj', async () => { if (W.tab === 'architecture' && W.detail) renderNodeDetail(); else await changeTab(W.tab); })));
  host.replaceChildren(form); form.querySelector('input')?.focus();
}
async function addNode(parent) {
  requireEditableCatalog();
  renderInlineEditor('Nowy podobiekt: ' + parent.name, {name: 'Nowy artefakt', kind: 'concept', role: '', layer_ids: (parent.layer_ids || []).join(', '), description: ''}, async values => {
    const catalog = await getCatalog(); const id = parent.id + ':' + (globalThis.crypto?.randomUUID?.() || Date.now().toString(36));
    catalog.nodes.push({id, name: values.name, kind: values.kind, parent_id: parent.id, layer_ids: values.layer_ids.split(',').map(value => value.trim()).filter(Boolean), source: {status: 'UNMAPPED'}, semantic: {role: values.role, description: values.description, qualification: 'DECLARED'}, metadata: {}});
    await updateCatalog(catalog); W.parent = parent.id; W.scope = parent; W.offset = 0; await loadNodes(); await selectNode(id); message('Dodano ręczny podobiekt.');
  }, {name: 'Nazwa', kind: 'Rodzaj (np. concept, file, function)', role: 'Rola semantyczna', layer_ids: 'Identyfikatory warstw, oddzielone przecinkami', description: 'Opis'});
  $('#wb-node-detail input[name=role]').required = false;
}
async function addRelation(node) {
  requireEditableCatalog();
  renderInlineEditor('Nowa relacja wychodząca', {source: node.id, target: '', kind: 'depends_on', description: ''}, async values => {
    const catalog = await getCatalog(); const ids = new Set(catalog.nodes.map(item => item.id)); if (!ids.has(values.source) || !ids.has(values.target)) throw new Error('Oba końce relacji muszą istnieć w katalogu. Wpisz ich pełne ID.');
    catalog.relations.push({id: 'relation:' + (globalThis.crypto?.randomUUID?.() || Date.now().toString(36)), source: values.source, target: values.target, kind: values.kind, qualification: 'DECLARED', evidence: {}, metadata: {description: values.description}});
    await updateCatalog(catalog); await selectNode(node.id); message('Zapisano deklarowaną relację.');
  }, {source: 'ID źródła', target: 'ID celu', kind: 'Rodzaj relacji', description: 'Znaczenie / kontrakt relacji'});
}

function renderRepositories() {
  $('#wb-body').replaceChildren(el('div', {class: 'wb-repo-layout'}, el('section', {class: 'wb-repo-discovery'},
    el('h2', {}, 'Federacja lokalna'), el('p', {class: 'wb-note'}, 'Wykrywanie pokazuje repozytoria i foldery projektów. Wybierz przypięty commit Git albo jawny snapshot bieżących plików lokalnych, również dla katalogów dokumentacji bez Git.'),
    el('form', {class: 'wb-repo-root', onsubmit: event => { event.preventDefault(); run(discoverRepositories); }}, field('Katalog repozytoriów', input('wb-repo-root', W.repoRoot || '')),
      el('button', {type: 'submit', class: 'primary'}, 'Wykryj repozytoria')),
    el('div', {id: 'wb-repositories', class: 'wb-repositories'})),
    el('section', {id: 'wb-repo-detail', class: 'wb-repo-detail'}, el('h2', {}, 'Wybierz repozytorium'),
      el('form', {onsubmit: event => { event.preventDefault(); run(() => inspectRepository($('#wb-repo-path').value)); }}, field('Lub podaj pełną ścieżkę', input('wb-repo-path', '')), el('button', {type: 'submit'}, 'Sprawdź repozytorium')),
      cloneForm())));
  renderRepositoryList(); if (W.inspected) renderRepositoryDetail();
}
async function discoverRepositories() {
  W.repoRoot = $('#wb-repo-root').value.trim();
  const result = await api('/api/repositories?' + queryString(W.repoRoot ? {root: W.repoRoot} : {}));
  W.repoRoot = result.root || W.repoRoot;
  $('#wb-repo-root').value = W.repoRoot;
  W.repositories = [...(result.repositories || result.repos || []), ...(result.directories || [])]; renderRepositoryList();
  message(`Wykryto ${(result.repositories || result.repos || []).length} repozytoriów i ${(result.directories || []).length} folderów lokalnych. ${result.status === 'PARTIAL' || result.truncated ? 'Osiągnięto limit odczytu — zawęź katalog.' : ''}`);
}
function renderRepositoryList() {
  $('#wb-repositories').replaceChildren(...W.repositories.map(repo => el('article', {class: 'wb-repository'},
    button(repo.name || repo.path || repo.local_path, () => inspectRepository(repo.path || repo.local_path)),
    el('small', {}, repo.path || repo.local_path || ''), el('span', {class: 'wb-node-kind'}, repo.status || repo.branch || repo.head || 'Git'))));
  if (!W.repositories.length) $('#wb-repositories').append(el('p', {class: 'wb-muted'}, 'Kliknij „Wykryj repozytoria” lub podaj ścieżkę obok.'));
}
function normalizedLocalPath(path) {
  const value = String(path || '').replaceAll('\\', '/').replace(/\/+/g, '/').replace(/\/$/, '');
  return /^[a-z]:\//i.test(value) ? value.toLocaleLowerCase() : value;
}
function matchingLocalCatalogs(path) {
  const wanted = normalizedLocalPath(path);
  return wanted ? W.catalogs.filter(catalog => catalog.node_count > 0 && catalog.repositories?.some(repo => normalizedLocalPath(repo.local_path || repo.path) === wanted)) : [];
}
function existingLocalCatalogControl(path) {
  const catalogs = matchingLocalCatalogs(path);
  if (!catalogs.length) return null;
  return el('div', {class: 'wb-existing-local-model'}, el('h3', {}, 'Istniejące modele tego folderu'),
    field('Zapisany snapshot źródła', el('select', {id: 'wb-local-source-catalog'}, ...opts(catalogs.map(catalog => [catalog.catalog_id, `${catalog.name} · ${count(catalog.node_count)} obiektów · ${catalog.coverage?.source_basis || 'źródło'}`]), catalogs[0].catalog_id))),
    button('Otwórz istniejący model folderu w 3D', async () => { await loadCatalogs($('#wb-local-source-catalog').value); resetCatalogScope(); await changeTab('architecture'); await openCatalogScene(); }, {id: 'wb-open-existing-local-source'}));
}
async function inspectRepository(path) { const result = await api('/api/repositories/inspect', {path}); W.inspected = result.repository || result.repo || result; W.inspected.path ||= path; renderRepositoryDetail(); message(W.inspected.status === 'OBSERVED' ? 'Odczytano Git. Wybierz commit albo bieżące pliki lokalne.' : 'Folder jest dostępny. Git nie został odczytany; możesz jawnie zaindeksować bieżące pliki lokalne.'); }
function renderRepositoryDetail() {
  const repo = W.inspected;
  const refs = Array.isArray(repo.refs) ? repo.refs : Array.isArray(repo.branches) ? repo.branches : [];
  const refValues = refs.map(ref => typeof ref === 'string' ? ref : ref.name || ref.ref).filter(Boolean);
  const refInput = input('wb-repo-ref', repo.branch || repo.current_branch || repo.head_ref || repo.head || 'HEAD'); refInput.setAttribute('list', 'wb-repo-refs');
  $('#wb-repo-detail').replaceChildren(el('h2', {}, repo.name || 'Repozytorium'),
    el('dl', {class: 'wb-facts'}, cell('Ścieżka lokalna', repo.path || repo.local_path), cell('Gałąź robocza', repo.branch || repo.current_branch), cell('HEAD / commit', repo.commit || repo.head), cell('Remote', repo.remote || repo.origin || repo.remotes?.map(remote => `${remote.name}: ${remote.url}`).join('; ')), cell('Stan', repo.status || ((repo.dirty || repo.worktree?.dirty) ? 'Zmiany lokalne' : 'Odczyt Git'))),
    (repo.dirty || repo.worktree?.dirty) ? el('p', {class: 'wb-note'}, 'Katalog roboczy zawiera zmiany. Git opisze zapisany commit; tryb plików lokalnych obejmie bieżące zmiany i pliki nieśledzone.') : null,
    existingLocalCatalogControl(repo.path || repo.local_path),
    repo.diagnostics?.length ? el('p', {class: 'wb-diagnostic', role: 'status'}, repo.diagnostics.join('; ')) : null,
    el('form', {class: 'wb-index-form', onsubmit: event => { event.preventDefault(); run(indexRepository); }},
      field('Źródło indeksu', el('select', {id: 'wb-source-mode'}, ...opts([['git', 'Git — wybrany commit'], ['filesystem', 'Bieżące pliki lokalne — także bez Git']], repo.default_source_mode || (repo.status === 'OBSERVED' ? 'git' : 'filesystem')))),
      field('Gałąź, tag lub commit', refInput, 'Możesz wpisać pełny SHA lub wybrać znany ref.'),
      field('Limit plików indeksu', el('input', {id: 'wb-repo-file-limit', type: 'number', min: 1, max: 20000, step: 1, value: W.indexFileLimit || 10000}), 'Domyślnie 10 000; do 20 000. Skan lokalny najpierw odwiedza korzeń i równoległe poziomy folderów.'),
      el('datalist', {id: 'wb-repo-refs'}, ...refValues.map(ref => el('option', {value: ref}))),
      el('label', {class: 'wb-checkbox'}, el('input', {id: 'wb-repo-symbols', type: 'checkbox', checked: true}), 'Indeksuj klasy i funkcje Python oraz sekcje dokumentów'),
      el('button', {type: 'submit', class: 'primary'}, 'Indeksuj wybrane źródło')),
    el('details', {class: 'wb-json-details'}, el('summary', {}, 'Pełna obserwacja repozytorium'), el('pre', {}, json(repo))), cloneForm());
}
async function indexRepository() {
  const path = W.inspected.path || W.inspected.local_path; const sourceMode = $('#wb-source-mode').value;
  const ref = $('#wb-repo-ref').value.trim() || 'HEAD';
  const maxFiles = Number($('#wb-repo-file-limit').value);
  if (!path) throw new Error('Podaj pełną ścieżkę folderu źródłowego.');
  if (!Number.isInteger(maxFiles) || maxFiles < 1 || maxFiles > 20000) throw new Error('Limit indeksu musi być liczbą całkowitą 1–20 000.');
  W.indexFileLimit = maxFiles;
  message('Indeksowanie źródła: duży katalog może wymagać dłuższej chwili.');
  const result = await api('/api/repositories/index', {path, ref, source_mode: sourceMode, max_files: maxFiles, include_symbols: $('#wb-repo-symbols').checked});
  const summary = summaryOf(result); await loadCatalogs(summary.catalog_id); resetCatalogScope(); W.process = null; W.simulation = null;
  await changeTab('architecture');
  if (!W.catalog?.node_count) throw new Error('Indeksowanie nie zwróciło obiektów. Sprawdź diagnostykę źródła i wybrany tryb.');
  message(`Zaindeksowano ${count(W.catalog.node_count)} obiektów i ${count(W.catalog.relation_count)} relacji. Pokrycie: ${W.catalog.coverage?.status || 'UNKNOWN'}. ${W.catalog.coverage?.status === 'PARTIAL' ? 'Odczyt częściowy: szczegóły limitów i pominięć są w „Pokrycie i dostępność repozytoriów”. ' : ''}${sourceMode === 'filesystem' ? 'Snapshot bieżących plików lokalnych z SHA-256; bez przypisania commita Git.' : 'Źródła przypięte do wybranego commita Git.'} Użyj „Otwórz katalog w 3D”, aby zobaczyć wnętrze.`);
}
function cloneForm() {
  return el('details', {class: 'wb-clone'}, el('summary', {}, 'Brakuje repozytorium? Pobierz je lokalnie'),
    el('p', {class: 'wb-note'}, 'Pobranie nastąpi dopiero po użyciu przycisku. Wskaż nowy, pusty katalog docelowy w PycharmProjects.'),
    el('form', {onsubmit: event => { event.preventDefault(); run(cloneRepository); }},
      field('Adres repozytorium', input('wb-clone-url', '', 'url')),
      field('Nowy katalog docelowy', input('wb-clone-destination', W.repoRoot ? W.repoRoot + (W.repoRoot.includes('\\') ? '\\' : '/') : '')),
      field('Gałąź (opcjonalnie)', input('wb-clone-branch', '')),
      el('button', {type: 'submit'}, 'Pobierz repozytorium do wskazanego katalogu')));
}
async function cloneRepository() {
  const url = $('#wb-clone-url').value.trim(), destination = $('#wb-clone-destination').value.trim(), branch = $('#wb-clone-branch').value.trim();
  if (!url || !destination) throw new Error('Podaj adres oraz nowy katalog docelowy.');
  const result = await api('/api/repositories/clone', {url, destination, ...(branch ? {branch} : {})});
  if (result.clone_status !== 'COMPLETE' && result.status === 'UNKNOWN') throw new Error((result.diagnostics || []).map(item => typeof item === 'string' ? item : item.message || json(item)).join('; ') || 'Nie udało się pobrać repozytorium.');
  W.inspected = result.repository || result.repo || result; W.inspected.path ||= destination; renderRepositoryDetail(); message('Pobrano repozytorium. Wybierz ref i zaindeksuj jego strukturę.');
}

function renderProcesses() {
  $('#wb-body').replaceChildren(el('div', {class: 'wb-process-top'}, field('Katalog architektury', catalogPicker('wb-process-catalog')),
    field('Zapisany proces', el('select', {id: 'wb-saved-processes', onchange: event => run(() => loadProcess(event.target.value))}, ...opts([['', 'Pierwszy zapisany / domyślny'], ...W.savedProcesses.map(process => [process.id, process.name || process.id])], W.process?.id))),
    button('Wczytaj zapisany proces', () => loadProcess($('#wb-saved-processes').value)), button('Nowy proces bazowy', () => loadProcess(null, true))),
    el('p', {class: 'wb-note'}, 'Symulacja tworzy deterministyczny ślad generacji: wejścia, bramki, kolejność, czas, decyzje i deskryptory wyników. Wynik ma status SIMULATION_ONLY; opisane działania nie uruchamiają kodu repozytorium.'),
    el('div', {class: 'wb-process-layout'}, el('section', {class: 'wb-process-editor'}, el('h2', {}, 'Definicja procesu'),
      field('Proces — JSON', el('textarea', {id: 'wb-process-json', class: 'wb-json', rows: 18, spellcheck: 'false', value: W.process ? json(W.process) : ''})),
      el('div', {class: 'wb-inline-actions'}, button('Sprawdź i pokaż etapy', inspectProcess), button('Dodaj etap', addStage), button('Zapisz proces w katalogu', saveProcess, {disabled: W.catalog?.archived}), button('Eksportuj definicję', () => download('lion-evolution-process.json', readProcess()))),
      el('div', {id: 'wb-process-stages'}),
      el('form', {class: 'wb-simulation-form', onsubmit: event => { event.preventDefault(); run(simulateProcess); }},
        field('Liczba generacji', el('input', {id: 'wb-generations', type: 'number', value: 3, min: 1, max: 50})),
        field('Nadpisania założeń — JSON', el('textarea', {id: 'wb-assumptions', class: 'wb-json', rows: 4, value: '{}', spellcheck: 'false'}), 'Np. {"verification_passes": false}. Wartości nie zmieniają zapisanej definicji.'),
        el('button', {type: 'submit', class: 'primary'}, 'Symuluj pełny proces generacji'))),
      el('section', {id: 'wb-process-output', class: 'wb-process-output', 'aria-label': 'Ślad symulacji generacji'}, el('h2', {}, 'Przebieg generacji'), el('p', {class: 'wb-muted'}, 'Wczytaj proces, obejrzyj etapy i uruchom symulację.'))));
  if (W.process) renderStages(W.process); if (W.simulation) renderSimulation();
}
async function loadProcess(processId, fresh = false) {
  const result = await api('/api/evolution/default?' + queryString({catalog_id: W.catalog?.catalog_id, process_id: processId || undefined, fresh: fresh ? 'true' : undefined}));
  W.process = result.process || result; W.savedProcesses = result.saved_processes || []; W.simulation = null;
  if (fresh) {
    W.process.id += ':manual:' + (globalThis.crypto?.randomUUID?.() || Date.now().toString(36));
    W.process.name = (W.process.name || 'Proces generacji') + ' — wariant';
  }
  const select = $('#wb-saved-processes');
  select.replaceChildren(...opts([['', 'Pierwszy zapisany / domyślny'], ...W.savedProcesses.map(process => [process.id, process.name || process.id])], W.process.id));
  $('#wb-process-json').value = json(W.process); renderStages(W.process); message('Wczytano definicję procesu. Możesz zmieniać etapy, zależności i założenia.');
}
function readProcess() { const process = JSON.parse($('#wb-process-json').value); if (!process || !Array.isArray(process.stages)) throw new Error('Definicja procesu musi zawierać tablicę stages.'); return process; }
function inspectProcess() { W.process = readProcess(); renderStages(W.process); message('Odczytano etapy definicji. Pełna walidacja nastąpi podczas symulacji.'); }
function renderStages(process) {
  $('#wb-process-stages').replaceChildren(el('h3', {}, 'Etapy i zależności'), ...process.stages.map((stage, index) => el('article', {class: 'wb-stage'},
    el('strong', {}, `${index + 1}. ${stage.name || stage.id}`), el('small', {}, `${stage.kind || 'stage'} · ${stage.id}`),
    el('p', {}, 'Po: ' + ((stage.depends_on || []).join(', ') || 'początek generacji')),
    el('small', {}, `Wejścia: ${(stage.inputs || []).map(item => item.name || item).join(', ') || '—'} · Wyjścia: ${(stage.outputs || []).map(item => item.name || item).join(', ') || '—'}`))));
}
function addStage() {
  const process = readProcess(); if (process.stages.length >= 200) throw new Error('Proces może zawierać najwyżej 200 etapów.');
  let serial = process.stages.length + 1; while (process.stages.some(stage => stage.id === 'stage_' + serial)) serial += 1;
  const id = 'stage_' + serial;
  process.stages.push({id, name: 'Nowy etap', kind: 'transform', depends_on: process.stages.length ? [process.stages.at(-1).id] : [], inputs: [], outputs: [], duration: 1, gate: {op: 'literal', value: true}, architecture_refs: []});
  W.process = process; $('#wb-process-json').value = json(process); renderStages(process); message('Dodano deklarację etapu. Uzupełnij jej kind, wejścia i wyjścia w definicji JSON.');
}
async function saveProcess() {
  const process = readProcess(); if (!process.id) throw new Error('Proces wymaga stabilnego pola id.');
  const catalog = await getCatalog(); catalog.processes ||= []; const index = catalog.processes.findIndex(item => item.id === process.id);
  if (index < 0) catalog.processes.push(process); else catalog.processes[index] = process;
  await updateCatalog(catalog); await loadProcess(process.id); message('Zapisano proces w nowej rewizji katalogu.');
}
async function simulateProcess() {
  W.process = readProcess(); const generations = Number($('#wb-generations').value); const assumptions = JSON.parse($('#wb-assumptions').value);
  if (!Number.isInteger(generations) || generations < 1 || generations > 50) throw new Error('Liczba generacji musi być liczbą całkowitą od 1 do 50.');
  if (!assumptions || Array.isArray(assumptions) || typeof assumptions !== 'object') throw new Error('Nadpisania założeń muszą być obiektem JSON.');
  W.simulation = await api('/api/evolution/simulate', {process: W.process, generations, assumptions}); renderStages(W.process); renderSimulation(); message('Zakończono symulację: ' + W.simulation.status + ' · SIMULATION_ONLY.');
}
function renderSimulation() {
  const result = W.simulation; const events = result.events || [];
  const generations = (result.generations || []).map(generation => {
    const traces = events.filter(event => event.generation === generation.generation).map(event => el('details', {class: 'wb-trace-event'},
      el('summary', {}, el('span', {class: 'wb-trace-status'}, event.status), ' ', event.name || event.stage_id, ` · ${event.start ?? '?'} → ${event.finish ?? '?'} s`),
      el('p', {}, 'Powody: ' + ((event.reasons || []).join('; ') || 'brak blokad')),
      el('pre', {}, json({inputs: event.inputs, outputs: event.outputs, gate: event.gate, predecessors: event.predecessors, decision: event.decision}))));
    return el('section', {class: 'wb-generation'}, el('h3', {}, `Generacja ${generation.generation} · ${generation.status}`),
      el('p', {class: 'wb-muted'}, `${generation.start ?? '?'} → ${generation.finish ?? '?'} s · Mutacja: ${generation.selected_mutation || 'brak / UNKNOWN'}`), ...traces);
  });
  $('#wb-process-output').replaceChildren(el('div', {class: 'wb-result-heading'}, el('h2', {}, 'Przebieg generacji'), el('span', {class: 'wb-simulation-badge'}, 'SIMULATION_ONLY')),
    el('p', {class: 'wb-stats'}, `Status: ${result.status} · Generacje: ${count(result.generations?.length)} · Zdarzenia: ${count(events.length)} · Deskryptory wyników: ${count(result.artifacts?.length)}`),
    button('Eksportuj pełny ślad', () => download('lion-evolution-simulation.json', result)),
    ...(result.diagnostics || []).map(item => el('p', {class: 'wb-diagnostic'}, typeof item === 'string' ? item : json(item))),
    ...generations,
    el('details', {class: 'wb-json-details'}, el('summary', {}, 'Pełny wynik JSON'), el('pre', {}, json(result))));
}
mount();
// Read-only diagnostics for acceptance checks; edits use the visible forms/API.
window.LionArchitectureWorkbench = Object.freeze({
  get state() { return JSON.parse(json({tab: W.tab, catalog_id: W.catalog?.catalog_id, selected_node_id: W.detail?.node.id,
    parent_id: W.parent, query: W.query, kind: W.kind, layer: W.layer, offset: W.offset, busy: W.busy, simulation_status: W.simulation?.status})); },
  async openAt({catalog_id, node_id} = {}) {
    W.sourceInteriorOrigin = false;
    const dialog = $('#architecture-workbench'); if (!dialog.open) dialog.showModal();
    return run(async () => { await loadCatalogs(catalog_id); resetCatalogScope(); W.tab = 'architecture'; await changeTab('architecture');
      if (node_id && W.catalog) { await selectNode(node_id); W.parent = W.detail.node.parent_id ?? ''; W.scope = W.detail.ancestors?.at(-1) || null; await loadNodes(); }
    });
  },
  async indexLocalPath(path, {preserveReturn = true} = {}) {
    const dialog = $('#architecture-workbench'); if (!dialog.open) dialog.showModal();
    W.sourceInteriorOrigin = preserveReturn;
    return run(async () => { await loadCatalogs(); W.inspected = null; await changeTab('repositories');
      $('#wb-repo-path').value = path || '';
      if (path) { await inspectRepository(path); $('#wb-source-mode').value = 'filesystem';
        message(matchingLocalCatalogs(path).length ? 'Możesz otworzyć istniejący model tego folderu lub utworzyć nowy indeks. Powrót zachowa szkic federacji.' : 'Sprawdź katalog i jawnie zaindeksuj bieżące pliki lokalne. Powrót do federacji zachowa jej szkic.');
      } else message('Podaj pełną ścieżkę lokalnego folderu i użyj „Sprawdź repozytorium”.');
    });
  }
});
