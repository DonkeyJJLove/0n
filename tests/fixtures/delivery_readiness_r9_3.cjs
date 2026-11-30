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
    leg.status = 'TRANSPORT_ATTEMPTED'; leg.can_dispatch = false; leg.transport = {...leg.dispatch_pins, status: 'BOUND_SENT', attempt_admitted: true, external_send_count: 1}; leg.response_relay = {request_id: leg.dispatch_pins.request_id, status: 'WAITING_TURN_COMPLETION'}; return structuredClone(item.run);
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
const deliveryPins = {request_id: 'saas-exactfixture', conversation_id: 'conversation-ready', request_message_id: 'message-ready', binding_epoch: 1, lane_id: 'lane-ready', context_digest: '1'.repeat(64), shared_context_digest: '2'.repeat(64), projection_digest: '3'.repeat(64)};
function seedDelivery(id, leg) {
  const plan = {request_id: id, source: {artifact_id: 'urn:0n:studio:operator'}, message: 'Existing accepted operator question.', output_language: 'pl', legs: [{leg_id: 'model-saas', kind: 'MODEL', route: 'SAAS'}], context: {}, aggregation: 'ALL'};
  stored.set(id, {request_id: id, plan_digest: 'b'.repeat(64), plan, run: {request_id: id, status: 'PENDING', plan_digest: 'b'.repeat(64), legs: [structuredClone(leg)], authority_effect: 'NONE'}});
}
async function reloadDelivery(id) {
  win.LionControlDeck.close(); q('control-deck').remove();
  memory.set('lion-studio-models-saas-request:http://127.0.0.1:18765', id);
  load(); await win.LionControlDeck.open('models'); await set('cd-model-provider', 'saas', 'change');
}
const posts = () => calls.filter(call => call.args !== undefined);
function noAttemptPreparation(state = 'WAITING_TURN_READY') {
  return {schema: 'lion.canonical-saas-pre-dispatch-refusal/v1', turn_lookup_revision: 'EXACT_REQUEST_TURN_RESOLUTION_V1', ...deliveryPins,
    stage: 'EXACT_TURN_PREPARATION', state, code: 'EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED', error: 'EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED',
    attempt_admitted: false, external_send_count: 0, reply_effect: 'NO_SEND_ATTEMPT_ADMITTED', retry_policy: 'EXPLICIT_RECHECK_SAME_REQUEST_ONLY'};
}
(async () => {
  // Match native Node.replaceChildren coercion. A production null guard must
  // pass even though this strict DOM correctly renders null as literal text.
  const nativeCoercion = new Element('section'); nativeCoercion.replaceChildren(null, undefined, 'x');
  assert.equal(nativeCoercion.textContent, 'nullundefinedx');
  checks.push('strict_dom_matches_native_replacechildren_null_and_undefined_text_coercion');
  load(); await win.LionControlDeck.open('models');
  assert(!q('cd-body').children.some(child => child.tagName === '#TEXT' && ['null', 'undefined'].includes(child.textContent)));
  await set('cd-model-provider', 'saas', 'change');
  assert(!q('cd-body').children.some(child => child.tagName === '#TEXT' && ['null', 'undefined'].includes(child.textContent)));
  await win.LionControlDeck.open('communication');
  assert(!q('cd-body').children.some(child => child.tagName === '#TEXT' && ['null', 'undefined'].includes(child.textContent)));
  assert.equal(calls.filter(call => call.args !== undefined).length, 0);
  checks.push('models_and_communication_omit_absent_rejection_banner_without_literal_null_or_dispatch');

  const id = 'existing-accepted-request';
  seedDelivery(id, {leg_id: 'model-saas', kind: 'MODEL', route: 'SAAS', status: 'WAITING_TURN_READY', can_dispatch: true,
    accepted: {state: 'SAAS_QUEUED'}, dispatch_pins: deliveryPins,
    transport: {...deliveryPins, status: 'WAITING_TURN_READY', attempt_admitted: false, external_send_count: 0}, turn_preparation: noAttemptPreparation()});
  const beforeRestore = posts().length; await reloadDelivery(id);
  assert.equal(posts().length, beforeRestore);
  assert(q('cd-body').textContent.includes('Brak gotowej tury tego żądania; pytanie nie zostało jeszcze wysłane do ChatGPT.'));
  assert(q('cd-body').textContent.includes('pytanie zapisane w LION; transport i odpowiedź są osobnymi etapami'));
  assert(q('cd-model-saas-turn-preparation').textContent.includes('EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED'));
  assert(q('cd-model-saas-turn-preparation').textContent.includes('Możesz kontynuować to samo zapisane żądanie'));
  assert.equal(all('[data-answer-state=RECEIVED]').length, 0); assert(q('cd-model-saas-transport'));
  const beforeRead = calls.length; await q('cd-model-saas-observe').click();
  assert(calls.slice(beforeRead).every(call => call.args === undefined)); assert.equal(win.LionControlDeck.state.modelSaas.requestId, id);
  checks.push('typed_exact_turn_preparation_explains_no_browser_attempt_without_reposting_accepted_question');

  // The repaired backend continuation reuses the durable request. There is no
  // create-plan or canonical re-submit from the UI when transport becomes ready.
  const beforeContinue = calls.length; await q('cd-model-saas-transport').click();
  const effects = calls.slice(beforeContinue).filter(call => call.args !== undefined);
  assert.equal(effects.length, 1); assert.equal(effects[0].path, '/api/communication/transport');
  assert.deepEqual(effects[0].args, {request_id: id, plan_digest: 'b'.repeat(64), leg_id: 'model-saas'});
  assert.equal(win.LionControlDeck.state.modelSaas.requestId, id); assert(!document.querySelector('#cd-model-saas-transport'));
  assert(!document.querySelector('#cd-model-saas-turn-preparation'), 'An older no-attempt proof must not override the newer admitted transport');
  assert(q('cd-model-saas-response-relay').textContent.includes('WAITING_TURN_COMPLETION'));
  assert.equal(all('[data-answer-state=RECEIVED]').length, 0);
  checks.push('explicit_continuation_uses_same_request_and_digest_after_adapter_repair_without_new_plan_or_execute');

  let run = stored.get(id).run, leg = run.legs[0];
  for (const state of ['WAITING_EXISTING_CLAIM', 'CLAIM_OUTCOME_UNKNOWN', 'RESPONSE_OUTCOME_UNKNOWN', 'RECONCILIATION_BLOCKED']) {
    leg.response_relay = {request_id: deliveryPins.request_id, status: state, error: 'EXACT_RESPONSE_READBACK_REQUIRED'};
    const beforeRelayRead = posts().length; await q('cd-model-saas-observe').click();
    const relay = q('cd-model-saas-response-relay'); assert(relay.textContent.includes(state));
    if (state !== 'WAITING_EXISTING_CLAIM') assert(relay.textContent.includes('Przekazanie wyniku do brokera wymaga uzgodnienia.'));
    assert(relay.textContent.includes('EXACT_RESPONSE_READBACK_REQUIRED')); assert.equal(posts().length, beforeRelayRead);
    assert.equal(all('[data-answer-state=RECEIVED]').length, 0); assert(!document.querySelector('#cd-model-saas-transport'));
  }
  leg.response_relay = {request_id: 'saas-anotherrequest', status: 'RECONCILIATION_BLOCKED', error: 'OTHER_REQUEST_ERROR'};
  await q('cd-model-saas-observe').click(); assert(!document.querySelector('#cd-model-saas-response-relay'));
  leg.response_relay = {request_id: deliveryPins.request_id, status: 'RECONCILIATION_BLOCKED', error: 'raw unstructured provider text'};
  await q('cd-model-saas-observe').click(); assert(!q('cd-model-saas-response-relay').querySelector('.cd-inline-error'));
  checks.push('relay_status_and_safe_error_are_visible_only_for_matching_exact_request_and_never_claim_answer');

  leg.response_relay = {request_id: deliveryPins.request_id, status: 'RESPONDED', response_digest: 'c'.repeat(64), receipt_digest: 'd'.repeat(64)};
  await q('cd-model-saas-observe').click(); assert(q('cd-model-saas-response-relay').textContent.includes('oczekiwanie na kanoniczne dostarczenie'));
  assert.equal(all('[data-answer-state=RECEIVED]').length, 0);
  leg.status = 'COMPLETED'; leg.answer = 'Canonical answer delivered for the original request.'; run.status = 'COMPLETED';
  leg.response_relay = {request_id: deliveryPins.request_id, status: 'RECONCILIATION_BLOCKED', error: 'STALE_PUMP_OBSERVATION'};
  await q('cd-model-saas-observe').click(); assert.equal(all('[data-answer-state=RECEIVED]').length, 1);
  assert.equal(all('.cd-model-answer')[0].textContent, leg.answer); assert(!document.querySelector('#cd-model-saas-response-relay'));
  assert(!document.querySelector('#cd-model-saas-turn-preparation'));
  checks.push('responded_receipt_is_not_canonical_answer_and_final_delivered_answer_dominates_stale_relay_state');

  leg.saas_thread = {schema: 'lion.studio-saas-thread-observation/v1', state: 'BOUND_AND_SENT', ...deliveryPins,
    bridge_id: 'bridge-exact', external_thread_ref: '00000000-0000-4000-8000-000000000001', dispatch_state: 'BOUND_SENT', source: 'CANONICAL_USER_DISPATCH_EVIDENCE'};
  const beforeThreadReads = posts().length; await q('cd-model-saas-observe').click();
  const thread = q('cd-model-saas-thread'); assert(thread.textContent.includes('Wątek ChatGPT: powiązany'));
  assert(thread.textContent.includes(leg.saas_thread.external_thread_ref)); assert(thread.textContent.includes('bridge-exact'));
  assert(thread.textContent.includes('UNBOUND dotyczy przypięcia misji; wątek SaaS ma osobne powiązanie.'));
  assert.equal(thread.querySelectorAll('a').length, 0); assert.equal(all('.cd-model-answer')[0].textContent, leg.answer);
  const exactThread = structuredClone(leg.saas_thread);
  for (const key of ['request_id', 'conversation_id', 'request_message_id', 'binding_epoch', 'lane_id', 'context_digest', 'shared_context_digest', 'projection_digest']) {
    leg.saas_thread = {...exactThread, [key]: key === 'binding_epoch' ? 2 : 'foreign-value'};
    await q('cd-model-saas-observe').click(); assert(!document.querySelector('#cd-model-saas-thread'), 'Foreign ' + key + ' must not claim this request thread');
    assert.equal(all('.cd-model-answer')[0].textContent, leg.answer);
  }
  leg.saas_thread = {...exactThread, source: 'ACTIVE_BROWSER_TAB'}; await q('cd-model-saas-observe').click(); assert(!document.querySelector('#cd-model-saas-thread'));
  leg.saas_thread = exactThread; await q('cd-model-saas-observe').click(); assert(q('cd-model-saas-thread')); assert.equal(posts().length, beforeThreadReads);
  checks.push('exact_saas_thread_binding_is_read_only_and_distinct_from_mission_unbound_foreign_pins_never_claim_thread');

  const blockedId = 'preparation-blocked-request';
  seedDelivery(blockedId, {leg_id: 'model-saas', kind: 'MODEL', route: 'SAAS', status: 'PRE_DISPATCH_BLOCKED', can_dispatch: false,
    dispatch_pins: deliveryPins, transport: {...deliveryPins, status: 'PRE_DISPATCH_BLOCKED', attempt_admitted: false, external_send_count: 0}, turn_preparation: noAttemptPreparation('PRE_DISPATCH_BLOCKED')});
  await reloadDelivery(blockedId); assert(q('cd-model-saas-turn-preparation').textContent.includes('Przygotowanie tej tury wymaga naprawy'));
  assert(q('cd-model-saas-poll').disabled); assert(!document.querySelector('#cd-model-saas-transport'));
  const proof = stored.get(blockedId).run.legs[0].turn_preparation; proof.context_digest = 'f'.repeat(64);
  await q('cd-model-saas-observe').click(); assert(!document.querySelector('#cd-model-saas-turn-preparation'));
  stored.get(blockedId).run.legs[0].error = {code: 'EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED'};
  delete stored.get(blockedId).run.legs[0].turn_preparation; await q('cd-model-saas-observe').click(); assert(!document.querySelector('#cd-model-saas-turn-preparation'));
  checks.push('terminal_preparation_block_has_no_resend_and_mismatched_or_untyped_proof_is_not_promoted');

  if (process.env.LION_DELIVERY_FIXTURE_PATH) {
    const source = JSON.parse(fs.readFileSync(process.env.LION_DELIVERY_FIXTURE_PATH, 'utf8'));
    const beforeSourceRead = posts().length;
    for (const row of source.runs) {
      stored.set(row.run.request_id, {request_id: row.run.request_id, plan_digest: row.run.plan_digest,
        plan: {message: row.run.request_summary.message, output_language: row.run.request_summary.output_language}, run: row.run});
      await reloadDelivery(row.run.request_id);
      if (row.expected === 'PREPARATION') assert(q('cd-model-saas-turn-preparation'));
      if (row.expected === 'RELAY') assert(q('cd-model-saas-response-relay').textContent.includes('Przekazanie wyniku do brokera wymaga uzgodnienia.'));
      if (row.expected === 'COMPLETED') {
        assert.equal(all('.cd-model-answer')[0].textContent, row.run.legs[0].answer);
        assert(!document.querySelector('#cd-model-saas-response-relay')); assert(!document.querySelector('#cd-model-saas-turn-preparation'));
      }
    }
    assert.equal(posts().length, beforeSourceRead);
    checks.push('actual_communication_hub_preparation_relay_and_final_records_render_under_the_same_read_only_ui_contract');
  }
  assert.equal(calls.filter(call => call.path === '/api/communication/execute').length, 0);
  assert.equal(calls.filter(call => call.path === '/api/communication/plan').length, 0);
  console.log(JSON.stringify({status: 'PASS', qualification: 'STRICT_DOM_SURROGATE_NOT_BROWSER', checks, api_calls: calls.length,
    continuation_calls: calls.filter(call => call.path === '/api/communication/transport').map(call => call.args)}));
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
