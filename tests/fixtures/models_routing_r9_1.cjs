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
let uncertainNextExecute = false, deferredPlan = null, failObserve = false;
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
    if (uncertainNextExecute) { uncertainNextExecute = false; item.run.status = 'DISPATCH_UNCONFIRMED'; item.run.legs[0].status = 'DISPATCH_UNCONFIRMED'; delete item.run.legs[0].answer; throw Error('TRANSPORT_UNCERTAIN'); }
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
  load(); await win.LionControlDeck.open('models');
  assert.equal(q('cd-model-provider').value, 'local_model');
  const options = q('cd-model-provider').textContent;
  assert(options.includes('Model lokalny — jawne ID i budżet'));
  assert(options.includes('Model skonfigurowany w gatewayu (/api/chat; nie wybiera SaaS)'));
  assert(options.includes('ChatGPT SaaS przez broker'));
  assert.equal(calls.filter(item => item.path === '/api/runtime/models/invoke').length, 0);
  assert.equal(sendCalls(), 0);
  assert.equal(q('cd-model-destination').dataset.recipient, 'LOCAL');
  checks.push('models_distinguishes_recipient_from_gateway_channel_and_selection_never_sends');

  await set('cd-model-message', 'Local objective'); await q('cd-model-invoke').click();
  let invoke = calls.findLast(item => item.path === '/api/runtime/models/invoke');
  assert.equal(invoke.args.provider, 'local_model'); assert.equal(invoke.args._expected_runtime_binding_digest, runtimeBinding()); assert.equal(invoke.args.model, 'local-fixture'); assert.equal(invoke.args.history.length, 0);
  assert(q('cd-body').textContent.includes('Jestem GPT-4.'));
  assert(q('cd-model-receipt').textContent.includes('local-fixture'));
  assert(q('cd-model-receipt').textContent.includes('CHAT_COMPLETIONS_MODEL'));
  assert(q('cd-model-receipt').textContent.includes('UPSTREAM_REPORTED_NOT_INDEPENDENTLY_ATTESTED'));
  assert(!q('cd-model-receipt').textContent.includes('GPT-4'));
  checks.push('model_generated_self_description_is_separate_from_qualified_upstream_receipt');
  await q('cd-model-invoke').click(); invoke = calls.findLast(item => item.path === '/api/runtime/models/invoke');
  assert.equal(invoke.args.history.length, 2);
  await set('cd-model-provider', 'gateway', 'change');
  assert.equal(q('cd-model-destination').dataset.recipient, 'GATEWAY_CONFIGURED');
  assert(!q('cd-body').textContent.includes('Jestem GPT-4.'));
  await q('cd-model-invoke').click(); invoke = calls.findLast(item => item.path === '/api/runtime/models/invoke');
  assert.equal(invoke.args.provider, 'gateway'); assert.equal(invoke.args.history.length, 0); assert(!Object.hasOwn(invoke.args, 'model'));
  assert(q('cd-model-receipt').textContent.includes('NOT_REPORTED')); assert(q('cd-model-receipt').textContent.includes('NOT_OBSERVED'));
  await set('cd-model-provider', 'local_model', 'change');
  assert(q('cd-body').textContent.includes('Jestem GPT-4.')); assert(!q('cd-body').textContent.includes('Gateway returned'));
  await set('cd-model-id', 'local-second', 'change'); assert(!q('cd-body').textContent.includes('Jestem GPT-4.'));
  await q('cd-model-invoke').click(); invoke = calls.findLast(item => item.path === '/api/runtime/models/invoke');
  assert.equal(invoke.args.model, 'local-second'); assert.equal(invoke.args.history.length, 0);
  checks.push('local_gateway_and_each_local_model_keep_separate_answers_and_histories');

  const beforeExternalChange = calls.filter(item => item.path === '/api/runtime/models/invoke').length;
  localOrigin = 'http://127.0.0.1:9772';
  await q('cd-model-invoke').click();
  assert.equal(calls.filter(item => item.path === '/api/runtime/models/invoke').length, beforeExternalChange);
  assert(q('cd-status').textContent.includes('Źródło wybranego odbiorcy zmieniło się'));
  assert(!q('cd-body').textContent.includes('Jestem GPT-4.'));
  await q('cd-model-invoke').click(); invoke = calls.findLast(item => item.path === '/api/runtime/models/invoke');
  assert.equal(invoke.args.history.length, 0); assert(q('cd-model-receipt').textContent.includes('9772'));
  await set('cd-model-provider', 'gateway', 'change'); assert(!q('cd-body').textContent.includes('Gateway returned'));
  await q('cd-model-invoke').click(); assert(q('cd-body').textContent.includes('Gateway returned'));
  gatewayOrigin = 'http://127.0.0.1:9780'; await findButton('Odśwież runtime').click();
  assert(!q('cd-body').textContent.includes('Gateway returned'));
  await q('cd-model-invoke').click(); invoke = calls.findLast(item => item.path === '/api/runtime/models/invoke');
  assert.equal(invoke.args.history.length, 0); assert(q('cd-model-receipt').textContent.includes('9780'));
  checks.push('origin_changes_with_same_model_id_or_gateway_clear_answers_and_never_forward_prior_history');
  omitBinding = true; const beforeUnpinned = calls.filter(item => item.path === '/api/runtime/models/invoke').length; await q('cd-model-invoke').click();
  assert.equal(calls.filter(item => item.path === '/api/runtime/models/invoke').length, beforeUnpinned); assert(q('cd-status').textContent.includes('Uruchom backend R9.1')); omitBinding = false;
  checks.push('each_model_invoke_pins_fresh_runtime_binding_and_missing_pin_fails_closed');

  const beforeSaasSelection = calls.length, beforeModelSends = calls.filter(item => item.path === '/api/runtime/models/invoke').length;
  await set('cd-model-provider', 'saas', 'change');
  assert.equal(sendCalls(), 0); assert.equal(calls.filter(item => item.path === '/api/runtime/models/invoke').length, beforeModelSends);
  assert.equal(q('cd-model-destination').dataset.recipient, 'SAAS'); assert(!q('cd-body').textContent.includes('Jestem GPT-4.'));
  assert(!document.querySelector('#cd-model-invoke')); assert(q('cd-model-saas-execute').disabled);
  assert.equal(calls.slice(beforeSaasSelection).filter(item => item.args !== undefined).length, 0);
  await set('cd-model-message', '  SaaS objective\nPreserve exact operator bytes.  ');
  const exactMessage = q('cd-model-message').value;
  await q('cd-model-saas-plan').click();
  let plan = latestPlan(); const firstSaasId = plan.request_id;
  assert.equal(plan.message, exactMessage); assert.equal(plan.legs.length, 1); assert.equal(plan.legs[0].route, 'SAAS'); assert.equal(plan.legs[0].kind, 'MODEL');
  assert.deepEqual(plan.context, {}); assert(!Object.hasOwn(plan, 'history')); assert(!JSON.stringify(plan).includes('Jestem GPT-4.'));
  assert.equal(plan.source.artifact_id, 'urn:0n:studio:operator'); assert.equal(sendCalls(), 0);
  assert(!q('cd-model-saas-execute').disabled); assert(q('cd-body').textContent.includes(exactMessage));
  assert(q('cd-body').textContent.includes('a'.repeat(64)));
  checks.push('saas_exact_form_text_has_explicit_route_and_plan_preview_without_local_history_or_send');

  await set('cd-model-message', 'Changed objective'); assert(q('cd-model-saas-execute').disabled);
  await q('cd-model-saas-execute').click(); assert.equal(sendCalls(), 0);
  await q('cd-model-saas-plan').click(); assert.notEqual(latestPlan().request_id, firstSaasId);
  await set('cd-model-language', 'en', 'change'); assert(q('cd-model-saas-execute').disabled);
  await q('cd-model-saas-plan').click(); assert.equal(latestPlan().output_language, 'en');
  await set('cd-model-saas-context', '{"explicit":"operator context"}'); assert(q('cd-model-saas-execute').disabled);
  await q('cd-model-saas-plan').click(); assert.equal(latestPlan().context.explicit, 'operator context');
  await set('cd-model-provider', 'gateway', 'change');
  await set('cd-model-provider', 'saas', 'change'); assert(q('cd-model-saas-execute').disabled);
  await q('cd-model-saas-plan').click();
  q('cd-model-saas-selection').checked = true; await q('cd-model-saas-selection').fire('change'); assert(q('cd-model-saas-execute').disabled);
  await q('cd-model-saas-plan').click(); assert.equal(latestPlan().context.object_ref.artifact_id, 'artifact-a');
  const beforeStale = sendCalls(); current.project.revision++; await q('cd-model-saas-execute').click();
  assert.equal(sendCalls(), beforeStale); assert(q('cd-status').textContent.includes('nie odpowiada'));
  checks.push('recipient_message_language_context_and_selected_project_changes_invalidate_saas_plan');

  await q('cd-model-saas-plan').click(); plan = latestPlan();
  await q('cd-model-saas-execute').click();
  let value = stored.get(plan.request_id).run;
  assert.equal(sendCalls(), 1); assert.equal(value.legs[0].status, 'CANONICAL_QUEUED');
  assert(q('cd-model-saas-execute').disabled); assert(q('cd-body').textContent.includes('CANONICAL_QUEUED'));
  assert.equal(all('[data-answer-state=RECEIVED]').length, 0); assert(q('cd-model-saas-transport'));
  const beforeObserve = calls.length; await q('cd-model-saas-observe').click();
  assert(calls.slice(beforeObserve).every(item => item.args === undefined)); assert.equal(sendCalls(), 1);
  value.legs[0].status = 'WAITING_SESSION'; await q('cd-model-saas-observe').click();
  assert(q('cd-body').textContent.includes('WAITING_SESSION')); assert.equal(all('[data-answer-state=RECEIVED]').length, 0);
  await q('cd-model-saas-transport').click();
  assert.equal(sendCalls(), 1); assert.equal(calls.filter(item => item.path === '/api/communication/transport').length, 1);
  assert(q('cd-body').textContent.includes('TRANSPORT_ATTEMPTED')); assert(!document.querySelector('#cd-model-saas-transport'));
  assert.equal(all('[data-answer-state=RECEIVED]').length, 0);
  value.legs[0].can_dispatch = true; value.legs[0].status = 'DISPATCH_UNCONFIRMED'; await q('cd-model-saas-observe').click();
  assert(!document.querySelector('#cd-model-saas-transport'), 'Stale can_dispatch never authorizes uncertain transport');
  value.legs[0].status = 'COMPLETED'; value.legs[0].can_dispatch = false; value.legs[0].answer = 'Exact canonical SaaS response.'; value.status = 'COMPLETED';
  await q('cd-model-saas-observe').click(); assert(q('cd-body').textContent.includes('Exact canonical SaaS response.'));
  assert.equal(all('[data-answer-state=RECEIVED]').length, 1);
  checks.push('saas_queue_session_transport_and_completed_answer_have_separate_stages_and_exact_transport_only');

  await set('cd-model-provider', 'local_model', 'change'); assert(!q('cd-body').textContent.includes('Exact canonical SaaS response.'));
  await set('cd-model-provider', 'gateway', 'change'); assert(q('cd-body').textContent.includes('Gateway returned'));
  assert(!q('cd-body').textContent.includes('Exact canonical SaaS response.'));
  await set('cd-model-provider', 'saas', 'change');
  const remembered = win.LionControlDeck.state.modelSaas.requestId, beforeReload = calls.length;
  win.LionControlDeck.close(); q('control-deck').remove(); load(); await win.LionControlDeck.open('models');
  assert.equal(win.LionControlDeck.state.modelSaas.requestId, remembered);
  assert.equal(q('cd-model-provider').value, 'local_model'); assert(!q('cd-body').textContent.includes('Exact canonical SaaS response.'));
  await set('cd-model-provider', 'saas', 'change');
  assert(q('cd-body').textContent.includes('Exact canonical SaaS response.')); assert(q('cd-model-saas-execute').disabled);
  assert(calls.slice(beforeReload).every(item => item.args === undefined)); assert.equal(sendCalls(), 1);
  checks.push('reload_restores_same_saas_request_with_get_only_and_keeps_recipient_results_separate');

  await set('cd-model-message', 'Uncertain admission'); await q('cd-model-saas-plan').click();
  uncertainNextExecute = true; failObserve = true; await q('cd-model-saas-execute').click();
  assert(q('cd-model-saas-execute').disabled); const uncertainId = latestPlan().request_id, uncertainCount = sendCalls();
  await q('cd-model-saas-execute').click(); assert.equal(sendCalls(), uncertainCount);
  failObserve = false; await q('cd-model-saas-observe').click(); assert(q('cd-body').textContent.includes('DISPATCH_UNCONFIRMED')); assert(!document.querySelector('#cd-model-saas-transport'));
  win.LionControlDeck.close(); q('control-deck').remove(); load(); await win.LionControlDeck.open('models'); await set('cd-model-provider', 'saas', 'change');
  assert.equal(win.LionControlDeck.state.modelSaas.requestId, uncertainId); assert.equal(sendCalls(), uncertainCount);
  assert(q('cd-body').textContent.includes('DISPATCH_UNCONFIRMED'));
  checks.push('uncertain_execute_with_failed_observation_disables_resend_and_survives_reload');

  await set('cd-model-message', 'Draft transferred exactly.'); const beforeShortcut = calls.length;
  await q('cd-model-canonical-conversations').click();
  assert.equal(q('cd-conversation-route').value, 'SAAS'); assert.equal(q('cd-conversation-message').value, 'Draft transferred exactly.');
  assert.equal(sendCalls(), uncertainCount); assert(calls.slice(beforeShortcut).every(item => item.args === undefined));
  checks.push('canonical_shortcut_transfers_current_draft_and_selects_saas_without_post');

  console.log(JSON.stringify({status: 'PASS', qualification: 'STRICT_DOM_SURROGATE_NOT_BROWSER', checks, api_calls: calls.length,
    contract_inputs: {plans: calls.filter(item => item.path === '/api/communication/plan').map(item => item.args)}}));
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
