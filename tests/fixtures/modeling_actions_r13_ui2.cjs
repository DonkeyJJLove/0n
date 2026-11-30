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

const operator = {project_id:'operator',revision:7,name:'Operator draft',artifacts:[
  {id:'a',name:'Pointed A',kind:'idea',revision:2,metadata:{}},
  {id:'b',name:'Previously selected B',kind:'idea',revision:1,metadata:{}}],
  relations:[{id:'r',name:'A relates B',kind:'related_to',revision:1,source:{artifact_id:'a'},target:{artifact_id:'b'},metadata:{}}]};
let scene = {project:structuredClone(operator),selection:{type:'artifact',id:'b'},transient:false};
const operatorPin=JSON.stringify(operator), calls=[],effects=[],bindings=[],helps=[],sourceReads=[],docs=[],objectPlans=[];
let staleResponse=null;
const canonicalSubject=selection=>{
  if(!selection)return {ref:'ui:studio.scene',context:{project_id:'operator',selection_semantics:'POINTED_OBJECT'},label:'Scena artefaktów'};
  const record=(selection.type==='relation'?scene.project.relations:scene.project.artifacts).find(x=>x.id===selection.id);
  const ref=record.metadata?.self_model?.source_ref || (record.metadata?.self_model?.component_id ? {kind:'UI_COMPONENT',id:record.metadata.self_model.component_id} : {kind:selection.type==='relation'?'RELATION':'ARTIFACT',id:record.id,revision:record.revision,project_id:'operator'});
  return {ref,context:{project_id:'operator',project:structuredClone(operator),selection_semantics:'POINTED_OBJECT'},label:record.name};
};
const coreItems=[{operation:'core.describe',label:'Opisz obiekt',callable:true}, {command_id:'local:validate',label:'Sprawdź strukturę projektu',callable:true}, {command_id:'remote:unavailable',label:'Provider unavailable',callable:false,reason:'PROVIDER_UNAVAILABLE'}];
const win={document,listeners:{},addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);},
  LionStudio:{get state(){return {project:structuredClone(operator),selection:{type:'artifact',id:'b'},busy:false,dirty:true};},getSceneContext:()=>structuredClone(scene),
    apiWorkbench:async(path,body)=>{calls.push({path,body:structuredClone(body)});if(path==='/api/core/object/actions'){if(staleResponse)await staleResponse.promise;const items=structuredClone(coreItems);items[0].command_id='artifact/'+encodeURIComponent(body.artifact_id||body.relation_id);return {items,registry_digest:'a'.repeat(64)};}if(path==='/api/core/object/plan')return {execution_request:{command_id:body.command_id}};throw Error('Unexpected API '+path);},
    executeAction:async(name,args)=>effects.push({name,args}),setGeometryPinned:(id,value)=>effects.push({name:'pin',id,value}),
    scene:{setViewMode:(mode,id)=>effects.push({name:'view',mode,id})},selectRelation:id=>effects.push({name:'selection',id})},
  LionSelfModel:{subjectForSelection:canonicalSubject,bindSubjectActions:(host,subject)=>{const trigger=node('button','pointed-subject-trigger',host);trigger.className='self-actions-trigger';bindings.push({host,subject:structuredClone(subject),trigger});},
    openHelp:(ref,context,options)=>helps.push(structuredClone({ref,context,options})),openHelpForSelection:()=>{throw Error('Bound point identity must take precedence');},locate:value=>effects.push({name:'locate',value})},
  LionSourceExplorer:{openForArtifact:async record=>sourceReads.push(structuredClone(record)),sourcePathFor:async record=>record.metadata?.self_source?.path||record.metadata?.source_binding?.path,
    planDeleteSource:async record=>effects.push({name:'delete-source',id:record.id})},
  LionDocumentation:{open:args=>docs.push(structuredClone(args))},LionControlDeck:{open:()=>{},openObjectPlan:plan=>objectPlans.push(structuredClone(plan))}};
win.innerWidth=1280;win.innerHeight=800;win.requestAnimationFrame=fn=>{fn();return 1;};win.cancelAnimationFrame=()=>{};
const context=vm.createContext({document,window:win,structuredClone,innerWidth:1280,innerHeight:800,requestAnimationFrame:win.requestAnimationFrame,cancelAnimationFrame:win.cancelAnimationFrame,console});
vm.runInContext(fs.readFileSync('src/lion_studio/web/modeling-actions.js','utf8'),context);
async function settle(){for(let i=0;i<50;i++)await Promise.resolve();}
const menu=()=>document.querySelector('.ma-context');
const action=(id,host=menu())=>{const found=host.querySelectorAll('button').find(x=>x.getAttribute('data-ma-action')===id);assert(found,'Missing action '+id);return found;};
const actionOrder=host=>host.querySelectorAll('button').map(x=>x.getAttribute('data-ma-action')).filter(Boolean);
async function open(selection){win.LionModelingActions.openContext(selection,100,110);await settle();return menu();}
function projection(record){scene={project:{project_id:'temporary-projection',revision:1,artifacts:[record],relations:[]},selection:{type:'artifact',id:record.id},transient:true};}
(async()=>{
  let host=await open({type:'artifact',id:'a'});
  assert.equal(bindings.at(-1).host,host.querySelector('.ma-caption'));assert.equal(bindings.at(-1).subject.ref.id,'a');assert.equal(bindings.at(-1).host.dataset.selfSubjectBound,'true');
  assert.equal(document.activeElement,action('help'),'Opening object operations must focus a row, not automatically open the nested artifact popup');
  await host.fire('keydown',{key:'End'});assert.equal(host.getAttribute('role'),'dialog');assert.notEqual(document.activeElement,bindings.at(-1).trigger);assert.equal(host.querySelectorAll('[role=menuitem]').length,0);
  await host.fire('keydown',{key:'Home'});assert.equal(document.activeElement,action('help'));
  checks.push('opening_and_arrow_navigation_exclude_nested_compact_heading_trigger');
  assert.notEqual(bindings.at(-1).subject.ref.id,scene.selection.id);const normalOrder=actionOrder(host);
  await action('help').click();assert.equal(helps.at(-1).ref.id,'a');assert.equal(helps.at(-1).context.selection_semantics,'POINTED_OBJECT');
  checks.push('context_caption_and_help_target_pointed_artifact_not_previous_selection_or_menu_component');
  host=await open({type:'artifact',id:'a'});await action('core:core.describe').click();
  assert.equal(calls.at(-1).path,'/api/core/object/plan');assert.equal(calls.at(-1).body.command_id,'artifact/a');assert.equal(calls.at(-1).body.artifact_id,'a');assert.equal(objectPlans.length,1);
  host=await open({type:'artifact',id:'b'});assert.deepEqual(actionOrder(host),normalOrder);await action('core:core.describe').click();
  assert.equal(calls.at(-1).body.command_id,'artifact/b');assert.equal(calls.at(-1).body.artifact_id,'b');assert.equal(objectPlans.length,2);
  projection(structuredClone(operator.artifacts[0]));host=await open({type:'artifact',id:'a'});
  assert.deepEqual(actionOrder(host),normalOrder,'Representations must retain action order');
  assert(calls.at(-1).body.project.project_id==='temporary-projection');assert(calls.at(-1).body.artifact_id==='a');
  for(const id of ['enter','metrics','pin','add-child','delete-artifact','delete-source','core:core.describe','core:local:validate']){const button=action(id);assert(button.disabled,id);assert(button.title.includes('przejściowa'),id+' has reason');await button.fire('click');}
  assert.equal(effects.length,0);assert.equal(JSON.stringify(operator),operatorPin);
  await action('relations').click();assert.equal(helps.at(-1).ref.id,'a');assert.equal(helps.at(-1).options.relations,true);
  checks.push('ordinary_artifact_projection_retains_complete_order_and_disables_project_mutations_with_reason');
  const source={id:'registry-source',name:'self-model.js',kind:'implementation_source',revision:1,metadata:{self_model:{source_ref:{kind:'SOURCE_FILE',id:'src/lion_studio/web/self-model.js'}}},sources:[{path:'src/lion_studio/web/self-model.js',repo:'0n.studio',sha256:'1'.repeat(64)}]};
  projection(source);host=await open({type:'artifact',id:source.id});assert.deepEqual(actionOrder(host),normalOrder);assert(!action('source').disabled);
  assert.equal(calls.at(-1).body.artifact_id,'registry-source');assert.equal(action('core:core.describe').textContent,'Opisz obiekt');assert(action('core:core.describe').disabled);
  await action('core:core.describe').fire('click');assert.equal(calls.filter(x=>x.path==='/api/core/object/plan').length,2);
  checks.push('describe_operation_identity_stays_stable_while_original_command_targets_remain_bound');
  const sourceOrder=actionOrder(host);await action('source').click();assert.equal(sourceReads.at(-1).metadata.self_source.path,'src/lion_studio/web/self-model.js');assert.equal(effects.length,0);
  host=await open({type:'artifact',id:source.id});await action('documentation').click();assert.equal(docs.at(-1).source_path,'src/lion_studio/web/self-model.js');assert(!Object.hasOwn(docs.at(-1),'artifact_id'));
  checks.push('exact_source_projection_reads_canonical_path_without_using_projected_id_for_operator_documentation');
  const external={...structuredClone(source),sources:[{path:'src/lion_studio/web/self-model.js',absolute_path:'D:/different-repository/src/lion_studio/web/self-model.js',repo:'external'}]};
  projection(external);host=await open({type:'artifact',id:external.id});await action('source').click();assert.equal(sourceReads.at(-1).sources[0].absolute_path,external.sources[0].absolute_path,'Canonical adapter must preserve authoritative external locator for source owner to reject');
  checks.push('source_adapter_retains_authoritative_repository_provenance');
  for(const kind of ['file','directory']){
    const bound={id:'materialized-'+kind,name:'Materialized '+kind,kind,revision:3,metadata:{source_binding:{path:kind==='file'?'src/a.py':'src',local_path:kind==='file'?'C:/studio/src/a.py':'C:/studio/src',repo_id:'local:studio'}}};
    projection(bound);host=await open({type:'artifact',id:bound.id});assert.deepEqual(actionOrder(host),normalOrder);assert(!action('source').disabled);assert(!action('documentation').disabled);
    await action('source').click();assert.deepEqual(sourceReads.at(-1),bound,'Ordinary material source binding must reach its owner unchanged');
    host=await open({type:'artifact',id:bound.id});await action('documentation').click();assert.equal(docs.at(-1).source_path,bound.metadata.source_binding.path);assert(!Object.hasOwn(docs.at(-1),'artifact_id'));
    assert.equal(effects.length,0);assert.equal(JSON.stringify(operator),operatorPin);
  }
  checks.push('ordinary_material_file_and_directory_keep_readonly_source_and_documentation_in_projection');
  projection({id:'self-source-artifact',name:'Materialized symbol',kind:'function',revision:1,metadata:{self_source:{path:'src/a.py'}}});host=await open({type:'artifact',id:'self-source-artifact'});assert(!action('source').disabled);assert(!action('documentation').disabled);
  projection({id:'external-relative',name:'Unbound external file',kind:'file',revision:1,metadata:{source_binding:{path:'src/a.py',repo_id:'external:other'}}});host=await open({type:'artifact',id:'external-relative'});assert(action('source').disabled);assert(action('documentation').disabled);
  checks.push('explicit_self_source_is_supported_but_unscoped_external_relative_binding_is_not');
  projection({id:'ui-definition',name:'Scena artefaktów',kind:'ui_component_definition',revision:1,metadata:{self_model:{component_id:'ui:studio.scene'}},sources:[{path:'renderer.js'},{path:'app.js'}]});
  host=await open({type:'artifact',id:'ui-definition'});assert.deepEqual(actionOrder(host),sourceOrder);assert(action('source').disabled);assert(action('source').title.includes('odrębnymi'));assert(!action('locate').disabled);assert.equal(bindings.at(-1).subject.ref.id,'ui:studio.scene');
  checks.push('ui_component_definition_remains_distinct_from_its_many_implementation_files');
  scene={project:structuredClone(operator),selection:{type:'artifact',id:'b'},transient:false};host=await open({type:'artifact',id:'a'});const oldDelete=action('delete-artifact');
  projection({id:'a',name:'Other temporary A',revision:1,metadata:{}});await oldDelete.click();assert.equal(effects.length,0);assert(status.textContent.includes('Kontekst modelu zmienił'));
  checks.push('stale_operator_control_cannot_mutate_colliding_projected_id');
  scene={project:structuredClone(operator),selection:{type:'relation',id:'r'},transient:false};host=await open({type:'relation',id:'r'});const relationOrder=actionOrder(host);
  scene={project:{...structuredClone(operator),project_id:'relation-projection'},selection:{type:'relation',id:'r'},transient:true};host=await open({type:'relation',id:'r'});assert.deepEqual(actionOrder(host),relationOrder);
  for(const id of ['edit-relation','isolate-relation','metrics','delete-relation']){assert(action(id).disabled);await action(id).fire('click');}assert.equal(effects.length,0);
  checks.push('relation_projection_retains_contract_action_order_without_mutating_operator');
  host=await open(null);assert.equal(bindings.at(-1).subject.ref,'ui:studio.scene');assert(!host.querySelector('#ma-object-actions'));assert.deepEqual(actionOrder(host),['help']);
  checks.push('scene_background_binds_scene_subject_without_reusing_selected_object');
  assert.equal(JSON.stringify(operator),operatorPin);assert(!calls.some(x=>!['/api/core/object/actions','/api/core/object/plan'].includes(x.path)));assert.equal(objectPlans.length,2);
  console.log(JSON.stringify({status:'PASS',qualification:'STRICT_DOM_SURROGATE_NOT_BROWSER',checks,api_calls:calls.length}));
})().catch(error=>{console.error(error);process.exitCode=1;});
