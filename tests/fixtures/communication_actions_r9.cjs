/* Production modules with a strict DOM surrogate. This is not browser QA. */
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
let document;
const checks = [];
function matches(node, selector) {
  if (selector.endsWith(':last-child')) return node.parentElement?.children.at(-1) === node && matches(node, selector.slice(0, -11));
  if (selector === 'button:not(:disabled)') return node.tagName === 'BUTTON' && !node.disabled;
  if (selector.startsWith('#')) return node.id === selector.slice(1);
  if (selector.startsWith('.')) return node.className.split(/\s+/).includes(selector.slice(1));
  const attribute = selector.match(/^\[([^=\]]+)(?:=["']?([^"'\]]+)["']?)?\]$/);
  if (attribute) return node.attrs[attribute[1]] !== undefined && (attribute[2] === undefined || node.attrs[attribute[1]] === attribute[2]);
  return node.tagName.toLowerCase() === selector;
}
class Element {
  constructor(tag = 'div') {
    Object.assign(this, {tagName: tag.toUpperCase(), children: [], listeners: {}, attrs: {}, dataset: {}, style: {},
      open: false, parentElement: null, value: '', checked: false, inert: false, _text: ''});
    this.classList = {add: (...items) => { this.className = [...new Set([...this.className.split(/\s+/), ...items])].filter(Boolean).join(' '); },
      remove: (...items) => { this.className = this.className.split(/\s+/).filter(v => !items.includes(v)).join(' '); },
      toggle: (name, value) => { const use = value === undefined ? !this.className.split(/\s+/).includes(name) : value; this.classList[use ? 'add' : 'remove'](name); return use; }};
  }
  get id() { return this.attrs.id || ''; } set id(value) { this.attrs.id = String(value); }
  get className() { return this.attrs.class || ''; } set className(value) { this.attrs.class = String(value); }
  get textContent() { return this._text + this.children.map(n => n.textContent).join(''); }
  set textContent(value) { this._text = String(value); this.children = []; }
  get disabled() { return this.attrs.disabled !== undefined; } set disabled(value) { if (value) this.attrs.disabled = ''; else delete this.attrs.disabled; }
  get hidden() { return this.attrs.hidden !== undefined; } set hidden(value) { if (value) this.attrs.hidden = ''; else delete this.attrs.hidden; }
  get readOnly() { return this.attrs.readonly !== undefined; } set readOnly(value) { if (value) this.attrs.readonly = ''; else delete this.attrs.readonly; }
  get title() { return this.attrs.title || ''; }
  // Native input.list has no setter and resolves a datalist or null.
  get list() { const target = document?.querySelector('#' + this.attrs.list); return target?.tagName === 'DATALIST' ? target : null; }
  append(...items) { for (const item of items) { const node = item instanceof Element ? item : new Text(String(item)); node.parentElement = this; this.children.push(node); } }
  prepend(...items) { const old = this.children; this.children = []; this.append(...items, ...old); }
  insertBefore(child, reference) { const index = this.children.indexOf(reference); if (index < 0) throw Error('NotFoundError'); child.parentElement = this; this.children.splice(index, 0, child); return child; }
  replaceChildren(...items) { this._text = ''; this.children = []; this.append(...items); }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
    if (key === 'value') this.value = String(value);
    if (key === 'checked') this.checked = true;
    if (key.startsWith('data-')) this.dataset[key.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = String(value);
  }
  getAttribute(key) { return this.attrs[key] ?? null; }
  removeAttribute(key) { delete this.attrs[key]; }
  addEventListener(name, fn) { (this.listeners[name] ??= []).push(fn); }
  removeEventListener(name, fn) { this.listeners[name] = (this.listeners[name] || []).filter(value => value !== fn); }
  async fire(name, supplied = {}) {
    const event = {type: name, target: this, button: 0, preventDefault() { this.defaultPrevented = true; }, stopImmediatePropagation() {}, ...supplied};
    if (typeof this['on' + name] === 'function') await this['on' + name](event);
    for (const fn of this.listeners[name] || []) await fn(event);
    await settle(); return event;
  }
  async click() { if (!this.disabled) return this.fire('click'); }
  focus() { document.activeElement = this; }
  scrollIntoView() {}
  contains(other) { for (let node = other; node; node = node.parentElement) if (node === this) return true; return false; }
  closest(selector) { for (let node = this; node; node = node.parentElement) if (matches(node, selector)) return node; return null; }
  querySelectorAll(selector) {
    const parts = selector.trim().split(/\s+/), result = [];
    function selected(node) {
      if (!matches(node, parts.at(-1))) return false;
      let ancestor = node.parentElement;
      for (let index = parts.length - 2; index >= 0; index--) {
        while (ancestor && !matches(ancestor, parts[index])) ancestor = ancestor.parentElement;
        if (!ancestor) return false;
        ancestor = ancestor.parentElement;
      }
      return true;
    }
    function walk(node) { for (const child of node.children) { if (selected(child)) result.push(child); walk(child); } }
    walk(this); return result;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  remove() { if (this.parentElement) this.parentElement.children = this.parentElement.children.filter(node => node !== this); this.parentElement = null; }
  showModal() { this.open = true; }
  close() { this.open = false; this.fire('close'); }
  getBoundingClientRect() { return {left: 0, top: 0, width: this.id === 'scene' ? 800 : 320, height: this.id === 'scene' ? 600 : 350}; }
  dispatchEvent(event) { for (const fn of this.listeners[event.type] || []) fn(event); return true; }
}
class Text extends Element { constructor(text) { super('#text'); this._text = text; } }
const body = new Element('body');
document = {body, readyState: 'complete', activeElement: null, listeners: {},
  createElement: tag => new Element(tag), createTextNode: text => new Text(text),
  querySelector: selector => body.querySelector(selector), querySelectorAll: selector => body.querySelectorAll(selector),
  getElementById: id => body.querySelector('#' + id), addEventListener(name, fn) { (this.listeners[name] ??= []).push(fn); },
  async fire(name, event) { for (const fn of this.listeners[name] || []) await fn(event); await settle(); }};
function node(tag, id, parent = body) { const result = new Element(tag); result.id = id; parent.append(result); return result; }
// Match the native textarea value normalization so raw CRLF preservation is
// tested through the retained draft and explicit validation payload, not display.
Object.defineProperty(Element.prototype, 'value', {
  configurable: true,
  get() { return this._value ?? ''; },
  set(value) { this._value = this.tagName === 'TEXTAREA' ? String(value).replace(/\r\n?/g, '\n') : String(value); }
});
// R9 workflows load the production control deck; the DOM is a strict surrogate.
node('div', 'studio'); const workspace = node('main', 'workspace'); workspace.className = 'workspace';
node('button', 'control-deck-button');
let current = {project: {project_id: 'project-r9', name: 'Studio fixture', revision: 3, artifacts: [{id: 'artifact-a', name: 'Reader', revision: 2}], relations: []}, selection: {type: 'artifact', id: 'artifact-a'}};
const profiles = [{profile_ref: 'drone.architect@1', id: 'drone.architect', title: 'Architekt', revision: 1, purpose: 'DRONE', instructions: 'Analyze exact source; propose, do not execute.', prompt_digest: 'd'.repeat(64)},
  {profile_ref: 'lpcl.proposer@1', id: 'lpcl.proposer', title: 'Planista LPCL', revision: 1, purpose: 'LPCL', instructions: 'Propose exact source with phase contracts.', prompt_digest: 'e'.repeat(64)}];
const catalog = {schema: 'lion.studio-communication-catalog/v1', status: 'READ', profiles,
  routes: ['LOCAL', 'SAAS'], max_parallel_legs: 4,
  internal_capabilities: [{capability: 'communication.inspect'}, {capability: 'model.validate'}],
  workers: [{worker_ref: 'worker.fixture', name: 'Descriptor only', status: 'NOT_BOUND', capabilities: ['fixture.inspect']} ]};
const stored = new Map(), calls = [];
let session = {transport_ready: true, session_observed: 'NOT_OBSERVED', session_attestation: 'NOT_ASSERTED', canonical_binding: 'NOT_ASSERTED', observation_source: 'UI_HEURISTIC', automatic_queue_dispatch: false};
let uncertainNextExecute = false, deferredPlan = null;
function makeLeg(leg) {
  if (leg.kind === 'WORKER') return {...leg, status: 'WORKER_NOT_BOUND', error: 'NO_EXECUTION_BINDING', proposal_only: true};
  if (leg.kind === 'INTERNAL') return {...leg, status: 'COMPLETED', result: {status: 'READ', digest: 'f'.repeat(64)}, accepted: {state: 'ADMITTED'}};
  if (leg.route === 'SAAS') return {...leg, status: 'CANONICAL_QUEUED', can_dispatch: true, accepted: {state: 'SAAS_QUEUED', correlation_id: leg.leg_id + '-correlation'}, transport: {status: 'WAITING_SESSION'}, conversation_id: leg.leg_id + '-conversation', answer: '', proposal_only: true};
  return {...leg, status: 'COMPLETED', answer: leg.kind === 'DRONE' ? 'Propozycja architekta.' : 'Odpowiedź lokalna.', accepted: {state: 'ADMITTED'}, transport: {status: 'DIRECT_LOCAL_RESULT'}, proposal_only: true};
}
async function client(path, args) {
  calls.push({path, args: args === undefined ? undefined : structuredClone(args)});
  if (path === '/api/runtime/status?refresh=1') return {configured: true, capabilities: {local_model_invoke: true, lpcl_submit: true}, services: {gateway: {status: 'CONNECTED', connected: true}, local_model: {status: 'CONNECTED', connected: true}}};
  if (path === '/api/runtime/snapshot') return {status: 'READ', missions: [], models: [{id: 'local-fixture'}], panels: [], errors: {}};
  if (path === '/api/lpcl/programs') return {items: []};
  if (path === '/api/runtime/lpcl/validate') return {status: 'INVALID_FIXTURE_FENCES', source_digest: args.source_digest};
  if (path === '/api/communication/catalog') return structuredClone(catalog);
  if (path === '/api/communication/profiles' && args === undefined) return {profiles: structuredClone(profiles)};
  if (path === '/api/communication/profiles') {
    assert.deepEqual(Object.keys(args).sort(), ['id', 'instructions', 'purpose', 'revision', 'title']);
    const profile = {...args, profile_ref: args.id + '@' + args.revision, prompt_digest: 'b'.repeat(64)};
    assert(!profiles.some(item => item.profile_ref === profile.profile_ref)); profiles.push(profile); return structuredClone(profile);
  }
  if (path === '/api/communication/runs?limit=30') return {runs: [...stored.values()].map(item => ({request_id: item.request_id, message: item.plan.message, status: item.run?.status || 'PLANNED'}))};
  if (path === '/api/communication/plan') {
    assert.deepEqual(Object.keys(args.semantic9d).sort(), [...'TSREIFAPD'].sort(), 'Backend requires all nine axes, each unknown may be null');
    for (const leg of args.legs) if (['INTERNAL', 'WORKER'].includes(leg.kind)) assert(!Object.hasOwn(leg, 'route'), 'Deterministic protocol does not accept cognitive route');
    for (const leg of args.legs) if (leg.kind === 'LPCL') assert.equal(leg.route, 'SAAS');
    if (deferredPlan) await deferredPlan.promise;
    const value = {schema: 'lion.studio-communication-plan/v1', request_id: args.request_id, status: 'PLANNED', plan_digest: 'a'.repeat(64), plan: structuredClone(args), authority_effect: 'NONE'};
    stored.set(args.request_id, {...structuredClone(value)}); return structuredClone(value);
  }
  if (path === '/api/communication/execute') {
    const item = stored.get(args.request_id); assert(item); assert.equal(args.plan_digest, item.plan_digest);
    if (!item.run) {
      item.run = {schema: 'lion.studio-communication-run/v1', request_id: args.request_id, plan_digest: item.plan_digest,
        status: item.plan.legs.some(leg => leg.route === 'SAAS' || leg.kind === 'WORKER') ? 'PARTIAL' : 'COMPLETED', legs: item.plan.legs.map(makeLeg),
        aggregation: {rule: item.plan.aggregation, status: item.plan.legs.some(leg => leg.route === 'SAAS' || leg.kind === 'WORKER') ? 'WAITING' : 'SATISFIED'}, authority_effect: 'NONE', proposal_only: true};
    }
    if (uncertainNextExecute) { uncertainNextExecute = false; item.run.status = 'DISPATCH_UNCONFIRMED'; item.run.legs[0].status = 'DISPATCH_UNCONFIRMED'; delete item.run.legs[0].answer; throw Error('TRANSPORT_UNCERTAIN'); }
    return structuredClone(item.run);
  }
  if (path === '/api/communication/transport') {
    const item = stored.get(args.request_id); assert.equal(args.plan_digest, item.plan_digest);
    const leg = item.run.legs.find(value => value.leg_id === args.leg_id); assert(leg.can_dispatch); assert(['WAITING_SESSION', 'CANONICAL_QUEUED', 'WAITING_TURN_READY', 'WAITING_TRANSPORT_SLOT'].includes(leg.status));
    leg.status = 'TRANSPORT_ATTEMPTED'; leg.can_dispatch = false; leg.transport = {status: 'BOUND_SENT'}; return structuredClone(item.run);
  }
  if (path.startsWith('/api/communication/run?')) {
    const id = new URL(path, 'http://localhost').searchParams.get('request_id'), item = stored.get(id); assert(item, 'Unknown request ' + id);
    return structuredClone(item.run || {...item, legs: item.plan.legs.map(leg => ({...leg, status: 'PLANNED'}))});
  }
  if (path === '/api/runtime/browser/session/status') return structuredClone(session);
  if (path === '/api/runtime/browser/session/open') { assert.deepEqual(Object.keys(args), ['target']); assert(['login', 'project'].includes(args.target)); return {status: 'OPENED', target: args.target, external_send_count: 0}; }
  throw Error('Unexpected API ' + path);
}
const memory = new Map();
const win = {document, innerWidth: 1280, innerHeight: 900, location: {origin: 'http://127.0.0.1:18765'}, listeners: {}, crypto: require('node:crypto').webcrypto,
  addEventListener(name, fn) { (this.listeners[name] ??= []).push(fn); }, dispatchEvent(event) { for (const fn of this.listeners[event.type] || []) fn(event); return true; },
  LionStudio: {apiWorkbench: client, get state() { return structuredClone(current); }}};
const context = vm.createContext({document, window: win, Node: Element, structuredClone, URL, URLSearchParams, Blob, Event, TextEncoder, Date,
  localStorage: {getItem: key => memory.get(key) ?? null, setItem: (key, value) => memory.set(key, String(value))},
  setTimeout, clearTimeout, setInterval: (...args) => { const timer = setInterval(...args); timer.unref(); return timer; }, clearInterval, innerWidth: 1280, innerHeight: 900, console});
function load() { vm.runInContext("'use strict';\n(() => {\n" + fs.readFileSync('src/lion_studio/web/control-deck.js', 'utf8') + '\n})();', context); }
const q = id => { const value = document.querySelector('#' + id); assert(value, 'Missing #' + id); return value; };
const all = selector => document.querySelectorAll(selector);
const findButton = label => { const value = q('cd-body').querySelectorAll('button').find(item => item.textContent === label); assert(value, 'Missing button ' + label); return value; };
async function settle() { for (let i = 0; i < 120; i++) await Promise.resolve(); }
async function set(id, value, event = 'input') { q(id).value = value; await q(id).fire(event); }
const sendCalls = () => calls.filter(item => item.path === '/api/communication/execute').length;
const latestPlan = () => calls.findLast(item => item.path === '/api/communication/plan').args;
const latestRun = () => stored.get(latestPlan().request_id).run;
(async () => {
  load(); await win.LionControlDeck.open();
  assert.equal(win.LionControlDeck.state.tab, 'holomosaic');
  assert(q('cd-body').textContent.includes('Broker holomozaikowy'));
  assert.equal(sendCalls(),0);
  await win.LionControlDeck.open('communication');
  for (const id of ['factory', 'missions', 'fleet', 'models', 'lpcl', 'conversations', 'core', 'descriptions', 'algorithms', 'code', 'services', 'runtime', 'session']) assert(q('cd-tab-' + id));
  assert.equal(sendCalls(), 0); assert(q('cd-body').textContent.includes('Broker komunikacji artefaktów'));
  checks.push('native_broker_is_default_preserves_existing_tabs_and_opening_never_sends');

  await set('cd-communication-message', 'Zbadaj kontrakt czytnika.'); await q('cd-communication-plan').click();
  assert.equal(sendCalls(), 0); let plan = latestPlan();
  assert.equal(plan.source.artifact_id, 'artifact-a'); assert.equal(plan.source.revision, 2); assert.equal(plan.context.project_ref.revision, 3);
  assert.equal(plan.legs[0].kind, 'MODEL'); assert.equal(plan.legs[0].route, 'LOCAL');
  assert(q('cd-communication-execute')); assert(q('cd-body').textContent.includes('a'.repeat(64)));
  checks.push('plan_pins_source_context_and_digest_without_dispatch');

  const firstId = plan.request_id; await set('cd-communication-message', 'Zmieniony cel.'); assert(q('cd-communication-execute').disabled);
  await q('cd-communication-execute').click(); assert.equal(sendCalls(), 0); await q('cd-communication-plan').click();
  assert.notEqual(latestPlan().request_id, firstId); current.project.revision++; await q('cd-communication-execute').click(); assert.equal(sendCalls(), 0); assert(q('cd-status').textContent.includes('nie odpowiada'));
  checks.push('scene_context_change_blocks_stale_execution'); await q('cd-communication-plan').click(); await q('cd-communication-execute').click(); assert.equal(sendCalls(), 1);
  assert(q('cd-body').textContent.includes('Odpowiedź lokalna.')); assert(all('[data-answer-state=RECEIVED]').length === 1);
  checks.push('editing_invalidates_exact_plan_then_local_result_has_separate_stages');

  assert(q('cd-communication-execute').disabled, 'Executed plan must not offer repeat submission');
  await set('cd-communication-leg-1-kind', 'DRONE', 'change');
  assert.equal(q('cd-communication-leg-1-profile_ref').value, 'drone.architect@1');
  await q('cd-communication-plan').click(); assert.equal(latestPlan().legs[0].profile_ref, 'drone.architect@1');
  await q('cd-communication-execute').click(); assert(q('cd-body').textContent.includes('Propozycja architekta.'));
  await set('cd-communication-profile-id', 'drone.architect'); await set('cd-communication-profile-revision', 2); await set('cd-communication-profile-title', 'Architekt źródeł');
  await set('cd-communication-profile-instructions', 'Nowa jawna wersja analizy, bez wykonywania.'); const beforeProfile = sendCalls();
  await q('cd-communication-profile-save').click(); assert.equal(sendCalls(), beforeProfile); assert.equal(profiles.at(-1).profile_ref, 'drone.architect@2');
  assert(!document.querySelector('#cd-communication-execute'));
  await set('cd-communication-leg-1-profile_ref', 'drone.architect@2', 'change'); await q('cd-communication-plan').click(); assert.equal(latestPlan().legs[0].profile_ref, 'drone.architect@2');
  checks.push('logical_drone_pins_immutable_prompt_revision_and_saving_never_dispatches');

  await set('cd-communication-leg-1-kind', 'LPCL', 'change'); assert.equal(q('cd-communication-leg-1-route').value, 'SAAS');
  assert.equal(q('cd-communication-leg-1-profile_ref').value, 'lpcl.proposer@1'); await q('cd-communication-plan').click(); await q('cd-communication-execute').click();
  assert.equal(latestRun().legs[0].status, 'CANONICAL_QUEUED'); assert(!all('[data-answer-state=RECEIVED]').length); assert(q('cd-body').textContent.includes('Efekt wykonawczy: NONE'));
  const beforeSession = sendCalls(); await win.LionControlDeck.open('session'); assert(q('cd-body').textContent.includes('NOT_OBSERVED'));
  await q('cd-session-open-login').click(); assert.deepEqual(calls.findLast(item => item.path.endsWith('/session/open')).args, {target: 'login'});
  await q('cd-session-open-project').click(); assert.deepEqual(calls.findLast(item => item.path.endsWith('/session/open')).args, {target: 'project'});
  session.session_observed = 'COMPOSER_OBSERVED'; await q('cd-session-check').click();
  assert(q('cd-body').textContent.includes('Formularz rozmowy jest widoczny')); assert(q('cd-body').textContent.includes('nie potwierdza uprawnień konta'));
  assert.equal(sendCalls(), beforeSession); assert(!q('cd-body').textContent.includes('AUTHENTICATED'));
  checks.push('lpcl_saas_is_candidate_and_session_open_is_exact_no_send_without_login_claim');

  await win.LionControlDeck.open('communication');
  const noNewSubmit = sendCalls(); await q('cd-communication-transport-leg-1').click();
  assert.equal(sendCalls(), noNewSubmit); assert(!document.querySelector('#cd-communication-transport-leg-1')); assert(q('cd-body').textContent.includes('TRANSPORT_ATTEMPTED'));
  assert(!calls.some(item => item.path.includes('/conversations/chat') || item.path.includes('/conversations/create')));
  checks.push('explicit_leg_transport_after_login_keeps_exact_canonical_turn_and_disables_retry_after_attempt');
  // An existing unsaved canonical and panel draft must survive the transfer.
  await win.LionControlDeck.open('lpcl'); await set('cd-lpcl-source', 'RUN previous_canonical\nPHASE keep\n');
  await set('cd-lpcl-surface', 'panel', 'change'); await set('cd-panel-lpcl-source', 'previous panel draft\nkeep exactly\n');
  await win.LionControlDeck.open('communication');
  const lpclRun = latestRun(), rawLPCL = ' \r\n```lpcl\r\nRUN candidate\r\nPHASE inspect\r\n```\r\n';
  const answerDigest = require('node:crypto').createHash('sha256').update(JSON.stringify(rawLPCL)).digest('hex');
  lpclRun.legs[0].status = 'COMPLETED'; lpclRun.legs[0].answer = rawLPCL; lpclRun.legs[0].answer_digest = answerDigest; lpclRun.status = 'COMPLETED';
  await q('cd-communication-observe').click(); const transferCallStart = calls.length, beforeLPCLTransfer = sendCalls();
  await q('cd-communication-lpcl-leg-1').click();
  assert.equal(win.LionControlDeck.state.tab, 'lpcl'); assert.equal(q('cd-lpcl-surface').value, 'panel');
  assert.equal(q('cd-panel-lpcl-source').value, rawLPCL.replace(/\r\n/g, '\n'), 'Native display normalizes CRLF but retained raw draft must not');
  const provenance = win.LionControlDeck.state.lpclTransfer.candidate;
  assert.equal(provenance.source, rawLPCL); assert.equal(provenance.request_id, lpclRun.request_id); assert.equal(provenance.leg_id, 'leg-1'); assert.equal(provenance.answer_digest, answerDigest);
  assert.equal(provenance.source_sha256, require('node:crypto').createHash('sha256').update(rawLPCL).digest('hex'));
  assert.equal(sendCalls(), beforeLPCLTransfer);
  assert(!calls.slice(transferCallStart).some(item => /(?:\/compile|\/validate|\/submit|\/activate|\/execute|\/transport|\/conversations\/chat)/.test(item.path)), 'Transfer is not parsing, validation, registration, activation or a model resend');
  assert(q('cd-body').textContent.includes('usuń je ręcznie')); assert(q('cd-lpcl-restore-draft'));
  await q('cd-panel-lpcl-validate').click(); const explicitValidation = calls.findLast(item => item.path === '/api/runtime/lpcl/validate');
  assert.equal(explicitValidation.args.source, rawLPCL, 'Explicit validation consumes original bytes even though textarea display normalized line endings');
  assert.equal(explicitValidation.args.source_digest, provenance.source_sha256); assert(!calls.some(item => item.path === '/api/runtime/lpcl/submit'));
  await set('cd-panel-lpcl-source', 'RUN edited_by_operator\nPHASE inspect\n'); assert(q('cd-lpcl-candidate-state').textContent.includes('różni się')); assert(!q('cd-body').textContent.includes('INVALID_FIXTURE_FENCES'), 'An edited source must not keep stale validation visible');
  assert.equal(win.LionControlDeck.state.lpclTransfer.candidate.source, rawLPCL, 'Manual edits retain the original response provenance');
  await q('cd-lpcl-restore-draft').click(); assert.equal(q('cd-lpcl-surface').value, 'panel'); assert.equal(q('cd-panel-lpcl-source').value, 'previous panel draft\nkeep exactly\n');
  await set('cd-lpcl-surface', 'canonical', 'change'); assert.equal(q('cd-lpcl-source').value, 'RUN previous_canonical\nPHASE keep\n');
  checks.push('completed_lpcl_transfer_preserves_raw_crlf_fences_provenance_and_previous_drafts_without_automatic_effects');
  await win.LionControlDeck.open('communication');
  await set('cd-communication-leg-1-kind', 'MODEL', 'change'); await set('cd-communication-leg-1-route', 'LOCAL', 'change');
  await q('cd-communication-add-leg').click(); assert(q('cd-communication-leg-2-kind')); await q('cd-communication-plan').click();
  plan = latestPlan(); assert.equal(plan.legs.length, 2); assert.notEqual(plan.legs[0].leg_id, plan.legs[1].leg_id); await q('cd-communication-execute').click();
  assert.equal(latestRun().status, 'PARTIAL'); assert.equal(all('[data-answer-state=RECEIVED]').length, 1); assert(q('cd-body').textContent.includes('CANONICAL_QUEUED'));
  const parallelRun = latestRun(); parallelRun.legs[1].status = 'WAITING_TRANSPORT_SLOT'; parallelRun.legs[1].transport = {status: 'WAITING_TRANSPORT_SLOT'};
  await q('cd-communication-observe').click(); assert(q('cd-body').textContent.includes('Transport przeglądarki zajęty'));
  assert(q('cd-communication-transport-leg-2')); const beforeSlotTransport = sendCalls(); await q('cd-communication-transport-leg-2').click(); assert.equal(sendCalls(), beforeSlotTransport); assert(!document.querySelector('#cd-communication-transport-leg-2'));
  checks.push('parallel_logical_legs_wait_for_browser_slot_then_use_one_explicit_transport');
  parallelRun.legs[1].status = 'COMPLETED'; parallelRun.legs[1].answer = 'Odpowiedź SaaS z właściwej rozmowy.'; parallelRun.status = 'COMPLETED'; parallelRun.aggregation.status = 'SATISFIED';
  const beforeObserve = sendCalls(); await q('cd-communication-observe').click(); assert.equal(sendCalls(), beforeObserve);
  assert.equal(all('[data-answer-state=RECEIVED]').length, 2); assert(q('cd-body').textContent.includes('Odpowiedź SaaS z właściwej rozmowy.'));
  await set('cd-communication-aggregation', 'FIRST_SUCCESS', 'change'); await q('cd-communication-plan').click(); assert.equal(latestPlan().aggregation, 'FIRST_SUCCESS');
  checks.push('parallel_legs_keep_individual_answers_and_observation_never_reposts');

  await q('cd-communication-add-leg').click(); await q('cd-communication-add-leg').click(); assert(q('cd-communication-add-leg').disabled); assert.equal(all('.cd-route-card').length, 4);
  const removeButtons = q('cd-body').querySelectorAll('button').filter(item => item.textContent === 'Usuń gałąź'); await removeButtons.at(-1).click();
  const removeAgain = q('cd-body').querySelectorAll('button').filter(item => item.textContent === 'Usuń gałąź'); await removeAgain.at(-1).click();
  const removeSecond = q('cd-body').querySelectorAll('button').filter(item => item.textContent === 'Usuń gałąź'); await removeSecond.at(-1).click();
  assert.equal(all('.cd-route-card').length, 1); assert(findButton('Usuń gałąź').disabled);
  checks.push('parallel_branch_editor_enforces_max_four_and_preserves_one');

  await set('cd-communication-leg-1-kind', 'INTERNAL', 'change'); await set('cd-communication-leg-1-capability', 'model.validate', 'change');
  assert.equal(JSON.parse(q('cd-communication-leg-1-arguments_text').value).project.revision, current.project.revision);
  await q('cd-communication-plan').click(); assert.equal(latestPlan().legs[0].arguments.project.project_id, current.project.project_id); assert(!Object.hasOwn(latestPlan().legs[0], 'route')); await q('cd-communication-execute').click(); assert(q('cd-body').textContent.includes('Wynik funkcji deterministycznej'));
  checks.push('internal_capability_is_typed_registry_function_with_explicit_arguments');

  await set('cd-communication-leg-1-kind', 'WORKER', 'change'); assert(q('cd-body').textContent.includes('Wpis w rejestrze opisuje kontrakt'));
  await q('cd-communication-plan').click(); assert.equal(latestPlan().legs[0].worker_ref, 'worker.fixture'); await q('cd-communication-execute').click();
  assert(q('cd-body').textContent.includes('NO_EXECUTION_BINDING')); assert(!all('[data-answer-state=RECEIVED]').length);
  checks.push('worker_descriptor_is_not_reported_as_running_or_completed');
  const workerRun = latestRun(); workerRun.legs[0].status = 'COMPLETED'; delete workerRun.legs[0].error; workerRun.legs[0].result = {status: 'COMPLETED', output: {checksum: 42}, output_digest: 'c'.repeat(64)}; workerRun.status = 'COMPLETED';
  await q('cd-communication-observe').click(); assert.equal(all('[data-answer-state=RECEIVED]').length, 1); assert(q('cd-body').textContent.includes('Wynik związanego workera i potwierdzenie')); assert(q('cd-body').textContent.includes('checksum'));
  checks.push('verified_completed_worker_displays_deterministic_output_separately_from_model_text');

  await set('cd-communication-leg-1-kind', 'MODEL', 'change'); await set('cd-communication-leg-1-route', 'SAAS', 'change'); await set('cd-communication-message', 'Uncertain exact turn');
  await q('cd-communication-plan').click(); uncertainNextExecute = true; await q('cd-communication-execute').click();
  assert(q('cd-status').textContent.includes('TRANSPORT_UNCERTAIN')); assert(q('cd-body').textContent.includes('DISPATCH_UNCONFIRMED')); assert(!document.querySelector('#cd-communication-transport-leg-1'), 'Uncertainty forbids dispatch even when a stale can_dispatch flag is true');
  const uncertainId = latestPlan().request_id, beforeReload = sendCalls(); await q('cd-communication-observe').click(); await q('cd-communication-refresh').click(); assert.equal(sendCalls(), beforeReload);
  win.LionControlDeck.close(); q('control-deck').remove(); load(); await win.LionControlDeck.open('communication');
  assert.equal(sendCalls(), beforeReload); assert.equal(win.LionControlDeck.state.communication.requestId, uncertainId); assert(q('cd-body').textContent.includes('DISPATCH_UNCONFIRMED'));
  checks.push('uncertain_effect_survives_reload_and_refresh_only_reconciles_same_request');

  const firstRun = [...stored.values()].find(value => value.run?.legs[0].answer === 'Odpowiedź lokalna.');
  await set('cd-communication-run-id', firstRun.request_id, 'change'); assert(q('cd-body').textContent.includes('Odpowiedź lokalna.'));
  await set('cd-communication-run-id', uncertainId, 'change'); assert(!q('cd-body').textContent.includes('Odpowiedź lokalna.'));
  checks.push('changing_request_clears_previous_answer_and_keeps_request_identity');

  current.selection = null; current.project = null; await set('cd-communication-message', 'Operator bez sceny'); await q('cd-communication-plan').click(); assert.equal(latestPlan().source.artifact_id, 'urn:0n:studio:operator');
  checks.push('operator_can_address_broker_without_a_scene_artifact');
  win.LionControlDeck.close();
  console.log(JSON.stringify({status: 'PASS', qualification: 'STRICT_DOM_SURROGATE_NOT_BROWSER', checks, api_calls: calls.length, contract_inputs: {plans: calls.filter(item => item.path === '/api/communication/plan').map(item => item.args), profiles: calls.filter(item => item.path === '/api/communication/profiles' && item.args).map(item => item.args)}}));
})().catch(error => { console.error(error); process.exitCode = 1; });
