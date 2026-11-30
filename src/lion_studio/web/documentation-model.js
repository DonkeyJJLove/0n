/* Versioned source/documentation bindings; all edits pass the shared broker. */
const $ = selector => document.querySelector(selector);
const state = {query: '', offset: 0, limit: 30, result: null, selected: null, preview: null, busy: false,
  form: {source_path: '', doc_path: 'docs/model/examples/affine.function.json', symbol: '', artifact_id: ''}};
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value === true ? '' : String(value));
  }
  for (const child of children.flat(Infinity)) if (child !== undefined && child !== null && child !== false)
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
}
const pretty = value => JSON.stringify(value, null, 2);
const json = (name, value, open = false) => el('details', {open}, el('summary', {}, name), el('pre', {}, pretty(value)));
const button = (label, fn, attrs = {}) => el('button', {type: 'button', onclick: () => run(fn), ...attrs}, label);
function message(text, error = false) { $('#dm-status').textContent = text; $('#dm-status').classList.toggle('dm-error', error); }
async function api(operation, body, query) {
  if (typeof window.LionStudio?.apiWorkbench !== 'function') throw new Error('Studio jeszcze się uruchamia.');
  const suffix = query ? '?' + new URLSearchParams(Object.entries(query).filter(([, value]) => value !== undefined && value !== null)).toString() : '';
  return window.LionStudio.apiWorkbench('/api/documentation/' + operation + suffix, body);
}
async function run(fn) {
  if (state.busy) return;
  state.busy = true; $('#dm-body').inert = true; $('#dm-progress').hidden = false;
  try { return await fn(); }
  catch (error) { message(error.message || String(error), true); }
  finally { state.busy = false; $('#dm-body').inert = false; $('#dm-progress').hidden = true; }
}
function formField(label, key, hint) {
  return el('label', {class: 'dm-field'}, el('span', {}, label),
    el('input', {id: 'dm-' + key, value: state.form[key], autocomplete: 'off', oninput: event => { state.form[key] = event.target.value; }}),
    el('small', {}, hint));
}
function renderForm() {
  $('#dm-form').replaceChildren(el('h3', {}, state.selected ? 'Przypięte powiązanie' : 'Nowe powiązanie'),
    formField('Plik źródłowy', 'source_path', 'Ścieżka względna w aktywnym repozytorium'),
    formField('Dokument modelu', 'doc_path', 'Wersjonowany plik wewnątrz docs/model'),
    formField('Symbol Python', 'symbol', 'Opcjonalnie: funkcja albo Klasa.metoda'),
    formField('ID artefaktu', 'artifact_id', 'Opcjonalny odnośnik do tożsamości artefaktu'),
    el('div', {class: 'dm-actions'}, button(state.selected ? 'Przypnij nową rewizję' : 'Przypnij źródło i opis', saveLink, {id: 'dm-save'}),
      button('Nowe powiązanie', () => { state.selected = null; state.preview = null; renderForm(); $('#dm-detail').replaceChildren(); }, {id: 'dm-new'})),
    el('p', {class: 'dm-note'}, 'Przypięcie zapisuje hashe i obserwację AST w bazie. Nie zmienia plików i nie potwierdza zgodności działania.'));
}
function renderList() {
  const result = state.result || {items: [], total: 0};
  $('#dm-count').textContent = `${result.total} powiązań · ${result.items.length ? state.offset + 1 : 0}–${Math.min(state.offset + result.items.length, result.total)}`;
  $('#dm-list').replaceChildren(...result.items.map(link => button([
    link.source_path, link.symbol ? ' :: ' + link.symbol : '', '\n↔ ', link.doc_path, '\nrewizja ', link.revision].join(''),
    () => selectLink(link), {class: 'dm-link' + (state.selected?.id === link.id ? ' selected' : ''), 'aria-pressed': state.selected?.id === link.id ? 'true' : 'false'})));
  if (!result.items.length) $('#dm-list').append(el('p', {class: 'dm-note'}, 'Brak powiązań. Uzupełnij ścieżki i przypnij istniejące źródło do dokumentu modelu. Indeks startowy jest dostępny pod „Punkt wejścia”.'));
  $('#dm-previous').disabled = state.offset === 0; $('#dm-next').disabled = state.offset + state.limit >= result.total;
}
async function loadList() {
  state.result = await api('list', undefined, {query: state.query, offset: state.offset, limit: state.limit}); renderList();
}
async function selectLink(link) {
  state.selected = structuredClone(link); state.preview = null;
  for (const key of Object.keys(state.form)) state.form[key] = link[key] || '';
  renderForm(); renderList();
  const host = $('#dm-detail'); host.replaceChildren(el('h3', {}, 'Audyt i rozwój powiązania'),
    el('p', {class: 'dm-note'}, 'Zgodność hashy opisuje te konkretne bajty. Sygnatura AST nie jest dowodem zgodności algorytmu.'),
    el('div', {class: 'dm-actions'}, button('Sprawdź aktualność', auditSelected, {id: 'dm-audit'}), button('Historia', historySelected, {id: 'dm-history'}),
      button('Kod → obserwacja dokumentacji', reconcile, {id: 'dm-reconcile'})),
    json('Przypięte źródło, Git i kontrakty', link));
  await auditSelected();
}
async function saveLink() {
  const args = {...state.form, expected_revision: state.selected?.revision || 0};
  if (state.selected) args.id = state.selected.id;
  // Existing contract/knowledge references are preserved by revision edits.
  if (state.selected?.contract_refs) args.contract_refs = state.selected.contract_refs;
  if (state.selected?.knowledge_ref) args.knowledge_ref = {id: state.selected.knowledge_ref.id, revision: state.selected.knowledge_ref.revision};
  const result = await api('link', args); await loadList(); await selectLink(result.link);
  message('Zapisano rewizję powiązania. Pliki źródłowe pozostały bez zmian.');
}
function replaceOutput(kind, value) {
  let host = $('#dm-output');
  if (!host) { host = el('section', {id: 'dm-output'}); $('#dm-detail').append(host); }
  host.replaceChildren(json(kind, value, true));
}
async function auditSelected() {
  if (!state.selected) throw new Error('Wybierz powiązanie.');
  const result = await api('audit', undefined, {id: state.selected.id}); replaceOutput('Wynik porównania', result);
  message(result.items[0]?.status === 'CURRENT' ? 'Przypięte bajty i sygnatura są aktualne.' : 'Wykryto rozbieżność. Historia pozostaje zachowana.');
}
async function historySelected() {
  if (!state.selected) throw new Error('Wybierz powiązanie.');
  replaceOutput('Historia powiązania', await api('history', undefined, {id: state.selected.id, limit: 100}));
}
function showPreview(preview) {
  state.preview = preview;
  $('#dm-preview').replaceChildren(el('h3', {}, 'Propozycja zmiany · bez wykonania'),
    el('p', {class: 'dm-note'}, 'Przeczytaj pełny plan. Następny przycisk przekazuje go do wspólnego brokera plików; wykonanie i przywracanie znajdują się w eksploratorze.'),
    button('Przekaż do przeglądu brokera', review, {id: 'dm-review'}), json('Pełna propozycja i przypięcia', preview, true));
  message('Utworzono podgląd. Nie zmieniono plików.');
}
async function reconcile() {
  if (!state.selected) throw new Error('Wybierz powiązanie z symbolem Python.');
  showPreview(await api('reconcile-plan', {link_id: state.selected.id, expected_revision: state.selected.revision}));
}
async function materialize() {
  if (!state.form.doc_path) throw new Error('Wskaż specyfikację lion.function-spec/v1 w docs/model.');
  showPreview(await api('materialize-plan', {doc_path: state.form.doc_path}));
}
async function review() {
  const fn = window.LionSourceExplorer?.reviewPlanArgs || window.LionStudio?.reviewSourcePlanArgs;
  if (!state.preview || typeof fn !== 'function') throw new Error('Eksplorator brokera nie jest jeszcze gotowy. Zachowaj propozycję i otwórz eksplorator plików.');
  const result = await fn(structuredClone(state.preview.source_plan_args), {origin: 'documentation-model'});
  if (result !== false) $('#documentation-model').close();
}
async function entrypoint() {
  const status = await api('status'); replaceOutput('Punkt wejścia i dostępne profile', status);
  message('Odczytano indeks docs/model. Sam odczyt nie tworzy powiązań i nie wykonuje operacji.');
}
async function open(options = {}) {
  for (const key of Object.keys(state.form)) if (typeof options[key] === 'string') state.form[key] = options[key];
  if (options.source_path) state.selected = null;
  const dialog = $('#documentation-model'); if (!dialog.open) dialog.showModal(); renderForm();
  return run(async () => { await loadList(); if (!state.result.total) await entrypoint(); });
}
function mount() {
  const dialog = el('dialog', {id: 'documentation-model', 'aria-labelledby': 'dm-title'},
    el('header', {class: 'dm-header'}, el('div', {}, el('span', {class: 'eyebrow'}, 'ŹRÓDŁO ↔ DOKUMENTACJA ↔ HISTORIA'), el('h2', {id: 'dm-title'}, 'Dokumentacja modelu')),
      el('button', {type: 'button', onclick: () => dialog.close(), 'aria-label': 'Zamknij dokumentację'}, '×')),
    el('p', {id: 'dm-status', role: 'status', 'aria-live': 'polite'}, 'Wersjonowane powiązania w jednej bazie; treść dokumentacji w Git.'),
    el('p', {id: 'dm-progress', hidden: true}, 'Odczytywanie…'),
    el('div', {id: 'dm-body'}, el('nav', {class: 'dm-toolbar'},
      el('form', {onsubmit: event => { event.preventDefault(); state.offset = 0; run(loadList); }},
        el('input', {id: 'dm-query', type: 'search', placeholder: 'Szukaj źródła, symbolu, dokumentu, ID…', 'aria-label': 'Szukaj powiązań dokumentacji', oninput: event => { state.query = event.target.value; }}), el('button', {type: 'submit'}, 'Szukaj')),
      button('Punkt wejścia', entrypoint, {id: 'dm-entrypoint'}), button('Opis → podgląd kodu', materialize, {id: 'dm-materialize'})),
      el('div', {class: 'dm-columns'}, el('aside', {}, el('p', {id: 'dm-count'}), el('div', {id: 'dm-list'}),
        el('div', {class: 'dm-actions'}, button('Poprzednie', async () => { state.offset = Math.max(0, state.offset - state.limit); await loadList(); }, {id: 'dm-previous'}), button('Następne', async () => { state.offset += state.limit; await loadList(); }, {id: 'dm-next'}))),
        el('section', {id: 'dm-form'}), el('section', {id: 'dm-detail'})), el('section', {id: 'dm-preview'})));
  document.body.append(dialog);
  const launcher = el('button', {type: 'button', onclick: () => { open(); }, id: 'documentation-model-button', 'aria-controls': 'documentation-model', 'aria-haspopup': 'dialog','aria-label':'Otwórz dokumentację modelu'}, 'Dokumentacja');
  const commands = document.querySelector('.commandbar .commands:last-child') || document.querySelector('.commandbar') || document.querySelector('.commands:last-child');
  if (commands) commands.prepend(launcher);
  window.LionDocumentation = Object.freeze({open});
}
mount();
