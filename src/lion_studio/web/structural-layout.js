/* Structural measurements belong to a versioned profile, never to hidden
 * camera heuristics. The Python core computes the graph; this module presents
 * its measurements and requests an explicit, undoable view edit through host. */

export const LAYOUT_SCHEMA = 'lion.structural-layout/v1';
export const LAYOUT_PROFILE = 'dependency_layers/v1';

export function formatMetric(value, unit = '', digits = 3) {
  if (value === null || value === undefined || typeof value !== 'number' || !Number.isFinite(value)) return 'UNKNOWN';
  const rounded = Number(value.toFixed(Math.max(0, Math.min(6, digits))));
  return `${Object.is(rounded, -0) ? 0 : rounded}${unit ? ' ' + unit : ''}`;
}

export function inspectLayout(result, selection) {
  if (!result || result.schema !== LAYOUT_SCHEMA) return [];
  const id = typeof selection === 'string' ? selection : selection?.id;
  const relation = selection?.type === 'relation';
  const record = result.metrics?.[relation ? 'relations' : 'nodes']?.find(row => row.id === id);
  if (!record) return [];
  const applied = result.status === 'APPLIED_TO_COPY';
  const direction = applied ? record.result_direction : record.direction;
  if (relation) return [
    ['Relacja', record.id], ['Końce', `${record.source} → ${record.target}`],
    ['Typ', record.kind], ['Różnica warstw grafu', formatMetric(record.layer_delta, 'layer')],
    ['Uwzględniona w warstwach', record.graph_included ? 'tak' : 'nie; pomiar widoku pozostaje dostępny'],
    ['Ścieżka zależności source → target', formatMetric(record.dependency_hops_source_target, 'hop')],
    ['Ta sama składowa SCC', record.same_scc ? 'tak' : 'nie'],
    ['Krotność wybranych relacji', formatMetric(record.multiplicity, 'edge')],
    ['Jawna siła', record.strength?.status === 'DECLARED' ? `${formatMetric(record.strength.value)} (${record.strength.meaning}; ${record.strength.source_ref})` : 'UNKNOWN'],
    ['Odległość w obecnym widoku', formatMetric(applied ? record.result_distance : record.view_distance, 'view_unit')],
    ['Odległość w propozycji', formatMetric(record.proposed_distance, 'view_unit')],
    ['Azymut obecnego widoku', formatMetric(direction?.azimuth_deg, '°')],
    ['Elewacja obecnego widoku', formatMetric(direction?.elevation_deg, '°')],
    ['Odległość idealna profilu', formatMetric(record.ideal_distance, 'view_unit')],
    ['Reszta względem ideału', formatMetric(applied ? record.result_distance_residual : record.distance_residual, 'view_unit')],
    ['Podstawa ideału', record.ideal_basis]
  ];
  return [
    ['Artefakt', record.id], ['Warstwa grafu', formatMetric(record.layer, 'layer')],
    ['Składowa SCC', `${record.scc_id} (${record.scc_size})`],
    ['Cykl', record.cyclic ? 'tak' : 'nie'], ['Rodzina', record.family || 'brak rodzica'],
    ['Głębokość zawierania', formatMetric(record.containment_depth, 'level')],
    ['Deklarowana abstrakcja', record.abstraction?.status === 'DECLARED' ? `${record.abstraction.rank} (${record.abstraction.frame_ref})` : 'UNKNOWN'],
    ['Relacje wejściowe', formatMetric(record.in_relations, 'edge')],
    ['Relacje wyjściowe', formatMetric(record.out_relations, 'edge')],
    ['Różni sąsiedzi', formatMetric(record.distinct_neighbors, 'node')],
    ['Skoki od punktu odniesienia', formatMetric(record.directed_hops_from_focus, 'hop')],
    ['Skoki bez kierunku', formatMetric(record.undirected_hops_from_focus, 'hop')],
    ['Przesunięcie w propozycji', formatMetric(record.move_distance, 'view_unit')],
    ['Ochrona pozycji', record.move_blocked || 'pozycja może być zmieniona po zastosowaniu']
  ];
}

export function summarizeLayout(result) {
  if (!result || result.schema !== LAYOUT_SCHEMA) return 'Brak analizy struktury.';
  const c = result.coverage || {};
  return `${c.artifacts ?? 0} artefaktów · ${c.relations_used ?? 0}/${c.relations_total ?? 0} relacji · ${c.strong_components ?? 0} SCC · ${c.weak_components ?? 0} składowych · tylko załadowany wycinek`;
}

export function sameProjectSnapshot(before, current) {
  return JSON.stringify(before) === JSON.stringify(current);
}

function initialize() {
  if (!document.body || document.getElementById('structural-layout-panel')) return;
  const el = (tag, text, parent) => { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (parent) parent.append(node); return node; };
  const host = document.querySelector('#command-bar, .command-bar, .commandbar') || document.querySelector('header') || document.body;
  let launch = document.getElementById('structural-layout-button');
  if (!launch) { launch = el('button', 'Geometria struktury', host); launch.id = 'structural-layout-button'; launch.type = 'button'; }
  const dialog = el('dialog', undefined, document.body); dialog.id = 'structural-layout-panel';
  dialog.className='sl-dialog';
  const header=el('header',undefined,dialog);el('h2', 'Geometria struktury', header);
  el('p', 'Profil dependency_layers/v1: warstwy zależności, rodziny i cykle. Analiza nie przesuwa obiektów. Zastosowanie zmienia wyłącznie widok projektu.', dialog);
  const controls = el('div', undefined, dialog); controls.className='sl-controls';
  const selectLabel = el('label', 'Zakres przemieszczenia ', controls), select = el('select', undefined, selectLabel);
  for (const [value, label] of [['all', 'Cały załadowany widok'], ['selected', 'Tylko zaznaczony artefakt']]) { const option = el('option', label, select); option.value = value; }
  const spacingLabel = el('label', 'Odstęp warstw ', controls), spacing = el('input', undefined, spacingLabel);
  spacing.type = 'number'; spacing.min = '1'; spacing.max = '1000'; spacing.value = '8'; spacing.style.width = '65px';
  const allLabel = el('label', undefined, controls), allKinds = el('input', undefined, allLabel); allKinds.type = 'checkbox';
  allLabel.append(document.createTextNode(' Wszystkie typy relacji'));
  const buttons = el('div', undefined, dialog); buttons.className='sl-actions';
  const analyze = el('button', 'Analizuj', buttons), apply = el('button', 'Zastosuj układ', buttons), close = el('button', '×', header);
  close.setAttribute('aria-label','Zamknij geometrię struktury');
  for (const button of [analyze, apply, close]) button.type = 'button';
  apply.disabled = true;
  const status = el('p', 'Warstwa grafu i abstrakcja deklarowana są oddzielnymi wartościami.', dialog); status.setAttribute('aria-live', 'polite');
  const inspector = el('div', undefined, dialog), legend = el('details', undefined, dialog); el('summary', 'Znaczenie osi, jednostek i ograniczenia', legend);
  const legendBody = el('dl', undefined, legend);
  let preview = null, inputSnapshot = null, busy = false;
  function renderInspector() {
    inspector.replaceChildren();
    const rows = inspectLayout(preview, window.LionStudio?.state?.selection);
    if (!rows.length) { el('p', 'Wybierz artefakt lub relację na scenie, aby zobaczyć jego metryki. Możesz zamknąć panel i otworzyć go ponownie.', inspector); return; }
    const table = el('table', undefined, inspector); table.style.cssText = 'width:100%;border-collapse:collapse';
    for (const [name, value] of rows) { const tr = el('tr', undefined, table), th = el('th', name, tr), td = el('td', String(value), tr); th.style.cssText = 'text-align:left;font-weight:500;padding:5px;border-bottom:1px solid #2b4056'; td.style.cssText = 'padding:5px;border-bottom:1px solid #2b4056;overflow-wrap:anywhere'; }
  }
  function options(explicitApply) {
    const api = window.LionStudio, project = api?.state?.project;
    if (!project) throw Error('Poczekaj na wczytanie projektu.');
    const result = {profile: LAYOUT_PROFILE, apply: explicitApply, layer_spacing: Number(spacing.value)};
    if (allKinds.checked) result.relation_kinds = ['*'];
    const selection = api.state.selection;
    if (['artifact', 'face'].includes(selection?.type)) result.focus_id = selection.id;
    if (select.value === 'selected') {
      if (!['artifact', 'face'].includes(selection?.type)) throw Error('Wybierz artefakt na scenie.');
      result.selected_ids = [selection.id];
    }
    return result;
  }
  async function request(explicitApply) {
    if (busy) return;
    busy = true; analyze.disabled = true; apply.disabled = true; status.textContent = 'Analiza grafu…';
    try {
      const api = window.LionStudio, project = api?.state?.project;
      if (explicitApply && (!preview || !sameProjectSnapshot(inputSnapshot, project))) throw Error('Projekt zmienił się od analizy. Wykonaj analizę ponownie.');
      const requestedOptions = options(explicitApply), snapshot = JSON.parse(JSON.stringify(project));
      const response = await api.apiWorkbench('/api/geometry/analyze', {project: snapshot, options: requestedOptions});
      if (!sameProjectSnapshot(snapshot, api.state.project)) throw Error('Projekt zmienił się w czasie analizy. Wynik nie został zastosowany.');
      if (response.schema !== LAYOUT_SCHEMA) throw Error('Serwer zwrócił nieznany format analizy.');
      if (explicitApply) {
        if (typeof api.applyStructuralLayout !== 'function') throw Error('Ta wersja interfejsu nie obsługuje zastosowania układu.');
        api.applyStructuralLayout(response);
        inputSnapshot = JSON.parse(JSON.stringify(api.state.project));
      } else inputSnapshot = snapshot;
      preview = response;
      status.textContent = summarizeLayout(response) + (explicitApply ? ' · zmiana widoku; zapisz projekt, aby ją utrwalić' : ' · podgląd; pozycje bez zmian');
      legendBody.replaceChildren();
      for (const [name, value] of Object.entries(response.legend || {})) { el('dt', name, legendBody); el('dd', value, legendBody); }
      renderInspector();
      apply.disabled = false;
    } catch (error) { status.textContent = error.message || String(error); }
    finally { busy = false; analyze.disabled = false; }
  }
  launch.addEventListener('click', () => { if (!dialog.open) dialog.showModal(); renderInspector(); });
  close.addEventListener('click', () => dialog.close());
  analyze.addEventListener('click', () => request(false));
  apply.addEventListener('click', () => request(true));
  for (const control of [select, spacing, allKinds]) control.addEventListener('change', () => { preview = null; inputSnapshot = null; apply.disabled = true; status.textContent = 'Opcje zmienione. Wykonaj analizę ponownie.'; });
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialize, {once: true});
  else initialize();
}
