/* Production modules with a strict DOM surrogate. This is not browser QA. */
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
let document;
const checks = [];
function matches(node, selector) {
  if (selector.includes(',')) return selector.split(',').some(part => matches(node, part.trim()));
  const compound = selector.match(/^([a-z][a-z0-9-]*)(\[[^\]]+\])$/i);
  if (compound) return node.tagName.toLowerCase() === compound[1].toLowerCase() && matches(node, compound[2]);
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
    Object.assign(this, {tagName: tag.toUpperCase(), children: [], listeners: {}, attrs: {}, dataset: {}, style: {setProperty(key, value) { this[key] = String(value); }},
      open: false, parentElement: null, value: '', checked: false, inert: false, _text: ''});
    this.classList = {contains: name => this.className.split(/\s+/).includes(name), add: (...items) => { this.className = [...new Set([...this.className.split(/\s+/), ...items])].filter(Boolean).join(' '); },
      remove: (...items) => { this.className = this.className.split(/\s+/).filter(v => !items.includes(v)).join(' '); },
      toggle: (name, value) => { const use = value === undefined ? !this.className.split(/\s+/).includes(name) : value; this.classList[use ? 'add' : 'remove'](name); return use; }};
  }
  get parentNode() { return this.parentElement; }
  get isConnected() { return this === document?.body || Boolean(this.parentElement?.isConnected); }
  get offsetWidth() { return this.getBoundingClientRect().width; }
  get offsetHeight() { return this.getBoundingClientRect().height; }
  getClientRects() { for (let n=this;n;n=n.parentElement) { if (n.hidden) return []; if(n.parentElement?.tagName === 'DETAILS' && !n.parentElement.open && n.tagName !== 'SUMMARY')return []; } return [this.getBoundingClientRect()]; }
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
  append(...items) { for (const item of items) { const node = item instanceof Element ? item : new Text(String(item)); if(node.parentElement)node.parentElement.children=node.parentElement.children.filter(value=>value!==node); node.parentElement = this; this.children.push(node); } }
  prepend(...items) { const old = this.children; this.children = []; this.append(...items, ...old); }
  insertBefore(child, reference) { const index = this.children.indexOf(reference); if (index < 0) throw Error('NotFoundError'); child.parentElement = this; this.children.splice(index, 0, child); return child; }
  replaceChildren(...items) { this._text = ''; for (const child of this.children)child.parentElement=null; this.children = []; this.append(...items); }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
    if (key === 'value') this.value = String(value);
    if (key === 'checked') this.checked = true;
    if (key === 'open') this.open = true;
    if (key.startsWith('data-')) this.dataset[key.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = String(value);
  }
  getAttribute(key) { return this.attrs[key] ?? null; }
  removeAttribute(key) { delete this.attrs[key]; if(key==='open')this.open=false; }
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
  createElement: tag => new Element(tag), createElementNS: (_namespace, tag) => new Element(tag), createTextNode: text => new Text(text),
  querySelector: selector => body.querySelector(selector), querySelectorAll: selector => body.querySelectorAll(selector),
  getElementById: id => body.querySelector('#' + id), addEventListener(name, fn) { (this.listeners[name] ??= []).push(fn); },
  async fire(name, event) { for (const fn of this.listeners[name] || []) await fn(event); await settle(); }};
function node(tag, id, parent = body) { const result = new Element(tag); result.id = id; parent.append(result); return result; }
const bar = node('nav', 'command-bar'); bar.className = 'commandbar'; const commands = node('div', 'commands', bar); commands.className = 'commands';
const status = node('span', 'status-message'), tree = node('div', 'tree'), workspace = node('main', 'workspace'); workspace.className = 'workspace';
const canvasWrap = node('div', 'canvas-wrap', workspace), canvas = node('canvas', 'scene', canvasWrap);
node('button', 'structural-layout-button');
const makeProject = () => ({project_id: 'p', revision: 7, name: 'Fixture', metadata: {}, artifacts: [
  {id: 'a', name: 'Artifact A', parent_id: null, position: [-8, 0, 0], size: 1, metadata: {}, tiles: []},
  {id: 'b', name: 'Artifact B', parent_id: null, position: [8, 0, 0], size: 1, metadata: {}, tiles: []},
  {id: 'fragment', name: 'Body fragment', parent_id: 'a', position: [0, 0, 0], size: 1, metadata: {source_workspace: {fragment: true, deletable: false}}, tiles: []},
  {id: 'context', name: 'Ancestor context', parent_id: 'a', metadata: {navigation_context: true}, tiles: []}],
  relations: [{id: 'r', name: 'A uses B', source: {artifact_id: 'a'}, target: {artifact_id: 'b'}, metadata: {}},
    {id: 'incoming-a', name: 'Input contract for A', source: {artifact_id: 'b'}, target: {artifact_id: 'a'}, metadata: {}}]});
let current = {project: makeProject(), selection: {type: 'artifact', id: 'b'}, busy: false};
let projects = [{id: 'p', name: 'Fixture', revision: 7, archived: false}, {id: 'q', name: 'Other', revision: 2, archived: false}, {id: 'h', name: 'Historical', revision: 4, archived: true}], defaultProject = 'p';
let deferPlan = null, planStarted = false;
let documentationLinks = [], failDocumentationLink = false;
let gatewayReady = false, emptyModelReply = false, failCanonicalSubmission = false, forcedEventEpoch = null;
const canonical = {records: [{conversation_id: 'conversation-b', title: 'Conversation B', state: 'ACTIVE', current_binding: {binding_epoch: 1}}], messages: {}, events: {}, journal: {}, cursors: new Map()};
const calls = [], effects = [], sourceCalls = [], objectPlans = [], objectEditors = [], opens = [], sourceReviews = [];
const registryDigest = 'a'.repeat(64);
const actionResult = {registry_digest: registryDigest, items: [
  {command_id: 'local:model.validate', label: 'Validate selected object', callable: true, argument_defaults: {strict: true}},
  {command_id: 'port:a:transform', label: 'Bound numeric port', kind: 'port', callable: true, argument_defaults: {}, incoming_relation_ids: ['incoming-a'], connection: 'CONNECTED', effects: 'ANALYSIS', reason: 'BOUND'},
  {command_id: 'remote:mission.execute', label: 'Remote unavailable', callable: false, reason: 'PROVIDER_UNAVAILABLE'}]};
async function client(path, args) {
  calls.push({path, args: args === undefined ? undefined : structuredClone(args)});
  if (path.startsWith('/api/documentation/')) {
    const url = new URL(path, 'http://127.0.0.1'), op = url.pathname.split('/').at(-1);
    if (op === 'status') return {index: {status: 'READ', path: 'docs/model/architecture.index.json', automatic_import: false}, links: documentationLinks.length, runtime_effect: 'NONE'};
    if (op === 'list') {
      const query = url.searchParams.get('query') || '', items = documentationLinks.filter(row => JSON.stringify(row).includes(query));
      return {items: structuredClone(items), total: items.length, offset: 0, limit: 30};
    }
    if (op === 'link') {
      if (failDocumentationLink) throw Error('DOCUMENTATION_CONFLICT');
      const old = documentationLinks.find(row => row.id === args.id);
      assert.equal(args.expected_revision, old?.revision || 0);
      const link = {...structuredClone(args), id: args.id || 'doc-link:a', revision: args.expected_revision + 1,
        source_sha256: '1'.repeat(64), doc_sha256: '2'.repeat(64), contract_refs: []};
      documentationLinks = [link]; return {status: 'LINKED', link};
    }
    if (op === 'audit') return {items: [{id: documentationLinks[0].id, status: 'CURRENT', reasons: []}]};
    if (op === 'history') return {items: [{id: documentationLinks[0].id, revision: 1}, {...documentationLinks[0]}], total: 2};
    if (op === 'materialize-plan') return {status: 'PREVIEW', qualification: 'PROPOSAL_NOT_EXECUTED', source_plan_args: {
      kind: 'replace_text', path: 'src/a.py', expected_sha256: '1'.repeat(64), content: 'def affine(x: float) -> float:\n    return x * 2 + 1\n', dependencies: [{path: args.doc_path, sha256: '2'.repeat(64)}]}};
    if (op === 'reconcile-plan') { assert.equal(args.expected_revision, documentationLinks[0].revision); return {status: 'PREVIEW', source_plan_args: {
      kind: 'replace_text', path: documentationLinks[0].doc_path, expected_sha256: '2'.repeat(64), content: '{"observed_signature":{}}\n', dependencies: [{path: 'src/a.py', sha256: '1'.repeat(64)}]}}; }
    throw Error('Unexpected documentation op ' + op);
  }
  if (path === '/api/core/object/actions') return structuredClone(actionResult);
  if (path === '/api/core/object/plan') {
    planStarted = true; if (deferPlan) await deferPlan.promise;
    return {source: 'RUN fixture\nPHASE inspect', registry_digest: registryDigest, compilation: {status: 'COMPILED'},
      request_digest: 'b'.repeat(64), execution_request: {provider: 'fixture', request: args}};
  }
  if (path === '/api/lpcl/programs') return {items: []};
  if (path === '/api/runtime/status' || path === '/api/runtime/status?refresh=1') return {status: 'PARTIAL', configured: true,
    configuration: {gateway_url: 'http://127.0.0.1:8780', binding_digest: '1'.repeat(64)},
    capabilities: {model_invoke: gatewayReady, local_model_invoke: true},
    services: {gateway: {connected: gatewayReady, url: 'http://127.0.0.1:8780', status: gatewayReady ? 'CONNECTED' : 'UNAVAILABLE'}, local_model: {connected: true, status: 'CONNECTED'}}};
  if (path === '/api/runtime/snapshot') return {missions: [], workers: [], panels: [], errors: {}, models: [{id: 'local-fixture', name: 'Local fixture'}], status: 'PARTIAL'};
  if (path === '/api/runtime/models/invoke') return emptyModelReply ? {status: 'NO_FINAL_TEXT', answer: '', finish_reason: 'length', diagnostic: 'Brak końcowego tekstu'} : {status: 'COMPLETED', answer: 'Tak.', finish_reason: 'stop', model: args.model};
  if (path === '/api/runtime/saas/turns') return {items: [], total: 0};
  if (path.startsWith('/api/runtime/conversations')) {
    const url = new URL(path, 'http://127.0.0.1'), operation = url.pathname.split('/')[4] || '';
    const id = args?.conversation_id || url.searchParams.get('conversation_id');
    if (!operation) return {conversations: structuredClone(canonical.records)};
    if (operation === 'create') {
      const record = {conversation_id: 'conversation-a', title: args.title, state: 'ACTIVE', current_binding: {binding_epoch: 1}};
      if (!canonical.records.find(row => row.conversation_id === record.conversation_id)) canonical.records.push(record);
      return {...record};
    }
    if (operation === 'get') return {...canonical.records.find(row => row.conversation_id === id)};
    if (operation === 'messages') return {conversation_id: id, messages: structuredClone(canonical.messages[id] || [])};
    if (operation === 'pending') return {items: structuredClone(canonical.journal[id] || []), qualification: 'LOCAL_SUBMISSION_JOURNAL_CHECK_CANONICAL_EVENTS_AND_TRANSCRIPT_FOR_DELIVERY'};
    if (operation === 'events') {
      const consumer = url.searchParams.get('consumer_id'), key = id + '/' + consumer;
      const after = url.searchParams.has('after') ? Number(url.searchParams.get('after')) : canonical.cursors.get(key) || 0;
      const events = (canonical.events[id] || []).filter(event => event.sequence > after);
      return {conversation_id: id, binding_epoch: forcedEventEpoch || canonical.records.find(row => row.conversation_id === id).current_binding.binding_epoch,
        events: structuredClone(events), next_cursor: events.at(-1)?.sequence ?? after};
    }
    if (operation === 'cursor') { canonical.cursors.set(id + '/' + args.consumer_id, args.last_sequence); return {conversation_id: id, last_sequence: args.last_sequence}; }
    if (operation === 'chat') {
      const records = canonical.journal[id] ||= [], old = records.find(row => row.client_request_id === args.client_request_id);
      if (old && old.status === 'SUBMISSION_UNCONFIRMED') throw Error('SUBMISSION_UNCONFIRMED_NO_AUTOMATIC_REPOST');
      const route = args.route, correlation = route === 'SAAS' ? 'CORRELATION-A-ONLY' : 'correlation-dual';
      const record = {client_request_id: args.client_request_id, conversation_id: id, route, correlation_id: correlation,
        request: {client_request_id: args.client_request_id, message: args.message, output_language: args.output_language, route},
        status: failCanonicalSubmission ? 'SUBMISSION_UNCONFIRMED' : route === 'DUAL' ? 'DUAL_WAITING' : 'SAAS_QUEUED',
        delivery_qualification: 'INITIAL_CANONICAL_STATE_CHECK_EVENTS_AND_TRANSCRIPT'};
      records.push(record);
      if (failCanonicalSubmission) throw Error('SUBMISSION_UNCONFIRMED_NO_AUTOMATIC_REPOST');
      (canonical.messages[id] ||= []).push({message_id: 'user-' + records.length, conversation_id: id, role: 'USER', content: args.message, correlation_id: correlation});
      (canonical.events[id] ||= []).push({sequence: (canonical.events[id]?.at(-1)?.sequence || 0) + 1, conversation_id: id, state: route === 'DUAL' ? 'DUAL_WAITING' : 'ACCEPTED', lane_id: route, correlation_id: correlation});
      return {conversation_id: id, route, state: record.status, status: record.status, correlation_id: correlation, client_request_id: args.client_request_id, pending: true};
    }
    throw Error('Unexpected canonical operation ' + operation);
  }
  if (path === '/api/projects?include_archived=true') return {projects: structuredClone(projects), default_project_id: defaultProject};
  if (path === '/api/registry/default-project') { defaultProject = args.project_id; return {status: 'SAVED'}; }
  if (path === '/api/projects/archive' || path === '/api/projects/restore-archive') {
    const project = projects.find(row => row.id === args.project_id); assert.equal(args.expected_revision, project.revision);
    if (path.endsWith('/archive') && project.id === defaultProject) throw Error('DEFAULT_PROJECT_CANNOT_BE_ARCHIVED: wybierz inny projekt startowy');
    project.archived = path.endsWith('/archive'); project.revision++;
    return {projects: structuredClone(projects)};
  }
  throw Error('Unexpected API request ' + path);
}
const win = {document, listeners: {}, devicePixelRatio: 1, confirm: () => true,
  addEventListener(name, fn) { (this.listeners[name] ??= []).push(fn); }, removeEventListener() {},
  dispatchEvent(event) { for (const fn of this.listeners[event.type] || []) fn(event); return true; },
  LionStudio: {apiWorkbench: client, get state() { return structuredClone(current); },
    executeAction: async (operation, args) => { effects.push({operation, args: structuredClone(args)}); },
    focusArtifact: id => { current.selection = {type: 'artifact', id}; return true; },
    setGeometryPinned: (id, value) => effects.push({operation: 'pin', id, value}),
    scene: {setViewMode: (mode, id) => effects.push({operation: 'view', mode, id})},
    selectRelation: id => { current.selection = {type: 'relation', id}; effects.push({operation: 'select-relation', id}); },
    openSavedProject: async id => { opens.push(id); current.project = {...makeProject(), project_id: id, revision: projects.find(p => p.id === id).revision}; return true; },
    refreshProjectList: async () => effects.push({operation: 'refresh-projects'})},
  LionSourceExplorer: {open: async path => sourceCalls.push({operation: 'open-path', path}),
    openForArtifact: async artifact => sourceCalls.push({operation: 'open', artifact}),
    sourcePathFor: async artifact => 'src/' + artifact.id + '.py',
    planDeleteSource: async artifact => sourceCalls.push({operation: 'plan-delete', artifact}),
    reviewPlanArgs: async (args, origin) => { sourceReviews.push({args: structuredClone(args), origin: structuredClone(origin)}); return true; }},
  LionDocumentation: {open: value => sourceCalls.push({operation: 'documentation', value})},
  LionControlDeck: {openObjectPlan: plan => objectPlans.push(plan), openObjectActions: args => objectEditors.push(structuredClone(args)), open: tab => effects.push({operation: 'control-tab', tab})}};
win.innerWidth=1280;win.innerHeight=800;win.requestAnimationFrame=fn=>{fn();return 1;};win.cancelAnimationFrame=()=>{};
const context = vm.createContext({document, window: win, Node: Element, structuredClone, URL, URLSearchParams,
  Blob, Event, TextEncoder, localStorage: (() => { const values = new Map(); return {getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, String(value))}; })(),
  setTimeout, clearTimeout, setInterval: (...args) => { const timer = setInterval(...args); timer.unref(); return timer; }, clearInterval, console, requestAnimationFrame:win.requestAnimationFrame,cancelAnimationFrame:win.cancelAnimationFrame,innerWidth: 1280, innerHeight: 800});
function load(path) { vm.runInContext("'use strict';\n(() => {\n" + fs.readFileSync(path, 'utf8') + '\n})();', context, {filename: path}); }
load('src/lion_studio/web/modeling-actions.js');
const q = id => { const value = document.querySelector('#' + id); assert(value, 'Missing #' + id); return value; };
const menu = () => document.querySelector('.ma-context');
const findButton = (host, label) => { const value = host.querySelectorAll('button').find(item => item.textContent === label); assert(value, 'Missing button ' + label); return value; };
async function settle() { for (let index = 0; index < 50; index++) await Promise.resolve(); }
async function open(selection) { win.LionModelingActions.openContext(selection, 100, 110); await settle(); return menu(); }
function projectRow(name) { const dialog = q('ma-projects'); const result = dialog.querySelectorAll('.ma-project-row').find(row => row.textContent.includes(name)); assert(result); return result; }
async function rendererContextHit() {
  const source = fs.readFileSync('src/lion_studio/web/renderer.js', 'utf8');
  const {CanvasScene} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
  global.window = win; global.requestAnimationFrame = () => 1; global.cancelAnimationFrame = () => {};
  global.CustomEvent = class { constructor(type, options = {}) { this.type = type; Object.assign(this, options); } };
  const ctx = new Proxy({measureText: text => ({width: String(text).length * 6})}, {get: (object, key) => object[key] || (() => {})});
  canvas.getContext = () => ctx; canvas.setPointerCapture = () => {}; canvas.releasePointerCapture = () => {};
  const scene = new CanvasScene(canvas, {onContextMenu(selection, event) {
    current.selection = selection;
    win.dispatchEvent(new CustomEvent('lion:contextmenu', {detail: {selection, clientX: event.clientX, clientY: event.clientY}}));
  }});
  scene.setData(current.project); scene.fit(); scene.draw();
  const hit = scene.labelHits.find(row => row.selection.id === 'a'); assert(hit, 'Renderer produced no A hit region');
  const picked = scene.pick(hit.x + hit.w / 2, hit.y + hit.h / 2); assert.equal(picked.id, 'a');
  assert.equal(current.selection.id, 'b', 'Test starts with a different selected artifact');
  await canvas.fire('contextmenu', {clientX: hit.x + hit.w / 2, clientY: hit.y + hit.h / 2, button: 2});
  assert.equal(current.selection.id, 'a'); assert(menu().textContent.includes('Artifact A'));
  scene.dispose(); checks.push('production_renderer_actual_label_hit_routes_selected_object');
}
(async () => {
  const probe = new Element('input'); assert.equal(probe.list, null);
  assert.throws(() => { 'use strict'; probe.list = 'invalid'; }, TypeError);
  probe.append(null); assert.equal(probe.textContent, 'null'); // Native append conversion.
  await rendererContextHit();
  let host = await open({type: 'artifact', id: 'a'});
  assert(findButton(host, 'Wejdź do wnętrza / analizuj plik'));
  await findButton(host, 'Usuń artefakt ze szkicu modelu…').click();
  assert.deepEqual(effects.at(-1), {operation: 'delete-artifact', args: {id: 'a'}}); assert.equal(sourceCalls.length, 0);
  host = await open({type: 'artifact', id: 'a'}); const effectCount = effects.length;
  await findButton(host, 'Zaplanuj usunięcie źródła / definicji…').click();
  assert.equal(effects.length, effectCount); assert.equal(sourceCalls.at(-1).operation, 'plan-delete');
  assert(!calls.some(call => call.path === '/api/source/execute')); checks.push('source_delete_plan_is_separate_from_sketch_delete');
  host = await open({type: 'artifact', id: 'fragment'}); const deletion = findButton(host, 'Zaplanuj usunięcie źródła / definicji…');
  assert(deletion.disabled); assert(deletion.title.includes('Fragment')); const sourceCount = sourceCalls.length; await deletion.click(); assert.equal(sourceCalls.length, sourceCount);
  host = await open({type: 'artifact', id: 'context'}); assert(findButton(host, 'Usuń artefakt ze szkicu modelu…').disabled); assert(findButton(host, 'Zaplanuj usunięcie źródła / definicji…').disabled);
  checks.push('fragment_and_navigation_context_cannot_delete_material_source');
  host = await open({type: 'relation', id: 'r'}); assert(!host.textContent.includes('Usuń artefakt ze szkicu'));
  await findButton(host, 'Izoluj relację i oba końce').click(); assert.deepEqual(effects.at(-2), {operation: 'view', mode: 'relation', id: 'r'}); assert.equal(current.selection.id, 'r');
  host = await open({type: 'relation', id: 'r'}); await findButton(host, 'Usuń relację ze szkicu').click(); assert.equal(effects.at(-1).operation, 'delete-relation');
  assert(calls.some(call => call.path.endsWith('/actions') && call.args.relation_id === 'r' && !('artifact_id' in call.args)));
  const callsBefore = calls.length; host = await open(null); assert(!host.textContent.includes('LPCL i operacje na obiekcie')); assert.equal(calls.length, callsBefore); checks.push('artifact_relation_and_background_have_distinct_scopes');
  host = await open({type: 'artifact', id: 'a'}); assert(findButton(host, 'Remote unavailable').disabled);
  const snapshot = structuredClone(current.project); await findButton(host, 'Validate selected object').click();
  const request = calls.findLast(call => call.path === '/api/core/object/plan'); assert.deepEqual(request.args.project, snapshot); assert.equal(request.args.artifact_id, 'a'); assert.equal(request.args.registry_digest, registryDigest); assert.equal(request.args.command_id, 'local:model.validate'); assert.deepEqual(request.args.arguments, {strict: true});
  assert.equal(objectPlans.length, 1); assert(!calls.some(call => call.path === '/api/core/dispatch')); checks.push('local_lpcl_actions_request_pinned_project_registry_and_open_review_only');
  host = await open({type: 'artifact', id: 'a'}); const portSnapshot = structuredClone(current.project), plansBeforePort = calls.filter(call => call.path === '/api/core/object/plan').length;
  await findButton(host, 'Bound numeric port').click();
  assert.equal(calls.filter(call => call.path === '/api/core/object/plan').length, plansBeforePort, 'Bound port must open argument editor, not auto-plan empty arguments');
  assert.equal(objectEditors.length, 1); assert.deepEqual(objectEditors[0], {project: portSnapshot, artifact_id: 'a', command_id: 'port:a:transform', registry_digest: registryDigest});
  checks.push('bound_port_context_opens_argument_editor_with_exact_snapshot_and_no_empty_plan');
  host = await open({type: 'artifact', id: 'a'}); current.project.revision++; const plansBefore = objectPlans.length, requestsBefore = calls.filter(call => call.path.endsWith('/plan')).length;
  await findButton(host, 'Validate selected object').click(); assert(status.textContent.includes('zmienił')); assert.equal(objectPlans.length, plansBefore); assert.equal(calls.filter(call => call.path.endsWith('/plan')).length, requestsBefore);
  host = await open({type: 'artifact', id: 'a'}); let resolvePlan; deferPlan = {promise: new Promise(resolve => { resolvePlan = resolve; })}; planStarted = false;
  const pending = findButton(host, 'Validate selected object').click(); await settle(); assert(planStarted); current.project.name = 'Changed during plan'; resolvePlan(); await pending; deferPlan = null;
  assert.equal(objectPlans.length, plansBefore, 'Changed project must not open an asynchronously stale plan'); checks.push('stale_project_before_and_during_plan_is_rejected');
  const row = node('div', 'tree-row-a', tree); row.className = 'tree-row'; const twist = node('button', 'tree-twist-a', row); twist.setAttribute('data-id', 'a');
  await tree.fire('contextmenu', {target: twist, clientX: 50, clientY: 60}); assert.equal(current.selection.id, 'a'); assert(menu().textContent.includes('Artifact A')); checks.push('tree_context_uses_actual_row_not_previous_selection');
  win.LionModelingActions.closeMenu(); await win.LionModelingActions.openProjects(); assert(q('ma-projects').open);
  assert(findButton(projectRow('Fixture'), 'Ustaw startowy').disabled);
  await findButton(projectRow('Fixture'), 'Archiwizuj model…').click(); assert(q('ma-projects').textContent.includes('DEFAULT_PROJECT_CANNOT_BE_ARCHIVED')); assert(!projects[0].archived);
  await findButton(projectRow('Other'), 'Ustaw startowy').click(); assert.equal(defaultProject, 'q');
  current.dirty = true; const beforeDirtyArchive = calls.filter(call => call.path === '/api/projects/archive').length;
  await findButton(projectRow('Fixture'), 'Archiwizuj model…').click();
  assert.equal(calls.filter(call => call.path === '/api/projects/archive').length, beforeDirtyArchive, 'Current dirty project must not be archived');
  assert.equal(current.dirty, true); assert(!projects[0].archived); current.dirty = false;
  await findButton(projectRow('Fixture'), 'Archiwizuj model…').click(); assert(projects[0].archived); assert.equal(projects[0].revision, 8); assert.equal(opens.at(-1), 'q');
  await findButton(projectRow('Historical'), 'Przywróć model').click(); assert(!projects[2].archived); assert.equal(projects[2].revision, 5); checks.push('projects_archive_default_guard_switch_and_restore_preserve_history_contract');
  const pinnedBeforeSourceChange = JSON.stringify(current.project);
  win.dispatchEvent({type: 'lion:sourcechanged', detail: {path: 'src/a.py', receipt_id: 'receipt-1', status: 'APPLIED'}}); await settle();
  assert(q('ma-source-change').textContent.includes('src/a.py')); assert(q('ma-source-change').textContent.includes('wcześniejsze przypięcie'));
  assert.equal(JSON.stringify(current.project), pinnedBeforeSourceChange, 'Source notification must not silently rebase model');
  await findButton(q('ma-source-change'), 'Otwórz aktualne źródło').click(); assert.equal(sourceCalls.at(-1).path, 'src/a.py');
  win.dispatchEvent({type: 'lion:sourcechanged', detail: {path: 'docs/model/a.json', receipt_id: 'receipt-2', status: 'RESTORED'}}); await settle();
  assert.equal(document.querySelectorAll('#ma-source-change').length, 1); assert(q('ma-source-change').textContent.includes('docs/model/a.json'));
  await findButton(q('ma-source-change'), 'Zamknij komunikat').click(); assert.equal(document.querySelector('#ma-source-change'), null); checks.push('source_change_banner_preserves_model_pin_and_opens_actual_file');
  q('ma-projects').close(); await settle();
  load('src/lion_studio/web/documentation-model.js');
  await q('documentation-model-button').click(); assert(q('documentation-model').open);
  assert(q('dm-detail').textContent.includes('architecture.index.json')); assert(q('dm-detail').textContent.includes('automatic_import'));
  q('dm-source_path').value = 'src/a.py'; await q('dm-source_path').fire('input');
  q('dm-symbol').value = 'affine'; await q('dm-symbol').fire('input');
  q('dm-artifact_id').value = 'a'; await q('dm-artifact_id').fire('input');
  await q('dm-save').click(); assert.equal(documentationLinks.length, 1); assert.equal(documentationLinks[0].revision, 1); assert(q('dm-detail').textContent.includes('CURRENT'));
  q('dm-query').value = 'src/a.py'; await q('dm-query').fire('input'); await q('dm-body').querySelector('form').fire('submit');
  assert(calls.some(call => call.path.includes('/api/documentation/list?query=src%2Fa.py'))); checks.push('documentation_real_module_entrypoint_search_link_and_audit');
  failDocumentationLink = true; q('dm-source_path').value = 'src/changed.py'; await q('dm-source_path').fire('input'); await q('dm-save').click();
  assert.equal(q('dm-source_path').value, 'src/changed.py'); assert(q('dm-status').textContent.includes('DOCUMENTATION_CONFLICT')); assert.equal(documentationLinks[0].revision, 1);
  failDocumentationLink = false; q('dm-source_path').value = 'src/a.py'; await q('dm-source_path').fire('input'); await q('dm-save').click();
  assert.equal(documentationLinks[0].revision, 2); await q('dm-history').click(); assert(q('dm-detail').textContent.includes('"revision": 1')); checks.push('documentation_conflict_preserves_form_and_history_uses_revisions');
  await q('dm-materialize').click(); assert(q('dm-preview').textContent.includes('PROPOSAL_NOT_EXECUTED')); assert.equal(sourceReviews.length, 0);
  await q('dm-review').click(); assert(!q('documentation-model').open); assert.equal(sourceReviews[0].args.dependencies[0].path, 'docs/model/examples/affine.function.json'); assert.equal(sourceReviews[0].args.expected_sha256, '1'.repeat(64));
  await win.LionDocumentation.open(); await q('dm-reconcile').click(); await q('dm-review').click();
  assert.equal(sourceReviews[1].args.path, 'docs/model/examples/affine.function.json'); assert.equal(sourceReviews[1].args.dependencies[0].path, 'src/a.py'); assert.equal(sourceReviews[1].args.dependencies[0].sha256, '1'.repeat(64));
  assert(!calls.some(call => call.path === '/api/source/execute')); checks.push('documentation_both_directions_preserve_dependencies_and_review_without_execution');
  // Exercise the real production control-deck editor, not a callback mock.
  current = {project: makeProject(), selection: {type: 'artifact', id: 'a'}, busy: false, dirty: false};
  node('div', 'studio'); node('button', 'control-deck-button');
  load('src/lion_studio/web/control-deck.js');
  const captured = {project: structuredClone(current.project), artifact_id: 'a', command_id: 'port:a:transform', registry_digest: registryDigest};
  const requestsBeforeEditor = calls.filter(call => call.path === '/api/core/object/plan').length;
  await win.LionControlDeck.openObjectActions(captured); await settle();
  assert.equal(calls.filter(call => call.path === '/api/core/object/plan').length, requestsBeforeEditor);
  assert.equal(q('cd-object-command').value, 'port:a:transform'); assert.equal(q('cd-object-arguments').value, '{}');
  assert(q('cd-object-relation').textContent.includes('incoming-a'));
  q('cd-object-arguments').value = '{"value":9,"mode":"fixture"}'; await q('cd-object-arguments').fire('input');
  q('cd-object-relation').value = 'incoming-a'; await q('cd-object-relation').fire('change');
  await q('cd-object-plan').click();
  const boundRequest = calls.findLast(call => call.path === '/api/core/object/plan');
  assert.equal(boundRequest.args.command_id, captured.command_id); assert.equal(boundRequest.args.registry_digest, captured.registry_digest);
  assert.deepEqual(boundRequest.args.project, captured.project); assert.deepEqual(boundRequest.args.arguments, {value: 9, mode: 'fixture'});
  assert.equal(boundRequest.args.relation_context_id, 'incoming-a'); assert(!calls.some(call => call.path === '/api/core/dispatch'));
  assert(q('cd-object-execute')); checks.push('production_port_editor_forwards_explicit_arguments_relation_and_pinned_snapshot');
  q('cd-object-arguments').value = '{"value":10}'; await q('cd-object-arguments').fire('input');
  assert(q('cd-object-execute').disabled); await q('cd-object-execute').click(); assert(!calls.some(call => call.path === '/api/core/dispatch'));
  await q('cd-object-plan').click(); assert(!q('cd-object-execute').disabled);
  q('cd-object-relation').value = ''; await q('cd-object-relation').fire('change'); assert.equal(document.querySelector('#cd-object-execute'), null);
  q('cd-object-relation').value = 'incoming-a'; await q('cd-object-relation').fire('change'); await q('cd-object-plan').click();
  q('cd-object-command').value = 'local:model.validate'; await q('cd-object-command').fire('change'); assert.equal(document.querySelector('#cd-object-execute'), null);
  checks.push('production_port_editor_invalidates_old_plan_on_argument_relation_or_command_edit');
  await win.LionControlDeck.openObjectActions({...captured, project: structuredClone(current.project)}); await settle();
  current.project.revision++; const beforeStaleEditor = calls.filter(call => call.path === '/api/core/object/plan').length;
  await q('cd-object-plan').click(); assert.equal(calls.filter(call => call.path === '/api/core/object/plan').length, beforeStaleEditor);
  assert(q('cd-status').textContent.includes('zmienił')); checks.push('production_port_editor_rejects_changed_project_before_plan');
  win.LionControlDeck.close();
  await win.LionControlDeck.open('models');
  assert.equal(q('cd-model-provider').value, 'local_model'); assert.equal(q('cd-model-id').value, 'local-fixture'); assert(!q('cd-model-invoke').disabled);
  q('cd-model-message').value = 'Odpowiedz Tak.'; await q('cd-model-message').fire('input'); await q('cd-model-invoke').click();
  const localRequest = calls.findLast(call => call.path === '/api/runtime/models/invoke'); assert.equal(localRequest.args.provider, 'local_model'); assert.equal(localRequest.args.model, 'local-fixture'); assert(q('cd-body').textContent.includes('Tak.'));
  checks.push('r82_models_local_only_default_and_final_text_reply');
  emptyModelReply = true; await q('cd-model-invoke').click(); assert(q('cd-body').textContent.includes('NO_FINAL_TEXT')); assert(q('cd-status').textContent.includes('nie zwrócił tekstu końcowego')); emptyModelReply = false;
  checks.push('r82_empty_model_final_text_is_diagnostic_not_reasoning_answer');
  q('cd-model-provider').value = 'gateway'; await q('cd-model-provider').fire('change'); assert(q('cd-model-invoke').disabled);
  await findButton(q('cd-body'), 'Odśwież runtime').click(); assert.equal(q('cd-model-provider').value, 'gateway'); assert(q('cd-model-invoke').disabled);
  checks.push('r82_explicit_provider_choice_survives_runtime_refresh');
  gatewayReady = true; await win.LionControlDeck.open('conversations');
  await findButton(q('cd-body'), 'Odśwież rozmowy i transkrypcję').click(); assert(!q('cd-conversation-create').disabled);
  q('cd-conversation-title').value = 'Fixture A'; await q('cd-conversation-title').fire('input'); await q('cd-conversation-create').click();
  assert.equal(q('cd-conversation-id').value, 'conversation-a');
  q('cd-conversation-route').value = 'SAAS'; await q('cd-conversation-route').fire('change'); q('cd-conversation-message').value = 'Queue only, do not invent answer'; await q('cd-conversation-message').fire('input');
  await q('cd-conversation-send').click(); assert(q('cd-body').textContent.includes('SAAS_QUEUED')); assert(!q('cd-conversation-transcript').textContent.includes('ASSISTANT'));
  assert.equal(canonical.journal['conversation-a'].length, 1); const queueId = canonical.journal['conversation-a'][0].client_request_id; assert(queueId);
  const eventRequest = calls.findLast(call => call.path.includes('/conversations/events?')); const consumerId = new URL(eventRequest.path, 'http://127.0.0.1').searchParams.get('consumer_id');
  assert(!calls.some(call => call.path.endsWith('/conversations/cursor')), 'UI must not ACK an upstream cursor lacking an epoch precondition');
  checks.push('r82_canonical_create_queue_is_not_answer_and_uses_local_scoped_events');
  win.LionControlDeck.close(); q('control-deck').remove(); load('src/lion_studio/web/control-deck.js'); await win.LionControlDeck.open('conversations');
  assert.equal(q('cd-conversation-id').value, 'conversation-a'); assert(q('cd-body').textContent.includes('SAAS_QUEUED')); assert.equal(canonical.journal['conversation-a'][0].client_request_id, queueId);
  const reloadedEvents = new URL(calls.findLast(call => call.path.includes('/conversations/events?')).path, 'http://127.0.0.1');
  assert.equal(reloadedEvents.searchParams.get('consumer_id'), consumerId); assert.equal(reloadedEvents.searchParams.get('after'), '0');
  assert.equal(calls.filter(call => call.path.endsWith('/conversations/chat')).length, 1, 'Reload must observe, never resubmit');
  canonical.messages['conversation-a'].push({message_id: 'assistant-a', conversation_id: 'conversation-a', role: 'ASSISTANT', content: 'Delivered answer fixture', correlation_id: 'CORRELATION-A-ONLY', metadata: {request_route: 'SAAS'}});
  canonical.events['conversation-a'].push({sequence: 2, conversation_id: 'conversation-a', state: 'DELIVERED', lane_id: 'SAAS', correlation_id: 'CORRELATION-A-ONLY'});
  canonical.journal['conversation-a'][0].status = 'DELIVERED';
  await findButton(q('cd-body'), 'Odśwież rozmowy i transkrypcję').click(); assert(q('cd-conversation-transcript').textContent.includes('Delivered answer fixture'));
  assert.equal(new URL(calls.findLast(call => call.path.includes('/conversations/events?')).path, 'http://127.0.0.1').searchParams.get('after'), '1');
  checks.push('r82_reload_keeps_conversation_consumer_and_observes_durable_answer_without_repost');
  q('cd-conversation-route').value = 'DUAL'; await q('cd-conversation-route').fire('change'); q('cd-conversation-message').value = 'Both lanes'; await q('cd-conversation-message').fire('input'); await q('cd-conversation-send').click();
  canonical.events['conversation-a'].push({sequence: 4, conversation_id: 'conversation-a', state: 'DELIVERED', lane_id: 'LOCAL', correlation_id: 'correlation-dual', metadata: {request_route: 'DUAL', request_leg: 'LOCAL'}});
  await findButton(q('cd-body'), 'Odśwież rozmowy i transkrypcję').click(); assert(q('cd-body').textContent.includes('DUAL_WAITING')); assert(!q('cd-body').textContent.includes('DUAL_COMPLETE'));
  checks.push('r82_one_dual_lane_delivery_does_not_invent_join_completion');
  canonical.records.find(row => row.conversation_id === 'conversation-a').current_binding.binding_epoch = 2;
  canonical.events['conversation-a'] = [{sequence: 1, conversation_id: 'conversation-a', state: 'REBOUND', lane_id: 'LOCAL', correlation_id: 'epoch-2'}];
  await findButton(q('cd-body'), 'Odśwież rozmowy i transkrypcję').click();
  assert.equal(new URL(calls.findLast(call => call.path.includes('/conversations/events?')).path, 'http://127.0.0.1').searchParams.get('after'), '0');
  forcedEventEpoch = 3; canonical.events['conversation-a'].push({sequence: 2, conversation_id: 'conversation-a', state: 'LATER', lane_id: 'LOCAL', correlation_id: 'epoch-2'});
  await findButton(q('cd-body'), 'Odśwież rozmowy i transkrypcję').click(); assert(q('cd-body').textContent.includes('nie przesunięto kursora'));
  forcedEventEpoch = null; await findButton(q('cd-body'), 'Odśwież rozmowy i transkrypcję').click();
  assert.equal(new URL(calls.findLast(call => call.path.includes('/conversations/events?')).path, 'http://127.0.0.1').searchParams.get('after'), '1', 'Mismatched epoch page must not advance the local cursor');
  assert(!calls.some(call => call.path.endsWith('/conversations/cursor'))); checks.push('r82_rebinding_resets_local_cursor_and_mismatched_epoch_cannot_advance');
  failCanonicalSubmission = true; q('cd-conversation-message').value = 'Unconfirmed fixture'; await q('cd-conversation-message').fire('input'); await q('cd-conversation-send').click();
  assert(q('cd-status').textContent.includes('SUBMISSION_UNCONFIRMED')); assert.equal(q('cd-conversation-message').value, 'Unconfirmed fixture');
  const uncertain = canonical.journal['conversation-a'].at(-1); assert.equal(uncertain.status, 'SUBMISSION_UNCONFIRMED');
  await findButton(q('cd-body'), 'Wczytaj dokładne żądanie do ponowienia').click();
  await q('cd-conversation-send').click(); const retry = calls.findLast(call => call.path.endsWith('/conversations/chat'));
  assert.equal(retry.args.client_request_id, uncertain.client_request_id, 'Sorted persisted journal must retain exact client_request_id');
  assert.equal(canonical.journal['conversation-a'].filter(row => row.request.message === 'Unconfirmed fixture').length, 1);
  checks.push('r82_sorted_persisted_uncertain_request_retry_retains_identity');
  q('cd-conversation-id').value = 'conversation-b'; await q('cd-conversation-id').fire('change');
  assert(!q('cd-body').textContent.includes('CORRELATION-A-ONLY')); assert(!q('cd-body').textContent.includes('correlation-dual'), 'Conversation B must not retain A ingress result'); assert(!q('cd-conversation-transcript').textContent.includes('Delivered answer fixture'));
  checks.push('r82_switching_conversation_clears_prior_ingress_and_transcript');
  win.LionControlDeck.close();
  q('control-deck').remove(); load('src/lion_studio/web/control-deck.js'); await win.LionControlDeck.open('models');
  assert(gatewayReady); assert.equal(q('cd-model-provider').value, 'local_model'); assert(!q('cd-model-invoke').disabled);
  checks.push('r82_fresh_models_prefers_local_when_both_services_are_ready');
  q('cd-model-message').value = 'Retain model draft across SaaS shortcut'; await q('cd-model-message').fire('input');
  const beforeShortcut = calls.filter(call => call.path.endsWith('/conversations/chat')).length;
  await q('cd-model-canonical-conversations').click(); assert.equal(q('cd-conversation-route').value, 'SAAS');
  assert.equal(calls.filter(call => call.path.endsWith('/conversations/chat')).length, beforeShortcut, 'SaaS shortcut must not send');
  await win.LionControlDeck.open('models'); assert.equal(q('cd-model-message').value, 'Retain model draft across SaaS shortcut');
  checks.push('r82_models_saas_shortcut_selects_saas_without_sending_or_losing_model_draft');
  win.LionControlDeck.close();
  console.log(JSON.stringify({status: 'PASS', qualification: 'STRICT_DOM_SURROGATE_NOT_BROWSER', checks, api_calls: calls.length}));
})().catch(error => { console.error(error); process.exitCode = 1; });
