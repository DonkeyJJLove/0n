/* A local display buffer. Byte formats, source pins and writes remain owned by
 * SourceWorkspace and source-explorer; this module never calls a backend. */
export function editorPosition(value, offset = 0) {
  const before = String(value).slice(0, Math.max(0, offset)), lines = before.split('\n');
  return {line: lines.length, column: Array.from(lines.at(-1)).length + 1};
}

export function mountSourceEditor({host, value = '', readOnly = true, label = 'Treść pliku',
  onChange, onNavigate, onViewChange, onSave} = {}) {
  if (!host) throw new Error('Brak przestrzeni edytora.');
  const doc = host.ownerDocument || document;
  const disposers = [];
  let destroyed = false, lastState = null, historyIndex = 0, historyBytes = 0;
  let lineStarts = [0], lastValue = null, matches = [], matchIndex = -1;
  let previousInputType = '', previousInputTime = 0;
  const node = (tag, attrs = {}, text = '') => {
    const result = doc.createElement(tag);
    for (const [key, content] of Object.entries(attrs)) {
      if (key === 'class') result.className = content;
      else if (key in result && !key.startsWith('aria-')) result[key] = content;
      else result.setAttribute(key, String(content));
    }
    if (text) result.textContent = text;
    return result;
  };
  const listen = (target, type, fn, options) => {
    target.addEventListener(type, fn, options);
    disposers.push(() => target.removeEventListener?.(type, fn, options));
  };
  const action = (text, title, fn) => {
    const result = node('button', {type: 'button', title, 'aria-label': title}, text);
    listen(result, 'click', fn); return result;
  };
  const root = node('section', {class: 'sec-editor', 'aria-label': 'Edytor źródła'});
  const tools = node('div', {class: 'sec-tools', role: 'toolbar', 'aria-label': 'Narzędzia tekstu'});
  const description = node('p', {id: 'se-editor-description', class: 'sec-description'},
    'Numery odnoszą się do logicznych wierszy, bez zawijania. Ctrl+F: szukaj · Ctrl+H: zamień · Ctrl+G: wiersz · Tab: wcięcie · Ctrl+S: plan zapisu.');
  const shell = node('div', {id: 'se-editor-shell', class: 'sec-shell'});
  const gutter = node('div', {class: 'sec-gutter', 'aria-hidden': 'true'});
  // A div avoids global pre rules (wrapping, max-height, margins) changing the
  // gutter geometry. Its line box is copied from the actual textarea metrics.
  const numbers = node('div', {id: 'se-line-numbers', class: 'sec-number-lines'});
  gutter.append(numbers);
  const textarea = node('textarea', {id: 'se-editor', class: 'sec-code', wrap: 'off', spellcheck: false,
    readOnly: Boolean(readOnly), autocapitalize: 'off', autocomplete: 'off',
    'aria-label': label, 'aria-describedby': 'se-editor-description se-position se-viewport'});
  textarea.value = String(value);
  // Assigning a textarea value places its selection at the end in browsers.
  // Reset it explicitly before publishing either the caret or viewport state.
  textarea.setSelectionRange(0, 0); textarea.scrollTop = 0; textarea.scrollLeft = 0;
  shell.append(gutter, textarea);
  const nav = node('form', {class: 'sec-navigation'});
  const position = node('span', {id: 'se-position', role: 'status', 'aria-live': 'off',
    title: 'Pozycja kursora. Kolumna w punktach kodowych Unicode; tabulator i znak łączący liczą się osobno.'});
  const viewport = node('span', {id: 'se-viewport', class: 'sec-viewport'});
  const lineLabel = node('label', {htmlFor: 'se-line'}, 'Wiersz');
  const lineInput = node('input', {id: 'se-line', type: 'number', min: '1', step: '1', value: '1', 'aria-label': 'Numer wiersza'});
  const go = node('button', {type: 'submit'}, 'Przejdź');
  nav.append(position, viewport, lineLabel, lineInput, go);
  const search = node('section', {class: 'sec-search', hidden: true, 'aria-label': 'Szukaj i zamień w tekście'});
  const findInput = node('input', {id: 'se-find', type: 'search', 'aria-label': 'Szukany tekst', placeholder: 'Szukaj tekstu…'});
  const replacement = node('input', {id: 'se-replacement', type: 'text', 'aria-label': 'Tekst zastępujący', placeholder: 'Zamień na…'});
  const sensitive = node('input', {id: 'se-match-case', type: 'checkbox'});
  const sensitiveLabel = node('label', {class: 'sec-case'}); sensitiveLabel.append(sensitive, doc.createTextNode('Aa'));
  const matchStatus = node('output', {id: 'se-find-status', 'aria-live': 'polite'});
  const message = node('output', {id: 'se-editor-message', class: 'sec-message', 'aria-live': 'polite'});
  const announce = text => { message.textContent = text; };
  const snapshot = () => ({value: textarea.value, start: textarea.selectionStart || 0, end: textarea.selectionEnd || 0,
    top: textarea.scrollTop || 0, left: textarea.scrollLeft || 0});
  const history = [snapshot()]; historyBytes = history[0].value.length * 2;

  function indexLines() {
    if (lastValue === textarea.value) return;
    lastValue = textarea.value; lineStarts = [0];
    for (let i = 0; i < lastValue.length; i++) if (lastValue.charCodeAt(i) === 10) lineStarts.push(i + 1);
  }
  function metrics() {
    const css = getComputedStyle(textarea), size = parseFloat(css.fontSize) || 13;
    const height = parseFloat(css.lineHeight) || size * 1.6;
    return {height, padding: parseFloat(css.paddingTop) || 0, css};
  }
  function stateForView() {
    indexLines();
    const {height, padding} = metrics(), top = textarea.scrollTop || 0, visibleHeight = textarea.clientHeight || 320;
    const first = Math.max(0, Math.min(lineStarts.length - 1, Math.floor((top - padding) / height)));
    const last = Math.max(first, Math.min(lineStarts.length - 1, Math.ceil((top + visibleHeight - padding) / height) - 1));
    const locate = offset => {
      const bounded = Math.max(0, Math.min(textarea.value.length, Number(offset) || 0));
      let low = 0, high = lineStarts.length;
      while (low + 1 < high) { const middle = (low + high) >>> 1; if (lineStarts[middle] <= bounded) low = middle; else high = middle; }
      return {line: low + 1, column: Array.from(textarea.value.slice(lineStarts[low], bounded)).length + 1};
    };
    const start = locate(textarea.selectionStart), end = locate(textarea.selectionEnd);
    return {line: start.line, column: start.column, endLine: end.line, endColumn: end.column,
      firstVisibleLine: first + 1, lastVisibleLine: last + 1, lineCount: lineStarts.length,
      selectionStart: textarea.selectionStart || 0, selectionEnd: textarea.selectionEnd || 0,
      readOnly: textarea.readOnly};
  }
  function refresh({emit = false} = {}) {
    if (destroyed) return;
    indexLines();
    const {height, padding, css} = metrics(), top = textarea.scrollTop || 0;
    const first = Math.max(0, Math.min(lineStarts.length - 1, Math.floor((top - padding) / height) - 1));
    const count = Math.min(lineStarts.length - first, Math.ceil((textarea.clientHeight || 320) / height) + 4);
    numbers.textContent = Array.from({length: count}, (_, offset) => first + offset + 1).join('\n');
    Object.assign(numbers.style, {top: `${padding + first * height - top}px`, lineHeight: `${height}px`,
      fontFamily: css.fontFamily || 'monospace', fontSize: css.fontSize || '13px', fontWeight: css.fontWeight || '400',
      letterSpacing: css.letterSpacing || 'normal'});
    shell.style.setProperty?.('--sec-digits', String(lineStarts.length).length);
    lineInput.max = String(lineStarts.length);
    const next = stateForView();
    position.textContent = `Wiersz ${next.line}, kolumna ${next.column}` +
      (next.selectionStart !== next.selectionEnd ? ` → ${next.endLine}:${next.endColumn}` : '');
    viewport.textContent = `Widok ${next.firstVisibleLine}–${next.lastVisibleLine} / ${next.lineCount}`;
    undoButton.disabled = textarea.readOnly || historyIndex < 1;
    redoButton.disabled = textarea.readOnly || historyIndex >= history.length - 1;
    replaceButton.disabled = replaceAllButton.disabled = textarea.readOnly || !matches.length;
    replacement.disabled = textarea.readOnly;
    if (emit && JSON.stringify(next) !== JSON.stringify(lastState)) {
      lastState = next; onNavigate?.({...next}); onViewChange?.({...next});
    }
    return next;
  }
  function record(inputType = '') {
    const next = snapshot(), now = Date.now();
    if (history[historyIndex].value === next.value) return;
    // Keep native typing responsive while bounding retained draft memory.
    const coalesce = inputType === 'insertText' && previousInputType === inputType && now - previousInputTime < 600 &&
      historyIndex === history.length - 1 && historyIndex > 0 &&
      history[historyIndex].end === next.start - 1;
    if (coalesce) { historyBytes -= history[historyIndex].value.length * 2; history[historyIndex] = next; }
    else { for (const entry of history.splice(historyIndex + 1)) historyBytes -= entry.value.length * 2; history.push(next); historyIndex++; }
    historyBytes += next.value.length * 2;
    while (history.length > 2 && (history.length > 100 || historyBytes > 12 * 1024 * 1024)) {
      historyBytes -= history.shift().value.length * 2; historyIndex--;
    }
    previousInputType = inputType; previousInputTime = now;
  }
  function changed(inputType = '') {
    record(inputType); updateMatches(); refresh({emit: true}); onChange?.(textarea.value);
  }
  function changeRange(start, end, text, selection = 'end') {
    if (textarea.readOnly) { announce('Odczyt. Włącz edycję, aby zmienić szkic.'); return false; }
    // Source bytes are not touched here. All operations change only this draft.
    textarea.setSelectionRange(start, end);
    if (typeof textarea.setRangeText === 'function') textarea.setRangeText(text, start, end, selection);
    else { textarea.value = textarea.value.slice(0, start) + text + textarea.value.slice(end); textarea.setSelectionRange(start + text.length, start + text.length); }
    changed(); return true;
  }
  function undo(direction) {
    if (textarea.readOnly) return false;
    const next = historyIndex + direction;
    if (next < 0 || next >= history.length) return false;
    historyIndex = next; const entry = history[next];
    textarea.focus({preventScroll: true});
    textarea.value = entry.value; textarea.setSelectionRange(entry.start, entry.end);
    textarea.scrollTop = entry.top; textarea.scrollLeft = entry.left;
    previousInputType = ''; updateMatches(); refresh({emit: true}); onChange?.(textarea.value); return true;
  }
  function selectRange(start, end = start, {line, focus = true} = {}) {
    indexLines();
    const from = Math.max(0, Math.min(textarea.value.length, Number(start) || 0));
    const to = Math.max(from, Math.min(textarea.value.length, Number(end) || 0));
    if (focus) textarea.focus({preventScroll: true});
    textarea.setSelectionRange(from, to);
    const target = Math.max(1, Math.min(lineStarts.length, Number(line) || editorPosition(textarea.value, from).line));
    const {height, padding} = metrics();
    textarea.scrollTop = Math.max(0, padding + (target - 1) * height - (textarea.clientHeight || 320) / 3);
    refresh({emit: true}); return true;
  }
  function goToLine(line) {
    indexLines(); const parsed = Number(line);
    if (!Number.isInteger(parsed) || parsed < 1 || parsed > lineStarts.length) {
      announce(`Podaj numer wiersza od 1 do ${lineStarts.length}.`); return false;
    }
    announce(''); return selectRange(lineStarts[parsed - 1], lineStarts[parsed - 1], {line: parsed});
  }
  function selectSymbol(symbol = {}) {
    indexLines(); const from = Math.max(1, Math.min(lineStarts.length, Number(symbol.start_line || symbol.line) || 1));
    const to = Math.max(from, Math.min(lineStarts.length, Number(symbol.end_line) || from));
    return selectRange(lineStarts[from - 1], to < lineStarts.length ? lineStarts[to] : textarea.value.length, {line: from});
  }
  function updateMatches() {
    const query = findInput.value; matches = [];
    if (query) {
      // Literal regular expressions preserve UTF-16 offsets even when case
      // folding changes the length of a Unicode string (e.g. Turkish İ).
      const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const pattern = new RegExp(escaped, sensitive.checked ? 'gu' : 'giu');
      for (const match of textarea.value.matchAll(pattern)) {
        matches.push({start: match.index, end: match.index + match[0].length});
      }
    }
    matchIndex = matches.findIndex(match => match.start === textarea.selectionStart && match.end === textarea.selectionEnd);
    matchStatus.textContent = query ? `${matchIndex >= 0 ? matchIndex + 1 : 0} / ${matches.length}` : 'Wpisz tekst';
    replaceButton.disabled = replaceAllButton.disabled = textarea.readOnly || !matches.length;
  }
  function findNext(direction = 1) {
    updateMatches();
    if (!matches.length) { announce(findInput.value ? 'Nie znaleziono tekstu.' : 'Wpisz szukany tekst.'); return false; }
    if (matchIndex < 0) {
      if (direction > 0) matchIndex = matches.findIndex(match => match.start >= (textarea.selectionEnd || 0));
      else { matchIndex = matches.length - 1; while (matchIndex >= 0 && matches[matchIndex].end > (textarea.selectionStart || 0)) matchIndex--; }
      if (matchIndex < 0) matchIndex = direction > 0 ? 0 : matches.length - 1;
    } else matchIndex = (matchIndex + direction + matches.length) % matches.length;
    const match = matches[matchIndex]; selectRange(match.start, match.end);
    matchStatus.textContent = `${matchIndex + 1} / ${matches.length}`; announce(''); return true;
  }
  function replaceOne() {
    if (textarea.readOnly) return false;
    updateMatches(); if (matchIndex < 0 && !findNext()) return false;
    const match = matches[matchIndex];
    if (!match) return false;
    const result = changeRange(match.start, match.end, replacement.value);
    if (result) { announce('Zmieniono jedno wystąpienie w szkicu.'); findNext(); } return result;
  }
  function replaceAll() {
    if (textarea.readOnly) return false;
    updateMatches(); if (!matches.length) return false;
    const count = matches.length; let text = textarea.value;
    for (const match of [...matches].reverse()) text = text.slice(0, match.start) + replacement.value + text.slice(match.end);
    const result = changeRange(0, textarea.value.length, text);
    if (result) announce(`Zmieniono ${count} wystąpień w szkicu. Zapis wymaga planu.`); return result;
  }
  function showSearch(replace = false) {
    search.hidden = false; search.classList.toggle('sec-replacing', replace);
    if (textarea.selectionEnd > textarea.selectionStart) {
      const selected = textarea.value.slice(textarea.selectionStart, textarea.selectionEnd);
      if (!selected.includes('\n')) findInput.value = selected;
    }
    updateMatches(); findInput.focus(); findInput.select?.();
  }
  function indent(unindent = false) {
    if (textarea.readOnly) return;
    const start = textarea.selectionStart || 0, end = textarea.selectionEnd || start;
    if (start === end && !unindent) { changeRange(start, end, '\t'); return; }
    const from = start === 0 ? 0 : textarea.value.lastIndexOf('\n', start - 1) + 1;
    if (start === end) {
      const prefix = textarea.value.slice(from).match(/^(?:\t| {1,4})/)?.[0] || '';
      if (prefix && changeRange(from, from + prefix.length, '')) {
        const caret = Math.max(from, start - prefix.length);
        textarea.setSelectionRange(caret, caret); history[historyIndex] = snapshot(); refresh({emit: true});
      }
      return;
    }
    const segment = textarea.value.slice(from, end), lines = segment.split('\n');
    // A selection ending at the next line's start does not indent that line.
    const trailingEmpty = end > start && lines.length > 1 && lines.at(-1) === '';
    const changedLines = lines.map((text, index) => trailingEmpty && index === lines.length - 1 ? text :
      unindent ? text.replace(/^(?:\t| {1,4})/, '') : '\t' + text);
    const replacementText = changedLines.join('\n');
    if (changeRange(from, end, replacementText)) {
      textarea.setSelectionRange(from, from + replacementText.length); history[historyIndex] = snapshot(); refresh({emit: true});
    }
  }
  const undoButton = action('↶', 'Cofnij zmianę szkicu (Ctrl+Z)', () => undo(-1));
  const redoButton = action('↷', 'Ponów zmianę szkicu (Ctrl+Y / Ctrl+Shift+Z)', () => undo(1));
  const findButton = action('Szukaj', 'Szukaj tekstu (Ctrl+F)', () => showSearch(false));
  const replaceTool = action('Zamień', 'Zamień tekst w szkicu (Ctrl+H)', () => showSearch(true));
  tools.append(findButton, replaceTool, undoButton, redoButton);
  const replaceButton = action('Zamień', 'Zamień zaznaczone wystąpienie w szkicu', replaceOne);
  replaceButton.id = 'se-replace-one';
  const replaceAllButton = action('Zamień wszystkie', 'Zamień wszystkie wystąpienia w szkicu', replaceAll);
  replaceAllButton.id = 'se-replace-all';
  search.append(findInput, sensitiveLabel, action('↑', 'Poprzednie wystąpienie', () => findNext(-1)),
    action('↓', 'Następne wystąpienie', () => findNext(1)), matchStatus,
    action('×', 'Zamknij wyszukiwanie', () => { search.hidden = true; textarea.focus(); }),
    replacement, replaceButton, replaceAllButton);
  root.append(tools, search, description, shell, nav, message); host.append(root);
  listen(nav, 'submit', event => { event.preventDefault(); goToLine(lineInput.value); });
  listen(findInput, 'input', () => { updateMatches(); refresh(); });
  listen(sensitive, 'change', () => { updateMatches(); refresh(); });
  listen(findInput, 'keydown', event => { if (event.key === 'Enter') { event.preventDefault(); findNext(event.shiftKey ? -1 : 1); } });
  listen(replacement, 'keydown', event => { if (event.key === 'Enter') { event.preventDefault(); replaceOne(); } });
  listen(textarea, 'input', event => changed(event.inputType));
  for (const type of ['scroll', 'select', 'keyup', 'click']) listen(textarea, type, () => refresh({emit: true}));
  listen(doc, 'selectionchange', () => { if (doc.activeElement === textarea) refresh({emit: true}); });
  listen(root, 'keydown', event => {
    const key = event.key.toLowerCase(), command = event.ctrlKey || event.metaKey;
    if (command && ['f', 'h', 'g', 's'].includes(key)) {
      event.preventDefault(); event.stopPropagation?.();
      if (key === 'f' || key === 'h') showSearch(key === 'h');
      if (key === 'g') { lineInput.focus(); lineInput.select?.(); }
      if (key === 's') onSave?.();
    } else if (command && (key === 'z' || key === 'y') && event.target === textarea) {
      event.preventDefault(); event.stopPropagation?.(); undo(key === 'y' || event.shiftKey ? 1 : -1);
    } else if (event.key === 'Tab' && event.target === textarea && !command && !event.altKey && !textarea.readOnly) {
      event.preventDefault(); indent(event.shiftKey);
    } else if (event.key === 'Escape' && !search.hidden) {
      event.preventDefault(); event.stopPropagation?.(); search.hidden = true; textarea.focus();
    }
  });
  listen(textarea, 'beforeinput', event => {
    if (event.inputType === 'historyUndo' || event.inputType === 'historyRedo') {
      event.preventDefault(); undo(event.inputType === 'historyUndo' ? -1 : 1);
    }
  });
  const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => refresh({emit: true})) : null;
  observer?.observe(textarea);
  if (typeof window !== 'undefined') listen(window, 'resize', () => refresh({emit: true}));
  doc.fonts?.ready?.then(() => { if (!destroyed) refresh({emit: true}); });
  refresh({emit: true});
  return Object.freeze({element: root, textarea, getValue: () => textarea.value,
    setReadOnly(next) { textarea.readOnly = Boolean(next); refresh({emit: true}); },
    focus() { textarea.focus({preventScroll: true}); refresh({emit: true}); },
    goToLine, selectRange, selectSymbol, refresh: () => refresh(), getState: stateForView,
    showSearch, findNext, replaceOne, replaceAll, undo: () => undo(-1), redo: () => undo(1),
    destroy() { destroyed = true; observer?.disconnect(); for (const dispose of disposers) dispose(); root.remove(); }});
}
