/* META-SBOM decisions are separate from execution of a saved Studio plan. */
const statusPath = '/api/meta-sbom/status';
const controlPath = '/api/meta-sbom/control';
const actionNames = {
  approve: 'Zatwierdź wniosek',
  revoke: 'Cofnij dopuszczenie',
  pause: 'Wstrzymaj zapisy',
  resume: 'Wznów obsługę zapisów',
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function button(label, click) {
  const node = element('button', label);
  node.type = 'button';
  node.addEventListener('click', click);
  return node;
}
function facts(items) {
  const list = element('dl', undefined, 'meta-facts');
  for (const [label, value] of items) {
    list.append(element('dt', label), element('dd', value ?? 'Brak danych'));
  }
  return list;
}
function details(label, renderContent) {
  const box = element('details');
  box.append(element('summary', label));
  box.addEventListener('toggle', () => {
    if (box.open && box.childElementCount === 1) box.append(renderContent());
  });
  return box;
}
const stateLabels = {PENDING: 'Oczekuje na decyzję', APPROVED: 'Dopuszczony', REVOKED: 'Cofnięty',
  CLAIMED: 'Przejęty do wykonania', APPLIED: 'Zapisany', RESTORED: 'Odtworzony',
  COMPENSATED: 'Skompensowany', NEEDS_REVIEW: 'Wymaga przeglądu', STALE: 'Wygasł po zmianie źródeł'};
const readbackLabels = {NOT_OBSERVED: 'Jeszcze nie odczytano', CONFIRMED: 'Bajty zgodne',
  VIOLATION: 'Niezgodność bajtów', UNKNOWN: 'Wynik nieznany'};
function readback(value) { return readbackLabels[value] || value || 'Wynik nieznany'; }
function decisionsFor(state) {
  return state === 'PENDING' ? ['approve', 'revoke'] : state === 'APPROVED' ? ['revoke'] : [];
}
function cli(action, digest, generation) {
  const option = digest ? ' --digest ' + digest : '';
  return '.\\.venv\\Scripts\\python.exe .\\meta_sbom_control.py web-code ' + action + option + ' --generation ' + generation;
}

export function createMetaSbomPanel(api, target = null) {
  const panel = element('section', undefined, 'meta-panel');
  panel.setAttribute('aria-label', 'Sterowanie META-SBOM');
  const heading = element('h3', 'Ochrona zmian źródeł Studio');
  const introduction = element('p', 'Sprawdź zakres zmiany. Wybierz decyzję przy wniosku, aby otworzyć sekcję „Ręczne generowanie kodu”. Zatwierdzenie dopuszcza późniejsze wykonanie planu.');
  const refreshButton = button('Odśwież stan', () => refresh(true));
  const notice = element('p', '', 'meta-notice');
  notice.setAttribute('role', 'status');
  notice.setAttribute('aria-live', 'polite');
  const overview = element('div', undefined, 'meta-overview');
  const controls = element('div', undefined, 'meta-actions');
  const formHost = element('div');
  const requestsHost = element('div');
  const eventsHost = element('div');
  if (target) panel.append(heading, introduction, refreshButton, notice, requestsHost, formHost, overview, controls, eventsHost);
  else panel.append(heading, introduction, refreshButton, notice, overview, controls, formHost, requestsHost, eventsHost);

  let snapshot = null;
  const offsets = {request: 0, event: 0};
  let busy = false;
  let disposed = false;
  function discardCode() {
    const input = formHost.querySelector('input');
    if (input) input.value = '';
    formHost.replaceChildren();
  }
  function setBusy(value) {
    busy = value;
    refreshButton.disabled = value;
    panel.setAttribute('aria-busy', String(value));
  }
  function clearStatus() {
    snapshot = null;
    discardCode();
    overview.replaceChildren();
    controls.replaceChildren();
    requestsHost.replaceChildren();
    eventsHost.replaceChildren();
  }
  async function refresh(announce = false) {
    if (disposed || busy) return;
    discardCode();
    setBusy(true);
    try {
      let offset=target ? 0 : offsets.request, total, value;
      for (;;) {
        const params = new URLSearchParams();
        if (offset) params.set('request_offset', offset);
        if (offsets.event) params.set('event_offset', offsets.event);
        value = await api(statusPath + (params.size ? '?' + params.toString() : ''));
        if (disposed) return;
        if (typeof value.protected !== 'boolean' || typeof value.paused !== 'boolean' ||
            !Number.isSafeInteger(value.generation) || value.generation < 0 ||
            !Array.isArray(value.requests) || !Array.isArray(value.events)) {
          throw new Error('Serwer zwrócił niepełny odczyt.');
        }
        if (!target || value.requests.some(row => row.digest === target.digest)) break;
        total ??= value.request_total;
        offset += value.requests.length;
        if (!Number.isSafeInteger(total) || !value.requests.length || offset >= total) break;
      }
      snapshot = value;
      render();
      if (announce) notice.textContent = 'Odczytano stan z serwera.';
    } catch (error) {
      if (disposed) return;
      clearStatus();
      notice.textContent = 'Stan nieznany. ' + error.message + ' Użyj przycisku „Odśwież stan”.';
      target?.onRead?.('Stan nieznany po błędzie odczytu');
    } finally { if (!disposed) setBusy(false); }
  }
  function prepare(action, request, trigger) {
    if (busy || disposed || !snapshot?.protected) return;
    const digest = request?.digest;
    if (request && !/^[a-f0-9]{64}$/.test(digest)) return;
    discardCode();
    const generation = snapshot.generation;
    const form = element('form', undefined, 'meta-decision');
    const title = element('h4', actionNames[action]);
    const target = request ? request.path : 'Wszystkie zapisy chronione przez META-SBOM w tym Studio';
    const manual = element('section');
    manual.setAttribute('aria-label', 'Ręczne generowanie kodu');
    const commandLabel = element('label', 'Polecenie PowerShell');
    const command = element('textarea');
    command.value = cli(action, digest, generation);
    command.readOnly = true;
    command.rows = 3;
    command.spellcheck = false;
    commandLabel.append(command);
    const feedback = element('p');
    feedback.setAttribute('role', 'status');
    const copy = button('Kopiuj polecenie', async () => {
      try {
        await navigator.clipboard.writeText(command.value);
        feedback.textContent = 'Skopiowano polecenie.';
      } catch {
        if (disposed || formHost.firstElementChild !== form) return;
        command.focus();
        command.select();
        feedback.textContent = 'Polecenie zaznaczone. Naciśnij Ctrl+C, aby je skopiować.';
      }
    });
    manual.append(element('h5', 'Ręczne generowanie kodu'),
      element('p', 'Otwórz PowerShell w katalogu źródeł działającego Studio. Uruchom poniższe polecenie, aby wydać jednorazowy kod dla wybranej decyzji.'),
      commandLabel, copy, feedback);
    const label = element('label', 'Jednorazowy kod operatora');
    const input = element('input');
    input.type = 'password';
    input.required = true;
    input.autocomplete = 'off';
    input.spellcheck = false;
    label.append(input);
    const submit = element('button', 'Potwierdź decyzję');
    submit.type = 'submit';
    submit.disabled = true;
    input.addEventListener('input', () => { submit.disabled = !input.value.trim(); });
    const cancel = button('Anuluj', () => { discardCode(); trigger.focus(); });
    const buttons = element('div', undefined, 'meta-actions');
    buttons.append(submit, cancel);
    form.append(title, facts([['Cel', target], ['Generacja', generation], ...(digest ? [['SHA-256 wniosku', digest]] : [])]),
      manual, element('p', 'Wklej kod wypisany przez terminal. Kod jest ważny pięć minut. Aby wysłać decyzję, wybierz „Potwierdź decyzję”.'), label, buttons);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (busy || disposed || submit.disabled || !input.value.trim()) return;
      const body = {action, expected_generation: generation, ...(digest ? {digest} : {})};
      const key = input.value.trim();
      discardCode();
      setBusy(true);
      let outcome;
      try {
        await api(controlPath, body, {metaOperatorKey: key});
        outcome = 'Serwer potwierdził decyzję „' + actionNames[action] + '”.';
      } catch (error) {
        outcome = error.outcomeUnknown
          ? 'Brak potwierdzenia decyzji. Sprawdź generację i dziennik przed kolejną próbą.'
          : 'Serwer nie potwierdził decyzji. ' + error.message;
      }
      if (disposed) return;
      setBusy(false);
      await refresh();
      if (disposed) return;
      notice.textContent = outcome + (snapshot ? '' : ' Aktualny stan pozostaje nieznany.');
      refreshButton.focus();
    });
    formHost.append(form);
    copy.focus();
  }
  function decisionButton(action, request) {
    const control = button(actionNames[action], () => prepare(action, request, control));
    if (request) control.setAttribute('aria-label', actionNames[action] + ' • ' + request.path);
    return control;
  }
  function requestCard(request) {
    const card = element('article', undefined, 'meta-request');
    const title = element('h5', request.path || 'Cel nieznany');
    const state = element('strong', stateLabels[request.state] || request.state || 'Stan nieznany', 'meta-state');
    const head = element('div', undefined, 'meta-row');
    head.append(title, state);
    card.append(head, facts([['Kierunek', request.kind], ['Operacja', request.manifest?.operation], ['Plan', request.plan_id], ['SHA-256 wniosku', request.digest], ['Odczyt pliku po operacji', readback(request.readback)]]));
    if (request.reason) card.append(element('p', request.reason));
    if (request.manifest?.origin) card.append(details('Pochodzenie wniosku i kontekst misji', () => element('pre', JSON.stringify(request.manifest.origin, null, 2))));
    if (request.receipt_id || request.run_id) card.append(facts([['Wykonanie', request.run_id], ['Świadectwo', request.receipt_id]]));
    if (request.manifest) card.append(details('Zakres, zależności i skróty pliku', () => element('pre', JSON.stringify(request.manifest, null, 2))));
    if (snapshot.protected && /^[a-f0-9]{64}$/.test(request.digest)) {
      const actions = element('div', undefined, 'meta-actions');
      for (const action of decisionsFor(request.state)) actions.append(decisionButton(action, request));
      if (actions.childElementCount) card.append(actions);
    }
    return card;
  }
  function pagination(host, dataset, count, size, title) {
    const total = snapshot[dataset + '_total'];
    if (!Number.isSafeInteger(total) || total <= size && offsets[dataset] === 0) return;
    const offset = snapshot[dataset + '_offset'] ?? offsets[dataset];
    const nav = element('nav', undefined, 'meta-actions');
    nav.setAttribute('aria-label', title);
    const pageLink = (label, next) => button(label, async () => {
      if (busy || disposed) return;
      offsets[dataset] = next;
      await refresh(true);
      if (!disposed) (host.querySelector('h4') || refreshButton).focus();
    });
    const newer = pageLink('Nowsze', Math.max(0, offset - size));
    newer.disabled = offset === 0;
    const older = pageLink('Starsze', offset + size);
    older.disabled = offset + count >= total;
    nav.append(newer, element('span', count ? (offset + 1) + '–' + (offset + count) + ' z ' + total : 'Brak wpisów na stronie'), older);
    host.append(nav);
  }
  function render() {
    overview.replaceChildren(facts([['Ochrona tej instalacji', snapshot.protected ? 'Włączona' : 'Poza zakresem'],
      ['Obsługa zapisów', !snapshot.protected ? 'Poza zakresem' : snapshot.paused ? 'Wstrzymana' : 'Aktywna'],
      ['Generacja decyzji', snapshot.generation]]));
    controls.replaceChildren();
    if (snapshot.protected) controls.append(decisionButton(snapshot.paused ? 'resume' : 'pause'));
    requestsHost.replaceChildren(element('h4', target ? 'Wniosek wybrany w misji' : 'Wnioski w odczycie (' + snapshot.requests.length + ')'));
    requestsHost.firstElementChild.tabIndex = -1;
    if (target) {
      const request=snapshot.requests.find(row => row.digest === target.digest);
      if (request) {
        requestsHost.append(requestCard(request));
        target.onRead?.((stateLabels[request.state] || request.state || 'Stan nieznany') +
          (snapshot.paused ? ' · obsługa zapisów wstrzymana' : ''));
      } else {
        requestsHost.append(element('p','W odczycie brak wniosku o SHA-256 ' + target.digest + '.'));
        target.onRead?.('Brak wniosku w odczycie operatora');
      }
    } else {
      pagination(requestsHost, 'request', snapshot.requests.length, 32, 'Strony wniosków');
      if (snapshot.requests.length) requestsHost.append(...snapshot.requests.map(requestCard));
      else requestsHost.append(element('p', 'Brak zarejestrowanych wniosków w tym odczycie.'));
    }
    eventsHost.replaceChildren(element('h4', 'Dziennik decyzji i skutków'));
    eventsHost.firstElementChild.tabIndex = -1;
    pagination(eventsHost, 'event', snapshot.events.length, 100, 'Strony dziennika');
    if (!snapshot.events.length) {
      eventsHost.append(element('p', 'Brak zarejestrowanych zdarzeń w tym odczycie.'));
      return;
    }
    const log = element('ol', undefined, 'meta-log');
    for (const event of [...snapshot.events].sort((a, b) => b.seq - a.seq)) {
      const entry = element('li');
      const time = element('time', event.at || 'Czas nieznany');
      if (event.at) time.dateTime = event.at;
      entry.append(time, element('strong', event.kind || 'UNKNOWN'));
      if (event.readback && event.readback !== 'NOT_OBSERVED') entry.append(element('span', readback(event.readback)));
      const present = [['Zdarzenie', event.seq], ['SHA-256 wniosku', event.digest], ['Wykonanie', event.run_id],
        ['Świadectwo', event.receipt_id], ['Odczyt pliku', readback(event.readback)], ['Powód', event.reason]].filter(([, v]) => v !== undefined && v !== null && v !== '');
      entry.append(details('Szczegóły zdarzenia', () => facts(present)));
      log.append(entry);
    }
    eventsHost.append(log);
  }
  return {element: panel, target, refresh, focusRequest() {
    (requestsHost.firstElementChild || refreshButton).focus();
  }, dispose() { disposed = true; discardCode(); snapshot = null; }};
}
