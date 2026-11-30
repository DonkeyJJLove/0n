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
let uncertainNextExecute = false, deferredPlan = null, failObserve = false, rejectNextExecute = false;
let gatewayOrigin = 'http://127.0.0.1:8780', localOrigin = 'http://127.0.0.1:8772', omitBinding = false;
const runtimeBinding = () => require('node:crypto').createHash('sha256').update(gatewayOrigin + '|' + localOrigin).digest('hex');
function makeLeg(leg) {
  if (leg.kind === 'WORKER') return {...leg, status: 'WORKER_NOT_BOUND', error: 'NO_EXECUTION_BINDING', proposal_only: true};
  if (leg.kind === 'INTERNAL') return {...leg, status: 'COMPLETED', result: {status: 'READ', digest: 'f'.repeat(64)}, accepted: {state: 'ADMITTED'}};
  if (leg.route === 'SAAS') return {...leg, status: 'CANONICAL_QUEUED', can_dispatch: true, accepted: {state: 'SAAS_QUEUED', correlation_id: leg.leg_id + '-correlation'}, transport: {status: 'WAITING_SESSION'}, conversation_id: leg.leg_id + '-conversation', answer: '', proposal_only: true};
  return {...leg, status: 'COMPLETED', answer: leg.kind === 'DRONE' ? 'Propozycja architekta.' : 'Odpowiedź lokalna.', accepted: {state: 'ADMITTED'}, transport: {status: 'DIRECT_LOCAL_RESULT'}, proposal_only: true};
}
async function client(path, args) {
  calls.push({path, args: args === undefined ? undefined : structuredClone(args)});
  if (path === '/api/runtime/status?refresh=1') return {configured: true, configuration: {gateway_url: gatewayOrigin, local_model_url: localOrigin, ...(omitBinding ? {} : {binding_digest: runtimeBinding()})}, capabilities: {local_model_invoke: true, model_invoke: true, lpcl_submit: true}, services: {gateway: {status: 'CONNECTED', connected: true}, local_model: {status: 'CONNECTED', connected: true}}};
  if (path === '/api/runtime/snapshot') return {status: 'READ', missions: [], models: [{id: 'local-fixture'}, {id: 'local-second'}], panels: [], errors: {}};
  if (path === '/api/runtime/models/invoke') {
    assert.equal(args._expected_runtime_binding_digest, runtimeBinding(), 'Invoke pins the exact configuration observed by its fresh preflight');
    const direct = args.provider === 'local_model';
    const model = direct ? args.model : null;
    return {schema: 'lion.studio-runtime-model-result/v1', status: 'COMPLETED', provider: args.provider,
      answer: direct ? 'Jestem GPT-4. This is generated self-description, not identity.' : 'Gateway returned its configured model response.',
      model, authority_effect: 'NONE', proposal_only: true,
      runtime_model_receipt: {schema: 'lion.studio-runtime-model-receipt/v1', requested_recipient: args.provider,
        endpoint: direct ? localOrigin + '/v1/chat/completions' : gatewayOrigin + '/api/chat',
        request_payload_sha256: 'c'.repeat(64), requested_model: model, upstream_model: model,
        upstream_model_source: direct ? 'CHAT_COMPLETIONS_MODEL' : 'NOT_REPORTED',
        model_identity_qualification: direct ? 'UPSTREAM_REPORTED_NOT_INDEPENDENTLY_ATTESTED' : 'NOT_OBSERVED',
        model_inference_observed: direct, saas_delivery_observed: false,
        authority_effect: 'NONE', qualification: 'TRANSPORT_METADATA_NOT_GENERATED_ANSWER_TEXT'}};
  }
  if (path === '/api/runtime/saas/turns') return {items: []};
  if (path.startsWith('/api/runtime/conversations?')) return {conversations: []};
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
    if (rejectNextExecute) { rejectNextExecute = false; item.run.status = 'FAILED'; item.run.legs[0] = {...item.run.legs[0], status: 'REJECTED_BEFORE_SUBMISSION', answer: '', can_dispatch: false, submission_observation: structuredClone(rejection), error: {code: 'CANONICAL_CHAT_SCHEMA_REJECTED_NO_ADMISSION'}}; }
    if (uncertainNextExecute) { uncertainNextExecute = false; item.run.status = 'DISPATCH_UNCONFIRMED'; item.run.legs[0].status = 'DISPATCH_UNCONFIRMED'; delete item.run.legs[0].answer; throw Error('TRANSPORT_UNCERTAIN'); }
    item.run.request_summary = {message: item.plan.message, output_language: item.plan.output_language};
    return structuredClone(item.run);
  }
  if (path === '/api/communication/transport') {
    const item = stored.get(args.request_id); assert.equal(args.plan_digest, item.plan_digest);
    const leg = item.run.legs.find(value => value.leg_id === args.leg_id); assert(leg.can_dispatch); assert(['WAITING_SESSION', 'CANONICAL_QUEUED', 'WAITING_TURN_READY', 'WAITING_TRANSPORT_SLOT'].includes(leg.status));
    leg.status = 'TRANSPORT_ATTEMPTED'; leg.can_dispatch = false; leg.transport = {status: 'BOUND_SENT'}; return structuredClone(item.run);
  }
  if (path.startsWith('/api/communication/run?')) {
    if (failObserve) throw Error('OBSERVATION_UNAVAILABLE');
    const id = new URL(path, 'http://localhost').searchParams.get('request_id'), item = stored.get(id); assert(item, 'Unknown request ' + id);
    return structuredClone({...item.run || {...item, legs: item.plan.legs.map(leg => ({...leg, status: 'PLANNED'}))}, request_summary: {message: item.plan.message, output_language: item.plan.output_language}});
  }
  if (path === '/api/runtime/browser/session/status') return structuredClone(session);
  if (path === '/api/runtime/browser/session/open') { assert.deepEqual(Object.keys(args), ['target']); assert(['login', 'project'].includes(args.target)); return {status: 'OPENED', target: args.target, external_send_count: 0}; }
  throw Error('Unexpected API ' + path);
}
const memory = new Map();
const win = {document, innerWidth: 1280, innerHeight: 900, location: {origin: 'http://127.0.0.1:18765'}, listeners: {}, crypto: require('node:crypto').webcrypto,
  addEventListener(name, fn) { (this.listeners[name] ??= []).push(fn); }, dispatchEvent(event) { for (const fn of this.listeners[event.type] || []) fn(event); return true; },
  LionStudio: {apiWorkbench: client, get state() { return structuredClone(current); }}};
const intervals = new Map(); let nextInterval = 0;
const rejection = {stage: 'CANONICAL_HTTP_VALIDATION', outcome: 'REJECTED_BEFORE_QUESTION_SUBMISSION', code: 'CANONICAL_CHAT_SCHEMA_REJECTED_NO_ADMISSION', question_submitted: false, retry_policy: 'NEW_EXPLICIT_PLAN_AFTER_ADAPTER_UPGRADE', source: {operation: 'runtime.conversations.chat', http_status: 400, upstream_error: 'model chat schema'}, qualification: 'EXACT_STRUCTURED_HTTP_REFUSAL'};
const context = vm.createContext({document, window: win, Node: Element, structuredClone, URL, URLSearchParams, Blob, Event, TextEncoder, Date,
  localStorage: {getItem: key => memory.get(key) ?? null, setItem: (key, value) => memory.set(key, String(value))},
  setTimeout, clearTimeout, setInterval: callback => { const id = ++nextInterval; intervals.set(id, callback); return id; }, clearInterval: id => intervals.delete(id), innerWidth: 1280, innerHeight: 900, console});
function load() { vm.runInContext("'use strict';\n(() => {\n" + fs.readFileSync('src/lion_studio/web/control-deck.js', 'utf8') + '\n})();', context); }
const q = id => { const value = document.querySelector('#' + id); assert(value, 'Missing #' + id); return value; };
const all = selector => document.querySelectorAll(selector);
const findButton = label => { const value = q('cd-body').querySelectorAll('button').find(item => item.textContent === label); assert(value, 'Missing button ' + label); return value; };
async function settle() { for (let i = 0; i < 120; i++) await Promise.resolve(); }
async function set(id, value, event = 'input') { q(id).value = value; await q(id).fire(event); }
const sendCalls = () => calls.filter(item => item.path === '/api/communication/execute').length;
const latestPlan = () => calls.findLast(item => item.path === '/api/communication/plan').args;
const latestRun = () => stored.get(latestPlan().request_id).run;
async function tick() { for (const callback of [...intervals.values()]) callback(); await settle(); }
const posts = () => calls.filter(call => call.args !== undefined);
function seed(id, legs, message = 'Original archived task ąć\nDo not invent the source.', language = 'pl') {
  const plan = {request_id: id, source: {artifact_id: 'urn:0n:studio:operator'}, message, output_language: language, legs: legs.map(leg => ({leg_id: leg.leg_id, kind: leg.kind, route: leg.route})), context: {}, aggregation: 'ALL'};
  stored.set(id, {request_id: id, plan_digest: 'b'.repeat(64), plan, run: {request_id: id, status: 'PENDING', plan_digest: 'b'.repeat(64), legs: structuredClone(legs), authority_effect: 'NONE'}});
}
async function reloadModelsWith(id) {
  win.LionControlDeck.close(); q('control-deck').remove();
  memory.set('lion-studio-models-saas-request:http://127.0.0.1:18765', id);
  load(); await win.LionControlDeck.open('models'); await set('cd-model-provider', 'saas', 'change');
}
(async () => {
  load(); await win.LionControlDeck.open('models'); await set('cd-model-provider', 'saas', 'change');
  const exact = '  Kanoniczne pytanie ąć\nDrugi wiersz.  ';
  await set('cd-model-message', exact); await set('cd-model-language', 'pl', 'change');
  await set('cd-model-saas-context', '{"old":"must not be silently restored"}'); await set('cd-model-saas-conversation', 'old-conversation');
  await q('cd-model-saas-plan').click(); const id = latestPlan().request_id; rejectNextExecute = true; await q('cd-model-saas-execute').click();
  const rejectionBanner = q('cd-model-saas-submission-rejection');
  assert.equal(rejectionBanner.getAttribute('role'), 'alert'); assert(rejectionBanner.textContent.includes('Pytanie nie zostało wysłane do SaaS'));
  assert(rejectionBanner.textContent.includes('CANONICAL_HTTP_VALIDATION')); assert(rejectionBanner.textContent.includes('question_submitted=false'));
  assert(rejectionBanner.textContent.includes('model chat schema')); assert(rejectionBanner.textContent.includes('REJECTED_BEFORE_SUBMISSION'));
  assert(q('cd-body').textContent.includes('Nie przyjęto pytania · odrzucono przed wysłaniem'));
  assert(q('cd-body').textContent.includes('Nie wykonano transportu do SaaS')); assert.equal(all('[data-answer-state=RECEIVED]').length, 0);
  assert(q('cd-body').textContent.includes('CONNECTED')); assert(q('cd-body').textContent.includes('CONNECTED opisuje dostępność usługi HTTP.'));
  const children = q('cd-body').children; assert(children.indexOf(rejectionBanner) < children.findIndex(item => item.className.split(/\s+/).includes('cd-grid')));
  assert(q('cd-model-saas-execute').disabled); assert(!document.querySelector('#cd-model-saas-transport'));
  assert(q('cd-model-saas-poll').disabled); assert(!q('cd-model-saas-poll').checked); assert.equal(intervals.size, 0);
  const beforeTerminalTicks = calls.length; await tick(); await tick(); assert.equal(calls.length, beforeTerminalTicks);
  checks.push('proven_pre_submission_rejection_has_critical_banner_before_plan_and_no_false_admission_or_answer');
  checks.push('terminal_rejection_stops_polling_and_hides_transport_despite_connected_local_services');

  const sourceRun = structuredClone(win.LionControlDeck.state.modelSaas.run), postsBeforeCopy = posts().length;
  await q('cd-model-saas-rejection-copy').click();
  assert.equal(q('cd-model-message').value, exact); assert.equal(q('cd-model-language').value, 'pl');
  assert.equal(q('cd-model-saas-context').value, '{}'); assert.equal(q('cd-model-saas-conversation').value, ''); assert(!q('cd-model-saas-selection').checked);
  assert.equal(win.LionControlDeck.state.modelSaas.requestId, id); assert.equal(JSON.stringify(win.LionControlDeck.state.modelSaas.run), JSON.stringify(sourceRun));
  assert.equal(win.LionControlDeck.state.modelSaas.plan, null); assert(q('cd-model-saas-execute').disabled); assert.equal(posts().length, postsBeforeCopy);
  assert(q('cd-model-saas-submission-rejection')); assert(stored.get(id));
  const beforeManual = calls.length; await q('cd-model-saas-observe').click(); assert(calls.slice(beforeManual).every(call => call.args === undefined));
  checks.push('copy_rejected_task_restores_exact_message_and_language_only_without_changing_archive_or_posting');

  const beforeReload = posts().length; await reloadModelsWith(id);
  assert(q('cd-model-saas-submission-rejection')); assert.equal(intervals.size, 0); assert.equal(posts().length, beforeReload);
  await q('cd-model-saas-rejection-copy').click(); assert.equal(q('cd-model-message').value, exact); assert.equal(posts().length, beforeReload);
  const beforeDisabledExecute = sendCalls(); await q('cd-model-saas-execute').click(); assert.equal(sendCalls(), beforeDisabledExecute);
  await q('cd-model-saas-plan').click(); const newId = latestPlan().request_id;
  assert.notEqual(newId, id); assert.equal(latestPlan().message, exact); assert.equal(latestPlan().output_language, 'pl');
  assert(!Object.hasOwn(latestPlan().legs[0], 'conversation_id')); assert.deepEqual(latestPlan().context, {});
  assert.equal(stored.get(id).run.legs[0].status, 'REJECTED_BEFORE_SUBMISSION'); assert.equal(sendCalls(), beforeDisabledExecute);
  checks.push('reload_reads_rejection_and_restores_draft_without_resend_then_explicit_plan_has_new_identity');

  const legacyId = 'fixture-legacy-model-chat-schema';
  seed(legacyId, [{leg_id: 'model-saas', kind: 'MODEL', route: 'SAAS', status: 'SUBMISSION_UNCONFIRMED', admitted_at: '2026-10-18T17:00:00Z', submission_observation: rejection, error: {code: 'RUNTIME_HTTP_400', detail: 'model chat schema'}, can_dispatch: false}]);
  const beforeLegacy = posts().length; await reloadModelsWith(legacyId);
  assert(q('cd-model-saas-submission-rejection').textContent.includes('SUBMISSION_UNCONFIRMED'));
  assert(q('cd-model-saas-submission-rejection').textContent.includes('EXACT_STRUCTURED_HTTP_REFUSAL'));
  assert(q('cd-body').textContent.includes('Nie przyjęto pytania · odrzucono przed wysłaniem'));
  assert.equal(win.LionControlDeck.state.modelSaas.run.legs[0].status, 'SUBMISSION_UNCONFIRMED');
  assert.equal(intervals.size, 0); await tick(); assert.equal(posts().length, beforeLegacy);
  await q('cd-model-saas-rejection-copy').click(); assert.equal(q('cd-model-message').value, stored.get(legacyId).plan.message); assert.equal(posts().length, beforeLegacy);
  checks.push('legacy_uncertain_record_keeps_original_status_and_displays_read_only_rejection_assessment');

  const unknownId = 'fixture-unproven-timeout';
  seed(unknownId, [{leg_id: 'model-saas', kind: 'MODEL', route: 'SAAS', status: 'SUBMISSION_UNCONFIRMED', error: {code: 'RUNTIME_HTTP_400', detail: 'model chat schema'}, can_dispatch: false}]);
  await reloadModelsWith(unknownId); assert(!document.querySelector('#cd-model-saas-submission-rejection')); assert(!document.querySelector('#cd-model-saas-rejection-copy'));
  assert(!q('cd-model-saas-poll').disabled); assert(intervals.size > 0);
  const beforePendingTick = calls.length; await tick(); assert(calls.length > beforePendingTick); assert(calls.slice(beforePendingTick).every(call => call.args === undefined));
  checks.push('unproven_or_network_uncertainty_is_not_reclassified_from_error_text_and_remains_read_only_observable');

  const staleFlagId = 'fixture-stale-dispatch-flag';
  seed(staleFlagId, [{leg_id: 'model-saas', kind: 'MODEL', route: 'SAAS', status: 'WAITING_SESSION', can_dispatch: true, submission_observation: rejection}]);
  await reloadModelsWith(staleFlagId); assert(q('cd-model-saas-submission-rejection')); assert(!document.querySelector('#cd-model-saas-transport')); assert.equal(intervals.size, 0);
  checks.push('typed_no_submission_proof_overrides_stale_can_dispatch_flag');

  const parallelId = 'fixture-parallel-one-rejected';
  seed(parallelId, [
    {leg_id: 'failed-saas', kind: 'MODEL', route: 'SAAS', status: 'SUBMISSION_UNCONFIRMED', submission_observation: rejection, admitted_at: '2026-10-18T17:00:00Z'},
    {leg_id: 'pending-local', kind: 'MODEL', route: 'LOCAL', status: 'LOCAL_INFERENCE_SUBMITTING'}
  ], 'Parallel original objective.', 'en');
  const beforeCommunication = posts().length;
  await win.LionControlDeck.open('communication'); await set('cd-communication-run-id', parallelId, 'change');
  assert(q('cd-communication-submission-rejection')); assert(!q('cd-communication-poll').disabled); assert(intervals.size > 0);
  const beforeParallelTick = calls.length; await tick(); assert(calls.slice(beforeParallelTick).every(call => call.args === undefined));
  stored.get(parallelId).run.legs[1].status = 'COMPLETED'; stored.get(parallelId).run.legs[1].answer = 'Independent local result.';
  await q('cd-communication-observe').click(); assert.equal(intervals.size, 0); assert(q('cd-communication-poll').disabled);
  assert.equal(all('[data-answer-state=RECEIVED]').length, 1); assert(q('cd-body').textContent.includes('Independent local result.'));
  await q('cd-communication-rejection-copy').click(); assert.equal(q('cd-communication-message').value, 'Parallel original objective.'); assert.equal(q('cd-communication-language').value, 'en');
  assert.equal(win.LionControlDeck.state.communication.requestId, parallelId); assert.equal(posts().length, beforeCommunication);
  assert.equal(stored.get(parallelId).run.legs[0].status, 'SUBMISSION_UNCONFIRMED');
  checks.push('parallel_polling_continues_for_pending_legs_then_stops_and_generic_copy_retains_archive_without_post');

  const mixedId = 'fixture-completed-saas-and-rejected';
  seed(mixedId, [
    {leg_id: 'rejected-saas', kind: 'MODEL', route: 'SAAS', status: 'REJECTED_BEFORE_SUBMISSION', can_dispatch: true, submission_observation: rejection},
    {leg_id: 'completed-saas', kind: 'MODEL', route: 'SAAS', status: 'COMPLETED', answer: 'Delivered independent SaaS answer.'},
    {leg_id: 'rejected-lpcl', kind: 'LPCL', route: 'SAAS', status: 'COMPLETED', answer: 'Stale rejected LPCL proposal.', submission_observation: rejection, can_dispatch: true}
  ]);
  const beforeMixed = posts().length;
  await win.LionControlDeck.open('communication'); await set('cd-communication-run-id', mixedId, 'change');
  const scopedBanner = q('cd-communication-submission-rejection');
  assert(scopedBanner.textContent.includes('Część gałęzi została odrzucona przed wysłaniem pytania do SaaS'));
  assert(scopedBanner.textContent.includes('Ta ocena dotyczy wyłącznie odrzuconych gałęzi wymienionych poniżej'));
  assert(!scopedBanner.textContent.includes('Nie wykonano transportu do SaaS i nie ma odpowiedzi modelu'));
  assert.equal(all('[data-answer-state=RECEIVED]').length, 1);
  assert.equal(all('.cd-model-answer').length, 1); assert.equal(all('.cd-model-answer')[0].textContent, 'Delivered independent SaaS answer.');
  assert(!document.querySelector('#cd-communication-transport-rejected-saas'));
  assert(!document.querySelector('#cd-communication-transport-rejected-lpcl'));
  assert(!document.querySelector('#cd-communication-lpcl-rejected-lpcl'));
  assert.equal(intervals.size, 0); await tick(); assert.equal(posts().length, beforeMixed); assert.equal(sendCalls(), 1);
  checks.push('mixed_completed_saas_answer_survives_scoped_rejection_notice_and_rejected_lpcl_has_no_transfer_or_resend');

  console.log(JSON.stringify({status: 'PASS', qualification: 'STRICT_DOM_SURROGATE_NOT_BROWSER', checks, api_calls: calls.length,
    execution_calls: sendCalls(), transport_calls: calls.filter(call => call.path === '/api/communication/transport').length}));
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
