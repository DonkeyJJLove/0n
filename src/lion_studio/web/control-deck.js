/* The control deck shares object identities with the scene; execution stays in providers. */
const $ = selector => document.querySelector(selector);
const clone = value => value === undefined ? undefined : JSON.parse(JSON.stringify(value));
const pretty = value => JSON.stringify(value, null, 2);
const tabs = [['holomosaic', 'Broker 0!n'], ['communication', 'Kanał R9'], ['session', 'Sesja / przeglądarka'], ['factory', 'Fabryka'], ['missions', 'Mission Control'], ['meta-sbom', 'META-SBOM'], ['fleet', 'Flota'], ['models', 'Modele R9'], ['lpcl', 'LPCL Panel'], ['conversations', 'Rozmowy'], ['core', 'Terminal API'], ['descriptions', 'Opisy'], ['algorithms', 'Algorytmy'], ['code', 'Kod / plan'], ['services', 'Usługi'], ['runtime', 'Połączenie']];
const D = {open: false, tab: 'holomosaic', busy: false, drafts: {}, lists: {}, description: null, algorithm: null, program: null, binding: null, plan: null, receipt: null, results: {}, target: null, commands: [], registry: null, coreBroker: null, runtimeStatus: null, runtimeSnapshot: null, runtimeAt: null, runtimeError: null, observing: false, expanded: false, selectedMission: '', selectedWorker: '', selectedConversation: '', modelHistory: [], modelProviderExplicit: false, services: null, saasTurns: [], saasTurn: null, objectActions: null, objectActionsInput: null, objectPlan: null, serviceBroker: null};
const factory = {mode: 'read', readings: [], previous: [], heads: [], history: null, selectedIdentity: '', result: null, delta: null, project: null, self: null, process: null, evolution: null, evolutionBase: null, evolutionCandidate: null, receipt: null};
let runtimeTimer = null, conversationTimer = null, communicationTimer = null, modelSaasTimer = null;
const modelChannels = {};
const modelSaas = {requestId: '', plan: null, planInput: null, run: null, generation: 0, error: null, observedAt: null, polling: true, executionAttempted: false};
try { modelSaas.requestId = localStorage.getItem('lion-studio-models-saas-request:' + (window.location?.origin || 'local')) || ''; } catch {}
const communication = {catalog: null, profiles: [], runs: [], legs: [{leg_id: 'leg-1', kind: 'MODEL', route: 'LOCAL'}], nextLeg: 2, plan: null, planInput: null, run: null, requestId: '', generation: 0, error: null, observedAt: null, polling: true, session: null, sessionResult: null};
const lpclTransfer = {candidate: null, backups: []};
const conversations = {items: [], id: '', record: null, messages: [], events: [], requests: [], cursors: {}, generation: 0, origin: '', error: null, observedAt: null, polling: true, draftRequest: null, createKey: null, browser: null, candidates: []};
function conversationToken(prefix) { return prefix + '-' + (window.crypto?.randomUUID?.() || (Date.now().toString(36) + Math.random().toString(36).slice(2))).replaceAll('-', ''); }
const conversationConsumer = (() => { try { const key = 'lion-studio-canonical-consumer-v1'; let value = localStorage.getItem(key); if (!value) { value = conversationToken('studio'); localStorage.setItem(key, value); } return value; } catch { return conversationToken('studio'); } })();
const axes = ['T', 'S', 'R', 'E', 'I', 'F', 'A', 'P', 'D'];
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else if (key in node && !key.startsWith('aria-') && key !== 'role') { try { node[key] = value; } catch { node.setAttribute(key, String(value)); } }
    else node.setAttribute(key, value === true ? '' : String(value));
  }
  for (const child of children.flat(Infinity)) if (child !== null && child !== undefined && child !== false) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
}
const note = text => el('p', {class: 'cd-note'}, text);
const code = value => el('code', {}, value === null || value === undefined || value === '' ? 'UNKNOWN' : String(value));
const field = (label, input, hint) => el('label', {class: 'cd-field'}, el('span', {}, label), input, hint ? el('small', {}, hint) : null);
const actions = (...children) => el('div', {class: 'cd-actions'}, children);
const section = (title, ...children) => el('section', {class: 'cd-section'}, el('h3', {}, title), children);
const jsonDetails = (title, value, open = false) => el('details', {class: 'cd-json-details', open}, el('summary', {}, title), el('pre', {class: 'cd-json'}, pretty(value)));
const lineText = values => (values || []).map(value => typeof value === 'string' ? value : JSON.stringify(value)).join('\n');
const lines = value => String(value || '').split('\n').map(item => item.trim()).filter(Boolean).map(item => /^[{[]/.test(item) ? JSON.parse(item) : item);
const items = (response, key) => Array.isArray(response) ? response : response.items || response[key] || [];
const record = response => {
  for (const key of ['document', 'description', 'algorithm', 'program', 'plan', 'binding', 'receipt']) if (response?.[key] && typeof response[key] === 'object' && !Array.isArray(response[key])) return response[key];
  return response;
};
const snapshot = () => window.LionStudio?.state || {};
function draft() { return D.drafts[D.tab] ||= {}; }
function input(key, value = '', type = 'text', extra = {}) {
  const form = draft(); if (!Object.hasOwn(form, key)) form[key] = value ?? '';
  return el('input', {id: 'cd-' + key, type, value: form[key], oninput: event => { form[key] = event.target.value; }, ...extra});
}
function area(key, value = '', rows = 4, extra = {}) {
  const form = draft(); if (!Object.hasOwn(form, key)) form[key] = value ?? '';
  return el('textarea', {id: 'cd-' + key, value: form[key], rows, spellcheck: false, oninput: event => { form[key] = event.target.value; }, ...extra});
}
function select(key, values, initial = '', extra = {}) {
  const form = draft(); if (!Object.hasOwn(form, key)) form[key] = initial;
  return el('select', {id: 'cd-' + key, value: form[key], onchange: event => { form[key] = event.target.value; extra.onchange?.(event); }, ...Object.fromEntries(Object.entries(extra).filter(([key]) => key !== 'onchange'))},
    ...values.map(([value, label]) => el('option', {value, selected: String(value) === String(form[key])}, label)));
}
function button(label, fn, attrs = {}) { return el('button', {type: 'button', onclick: () => run(fn), ...attrs}, label); }
function status(text, error = false) { const node = $('#cd-status'); if (node) { node.textContent = text; node.classList.toggle('cd-error', error); } }
async function api(path, body, options) {
  if (!window.LionStudio?.apiWorkbench) throw new Error('Studio jeszcze się uruchamia. Poczekaj na wczytanie projektu.');
  return window.LionStudio.apiWorkbench(path, body, options);
}
async function run(fn) {
  if (D.busy) return;
  D.busy = true; const body = $('#cd-body'); body?.setAttribute('aria-busy', 'true'); if (body) body.inert = true;
  $('#cd-progress').hidden = false;
  try { await fn(); } catch (error) {
    status(error.message || String(error), true);
    if (error.issues) $('#cd-error').replaceChildren(jsonDetails('Diagnostyka', error.issues, true));
  } finally {
    D.busy = false; const current = $('#cd-body'); current?.removeAttribute('aria-busy'); if (current) current.inert = false;
    $('#cd-progress').hidden = true;
  }
}
function currentTarget() {
  const state = snapshot(), project = state.project, choice = state.selection;
  if (!project || !choice) return null;
  const target = {project_id: project.project_id, project_revision: project.revision};
  if (choice.type === 'relation') target.relation_id = choice.id;
  else {
    const artifact = project.artifacts?.find(item => item.id === choice.id);
    if (!artifact || artifact.metadata?.navigation_read_only || ['ancestor', 'context_boundary'].includes(artifact.metadata?.navigation_role)) return null;
    target.artifact_id = artifact.id;
    const view = project.metadata?.catalog_view;
    if (view?.catalog_id && Number.isInteger(view.revision)) Object.assign(target, {catalog_id: view.catalog_id, catalog_revision: view.revision, node_id: artifact.metadata?.catalog_node_id || artifact.id});
  }
  return target;
}
function updateContext() {
  if (!D.open) return;
  const state = snapshot(), project = state.project, choice = state.selection;
  const object = choice?.type === 'relation' ? project?.relations?.find(item => item.id === choice.id) : project?.artifacts?.find(item => item.id === choice?.id);
  $('#cd-context').replaceChildren(el('span', {class: 'cd-context-label'}, 'WSPÓLNA PRZESTRZEŃ'), el('strong', {}, object?.name || project?.name || 'Brak projektu'), code(choice?.id || project?.project_id), el('span', {class: 'cd-context-revision'}, `r${project?.revision ?? '—'}${state.dirty ? ' · lokalne edycje' : ''}`));
}
function download(name, data, media = 'application/json;charset=utf-8') {
  const url = URL.createObjectURL(new Blob([typeof data === 'string' ? data : pretty(data)], {type: media}));
  const link = el('a', {href: url, download: name}); document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
async function refreshList(type) {
  const urls = {descriptions: '/api/knowledge/descriptions', algorithms: '/api/knowledge/algorithms', programs: '/api/lpcl/programs', bindings: '/api/broker/bindings', plans: '/api/broker/plans', runs: '/api/broker/runs'};
  D.lists[type] = items(await api(urls[type]), type); return D.lists[type];
}
function savedPicker(type, title, onSelect) {
  return field(title, el('select', {id: 'cd-saved-' + type, 'aria-label': title, onchange: event => { if (event.target.value) run(() => onSelect(event.target.value)); }},
    el('option', {value: ''}, 'Wybierz zapisany rekord…'), ...(D.lists[type] || []).map(item => {
      const id = item.id || item.binding_id || item.plan_id || item.run_id;
      return el('option', {value: id}, `${item.title || item.name || item.intent || id} · r${item.revision ?? item.generation ?? '—'}`);
    })));
}
function resultView(value, title = 'Wynik') {
  if (!value) return note('Wynik pojawi się po wykonaniu operacji.');
  const rows = [['Stan', value.status || value.qualification], ['Klasa', value.qualification], ['Efekt runtime', value.runtime_effect], ['Digest źródła', value.source_sha256 || value.source_digest], ['Digest wejścia', value.input_digest], ['Digest konfiguracji', value.config_digest], ['Digest wyniku', value.output_digest]];
  return section(title, el('dl', {class: 'cd-facts'}, ...rows.filter(([, value]) => value !== undefined).map(([label, value]) => el('div', {}, el('dt', {}, label), el('dd', {}, code(value))))), jsonDetails('Pełny wynik i pochodzenie', value));
}
function renderDescription() {
  const old = D.description || {}, state = snapshot();
  D.target ||= old.target_ref || currentTarget();
  const left = section('Opis z przypiętym pochodzeniem', savedPicker('descriptions', 'Zapisane opisy', async id => {
    D.description = record(await api('/api/knowledge/description?id=' + encodeURIComponent(id))); D.target = clone(D.description.target_ref); delete D.drafts.descriptions; render(); status('Wczytano opis i jego oryginalne przypięcie.');
  }), actions(button('Nowy dla zaznaczenia', () => { D.description = null; D.target = currentTarget(); delete D.drafts.descriptions; render(); status(D.target ? 'Nowy opis przypięty do zaznaczenia.' : 'Najpierw zaznacz własny artefakt lub relację na scenie.', !D.target); }), button('Odśwież listę', async () => { await refreshList('descriptions'); render(); },{'data-window-control':'refresh'})),
    el('div', {class: 'cd-target'}, el('span', {}, 'Opis dotyczy'), code(D.target ? D.target.artifact_id || D.target.relation_id : 'wybierz artefakt lub relację'), D.target ? el('small', {}, `${D.target.project_id} · r${D.target.project_revision}`) : null),
    field('Tytuł', input('description-title', old.title || 'Opis artefaktu')),
    field('Odpowiedzialność / znaczenie', area('description-summary', old.summary || '', 3)),
    field('Cel użytkowy', area('description-purpose', old.purpose || '', 2)),
    field('Klasa twierdzeń', select('description-status', [['DECLARED', 'Deklaracja'], ['HYPOTHESIS', 'Hipoteza'], ['OBSERVED', 'Obserwacja'], ['SOURCE_BOUND', 'Związane ze źródłem'], ['UNKNOWN', 'Nieznane']], old.epistemic_status || 'DECLARED')),
    actions(button('Zapisz nową rewizję opisu', saveDescription, {class: 'primary', id: 'cd-description-save'}), button('Eksportuj opis', () => download('lion-description.json', readDescription()))),
    note('Zmiana zaznaczenia nie przepina edytowanego opisu. „Nowy dla zaznaczenia” tworzy nowe przypięcie. Zapis opisuje model; źródła Git pozostają osobnymi dowodami.'));
  const right = section('Kontrakt, badania i niewiedza', ...[['inputs', 'Wejścia'], ['outputs', 'Wyjścia'], ['preconditions', 'Warunki wejścia'], ['postconditions', 'Warunki wyniku'], ['invariants', 'Niezmienniki'], ['assumptions', 'Założenia'], ['hypotheses', 'Hipotezy / falsyfikatory'], ['evidence_refs', 'Odniesienia do dowodów'], ['source_refs', 'Odniesienia do źródeł'], ['gaps', 'Luki / nieznane']].map(([key, title]) => field(title, area('description-' + key, lineText(old[key]), 2), 'Jeden wpis na wiersz; obiekt JSON zachowuje pola strukturalne.')),
    field('Tagi (oddziel przecinkami)', input('description-tags', (old.tags || []).join(', '))),
    field('Osie semantyczne 9D — JSON', area('description-axes', pretty(old.semantic_axes || Object.fromEntries(axes.map(axis => [axis, null]))), 5, {class: 'cd-code'})),
    old.id ? jsonDetails('Tożsamość i zapisane przypięcie', {id: old.id, revision: old.revision, target_ref: old.target_ref}) : null);
  $('#cd-body').replaceChildren(el('div', {class: 'cd-grid'}, left, right));
}
function readDescription() {
  const form = D.drafts.descriptions || {};
  if (!D.target) throw new Error('Zaznacz artefakt lub relację i użyj „Nowy dla zaznaczenia”.');
  const doc = {...(D.description || {}), target_ref: clone(D.target), title: form['description-title'], summary: form['description-summary'], purpose: form['description-purpose'], epistemic_status: form['description-status'], semantic_axes: JSON.parse(form['description-axes'] || '{}'), tags: String(form['description-tags'] || '').split(',').map(item => item.trim()).filter(Boolean)};
  for (const key of ['inputs', 'outputs', 'preconditions', 'postconditions', 'invariants', 'assumptions', 'hypotheses', 'evidence_refs', 'source_refs', 'gaps']) doc[key] = lines(form['description-' + key]);
  return doc;
}
async function saveDescription() {
  D.description = record(await api('/api/knowledge/descriptions', {document: readDescription(), expected_revision: D.description?.revision || 0}));
  await refreshList('descriptions'); delete D.drafts.descriptions; render(); status(`Zapisano opis r${D.description.revision}.`);
}
function artifactOptions() { return (snapshot().project?.artifacts || []).filter(item => !['ancestor', 'context_boundary'].includes(item.metadata?.navigation_role)).map(item => [item.id, item.name || item.id]); }
function renderAlgorithms() {
  const config = D.algorithm || {}, options = artifactOptions(), first = options[0]?.[0] || '';
  $('#cd-body').replaceChildren(el('div', {class: 'cd-grid'}, section('Konfiguracja deterministyczna', savedPicker('algorithms', 'Zapisane algorytmy', async id => { D.algorithm = record(await api('/api/knowledge/algorithm?id=' + encodeURIComponent(id))); D.results.algorithm = null; delete D.drafts.algorithms; render(); }),
    actions(button('Nowy algorytm', () => { D.algorithm = null; D.results.algorithm = null; delete D.drafts.algorithms; render(); }), button('Odśwież listę', async () => { await refreshList('algorithms'); render(); },{'data-window-control':'refresh'})),
    field('Nazwa algorytmu', input('algorithm-name', config.name || 'Transformacja parametrów')),
    el('div', {class: 'cd-two'}, field('Artefakt źródłowy', select('rule-source', options, first)), field('Parametr źródłowy', input('rule-source-param', 'value'))),
    el('div', {class: 'cd-two'}, field('Artefakt docelowy', select('rule-target', options, options[1]?.[0] || first)), field('Parametr docelowy', input('rule-target-param', 'value'))),
    el('div', {class: 'cd-two'}, field('Transformacja', select('rule-transform', [['scale', 'Pomnóż'], ['offset', 'Dodaj'], ['clamp', 'Ogranicz zakres'], ['threshold', 'Próg']], 'scale')), field('Mnożnik / przesunięcie', input('rule-factor', 2, 'number', {step: 'any'}))),
    el('div', {class: 'cd-two'}, field('Minimum / próg', input('rule-min', 0, 'number', {step: 'any'})), field('Maksimum / wartość ponad progiem', input('rule-max', 1, 'number', {step: 'any'}))),
    el('details', {}, el('summary', {}, 'Jawna konwersja jednostek (tylko mnożenie)'), el('div', {class: 'cd-two'}, field('Jednostka źródłowa', input('rule-unit-from', '')), field('Jednostka docelowa', input('rule-unit-to', ''))), note('Przy różnych jednostkach wpisz oba symbole i właściwy mnożnik, np. s → ms z mnożnikiem 1000.')),
    button('Dodaj regułę do definicji', addRule),
    field('Reguły — JSON', area('algorithm-rules', pretty(config.rules || []), 7, {class: 'cd-code'})),
    field('Liczba iteracji', input('algorithm-iterations', config.iterations || 1, 'number', {min: 1, max: 50})),
    actions(button('Zapisz konfigurację', saveAlgorithm, {id: 'cd-algorithm-save'}), button('Symuluj na bieżącym modelu', simulateAlgorithm, {class: 'primary', id: 'cd-algorithm-simulate'})),
    note('Reguły są typowaną, ograniczoną transformacją danych. UNKNOWN pozostaje nieznaną wartością. Symulacja nie uruchamia importowanego kodu.')),
    section('Ślad i kandydat', resultView(D.results.algorithm, 'Wynik symulacji'), D.results.algorithm ? actions(button('Pobierz pełny wynik', () => download('lion-algorithm-simulation.json', D.results.algorithm)), button('Pokaż kandydat', () => { $('#cd-algorithm-candidate').hidden = !$('#cd-algorithm-candidate').hidden; })) : null,
      el('pre', {id: 'cd-algorithm-candidate', class: 'cd-json', hidden: true}, D.results.algorithm ? pretty(D.results.algorithm.candidate) : ''),
      D.results.algorithm?.trace ? jsonDetails('Kroki obliczeń', D.results.algorithm.trace, true) : null)));
}
function addRule() {
  const form = draft(), rules = JSON.parse(form['algorithm-rules'] || '[]'); if (!Array.isArray(rules)) throw new Error('Reguły muszą być tablicą JSON.');
  const transform = form['rule-transform'], numeric = key => { const n = Number(form[key]); if (!Number.isFinite(n)) throw new Error('Parametry reguły muszą być skończonymi liczbami.'); return n; };
  const rule = {id: 'rule-' + (rules.length + 1), enabled: true, source: {artifact_id: form['rule-source'], parameter: form['rule-source-param']}, target: {artifact_id: form['rule-target'], parameter: form['rule-target-param']}, transform};
  if (transform === 'scale') rule.factor = numeric('rule-factor');
  if (transform === 'offset') rule.offset = numeric('rule-factor');
  if (transform === 'clamp') Object.assign(rule, {min: numeric('rule-min'), max: numeric('rule-max')});
  if (transform === 'threshold') Object.assign(rule, {threshold: numeric('rule-min'), above: numeric('rule-max'), below: numeric('rule-factor')});
  if (form['rule-unit-from'] || form['rule-unit-to']) { if (transform !== 'scale') throw new Error('Konwersja jednostek wymaga transformacji Pomnóż.'); rule.unit_conversion = {from: form['rule-unit-from'], to: form['rule-unit-to']}; }
  rules.push(rule); form['algorithm-rules'] = pretty(rules); D.results.algorithm = null; renderAlgorithms(); status('Dodano regułę. Symulacja pokaże jej faktyczny wynik.');
}
function readAlgorithm() { const form = D.drafts.algorithms || {}; return {...(D.algorithm || {}), name: form['algorithm-name'], rules: JSON.parse(form['algorithm-rules'] || '[]'), iterations: Number(form['algorithm-iterations'])}; }
async function saveAlgorithm() { D.algorithm = record(await api('/api/knowledge/algorithms', {document: readAlgorithm(), expected_revision: D.algorithm?.revision || 0})); await refreshList('algorithms'); delete D.drafts.algorithms; render(); status(`Zapisano konfigurację r${D.algorithm.revision}.`); }
async function simulateAlgorithm() { D.results.algorithm = await api('/api/knowledge/algorithms/simulate', {config: readAlgorithm(), project: snapshot().project}); render(); status('Symulacja: ' + (D.results.algorithm.status || D.results.algorithm.qualification)); }

function factoryProfile(direction = 'out') {
  return {schema: 'lion.reading-profile/v1', id: 'example.duration.' + direction, version: '1.0', geometry: 'truncated-octahedron-14',
    face_bindings: {[direction === 'out' ? 'output' : 'input']: {pointer: '/amount', role: 'duration-' + direction}},
    parameter_bindings: {amount: {pointer: '/amount', type: 'number', unit: 's', schema_ref: 'urn:example:duration'}},
    ports: [{id: 'amount-' + direction, face: direction === 'out' ? 'output' : 'input', direction, parameter: 'amount', schema_ref: 'urn:example:duration', contract_ref: 'urn:example:copy-duration'}]};
}
function factoryJSON(key, fallback) {
  const value = String((D.drafts.factory || {})[key] ?? '').trim();
  try { return value ? JSON.parse(value) : fallback; } catch (error) { throw new Error('Niepoprawny JSON w polu „' + key.replace('factory-', '') + '”: ' + error.message); }
}
function factoryExample(direction) {
  Object.assign(draft(), {'factory-identity': 'urn:example:duration:' + (direction === 'out' ? 'source' : 'target'), 'factory-kind': 'json_value',
    'factory-value': pretty({amount: direction === 'out' ? 4 : null}), 'factory-profile': pretty(factoryProfile(direction)),
    'factory-context': pretty({name: direction === 'out' ? 'Źródło czasu' : 'Odbiorca czasu'})});
  render(); status('Wczytano przykład. „Odczytaj obiekt” wykona jawny odczyt; relację dodasz osobno.');
}
async function factoryHeads() { const response = await api('/api/artifacts/readings'); factory.heads = items(response, 'readings'); }
async function factoryAcceptReading(observation) {
  if (!observation || observation.status !== 'READ') throw new Error('Czytnik nie uzyskał odtwarzalnego odczytu READ. Zobacz diagnostykę wyniku.');
  if (!factory.readings.some(value => value.identity_ref === observation.identity_ref) && factory.readings.length >= 500) throw new Error('Zestaw roboczy obsługuje do 500 jawnych odczytów. Utwórz osobny model dla kolejnej grupy.');
  factory.previous = clone(factory.readings);
  factory.readings = [...factory.readings.filter(value => value.identity_ref !== observation.identity_ref), clone(observation)].sort((a, b) => a.identity_ref.localeCompare(b.identity_ref));
  factory.selectedIdentity = observation.identity_ref; factory.project = null; factory.process = null;
  factory.delta = await api('/api/artifacts/reconcile', {previous: factory.previous, current: factory.readings});
}
async function factoryObserve() {
  const form = draft(), profile = factoryJSON('factory-profile', null);
  if (!String(form['factory-value'] || '').trim()) throw new Error('Wpisz obiekt JSON. Nieznaną wartość zapisz jawnie jako null.');
  factory.result = await api('/api/artifacts/observe', {identity_ref: String(form['factory-identity'] || '').trim(), kind: form['factory-kind'], value: factoryJSON('factory-value', null), ...(profile === null ? {} : {profile}), context: factoryJSON('factory-context', {})});
  factory.receipt = factory.result.routing_receipt || null;
  if (factory.result.status === 'READ' && factory.result.observation?.status === 'READ') await factoryAcceptReading(factory.result.observation);
  await factoryHeads(); render(); status('Odczyt: ' + (factory.result.status || factory.result.observation?.status || 'UNKNOWN') + ' · zapisany ślad nie potwierdza prawdziwości znaczenia.', factory.result.status !== 'READ');
}
async function factoryLoadHead() {
  const identity = draft()['factory-head']; if (!identity) throw new Error('Wybierz tożsamość z dziennika odczytów.');
  const response = await api('/api/artifacts/reading?identity_ref=' + encodeURIComponent(identity));
  factory.result = response; await factoryAcceptReading(response.observation);
  Object.assign(draft(), {'factory-identity': response.observation.identity_ref, 'factory-kind': response.observation.kind, 'factory-value': pretty(response.observation.payload), 'factory-profile': pretty(response.observation.profile.definition), 'factory-context': pretty(response.observation.context)});
  factory.history = await api('/api/artifacts/history?identity_ref=' + encodeURIComponent(identity));
  render(); status('Wczytano zachowany odczyt. Ponowny odczyt źródła jest osobną operacją.');
}
async function factoryProject() {
  if (!factory.readings.length) throw new Error('Najpierw odczytaj obiekt lub wczytaj odczyt z dziennika.');
  const response = await api('/api/artifacts/project', {readings: factory.readings, relations: factoryJSON('factory-relations', [])});
  factory.project = response.project; factory.receipt = response.routing_receipt || null; factory.process = null;
  if (!factory.project) throw new Error('Broker nie zwrócił projektu odczytów.');
}
function factoryDropReading(identity) {
  factory.previous = clone(factory.readings); factory.readings = factory.readings.filter(value => value.identity_ref !== identity);
  factory.project = null; factory.process = null; factory.delta = null; render(); status('Usunięto odczyt z zestawu roboczego. Trwały dziennik zachowuje jego historię.');
}
function factoryReadingTable() {
  if (!factory.readings.length) return note('Zestaw roboczy jest pusty. Dwa przykłady pozwalają kolejno odczytać źródło i odbiorcę, a następnie jawnie połączyć porty.');
  return el('div', {class: 'cd-table-wrap'}, el('table', {class: 'cd-runtime-table'},
    el('thead', {}, el('tr', {}, ...['Tożsamość / profil', 'Stan', ''].map(text => el('th', {scope: 'col'}, text)))),
    el('tbody', {}, ...factory.readings.map(value => el('tr', {}, el('td', {}, el('strong', {}, value.context?.name || value.identity_ref), el('small', {class: 'cd-factory-sub'}, value.identity_ref), el('small', {class: 'cd-factory-sub'}, `${value.profile.id} · ${value.profile.version}`)), el('td', {}, runtimeBadge(value.status)), el('td', {}, button('Usuń z zestawu', () => factoryDropReading(value.identity_ref), {'aria-label': 'Usuń z zestawu ' + value.identity_ref})))))));
}
function factoryOverview() {
  const counts = factory.delta?.counts || {}, project = factory.project;
  return section('Odczyt → metaparametry → relacje', el('div', {class: 'cd-factory-stages'}, ...['Obiekt', 'Profil odczytu', '14 ról', 'Jawne relacje', 'Kandydat'].map(text => el('span', {}, text))),
    el('div', {class: 'cd-metrics'}, ...[[factory.readings.length, 'Odczyty w zestawie'], [counts.changed ?? 0, 'Zmienione odczyty'], [project?.artifacts?.length ?? '—', 'Artefakty projekcji'], [project?.relations?.length ?? '—', 'Jawne relacje']].map(([count, title]) => el('div', {}, el('strong', {}, count), el('span', {}, title)))),
    factoryReadingTable(), factory.delta ? jsonDetails('Delta względem poprzedniego zestawu', factory.delta) : null,
    factory.result ? jsonDetails('Pełny odczyt i potwierdzenie brokera', factory.result) : null,
    note('Tożsamość obiektu pozostaje stała; digest treści i wersja profilu określają konkretny odczyt. Brak danych pozostaje UNKNOWN. Położenie w 3D nie tworzy kontraktu.'));
}
function renderFactoryRead() {
  const heads = factory.heads.map(value => [value.identity_ref, `${value.identity_ref} · ${value.kind} · #${value.sequence ?? '—'}`]);
  return el('div', {class: 'cd-grid'}, el('div', {}, section('Obiekt i reguły jego odczytu',
    actions(button('Przykład źródła', () => factoryExample('out'), {id: 'cd-factory-example-source'}), button('Przykład odbiorcy', () => factoryExample('in'), {id: 'cd-factory-example-target'})),
    field('Stała tożsamość obiektu', input('factory-identity', 'urn:example:duration:source'), 'Adres logiczny, który pozostaje ten sam po zmianie wartości.'),
    field('Adapter odczytu', select('factory-kind', [['json_value', 'Wartość JSON'], ['document', 'Dokument: tekst lub {text, media_type}'], ['catalog_node', 'Jawny rekord katalogu']], 'json_value')),
    field('Odczytywany obiekt — JSON', area('factory-value', pretty({amount: 4}), 4, {class: 'cd-code'})),
    field('Wersjonowany profil — JSON', area('factory-profile', pretty(factoryProfile()), 7, {class: 'cd-code'}), 'Puste pole wybiera profil domyślny: 14 ról, bez dopowiadania parametrów i portów.'),
    el('details', {}, el('summary', {}, 'Kontekst, źródła i deklarowane osie 9D'), field('Kontekst — JSON', area('factory-context', pretty({name: 'Źródło czasu'}), 4, {class: 'cd-code'}))),
    actions(button('Odczytaj obiekt', factoryObserve, {id: 'cd-factory-observe', class: 'primary'}), button('Eksportuj zestaw odczytów', () => download('lion-artifact-readings.json', factory.readings), {disabled: !factory.readings.length}))),
    section('Dziennik powtarzalnych odczytów', field('Ostatni odczyt tożsamości', select('factory-head', [['', 'Wybierz zachowany obiekt…'], ...heads], '')),
      actions(button('Odśwież dziennik', async () => { await factoryHeads(); render(); status('Wczytano głowy trwałego dziennika.'); }, {'data-window-control':'refresh',id: 'cd-factory-heads-refresh'}), button('Wczytaj głowę i historię', factoryLoadHead, {id: 'cd-factory-head-load'})),
      factory.history ? jsonDetails('Historia wybranej tożsamości', factory.history) : null,
      note('Dziennik przechowuje odczyty i ich następstwo. Wczytanie głowy nie ponawia obserwacji zewnętrznego źródła.')),
    section('Samoopis rzeczywistego kodu Studio', field('Katalog źródeł (puste = uruchomione Studio)', input('factory-self-root', '', 'text', {placeholder: 'Ścieżka do katalogu 0!n'})),
      el('div', {class: 'cd-two'}, field('Źródło', select('factory-self-mode', [['filesystem', 'Bieżące pliki'], ['git', 'Przypięte drzewo Git'], ['auto', 'Automatycznie']], 'filesystem')), field('Limit plików', input('factory-self-limit', 2000, 'number', {min: 1, max: 20000}))),
      field('Ref Git', input('factory-self-ref', 'HEAD')), button('Odczytaj budowę Studio', factorySelfRead, {id: 'cd-factory-self-read'}),
      factory.self ? jsonDetails('Pokrycie, wektor źródeł i composition root', {coverage: factory.self.coverage, source_vector: factory.self.source_vector, composition_root: factory.self.composition_root, diagnostics: factory.self.diagnostics}) : null,
      factory.self?.project ? actions(button('Otwórz samoopis w 3D z powrotem', () => factoryOpen(factory.self.project), {id: 'cd-factory-self-open'}), button('Eksportuj samoopis', () => download('lion-studio-self-reading.json', factory.self))) : null,
      note('Analiza składniowa odczytuje pliki i referencje. Import w Pythonie nie dowodzi uruchomionego połączenia.'))), factoryOverview());
}
async function factorySelfRead() {
  const form = draft(), maxFiles = Number(form['factory-self-limit']);
  if (!Number.isInteger(maxFiles) || maxFiles < 1 || maxFiles > 20000) throw new Error('Limit plików musi być liczbą całkowitą 1..20000.');
  factory.self = await api('/api/artifacts/self/read', {source_mode: form['factory-self-mode'], ref: form['factory-self-ref'] || 'HEAD', max_files: maxFiles, ...(String(form['factory-self-root'] || '').trim() ? {root: form['factory-self-root'].trim()} : {})});
  render(); status(`Samoopis: ${factory.self.project?.artifacts?.length ?? 0} artefaktów · pokrycie ${typeof factory.self.coverage === 'string' ? factory.self.coverage : factory.self.coverage?.status || factory.self.coverage?.state || 'sprawdź raport'}.`);
}
function factoryPorts(direction) {
  return (factory.project?.artifacts || []).flatMap(artifact => (artifact.tiles || []).flatMap(tile => (tile.ports || []).filter(port => [direction, 'inout'].includes(port.direction)).map(port => ({artifact, tile, port, key: JSON.stringify([artifact.id, tile.id, port.id])}))));
}
function factoryAddFlow() {
  const form = draft(), source = factoryPorts('out').find(value => value.key === form['factory-flow-source']), target = factoryPorts('in').find(value => value.key === form['factory-flow-target']);
  if (!source || !target) throw new Error('Wybierz jawny port wyjściowy i wejściowy z projekcji.');
  const contract = String(form['factory-flow-contract'] || '').trim(); if (!contract) throw new Error('Relacja wymaga jawnego odniesienia do kontraktu.');
  const relations = factoryJSON('factory-relations', []); if (!Array.isArray(relations)) throw new Error('Relacje muszą być tablicą JSON.');
  let index = relations.length + 1; while (relations.some(value => value.id === 'reading-flow-' + index)) index += 1;
  const endpoint = value => ({artifact_id: value.artifact.id, tile_id: value.tile.id, port_id: value.port.id});
  relations.push({id: 'reading-flow-' + index, name: source.artifact.name + ' → ' + target.artifact.name, kind: 'dataflow', source: endpoint(source), target: endpoint(target), source_revision: source.artifact.revision, target_revision: target.artifact.revision, contract_ref: contract, bindings: [{source_parameter: source.port.parameter, target_parameter: target.port.parameter, transform: 'identity'}], gate: {op: 'all', args: []}, metadata: {qualification: 'EXPLICIT_DESIGN_RELATION'}});
  form['factory-relations'] = pretty(relations); factory.project = null; factory.process = null; render(); status('Dodano jawną relację. Przebuduj projekcję, aby sprawdzić typy i kontrakt.');
}
function factorySelectedProject() {
  const source = draft()['factory-process-source'];
  const project = source === 'scene' ? snapshot().project : source === 'self' ? factory.self?.project : factory.project;
  if (!project) throw new Error('Brak projektu z wybranego źródła. Najpierw wykonaj odczyt lub projekcję.');
  return project;
}
function renderFactoryProcess() {
  const ports = direction => factoryPorts(direction).map(value => [value.key, `${value.artifact.name} / ${value.tile.face} / ${value.port.id} · ${value.port.type} ${value.port.unit}`]);
  return el('div', {class: 'cd-grid'}, el('div', {}, section('Projekcja odczytów i jawne relacje',
    field('Relacje Studio v2 — tablica JSON', area('factory-relations', '[]', 7, {class: 'cd-code'})),
    actions(button('Zbuduj / sprawdź projekcję', async () => { await factoryProject(); render(); status(`Projekcja: ${factory.project.artifacts.length} artefaktów · ${factory.project.relations.length} relacji.`); }, {id: 'cd-factory-project', class: 'primary'}),
      button('Otwórz projekcję w 3D z powrotem', () => factoryOpen(factory.project), {disabled: !factory.project, id: 'cd-factory-project-open'}),
      button('Dodaj / aktualizuj w bieżącym modelu', factoryMerge, {disabled: !factory.project, id: 'cd-factory-project-merge'})),
    factory.project ? jsonDetails('Projekt i pochodzenie odczytów', factory.project) : null,
    el('details', {class: 'cd-design-objects', open: !!factory.project}, el('summary', {}, 'Połącz zadeklarowane porty'),
      field('Port źródłowy out/inout', select('factory-flow-source', [['', 'Wybierz port…'], ...ports('out')], '')),
      field('Port docelowy in/inout', select('factory-flow-target', [['', 'Wybierz port…'], ...ports('in')], '')),
      field('Odniesienie do kontraktu', input('factory-flow-contract', 'urn:example:copy-duration')), button('Dodaj relację identity', factoryAddFlow, {disabled: !factory.project, id: 'cd-factory-flow-add'}),
      note('Relacja pozostaje deklaracją. Kompilator sprawdza kierunki, typy, jednostki, rewizje oraz TRUE / FALSE / UNKNOWN bramek.'))),
    section('Kompilacja procesu', field('Model do analizy', select('factory-process-source', [['readings', 'Projekcja odczytów'], ['scene', 'Bieżący model na scenie'], ['self', 'Samoopis Studio']], 'readings')),
      field('Jawne granice sprzężeń — JSON', area('factory-feedback', '{}', 3, {class: 'cd-code'}), 'Mapa relation_id → limit iteracji. Nieograniczone sprzężenie blokuje harmonogram.'),
      button('Skompiluj proces', async () => { factory.process = await api('/api/artifacts/process/compile', {project: factorySelectedProject(), feedback_bounds: factoryJSON('factory-feedback', {})}); render(); status('Proces: ' + factory.process.status + ' · efekt runtime NONE.'); }, {id: 'cd-factory-process-compile'}))),
    el('div', {}, factoryOverview(), factory.process ? resultView(factory.process, 'Harmonogram, blokady i kontrakty') : note('Kompilacja tworzy ograniczony harmonogram. Relacje zawierania, podobieństwa i opisowe nie są poleceniami wykonania.')));
}
async function factoryOpen(project) {
  if (!project) throw new Error('Najpierw zbuduj projekt.');
  const opened = await window.LionStudio.openArchitectureView(clone(project), {preserveReturn: true});
  if (opened !== false) status('Otworzono osobny model. „Wróć do federacji” odtwarza poprzednią scenę i jej historię.');
}
function factoryMerge() {
  const projection = factory.project, project = clone(snapshot().project);
  if (!projection || !project) throw new Error('Brak projekcji lub bieżącego projektu.');
  const byId = new Map(project.artifacts.map(value => [value.id, value])), incoming = new Set(projection.artifacts.map(value => value.id));
  for (const value of projection.artifacts) {
    const old = byId.get(value.id), identity = value.metadata?.artifact_core?.identity_ref;
    if (old && (!identity || old.metadata?.artifact_core?.identity_ref !== identity)) throw new Error('Konflikt tożsamości z artefaktem spoza odczytu: ' + value.id);
    if (value.parent_id && !incoming.has(value.parent_id) && !byId.has(value.parent_id)) throw new Error('Brak jawnego rodzica: ' + value.parent_id);
    const next = clone(value);
    if (old) { next.position = clone(old.position); next.size = old.size; next.revision = old.metadata.artifact_core.reading_id === next.metadata.artifact_core.reading_id ? old.revision : old.revision + 1; if (old.metadata?.view_rotation) next.metadata.view_rotation = clone(old.metadata.view_rotation); }
    if (project.metadata?.catalog_view) Object.assign(next.metadata, {manual_design: true, architecture_catalog_id: project.metadata.catalog_view.catalog_id, catalog_node_id: next.id, navigation_role: 'child'});
    byId.set(next.id, next);
  }
  const relations = new Map(project.relations.map(value => [value.id, value]));
  for (const value of projection.relations) {
    const old = relations.get(value.id);
    if (old && pretty(old) !== pretty(value) && old.metadata?.qualification !== 'EXPLICIT_DESIGN_RELATION') throw new Error('Konflikt z istniejącą relacją: ' + value.id);
    const next = clone(value); for (const side of ['source', 'target']) next[side + '_revision'] = byId.get(next[side]?.artifact_id)?.revision ?? next[side + '_revision'];
    relations.set(value.id, next);
  }
  project.artifacts = [...byId.values()]; project.relations = [...relations.values()];
  const types = new Map((project.relation_types || []).map(value => [value.id, value])); for (const value of projection.relation_types || []) if (!types.has(value.id)) types.set(value.id, clone(value)); project.relation_types = [...types.values()];
  if (window.LionStudio.applyRuntimeProjection(project) !== false) status('Wprowadzono cały zestaw do bieżącego modelu. Cofnij przywraca poprzednią wersję.');
}
function renderFactoryEvolution() {
  const proof = factory.evolution, candidate = factory.evolutionCandidate;
  return el('div', {class: 'cd-grid'}, section('Ograniczony eksperyment ewolucyjny',
    note('Bazą jest model aktualnie otwarty na scenie. Każda generacja porównuje kandydata z tymi samymi kryteriami. Odczyt zwrotny w tym panelu jest jawnie symulowany.'),
    field('Źródło kandydata', select('factory-evolution-mode', [['candidate', 'Jawny projekt JSON · jedna generacja'], ['algorithm', 'Konfiguracja algorytmu · 1–4 generacje']], 'candidate', {onchange: render})),
    actions(button('Wczytaj bieżący model do edytora', () => { draft()['factory-candidate'] = pretty(snapshot().project); render(); status('Wczytano kopię modelu. Zmień ją jawnie przed eksperymentem.'); }, {id: 'cd-factory-candidate-load'}),
      button('Wczytaj konfigurację z „Algorytmy”', () => { if (!D.algorithm && !D.drafts.algorithms) throw new Error('Najpierw przygotuj konfigurację w zakładce Algorytmy.'); draft()['factory-evolution-algorithm'] = pretty(readAlgorithm()); draft()['factory-evolution-mode'] = 'algorithm'; render(); })),
    draft()['factory-evolution-mode'] === 'algorithm' ? field('Algorytm — JSON', area('factory-evolution-algorithm', pretty({name: 'Transformacja parametrów', rules: [], iterations: 1}), 7, {class: 'cd-code'})) : field('Projekt kandydata — JSON', area('factory-candidate', '', 8, {class: 'cd-code', placeholder: 'Wczytaj bieżący model, a następnie zmień jego definicję.'})),
    field('Przypięte kryteria — JSON', area('factory-criteria', pretty([{id: 'valid', kind: 'valid_model', scope: {}}]), 4, {class: 'cd-code'}), 'Domyślne kryterium sprawdza poprawność modelu. Kryteria domenowe dodaj jawnie; ważność składni nie potwierdza użyteczności.'),
    field('Limit generacji (algorytm)', input('factory-generations', 1, 'number', {min: 1, max: 4})),
    actions(button('Przeprowadź eksperyment', factoryEvolve, {id: 'cd-factory-evolve', class: 'primary'}), button('Zastosuj sprawdzony kandydat do modelu', factoryApplyEvolution, {id: 'cd-factory-evolution-apply', disabled: !candidate})),
    note('Wynik pozostaje CANDIDATE. Jawne zastosowanie zmienia model z historią Cofnij. Zmiana kodu wymaga osobnego planu i bindingu w niezależnym brokerze.')),
    section('Dowód, falsyfikatory i ponowny odczyt', proof ? el('div', {},
      el('div', {class: 'cd-plan-state'}, runtimeBadge(proof.status), code(proof.formalization_status), code('runtime_effect=' + proof.runtime_effect)),
      el('dl', {class: 'cd-facts'}, ...[['Ukończone generacje', proof.completed_generations ?? 0], ['Digest kryteriów', proof.criteria_digest], ['Digest dowodu', proof.proof_digest], ['Źródło readback', proof.readback_mode === 'simulated' ? 'SYNTHETIC_READBACK' : proof.readback_mode]].map(([label, value]) => el('div', {}, el('dt', {}, label), el('dd', {}, code(value))))),
      jsonDetails('Pełny eksperyment i kontrprzykłady', proof), actions(button('Eksportuj dowód', () => download('lion-artifact-evolution.json', proof))),
      candidate ? jsonDetails('Wybrany projekt kandydata', candidate) : note('Brak sprawdzonego kandydata do zastosowania. Zobacz blokady i kontrprzykłady.')) : note('Skończony eksperyment zwróci generacje, plan, kryteria i odczyt zwrotny. Panel nie uruchamia pętli w tle.')));
}
async function factoryEvolve() {
  const form = draft(), base = clone(snapshot().project); if (!base) throw new Error('Otwórz model bazowy na scenie.');
  const criteria = factoryJSON('factory-criteria', []), algorithm = form['factory-evolution-mode'] === 'algorithm', limit = Number(form['factory-generations']);
  if (algorithm && (!Number.isInteger(limit) || limit < 1 || limit > 4)) throw new Error('W panelu wybierz limit 1..4 generacje.');
  const request = {base_project: base, criteria, generation_limit: algorithm ? limit : 1, readback_mode: 'simulated'};
  if (algorithm) request.algorithm = factoryJSON('factory-evolution-algorithm', {});
  else { const candidate = factoryJSON('factory-candidate', null); if (!candidate) throw new Error('Wczytaj i przygotuj jawny projekt kandydata.'); request.generations = [{candidates: [{id: 'manual', project: candidate}]}]; }
  factory.evolutionCandidate = null; factory.evolutionBase = pretty(base);
  factory.evolution = await api('/api/artifacts/evolve', request);
  const result = factory.evolution;
  if (result.completed_generations > 0 && result.final_project_digest) factory.evolutionCandidate = clone(result.projects?.[result.final_project_digest]);
  render(); status(`Eksperyment: ${result.status} · ${result.completed_generations ?? 0} generacji · readback SYNTHETIC_READBACK · efekt NONE.`);
}
function factoryApplyEvolution() {
  if (!factory.evolutionCandidate) throw new Error('Brak kandydata z ukończonym odczytem zwrotnym.');
  if (pretty(snapshot().project) !== factory.evolutionBase) throw new Error('STALE: model bazowy zmienił się od eksperymentu. Przeprowadź eksperyment ponownie.');
  if (window.LionStudio.applyRuntimeProjection(clone(factory.evolutionCandidate)) !== false) { factory.evolutionCandidate = null; render(); status('Zastosowano kandydata w modelu; Cofnij przywraca bazę. Kod i runtime wymagają osobnego planu brokera.'); }
}
function renderFactory() {
  $('#cd-body').dataset.lionFactoryMode=factory.mode;
  $('#cd-body').replaceChildren(el('nav', {class: 'cd-factory-nav', 'aria-label': 'Etapy fabryki'}, ...[['read', '1 · Odczyty i samoopis'], ['process', '2 · Relacje i proces'], ['evolution', '3 · Ewolucja']].map(([key, label]) => button(label, () => { factory.mode = key; render(); }, {'data-factory-mode': key, 'aria-pressed': factory.mode === key}))),
    factory.mode === 'evolution' ? renderFactoryEvolution() : factory.mode === 'process' ? renderFactoryProcess() : renderFactoryRead());
}
const runtimeTabs = new Set(['communication', 'session', 'missions', 'fleet', 'models', 'lpcl', 'conversations', 'runtime']);
const runtimeItems = name => Array.isArray(D.runtimeSnapshot?.[name]) ? D.runtimeSnapshot[name] : [];
const runtimeCapability = name => D.runtimeStatus?.capabilities?.[name] === true;
const runtimeIdentity = item => item?.mission_id || item?.worker_id || item?.logical_id || item?.drone_id || item?.pod_uid || item?.pod_name || item?.conversation_id || item?.id || item?.name || '';
const runtimeLabel = item => item?.name || item?.title || item?.mission_title || item?.mission_name || item?.pod_name || runtimeIdentity(item) || 'Bez nazwy';
const runtimeState = item => item?.status || item?.state || item?.execution_state || (typeof item?.ready === 'boolean' ? item.ready ? 'READY' : 'NOT_READY' : 'UNKNOWN');
function runtimeBadge(value = 'UNKNOWN') {
  const state = String(value || 'UNKNOWN');
  return el('span', {class: 'cd-badge', 'data-state': state}, state);
}
function runtimeBanner() {
  const value = D.runtimeStatus, services = value?.services || {}, configured = value?.configured === true;
  return el('div', {class: 'cd-runtime-banner'}, el('div', {class: 'cd-runtime-services'},
    ...[['mission_control', 'Mission Control'], ['gateway', 'Broker / modele'], ['local_model', 'Modele lokalne']].map(([key, title]) => el('span', {}, title, runtimeBadge(services[key]?.status || (configured ? 'UNKNOWN' : 'NOT_CONFIGURED'))))),
    actions(button('Odśwież runtime', async () => { await refreshRuntime(); render(); },{'data-window-control':'refresh'}), button('Ustaw połączenie', () => changeTab('runtime'))),
    note('CONNECTED opisuje dostępność usługi HTTP. Nie potwierdza przyjęcia pytania, transportu ani odpowiedzi SaaS.'),
    D.runtimeAt ? el('small', {}, `Odczyt Studio: ${new Date(D.runtimeAt).toLocaleTimeString('pl-PL')} · dane nie odświeżają się po zamknięciu pokładu.`) : null,
    D.runtimeError ? el('p', {class: 'cd-inline-error'}, D.runtimeError) : null,
    D.runtimeSnapshot?.errors && Object.keys(D.runtimeSnapshot.errors).length ? jsonDetails('Niepełny odczyt źródeł runtime', D.runtimeSnapshot.errors) : null);
}
function safePanelUrl(value) {
  try { const url = new URL(value); return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : null; } catch { return null; }
}
function panelLinks() {
  const panels = D.runtimeSnapshot?.panels || D.runtimeStatus?.panels || [];
  return el('div', {class: 'cd-panel-links'}, ...panels.filter(panel => safePanelUrl(panel.url)).map(panel => el('a', {href: safePanelUrl(panel.url), target: '_blank', rel: 'noopener noreferrer'}, el('span', {}, panel.title || panel.id), el('small', {}, panel.status || 'Panel źródłowy'), el('span', {'aria-hidden': true}, '↗'))));
}
async function refreshRuntime(missionId = D.selectedMission) {
  const suffix = missionId ? '?mission_id=' + encodeURIComponent(missionId) : '';
  const [state, data] = await Promise.allSettled([api('/api/runtime/status?refresh=1'), api('/api/runtime/snapshot' + suffix)]);
  D.runtimeError = null;
  if (state.status === 'fulfilled') D.runtimeStatus = state.value;
  else { D.runtimeStatus = null; D.runtimeError = state.reason?.message || 'Nie udało się odczytać stanu runtime.'; }
  if (data.status === 'fulfilled') {
    D.runtimeSnapshot = data.value; D.runtimeAt = Date.now();
    D.selectedMission = data.value.focus_mission_id || missionId || '';
  } else {
    // A failed observation must not keep old fleet rows looking current.
    D.runtimeSnapshot = null; D.runtimeAt = null;
    D.runtimeError = [D.runtimeError, data.reason?.message || 'Nie udało się pobrać migawki.'].filter(Boolean).join(' ');
  }
}
function rejectedBeforeSubmission(leg) {
  const observation = leg?.submission_observation;
  return leg?.status === 'REJECTED_BEFORE_SUBMISSION' || (observation?.outcome === 'REJECTED_BEFORE_QUESTION_SUBMISSION' && observation.question_submitted === false);
}
function communicationNeedsObservation(value) {
  if (!value || !Array.isArray(value.legs) || !value.legs.length) return true;
  const terminal = new Set(['COMPLETED', 'FAILED', 'NO_FINAL_TEXT', 'NOT_CONFIGURED', 'RUNTIME_BINDING_CHANGED_NO_RESEND', 'UNAVAILABLE', 'INVALID', 'BLOCKED', 'REJECTED_BEFORE_SUBMISSION', 'PRE_DISPATCH_BLOCKED']);
  return value.legs.some(leg => !rejectedBeforeSubmission(leg) && !terminal.has(leg.status));
}
function rejectionBanner(value, scope) {
  if (!value) return null;
  const rejected = (value.legs || []).filter(rejectedBeforeSubmission);
  if (!rejected.length) return null;
  return el('section', {class: 'cd-submission-rejection', role: 'alert', id: 'cd-' + scope + '-submission-rejection'},
    el('h3', {}, rejected.length < (value.legs || []).length ? 'Część gałęzi została odrzucona przed wysłaniem pytania do SaaS' : 'Pytanie nie zostało wysłane do SaaS'),
    note('Ta ocena dotyczy wyłącznie odrzuconych gałęzi wymienionych poniżej. Dla każdej z nich broker potwierdził zatrzymanie przed przyjęciem pytania; nie wykonano jej transportu do SaaS i nie uzyskano jej odpowiedzi. Pozostałe gałęzie mają osobne stany i wyniki. Zielony stan CONNECTED usług lokalnych nie zmienia wyniku odrzuconej gałęzi.'),
    ...rejected.map(leg => el('div', {class: 'cd-submission-rejection-leg'},
      el('strong', {}, leg.leg_id),
      el('dl', {class: 'cd-facts'}, ...[
        ['Stan historycznego zapisu', leg.status],
        ['Etap zatrzymania', leg.submission_observation?.stage || 'NOT_REPORTED'],
        ['Kod', leg.submission_observation?.code || 'REJECTED_BEFORE_SUBMISSION'],
        ['Efekt', 'question_submitted=false · brak wysłania pytania do SaaS'],
        ['Dalsze działanie', leg.submission_observation?.retry_policy || 'NEW_EXPLICIT_PLAN_AFTER_ADAPTER_UPGRADE']
      ].map(([label, fact]) => el('div', {}, el('dt', {}, label), el('dd', {}, code(fact))))),
      jsonDetails('Dowód zatrzymania i źródło oceny', leg.submission_observation || {status: leg.status, qualification: 'EXPLICIT_BROKER_REJECTION_STATUS'}, true))),
    typeof value.request_summary?.message === 'string' && value.request_summary.message.trim() ? button('Przenieś zadanie do nowego szkicu', () => copyRejectedTask(value, scope), {id: 'cd-' + scope + '-rejection-copy'}) : note('Brak treści oryginalnego zadania w odczycie. Otwórz jego zapis w Historii; nie rekonstruuj go z komunikatu błędu.'),
    note('Archiwalny zapis pozostaje zachowany. Przeniesienie tworzy wyłącznie szkic; nowy plan i jego wysłanie wymagają osobnych kliknięć po aktualizacji adaptera.'));
}
function copyRejectedTask(value, scope) {
  const current = scope === 'model-saas' ? modelSaas.run : communication.run;
  if (current !== value || !(value.legs || []).some(rejectedBeforeSubmission) || typeof value.request_summary?.message !== 'string' || !value.request_summary.message.trim()) throw new Error('Brak potwierdzonego źródłowego zadania do przeniesienia. Odczytaj jego zapis ponownie.');
  const language = ['auto', 'pl', 'en'].includes(value.request_summary.output_language) ? value.request_summary.output_language : 'auto';
  if (scope === 'model-saas') {
    D.drafts.models ||= {};
    Object.assign(D.drafts.models, {'model-provider': 'saas', 'model-message': value.request_summary.message, 'model-language': language,
      'model-saas-context': '{}', 'model-saas-selection': false, 'model-saas-conversation': ''});
    D.modelProviderExplicit = true; invalidateModelSaas();
  } else {
    D.drafts.communication ||= {};
    Object.assign(D.drafts.communication, {'communication-message': value.request_summary.message, 'communication-language': language});
    invalidateCommunication();
  }
  render(); configureObservation(); status('Przeniesiono dokładną treść i język do nowego szkicu. Zapis źródłowy pozostaje zachowany. Sprawdź kontekst i odbiorców, przygotuj nowy plan i wyślij go osobno.');
}
function configureObservation() {
  clearInterval(runtimeTimer); runtimeTimer = null;
  clearInterval(conversationTimer); conversationTimer = null;
  clearInterval(communicationTimer); communicationTimer = null;
  clearInterval(modelSaasTimer); modelSaasTimer = null;
  if (D.open && D.tab === 'models' && D.drafts.models?.['model-provider'] === 'saas' && modelSaas.requestId && modelSaas.polling && communicationNeedsObservation(modelSaas.run)) modelSaasTimer = setInterval(() => {
    if (document.hidden || D.busy) return;
    run(async () => { await observeModelSaas(); if (D.open && D.tab === 'models') render(); });
  }, 3000);
  if (D.open && D.tab === 'communication' && communication.requestId && communication.run && communication.polling && communicationNeedsObservation(communication.run)) communicationTimer = setInterval(() => {
    if (document.hidden || D.busy) return;
    run(async () => { await observeCommunication(); if (D.open && D.tab === 'communication') render(); });
  }, 3000);
  if (D.open && D.tab === 'conversations' && conversations.id && conversations.polling) conversationTimer = setInterval(() => {
    if (document.hidden || D.busy) return;
    run(async () => { await observeCanonicalConversation(); if (D.open && D.tab === 'conversations') render(); });
  }, 3000);
  if (D.open && D.observing) runtimeTimer = setInterval(() => {
    if (document.hidden || D.busy || !runtimeTabs.has(D.tab)) return;
    run(async () => { await refreshRuntime(); render(); });
  }, 10000);
}
function missionPicker() {
  const missions = runtimeItems('missions');
  return field('Misja w runtime', el('select', {id: 'cd-runtime-mission', value: D.selectedMission, onchange: event => run(async () => { D.selectedMission = event.target.value; D.selectedWorker = ''; await refreshRuntime(D.selectedMission); render(); })},
    el('option', {value: ''}, missions.length ? 'Domyślna misja runtime' : 'Brak odczytanych misji'),
    ...missions.map(item => el('option', {value: runtimeIdentity(item), selected: String(runtimeIdentity(item)) === String(D.selectedMission)}, `${runtimeLabel(item)} · ${runtimeState(item)}`))));
}
function runtimeTable(records, columns, onSelect, selectedId = '') {
  if (!records.length) return el('div', {class: 'cd-empty-runtime'}, el('strong', {}, 'Brak danych w tej migawce'), note('Sprawdź połączenie i wybraną misję. Studio pokaże obiekty zwrócone przez runtime.'));
  const shown = records.slice(0, 50);
  return el('div', {class: 'cd-table-wrap'}, el('table', {class: 'cd-runtime-table'},
    el('thead', {}, el('tr', {}, ...columns.map(([label]) => el('th', {scope: 'col'}, label)))),
    el('tbody', {}, ...shown.map(item => el('tr', {class: String(runtimeIdentity(item)) === String(selectedId) ? 'cd-selected' : ''}, ...columns.map(([, value], index) => el('td', {}, index === 0 && onSelect ? button(value(item) || 'Bez identyfikatora', () => onSelect(item)) : value(item) ?? 'UNKNOWN')))))),
    records.length > shown.length ? note(`Pokazano ${shown.length} z ${records.length} rekordów. Pełne dane znajdują się w migawce JSON.`) : null);
}
function runtimeMetrics(mission) {
  const logical = Array.isArray(mission?.logical) ? mission.logical : [], workers = Array.isArray(mission?.workers) ? mission.workers : [], phases = Array.isArray(mission?.phases) ? mission.phases : [];
  return el('div', {class: 'cd-metrics'}, ...[[runtimeItems('missions').length, 'Odczytane misje'], [logical.length, 'Drony logiczne'], [workers.length, 'Workery'], [phases.length, 'Fazy misji']].map(([count, title]) => el('div', {}, el('strong', {}, count), el('span', {}, title))));
}
function renderRuntimeMissions() {
  const data = D.runtimeSnapshot, mission = data?.mission;
  $('#cd-body').replaceChildren(runtimeBanner(), el('div', {class: 'cd-grid'},
    section('Mission Control LION', missionPicker(), runtimeMetrics(mission),
      runtimeTable(runtimeItems('missions'), [['Misja', runtimeLabel], ['Stan', runtimeState], ['Tożsamość', runtimeIdentity]], async item => { D.selectedMission = runtimeIdentity(item); await refreshRuntime(D.selectedMission); render(); }, D.selectedMission),
      actions(button('Pokaż flotę misji', () => changeTab('fleet')), button('Otwórz LPCL Panel', () => changeTab('lpcl'))),
      note('Rejestracja programu odbywa się w LPCL Panel. Stan misji i floty pochodzi z podłączonego Mission Control.')),
    section('Misja, fazy i dowody', mission ? el('div', {}, el('div', {class: 'cd-plan-state'}, el('strong', {}, runtimeLabel(mission)), runtimeBadge(runtimeState(mission))), phaseView(mission.phases), jsonDetails('Dokładna migawka misji', mission)) : note(data?.status || 'Połącz Mission Control, aby odczytać misje.'),
      panelLinks(), D.results.submit ? resultView(D.results.submit, 'Rejestracja LPCL') : null,
      data ? jsonDetails('Stan źródeł i pochodzenie', {schema: data.schema, status: data.status, services: data.services, observed_at: data.observed_at, source_refs: data.source_refs, errors: data.errors, warnings: data.warnings}) : null)));
}
function fleetRecords() {
  const mission = D.runtimeSnapshot?.mission || {};
  return [...(Array.isArray(mission.logical) ? mission.logical : []).map(value => ({...value, studio_fleet_kind: 'logical_drone'})), ...(Array.isArray(mission.workers) ? mission.workers : []).map(value => ({...value, studio_fleet_kind: 'worker'}))];
}
function renderFleet() {
  const all = fleetRecords(), form = draft();
  const query = String(form['fleet-query'] || '').trim().toLowerCase(), kind = form['fleet-kind'] || '';
  const shown = all.filter(item => (!kind || item.studio_fleet_kind === kind) && (!query || `${runtimeLabel(item)} ${runtimeIdentity(item)} ${item.role || ''} ${runtimeState(item)}`.toLowerCase().includes(query)));
  const selected = all.find(item => runtimeIdentity(item) === D.selectedWorker);
  $('#cd-body').replaceChildren(runtimeBanner(), el('div', {class: 'cd-grid'}, section('Drony logiczne i workery', missionPicker(), runtimeMetrics(D.runtimeSnapshot?.mission),
    el('div', {class: 'cd-two'}, field('Filtr nazwy, ID, roli lub stanu', input('fleet-query', '', 'search', {oninput: event => { draft()['fleet-query'] = event.target.value; }})), field('Rodzaj obiektu', select('fleet-kind', [['', 'Wszystkie'], ['logical_drone', 'Drony logiczne'], ['worker', 'Workery']], '', {onchange: renderFleet}))),
    actions(button('Zastosuj filtr', renderFleet), button('Wstaw flotę jako artefakty 3D', projectFleet, {class: 'primary', id: 'cd-fleet-project', disabled: !snapshot().project || !all.length})),
    el('details', {class: 'cd-design-objects'}, el('summary', {}, 'Zaprojektuj nowego wykonawcę w modelu'), field('Nazwa projektowanego obiektu', input('fleet-artifact-name', '')),
      actions(button('Nowy dron logiczny', () => createFleetArtifact('logical_drone'), {id: 'cd-create-logical-drone', disabled: !snapshot().project}), button('Nowy worker', () => createFleetArtifact('worker'), {id: 'cd-create-worker', disabled: !snapshot().project})),
      note('Nowy obiekt otrzyma kontrakt i porty w modelu. Powołanie procesu wykonawczego pozostaje operacją Mission Control.')),
    runtimeTable(shown, [['Obiekt', runtimeLabel], ['Rodzaj', item => item.studio_fleet_kind === 'worker' ? 'Worker' : 'Dron logiczny'], ['Rola', item => item.role || item.capability || item.type], ['Stan', runtimeState]], item => { D.selectedWorker = runtimeIdentity(item); renderFleet(); }, D.selectedWorker),
    note('Projekcja zachowuje identyfikatory runtime, stan i źródło obserwacji. Pozycja w scenie służy organizacji modelu.')),
    section('Kontrakt wykonawcy', selected ? jsonDetails(runtimeLabel(selected), selected, true) : note('Wybierz drona lub workera, aby obejrzeć jego kontrakt, przydział i aktualną obserwację.'),
      D.results.fleet ? jsonDetails('Wynik projekcji', D.results.fleet.summary || D.results.fleet) : null,
      actions(button('Eksportuj migawkę floty', () => download('lion-runtime-fleet.json', {mission_id: D.selectedMission, observed_at: D.runtimeAt, logical: D.runtimeSnapshot?.mission?.logical || [], workers: D.runtimeSnapshot?.mission?.workers || []}), {disabled: !D.runtimeSnapshot})),
      panelLinks())));
}
async function projectFleet() {
  const response = await api('/api/runtime/fleet/project', {project: snapshot().project, mission_id: D.selectedMission || undefined});
  const accept = window.LionStudio?.applyRuntimeProjection || window.LionStudio?.openArchitectureView;
  if (!accept || !response.project) throw new Error('Brak funkcji importu projekcji floty. Odśwież aplikację po aktualizacji.');
  const accepted = await accept(response.project);
  if (accepted === false) { status('Import projekcji anulowany.'); return; }
  D.results.fleet = response; render(); status('Wstawiono rzeczywiście odczytaną flotę do modelu 3D. Zapisz projekt, aby zachować projekcję.');
}
async function createFleetArtifact(kind) {
  const response = await api('/api/runtime/artifacts', {project: snapshot().project, kind, name: String(draft()['fleet-artifact-name'] || '').trim() || undefined});
  const accept = window.LionStudio?.applyRuntimeProjection || window.LionStudio?.openArchitectureView;
  if (!accept || !response.project) throw new Error('Brak funkcji importu artefaktu. Odśwież aplikację po aktualizacji.');
  const accepted = await accept(response.project); if (accepted === false) { status('Dodanie obiektu anulowane.'); return; }
  D.results.fleet = response; render(); status('Dodano projekt wykonawcy z kontraktem do sceny. Obiekt ma stan projektowy; zapisz model, aby go zachować.');
}
function modelAnswer(value) {
  const text = [value, value?.result].flatMap(result => [result?.response, result?.reply, result?.answer, result?.text, result?.message?.content]).find(item => typeof item === 'string');
  return text ? el('div', {class: 'cd-model-answer'}, text) : null;
}
function modelChannelOrigin(form = D.drafts.models || {}) {
  const provider = form['model-provider'] === 'local_model' ? 'local_model' : 'gateway';
  return D.runtimeStatus?.configuration?.[provider + '_url'] || D.runtimeStatus?.services?.[provider]?.url || '';
}
function modelChannelKey(form = D.drafts.models || {}) {
  const provider = form['model-provider'] === 'local_model' ? 'local_model' : 'gateway';
  return provider + ':' + (modelChannelOrigin(form) || 'UNOBSERVED_ORIGIN') + ':' + (D.runtimeStatus?.configuration?.binding_digest || 'UNOBSERVED_BINDING') + (provider === 'local_model' ? ':' + (form['model-id'] || 'UNKNOWN') : '');
}
function activeModelChannel(form = D.drafts.models || {}) {
  return modelChannels[modelChannelKey(form)] ||= {history: [], result: null};
}
function invalidateModelSaas() {
  modelSaas.plan = null; modelSaas.planInput = null;
  const execute = $('#cd-model-saas-execute'); if (execute) execute.disabled = true;
  const hint = $('#cd-model-saas-plan-hint'); if (hint) hint.textContent = 'Odbiorca, wiadomość lub kontekst zmieniły się. Przygotuj nowy plan przed wysłaniem.';
}
function editModelForm(key, value) { D.drafts.models[key] = value; invalidateModelSaas(); }
function modelDestination(provider) {
  const saas = provider === 'saas', direct = provider === 'local_model';
  return el('div', {class: 'cd-model-destination', id: 'cd-model-destination', 'data-recipient': saas ? 'SAAS' : direct ? 'LOCAL' : 'GATEWAY_CONFIGURED'},
    el('div', {}, el('span', {}, 'ODBIORCA'), el('strong', {}, saas ? 'ChatGPT SaaS' : direct ? 'Model lokalny · ' + (D.drafts.models?.['model-id'] || 'wybierz ID') : 'Model skonfigurowany w gatewayu')),
    el('div', {}, el('span', {}, 'TRANSPORT'), el('strong', {}, saas ? 'Broker → rozmowa kanoniczna SAAS → własna przeglądarka' : direct ? 'Broker → lokalne API /v1/chat/completions' : 'Gateway /api/chat · konfiguracja upstream')),
    note(saas ? 'Wybór odbiorcy niczego nie wysyła. Przygotuj plan, sprawdź jego treść i wyślij go osobnym przyciskiem.' : direct ? 'Jawne ID pochodzi z listy lokalnego serwera; tożsamość odpowiedzi wymaga osobnego potwierdzenia upstream.' : 'Ten kanał nie wybiera ChatGPT SaaS. Do SaaS wybierz odbiorcę „ChatGPT SaaS przez broker”.'));
}
function modelReceiptView(value) {
  const receipt = value?.runtime_model_receipt;
  if (!receipt) return section('Potwierdzenie wywołania', note('Brak ustrukturyzowanego potwierdzenia tego wywołania. Treść odpowiedzi modelu nie potwierdza jego tożsamości.'));
  const identity = receipt.model_identity || {};
  return section('Potwierdzenie wywołania · źródło i etapy',
    el('dl', {class: 'cd-facts', id: 'cd-model-receipt'}, ...[
      ['Odbiorca żądany', receipt.requested_recipient || receipt.recipient || receipt.provider],
      ['Transport', receipt.transport || receipt.endpoint_path || receipt.endpoint],
      ['Stan', receipt.status || value.status],
      ['Model zgłoszony przez upstream', receipt.upstream_model || identity.value || identity.reported_model || 'UNKNOWN'],
      ['Kwalifikacja tożsamości', receipt.model_identity_qualification || identity.qualification || 'UNKNOWN'],
      ['Źródło tożsamości', receipt.upstream_model_source || identity.source || 'UNKNOWN']
    ].map(([label, fact]) => el('div', {}, el('dt', {}, label), el('dd', {}, code(typeof fact === 'object' ? pretty(fact) : fact))))),
    el('ol', {class: 'cd-delivery-stages', 'aria-label': 'Etapy wywołania modelu'},
      el('li', {}, el('strong', {}, '1 · Żądanie'), el('span', {}, receipt.request_payload_sha256 ? 'Zapisano digest dokładnego żądania HTTP' : 'Brak potwierdzonego digestu żądania')),
      el('li', {}, el('strong', {}, '2 · Inferencja'), el('span', {}, receipt.model_inference_observed === true ? 'Upstream zgłosił wykonanie inferencji' : 'Inferencja nie została osobno potwierdzona')),
      el('li', {}, el('strong', {}, '3 · Wynik'), el('span', {}, value.status === 'COMPLETED' ? 'Odebrano tekst tego wywołania' : 'Brak końcowego tekstu'))),
    note('Samoopis w odpowiedzi, np. nazwa rodziny modelu, pozostaje treścią. Tożsamość powyżej jest wyłącznie zgłoszeniem upstream z podanym źródłem.'),
    jsonDetails('Ustrukturyzowane potwierdzenie i pochodzenie', receipt, true));
}
function readModelSaasInput() {
  const form = D.drafts.models || {}, message = String(form['model-message'] || '');
  if (form['model-provider'] !== 'saas') throw new Error('Wybierz odbiorcę ChatGPT SaaS przez broker.');
  if (!message.trim() || message.length > 4000) throw new Error('Plan SaaS wymaga wiadomości od 1 do 4000 znaków. Tekst pozostaje w formularzu.');
  const additional = JSON.parse(form['model-saas-context'] || '{}');
  if (!additional || typeof additional !== 'object' || Array.isArray(additional)) throw new Error('Kontekst SaaS musi być obiektem JSON.');
  const origin = form['model-saas-selection'] ? communicationSource() : {source: {artifact_id: 'urn:0n:studio:operator', port: 'models'}, context: {}};
  const leg = {leg_id: 'model-saas', kind: 'MODEL', route: 'SAAS'};
  const conversation = String(form['model-saas-conversation'] || '').trim(); if (conversation) leg.conversation_id = conversation;
  return {source: origin.source, message, context: {...additional, ...origin.context}, semantic9d: Object.fromEntries(axes.map(axis => [axis, null])), legs: [leg], aggregation: 'ALL', output_language: form['model-language'] || 'pl'};
}
function rememberModelSaasRequest() {
  try { localStorage.setItem('lion-studio-models-saas-request:' + (window.location?.origin || 'local'), modelSaas.requestId); } catch {}
}
function validModelSaasRun(value, id) {
  return value && value.request_id === id && Array.isArray(value.legs) && value.legs.length === 1 && value.legs[0].kind === 'MODEL' && value.legs[0].route === 'SAAS' && value.legs[0].leg_id === 'model-saas';
}
async function observeModelSaas() {
  const id = modelSaas.requestId, generation = modelSaas.generation;
  if (!id) return false;
  try {
    const value = await api('/api/communication/run?request_id=' + encodeURIComponent(id) + '&refresh=1');
    if (id !== modelSaas.requestId || generation !== modelSaas.generation) return false;
    if (!validModelSaasRun(value, id)) throw new Error('Odczyt nie potwierdza dokładnego żądania MODEL → SAAS. Nie pokazano jego odpowiedzi.');
    modelSaas.run = value; modelSaas.observedAt = Date.now(); modelSaas.error = null; configureObservation(); return true;
  } catch (error) { if (id === modelSaas.requestId && generation === modelSaas.generation) modelSaas.error = error.message || String(error); return false; }
}
async function planModelSaas() {
  const input = readModelSaasInput(), requestId = conversationToken('studio-model-saas');
  const value = await api('/api/communication/plan', {request_id: requestId, ...clone(input)});
  if (pretty(readModelSaasInput()) !== pretty(input)) throw new Error('Formularz lub zaznaczenie zmieniło się podczas planowania. Przygotuj plan SaaS ponownie.');
  const legs = value.plan?.legs || value.legs || [];
  if (value.request_id !== requestId || legs.length !== 1 || legs[0].route !== 'SAAS' || legs[0].kind !== 'MODEL' || legs[0].leg_id !== 'model-saas' || value.plan?.message !== input.message) throw new Error('Broker nie potwierdził dokładnego planu MODEL → SAAS. Niczego nie wysłano.');
  modelSaas.generation++; Object.assign(modelSaas, {requestId, plan: value, planInput: pretty(input), run: null, error: null, observedAt: null, executionAttempted: false});
  rememberModelSaasRequest(); render(); configureObservation(); status('Plan SaaS zapisany bez wysłania. Sprawdź odbiorcę, transport i dokładny prompt.');
}
async function executeModelSaas() {
  const plan = modelSaas.plan;
  if (!plan || modelSaas.planInput !== pretty(readModelSaasInput())) { invalidateModelSaas(); render(); throw new Error('Plan SaaS nie odpowiada bieżącemu odbiorcy, wiadomości lub kontekstowi. Przygotuj go ponownie.'); }
  if (modelSaas.executionAttempted || modelSaas.run?.legs?.some(leg => leg.status !== 'PLANNED')) throw new Error('To żądanie zostało już dopuszczone. Odczytaj stan; nie wysyłaj go ponownie.');
  const id = modelSaas.requestId, generation = modelSaas.generation;
  modelSaas.executionAttempted = true;
  try {
    const value = await api('/api/communication/execute', {request_id: id, plan_digest: plan.plan_digest});
    if (id !== modelSaas.requestId || generation !== modelSaas.generation) return;
    if (!validModelSaasRun(value, id)) throw new Error('Wynik nie potwierdza odbiorcy SaaS tego żądania. Odczytaj stan.');
    modelSaas.run = value; modelSaas.observedAt = Date.now(); modelSaas.error = null;
    render(); configureObservation(); status('Żądanie SaaS: ' + communicationLabel(value.legs[0].status) + '. Przyjęcie, transport i odpowiedź są osobnymi etapami.');
  } catch (error) { await observeModelSaas(); render(); configureObservation(); throw error; }
}
async function transportModelSaas() {
  const value = modelSaas.run, id = modelSaas.requestId, generation = modelSaas.generation, leg = value?.legs?.[0];
  if (!validModelSaasRun(value, id) || rejectedBeforeSubmission(leg) || leg.can_dispatch !== true || !['WAITING_SESSION', 'CANONICAL_QUEUED', 'WAITING_TURN_READY', 'WAITING_TRANSPORT_SLOT'].includes(leg.status)) throw new Error('Brak potwierdzonej możliwości pojedynczego transportu tego żądania. Odczytaj stan.');
  try {
    await api('/api/communication/transport', {request_id: id, plan_digest: value.plan_digest, leg_id: leg.leg_id});
    if (id !== modelSaas.requestId || generation !== modelSaas.generation) return;
    await observeModelSaas(); render(); configureObservation(); status('Odczytano wynik pojedynczego transportu SaaS. Odpowiedź końcowa wymaga osobnego potwierdzenia.');
  } catch (error) { await observeModelSaas(); render(); configureObservation(); throw error; }
}
function modelSaasControls() {
  const form = D.drafts.models, plan = modelSaas.plan, leg = plan?.plan?.legs?.[0], started = modelSaas.executionAttempted || modelSaas.run?.legs?.some(value => value.status !== 'PLANNED');
  return el('div', {},
    el('details', {class: 'cd-json-details'}, el('summary', {}, 'Jawny kontekst SaaS i istniejąca rozmowa'),
      field('Dodatkowy kontekst SaaS · JSON', area('model-saas-context', '{}', 4, {oninput: event => editModelForm('model-saas-context', event.target.value)})),
      el('label', {class: 'cd-observe'}, el('input', {id: 'cd-model-saas-selection', type: 'checkbox', checked: !!form['model-saas-selection'], onchange: event => { editModelForm('model-saas-selection', event.target.checked); renderModels(); }}), el('span', {}, 'Dołącz odwołanie do bieżącego projektu i zaznaczenia')),
      field('ID istniejącej rozmowy SaaS (opcjonalnie)', input('model-saas-conversation', '', 'text', {oninput: event => editModelForm('model-saas-conversation', event.target.value)})),
      note('Domyślnie powstaje osobna rozmowa dla tego żądania. Podanie ID oznacza zamiar wykorzystania jej dotychczasowego kontekstu. Historia LOCAL i gatewayu nie jest dołączana.')),
    actions(button('1 · Przygotuj plan SaaS', planModelSaas, {id: 'cd-model-saas-plan'}), button('2 · Wyślij ten plan do SaaS', executeModelSaas, {id: 'cd-model-saas-execute', class: 'primary', disabled: !plan || started})),
    el('p', {id: 'cd-model-saas-plan-hint', class: 'cd-note'}, plan ? 'Plan przygotowany. Wysłanie dopuszcza dokładnie to żądanie i jego jedną próbę transportu; odpowiedź jest osobnym etapem.' : 'Najpierw przygotuj i sprawdź plan. Wybór SaaS ani odczyt stanu niczego nie wysyłają.'),
    plan ? el('div', {class: 'cd-communication-plan'}, el('h4', {}, 'Plan do ChatGPT SaaS · odbiorca SAAS'), code(plan.request_id), code(plan.plan_digest), el('h4', {}, 'Dokładna wiadomość operatora'), el('pre', {class: 'cd-json'}, plan.plan.message), jsonDetails('Prompt i kontekst, które broker skieruje do SaaS', leg?.compiled_message || plan.plan, true), jsonDetails('Pełny plan z przypięciem runtime', plan)) : null);
}
function exactBrokerRequestId(leg) {
  const dispatch = leg?.dispatch_pins?.request_id, transport = leg?.transport?.request_id;
  if (dispatch && transport && dispatch !== transport) return '';
  const id = dispatch || transport;
  return typeof id === 'string' && /^saas-[A-Za-z0-9-]+$/.test(id) ? id : '';
}
function exactTurnPreparation(leg) {
  const value = leg?.turn_preparation, pins = leg?.dispatch_pins || leg?.transport;
  const fields = ['request_id', 'conversation_id', 'request_message_id', 'binding_epoch', 'lane_id', 'context_digest', 'shared_context_digest', 'projection_digest'];
  return value?.schema === 'lion.canonical-saas-pre-dispatch-refusal/v1' && value.turn_lookup_revision === 'EXACT_REQUEST_TURN_RESOLUTION_V1' &&
    value.stage === 'EXACT_TURN_PREPARATION' && ['WAITING_TURN_READY', 'PRE_DISPATCH_BLOCKED'].includes(value.state) && leg.status === value.state &&
    value.attempt_admitted === false && value.external_send_count === 0 && value.reply_effect === 'NO_SEND_ATTEMPT_ADMITTED' &&
    !!exactBrokerRequestId(leg) && fields.every(key => pins?.[key] !== undefined && value[key] === pins[key]) ? value : null;
}
function noBrowserAttemptObserved(leg) {
  return !!exactTurnPreparation(leg) || (!!exactBrokerRequestId(leg) && leg?.transport?.attempt_admitted === false && leg.transport.external_send_count === 0);
}
function safeDeliveryCode(value) {
  const code = typeof value === 'string' ? value : value?.code;
  return typeof code === 'string' && /^[A-Z][A-Z0-9_]{0,159}$/.test(code) ? code : '';
}
function deliveryObservationView(leg, scope) {
  // Canonical delivery is the final result; an older pump observation cannot
  // replace or visually overrule a nonempty answer already delivered.
  if (rejectedBeforeSubmission(leg) || leg?.status === 'COMPLETED' && typeof leg.answer === 'string' && leg.answer.trim()) return null;
  const preparation = exactTurnPreparation(leg), request = exactBrokerRequestId(leg), relay = leg?.response_relay;
  const states = {
    WAITING_TURN_COMPLETION: 'Oczekiwanie na ukończenie tej tury; odpowiedź SaaS nie została jeszcze potwierdzona.',
    WAITING_EXISTING_CLAIM: 'Oczekiwanie na uzgodnienie istniejącego przydziału brokera.',
    CLAIM_OUTCOME_UNKNOWN: 'Przekazanie wyniku do brokera wymaga uzgodnienia.',
    RESPONSE_OUTCOME_UNKNOWN: 'Przekazanie wyniku do brokera wymaga uzgodnienia.',
    RESPONDED: 'Broker odebrał wynik; trwa oczekiwanie na kanoniczne dostarczenie odpowiedzi.',
    RECONCILIATION_BLOCKED: 'Przekazanie wyniku do brokera wymaga uzgodnienia.'
  };
  const exactRelay = request && relay?.request_id === request && Object.hasOwn(states, relay.status) ? relay : null;
  if (!preparation && !exactRelay) return null;
  return el('div', {class: 'cd-delivery-observations'},
    preparation ? el('section', {id: 'cd-' + scope + '-turn-preparation', class: 'cd-delivery-observation', 'data-delivery-stage': preparation.stage},
      el('h4', {}, preparation.state === 'PRE_DISPATCH_BLOCKED' ? 'Przygotowanie tej tury wymaga naprawy' : 'Gotowość dokładnej tury tego żądania'),
      note(communicationLegLabel(leg)), code(safeDeliveryCode(preparation.code || preparation.error) || 'NOT_REPORTED'),
      note('Nie przyjęto próby wysłania do przeglądarki. Odczyt dotyczy wyłącznie zapisanego żądania ' + request + '.'),
      preparation.state === 'WAITING_TURN_READY' && leg.can_dispatch === true ? note('Możesz kontynuować to samo zapisane żądanie przyciskiem transportu poniżej. Backend ponownie sprawdzi aktualny adapter. Nowy plan ani ponowne wysłanie pytania kanonicznego nie są potrzebne.') : note('Napraw wskazaną zależność i odczytaj stan. Ta blokada nie uprawnia do powtórzenia wysłania.'),
      jsonDetails('Źródłowy odczyt przygotowania i dokładne przypięcie', preparation)) : null,
    exactRelay ? el('section', {id: 'cd-' + scope + '-response-relay', class: 'cd-delivery-observation', 'data-delivery-stage': 'EXACT_RESPONSE_RELAY'},
      el('h4', {}, 'Przekazanie wyniku tej tury do brokera'), runtimeBadge(exactRelay.status), note(states[exactRelay.status]),
      safeDeliveryCode(exactRelay.error) ? el('p', {class: 'cd-inline-error'}, safeDeliveryCode(exactRelay.error)) : null,
      note('Źródło: ustrukturyzowany odczyt mechanizmu przekazania dla ' + request + '. Stan przekazania nie jest odpowiedzią modelu i nie uruchamia nowego wysłania.'),
      jsonDetails('Odczyt tego żądania i digests wyniku', exactRelay)) : null);
}
function communicationLegLabel(leg) {
  if (leg?.status === 'WAITING_TURN_READY' && noBrowserAttemptObserved(leg)) return 'Brak gotowej tury tego żądania; pytanie nie zostało jeszcze wysłane do ChatGPT.';
  return communicationLabel(leg?.status);
}
function saasAcceptanceLabel(leg, fallback) {
  if (rejectedBeforeSubmission(leg)) return fallback;
  const value = leg?.accepted?.state || leg?.accepted?.status;
  return leg?.route === 'SAAS' && ['SAAS_QUEUED', 'CANONICAL_QUEUED'].includes(value) ? value + ' · pytanie zapisane w LION; transport i odpowiedź są osobnymi etapami' : fallback;
}
function saasThreadObservationView(leg) {
  const value = leg?.saas_thread, pins = leg?.dispatch_pins || leg?.transport;
  const fields = ['request_id', 'conversation_id', 'request_message_id', 'binding_epoch', 'lane_id', 'context_digest', 'shared_context_digest', 'projection_digest'];
  if (value?.schema !== 'lion.studio-saas-thread-observation/v1' || value.state !== 'BOUND_AND_SENT' ||
      value.source !== 'CANONICAL_USER_DISPATCH_EVIDENCE' || !['BOUND_SENT', 'SEND_COMMITTED'].includes(value.dispatch_state) ||
      !exactBrokerRequestId(leg) || !fields.every(key => pins?.[key] !== undefined && value[key] === pins[key]) ||
      ![value.bridge_id, value.external_thread_ref].every(ref => typeof ref === 'string' && /^[A-Za-z0-9][A-Za-z0-9._:-]{0,191}$/.test(ref))) return null;
  return el('section', {id: 'cd-model-saas-thread', class: 'cd-saas-thread-observation'},
    el('h4', {}, 'Wątek ChatGPT: powiązany'),
    el('dl', {class: 'cd-facts'}, ...[['Wątek SaaS', value.external_thread_ref], ['Bridge', value.bridge_id], ['Dowód wysłania', value.dispatch_state]].map(([label, fact]) => el('div', {}, el('dt', {}, label), el('dd', {}, code(fact))))),
    note('UNBOUND dotyczy przypięcia misji; wątek SaaS ma osobne powiązanie.'),
    note('Źródło: zapis wysłania w kanonicznej wiadomości USER dla tego żądania. Aktywna karta przeglądarki nie wybiera powiązania.'),
    jsonDetails('Dokładne powiązanie wątku i źródło obserwacji', value));
}
function modelSaasResult() {
  const value = modelSaas.run, leg = value?.legs?.[0], summary = value?.request_summary, rejected = rejectedBeforeSubmission(leg), received = !rejected && leg?.status === 'COMPLETED' && typeof leg.answer === 'string' && !!leg.answer.trim();
  return section('Stan zapisanego żądania SaaS',
    actions(button('Odczytaj stan SaaS', async () => { await observeModelSaas(); render(); configureObservation(); status('Odczytano zapis tego samego żądania. Nie ponowiono wysyłania.'); }, {id: 'cd-model-saas-observe', disabled: !modelSaas.requestId}), button('Sesja SaaS / przeglądarka', () => changeTab('session'))),
    modelSaas.requestId ? el('div', {}, note('Zapisane żądanie · ' + modelSaas.requestId), note('Odbiorca: SAAS. Transport: broker → rozmowa kanoniczna → własna przeglądarka. Zapis należy do tego identyfikatora, niezależnie od edytowanego szkicu.'), summary?.message ? el('pre', {class: 'cd-json'}, summary.message) : null) : note('Brak zapisanego żądania SaaS w tej przeglądarce.'),
    modelSaas.error ? el('p', {class: 'cd-inline-error'}, modelSaas.error + ' · Dane poniżej są ostatnią odebraną migawką.') : null,
    validModelSaasRun(value, modelSaas.requestId) ? el('div', {}, runtimeBadge(leg.status), note(communicationLegLabel(leg)), deliveryObservationView(leg, 'model-saas'),
      el('ol', {class: 'cd-delivery-stages', 'aria-label': 'Etapy żądania SaaS'},
        el('li', {}, el('strong', {}, '1 · Przyjęcie'), el('span', {}, rejected ? 'Nie przyjęto pytania · odrzucono przed wysłaniem' : saasAcceptanceLabel(leg, leg.accepted?.state || leg.accepted?.status || (leg.status === 'PLANNED' ? 'Jeszcze nie przyjęto' : 'Zobacz zapis dopuszczenia')))),
        el('li', {}, el('strong', {}, '2 · Transport'), el('span', {}, rejected ? 'Nie wykonano transportu do SaaS' : leg.transport?.status || leg.transport?.state || leg.status)),
        el('li', {'data-answer-state': received ? 'RECEIVED' : 'NOT_CONFIRMED'}, el('strong', {}, '3 · Wynik'), el('span', {}, received ? 'Odebrano odpowiedź tego żądania SaaS' : 'Brak potwierdzonej odpowiedzi końcowej'))),
      received ? el('div', {}, el('div', {class: 'cd-model-answer'}, leg.answer), note('Pochodzenie: odebrana odpowiedź tej rozmowy SaaS. Fizyczna tożsamość modelu nie jest niezależnie poświadczona; jego samoopis pozostaje treścią.')) : null,
      saasThreadObservationView(leg),
      !rejectedBeforeSubmission(leg) && leg.can_dispatch === true && ['WAITING_SESSION', 'CANONICAL_QUEUED', 'WAITING_TURN_READY', 'WAITING_TRANSPORT_SLOT'].includes(leg.status) ? button('Wykonaj transport tego żądania po sprawdzeniu sesji', transportModelSaas, {id: 'cd-model-saas-transport', class: 'primary'}) : null,
      leg.diagnostic ? note(leg.diagnostic) : null, leg.error ? jsonDetails('Diagnostyka żądania', leg.error, true) : null,
      jsonDetails('Żądanie brokera, rozmowa, epoka i pochodzenie', value),
      modelSaas.observedAt ? note('Ostatni odczyt: ' + new Date(modelSaas.observedAt).toLocaleTimeString('pl-PL')) : null) : note('Odczytaj zapisane żądanie lub przygotuj nowy plan. QUEUED, WAITING_SESSION i TRANSPORT_ATTEMPTED nie oznaczają odebranej odpowiedzi.'),
    el('label', {class: 'cd-observe'}, el('input', {id: 'cd-model-saas-poll', type: 'checkbox', checked: modelSaas.polling && communicationNeedsObservation(value), disabled: !communicationNeedsObservation(value), onchange: event => { modelSaas.polling = event.target.checked; configureObservation(); }}), el('span', {}, communicationNeedsObservation(value) ? 'Odczytuj to żądanie co 3 sekundy, gdy panel SaaS jest widoczny' : 'Zakończony zapis: automatyczny odczyt zatrzymano. Odczyt ręczny pozostaje dostępny.')));
}
async function modelsToCanonicalConversation() {
  const message = String(D.drafts.models?.['model-message'] || '');
  D.drafts.conversations ||= {}; D.drafts.conversations['conversation-route'] = 'SAAS'; D.drafts.conversations['conversation-message'] = message;
  // Transfer a draft only. A previous retry identity must not be reused for it.
  conversations.draftRequest = null;
  await changeTab('conversations');
  status('Przeniesiono szkic do Rozmów i wybrano SAAS. Wiadomość nie została wysłana.');
}
function renderModels() {
  const models = runtimeItems('models').map(value => typeof value === 'string' ? {id: value, name: value} : value), calls = runtimeItems('model_calls');
  const form = draft();
  if (!D.modelProviderExplicit) form['model-provider'] = runtimeCapability('local_model_invoke') ? 'local_model' : runtimeCapability('model_invoke') ? 'gateway' : (form['model-provider'] || 'local_model');
  if (!models.some(item => item.id === form['model-id'])) form['model-id'] = models[0]?.id || '';
  const provider = form['model-provider'], direct = provider === 'local_model', saas = provider === 'saas', usable = saas ? true : runtimeCapability(direct ? 'local_model_invoke' : 'model_invoke');
  const channel = saas ? null : activeModelChannel(form), result = channel?.result;
  D.modelHistory = channel?.history || []; D.results.model = result || null;
  $('#cd-body').replaceChildren(runtimeBanner(), ...[saas ? rejectionBanner(modelSaas.run, 'model-saas') : null].filter(Boolean), el('div', {class: 'cd-grid'}, section('Modele i jawny odbiorca',
    runtimeTable(models, [['Model lokalny', runtimeLabel], ['Źródło listy', item => item.provider || item.provider_ref || item.source || 'local_model'], ['Obserwacja', item => item.status || item.state || 'DISCOVERED']], null),
    field('Odbiorca wiadomości', select('model-provider', [['local_model', 'Model lokalny — jawne ID i budżet'], ['gateway', 'Model skonfigurowany w gatewayu (/api/chat; nie wybiera SaaS)'], ['saas', 'ChatGPT SaaS przez broker']], provider, {onchange: () => {
      D.modelProviderExplicit = true; invalidateModelSaas(); renderModels(); configureObservation();
      if (D.drafts.models['model-provider'] === 'saas' && modelSaas.requestId) run(async () => { await observeModelSaas(); if (D.tab === 'models') renderModels(); });
    }})),
    direct ? el('div', {class: 'cd-two'}, field('Odczytany model lokalny', select('model-id', models.map(item => [item.id, runtimeLabel(item)]), models[0]?.id || '', {onchange: () => { invalidateModelSaas(); renderModels(); }})), field('Budżet wyjściowy tokenów', input('model-max-tokens', 512, 'number', {min: 16, max: 2048, oninput: event => editModelForm('model-max-tokens', event.target.value)}))) : null,
    modelDestination(provider),
    field('Wiadomość do wybranego odbiorcy', area('model-message', '', 5, {placeholder: 'Opisz zadanie analizy lub modelowania…', maxLength: saas ? 4000 : 8000, oninput: event => editModelForm('model-message', event.target.value)})),
    field('Język odpowiedzi', select('model-language', [['auto', 'Język wiadomości'], ['pl', 'Polski'], ['en', 'English']], 'pl', {onchange: invalidateModelSaas})),
    saas ? modelSaasControls() : actions(button(direct ? 'Wyślij przez broker → model lokalny' : 'Wyślij do modelu skonfigurowanego w gatewayu', invokeRuntimeModel, {class: 'primary', id: 'cd-model-invoke', disabled: !usable}), button('Nowy kontekst rozmowy', () => { channel.history = []; channel.result = null; render(); status('Wyczyszczono wyłącznie kontekst wybranego odbiorcy.'); })),
    !usable ? note('Wybrany kanał jest niedostępny. Wybierz działającego odbiorcę z listy albo uruchom jego usługę w zakładce Usługi. Treść zadania pozostaje w formularzu.') : null,
    note('Historia każdego odbiorcy jest oddzielna. Historia LOCAL ani gatewayu nie jest automatycznie przekazywana do SaaS.')),
    saas ? modelSaasResult() : section('Odpowiedź i historia wybranego odbiorcy',
      result ? el('div', {}, result.status === 'NO_FINAL_TEXT' ? note(result.diagnostic || 'Model nie zwrócił końcowej odpowiedzi tekstowej.') : modelAnswer(result), modelReceiptView(result), resultView(result, 'Zapis wyniku tego odbiorcy')) : note('Brak odpowiedzi wybranego odbiorcy. Odpowiedzi innych kanałów pozostają w ich własnym kontekście.'),
      channel.history.length ? jsonDetails('Kontekst tego odbiorcy do następnego wywołania · maks. 3 wymiany / 48 KiB', channel.history) : null,
      calls.length ? jsonDetails('Odczytane wywołania modeli · diagnostyka runtime', calls) : null,
      panelLinks()),
    section('Trwała rozmowa SaaS', button('ChatGPT SaaS / trwała rozmowa LION', modelsToCanonicalConversation, {id: 'cd-model-canonical-conversations'}), note('Skrót przenosi bieżący tekst do Rozmów i wybiera SAAS. Wysłanie wymaga osobnej operacji.'))));
}
async function invokeRuntimeModel() {
  const form = clone(D.drafts.models || {}), message = String(form['model-message'] || '').trim(), provider = form['model-provider'] || 'gateway';
  if (!['local_model', 'gateway'].includes(provider)) throw new Error('SaaS wymaga jawnego planu brokera. Przygotuj plan i wyślij go osobnym przyciskiem.');
  if (!message) throw new Error('Wpisz wiadomość do modelu.');
  if (provider === 'local_model' && !form['model-id']) throw new Error('Wybierz model zwrócony przez lokalny serwer.');
  const origin = modelChannelOrigin(form), key = modelChannelKey(form), channel = activeModelChannel(form);
  // A fresh read prevents carrying an earlier origin's history after an external
  // configuration change. It never performs a model inference or dispatch.
  const fresh = await api('/api/runtime/status?refresh=1');
  const binding = fresh?.configuration?.binding_digest;
  if (typeof binding !== 'string' || !/^[0-9a-f]{64}$/.test(binding)) throw new Error('Serwer nie potwierdził związania konfiguracji. Uruchom backend R9.1 i odśwież Studio przed wysłaniem.');
  D.runtimeStatus = fresh;
  if (origin !== modelChannelOrigin(form) || key !== modelChannelKey(form)) { render(); throw new Error('Źródło wybranego odbiorcy zmieniło się. Sprawdź jego nowy adres i wyślij ponownie z osobnym kontekstem.'); }
  const body = {message, history: origin ? channel.history.slice(-6) : [], output_language: form['model-language'] || 'pl', provider, _expected_runtime_binding_digest: binding};
  if (provider === 'local_model') Object.assign(body, {model: form['model-id'], max_tokens: Number(form['model-max-tokens'])});
  D.modelProviderExplicit = true;
  const result = await api('/api/runtime/models/invoke', body); channel.result = result;
  const answer = result.answer;
  if (typeof answer === 'string' && answer.trim()) {
    // Keep complete exchanges only, separately for each recipient and local ID.
    channel.history = answer.length <= 8000 ? [...channel.history, {role: 'user', content: message}, {role: 'assistant', content: answer}].slice(-6) : [];
    while (channel.history.length && new TextEncoder().encode(JSON.stringify(channel.history)).length > 48000) channel.history.splice(0, 2);
  }
  render(); status(result.status === 'NO_FINAL_TEXT' ? 'Model nie zwrócił tekstu końcowego. Sprawdź finish_reason i budżet w diagnostyce.' : 'Otrzymano wynik wybranego odbiorcy. Tożsamość zgłoszona przez upstream jest pokazana osobno od treści.', result.status === 'NO_FINAL_TEXT');
}
async function refreshSaasTurns() { const value = await api('/api/runtime/saas/turns'); D.saasTurns = value.items || []; }
async function prepareSaasTurn() {
  const state = snapshot(), message = String(draft()['saas-message'] || '').trim();
  if (!message) throw new Error('Wpisz zadanie dla ChatGPT.');
  const selected = state.selection?.type === 'artifact' ? state.project?.artifacts?.find(a => a.id === state.selection.id) : state.selection?.type === 'relation' ? state.project?.relations?.find(r => r.id === state.selection.id) : null;
  const selectedText = JSON.stringify(selected || null), completeObject = new TextEncoder().encode(selectedText).length <= 48000;
  const context = {project_ref: state.project ? {project_id: state.project.project_id, revision: state.project.revision, name: state.project.name} : null, object_ref: currentTarget(), selected_object: completeObject ? selected || null : {id: selected.id, revision: selected.revision, name: selected.name, kind: selected.kind, description: String(selected.description || '').slice(0, 8000)}, selected_object_digest: await sourceDigest(selectedText), selected_object_coverage: completeObject ? 'FULL_SELECTED_RECORD' : 'SUMMARY_FULL_RECORD_EXCEEDS_HANDOFF_BUDGET'};
  D.saasTurn = await api('/api/runtime/saas/prepare', {message, context});
  await refreshSaasTurns(); draft()['saas-response'] = ''; render();
  status('Przygotowano zadanie przypięte do kontekstu. Skopiuj je do ChatGPT, następnie zapisz odpowiedź w tym samym wątku.');
}
async function canonicalApi(operation, body, query) {
  const suffix = query ? '?' + new URLSearchParams(Object.entries(query).filter(([, value]) => value !== undefined && value !== null)).toString() : '';
  return api('/api/runtime/conversations' + (operation ? '/' + operation : '') + suffix, body);
}
function storeConversationSelection() { try { localStorage.setItem('lion-studio-conversation:' + conversations.origin, conversations.id); } catch {} }
async function refreshCanonicalConversations() {
  const origin = D.runtimeStatus?.configuration?.gateway_url || D.runtimeStatus?.services?.gateway?.url || '';
  if (origin && origin !== conversations.origin) {
    conversations.generation++; conversations.origin = origin; conversations.id = ''; conversations.record = null; conversations.messages = []; conversations.events = []; conversations.requests = []; conversations.cursors = {}; conversations.draftRequest = null; conversations.candidates = []; conversations.browser = null; D.results.conversation = null; D.results.browserDispatch = null;
    try { conversations.id = localStorage.getItem('lion-studio-conversation:' + origin) || ''; } catch {}
  }
  try {
    const value = await canonicalApi('', undefined, {limit: 100}); conversations.items = value.conversations || []; conversations.error = null;
    if (conversations.id && !conversations.items.some(item => item.conversation_id === conversations.id)) { conversations.generation++; conversations.id = ''; conversations.record = null; conversations.messages = []; conversations.events = []; conversations.requests = []; conversations.candidates = []; D.results.conversation = null; }
    return true;
  } catch (error) { conversations.error = error.message || String(error); return false; }
}
async function openCanonicalConversation(id) {
  conversations.generation++; conversations.id = id; conversations.record = null; conversations.messages = []; conversations.events = []; conversations.requests = []; conversations.candidates = []; conversations.error = null; conversations.observedAt = null; conversations.draftRequest = null; D.results.conversation = null; D.results.browserDispatch = null;
  storeConversationSelection(); await observeCanonicalConversation(); render(); configureObservation();
}
async function observeCanonicalConversation() {
  const id = conversations.id, generation = conversations.generation, origin = conversations.origin;
  if (!id) return false;
  const query = {conversation_id: id};
  try {
    const record = await canonicalApi('get', undefined, query), epoch = record.current_binding?.binding_epoch;
    if (!Number.isInteger(epoch) || epoch < 1) throw new Error('Brak aktualnej epoki związania rozmowy. Nie przesunięto kursora.');
    if (id !== conversations.id || generation !== conversations.generation || origin !== conversations.origin) return false;
    const cursorKey = origin + ':' + id + ':' + epoch, after = conversations.cursors[cursorKey] || 0;
    const [transcript, eventPage, journal] = await Promise.all([
      canonicalApi('messages', undefined, query),
      canonicalApi('events', undefined, {...query, consumer_id: conversationConsumer, after, limit: 100}), canonicalApi('pending', undefined, query)]);
    if (id !== conversations.id || generation !== conversations.generation || origin !== conversations.origin) return false;
    if (eventPage.binding_epoch !== epoch || eventPage.conversation_id !== id) throw new Error('Związanie rozmowy zmieniło epokę podczas odczytu. Odśwież transkrypcję; nie przesunięto kursora.');
    conversations.record = record; conversations.messages = transcript.messages || []; conversations.events = eventPage.events || []; conversations.requests = journal.items || []; conversations.observedAt = Date.now(); conversations.error = null;
    // The upstream ACK has no epoch precondition. Keep a local epoch-scoped
    // cursor instead of acknowledging a possibly rebound remote consumer.
    conversations.cursors[cursorKey] = eventPage.next_cursor;
    return true;
  } catch (error) { if (id === conversations.id && generation === conversations.generation) conversations.error = error.message || String(error); return false; }
}
async function createCanonicalConversation() {
  const title = String(draft()['conversation-title'] || 'Studio · analiza').trim();
  conversations.createKey ||= conversationToken('studio-create');
  const value = await canonicalApi('create', {title, idempotency_key: conversations.createKey});
  conversations.createKey = null; await refreshCanonicalConversations(); await openCanonicalConversation(value.conversation_id);
  status('Utworzono rzeczywistą rozmowę w kanonicznym gateway LION.');
}
async function sendCanonicalConversation() {
  const form = draft(), id = conversations.id, origin = conversations.origin, generation = conversations.generation, message = String(form['conversation-message'] || '').trim(), route = form['conversation-route'] || 'LOCAL';
  if (!id || !message) throw new Error('Wybierz rozmowę i wpisz wiadomość.');
  const payload = {conversation_id: id, message, route, output_language: form['conversation-language'] || 'auto'};
  const prior = conversations.draftRequest;
  if (!prior || ['conversation_id', 'message', 'route', 'output_language'].some(key => prior[key] !== payload[key])) conversations.draftRequest = {...payload, client_request_id: conversationToken('studio-chat')};
  const request = clone(conversations.draftRequest);
  try {
    const result = await canonicalApi('chat', request);
    if (id !== conversations.id || origin !== conversations.origin || generation !== conversations.generation) return;
    D.results.conversation = result;
    if (['LOCAL_COMPLETE', 'SAAS_QUEUED', 'DUAL_WAITING', 'PARTIAL_OR_FAILED', 'CANONICAL_REQUEST_OBSERVED'].includes(result.state)) { form['conversation-message'] = ''; conversations.draftRequest = null; }
    await observeCanonicalConversation(); render(); configureObservation();
    status('Stan kanonicznego żądania: ' + (D.results.conversation.state || D.results.conversation.status) + '. Odpowiedź pojawia się w transkrypcji po rzeczywistym dostarczeniu.', ['PARTIAL_OR_FAILED', 'SUBMISSION_UNCONFIRMED'].includes(D.results.conversation.state));
  } catch (error) {
    // Keep the same client_request_id for an exact retry after transport doubt.
    await observeCanonicalConversation(); render(); throw error;
  }
}
function loadConversationRetry(record) {
  if (!record.request || record.conversation_id !== conversations.id) throw new Error('Żądanie pochodzi z innej rozmowy.');
  conversations.draftRequest = {conversation_id: record.conversation_id, ...Object.fromEntries(['message', 'route', 'client_request_id', 'output_language'].map(key => [key, record.request[key]]))};
  draft()['conversation-message'] = record.request.message; draft()['conversation-route'] = record.request.route; draft()['conversation-language'] = record.request.output_language;
  render(); status('Wczytano dokładne żądanie z tym samym client_request_id.');
}
async function refreshConversationBrowser() {
  const id = conversations.id, generation = conversations.generation;
  const [browser, pending] = await Promise.all([canonicalApi('browser-status'), id ? canonicalApi('dispatch-candidates', undefined, {conversation_id: id}) : Promise.resolve({candidates: []})]);
  if (id !== conversations.id || generation !== conversations.generation) return;
  conversations.browser = browser; conversations.candidates = pending.candidates || []; render();
}
async function dispatchCanonicalCandidate(candidate) {
  const id = conversations.id, generation = conversations.generation;
  if (candidate.conversation_id !== id || !conversations.candidates.some(item => pretty(item) === pretty(candidate))) throw new Error('Kandydat nie należy do aktualnie odczytanej rozmowy.');
  const request = {schema: 'lion.canonical-saas-dispatch-once/v1', ...clone(candidate), expires_at: new Date(Date.now() + 90000).toISOString()};
  const result = await canonicalApi('dispatch', request);
  if (id !== conversations.id || generation !== conversations.generation) return;
  D.results.browserDispatch = result;
  await observeCanonicalConversation(); await refreshConversationBrowser(); render();
  status('Próba transportu: ' + (result.state || result.status) + '. Odpowiedź SaaS wymaga odczytu kanonicznej transkrypcji.', result.state === 'DISPATCH_UNCONFIRMED');
}
function renderConversations() {
  const connected = D.runtimeStatus?.services?.gateway?.connected === true, frozen = conversations.record?.state === 'FROZEN';
  const selected = conversations.record;
  $('#cd-body').replaceChildren(runtimeBanner(), el('div', {class: 'cd-grid'},
    section('Rozmowy LION · LOCAL / SAAS / DUAL',
      note('Ta powierzchnia pokazuje trwałe rozmowy gateway LION. Przyjęcie wiadomości, transport do SaaS i odebranie odpowiedzi to trzy osobne etapy.'),
      actions(button('Nowe żądanie przez wspólny broker', () => changeTab('communication')), button('Sprawdź sesję SaaS / zaloguj się', () => changeTab('session'))),
      actions(button('Odśwież rozmowy i transkrypcję', async () => { await refreshRuntime(); await refreshCanonicalConversations(); await observeCanonicalConversation(); render(); configureObservation(); },{'data-window-control':'refresh'}), button('Usługi', () => changeTab('services'))),
      field('Rozmowa kanoniczna', el('select', {id: 'cd-conversation-id', value: conversations.id, onchange: event => run(() => openCanonicalConversation(event.target.value))},
        el('option', {value: ''}, 'Wybierz rozmowę…'), ...conversations.items.map(item => el('option', {value: item.conversation_id, selected: item.conversation_id === conversations.id}, (item.title || item.conversation_id) + ' · ' + (item.state || 'UNKNOWN'))))),
      field('Tytuł nowej rozmowy', input('conversation-title', 'Studio · analiza', 'text', {maxLength: 160})), button('Utwórz rozmowę w LION', createCanonicalConversation, {id: 'cd-conversation-create', disabled: !connected}),
      field('Trasa odpowiedzi', select('conversation-route', [['LOCAL', 'LOCAL · model przez gateway'], ['SAAS', 'SAAS · rzeczywisty most ChatGPT'], ['DUAL', 'DUAL · dwa odrębne kanały']], 'LOCAL')),
      field('Wiadomość', area('conversation-message', '', 5, {maxLength: 8000})), field('Język', select('conversation-language', [['auto', 'Język wiadomości'], ['pl', 'Polski'], ['en', 'English']], 'auto')),
      actions(button('Wyślij do kanonicznej rozmowy', sendCanonicalConversation, {id: 'cd-conversation-send', class: 'primary', disabled: !connected || !conversations.id || frozen}), button('Nowa wiadomość', () => { conversations.draftRequest = null; draft()['conversation-message'] = ''; render(); })),
      conversations.draftRequest ? note('Przypięte żądanie do ponowienia: ' + conversations.draftRequest.client_request_id) : null,
      el('label', {class: 'cd-observe'}, el('input', {id: 'cd-conversation-observe', type: 'checkbox', checked: conversations.polling, onchange: event => { conversations.polling = event.target.checked; configureObservation(); }}), el('span', {}, 'Odczytuj zdarzenia wybranej rozmowy co 3 sekundy, gdy panel jest widoczny')),
      conversations.error ? el('p', {class: 'cd-inline-error'}, conversations.error + ' · Zachowane dane poniżej są ostatnią odebraną migawką.') : null,
      selected ? jsonDetails('Tożsamość rozmowy, związanie i mosty SaaS', selected) : note('Wybierz istniejącą rozmowę albo utwórz nową. SaaS wymaga działającego kanonicznego transportu i sesji.'),
      button('Sprawdź most SaaS i żądania tej rozmowy', refreshConversationBrowser, {id: 'cd-conversation-browser-check'}),
      conversations.browser ? el('div', {}, runtimeBadge(conversations.browser.status), note('Most działa tylko dla jawnie wybranego żądania, przy zatrzymanej automatycznej kolejce. Jego zdrowie nie poświadcza gotowości sesji SaaS ani odpowiedzi.'), jsonDetails('Kontrakt mostu przeglądarkowego', conversations.browser)) : null,
      ...conversations.candidates.map(candidate => el('div', {class: 'cd-conversation-request'}, code(candidate.request_id), note('Epoka: ' + candidate.binding_epoch + ' · kanał: ' + candidate.lane_id), jsonDetails('Dokładne związanie żądania', candidate), button('Wykonaj jedną próbę transportu SaaS dla tego żądania', () => dispatchCanonicalCandidate(candidate), {disabled: conversations.browser?.status !== 'SCOPED_DISPATCH_READY'}))),
      D.results.browserDispatch?.conversation_id === conversations.id ? resultView(D.results.browserDispatch, 'Próba transportu — oddzielna od odpowiedzi modelu') : null, panelLinks()),
    section('Trwała transkrypcja i dostarczenia',
      conversations.observedAt ? note('Ostatni odczyt: ' + new Date(conversations.observedAt).toLocaleTimeString('pl-PL')) : null,
      el('div', {class: 'cd-conversation-transcript', id: 'cd-conversation-transcript'}, ...conversations.messages.map(item => el('article', {class: 'cd-conversation-message'},
        el('small', {}, item.role || 'UNKNOWN'), el('div', {}, typeof item.content === 'string' ? item.content : 'Brak tekstu w tym rekordzie.'), jsonDetails('Tożsamość wiadomości i pochodzenie', item)))),
      !conversations.messages.length ? note('Brak odczytanej odpowiedzi w transkrypcji. SAAS_QUEUED i DUAL_WAITING oznaczają oczekiwanie, nie gotową odpowiedź.') : null,
      D.results.conversation ? resultView(D.results.conversation, 'Pierwsza odpowiedź ingressu — oddzielna od dostarczenia') : null,
      conversations.events.length ? jsonDetails('Ostatnia strona zdarzeń kanałów', conversations.events) : null,
      ...conversations.requests.slice(0, 20).map(record => el('div', {class: 'cd-conversation-request'}, el('strong', {}, communicationLabel(record.status)), runtimeBadge(record.status), note('Kanał: ' + record.route + ' · przyjęcie żądania nie oznacza dostarczenia odpowiedzi.'), jsonDetails('Tożsamość żądania i kwalifikacja dostarczenia', record),
        record.last_observed_event ? jsonDetails('Ostatnie zaobserwowane zdarzenie — bez wnioskowania o zakończeniu obu kanałów', record.last_observed_event) : null,
        ['SUBMISSION_UNCONFIRMED', 'SUBMITTING'].includes(record.status) ? button('Wczytaj dokładne żądanie do ponowienia', () => loadConversationRetry(record)) : null)))),
    legacySaasView());
}
function legacySaasView() {
  const conversations = runtimeItems('conversations'), selected = conversations.find(item => runtimeIdentity(item) === D.selectedConversation), turn = D.saasTurn;
  return el('details', {class: 'cd-legacy-handoff'}, el('summary', {}, 'Narzędzie opcjonalne: ręczne przekazanie do SaaS'), el('div', {class: 'cd-grid'}, section('ChatGPT SaaS · most operatora',
    el('div', {class: 'cd-plan-state'}, runtimeBadge('MANUAL_OPERATOR_HANDOFF'), el('span', {}, 'Sesja zewnętrzna · transport automatyczny: nie skonfigurowano')),
    note('Link do projektu ChatGPT nie udostępnia jego sesji jako API. Ten most zapisuje zadanie, kontekst i odpowiedź przekazaną przez operatora. Wywołanie modelu lokalnego pozostaje w zakładce Modele.'),
    field('Zadanie z kontekstem wybranego obiektu', area('saas-message', '', 4, {maxLength: 8000})),
    actions(button('Przygotuj zadanie dla SaaS', prepareSaasTurn, {id: 'cd-saas-prepare', class: 'primary'}), button('Odśwież zapisane wymiany', async () => { await refreshSaasTurns(); render(); },{'data-window-control':'refresh'})),
    el('div', {class: 'cd-saas-history'}, ...D.saasTurns.map(item => button((item.message || item.turn_id).slice(0, 90) + ' · ' + item.status, async () => { D.saasTurn = await api('/api/runtime/saas/turn?turn_id=' + encodeURIComponent(item.turn_id)); draft()['saas-response'] = D.saasTurn.response || ''; render(); }))),
    panelLinks()),
    section('Przekazanie i odpowiedź', turn ? el('div', {},
      el('div', {class: 'cd-plan-state'}, runtimeBadge(turn.status), code(turn.turn_id)),
      field('Dokładne zadanie — skopiuj do ChatGPT', el('textarea', {id: 'cd-saas-prompt', value: turn.prompt, readOnly: true, rows: 9, class: 'cd-code'})),
      actions(button('Kopiuj zadanie', async () => { if (!navigator.clipboard?.writeText) throw new Error('Zaznacz tekst zadania i użyj Ctrl+C.'); await navigator.clipboard.writeText(turn.prompt); status('Skopiowano dokładne zadanie z request digest.'); }), button('Pobierz zadanie', () => download(turn.turn_id + '.txt', turn.prompt, 'text/plain;charset=utf-8'))),
      field('Odpowiedź otrzymana w ChatGPT', area('saas-response', turn.response || '', 8, {readOnly: !!turn.response})),
      button('Zapisz odpowiedź operatora', async () => { D.saasTurn = await api('/api/runtime/saas/complete', {turn_id: turn.turn_id, request_digest: turn.request_digest, response: String(draft()['saas-response'] || '')}); await refreshSaasTurns(); render(); status('Zapisano odpowiedź przekazaną przez operatora. Nie jest to potwierdzenie automatycznego wywołania SaaS.'); }, {id: 'cd-saas-complete', disabled: !!turn.response}),
      jsonDetails('Pochodzenie, kontekst i digests', turn)) : note('Przygotuj nowe zadanie albo wybierz zapisaną wymianę.')),
    section('Rozmowy odczytane z gateway LION', runtimeTable(conversations, [['Rozmowa', runtimeLabel], ['Stan', runtimeState], ['Tożsamość', runtimeIdentity]], item => { D.selectedConversation = runtimeIdentity(item); renderConversations(); }, D.selectedConversation), selected ? jsonDetails(runtimeLabel(selected), selected, true) : note('Rozmowy gateway mają osobne pochodzenie od mostu operatora.'))));
}
async function refreshServices() { const [services, core] = await Promise.all([api('/api/services/status'), api('/api/core/commands', {})]); D.services = services; D.serviceBroker = core.broker || null; }
function renderServices() {
  const data = D.services;
  $('#cd-body').replaceChildren(section('Usługi współpracujące · zdrowie i kontrolowany start',
    note('Kontrola odczytuje rzeczywiste endpointy. Start korzysta wyłącznie z lokalnej konfiguracji, sprawdza zależności i czeka na zdrowie usługi. Istniejący proces nie jest uruchamiany drugi raz.'),
    actions(button('Sprawdź wszystkie usługi', async () => { await api('/api/services/check', {}); await refreshServices(); render(); }, {id: 'cd-services-check', class: 'primary'}), button('Ustaw adresy runtime', () => changeTab('runtime'))),
    D.serviceBroker ? el('div', {class: 'cd-target'}, el('span', {}, 'Aktywny transport brokera dla tego Studio'), code(D.serviceBroker.transport), code(D.serviceBroker.address), note('Uruchomiony niezależny broker można wybrać przy starcie Studio przez --broker-url i --broker-token-file. Status usługi oraz aktywne związanie transportu są pokazane oddzielnie.')) : null,
    data ? el('div', {class: 'cd-service-grid'}, ...(data.services || []).map(service => el('article', {class: 'cd-service-card'},
      el('div', {class: 'cd-plan-state'}, el('strong', {}, service.name), runtimeBadge(service.status)),
      code(service.health_url), note('Zależności: ' + (service.dependencies?.join(', ') || 'brak') + ' · start: ' + (service.start_configured ? 'skonfigurowany' : 'brak konfiguracji')),
      button('Uruchom z zależnościami', async () => { D.results.services = await api('/api/services/ensure', {service_ids: [service.id]}); await refreshServices(); render(); status('Usługa: ' + D.results.services.status + '. Wynik każdego kroku widoczny poniżej.'); }, {id: 'cd-service-start-' + service.id}),
      !service.start_configured ? note('Dodaj jawny start.script w konfiguracji lokalnej. Sprawna usługa zewnętrzna może być tylko obserwowana.') : null))) : note('Wczytaj stan usług.'),
    data ? el('div', {class: 'cd-target'}, el('span', {}, 'Lokalna konfiguracja usług'), code(data.configuration_file), note(data.instructions), el('small', {}, 'Sterowanie hostami: ' + data.host_control + '. Uruchomienie całego hosta wymaga osobnego, jawnie związanego adaptera.')) : null,
    D.results.services ? resultView(D.results.services, 'Wynik startu i zależności') : null,
    data?.events?.length ? jsonDetails('Historia nadzoru w bazie artefaktów', data.events) : null));
}
function renderRuntime() {
  const services = D.runtimeStatus?.services || {};
  $('#cd-body').replaceChildren(runtimeBanner(), el('div', {class: 'cd-grid'}, section('Źródła działającej federacji',
    field('Mission Control — bazowy URL', input('runtime-mission-control-url', services.mission_control?.url || '', 'url', {placeholder: 'Bazowy adres istniejącego Mission Control'})),
    field('Gateway / broker poznawczy — bazowy URL', input('runtime-gateway-url', services.gateway?.url || '', 'url', {placeholder: 'Bazowy adres istniejącego gateway LION'})),
    field('Lokalny serwer modeli — bazowy URL', input('runtime-local-model-url', services.local_model?.url || '', 'url', {placeholder: 'Bazowy adres lokalnego serwera modeli'})),
    actions(button('Zapisz połączenie i sprawdź źródła', async () => { const form = draft(); await api('/api/runtime/configure', {config: {enabled: true, mission_control_url: form['runtime-mission-control-url'], gateway_url: form['runtime-gateway-url'], local_model_url: form['runtime-local-model-url']}}); D.runtimeSnapshot = null; await refreshRuntime(); render(); status('Zapisano konfigurację. Statusy pokazują wynik rzeczywistej próby połączenia.'); }, {class: 'primary', id: 'cd-runtime-configure'}),
      button('Wyłącz połączenie', async () => { await api('/api/runtime/configure', {config: {enabled: false}}); await refreshRuntime(); render(); status('Połączenie runtime wyłączone.'); })),
    el('label', {class: 'cd-observe'}, el('input', {id: 'cd-runtime-observe', type: 'checkbox', checked: D.observing, onchange: event => { D.observing = event.target.checked; configureObservation(); }}), el('span', {}, 'Odświeżaj widoczne panele runtime co 10 sekund')),
    note('Adresy wskazują istniejące usługi LION. Konfiguracja adresów nie uruchamia usług. Kontrolowany start i diagnostyka znajdują się w zakładce Usługi.')),
    section('Obserwacja, możliwości i panele', D.runtimeStatus ? jsonDetails('Dokładny status adaptera', D.runtimeStatus, true) : note('Brak odczytu statusu.'), panelLinks(), D.runtimeSnapshot ? jsonDetails('Pełna migawka runtime', D.runtimeSnapshot) : null)));
}
/* R9: one addressed broker surface, with observations separated from effects. */
const communicationKinds = [['MODEL', 'Rozmowa operatora z modelem'], ['DRONE', 'Dron logiczny · prompt i model'], ['LPCL', 'Propozycja programu LPCL'], ['INTERNAL', 'Funkcja wewnętrzna · deterministyczna'], ['WORKER', 'Worker · zarejestrowany kontrakt']];
const communicationLabels = {
  REJECTED_BEFORE_SUBMISSION: 'Pytanie odrzucone przed wysłaniem do SaaS',
  PRE_DISPATCH_BLOCKED: 'Przygotowanie transportu wymaga naprawy',
  PENDING: 'Oczekiwanie na pozostałe wyniki', RUNTIME_BINDING_CHANGED_NO_RESEND: 'Konfiguracja zmieniła się od planowania; nie wysłano ponownie',
  PLANNED: 'Plan przygotowany', ADMITTED: 'Przyjęto do realizacji', COMPLETED: 'Odebrano wynik',
  CANONICAL_QUEUED: 'Przyjęto do rozmowy; transport oczekuje', SAAS_QUEUED: 'Przyjęto do rozmowy; transport oczekuje',
  WAITING_TRANSPORT_SLOT: 'Transport przeglądarki zajęty', WAITING_SESSION: 'Potrzebna sesja przeglądarki', WAITING_TURN_READY: 'Transport oczekuje na gotowość tego żądania',
  TRANSPORT_ATTEMPTED: 'Próba transportu wykonana; odpowiedź jeszcze niepotwierdzona',
  SUBMISSION_UNCONFIRMED: 'Przyjęcie niepotwierdzone; wymagany odczyt stanu', DISPATCH_UNCONFIRMED: 'Wynik wysłania nieznany; wymagany odczyt stanu',
  NO_FINAL_TEXT: 'Model nie zwrócił tekstu końcowego', PARTIAL: 'Część wyników pozostaje nieuzgodniona',
  FAILED: 'Operacja zakończona błędem', BLOCKED: 'Operacja zablokowana', WORKER_NOT_BOUND: 'Brak wykonawczego związania workera',
  NOT_CONFIGURED: 'Brak konfiguracji', NOT_OBSERVED: 'Sesja nie została zaobserwowana',
  COMPOSER_OBSERVED: 'Formularz rozmowy jest widoczny', AUTH_OR_UI_REQUIRED: 'Wymagane logowanie lub działanie w przeglądarce',
  WORK_MODE_FORBIDDEN: 'Wybrany tryb interfejsu nie obsługuje tego transportu', RENDERER_UNAVAILABLE: 'Widok przeglądarki jest niedostępny'
};
function communicationLabel(state) { return communicationLabels[state] || state || 'Nie odczytano stanu'; }
function invalidateCommunication() {
  communication.plan = null; communication.planInput = null;
  const execute = $('#cd-communication-execute'); if (execute) execute.disabled = true;
  const hint = $('#cd-communication-plan-hint'); if (hint) hint.textContent = 'Formularz zmienił się. Przygotuj nowy plan przed wysłaniem.';
}
function editCommunicationLeg(leg, key, value, rerender = false) {
  leg[key] = value; invalidateCommunication();
  if (rerender) renderCommunication();
}
function communicationField(leg, key, label, values, initial = '', onChange) {
  const value = leg[key] ?? initial;
  return field(label, el('select', {id: 'cd-communication-' + leg.leg_id + '-' + key, value,
    onchange: event => { editCommunicationLeg(leg, key, event.target.value, false); onChange?.(event.target.value); renderCommunication(); }},
  ...values.map(([id, title]) => el('option', {value: id, selected: String(id) === String(value)}, title))));
}
function communicationText(leg, key, label, initial = '', rows = 3) {
  if (!Object.hasOwn(leg, key)) leg[key] = initial;
  return field(label, el(rows > 1 ? 'textarea' : 'input', {id: 'cd-communication-' + leg.leg_id + '-' + key, rows, value: leg[key], spellcheck: false,
    oninput: event => editCommunicationLeg(leg, key, event.target.value)}));
}
function availableCommunicationProfiles(purpose) { return communication.profiles.filter(profile => profile.purpose === purpose); }
function defaultCommunicationArguments(capability) {
  return ['model.validate', 'model.simulate'].includes(capability) ? pretty({project: snapshot().project}) : '{}';
}
function renderCommunicationLeg(leg, index) {
  const kind = leg.kind || 'MODEL', profiles = availableCommunicationProfiles(kind), catalog = communication.catalog || {};
  if (['DRONE', 'LPCL'].includes(kind) && !profiles.some(profile => profile.profile_ref === leg.profile_ref)) leg.profile_ref = profiles[0]?.profile_ref || '';
  const profile = profiles.find(item => item.profile_ref === leg.profile_ref);
  const capabilities = catalog.internal_capabilities || [], workers = catalog.workers || [];
  if (kind === 'INTERNAL' && !capabilities.some(item => item.capability === leg.capability)) { leg.capability = capabilities[0]?.capability || ''; leg.arguments_text = defaultCommunicationArguments(leg.capability); }
  if (kind === 'WORKER' && !workers.some(item => item.worker_ref === leg.worker_ref)) leg.worker_ref = workers[0]?.worker_ref || '';
  const worker = workers.find(item => item.worker_ref === leg.worker_ref);
  const workerCapabilities = (worker?.capabilities || []).map(value => typeof value === 'string' ? value : value.capability).filter(Boolean);
  if (kind === 'WORKER' && !workerCapabilities.includes(leg.capability)) leg.capability = workerCapabilities[0] || '';
  const provider = ['MODEL', 'DRONE', 'LPCL'].includes(kind);
  return el('article', {class: 'cd-route-card', 'data-leg-id': leg.leg_id},
    el('div', {class: 'cd-route-heading'}, el('strong', {}, 'Gałąź ' + (index + 1)), code(leg.leg_id),
      button('Usuń gałąź', () => { communication.legs = communication.legs.filter(item => item !== leg); invalidateCommunication(); render(); }, {disabled: communication.legs.length <= 1, 'aria-label': 'Usuń gałąź ' + (index + 1)})),
    communicationField(leg, 'kind', 'Odbiorca / rodzaj pracy', communicationKinds, 'MODEL', () => {
      for (const key of ['profile_ref', 'capability', 'worker_ref', 'arguments_text', 'conversation_id']) delete leg[key];
      if (['INTERNAL', 'WORKER'].includes(leg.kind)) leg.route = 'LOCAL';
      if (leg.kind === 'LPCL') leg.route = 'SAAS';
    }),
    provider ? communicationField(leg, 'route', 'Kanał modelu', kind === 'LPCL' ? [['SAAS', 'SaaS · własna przeglądarka']] : [['LOCAL', 'Model lokalny · API'], ['SAAS', 'SaaS · własna przeglądarka']], 'LOCAL') : null,
    ['DRONE', 'LPCL'].includes(kind) ? el('div', {}, communicationField(leg, 'profile_ref', 'Wersjonowany prompt', profiles.map(item => [item.profile_ref, `${item.title || item.id} · r${item.revision}`]), ''),
      profile ? el('div', {class: 'cd-prompt-summary'}, note(`${profile.title || profile.id} · r${profile.revision} · ${kind === 'LPCL' ? 'wynik jest propozycją programu' : 'rola wyznacza sposób analizy'}`), jsonDetails('Instrukcja i digest wybranej wersji', profile)) : note('Brak profilu tego rodzaju. Dodaj wersję w edytorze promptów poniżej.')) : null,
    kind === 'INTERNAL' ? el('div', {}, communicationField(leg, 'capability', 'Zarejestrowana funkcja', capabilities.map(item => [item.capability, item.title || item.capability]), '', value => { leg.arguments_text = defaultCommunicationArguments(value); }), communicationText(leg, 'arguments_text', 'Argumenty funkcji · JSON', '{}')) : null,
    kind === 'WORKER' ? el('div', {}, communicationField(leg, 'worker_ref', 'Worker z rejestru', [['', 'Wybierz zarejestrowanego workera…'], ...workers.map(item => [item.worker_ref, `${item.name || item.worker_ref} · ${item.status || 'UNKNOWN'}`])], ''),
      communicationField(leg, 'capability', 'Zadeklarowana funkcja workera', workerCapabilities.map(value => [value, value]), ''), communicationText(leg, 'arguments_text', 'Argumenty kontraktu · JSON', '{}'),
      note(workers.length ? 'Wpis w rejestrze opisuje kontrakt. Stan dopuszczenia i rzeczywiste związanie wykonawcy zostaną pokazane w planie.' : 'Rejestr nie zwrócił workerów. Nie ma potwierdzonego wykonawcy do uruchomienia.')) : null,
    provider && leg.route === 'SAAS' ? el('details', {class: 'cd-json-details'}, el('summary', {}, 'Istniejąca rozmowa kanoniczna (opcjonalnie)'), communicationText(leg, 'conversation_id', 'ID rozmowy', '', 1), note('Puste pole tworzy rozmowę dla tego żądania. Aktywna karta przeglądarki nie wybiera tożsamości rozmowy.')) : null,
    kind === 'LPCL' ? note('Prompt przygotowuje kandydat LPCL. Ta gałąź nie rejestruje, nie aktywuje i nie wykonuje programu.') : null);
}
function communicationSource() {
  const state = snapshot(), target = currentTarget(), artifact = state.project?.artifacts?.find(item => item.id === target?.artifact_id);
  return {source: artifact ? {artifact_id: artifact.id, revision: artifact.revision || state.project.revision, port: 'communication'} : {artifact_id: 'urn:0n:studio:operator', port: 'communication'},
    context: {project_ref: state.project ? {project_id: state.project.project_id, revision: state.project.revision, name: state.project.name} : null, object_ref: target}};
}
function readCommunicationInput() {
  const form = D.drafts.communication || {}, origin = communicationSource();
  const message = String(form['communication-message'] || '').trim();
  if (!message || message.length > 4000) throw new Error('Wpisz wiadomość lub cel operacji (maks. 4000 znaków).');
  const additional = JSON.parse(form['communication-context'] || '{}');
  if (!additional || typeof additional !== 'object' || Array.isArray(additional)) throw new Error('Dodatkowy kontekst musi być obiektem JSON.');
  const axes = JSON.parse(form['communication-axes'] || '{}');
  const legs = communication.legs.map(leg => {
    const item = {leg_id: leg.leg_id, kind: leg.kind};
    if (['MODEL', 'DRONE', 'LPCL'].includes(leg.kind)) item.route = leg.kind === 'LPCL' ? 'SAAS' : leg.route || 'LOCAL';
    if (['DRONE', 'LPCL'].includes(item.kind)) { if (!leg.profile_ref) throw new Error('Wybierz wersjonowany prompt dla gałęzi ' + leg.leg_id + '.'); item.profile_ref = leg.profile_ref; }
    if (['INTERNAL', 'WORKER'].includes(item.kind)) { if (!leg.capability) throw new Error('Wybierz funkcję z rejestru dla gałęzi ' + leg.leg_id + '.'); item.capability = leg.capability; item.arguments = JSON.parse(leg.arguments_text || '{}'); }
    if (item.kind === 'WORKER') { if (!leg.worker_ref) throw new Error('Nie wybrano zarejestrowanego workera.'); item.worker_ref = leg.worker_ref; }
    if (item.route === 'SAAS' && String(leg.conversation_id || '').trim()) item.conversation_id = String(leg.conversation_id).trim();
    return item;
  });
  return {source: origin.source, message, context: {...additional, ...origin.context}, semantic9d: axes, legs, aggregation: form['communication-aggregation'] || 'ALL', output_language: form['communication-language'] || 'auto'};
}
function rememberCommunicationRequest() {
  try { localStorage.setItem('lion-studio-communication-request:' + (window.location?.origin || 'local'), communication.requestId); } catch {}
}
async function refreshCommunication() {
  const [catalog, profiles, runs] = await Promise.allSettled([api('/api/communication/catalog'), api('/api/communication/profiles'), api('/api/communication/runs?limit=30')]);
  const errors = [];
  if (catalog.status === 'fulfilled') { communication.catalog = catalog.value; communication.profiles = catalog.value.profiles || []; } else { communication.catalog = null; errors.push(catalog.reason.message); }
  if (profiles.status === 'fulfilled') communication.profiles = profiles.value.profiles || profiles.value.items || communication.profiles;
  else errors.push(profiles.reason.message);
  if (runs.status === 'fulfilled') communication.runs = runs.value.runs || runs.value.items || []; else errors.push(runs.reason.message);
  communication.error = errors.filter(Boolean).join(' ') || null;
  if (!communication.requestId) { try { communication.requestId = localStorage.getItem('lion-studio-communication-request:' + (window.location?.origin || 'local')) || ''; } catch {} }
  if (communication.requestId) await observeCommunication();
}
async function planCommunication() {
  const input = readCommunicationInput(), requestId = conversationToken('studio-broker');
  const value = await api('/api/communication/plan', {request_id: requestId, ...clone(input)});
  if (pretty(readCommunicationInput()) !== pretty(input)) throw new Error('Formularz lub zaznaczenie zmieniło się podczas planowania. Przygotuj nowy plan.');
  communication.generation++; communication.plan = value; communication.planInput = pretty(input); communication.run = null; communication.requestId = value.request_id || requestId; communication.error = null;
  rememberCommunicationRequest(); render(); configureObservation(); status('Plan zapisany. Sprawdź gałęzie i ich związania przed wykonaniem.');
}
async function executeCommunication() {
  const plan = communication.plan;
  if (!plan || communication.planInput !== pretty(readCommunicationInput())) { invalidateCommunication(); render(); throw new Error('Plan nie odpowiada bieżącemu formularzowi lub zaznaczeniu. Przygotuj go ponownie.'); }
  const id = communication.requestId, generation = communication.generation;
  try {
    const value = await api('/api/communication/execute', {request_id: id, plan_digest: plan.plan_digest});
    if (id !== communication.requestId || generation !== communication.generation) return;
    communication.run = value; communication.observedAt = Date.now(); communication.error = null;
    render(); configureObservation(); status('Broker: ' + communicationLabel(value.status) + '. Każda gałąź ma osobny wynik i pochodzenie.');
  } catch (error) {
    // Read back the durable admission. Observation never resubmits a leg.
    await observeCommunication(); render(); configureObservation(); throw error;
  }
}
async function observeCommunication(id = communication.requestId) {
  if (!id) return false;
  const generation = communication.generation;
  try {
    const value = await api('/api/communication/run?request_id=' + encodeURIComponent(id) + '&refresh=1');
    if (id !== communication.requestId || generation !== communication.generation) return false;
    communication.run = value; communication.observedAt = Date.now(); communication.error = null; configureObservation(); return true;
  } catch (error) { if (id === communication.requestId && generation === communication.generation) communication.error = error.message || String(error); return false; }
}
async function openCommunicationRun(id) {
  communication.generation++; communication.requestId = id; communication.run = null; communication.plan = null; communication.planInput = null; communication.error = null; communication.observedAt = null;
  rememberCommunicationRequest(); await observeCommunication(id); render(); configureObservation();
}
async function transportCommunicationLeg(leg) {
  const value = communication.run, id = communication.requestId, generation = communication.generation;
  if (!value || value.request_id !== id || rejectedBeforeSubmission(leg) || leg.can_dispatch !== true || !['WAITING_SESSION', 'CANONICAL_QUEUED', 'WAITING_TURN_READY', 'WAITING_TRANSPORT_SLOT'].includes(leg.status) || !value.legs.some(item => item === leg)) throw new Error('Ta gałąź nie ma potwierdzonego braku wcześniejszej próby wysłania. Odczytaj jej stan.');
  try {
    await api('/api/communication/transport', {request_id: id, plan_digest: value.plan_digest, leg_id: leg.leg_id});
    if (id !== communication.requestId || generation !== communication.generation) return;
    await observeCommunication(); render(); configureObservation(); status('Odczytano wynik transportu tej gałęzi. Odpowiedź modelu jest osobnym etapem.');
  } catch (error) { await observeCommunication(); render(); configureObservation(); throw error; }
}
async function transferCommunicationLPCL(leg) {
  const observedRun = communication.run;
  if (!observedRun || !observedRun.legs.some(item => item === leg) || rejectedBeforeSubmission(leg) || leg.kind !== 'LPCL' || leg.status !== 'COMPLETED' || typeof leg.answer !== 'string' || !leg.answer.trim()) throw new Error('Brak odebranej odpowiedzi LPCL w wybranej gałęzi. Odczytaj jej stan.');
  // Keep the exact response string in the draft and archive, including CRLF and
  // Markdown fences. A native textarea may display normalized line endings;
  // only an explicit input event replaces this raw draft with operator edits.
  const source = leg.answer, source_sha256 = await sourceDigest(source);
  if (communication.run !== observedRun || !observedRun.legs.some(item => item === leg)) throw new Error('Wybrane żądanie zmieniło się podczas przenoszenia. Otwórz jego odpowiedź ponownie.');
  lpclTransfer.backups.push({draft: clone(D.drafts.lpcl || {}), candidate: clone(lpclTransfer.candidate), submit: clone(D.results.submit), panelTemplate: clone(D.results.panelTemplate)});
  lpclTransfer.candidate = {request_id: observedRun.request_id, plan_digest: observedRun.plan_digest, leg_id: leg.leg_id,
    conversation_id: leg.conversation_id || null, correlation_id: leg.correlation_id || leg.accepted?.correlation_id || null,
    answer_digest: leg.answer_digest || null, answer_digest_kind: 'BROKER_RECORDED_CANONICAL_JSON_STRING_DIGEST',
    source_sha256, source, target_surface: 'LPCL_PANEL_1_2', qualification: 'RAW_MODEL_RESPONSE_NOT_VALIDATED', authority_effect: 'NONE'};
  D.drafts.lpcl = {...(D.drafts.lpcl || {}), 'lpcl-surface': 'panel', 'panel-lpcl-source': source};
  D.results.submit = null; D.results.panelTemplate = null;
  await changeTab('lpcl');
  status('Przeniesiono pełną odpowiedź do LION LPCL Panel bez zmian. Poprzedni szkic zachowano do przywrócenia. Walidację uruchamiasz osobno.');
}
function restorePreviousLPCLDraft() {
  const backup = lpclTransfer.backups.pop();
  if (!backup) throw new Error('Brak wcześniejszego szkicu LPCL do przywrócenia.');
  D.drafts.lpcl = clone(backup.draft); lpclTransfer.candidate = clone(backup.candidate);
  D.results.submit = clone(backup.submit); D.results.panelTemplate = clone(backup.panelTemplate);
  render(); status('Przywrócono poprzedni szkic LPCL i jego powierzchnię. Nie wykonano walidacji ani rejestracji.');
}
function panelLPCLCandidateNotice() {
  const candidate = lpclTransfer.candidate;
  if (!candidate && !lpclTransfer.backups.length) return null;
  const unchanged = candidate && D.drafts.lpcl?.['panel-lpcl-source'] === candidate.source;
  return section('Propozycja SaaS · źródło do ręcznej walidacji',
    candidate ? el('div', {}, el('strong', {id: 'cd-lpcl-candidate-state'}, unchanged ? 'Szkic zawiera dokładną odpowiedź SaaS.' : 'Bieżący szkic różni się od oryginalnej odpowiedzi SaaS.'),
      note('Przeniesiono pełny tekst, łącznie ze znacznikami Markdown i zakończeniami wierszy. Jeśli odpowiedź zawiera objaśnienia lub znaczniki ``` usuń je ręcznie. Dopiero „Sprawdź w LION Panel” uruchamia walidację; propozycja nie jest uruchomionym programem.'),
      jsonDetails('Pochodzenie odpowiedzi: żądanie, gałąź i digests', candidate),
      button('Pobierz oryginalną odpowiedź SaaS', () => download('lion-lpcl-saas-response.txt', candidate.source, 'text/plain;charset=utf-8'), {id: 'cd-lpcl-candidate-download'})) : null,
    lpclTransfer.backups.length ? el('div', {}, note('Poprzedni szkic został zachowany. Przywrócenie odtworzy jego tekst i wybraną powierzchnię LPCL.'), button('Przywróć poprzedni szkic LPCL', restorePreviousLPCLDraft, {id: 'cd-lpcl-restore-draft'})) : null);
}
function editPanelLPCLSource(value) {
  draft()['panel-lpcl-source'] = value; D.results.submit = null;
  $('#cd-panel-lpcl-validation-result')?.replaceChildren(note('Źródło zmieniono. Sprawdź aktualny szkic ponownie w LION Panel.'));
  const indicator = $('#cd-lpcl-candidate-state');
  if (indicator && lpclTransfer.candidate) indicator.textContent = value === lpclTransfer.candidate.source ? 'Szkic zawiera dokładną odpowiedź SaaS.' : 'Bieżący szkic różni się od oryginalnej odpowiedzi SaaS.';
}
function communicationLegResult(leg) {
  const answer = typeof leg.answer === 'string' && leg.answer.trim() ? leg.answer : null;
  const rejected = rejectedBeforeSubmission(leg);
  const responseReceived = !rejected && leg.status === 'COMPLETED' && (answer || leg.kind === 'INTERNAL' || (leg.kind === 'WORKER' && leg.result?.status === 'COMPLETED'));
  const acceptedState = leg.accepted?.state || leg.accepted?.status;
  const acceptanceLabel = rejected ? 'Nie przyjęto pytania · odrzucono przed wysłaniem' : acceptedState ? communicationLabel(acceptedState) : leg.admitted_at ? 'Dopuszczenie zapisane' : ['PLANNED', 'BLOCKED'].includes(leg.status) ? 'Jeszcze nie przyjęto' : 'Zobacz zapis dopuszczenia';
  const transportState = leg.transport?.status || leg.transport?.state || leg.transport_status || (leg.status === 'WAITING_TRANSPORT_SLOT' ? leg.status : null);
  const transportLabel = rejected ? 'Nie wykonano transportu do SaaS' : leg.kind === 'INTERNAL' ? 'Wywołanie wewnętrzne' : transportState ? communicationLabel(transportState) : 'Brak osobnego potwierdzenia transportu';
  return el('article', {class: 'cd-route-result', 'data-result-leg': leg.leg_id},
    el('div', {class: 'cd-route-heading'}, el('strong', {}, `${leg.leg_id} · ${communicationKinds.find(([kind]) => kind === leg.kind)?.[1] || leg.kind}`), runtimeBadge(leg.status)),
    note(communicationLegLabel(leg)), deliveryObservationView(leg, 'communication-' + leg.leg_id),
    el('ol', {class: 'cd-delivery-stages', 'aria-label': 'Etapy gałęzi ' + leg.leg_id},
      el('li', {}, el('strong', {}, '1 · Przyjęcie'), el('span', {}, saasAcceptanceLabel(leg, acceptanceLabel))),
      el('li', {}, el('strong', {}, '2 · Transport'), el('span', {}, transportLabel)),
      el('li', {'data-answer-state': responseReceived ? 'RECEIVED' : 'NOT_CONFIRMED'}, el('strong', {}, '3 · Wynik'), el('span', {}, responseReceived ? 'Odebrano wynik tej gałęzi' : 'Brak potwierdzonej odpowiedzi końcowej'))),
    !rejected && leg.status === 'COMPLETED' && answer ? el('div', {class: 'cd-model-answer'}, answer) : null,
    leg.kind === 'LPCL' ? note('Kandydat LPCL wymaga osobnej walidacji i jawnej rejestracji. Efekt wykonawczy: NONE.') : null,
    !rejected && leg.kind === 'LPCL' && leg.status === 'COMPLETED' && answer ? button('Przenieś pełną odpowiedź do LPCL Panel', () => transferCommunicationLPCL(leg), {id: 'cd-communication-lpcl-' + leg.leg_id, class: 'primary'}) : null,
    leg.error ? el('p', {class: 'cd-inline-error'}, typeof leg.error === 'string' ? leg.error : pretty(leg.error)) : null,
    leg.diagnostic ? note(leg.diagnostic) : null,
    ['INTERNAL', 'WORKER'].includes(leg.kind) && leg.result ? jsonDetails(leg.kind === 'WORKER' ? 'Wynik związanego workera i potwierdzenie' : 'Wynik funkcji deterministycznej', leg.result, true) : null,
    !rejectedBeforeSubmission(leg) && leg.can_dispatch === true && ['WAITING_SESSION', 'CANONICAL_QUEUED', 'WAITING_TURN_READY', 'WAITING_TRANSPORT_SLOT'].includes(leg.status) ? button('Wykonaj transport tej gałęzi po sprawdzeniu sesji', () => transportCommunicationLeg(leg), {id: 'cd-communication-transport-' + leg.leg_id, class: 'primary'}) : null,
    jsonDetails('Tożsamość gałęzi, rozmowa, epoka i digests', leg));
}
function communicationRunView() {
  const value = communication.run;
  if (!value) return section('Stan i odpowiedzi', note('Przygotuj plan i wykonaj go albo wybierz żądanie z historii. Odczyt zapisanych żądań nie wysyła wiadomości.'));
  return section('Stan i odpowiedzi', el('div', {class: 'cd-plan-state'}, runtimeBadge(value.status), el('strong', {}, communicationLabel(value.status))),
    value.aggregation ? note('Agregacja: ' + (value.aggregation.rule || 'UNKNOWN') + ' · ' + (value.aggregation.status || 'UNKNOWN') + '. Wyniki gałęzi zachowują odrębne pochodzenie.') : null,
    communication.observedAt ? note('Ostatni odczyt: ' + new Date(communication.observedAt).toLocaleTimeString('pl-PL')) : null,
    ...(value.legs || []).map(communicationLegResult), jsonDetails('Żądanie, plan i pełny zapis brokera', value),
    actions(button('Otwórz trwałe rozmowy', () => changeTab('conversations')), button('Sesja SaaS / przeglądarka', () => changeTab('session'))));
}
async function saveCommunicationProfile() {
  const form = draft(), revision = Number(form['communication-profile-revision']);
  if (!Number.isInteger(revision) || revision < 1) throw new Error('Numer wersji promptu musi być dodatnią liczbą całkowitą.');
  const value = await api('/api/communication/profiles', {id: String(form['communication-profile-id'] || '').trim(), revision, title: String(form['communication-profile-title'] || '').trim(), purpose: form['communication-profile-purpose'] || 'DRONE', instructions: String(form['communication-profile-instructions'] || '').trim()});
  await refreshCommunication(); invalidateCommunication(); render(); status('Zapisano wersję promptu ' + (value.profile_ref || value.profile?.profile_ref || '') + '. Żadna gałąź nie została uruchomiona.');
}
function communicationProfileEditor() {
  return el('details', {class: 'cd-profile-editor'}, el('summary', {}, 'Profile dronów i LPCL · dodaj niezmienną wersję promptu'),
    el('div', {class: 'cd-two'}, field('Stałe ID profilu', input('communication-profile-id', 'drone.architect', 'text', {maxLength: 80})), field('Nowa wersja', input('communication-profile-revision', 2, 'number', {min: 1, max: 1000000}))),
    field('Nazwa', input('communication-profile-title', 'Architekt artefaktów', 'text', {maxLength: 160})), field('Zastosowanie', select('communication-profile-purpose', [['DRONE', 'Dron logiczny'], ['LPCL', 'Projektowanie LPCL']], 'DRONE')),
    field('Dokładna instrukcja', area('communication-profile-instructions', '', 5, {maxLength: 2400})), button('Zapisz wersję promptu', saveCommunicationProfile, {id: 'cd-communication-profile-save'}), note('Zapis wersji nie zmienia wcześniejszych planów. Aby użyć nowej wersji, wybierz ją i przygotuj nowy plan.'));
}
function renderCommunication() {
  const source = communicationSource(), catalog = communication.catalog, form = draft(), plan = communication.plan, limit = Math.min(4, Number(catalog?.max_parallel_legs) || 4);
  const mode = communication.legs.length > 1 ? 'Równolegle · osobne gałęzie i wyniki' : communication.legs[0]?.kind === 'INTERNAL' ? 'Wewnątrz artefaktu · funkcja deterministyczna' : communication.legs[0]?.route === 'SAAS' ? 'Na zewnątrz · kanoniczna rozmowa SaaS' : 'Model lokalny lub kontrakt wykonawcy';
  const planLegs = plan?.plan?.legs || plan?.legs || [];
  const runs = communication.requestId && !communication.runs.some(value => value.request_id === communication.requestId) ? [{request_id: communication.requestId, message: communication.plan?.plan?.message, status: communication.run?.status || communication.plan?.status || 'UNKNOWN'}, ...communication.runs] : communication.runs;
  $('#cd-body').replaceChildren(runtimeBanner(), ...[rejectionBanner(communication.run, 'communication')].filter(Boolean),
    el('div', {class: 'cd-communication-intro'}, el('div', {}, el('h3', {}, 'Broker komunikacji artefaktów'), note(mode)), actions(button('Odśwież katalog i stan', async () => { await refreshCommunication(); render(); configureObservation(); }, {'data-window-control':'refresh',id: 'cd-communication-refresh'}), button('Sesja / przeglądarka', () => changeTab('session')))),
    ...[communication.error ? el('p', {class: 'cd-inline-error', id: 'cd-communication-error'}, communication.error) : null].filter(Boolean),
    el('div', {class: 'cd-grid cd-communication-grid'}, section('Adres, zamiar i gałęzie',
      el('div', {class: 'cd-target'}, el('span', {}, 'Nadawca'), el('strong', {}, snapshot().project?.artifacts?.find(item => item.id === source.source.artifact_id)?.name || 'Operator Studio'), jsonDetails('Adres nadawcy i odwołanie do zaznaczenia', source)),
      field('Wiadomość / cel operacji', area('communication-message', '', 5, {maxLength: 4000, oninput: event => { draft()['communication-message'] = event.target.value; invalidateCommunication(); }})),
      field('Język odpowiedzi', select('communication-language', [['auto', 'Język wiadomości'], ['pl', 'Polski'], ['en', 'English']], 'auto', {onchange: invalidateCommunication})),
      el('div', {class: 'cd-route-list'}, ...communication.legs.map(renderCommunicationLeg)),
      actions(button('Dodaj równoległą gałąź', () => { communication.legs.push({leg_id: 'leg-' + communication.nextLeg++, kind: 'MODEL', route: 'SAAS'}); invalidateCommunication(); render(); }, {id: 'cd-communication-add-leg', disabled: communication.legs.length >= limit})),
      field('Warunek zebrania wyników', select('communication-aggregation', [['ALL', 'ALL · czekaj na wszystkie gałęzie'], ['FIRST_SUCCESS', 'FIRST_SUCCESS · pierwszy wynik, pozostałe nadal jawne']], 'ALL', {onchange: () => { invalidateCommunication(); render(); }})),
      el('details', {class: 'cd-json-details'}, el('summary', {}, 'Dodatkowy kontekst i semantyka 9D'), field('Dodatkowy kontekst · JSON', area('communication-context', '{}', 4, {class: 'cd-code', oninput: event => { draft()['communication-context'] = event.target.value; invalidateCommunication(); }})), field('Semantyka 9D · JSON', area('communication-axes', pretty(Object.fromEntries(axes.map(axis => [axis, null]))), 4, {class: 'cd-code', oninput: event => { draft()['communication-axes'] = event.target.value; invalidateCommunication(); }}))),
      actions(button('Przygotuj plan komunikacji', planCommunication, {id: 'cd-communication-plan', class: 'primary', disabled: !catalog})),
      plan ? el('div', {class: 'cd-communication-plan'}, el('h4', {}, 'Plan do wykonania'), note('Ten zapis wiąże adres, kontekst, wersje promptów i osobne gałęzie. Planowanie nie wysyła wiadomości.'),
        ...planLegs.map(leg => el('div', {class: 'cd-plan-leg'}, el('strong', {}, leg.leg_id), el('span', {}, `${leg.kind} · ${leg.route || 'wewnętrzny kontrakt'}`), runtimeBadge(leg.status || leg.admission_status || 'PLANNED'))),
        jsonDetails('Dokładny plan, ramka protokołu i digests', plan), button('Wykonaj dokładny plan', executeCommunication, {id: 'cd-communication-execute', class: 'primary', disabled: communication.run && communication.run.status !== 'PLANNED'})) : null,
      note(communication.planInput ? 'Każda zmiana wiadomości, gałęzi, promptu lub zaznaczenia wymaga nowego planu.' : 'Przygotuj plan przed wysłaniem.'),
      el('p', {id: 'cd-communication-plan-hint', class: 'cd-note'}, ''), communicationProfileEditor()),
    el('div', {}, section('Historia i obserwacja', field('Zapisane żądanie', el('select', {id: 'cd-communication-run-id', value: communication.requestId, onchange: event => run(() => openCommunicationRun(event.target.value))}, el('option', {value: ''}, 'Wybierz żądanie…'),
        ...runs.map(value => el('option', {value: value.request_id, selected: value.request_id === communication.requestId}, `${String(value.message || value.request_id).slice(0, 65)} · ${value.status || 'UNKNOWN'}`)))),
      actions(button('Odczytaj stan bez ponownego wysyłania', async () => { await observeCommunication(); render(); }, {id: 'cd-communication-observe', disabled: !communication.requestId})),
      el('label', {class: 'cd-observe'}, el('input', {id: 'cd-communication-poll', type: 'checkbox', checked: communication.polling && communicationNeedsObservation(communication.run), disabled: !communicationNeedsObservation(communication.run), onchange: event => { communication.polling = event.target.checked; configureObservation(); }}), el('span', {}, communicationNeedsObservation(communication.run) ? 'Odczytuj wybrane żądanie co 3 sekundy, gdy panel jest widoczny' : 'Zakończony zapis: automatyczny odczyt zatrzymano. Odczyt ręczny pozostaje dostępny.'))), communicationRunView())));
}
async function refreshBrowserSession() {
  try { communication.session = await api('/api/runtime/browser/session/status'); communication.sessionError = null; }
  catch (error) { communication.session = null; communication.sessionError = error.message || String(error); }
}
async function openBrowserSession(target) {
  communication.sessionResult = await api('/api/runtime/browser/session/open', {target});
  await refreshBrowserSession(); render(); status('Przeglądarka: ' + (communication.sessionResult.status || communication.sessionResult.state || 'wynik zapisany') + '. Otwarcie widoku nie wysyła wiadomości.');
}
function renderBrowserSession() {
  const value = communication.session, observed = value?.session_observed || 'NOT_OBSERVED';
  $('#cd-body').replaceChildren(runtimeBanner(), el('div', {class: 'cd-grid'}, section('Warstwa 7 · własna przeglądarka i sesja SaaS',
    note('Zaloguj się i rozwiąż wymagane kroki we własnym oknie przeglądarki LION. Studio otwiera przypięty profil; nie przejmuje tożsamości aktywnej karty.'),
    el('div', {class: 'cd-session-observation'}, el('div', {}, el('span', {}, 'Transport przeglądarkowy'), runtimeBadge(value?.transport_ready === true ? 'READY' : value ? 'NOT_READY' : 'UNKNOWN')),
      el('div', {}, el('span', {}, 'Odczyt interfejsu'), el('strong', {}, communicationLabel(observed)))),
    note(observed === 'COMPOSER_OBSERVED' ? 'Widoczny formularz nie potwierdza uprawnień konta, gotowości konkretnej rozmowy ani dostarczenia odpowiedzi.' : 'Zdrowy port HTTP nie jest dowodem zalogowania. Brak obserwacji pozostaje stanem nieznanym.'),
    actions(button('Sprawdź przeglądarkę i sesję', async () => { await refreshBrowserSession(); render(); }, {id: 'cd-session-check'}), button('Otwórz własną przeglądarkę · logowanie', () => openBrowserSession('login'), {id: 'cd-session-open-login', class: 'primary'}), button('Otwórz projekt SaaS w przeglądarce', () => openBrowserSession('project'), {id: 'cd-session-open-project'})),
    communication.sessionError ? el('p', {class: 'cd-inline-error'}, communication.sessionError) : null,
    actions(button('Wróć do komunikacji', () => changeTab('communication')), button('Usługi i diagnostyka startu', () => changeTab('services')))),
    section('Dowody i związanie rozmowy',
      el('dl', {class: 'cd-facts'}, ...[['Poświadczenie sesji', value?.session_attestation || 'NOT_ASSERTED'], ['Związanie kanoniczne', value?.canonical_binding || 'NOT_ASSERTED'], ['Źródło obserwacji', value?.observation_source || 'UNKNOWN'], ['Automatyczna kolejka', value?.automatic_queue_dispatch === false ? 'Wyłączona' : 'Nie potwierdzono']].map(([label, result]) => el('div', {}, el('dt', {}, label), el('dd', {}, code(result))))),
      note('Otwarcie logowania nie wykonuje żądania modelowego. Wysłanie dotyczy dokładnego żądania i rozmowy wybranych w brokerze; wynik odczytasz osobno dla każdej gałęzi.'),
      value ? jsonDetails('Pełny odczyt warstwy przeglądarkowej', value) : null, communication.sessionResult ? jsonDetails('Ostatnie otwarcie widoku', communication.sessionResult) : null)));
}

function selectedObjectArguments() {
  const target = currentTarget(), project = snapshot().project;
  if (!project || !target || !(target.artifact_id || target.relation_id)) throw new Error('Wybierz artefakt albo relację na scenie.');
  return {project, ...(target.artifact_id ? {artifact_id: target.artifact_id} : {relation_id: target.relation_id})};
}
function sameObjectProject(project) { return JSON.stringify(project) === JSON.stringify(snapshot().project); }
function invalidateObjectPlan() { D.objectPlan = null; D.results.objectAction = null; const button = $('#cd-object-execute'); if (button) button.disabled = true; }
async function loadObjectActions() {
  const input = clone(selectedObjectArguments());
  const catalog = await api('/api/core/object/actions', input);
  if (!sameObjectProject(input.project)) throw new Error('Model zmienił się podczas odczytu akcji. Odczytaj je ponownie.');
  D.objectActionsInput = input; D.objectActions = catalog;
  draft()['object-command'] = catalog.items.find(item => item.callable)?.command_id || '';
  draft()['object-arguments'] = '{}'; draft()['object-relation'] = ''; invalidateObjectPlan(); render();
}
async function prepareObjectAction() {
  const input = D.objectActionsInput, catalog = D.objectActions;
  if (!input || !catalog || !sameObjectProject(input.project)) throw new Error('Model zmienił się od odczytu akcji. Odczytaj akcje ponownie.');
  const form = draft(), request = {...clone(input), command_id: form['object-command'], registry_digest: catalog.registry_digest,
    arguments: JSON.parse(form['object-arguments'] || '{}'), ...(form['object-relation'] ? {relation_context_id: form['object-relation']} : {})};
  const plan = await api('/api/core/object/plan', request);
  if (!sameObjectProject(input.project) || D.objectActions !== catalog || plan.registry_digest !== catalog.registry_digest) throw new Error('Model lub katalog akcji zmienił się podczas przygotowania planu. Stary plan nie został zastosowany.');
  D.objectPlan = plan; draft()['lpcl-source'] = plan.source; D.results.lpcl = plan.compilation; D.program = null; D.results.objectAction = null;
  render(); status('Przygotowano kanoniczny zamiar LPCL. Provider wymaga oddzielnego jawnego wywołania.');
}
async function openObjectActions(context) {
  if (!context?.project || !context.command_id || !context.registry_digest || Boolean(context.artifact_id) === Boolean(context.relation_id)) throw new Error('Niepoprawny kontekst akcji obiektu.');
  const input = {project: clone(context.project), ...(context.artifact_id ? {artifact_id: context.artifact_id} : {relation_id: context.relation_id})};
  if (!sameObjectProject(input.project)) throw new Error('Model zmienił się od otwarcia menu. Otwórz menu ponownie.');
  const catalog = await api('/api/core/object/actions', input);
  if (!sameObjectProject(input.project) || catalog.registry_digest !== context.registry_digest) throw new Error('Model lub kontrakty zmieniły się podczas otwierania edytora. Odczytaj akcje ponownie.');
  const action = catalog.items.find(item => item.command_id === context.command_id);
  if (!action?.callable) throw new Error('Wybrana akcja nie ma dostępnego providera albo zgodnego kontraktu.');
  D.objectActionsInput = input; D.objectActions = catalog; invalidateObjectPlan(); D.program = null; D.results.lpcl = null;
  D.drafts.lpcl = {...D.drafts.lpcl, 'lpcl-surface': 'canonical', 'object-command': action.command_id, 'object-arguments': pretty(action.argument_defaults || {}), 'object-relation': '', 'lpcl-source': '', 'lpcl-name': 'Akcja obiektu'};
  await open('lpcl');
}
function objectActionPanel() {
  const catalog = D.objectActions, form = draft(), selected = catalog?.items?.find(item => item.command_id === form['object-command']);
  return section('LPCL na wybranym obiekcie · lokalny rdzeń',
    note('Opis, walidacja, symulacja i kompilacja procesów działają bez Mission Control. Port wykonawczy jest dostępny, gdy ma jawne związanie z providerem i zgodny kontrakt.'),
    button('Odczytaj akcje wybranego obiektu', loadObjectActions, {id: 'cd-object-actions'}),
    catalog ? el('div', {}, note('Przypięty obiekt: ' + (catalog.object_ref?.artifact_id || catalog.object_ref?.relation_id || 'UNKNOWN')), field('Akcja / port', select('object-command', catalog.items.map(item => [item.command_id, item.label + (item.callable ? '' : ' · NOT_BOUND')]), '', {onchange: () => { const item = catalog.items.find(a => a.command_id === draft()['object-command']); draft()['object-arguments'] = pretty(item?.argument_defaults || {}); draft()['object-relation'] = ''; invalidateObjectPlan(); render(); }})),
      selected?.incoming_relation_ids?.length ? field('Jawny kontrakt relacji wejściowej', select('object-relation', [['', 'Wybierz relację…'], ...selected.incoming_relation_ids.map(id => [id, id])], '', {onchange: () => { invalidateObjectPlan(); render(); }})) : null,
      field('Argumenty akcji — JSON', area('object-arguments', '{}', 3, {class: 'cd-code', oninput: event => { draft()['object-arguments'] = event.target.value; invalidateObjectPlan(); }})),
      button('Przygotuj LPCL i przypięte wywołanie', prepareObjectAction, {disabled: !selected?.callable, id: 'cd-object-plan'}),
      selected ? note('Połączenie: ' + selected.connection + ' · efekt providera: ' + selected.effects + ' · ' + selected.reason) : null) : null,
    D.objectPlan ? el('div', {}, jsonDetails('Przypięty plan i dokładne wywołanie CoreAPI', D.objectPlan), button('Wykonaj przypiętą akcję przez broker', executeObjectPlan, {class: 'primary', id: 'cd-object-execute'}), note('Program LPCL zapisuje zamiar obserwacji. Poniższe wywołanie korzysta z jawnego providera i jego kontraktu; nie rejestruje automatycznie misji.')) : null,
    D.results.objectAction ? resultView(D.results.objectAction, 'Receipt akcji obiektu') : null);
}
async function executeObjectPlan() {
  const plan = D.objectPlan;
  if (!plan) throw new Error('Najpierw przygotuj plan obiektu.');
  if (draft()['lpcl-source'] !== plan.source) throw new Error('Źródło LPCL zmieniło się po przygotowaniu zamiaru. Przygotuj plan obiektu ponownie.');
  const project = clone(snapshot().project);
  const current = await api('/api/core/commands', {project});
  if (!sameObjectProject(project)) throw new Error('Model zmienił się podczas sprawdzania planu. Odczytaj akcje i przygotuj plan ponownie.');
  if (current.registry?.digest !== plan.registry_digest) throw new Error('Model zmienił się po przygotowaniu planu. Odczytaj akcje i przygotuj plan ponownie.');
  D.results.objectAction = await api('/api/core/dispatch', plan.execution_request);
  render(); status('Akcja obiektu: ' + D.results.objectAction.status, D.results.objectAction.status !== 'COMPLETED');
}
async function openObjectPlan(plan) {
  if (!plan?.execution_request || !plan.source || !plan.registry_digest) throw new Error('Niepoprawny plan LPCL obiektu.');
  D.objectPlan = clone(plan); D.objectActions = null; D.objectActionsInput = null; D.program = null; D.results.lpcl = clone(plan.compilation); D.results.objectAction = null;
  D.drafts.lpcl = {...D.drafts.lpcl, 'lpcl-surface': 'canonical', 'lpcl-source': plan.source, 'lpcl-name': 'Akcja obiektu'};
  await open('lpcl');
}
function renderLPCL() {
  const program = D.program || {};
  if (draft()['lpcl-surface'] === 'panel') { renderPanelLPCL(); return; }
  $('#cd-body').replaceChildren(runtimeBanner(), panelLPCLCandidateNotice(), objectActionPanel(), lpclSurfacePicker(), el('div', {class: 'cd-grid'}, section('Dokładny program źródłowy · RUN / PHASE', savedPicker('programs', 'Zapisane programy LPCL', async id => { D.program = record(await api('/api/lpcl/program?id=' + encodeURIComponent(id))); D.results.lpcl = D.program.compilation || null; delete D.drafts.lpcl; render(); }),
    actions(button('Nowy / szablon kanoniczny', async () => { const response = await api('/api/lpcl/default'); D.program = null; D.results.lpcl = null; D.drafts.lpcl = {'lpcl-name': 'Program LPCL', 'lpcl-source': response.source}; render(); status('Wczytano szablon. Kompilacja i wykonanie są osobnymi etapami.'); }), button('Odśwież listę', async () => { await refreshList('programs'); render(); },{'data-window-control':'refresh'})),
    field('Nazwa programu', input('lpcl-name', program.name || 'Program LPCL')),
    field('Źródło LPCL', area('lpcl-source', program.source || '', 13, {class: 'cd-code', 'aria-label': 'Dokładne źródło LPCL'})),
    actions(button('Zapisz wersję źródła', async () => { const form = draft(); D.program = record(await api('/api/lpcl/programs', {document: {...(D.program || {}), name: form['lpcl-name'], source: form['lpcl-source']}, expected_revision: D.program?.revision || 0})); D.results.lpcl = D.program.compilation || null; await refreshList('programs'); delete D.drafts.lpcl; render(); status(`Zapisano program r${D.program.revision}.`); }, {id: 'cd-lpcl-save'}), button('Kompiluj kanonicznie', async () => { const source = draft()['lpcl-source']; D.results.lpcl = null; render(); D.results.lpcl = await api('/api/lpcl/compile', {source}); render(); status('Kompilacja: ' + (D.results.lpcl.status || 'zakończona')); }, {class: 'primary', id: 'cd-lpcl-compile'}), button('Pobierz źródło', () => download('lion-program.lpcl', draft()['lpcl-source'] || '', 'text/plain;charset=utf-8'))),
    note('Kompilacja wiąże dokładne bajty z IR i kontraktami faz. Nie rejestruje ani nie uruchamia misji federacji.')),
    section('Kompilator i kontrakty', note('Ten format tworzy lokalny CanonicalRun IR. Rejestracja w istniejącym panelu LION korzysta z osobnego formatu klucz=wartość, dostępnego w wyborze powierzchni LPCL.'), resultView(D.results.lpcl, 'Wynik kanonicznej kompilacji'),
      D.results.lpcl?.phase_contracts ? jsonDetails('Kontrakty faz', D.results.lpcl.phase_contracts, true) : null)));
}
function lpclSurfacePicker() {
  return field('Powierzchnia programu LPCL', select('lpcl-surface', [['canonical', 'Studio · kanoniczny RUN / PHASE'], ['panel', 'LION Panel · klucz=wartość / LPCL 1.2']], 'canonical', {onchange: renderLPCL}), 'Każda powierzchnia zachowuje własne źródło i digest. Wybór nie przekształca programu.');
}
async function sourceDigest(source) {
  if (!window.crypto?.subtle) throw new Error('Brak przeglądarkowego SHA-256. Otwórz Studio przez lokalny adres HTTP.');
  const digest = await window.crypto.subtle.digest('SHA-256', new TextEncoder().encode(source));
  return [...new Uint8Array(digest)].map(value => value.toString(16).padStart(2, '0')).join('');
}
function renderPanelLPCL() {
  $('#cd-body').replaceChildren(runtimeBanner(), panelLPCLCandidateNotice(), lpclSurfacePicker(), el('div', {class: 'cd-grid'}, section('LION LPCL Panel · źródło ingressu',
    actions(button('Wzór LPCL dla LION Panel', async () => { const value = await api('/api/runtime/lpcl/template'); draft()['panel-lpcl-source'] = value.source || ''; D.results.panelTemplate = value; D.results.submit = null; render(); status('Wczytano jawny szablon dla ingressu LION Panel.'); })),
    field('Źródło panelowe — dokładne bajty UTF-8', area('panel-lpcl-source', '', 15, {class: 'cd-code', 'aria-label': 'Źródło LPCL dla LION Panel', oninput: event => editPanelLPCLSource(event.target.value)})),
    actions(button('Sprawdź w LION Panel', () => submitPanelLPCL(false), {disabled: !runtimeCapability('lpcl_submit'), id: 'cd-panel-lpcl-validate'}),
      button('Zarejestruj w Mission Control', () => submitPanelLPCL(true), {class: 'primary', disabled: !runtimeCapability('lpcl_submit'), id: 'cd-panel-lpcl-submit'}),
      button('Pobierz źródło panelowe', () => download('lion-panel-program.lpcl', draft()['panel-lpcl-source'] || '', 'text/plain;charset=utf-8'))),
    note('Rejestracja jest jawną operacją istniejącego Mission Control. Nie aktywuje ani nie uruchamia misji. Błąd walidacji pozostaje wynikiem właściwego ingressu.')),
    section('Wynik rejestracji i pochodzenie', el('div', {id: 'cd-panel-lpcl-validation-result'}, D.results.submit ? resultView(D.results.submit, 'Odpowiedź rzeczywistego ingressu') : note('Wczytaj szablon i uzupełnij program, a następnie sprawdź go w podłączonym LION Panel.')),
      D.results.panelTemplate ? jsonDetails('Format i pochodzenie szablonu', D.results.panelTemplate) : null, panelLinks())));
}
async function submitPanelLPCL(register) {
  const source = String(draft()['panel-lpcl-source'] || '');
  if (!source.trim()) throw new Error('Uzupełnij źródło LPCL dla LION Panel.');
  const source_digest = await sourceDigest(source);
  D.results.submit = await api(register ? '/api/runtime/lpcl/submit' : '/api/runtime/lpcl/validate', {source, source_digest});
  await refreshRuntime(); render(); status(register ? 'Odebrano wynik rejestracji LPCL. Sprawdź status i digest w odpowiedzi ingressu.' : 'Odebrano rzeczywisty wynik walidacji LION Panel.');
}
function phaseView(phases) {
  const list = Array.isArray(phases) ? phases : Object.entries(phases || {}).map(([id, value]) => typeof value === 'object' ? {id, ...value} : {id, status: value});
  return el('ol', {class: 'cd-phases'}, ...list.map((phase, index) => el('li', {}, el('span', {class: 'cd-phase-number'}, String(index + 1).padStart(2, '0')), el('div', {}, el('strong', {}, phase.name || phase.stage || phase.phase || phase.phase_id || phase.id || 'Etap'), el('small', {}, phase.status || phase.state || phase.qualification || 'UNKNOWN')))));
}
function planView() {
  if (!D.plan) return note('Utwórz plan lub wczytaj go z historii.');
  const plan = D.plan, changes = plan.changes || [];
  return section('Plan i ramka komunikacji', el('div', {class: 'cd-plan-state'}, el('strong', {}, plan.status || 'PROPOSED'), code(plan.plan_id)),
    el('dl', {class: 'cd-facts'}, el('div', {}, el('dt', {}, 'Digest planu'), el('dd', {}, code(plan.plan_digest))), el('div', {}, el('dt', {}, 'Generacja bindingu'), el('dd', {}, code(plan.expected_generation)))),
    phaseView(plan.phases), ...changes.map(change => el('details', {class: 'cd-diff'}, el('summary', {}, change.path || 'Plik kandydata'), el('div', {class: 'cd-diff-meta'}, 'Oczekiwany stan: ', code(change.before_sha256 || 'CREATE ONLY')), el('pre', {class: 'cd-code-preview'}, change.after_text ?? change.after?.text ?? pretty(change)))),
    actions(button('Symuluj plan', async () => { D.results.broker = await api('/api/broker/simulate', {plan_id: plan.plan_id, plan_digest: plan.plan_digest}); render(); status('Symulacja planu: ' + (D.results.broker.status || 'zakończona')); }), button('Wykonaj w worktree brokera', executePlan, {class: 'primary', id: 'cd-broker-execute'})),
    plan.frame ? jsonDetails('Ramka protokołu + semantyka 9D', plan.frame) : null,
    D.results.broker ? resultView(D.results.broker, 'Symulacja planu') : null, jsonDetails('Pełny plan', plan));
}
function renderCode() {
  const bindingValues = [['', 'Wybierz binding…'], ...(D.lists.bindings || []).map(item => [item.id || item.binding_id, `${item.name || item.id || item.binding_id} · generacja ${item.generation}`])];
  $('#cd-body').replaceChildren(el('div', {class: 'cd-grid'}, section('Lokalny broker kandydatów', el('div', {class: 'cd-runtime'}, el('span', {class: 'cd-signal cd-local'}), el('div', {}, el('strong', {}, 'Efekty lokalne · zakres Studio'), el('small', {}, 'Kanoniczny runtime federacji: NOT_BOUND'))),
    field('Binding wykonawcy', select('broker-binding', bindingValues, D.binding?.id || D.binding?.binding_id || '', {onchange: async event => run(async () => { D.binding = (D.lists.bindings || []).find(item => (item.id || item.binding_id) === event.target.value) || null; render(); })})),
    actions(button('Utwórz własne worktree', async () => { const name = draft()['broker-binding-name'] || 'Studio candidate'; D.binding = record(await api('/api/broker/bindings', {name})); draft()['broker-binding'] = D.binding.id || D.binding.binding_id; await refreshList('bindings'); render(); status('Utworzono ograniczony zakres lokalnego brokera.'); }), button('Odśwież historię', async () => { await Promise.all([refreshList('bindings'), refreshList('plans'), refreshList('runs')]); render(); },{'data-window-control':'refresh'})),
    field('Nazwa nowego worktree', input('broker-binding-name', 'Studio candidate')),
    D.binding ? el('div', {class: 'cd-target'}, el('span', {}, 'Katalog zapisu brokera'), code(D.binding.root), el('small', {}, `Generacja ${D.binding.generation} · ${D.binding.status || 'lokalny zakres'}`)) : note('Utwórz binding, aby uzyskać rzeczywisty, ograniczony katalog kandydacki.'),
    field('Cel zmiany', input('broker-intent', 'Nowy kandydat artefaktu')),
    field('Ścieżka względna pliku', input('broker-path', 'candidate.py')),
    field('Oczekiwany SHA-256 istniejącego pliku', input('broker-before', '', 'text', {placeholder: 'Puste = utwórz nowy plik'})),
    button('Odczytaj plik i przypnij jego SHA-256', async () => { const form = draft(), bindingId = form['broker-binding']; if (!bindingId) throw new Error('Najpierw wybierz binding.'); const value = await api('/api/broker/read?binding_id=' + encodeURIComponent(bindingId) + '&path=' + encodeURIComponent(form['broker-path'])); form['broker-before'] = value.sha256 || ''; if (value.exists) form['broker-source'] = value.text; render(); status(value.exists ? 'Wczytano rzeczywiste bajty i SHA-256 pliku.' : 'Plik nie istnieje — plan będzie CREATE ONLY.'); }),
    field('Kod / nowe bajty UTF-8', area('broker-source', '# Kandydat artefaktu LION\ndef transform(value):\n    return value * 2\n', 7, {class: 'cd-code'})),
    el('details', {}, el('summary', {}, 'Zaawansowane: wiele plików i semantyka 9D'), field('Zmiany — tablica JSON (opcjonalna)', area('broker-changes', '', 4, {class: 'cd-code', placeholder: '[{"path":"candidate.py","before_sha256":null,"after_text":"..."}]'})), field('Osie semantyczne 9D — JSON', area('broker-axes', '{}', 3, {class: 'cd-code'}))),
    button('Przygotuj dokładny plan', proposePlan, {class: 'primary', id: 'cd-broker-propose'}),
    note('Broker zapisuje kod jako kandydata w pokazanym worktree. Nie uruchamia dowolnego polecenia shell ani nie wdraża control plane.')),
    section('Plan, wykonanie i receipt', savedPicker('plans', 'Historia planów', async id => { D.plan = record(await api('/api/broker/plan?id=' + encodeURIComponent(id))); D.receipt = null; D.results.broker = null; render(); status('Wczytano dokładny plan z historii.'); }),
      savedPicker('runs', 'Historia wykonania / receipt', async id => { D.receipt = record(await api('/api/broker/run?id=' + encodeURIComponent(id))); render(); }),
      planView(), D.receipt ? section('Efekt i odczyt rezultatu', el('div', {class: 'cd-plan-state'}, el('strong', {}, D.receipt.status), code(D.receipt.run_id)), phaseView(D.receipt.phases), jsonDetails('Receipt oraz readback plików', D.receipt, true)) : null)));
}
async function proposePlan() {
  const form = draft(), binding = (D.lists.bindings || []).find(item => (item.id || item.binding_id) === form['broker-binding']) || D.binding;
  if (!binding) throw new Error('Wybierz lub utwórz binding lokalnego brokera.');
  const changes = String(form['broker-changes'] || '').trim() ? JSON.parse(form['broker-changes']) : [{path: form['broker-path'], before_sha256: String(form['broker-before'] || '').trim() || null, after_text: form['broker-source']}];
  D.plan = record(await api('/api/broker/plans', {binding_id: binding.id || binding.binding_id, expected_generation: binding.generation, changes, intent: form['broker-intent'], semantic9d: JSON.parse(form['broker-axes'] || '{}'), project_ref: {project_id: snapshot().project?.project_id, revision: snapshot().project?.revision}}));
  D.receipt = null; D.results.broker = null; await refreshList('plans'); render(); status('Plan gotowy do inspekcji i symulacji.');
}
async function executePlan() {
  const plan = D.plan; D.receipt = record(await api('/api/broker/execute', {plan_id: plan.plan_id, plan_digest: plan.plan_digest, expected_generation: plan.expected_generation}));
  await Promise.all([refreshList('bindings'), refreshList('runs')]); D.binding = D.lists.bindings.find(item => (item.id || item.binding_id) === plan.binding_id) || D.binding;
  render(); status(`Broker: ${D.receipt.status}. Odczyt rezultatu jest w receipt.`);
}
function renderCore() {
  const commands = D.commands, values = commands.map(command => [command.id, (command.name || command.id) + (command.callable === false ? ' · NOT_BOUND' : '')]);
  const form = draft();
  if (!commands.some(command => command.id === form['core-operation'])) form['core-operation'] = commands[0]?.id || '';
  const command = commands.find(item => item.id === form['core-operation']);
  const relations = command?.kind === 'port' ? (snapshot().project?.relations || []).filter(relation => ['dataflow', 'exposes'].includes(relation.kind) && relation.target?.artifact_id === command.artifact_id && relation.target?.tile_id === command.tile_id && relation.target?.port_id === command.port_id) : [];
  if (!relations.some(relation => relation.id === form['core-relation'])) form['core-relation'] = '';
  const broker = D.coreBroker || {};
  $('#cd-body').replaceChildren(el('div', {class: 'cd-grid'}, section('Niezależna powierzchnia poleceń', note('Te same providery mogą działać z UI i przez HTTP. Argumenty są typowane i ograniczone przez provider. Wywołanie nie jest automatycznie efektem kodu.'),
    el('dl', {id: 'cd-core-broker-identity', class: 'cd-facts'}, ...[['Broker', broker.broker_id], ['Transport', broker.transport], ['Model zewnętrzny', broker.external_model], ['Federacja produkcyjna', broker.production_federation]].map(([label, value]) => el('div', {}, el('dt', {}, label), el('dd', {}, code(value))))),
    field('Operacja', select('core-operation', values, values[0]?.[0] || '', {onchange: () => { const command = commands.find(item => item.id === draft()['core-operation']); draft()['core-arguments'] = pretty(command?.argument_defaults || {}); draft()['core-relation'] = ''; render(); }})),
    command?.kind === 'port' ? field('Kontekst relacji wejściowej', select('core-relation', [['', 'Bez relacji — wywołanie bezpośrednie'], ...relations.map(relation => [relation.id, `${relation.name || relation.id} · ${relation.kind}`])], ''), relations.length ? 'Ten port ma relacje wejściowe. Wybierz właściwą relację: broker sprawdzi jej kontrakt, rewizje i bramkę. Brak wyboru zostanie odrzucony.' : 'Brak przychodzących relacji dataflow/exposes dla tego portu.') : null,
    field('Argumenty — JSON', area('core-arguments', '{}', 8, {class: 'cd-code'})),
    actions(button('Wywołaj provider', async () => { const command = commands.find(item => item.id === draft()['core-operation']), relationId = draft()['core-relation']; D.results.core = await api('/api/core/dispatch', {operation: draft()['core-operation'], arguments: JSON.parse(draft()['core-arguments'] || '{}'), project: snapshot().project, registry_digest: D.registry?.digest, ...(command?.revision !== undefined ? {revision: command.revision} : {}), ...(relationId ? {relation_id: relationId} : {})}); render(); status('Provider: ' + D.results.core.status, D.results.core.status !== 'COMPLETED'); }, {class: 'primary', id: 'cd-core-dispatch'}), button('Odśwież katalog poleceń', async () => { await loadCommands(); render(); },{'data-window-control':'refresh'})),
    D.registry ? el('div', {class: 'cd-target'}, el('span', {}, 'Rejestr wyprowadzony z bieżącego modelu'), code(D.registry.digest), el('small', {}, `${D.registry.commands?.length || 0} adresów · 14 ról ścian`)) : null,
    jsonDetails('Kontrakty dostępnych poleceń', commands),
    el('details', {}, el('summary', {}, 'Pipeline ograniczonych kroków'), field('Pipeline — JSON', area('core-pipeline', '{"steps":[{"id":"validate","operation":"model.validate","arguments":{}}]}', 6, {class: 'cd-code'})), button('Wykonaj pipeline', async () => { const body = JSON.parse(draft()['core-pipeline']); D.results.core = await api('/api/core/pipeline', {...body, project: snapshot().project}); render(); status('Pipeline: ' + D.results.core.status, D.results.core.status !== 'COMPLETED'); }))),
    resultView(D.results.core, 'Wynik providera / pipeline')));
}
async function loadCommands() { const response = await api('/api/core/commands', {project: snapshot().project}); D.registry = response.registry || null; D.coreBroker = response.broker || null; D.commands = [...(D.registry?.commands || []), ...(response.providers || []).map(provider => ({...provider, id: provider.provider_ref, name: 'Provider · ' + provider.provider_ref, callable: true}))]; }
function renderHolomosaic() {
  const host = $('#cd-body');
  if (window.LionCommunication) window.LionCommunication.mountChat(host);
  else { host.replaceChildren(note('Broker holomozaikowy — ładowanie wspólnego konfiguratora…')); window.addEventListener('lion:communication-ready', () => { if (D.tab === 'holomosaic') window.LionCommunication.mountChat(host); }, {once:true}); }
}

let metaSbomPanel = null;

function renderMetaSbom() {
  const body = $('#cd-body');
  if (!metaSbomPanel) { body.replaceChildren(note('Wczytywanie META-SBOM…')); return; }
  if (!body.contains(metaSbomPanel.element)) body.replaceChildren(metaSbomPanel.element);
}
function leaveMetaSbom() {
  metaSbomPanel?.dispose();
  metaSbomPanel = null;
}
function render() {
  for (const key of ['communication','models','conversations','session']) { const node=$('#cd-tab-'+key); if(node) node.hidden=!D.legacyVisible && D.tab!==key; }
  for (const node of $('#cd-tabs').children) { const active = node.dataset.cdTab === D.tab; node.setAttribute('aria-selected', active); node.tabIndex = active || !node.dataset.cdTab ? 0 : -1; }
  $('#cd-body').setAttribute('aria-labelledby', 'cd-tab-' + D.tab); $('#cd-error').replaceChildren(); updateContext();
  ({'meta-sbom': renderMetaSbom, holomosaic: renderHolomosaic, communication: renderCommunication, session: renderBrowserSession, factory: renderFactory, descriptions: renderDescription, algorithms: renderAlgorithms, lpcl: renderLPCL, missions: renderRuntimeMissions, fleet: renderFleet, models: renderModels, conversations: renderConversations, runtime: renderRuntime, code: renderCode, core: renderCore, services: renderServices})[D.tab]();
  if (D.busy) { $('#cd-body').inert = true; $('#cd-body').setAttribute('aria-busy', 'true'); }
}
async function changeTab(tab, metaRequest = null) {
  if (!tabs.some(([key]) => key === tab)) throw new Error('Nieznana zakładka Autonomy: ' + tab);
  if (D.tab === 'holomosaic' && tab !== 'holomosaic') { window.LionCommunication?.unmountChat(); $('#cd-body').classList.remove('cm-chat'); }
  if (D.tab === 'meta-sbom' && (tab !== 'meta-sbom' || metaSbomPanel?.target !== metaRequest)) leaveMetaSbom();
  D.tab = tab; render();
  if (tab === 'meta-sbom') {
    const {createMetaSbomPanel} = await import('./meta-sbom.js');
    if (!D.open || D.tab !== tab) return;
    metaSbomPanel ||= createMetaSbomPanel(api, metaRequest);
    renderMetaSbom();
    await metaSbomPanel.refresh();
    if (D.open && D.tab === tab) status('Odczyt nie podejmuje decyzji za operatora.');
    return;
  }
  const types = {descriptions: ['descriptions'], algorithms: ['algorithms'], lpcl: ['programs'], code: ['bindings', 'plans', 'runs']}[tab] || [];
  await Promise.all(types.map(type => refreshList(type)));
  if (tab === 'communication') await refreshCommunication();
  if (tab === 'session') await refreshBrowserSession();
  if (tab === 'factory') await factoryHeads();
  if (tab === 'services') await refreshServices();
  if (tab === 'conversations') await refreshSaasTurns();
  if (tab === 'core') await loadCommands();
  if (runtimeTabs.has(tab) && (!D.runtimeStatus || !D.runtimeAt || Date.now() - D.runtimeAt > 15000)) await refreshRuntime();
  if (tab === 'conversations') { await refreshCanonicalConversations(); await observeCanonicalConversation(); }
  if (tab === 'models' && D.drafts.models?.['model-provider'] === 'saas' && modelSaas.requestId) await observeModelSaas();
  configureObservation();
  render(); status(tab === 'communication' ? 'Zaplanuj komunikację, obejrzyj każdą gałąź i wykonaj dokładne żądanie. Odczyt stanu nie ponawia wysyłania.' : tab === 'session' ? 'Widoczny formularz jest obserwacją interfejsu. Stan sesji i związanie rozmowy wymagają osobnych dowodów.' : tab === 'factory' ? 'Odczytaj obiekt, zbuduj jawne relacje i przeprowadź skończony eksperyment. Wszystkie operacje przechodzą przez brokera.' : runtimeTabs.has(tab) ? 'Stan pochodzi z odczytu skonfigurowanych usług. „Połączenie” pokazuje źródła i możliwości.' : 'Wybierz istniejący rekord lub przygotuj nowy.');
  $('#cd-tab-' + tab)?.scrollIntoView({block: 'nearest', inline: 'nearest'});
}
async function open(tab = D.tab, metaRequest = null) {
  const deck=$('#control-deck');D.open=true;deck.hidden=false;
  if(!deck.open)deck.showModal();
  $('#control-deck-button').setAttribute('aria-expanded','true');
  configureObservation();await changeTab(tab,metaRequest);if(!metaRequest)$('#cd-tab-'+D.tab)?.focus();
}
async function openMetaRequest(digest,onRead) {
  if (!/^[a-f0-9]{64}$/.test(digest)) throw Error('Nieprawidłowy identyfikator wniosku META-SBOM.');
  if (D.busy) throw Error('Autonomy wykonuje operację. Spróbuj ponownie po jej zakończeniu.');
  const target={digest,onRead};
  await run(()=>open('meta-sbom',target));
  if (D.open && metaSbomPanel?.target===target) metaSbomPanel.focusRequest();
}
function close() {
  leaveMetaSbom();
  window.LionCommunication?.unmountChat();D.open=false;configureObservation();
  const deck=$('#control-deck');if(deck.open)deck.close();deck.hidden=true;
  $('#control-deck-button').setAttribute('aria-expanded','false');
  if(!document.querySelector('dialog[open]'))$('#control-deck-button').focus();
}
function mount() {
  const deck = el('dialog', {id:'control-deck',class:'control-deck studio-workspace-panel',hidden:true,'aria-labelledby':'cd-title','data-workspace-mode':'autonomy'},
    el('header',{class:'cd-header'},el('div',{},el('span',{class:'cd-eyebrow'},'0!n / AUTOMATYZACJA I ŚRODOWISKO'),el('h2',{id:'cd-title'},'Autonomy')),el('span',{class:'cd-header-state'},'MODEL → PLAN → EFEKT → DOWÓD'),button('×',close,{id:'cd-close','aria-label':'Zamknij Autonomy (Esc)',title:'Zamknij (Esc)'})),
    el('div', {id: 'cd-context', class: 'cd-context'}), el('nav', {id: 'cd-tabs', class: 'cd-tabs', role: 'tablist', 'aria-label': 'Funkcje Autonomy'}, ...tabs.map(([id, label]) => button(label, () => changeTab(id), {id: 'cd-tab-' + id, role: 'tab', 'aria-controls': 'cd-body', 'aria-selected': id === D.tab, 'data-cd-tab': id, tabindex: id === D.tab ? 0 : -1}))),
    el('div', {id: 'cd-progress', class: 'cd-progress', hidden: true}, 'Przetwarzanie…'), el('div', {id: 'cd-body', class: 'cd-body', role: 'tabpanel', 'aria-labelledby': 'cd-tab-communication'}),
    el('footer', {class: 'cd-footer'}, el('p', {id: 'cd-status', role: 'status', 'aria-live': 'polite'}, 'Wybierz funkcję.'), el('div', {id: 'cd-error'})));
  document.body.append(deck);
  deck.addEventListener('cancel',event=>{event.preventDefault();close();});
  deck.addEventListener('close',()=>{if(D.open&&!deck.dataset.selfSuspended)close();});
  $('#control-deck-button').addEventListener('click', () => { if (D.open) close(); else run(() => open()); });
  $('#cd-tabs').addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault(); const children = [...$('#cd-tabs').children].filter(node=>!node.hidden); let index = children.indexOf(document.activeElement);
    index = event.key === 'Home' ? 0 : event.key === 'End' ? children.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + children.length) % children.length;
    children[index].focus(); children[index].click();
  });
  window.addEventListener('lion:statechange', updateContext);
  window.addEventListener('keydown', event => {
    if (!D.open || !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 's' || !$('#control-deck').contains(document.activeElement)) return;
    event.preventDefault(); event.stopImmediatePropagation();
    if (D.busy) return;
    const saveButton = {descriptions: '#cd-description-save', algorithms: '#cd-algorithm-save', lpcl: draft()['lpcl-surface'] === 'panel' ? null : '#cd-lpcl-save'}[D.tab];
    if (saveButton) $(saveButton)?.click();
    else status('Ten panel nie zapisuje projektu skrótem. Użyj jawnego przycisku planu lub wywołania.');
  }, {capture: true});
  window.LionControlDeck = {openMetaRequest, open: tab => run(() => open(tab)), openObjectPlan: plan => run(() => openObjectPlan(plan)), openObjectActions: context => run(() => openObjectActions(context)), close, refreshRuntime: () => run(async () => { await refreshRuntime(); if (D.open) render(); }), get state() { return clone({open: D.open, tab: D.tab, busy: D.busy, target: D.target, description: D.description, algorithm: D.algorithm, program: D.program, plan: D.plan, receipt: D.receipt, results: D.results, runtimeStatus: D.runtimeStatus, runtimeSnapshot: D.runtimeSnapshot, observing: D.observing, factory, communication, modelSaas, modelChannels, lpclTransfer}); }};
}
mount();

const legacyToggle = document.createElement('button'); legacyToggle.textContent = 'Historia integracji'; legacyToggle.type='button'; legacyToggle.addEventListener('click',()=>{D.legacyVisible=!D.legacyVisible;render();}); document.querySelector('#cd-tabs')?.append(legacyToggle);
