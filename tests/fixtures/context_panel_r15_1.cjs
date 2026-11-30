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
let mockPanelHeight=350; const observerInstances=[];
class ResizeObserverFixture { constructor(callback){this.callback=callback;this.targets=[];this.disconnected=false;observerInstances.push(this);} observe(target){this.targets.push(target);} disconnect(){this.disconnected=true;} }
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
const viewportEvents={};win.visualViewport={offsetLeft:0,offsetTop:0,width:1280,height:800,addEventListener(name,fn){(viewportEvents[name]??=[]).push(fn);}};
win.LionStudio.focusArtifact=(id,options)=>{effects.push({name:'focus-artifact',id,options});scene.selection={type:'artifact',id};return Boolean(scene.project.artifacts.find(item=>item.id===id));};
win.LionStudio.scene={...win.LionStudio.scene,preset:value=>effects.push({name:'camera',value}),fit:()=>effects.push({name:'fit'})};
const originalBounds=Element.prototype.getBoundingClientRect;Element.prototype.getBoundingClientRect=function(){if(this.classList.contains('ma-context'))return {left:Number.parseFloat(this.style.left)||0,top:Number.parseFloat(this.style.top)||0,width:Math.min(344,win.visualViewport.width-16),height:Math.min(mockPanelHeight,Number.parseFloat(this.style.maxHeight)||580)};return originalBounds.call(this);};
const context=vm.createContext({document,window:win,ResizeObserver:ResizeObserverFixture,structuredClone,innerWidth:1280,innerHeight:800,requestAnimationFrame:win.requestAnimationFrame,cancelAnimationFrame:win.cancelAnimationFrame,console});
vm.runInContext(fs.readFileSync('src/lion_studio/web/modeling-actions.js','utf8'),context);
async function settle(){for(let i=0;i<50;i++)await Promise.resolve();}
const menu=()=>document.querySelector('.ma-context');
const action=(id,host=menu())=>{const found=host.querySelectorAll('button').find(x=>x.getAttribute('data-ma-action')===id);assert(found,'Missing action '+id);return found;};
const actionOrder=host=>host.querySelectorAll('button').map(x=>x.getAttribute('data-ma-action')).filter(Boolean);
async function open(selection){win.LionModelingActions.openContext(selection,100,110);await settle();return menu();}
function projection(record){scene={project:{project_id:'temporary-projection',revision:1,artifacts:[record],relations:[]},selection:{type:'artifact',id:record.id},transient:true};}
const completionGuard=setTimeout(()=>{console.error('Context panel fixture did not complete');process.exitCode=1;},15000);
let placementCases=0;
function nav(id,host=menu()){const result=host.querySelectorAll('button').find(item=>item.dataset.maNav===id);assert(result,'Missing navigation '+id);return result;}
function group(id,host=menu()){const result=host.querySelectorAll('details').find(item=>item.dataset.maGroup===id);assert(result,'Missing group '+id);return result;}
function currentScene(){scene={project:structuredClone(operator),selection:{type:'artifact',id:'b'},transient:false};win.LionStudio.scene.nodes=new Map(scene.project.artifacts.map(item=>[item.id,{artifact:item}]));}
async function openAt(selection,x=100,y=110){win.LionModelingActions.openContext(selection,x,y);await settle();return menu();}
function assertInViewport(host){const r=host.getBoundingClientRect(),v=win.visualViewport;assert(r.left>=v.offsetLeft+8-1e-8);assert(r.top>=v.offsetTop+8-1e-8);assert(r.left+r.width<=v.offsetLeft+v.width-8+1e-8);assert(r.top+r.height<=v.offsetTop+v.height-8+1e-8);}
(async()=>{
  const styles=fs.readFileSync('src/lion_studio/web/modeling-actions.css','utf8');assert(styles.includes('.ma-group:not([open])>.ma-group-body{display:none}'),'Closed accordion content must stay hidden despite authored grid display');checks.push('closed_action_sections_remain_hidden_despite_authored_grid_layout');
  const place=win.LionModelingActions.panelPlacement;
  assert.equal(typeof place,'function');
  for(const viewport of [{width:1880,height:1100},{width:1280,height:800},{width:320,height:480},{width:240,height:220},{left:31,top:52,width:360,height:180},{left:18,top:35,width:90,height:62}]){
    for(const [x,y]of [[0,0],[viewport.width-1,1],[1,viewport.height-1],[viewport.width-1,viewport.height-1],[viewport.width/2,viewport.height/2],[-100,-200],[9000,8000]]){
      for(const [width,height]of [[344,580],[210,120],[1600,2000],[0,0]]){
        const r=place({x,y,width,height,viewport});const l=viewport.left||0,t=viewport.top||0,w=Math.max(1,Math.min(width,r.maxWidth)),h=Math.max(1,Math.min(height,r.maxHeight));
        assert(Object.values(r).every(Number.isFinite),'Finite placement');assert(r.maxWidth<=344&&r.maxHeight<=580);assert(r.left>=l+8-1e-8&&r.top>=t+8-1e-8);assert(r.left+w<=l+viewport.width-8+1e-8);assert(r.top+h<=t+viewport.height-8+1e-8);placementCases++;
      }
    }
  }
  checks.push('production_placement_is_bounded_in_all_corners_and_visual_viewport_offsets');
  currentScene();canvas.focus();let host=await openAt({type:'artifact',id:'a'},1278,795);
  assert.equal(host.getAttribute('role'),'dialog');assert.equal(host.getAttribute('aria-modal'),'false');assert.equal(host.querySelectorAll('[role=menuitem]').length,0);assert(host.querySelector('.ma-body'));assert(host.querySelector('.ma-header'));assert(host.querySelector('.ma-footer'));assert(!group('danger').open);assert(!group('providers').open);assert(!group('model').open);assert.equal(document.activeElement,action('help'));assertInViewport(host);
  checks.push('compact_compound_panel_has_persistent_header_footer_and_collapsed_actions');
  const nativeSelect=host.querySelector('select');assert(nativeSelect);const key=await host.fire('keydown',{key:'ArrowDown',target:nativeSelect});assert(!key.defaultPrevented,'Native select arrows must not be consumed');const summary=group('model').querySelector('summary');const homeKey=await host.fire('keydown',{key:'Home',target:summary});assert(!homeKey.defaultPrevented,'Native summary key must not be consumed');
  checks.push('native_select_and_summary_keyboard_semantics_are_preserved');
  await host.fire('keydown',{key:'Escape',target:nativeSelect});assert(!menu());assert(document.activeElement===canvas);
  checks.push('escape_from_native_control_restores_original_focus');
  host=await openAt({type:'artifact',id:'a'});assert(host.querySelector('.ma-caption').textContent.includes('Pointed A'));assert.equal(bindings.at(-1).subject.ref.id,'a');await action('help').click();assert.equal(helps.at(-1).ref.id,'a');
  checks.push('pointed_artifact_help_does_not_reuse_earlier_scene_selection');
  host=await openAt({type:'face',id:'a',face:'identity'});assert.equal(calls.at(-1).body.artifact_id,'a');assert(!Object.hasOwn(calls.at(-1).body,'relation_id'));assert.equal(bindings.at(-1).subject.ref.id,'a');
  checks.push('face_selection_uses_the_same_artifact_identity');
  const normalIds=actionOrder(host);for(const expected of ['help','relations','functional-spaces','source','locate','documentation','enter','metrics','pin','add-child','delete-artifact','delete-source','core:core.describe','core:local:validate','core:remote:unavailable'])assert(normalIds.includes(expected),'Preserved '+expected);
  const related=host.querySelectorAll('[data-ma-target]').map(item=>item.dataset.maTarget);assert.deepEqual(related,['b']);assert.equal(new Set(normalIds).size,normalIds.length);assert.equal(host.querySelectorAll('svg').length,1);
  checks.push('interactive_relationship_overview_uses_real_related_ids_without_duplicate_actions');
  const camera=host.querySelector('select');camera.value='top';await camera.fire('change');assert.equal(effects.at(-1).name,'camera');assert.equal(effects.at(-1).value,'top');assert(menu()===host);
  checks.push('camera_dropdown_changes_view_without_closing_or_mutating_the_model');
  currentScene();const engine=win.LionStudio.scene;engine.setViewMode=(mode,id)=>{effects.push({name:'view',mode,id});const edge=scene.project.relations.find(item=>item.id===id);if(mode==='relation'&&!edge)return false;if(edge)engine.nodes=new Map([edge.source.artifact_id,edge.target.artifact_id].map(aid=>[aid,{artifact:scene.project.artifacts.find(item=>item.id===aid)}]));return true;};engine.nodes=new Map([['a',{artifact:scene.project.artifacts[0]}]]);host=await openAt({type:'artifact',id:'a'});const hiddenNeighbor=host.querySelectorAll('[data-ma-target]').find(item=>item.dataset.maTarget==='b');assert(hiddenNeighbor);const beforeReveal=effects.length;await hiddenNeighbor.click();assert(engine.nodes.has('b'),'Neighbor must become visible, not merely selected in a hidden graph');assert(effects.slice(beforeReveal).some(item=>item.name==='view'&&item.mode==='relation'&&item.id==='r'));assert(menu().querySelector('.ma-caption').textContent.includes('Previously selected B'));assert.equal(scene.selection.id,'b');
  checks.push('hidden_neighbor_is_revealed_through_its_actual_connecting_relation');
  currentScene();engine.nodes=new Map([['a',{artifact:scene.project.artifacts[0]}]]);host=await openAt({type:'relation',id:'r'});await nav('focus').click();assert(engine.nodes.has('b'),'Relation focus must reveal both loaded endpoints');
  currentScene();engine.nodes=new Map([['a',{artifact:scene.project.artifacts[0]}]]);host=await openAt({type:'artifact',id:'b'});await nav('camera-focus').click();assert(engine.nodes.has('b'),'Camera target must reveal loaded artifact outside current containment');
  checks.push('center_and_camera_focus_reveal_loaded_objects_before_selecting_them');
  currentScene();scene.project.metadata={functional_space:{readonly_snapshot:true,snapshot_id:'pinned',snapshot_digest:'x'}};host=await openAt({type:'artifact',id:'a'});for(const id of ['enter','metrics','pin','add-child','delete-artifact','delete-source','core:core.describe'])assert(action(id).disabled,'Pinned '+id);const beforePinned=effects.length;await action('delete-artifact').fire('click');assert.equal(effects.length,beforePinned);await action('source').click();assert.equal(sourceReads.at(-1).id,'a');
  checks.push('historical_snapshot_keeps_model_actions_disabled_and_material_source_context_intact');
  host=await openAt({type:'relation',id:'r'});assert(!action('isolate-relation').disabled);engine.nodes=new Map([['a',{artifact:scene.project.artifacts[0]}]]);await action('isolate-relation').click();assert(engine.nodes.has('b'));assert(effects.some(item=>item.name==='view'&&item.id==='r'));assert(scene.project.metadata.functional_space.readonly_snapshot);
  checks.push('historical_relation_isolation_changes_only_local_view');

  currentScene();projection(structuredClone(operator.artifacts[0]));host=await openAt({type:'artifact',id:'a'});assert.deepEqual(actionOrder(host),normalIds);for(const id of ['enter','metrics','pin','add-child','delete-artifact','delete-source','core:core.describe'])assert(action(id).disabled,'Projection '+id);assert(action('enter').title.includes('przejściowa'));assert(host.querySelector('[data-ma-availability=transient]'));
  checks.push('same_artifact_in_application_perspective_preserves_actions_and_explains_restrictions');
  currentScene();host=await openAt({type:'relation',id:'r'});for(const expected of ['edit-relation','isolate-relation','metrics','delete-relation'])assert(actionOrder(host).includes(expected));assert.deepEqual(host.querySelectorAll('[data-ma-target]').map(item=>item.dataset.maTarget),['a','b']);
  checks.push('relation_toolbox_shows_actual_endpoints_and_retains_contract_actions');
  const beforeBackground=calls.length;host=await openAt(null);assert.equal(bindings.at(-1).subject.ref,'ui:studio.scene');assert(!host.querySelector('#ma-object-actions'));assert.equal(calls.length,beforeBackground);await action('help').click();assert.equal(helps.at(-1).ref,'ui:studio.scene');
  checks.push('background_toolbox_has_scene_context_and_no_stale_object_operations');
  currentScene();host=await openAt({type:'artifact',id:'a'});const oldDelete=action('delete-artifact'),beforeStale=effects.length;projection({id:'a',name:'Colliding representation',revision:1,metadata:{}});await oldDelete.click();assert.equal(effects.length,beforeStale);assert(status.textContent.includes('Kontekst modelu zmienił'));
  checks.push('stale_model_action_cannot_mutate_a_colliding_id_in_another_perspective');
  currentScene();let release;staleResponse={promise:new Promise(resolve=>release=resolve)};win.LionModelingActions.openContext({type:'artifact',id:'a'},1275,797);const oldHost=menu();staleResponse=null;host=await openAt({type:'artifact',id:'b'},1275,797);release();await settle();assert(!oldHost.isConnected);assert.equal(menu(),host);const describe=action('core:core.describe');await describe.click();assert.equal(calls.at(-1).body.artifact_id,'b');
  checks.push('late_provider_response_cannot_replace_another_artifact_context');
  currentScene();mockPanelHeight=220;host=await openAt({type:'artifact',id:'a'},1275,797);const topBefore=Number.parseFloat(host.style.top);mockPanelHeight=1200;const observer=observerInstances.at(-1);assert(observer&&observer.targets.includes(host));observer.callback();assertInViewport(host);assert(Number.parseFloat(host.style.top)<topBefore);mockPanelHeight=350;
  checks.push('asynchronous_panel_growth_repositions_with_current_viewport_bounds');
  win.visualViewport.width=360;win.visualViewport.height=400;win.visualViewport.offsetLeft=23;win.visualViewport.offsetTop=41;for(const callback of viewportEvents.resize||[])callback();assertInViewport(host);await document.fire('pointerdown',{target:canvas,button:0});assert(!menu());assert(observer.disconnected);
  checks.push('visual_viewport_resize_and_outside_click_preserve_bounds_and_release_observer');
  win.visualViewport.width=1280;win.visualViewport.height=800;win.visualViewport.offsetLeft=0;win.visualViewport.offsetTop=0;currentScene();canvas.focus();await document.fire('keydown',{key:'ContextMenu',target:canvas,preventDefault(){this.defaultPrevented=true;}});assert(menu());assert(menu().querySelector('.ma-caption').textContent.includes('Previously selected B'));await nav('close').click();assert(!menu());assert(document.activeElement===canvas);
  checks.push('keyboard_context_key_and_explicit_close_restore_scene_focus');
  assert.equal(JSON.stringify(operator),operatorPin);
  clearTimeout(completionGuard);console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_GEOMETRY_AND_STRICT_DOM_NOT_NATIVE_BROWSER',checks,placement_cases:placementCases,api_calls:calls.length}));
})().catch(error=>{clearTimeout(completionGuard);console.error(error.stack||String(error));process.exitCode=1;});
