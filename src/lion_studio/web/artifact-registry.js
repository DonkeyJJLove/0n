/* Shared, revisioned artifacts. All HTTP uses the Studio session/CSRF client.
 * Scene merges rebase through the app hook; projections explicitly preserve return. */
const $ = selector => document.querySelector(selector);
const copy = value => structuredClone(value);
const pretty = value => JSON.stringify(value, null, 2);
const state = {
  tab: 'registry', detailTab: 'artifact', busy: false, summary: null, query: '', kind: '',
  stability: '', modality: '', scope: '', includeDeleted: false, offset: 0, limit: 30, result: null, selected: null,
  detail: null, historical: false, history: null, historyOffset: 0, versions: null, relations: null, analyses: null, analysisOffset: 0, editor: null, workspace: null,
  preview: null, spawn: null, spawnBinding: '0n-studio-next', lastMerge: null, lastAnalysis: null, selfForm: {source_mode: 'filesystem', ref: 'HEAD', max_files: 2000, max_artifacts: 300},
};
let searchTimer = null;
const scopes = [['AS_IS', 'Stan odczytany / bieżący'], ['CANDIDATE', 'Kandydat'], ['TARGET', 'Stan docelowy']];
const stabilities = [['UNKNOWN', 'Nieustalona'], ['DRAFT', 'Szkic'], ['STABLE', 'Stabilny'], ['DEPRECATED', 'Wycofywany']];
const modalities = [['UNKNOWN', 'Nieznane'], ['DECLARED', 'Deklaracja'], ['OBSERVED', 'Obserwacja'], ['HYPOTHESIS', 'Hipoteza'], ['SUPPORTED', 'Poparte dowodem'], ['FALSIFIED', 'Sfalsyfikowane']];
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else {
      // Native interfaces expose read-only properties such as input.list.
      // A property merely existing does not make it assignable. Prefer the
      // setter/writable property where present and otherwise use an attribute.
      let owner = node, descriptor;
      while (owner && !descriptor) { descriptor = Object.getOwnPropertyDescriptor(owner, key); owner = Object.getPrototypeOf(owner); }
      if (descriptor && (descriptor.set || descriptor.writable) && !key.startsWith('aria-') && key !== 'role') node[key] = value;
      else node.setAttribute(key, value === true ? '' : String(value));
    }
  }
  for (const child of children.flat(Infinity)) if (child !== undefined && child !== null && child !== false) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
}
const button = (label, fn, attrs = {}) => el('button', {type: 'button', onclick: () => run(fn), ...attrs}, label);
const note = text => el('p', {class: 'ar-note'}, text);
const actions = (...children) => el('div', {class: 'ar-actions'}, children);
const field = (label, control, hint) => el('label', {class: 'ar-field'}, el('span', {}, label), control, hint ? el('small', {}, hint) : null);
const json = (label, value, open = false) => el('details', {class: 'ar-details', open}, el('summary', {}, label), el('pre', {class: 'ar-json'}, pretty(value)));
const empty = (title, message) => el('div', {class: 'ar-empty'}, el('h2', {}, title), el('p', {}, message));
const badge = value => el('span', {class: 'ar-badge', 'data-value': value}, value || 'UNKNOWN');
const identity = artifact => artifact?.id || artifact?.identity_ref || '';
const list = value => Array.isArray(value) ? value : value?.items || [];
const qs = values => new URLSearchParams(Object.entries(values).filter(([, value]) => value !== undefined && value !== null && value !== '')).toString();
function textInput(id, value = '', options = {}) { return el('input', {id, value, ...options}); }
function select(id, choices, value = '', options = {}) {
  return el('select', {id, ...options}, ...choices.map(([key, label]) => el('option', {value: key, selected: String(key) === String(value)}, label)));
}
function status(message, error = false) { $('#ar-status').textContent = message; $('#ar-status').classList.toggle('ar-error', error); }
function dirty() { return Boolean(state.editor?.dirty); }
function updateDirty() { $('#ar-dirty').hidden = !dirty(); }
function registryScene() {
  const project = window.LionStudio?.state?.project;
  return project?.metadata?.artifact_registry && !project.metadata.catalog_view ? project : null;
}
function updateMergeButton() {
  const control = $('#ar-merge-view'); if (!control) return;
  const project = registryScene(); control.hidden = !project; control.disabled = !project || state.busy;
}
function canLeaveEditor() { return !dirty() || window.confirm('Masz niezapisany szkic deklaracji. Odrzucić go i przejść dalej?'); }
async function api(operation, body, query) {
  if (typeof window.LionStudio?.apiWorkbench !== 'function') throw new Error('Studio jeszcze się uruchamia. Poczekaj na wczytanie projektu.');
  return window.LionStudio.apiWorkbench('/api/registry/' + operation + (query ? '?' + qs(query) : ''), body);
}
async function run(fn) {
  if (state.busy) return;
  state.busy = true; updateMergeButton(); $('#ar-body').setAttribute('aria-busy', 'true'); $('#ar-body').inert = true;
  $('#ar-progress').hidden = false; $('#ar-error').replaceChildren();
  try { return await fn(); }
  catch (error) {
    status(error.message || String(error), true);
    if (error.issues || error.diagnostics) $('#ar-error').replaceChildren(json('Szczegóły błędu', error.issues || error.diagnostics));
  } finally {
    state.busy = false; $('#ar-body').removeAttribute('aria-busy'); $('#ar-body').inert = false; $('#ar-progress').hidden = true; updateDirty(); updateMergeButton();
  }
}
function facts(rows) {
  return el('dl', {class: 'ar-facts'}, ...rows.map(([label, value]) => el('div', {}, el('dt', {}, label), el('dd', {}, value === null || value === undefined || value === '' ? 'UNKNOWN / brak deklaracji' : typeof value === 'object' ? pretty(value) : String(value)))));
}
function download(name, value) {
  const url = URL.createObjectURL(new Blob([pretty(value)], {type: 'application/json;charset=utf-8'}));
  const link = el('a', {href: url, download: name}); document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function render() {
  for (const node of $('#ar-tabs').children) {
    const active = node.dataset.arTab === state.tab; node.setAttribute('aria-selected', String(active)); node.tabIndex = active ? 0 : -1;
  }
  $('#ar-body').setAttribute('aria-labelledby', 'ar-tab-' + state.tab);
  const total = state.summary?.total ?? state.summary?.artifact_count ?? state.result?.total;
  $('#ar-summary').textContent = total === undefined ? 'Wspólna baza · pełne rewizje' : `${Number(total).toLocaleString('pl-PL')} artefaktów w bazie`;
  renderSearch();
  if (state.tab === 'workspace') renderWorkspace(); else renderRegistry();
  updateDirty(); updateMergeButton();
}
function kindChoices() {
  const raw = state.summary?.kinds || state.summary?.facets?.kinds || [];
  return Array.isArray(raw) ? raw.map(item => typeof item === 'string' ? item : item.value || item.kind || item.id).filter(Boolean) : Object.keys(raw);
}
function queueSearch() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    if (!$('#artifact-registry').open) return;
    if (state.busy) { queueSearch(); return; }
    run(searchNow);
  }, 350);
}
async function searchNow() {
  clearTimeout(searchTimer);
  readFilters(); state.offset = 0;
  if (state.tab !== 'registry') { state.tab = 'registry'; render(); }
  await loadQuery();
}
function renderSearch() {
  const filters = el('form', {id: 'ar-filter-form', onsubmit: event => { event.preventDefault(); run(searchNow); }},
    el('div', {class: 'ar-search-line'}, field('Znajdź artefakt po nazwie, ID lub ścieżce źródła', textInput('ar-query', state.query, {type: 'search', placeholder: 'Np. broker, src/core.py, 0n:metaform…', autocomplete: 'off', oninput: event => { state.query = event.target.value; queueSearch(); }})),
      el('button', {type: 'submit', class: 'primary', id: 'ar-search'}, 'Szukaj'), button('Wyczyść', async () => { clearTimeout(searchTimer); Object.assign(state, {query: '', kind: '', stability: '', modality: '', scope: '', includeDeleted: false, offset: 0}); state.tab = 'registry'; render(); await loadQuery(); }, {id: 'ar-clear'}), button('Nowy artefakt', () => { if (state.tab !== 'registry') { state.tab = 'registry'; render(); } beginEditor(); }, {id: 'ar-new'})),
    el('details', {class: 'ar-search-filters'}, el('summary', {}, 'Filtry: rodzaj, zakres i kwalifikacja'), el('div', {class: 'ar-search-filter-grid'}, field('Rodzaj', textInput('ar-kind', state.kind, {list: 'ar-kinds', placeholder: 'Wszystkie rodzaje', onchange: queueSearch})),
    el('datalist', {id: 'ar-kinds'}, ...kindChoices().map(value => el('option', {value}))),
    field('Stabilność', select('ar-stability', [['', 'Wszystkie'], ...stabilities], state.stability, {onchange: queueSearch})), field('Modalność', select('ar-modality', [['', 'Wszystkie'], ...modalities], state.modality, {onchange: queueSearch})),
    field('Zakres modelu', select('ar-scope', [['', 'Wszystkie zakresy'], ...scopes], state.scope, {onchange: queueSearch})),
    el('label', {class: 'ar-checkbox'}, el('input', {id: 'ar-include-deleted', type: 'checkbox', checked: state.includeDeleted, onchange: queueSearch}), 'Pokaż także wycofane'))));
  // Search is a stable global region, outside the selected record and its tabs.
  $('#ar-search-region').replaceChildren(filters, el('div', {class: 'ar-search-summary'}, el('span', {id: 'ar-result-count', role: 'status', 'aria-live': 'polite'}), el('span', {}, 'Tożsamości i historia → relacje → analiza → ograniczony widok 3D. Zmiana rekordu nie zmienia pliku źródłowego.')));
  updateResultCount();
}
function updateResultCount() {
  const host = $('#ar-result-count'); if (!host) return;
  const total = state.result?.total;
  host.textContent = total === undefined ? 'Wczytywanie indeksu…' : `${Number(total).toLocaleString('pl-PL')} wyników${state.query ? ` dla „${state.query}”` : ' · cały aktywny rejestr'}`;
}
function renderRegistry() {
  const browser = el('aside', {class: 'ar-browser', 'aria-label': 'Wyniki bazy artefaktów'}, el('div', {id: 'ar-pagination', class: 'ar-page'}), el('div', {id: 'ar-results', class: 'ar-results', 'aria-label': 'Wyniki wyszukiwania'}));
  $('#ar-body').replaceChildren(el('div', {class: 'ar-layout'}, browser, el('section', {id: 'ar-detail', class: 'ar-detail', 'aria-label': 'Szczegóły artefaktu'})));
  renderResults(); renderDetail();
}
function readFilters() { for (const key of ['query', 'kind', 'stability', 'modality', 'scope']) state[key] = $('#ar-' + key).value.trim(); state.includeDeleted = $('#ar-include-deleted').checked; }
async function loadQuery() {
  state.result = null; renderResults(); updateResultCount();
  try { state.result = await api('query', undefined, {q: state.query, kind: state.kind, stability: state.stability, modality: state.modality, scope: state.scope, include_deleted: state.includeDeleted ? true : undefined, offset: state.offset, limit: state.limit}); }
  catch (error) { renderResults(true); throw error; }
  renderResults(); updateResultCount(); status(`Znaleziono ${state.result.total ?? list(state.result).length} artefaktów dla bieżących filtrów.`);
}
function renderResults(failed = false) {
  const host = $('#ar-results'); if (!host) return;
  const result = state.result;
  if (!result) {
    host.replaceChildren(empty(failed ? 'Nie udało się odczytać bazy' : 'Wczytywanie artefaktów…', failed ? 'Sprawdź komunikat błędu i ponów wyszukiwanie. Starsze wyniki nie są przedstawiane jako aktualne.' : 'Pobieramy stronę wyników ze wspólnej bazy.'));
    $('#ar-pagination').replaceChildren(); return;
  }
  const items = list(result);
  // Build with text nodes; names and source content never become markup.
  host.replaceChildren(...items.map(artifact => {
    const node = button('', () => selectArtifact(identity(artifact)), {'data-ar-artifact': identity(artifact), class: 'ar-item', 'aria-current': String(identity(artifact) === state.selected)});
    node.append(el('strong', {}, artifact.name || identity(artifact)), el('small', {}, identity(artifact)));
    if (artifact.description) node.append(el('span', {class: 'ar-item-description', title: artifact.description}, String(artifact.description).slice(0, 180)));
    node.append(el('span', {class: 'ar-badges'}, badge(artifact.scope), badge(artifact.modality), badge(artifact.stability)), el('small', {}, `${artifact.kind || 'artifact'} · r${artifact.revision ?? '—'}`)); return node;
  }));
  if (!items.length) host.append(empty('Brak artefaktów dla tych filtrów', 'Wyczyść filtry lub utwórz deklarowany artefakt. Zapisane projekty i katalogi można włączyć do bazy przyciskiem „Odśwież zapisy Studio”.'));
  const total = result.total ?? items.length;
  $('#ar-pagination').replaceChildren(button('← Poprzednie', async () => { state.offset = Math.max(0, state.offset - state.limit); await loadQuery(); }, {id: 'ar-previous', disabled: state.offset === 0}), el('span', {id: 'ar-page-label'}, total ? `${state.offset + 1}–${state.offset + items.length} z ${total}` : '0 wyników'), button('Następne →', async () => { state.offset += state.limit; await loadQuery(); }, {id: 'ar-next', disabled: !result.has_more && state.offset + items.length >= total}));
}
async function selectArtifact(id, revision) {
  if (!canLeaveEditor()) return false;
  state.editor = null; state.selected = id; state.detail = null; state.historical = revision !== undefined; state.relations = null; state.analyses = null; state.history = null; state.versions = null; state.historyOffset = 0; state.analysisOffset = 0; state.lastAnalysis = null; state.detailTab = 'artifact';
  renderDetail(); renderResults();
  try {
    const response = await api('get', undefined, {id, revision}); state.detail = response.artifact;
    if (!state.detail) throw new Error('Baza nie zwróciła wybranego artefaktu.');
  } catch (error) { $('#ar-detail')?.replaceChildren(empty('Artefakt jest niedostępny', 'Ponów odczyt lub wybierz inny rekord. Sprawdź diagnostykę poniżej.')); throw error; }
  renderDetail(); status(revision ? `Otworzono historyczną rewizję r${revision}.` : 'Otworzono bieżącą rewizję artefaktu.');
}
function renderDetail() {
  const host = $('#ar-detail'); if (!host) return;
  if (state.editor && state.detailTab === 'edit') return renderEditor();
  const artifact = state.detail;
  if (!artifact) { host.replaceChildren(empty(state.selected ? 'Wczytywanie szczegółów…' : 'Wybierz artefakt', 'Baza przechowuje tożsamości, rewizje, źródła oraz wyniki analiz niezależnie od otwartej sceny.')); return; }
  const tabs = [['artifact', 'Artefakt'], ['relations', 'Relacje'], ['analyses', 'Analizy'], ['history', 'Historia'], ['versions', 'Wersje i Git']];
  host.replaceChildren(el('div', {class: 'ar-detail-heading'}, el('div', {}, el('span', {class: 'ar-eyebrow'}, `${artifact.kind} · REWIZJA ${artifact.revision}`), el('h2', {}, artifact.name || artifact.id), el('p', {class: 'ar-identity'}, artifact.id), el('div', {class: 'ar-badges'}, badge(artifact.scope), badge(artifact.modality), badge(artifact.stability), artifact.status !== 'ACTIVE' ? badge(artifact.status) : null))),
    el('nav', {class: 'ar-detail-tabs', role: 'tablist', 'aria-label': 'Dane wybranego artefaktu'}, ...tabs.map(([key, label]) => button(label, () => changeDetailTab(key), {id: 'ar-detail-tab-' + key, role: 'tab', 'aria-selected': String(state.detailTab === key), 'aria-controls': 'ar-detail-content', tabindex: state.detailTab === key ? 0 : -1}))),
    el('div', {id: 'ar-detail-content', role: 'tabpanel', 'aria-labelledby': 'ar-detail-tab-' + state.detailTab}));
  ({artifact: renderArtifact, relations: renderRelations, analyses: renderAnalyses, history: renderHistory, versions: renderVersions})[state.detailTab]?.();
}
async function changeDetailTab(tab) {
  state.detailTab = tab; renderDetail();
  if (tab === 'relations' && !state.relations) state.relations = await api('neighbors', undefined, {id: state.selected, depth: 1, limit: 100});
  if (tab === 'analyses' && !state.analyses) state.analyses = await api('analyses', undefined, {id: state.selected, offset: state.analysisOffset, limit: 100});
  if (tab === 'history' && !state.history) state.history = await api('history', undefined, {id: state.selected, offset: state.historyOffset, limit: 100});
  if (tab === 'versions' && !state.versions) state.versions = await api('versions', undefined, {id: state.selected, limit: 100});
  renderDetail();
}
function renderArtifact() {
  const artifact = state.detail, content = $('#ar-detail-content');
  if (state.historical) content.append(note('Oglądasz historyczną rewizję. Aby edytować, otwórz bieżącą wersję albo utwórz osobnego kandydata.'));
  content.append(note(artifact.description || 'Brak opisu odpowiedzialności.'),
    facts([['Stała tożsamość', artifact.identity_ref], ['Rodzaj', artifact.kind], ['Rewizja', artifact.revision], ['Stan rekordu', artifact.status], ['Zakres', artifact.scope], ['Modalność', artifact.modality], ['Stabilność', artifact.stability]]),
    actions(button('Bieżąca rewizja', () => selectArtifact(artifact.id), {id: 'ar-current'}), button('Edytuj deklarację', () => beginEditor(artifact), {id: 'ar-edit', disabled: state.historical}), button('Utwórz kandydata', () => beginEditor(artifact, true), {id: 'ar-candidate'}), button('Eksportuj rekord', () => download('lion-registry-artifact.json', artifact), {id: 'ar-export'})),
    el('div', {class: 'ar-record-lifecycle'}, button(artifact.status === 'TOMBSTONE' ? 'Przywróć rekord do rejestru' : 'Wycofaj artefakt z rejestru', changeArtifactStatus, {id: 'ar-tombstone', class: artifact.status === 'TOMBSTONE' ? '' : 'ar-danger', disabled: state.historical}), note('Wycofanie zachowuje tożsamość i wszystkie rewizje. Usunięcie ze sceny, archiwizacja projektu oraz operacja na plikach źródłowych mają osobne zakresy.')));
  const researchURL = artifact.payload?.research_view_url;
  if (typeof researchURL === 'string' && /^http:\/\/127\.0\.0\.1:18786\/\?trial=[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(researchURL)) {
    content.append(actions(el('a', {id: 'ar-research-view', href: researchURL, target: '_blank', rel: 'noopener noreferrer'}, 'Otwórz dziennik próby META-SBOM')));
  }
  if (artifact.parent_id) content.append(actions(button('↑ Organizacja nadrzędna', () => selectArtifact(artifact.parent_id), {id: 'ar-parent'})), note(artifact.parent_id));
  if (artifact.supersedes?.length) content.append(el('h3', {}, 'Poprzedniki / wersje zastępowane'), actions(...artifact.supersedes.map(value => button(typeof value === 'string' ? value : value.id, () => selectArtifact(typeof value === 'string' ? value : value.id)))));
  content.append(el('div', {class: 'ar-card'}, el('h3', {}, 'Otwórz ograniczony model 3D'), el('div', {class: 'ar-fields'}, field('Głębokość', textInput('ar-project-depth', 1, {type: 'number', min: 0, max: 4})), field('Limit artefaktów', textInput('ar-project-limit', 100, {type: 'number', min: 1, max: 450}))), button('Otwórz projekcję w 3D z powrotem', openProjection, {id: 'ar-project', class: 'primary', disabled: state.historical}), note(state.historical ? 'Projekcja obejmuje bieżące rekordy. Najpierw otwórz bieżącą rewizję artefaktu.' : 'Projekcja otworzy osobny widok. Poprzedni model, szkic i historia cofania pozostaną dostępne przez powrót.')),
    json('Źródła i współrzędne Git', artifact.sources || [], true), json('Kwalifikacje i podstawa twierdzeń', artifact.qualifications || []), json('Powiązane projekcje', artifact.projections || []), json('Dane i metadane artefaktu', {payload: artifact.payload, metadata: artifact.metadata}));
}
async function changeArtifactStatus() {
  if (state.historical || !state.detail) throw new Error('Otwórz bieżącą rewizję artefaktu.');
  if (!canLeaveEditor()) return;
  const artifact = state.detail, restoring = artifact.status === 'TOMBSTONE';
  if (!window.confirm(restoring ? `Przywrócić rekord „${artifact.name}” do aktywnego rejestru?` : `Wycofać „${artifact.name}” z aktywnego rejestru? Historia pozostanie zachowana. Operacja nie usuwa plików źródłowych.`)) return;
  const response = await api('put', {artifact: {id: artifact.id, status: restoring ? 'ACTIVE' : 'TOMBSTONE'}, expected_revision: artifact.revision});
  if (!response.artifact) throw new Error('Zapis nie zwrócił rewizji. Odczytaj bieżący rekord przed kolejną operacją.');
  state.detail = response.artifact; state.editor = null; state.historical = false;
  state.history = null; state.versions = null; state.analyses = null; state.relations = null;
  state.summary = await api('summary'); render(); await loadQuery();
  status(restoring ? 'Przywrócono rekord. Historia pozostała zachowana.' : 'Wycofano rekord z aktywnego rejestru. Historia i pliki źródłowe pozostały zachowane.');
}
async function openProjection() {
  if (state.historical) throw new Error('Otwórz bieżącą rewizję przed zbudowaniem projekcji.');
  const depth = boundedInteger($('#ar-project-depth').value, 0, 4, 'Głębokość'), max_nodes = boundedInteger($('#ar-project-limit').value, 1, 450, 'Limit artefaktów');
  const response = await api('project', {id: state.selected, depth, max_nodes});
  if (!response.project) throw new Error('Baza nie zwróciła projekcji 3D.');
  const accepted = await window.LionStudio.openArchitectureView(response.project, {preserveReturn: true});
  if (accepted !== false) { close(); status('Otworzono projekcję. Poprzedni model i szkic są zachowane.'); }
}
async function mergeView() {
  const project = registryScene();
  if (!project) throw new Error('Najpierw otwórz projekcję bazy w scenie 3D.');
  if (typeof window.LionStudio.applyRegistryMerge !== 'function') throw new Error('Odśwież Studio po aktualizacji, aby zapisać edycje sceny do bazy. Szkic pozostaje zachowany.');
  let response;
  try { response = await api('merge-view', {project: copy(project)}); }
  catch (error) {
    error.message = (error.message || 'Nie udało się zapisać edycji 3D.') + ' Szkic sceny i formularza pozostają zachowane. Porównaj bieżące rewizje przed ponowieniem.';
    throw error;
  }
  if (!response.project) throw new Error('Zapis bazy nie zwrócił zaktualizowanego widoku. Szkic sceny pozostaje zachowany; odczytaj bieżące rekordy przed kolejną próbą.');
  const accepted = await window.LionStudio.applyRegistryMerge(response.project);
  if (accepted === false) throw new Error('Zapisano edycje w bazie, lecz bieżący widok zmienił się w trakcie operacji. Szkic pozostaje zachowany; porównaj go z bazą.');
  state.lastMerge = {status: response.status, changed_artifacts: response.changed_artifacts || response.changes || [], view_revision: response.project.metadata?.artifact_registry?.view_revision, coverage: response.coverage};
  const detailRead = state.selected && !state.historical ? api('get', undefined, {id: state.selected}) : Promise.resolve(null);
  const results = await Promise.allSettled([api('summary'), api('query', undefined, {q: state.query, kind: state.kind, stability: state.stability, modality: state.modality, scope: state.scope, include_deleted: state.includeDeleted ? true : undefined, offset: state.offset, limit: state.limit}), detailRead]);
  if (results[0].status === 'fulfilled') state.summary = results[0].value;
  if (results[1].status === 'fulfilled') state.result = results[1].value;
  if (results[2].status === 'fulfilled' && results[2].value?.artifact) state.detail = results[2].value.artifact;
  state.history = null; state.versions = null; state.analyses = null; state.relations = null;
  render();
  let detailRefreshFailed = false;
  if (state.tab === 'registry' && state.detail && ['relations', 'analyses', 'history', 'versions'].includes(state.detailTab)) {
    try { await changeDetailTab(state.detailTab); } catch (_) { detailRefreshFailed = true; }
  }
  $('#ar-merge-output').replaceChildren(json('Zapis edycji 3D — wynik', state.lastMerge));
  status('Zapisano edycje 3D i układ w bazie. Bieżąca scena, zaznaczenie i historia są zachowane.' + (detailRefreshFailed || results.some(item => item.status === 'rejected') ? ' Część danych panelu wymaga ponownego odświeżenia.' : ''));
}
function boundedInteger(value, min, max, label) { const number = Number(value); if (!Number.isInteger(number) || number < min || number > max) throw new Error(`${label}: podaj liczbę całkowitą ${min}–${max}.`); return number; }
function renderRelations() {
  const host = $('#ar-detail-content'), result = state.relations;
  if (!result) { host.append(note('Wczytywanie relacji…')); return; }
  const relations = list(result);
  host.append(note('Relacje zachowują odrębną tożsamość i modalność. Zależność opisowa nie jest poleceniem wykonania.'));
  if (state.historical) host.append(note('Poniżej widzisz bieżące sąsiedztwo bazy. Piny poszczególnych relacji są dostępne w ich pełnym opisie.'));
  const organization = (result.artifacts || []).filter(item => item.id !== state.selected && (item.parent_id === state.selected || item.id === state.detail.parent_id));
  if (organization.length) host.append(el('article', {class: 'ar-card'}, el('h3', {}, 'Organizacja artefaktów'), actions(...organization.map(item => button((item.parent_id === state.selected ? '↳ ' : '↑ ') + (item.name || item.id), () => selectArtifact(item.id), {'data-ar-organization': item.id})))));
  if (result.impact?.truncated) host.append(note('Sąsiedztwo jest ograniczone do 100 artefaktów i relacji. Pełną bazę możesz dalej przeszukiwać po ID.'));
  for (const relation of relations) {
    const other = relation.source === state.selected ? relation.target : relation.source;
    const otherArtifact = relation.source === state.selected ? relation.target_artifact : relation.source_artifact;
    host.append(el('article', {class: 'ar-card', 'data-ar-relation': relation.id}, el('h3', {}, relation.name || relation.kind), el('div', {class: 'ar-badges'}, badge(relation.kind), badge(relation.modality), badge(relation.scope)), el('p', {class: 'ar-identity'}, `${relation.source} → ${relation.target}`), button(otherArtifact?.name || other, () => selectArtifact(other)), json('Rewizja i opis relacji', relation)));
  }
  if (!relations.length) host.append(empty('Brak relacji w odczytanym zakresie', 'Możesz dodać jawną relację do istniejącego artefaktu.'));
  host.append(el('form', {id: 'ar-relation-form', class: 'ar-card', onsubmit: event => { event.preventDefault(); run(linkRelation); }}, el('h3', {}, 'Dodaj relację deklarowaną'), field('Źródło', textInput('ar-relation-source', state.selected, {readOnly: true})), field('ID artefaktu docelowego', textInput('ar-relation-target', '', {required: true, placeholder: 'Pełne ID istniejącego rekordu'})), field('Rodzaj relacji', textInput('ar-relation-kind', 'depends_on', {required: true})), field('Nazwa / znaczenie', textInput('ar-relation-name', '')), el('button', {type: 'submit', id: 'ar-link', class: 'primary', disabled: state.historical}, 'Zapisz relację')));
}
async function linkRelation() {
  const target = $('#ar-relation-target').value.trim(), kind = $('#ar-relation-kind').value.trim();
  if (!target || !kind) throw new Error('Podaj ID istniejącego celu i rodzaj relacji.');
  await api('link', {relation: {source: state.selected, target, kind, name: $('#ar-relation-name').value.trim() || kind, scope: state.detail.scope, modality: 'DECLARED', qualifications: [{basis: 'DECLARED', status: 'DECLARED', note: 'Relacja utworzona przez operatora Studio.'}]}, expected_revision: 0});
  state.relations = await api('neighbors', undefined, {id: state.selected, depth: 1, limit: 100}); renderDetail(); status('Zapisano jawną relację. Model 3D pozostaje bez zmian.');
}
function renderAnalyses() {
  const host = $('#ar-detail-content');
  host.append(el('div', {class: 'ar-card'}, el('h3', {}, 'Analiza deterministyczna'), field('Rodzaj analizy', select('ar-analysis-kind', [['structure', 'Struktura i spójność'], ['impact', 'Zależności i wpływ'], ['provenance', 'Pochodzenie i pokrycie']], 'structure')), button('Uruchom analizę', analyze, {id: 'ar-analyze', class: 'primary', disabled: state.historical}), note('Wynik jest przypięty do rewizji. Analiza danych nie uruchamia kodu źródłowego ani procesu federacji. Nowa analiza dotyczy bieżącej rewizji.')));
  if (state.lastAnalysis) host.append(json('Wynik ostatniej analizy', state.lastAnalysis, true));
  if (!state.analyses) { host.append(note('Wczytywanie zapisanych analiz…')); return; }
  for (const analysis of list(state.analyses)) host.append(el('article', {class: 'ar-card', 'data-ar-analysis': analysis.id || analysis.analysis_id}, el('h3', {}, analysis.kind || 'Analiza'), el('div', {class: 'ar-badges'}, badge(analysis.freshness || analysis.status || 'UNKNOWN')), json('Wynik, rewizja wejścia i pochodzenie', analysis)));
  if (!list(state.analyses).length) host.append(note('Brak zapisanych analiz tego artefaktu.'));
  host.append(detailPagination('analyses', state.analyses, 'analysisOffset'));
}
async function analyze() {
  const response = await api('analyze', {id: state.selected, kind: $('#ar-analysis-kind').value, expected_revision: state.detail.revision});
  state.lastAnalysis = response.analysis; state.analysisOffset = 0; state.analyses = await api('analyses', undefined, {id: state.selected, offset: 0, limit: 100}); renderDetail(); status('Analiza została zapisana z przypiętą rewizją wejścia.');
}
function renderHistory() {
  const host = $('#ar-detail-content');
  host.append(note('Otwieranie wcześniejszej rewizji jest odczytem. Nie nadpisuje historii ani bieżącego projektu. Edycja dawnej rewizji wymaga porównania z aktualną bazą.'));
  if (!state.history) { host.append(note('Wczytywanie historii…')); return; }
  for (const item of list(state.history)) {
    const row = button('', () => selectArtifact(state.selected, item.revision), {class: 'ar-history', 'data-ar-revision': item.revision});
    row.append(el('strong', {}, `Rewizja ${item.revision}`), el('span', {}, item.created_at || item.updated_at || item.reason || item.sha256 || 'Zapis artefaktu')); host.append(row);
  }
  if (!list(state.history).length) host.append(note('Brak dostępnych wpisów historii.'));
  host.append(detailPagination('history', state.history, 'historyOffset'));
}
function detailPagination(operation, result, key) {
  const total = result.total ?? list(result).length, offset = state[key], amount = list(result).length;
  const change = async next => { state[key] = next; state[operation] = await api(operation, undefined, {id: state.selected, offset: next, limit: 100}); renderDetail(); };
  return el('div', {class: 'ar-page'}, button('← Poprzednie', () => change(Math.max(0, offset - 100)), {id: 'ar-' + operation + '-previous', disabled: offset === 0}), el('span', {}, total ? `${offset + 1}–${offset + amount} z ${total}` : '0 zapisów'), button('Następne →', () => change(offset + 100), {id: 'ar-' + operation + '-next', disabled: !result.has_more && offset + amount >= total}));
}
function renderVersions() {
  const host = $('#ar-detail-content'), value = state.versions;
  host.append(note('Historia artefaktu oraz organizacja commitów Git mają osobne źródła i rewizje. Odczyt Git dotyczy repozytorium uruchomionego Studio.'));
  if (!value) { host.append(note('Wczytywanie organizacji wersji…')); return; }
  const registry = el('section', {class: 'ar-card'}, el('h3', {}, 'Rewizje i poprzedniki artefaktu'));
  for (const version of value.versions || []) registry.append(button(`Rewizja ${version.revision}`, () => selectArtifact(state.selected, version.revision), {class: 'ar-history', 'data-ar-version': version.revision}));
  if (!value.versions?.length) registry.append(note('Brak dostępnych rewizji artefaktu.'));
  for (const previous of value.supersedes || []) {
    const id = typeof previous === 'string' ? previous : previous.id;
    if (id) registry.append(button('Poprzednik: ' + (previous.name || id), () => selectArtifact(id), {'data-ar-predecessor': id}));
  }
  if ((value.versions || []).length >= 100) registry.append(note('Pokazano do 100 rewizji. Dalsze strony są dostępne w zakładce Historia.'));
  host.append(registry);
  const git = value.git || {status: 'NOT_OBSERVED'};
  const panel = el('section', {class: 'ar-card'}, el('h3', {}, 'Git lokalnego Studio'), el('div', {class: 'ar-badges'}, badge(git.status)),
    actions(button('Odczytaj lokalne wersje Git', observeGit, {id: 'ar-git-observe', class: 'primary'}), button('Pokaż graf wersji w 3D', openVersionGraph, {id: 'ar-git-project', disabled: git.status !== 'OBSERVED'})));
  if (git.status === 'NOT_OBSERVED') panel.append(note('Brak zachowanego odczytu Git. Użyj jawnego odczytu, aby zobaczyć commity i rodziców.'));
  else if (git.status === 'UNAVAILABLE') panel.append(note('Lokalny Git jest niedostępny. Sprawdź diagnostykę; baza artefaktów pozostaje dostępna.'));
  else if (git.status === 'LOADING') panel.append(note('Trwa odczyt lokalnych wersji Git…'));
  else {
    panel.append(facts([['HEAD', git.head], ['ID obserwacji', git.observation_id], ['Kwalifikacja', git.qualification]]));
    for (const ref of git.refs || []) panel.append(el('p', {class: 'ar-identity'}, `${ref.name} → ${ref.commit}`));
    for (const commit of git.commits || []) panel.append(el('article', {class: 'ar-card', 'data-ar-commit': commit.id}, el('h3', {}, commit.subject || 'Commit'), el('p', {class: 'ar-identity'}, commit.id), el('p', {}, 'Rodzice: ' + ((commit.parents || []).join(', ') || 'brak w odczycie')), el('p', {}, commit.committed_at || '')));
    if (git.coverage?.truncated) panel.append(note(`Odczyt częściowy: pokazano ograniczony graf do ${git.coverage.limit || 100} commitów. Granice i piny są zapisane w wyniku.`));
  }
  panel.append(json('Pełny odczyt Git, zakres i diagnostyka', git)); host.append(panel);
}
async function observeGit() {
  const previous = state.versions;
  state.versions = {...previous, git: {status: 'LOADING'}}; renderDetail();
  try {
    await api('git-observe', {limit: 100});
    state.versions = await api('versions', undefined, {id: state.selected, limit: 100});
  } catch (error) { state.versions = {...previous, git: {status: 'UNAVAILABLE', diagnostics: [error.message]}}; renderDetail(); throw error; }
  renderDetail(); status('Odczytano organizację lokalnych wersji Git. Checkout i pliki źródłowe pozostają bez zmian.');
}
async function openVersionGraph() {
  const response = await api('versions-project', {id: state.selected, limit: 100});
  if (!response.project) throw new Error('Brak projektu grafu wersji. Najpierw odczytaj lokalne wersje Git.');
  const accepted = await window.LionStudio.openArchitectureView(response.project, {preserveReturn: true});
  if (accepted !== false) close();
}
function beginEditor(artifact = null, candidate = false) {
  if (!canLeaveEditor()) return;
  const isNew = !artifact || candidate;
  const values = {id: isNew ? '' : artifact.id, identity_ref: isNew ? '' : artifact.identity_ref, name: candidate ? `${artifact.name} — kandydat` : artifact?.name || '', kind: artifact?.kind || 'component', description: artifact?.description || '', scope: candidate ? 'CANDIDATE' : artifact?.scope || 'CANDIDATE', stability: isNew ? 'DRAFT' : artifact.stability, modality: isNew ? 'DECLARED' : artifact.modality, parent_id: artifact?.parent_id || '', payload: pretty(artifact?.payload || {})};
  state.editor = {isNew, base: artifact ? copy(artifact) : null, values, dirty: false, candidate}; state.detailTab = 'edit'; renderEditor(); updateDirty();
}
function renderEditor() {
  const editor = state.editor; if (!editor) return;
  const v = editor.values;
  const set = key => event => { v[key] = event.target.value; editor.dirty = true; updateDirty(); };
  const input = (key, extra = {}) => textInput('ar-edit-' + key, v[key], {oninput: set(key), ...extra});
  $('#ar-detail').replaceChildren(el('h2', {}, editor.isNew ? 'Nowy artefakt deklarowany' : 'Nowa rewizja deklaracji'), note('Ręczny zapis jest deklaracją autora. Wybranie „Obserwacja” lub „Stabilny” nie przeprowadza badania i nie dodaje dowodu runtime.'),
    el('form', {id: 'ar-edit-form', onsubmit: event => { event.preventDefault(); run(saveArtifact); }}, field('Nazwa', input('name', {required: true, maxLength: 240})),
      field('Stała tożsamość (opcjonalnie dla nowego)', input('identity_ref', {readOnly: !editor.isNew}), 'Tożsamość istniejącego rekordu pozostaje niezmienna.'), field('Rodzaj', input('kind', {required: true})),
      field('Opis odpowiedzialności', el('textarea', {id: 'ar-edit-description', value: v.description, rows: 4, oninput: set('description')})),
      el('div', {class: 'ar-fields three'}, field('Zakres', select('ar-edit-scope', scopes, v.scope, {onchange: set('scope')})), field('Stabilność', select('ar-edit-stability', stabilities, v.stability, {onchange: set('stability')})), field('Modalność', select('ar-edit-modality', modalities, v.modality, {onchange: set('modality')}))),
      field('ID organizacji nadrzędnej (opcjonalnie)', input('parent_id'), 'Wskaż istniejący artefakt nadrzędny; zawieranie nie może tworzyć cyklu.'),
      el('details', {class: 'ar-details'}, el('summary', {}, 'Dane deklaratywne'), field('Payload — obiekt JSON', el('textarea', {id: 'ar-edit-payload', value: v.payload, rows: 8, oninput: set('payload'), spellcheck: false}))),
      actions(el('button', {type: 'submit', class: 'primary', id: 'ar-save'}, 'Zapisz rewizję artefaktu'), button('Anuluj edycję', () => { if (!canLeaveEditor()) return; state.editor = null; state.detailTab = 'artifact'; renderDetail(); updateDirty(); }, {id: 'ar-edit-cancel'})),
      editor.base ? note(`Baza edycji: ${editor.base.id} · r${editor.base.revision}. Konflikt zachowa szkic do porównania.`) : note('Nowy rekord powstanie w bazie. Nie zostanie automatycznie wstawiony do sceny.')));
}
async function saveArtifact() {
  const editor = state.editor, v = editor.values;
  if (!v.name.trim() || !v.kind.trim()) throw new Error('Podaj nazwę i rodzaj artefaktu.');
  let payload; try { payload = JSON.parse(v.payload); } catch (error) { throw new Error('Niepoprawny JSON danych: ' + error.message); }
  if (!payload || Array.isArray(payload) || typeof payload !== 'object') throw new Error('Payload musi być obiektem JSON.');
  const artifact = {name: v.name.trim(), kind: v.kind.trim(), description: v.description, scope: v.scope, stability: v.stability, modality: v.modality, parent_id: v.parent_id.trim() || null, payload,
    qualifications: [...(editor.isNew ? [] : editor.base?.qualifications || []), {basis: 'DECLARED', status: 'DECLARED', note: 'Ręczna deklaracja operatora Studio.'}]};
  if (!editor.isNew) artifact.id = editor.base.id;
  if (v.identity_ref.trim()) artifact.identity_ref = v.identity_ref.trim();
  if (editor.candidate) { artifact.supersedes = []; artifact.metadata = {candidate_of: {id: editor.base.id, revision: editor.base.revision}}; artifact.sources = copy(editor.base.sources || []); }
  const response = await api('put', {artifact, expected_revision: editor.isNew ? 0 : editor.base.revision});
  if (!response.artifact) throw new Error('Zapis nie zwrócił artefaktu. Szkic pozostaje w edytorze.');
  state.editor = null; state.selected = response.artifact.id; state.detail = response.artifact; state.historical = false; state.detailTab = 'artifact'; state.history = null; state.versions = null; state.analyses = null; state.relations = null;
  state.summary = await api('summary'); render(); await loadQuery(); status(`Zapisano artefakt r${response.artifact.revision}. Scena pozostaje bez zmian.`);
}
function renderWorkspace() {
  const value = state.workspace;
  const host = el('section', {class: 'ar-workspace'}, el('span', {class: 'ar-eyebrow'}, 'WŁASNE ŚRODOWISKO STUDIO'), el('h2', {}, 'Moje Studio'), note('Odczytaj własny kod, obejrzyj samoopis i wybierz zapisany projekt startowy. Odświeżenie tworzy podgląd; otwarty szkic pozostaje zachowany.'));
  if (!value) { host.append(empty('Wczytywanie środowiska…', 'Pobieramy konfigurację źródła i projektu startowego.')); $('#ar-body').replaceChildren(host); return; }
  const project = value.default_project;
  host.append(facts([['Katalog źródeł', value.root], ['Źródło', value.source_mode], ['Ref Git', value.ref], ['Projekt startowy', project?.name || value.default_project_id], ['Kwalifikacja', value.qualification]]),
    actions(button('Otwórz projekt startowy', async () => { if (!value.default_project_id) throw new Error('Brak ustawionego projektu startowego.'); if (!window.LionStudio.openSavedProject) throw new Error('Odśwież aplikację po aktualizacji, aby otworzyć projekt.'); const accepted = await window.LionStudio.openSavedProject(value.default_project_id); if (accepted !== false) close(); }, {id: 'ar-open-default', disabled: !value.default_project_id}), button('Ustaw bieżący projekt jako startowy', setDefault, {id: 'ar-set-default'}), button('Odśwież konfigurację', async () => { state.workspace = await api('workspace'); renderWorkspace(); }, {'data-window-control':'refresh',id: 'ar-workspace-reload'})));
  const set = key => event => { state.selfForm[key] = event.target.value; };
  host.append(el('div', {class: 'ar-workspace-grid'}, el('section', {class: 'ar-card'}, el('h3', {}, 'Odczytaj bieżącą budowę Studio'), field('Źródło samoopisu', select('ar-self-mode', [['filesystem', 'Bieżące pliki lokalne'], ['git', 'Przypięte drzewo Git']], state.selfForm.source_mode, {onchange: set('source_mode')})), field('Ref Git', textInput('ar-self-ref', state.selfForm.ref, {oninput: set('ref')})), el('div', {class: 'ar-fields'}, field('Limit plików', textInput('ar-self-files', state.selfForm.max_files, {type: 'number', min: 1, max: 20000, oninput: set('max_files')})), field('Limit artefaktów sceny', textInput('ar-self-artifacts', state.selfForm.max_artifacts, {type: 'number', min: 1, max: 450, oninput: set('max_artifacts')}))), button('Odśwież samoopis — podgląd', refreshSelf, {'data-window-control':'refresh',id: 'ar-self-refresh', class: 'primary'}), note('Analiza odczytuje źródła bez importowania ich kodu. Git nie zmienia checkoutu. Katalog źródłowy ustala lokalna konfiguracja Studio.')),
    el('section', {id: 'ar-self-result', class: 'ar-card'}, el('h3', {}, 'Podgląd i pokrycie odczytu'), state.preview ? json('Zakres, ograniczenia i zapis bazy', {status: state.preview.status, coverage: state.preview.coverage, registry_sync: state.preview.registry_sync}, true) : note('Wynik pojawi się po jawnym odświeżeniu.'), state.preview?.project ? button('Otwórz odświeżony samoopis w 3D', async () => { const accepted = await window.LionStudio.openArchitectureView(state.preview.project, {preserveReturn: true}); if (accepted !== false) close(); }, {id: 'ar-self-open'}) : null, note('Po otwarciu zapisz projekt przyciskiem „Zapisz”, aby zachować jego model. Powrót odtworzy poprzedni szkic i historię.'))));
  host.append(el('section', {class: 'ar-card'}, el('h3', {}, 'Kandydat aplikacji'), note('Przygotuj odrębny snapshot kodu Studio w zakresie lokalnego brokera. Kandydat będzie miał własny binding i generację. Powstaje ograniczony zestaw plików tekstowych; raport pokrycia wskazuje pominięte zasoby. Dalsze zmiany przygotujesz w „Kod / plan”.'),
    field('ID nowego bindingu kandydata', textInput('ar-spawn-binding', state.spawnBinding, {oninput: event => { state.spawnBinding = event.target.value; }, placeholder: '0n-studio-next'})),
    button('Utwórz kandydata aplikacji', spawnCandidate, {id: 'ar-spawn', class: 'primary'}),
    state.spawn ? facts([['Stan przygotowania', state.spawn.status], ['Binding', state.spawn.binding_id], ['Generacja', state.spawn.generation], ['Pliki', state.spawn.file_count], ['Digest źródła', state.spawn.source_digest], ['Katalog kandydata', state.spawn.path], ['Pełność pokrycia', state.spawn.coverage?.complete === true ? 'Pełny zadeklarowany zakres plików tekstowych' : state.spawn.coverage?.complete === false ? 'Częściowy — sprawdź pominięcia' : 'UNKNOWN'], ['Gotowa dystrybucja', state.spawn.coverage?.runnable_distribution_claimed === false ? 'Niepotwierdzona — kandydat plikowy' : 'Sprawdź kwalifikację wyniku'], ['Efekt', state.spawn.runtime_effect]]) : null,
    state.spawn ? json('Kandydat, pokrycie i ograniczenia', state.spawn, true) : null,
    state.spawn?.binding_id ? note(`W „Kod / plan” wybierz binding ${state.spawn.binding_id}. Przygotowanie snapshotu nie uruchamia kandydata ani nie zastępuje działającego Studio.`) : null,
    state.spawn?.binding_id && window.LionControlDeck?.open ? button('Otwórz Kod / plan', async () => { close(); await window.LionControlDeck.open('code'); }, {id: 'ar-spawn-code'}) : null,
    state.spawn?.artifact_id ? button('Pokaż artefakt kandydata', async () => { state.tab = 'registry'; render(); await selectArtifact(state.spawn.artifact_id); }, {id: 'ar-spawn-artifact'}) : null));
  $('#ar-body').replaceChildren(host);
}
async function spawnCandidate() {
  const binding_id = state.spawnBinding.trim();
  if (!binding_id) throw new Error('Podaj ID nowego bindingu kandydata.');
  state.spawn = null; renderWorkspace();
  state.spawn = await api('spawn', {binding_id}); renderWorkspace();
  status(`Kandydat: ${state.spawn.status || 'sprawdź wynik'}. Binding i zakres są zapisane w wyniku.`);
}
async function setDefault() {
  const current = window.LionStudio.state;
  if (!current.project || current.dirty || current.imported) throw new Error('Najpierw zapisz bieżący projekt w scenie, a następnie ustaw go jako startowy.');
  await api('default-project', {project_id: current.project.project_id}); state.workspace = await api('workspace'); renderWorkspace(); status('Zapisany projekt został ustawiony jako startowy.');
}
async function refreshSelf() {
  const form = state.selfForm;
  state.preview = null; renderWorkspace();
  state.preview = await api('self-refresh', {source_mode: form.source_mode, ref: String(form.ref).trim() || 'HEAD', max_files: boundedInteger(form.max_files, 1, 20000, 'Limit plików'), max_artifacts: boundedInteger(form.max_artifacts, 1, 450, 'Limit artefaktów')});
  state.workspace = await api('workspace'); renderWorkspace(); status('Odczyt samoopisu zakończony. Sprawdź pokrycie przed otwarciem podglądu.');
}
async function changeTab(tab) {
  state.tab = tab; render();
  if (tab === 'workspace') { state.workspace = await api('workspace'); renderWorkspace(); }
  else if (state.detail && ['relations', 'analyses', 'history', 'versions'].includes(state.detailTab) && !state[state.detailTab]) await changeDetailTab(state.detailTab);
}
async function open() {
  const dialog = $('#artifact-registry'); if (!dialog.open) dialog.showModal();
  render();
  const results = await Promise.allSettled([api('summary'), state.tab === 'workspace' ? api('workspace') : api('query', undefined, {q: state.query, kind: state.kind, stability: state.stability, modality: state.modality, scope: state.scope, include_deleted: state.includeDeleted ? true : undefined, offset: state.offset, limit: state.limit})]);
  if (results[0].status === 'fulfilled') state.summary = results[0].value;
  if (results[1].status === 'fulfilled') { if (state.tab === 'workspace') state.workspace = results[1].value; else state.result = results[1].value; }
  else { if (state.tab === 'registry') state.result = null; render(); throw results[1].reason; }
  render();
  if (state.tab === 'registry' && state.detail && ['relations', 'analyses', 'history', 'versions'].includes(state.detailTab) && !state[state.detailTab]) await changeDetailTab(state.detailTab);
  status('Baza artefaktów gotowa. Otwarcie panelu nie odczytuje ponownie plików źródłowych.'); $('#ar-tab-' + state.tab).focus();
}
function close() { clearTimeout(searchTimer); $('#artifact-registry').close(); }
function mount() {
  const dialog = el('dialog', {id: 'artifact-registry', 'aria-labelledby': 'ar-title'},
    el('header', {class: 'ar-header'}, el('div', {}, el('span', {class: 'ar-eyebrow'}, '0!n / WSPÓLNA PAMIĘĆ ARTEFAKTÓW'), el('h1', {id: 'ar-title'}, 'Baza artefaktów'), el('p', {}, 'Źródła, deklaracje, kandydaci i analizy z własną historią.')), el('div', {class: 'ar-header-actions'}, el('span', {id: 'ar-dirty', class: 'ar-dirty', hidden: true}, 'Niezapisany szkic deklaracji'), button('Zapisz edycje 3D do bazy', mergeView, {id: 'ar-merge-view', class: 'primary', hidden: true}), button('Odśwież zapisy Studio', async () => { await api('sync', {}); state.summary = await api('summary'); if (state.tab === 'registry') { render(); await loadQuery(); } else render(); status('Zaktualizowano bazę z zapisanych modeli. Nie zapisano szkicu sceny ani edytora.'); }, {'data-window-control':'refresh',id: 'ar-sync'}), button('×', close, {id:'ar-close','aria-label':'Zamknij bazę artefaktów (Esc)',title:'Zamknij (Esc)'}))),
    el('nav', {id: 'ar-tabs', class: 'ar-tabs', role: 'tablist', 'aria-label': 'Perspektywy bazy'}, ...[['registry', 'Artefakty'], ['workspace', 'Moje Studio']].map(([key, label]) => button(label, () => changeTab(key), {id: 'ar-tab-' + key, 'data-ar-tab': key, role: 'tab', 'aria-controls': 'ar-body', 'aria-selected': String(key === state.tab)})), el('span', {id: 'ar-summary', class: 'ar-summary'})),
    el('section', {id: 'ar-search-region', 'aria-label': 'Wyszukiwarka całej bazy artefaktów'}), el('div', {id: 'ar-progress', hidden: true, role: 'status'}, 'Trwa operacja…'), el('main', {id: 'ar-body', role: 'tabpanel'}), el('footer', {class: 'ar-footer'}, el('p', {id: 'ar-status', role: 'status', 'aria-live': 'polite'}, 'Wybierz artefakt lub otwórz własne środowisko.'), el('div', {id: 'ar-error'}), el('div', {id: 'ar-merge-output'})));
  document.body.append(dialog);
  $('#artifact-registry-button')?.addEventListener('click', () => run(open));
  dialog.addEventListener('cancel', event => { if (state.busy) { event.preventDefault(); status('Operacja trwa. Poczekaj na wynik.'); } });
  dialog.addEventListener('close', () => $('#artifact-registry-button')?.focus());
  dialog.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') { event.preventDefault(); event.stopImmediatePropagation(); if (state.tab === 'registry' && state.detailTab === 'edit' && state.editor) run(saveArtifact); else status('Projekt sceny zapiszesz po powrocie. Ten panel ma własne jawne operacje zapisu.'); }
    if ((event.ctrlKey || event.metaKey) && ['z', 'y'].includes(event.key.toLowerCase())) event.stopImmediatePropagation();
    const tab = event.target.closest('[role="tab"]');
    if (tab && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
      event.preventDefault(); const children = [...tab.parentElement.querySelectorAll('[role="tab"]')]; const at = children.indexOf(tab); const next = event.key === 'Home' ? 0 : event.key === 'End' ? children.length - 1 : (at + (event.key === 'ArrowRight' ? 1 : -1) + children.length) % children.length; children[next].focus(); children[next].click();
    }
  }, {capture: true});
  window.addEventListener('beforeunload', event => { if (dirty()) { event.preventDefault(); event.returnValue = ''; } });
  window.addEventListener('lion:statechange', updateMergeButton); updateMergeButton();
  window.LionArtifactRegistry = Object.freeze({open: () => run(open), get state() { return copy({tab: state.tab, detailTab: state.detailTab, selected: state.selected, revision: state.detail?.revision, busy: state.busy, dirty: dirty(), offset: state.offset, total: state.result?.total}); }});
}
mount();
