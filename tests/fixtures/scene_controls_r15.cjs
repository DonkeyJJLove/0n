/* Actual production event handlers in a small DOM surrogate. No native layout claim. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Element{
 constructor(tag='div'){this.tagName=tag.toUpperCase();this.style={};this.children=[];this.dataset={};this.attrs={};this.listeners={};this.value='';this.disabled=false;this.parentElement=null;this.hidden=false;this.textContent='';this.classes=new Set();this.classList={contains:c=>this.classes.has(c),toggle:(c,value)=>{const enabled=value??!this.classes.has(c);enabled?this.classes.add(c):this.classes.delete(c);return enabled;},add:c=>this.classes.add(c),remove:c=>this.classes.delete(c)};}
 get ownerDocument(){return document;}get firstElementChild(){return this.children[0]||null;}
 set className(value){this.classes=new Set(String(value).split(/\s+/));}get className(){return [...this.classes].join(' ');}
 setAttribute(k,v){this.attrs[k]=String(v);if(k==='id')this.id=String(v);if(k==='class')this.className=v;if(k==='value')this.value=String(v);if(k==='checked')this.checked=true;if(k.startsWith('data-'))this.dataset[k.slice(5).replace(/-([a-z])/g,(_,x)=>x.toUpperCase())]=String(v);}
 append(...nodes){for(const node of nodes){this.children.push(node);node.parentElement=this;}}
 replaceChildren(...nodes){this.children=[];this.append(...nodes);}
 set innerHTML(html){const stack=[this],voids=new Set(['INPUT','BR','HR']);this.children=[];for(const match of html.matchAll(/<\/?[a-z][^>]*>|[^<]+/gi)){const token=match[0];if(token.startsWith('</')){stack.pop();continue;}if(!token.startsWith('<')){stack.at(-1).textContent+=token;continue;}const tag=token.match(/^<([\w-]+)/)[1],node=new Element(tag);for(const a of token.matchAll(/([\w-]+)(?:="([^"]*)")?/g)){if(a.index===1)continue;node.setAttribute(a[1],a[2]??'');}stack.at(-1).append(node);if(!voids.has(node.tagName))stack.push(node);}for(const select of this.querySelectorAll('select'))select.value=select.children.find(n=>n.tagName==='OPTION')?.value||'';}
 matches(s){if(s.includes(','))return s.split(',').some(part=>this.matches(part.trim()));if(s.includes(' ')){const [ancestor,last]=s.split(' ');return this.matches(last)&&!!this.parentElement?.closest(ancestor);}if(s.startsWith('#'))return this.id===s.slice(1);if(s.startsWith('.'))return this.classes.has(s.slice(1));if(s.startsWith('[')){const [key,val]=s.slice(1,-1).split('=');return Object.hasOwn(this.attrs,key)&&(val===undefined||this.attrs[key]===val.replace(/['"]/g,''));}return this.tagName===s.toUpperCase();}
 closest(s){return this.matches(s)?this:this.parentElement?.closest(s)||null;}contains(node){return node===this||this.children.some(c=>c.contains(node));}
 querySelectorAll(s){return this.children.flatMap(c=>[...(c.matches(s)?[c]:[]),...c.querySelectorAll(s)]);}querySelector(s){return this.querySelectorAll(s)[0]||null;}
 addEventListener(type,fn){(this.listeners[type]??=[]).push(fn);}focus(){document.activeElement=this;}getBoundingClientRect(){return{width:166,height:600};}
}
const host=new Element(),canvas=new Element('canvas');host.id='canvas-wrap';canvas.id='scene';host.append(canvas);
const document={activeElement:null,getElementById:id=>host.id===id?host:host.querySelector('#'+id),createElement:tag=>new Element(tag),createElementNS:(namespace,tag)=>new Element(tag)};
const winEvents={},calls=[],checks=[];
const operatorProject={project_id:'operator',artifacts:[{id:'operator:a',name:'Operator'}],relations:[{id:'operator:rel',source:{artifact_id:'operator:a'},target:{artifact_id:'operator:a'}}]};
let active={project:{project_id:'self:projection',artifacts:[{id:'canonical:a',name:'A',position:[0,0,0]},{id:'canonical:b',name:'B',position:[1,0,0]},{id:'canonical:c',name:'C',position:[2,0,0]}],relations:[{id:'aggregate:ab',name:'document_link × 2',source:{artifact_id:'canonical:a'},target:{artifact_id:'canonical:b'},metadata:{navigation_aggregate:true,source_relation_count:2,source_relation_ids:['original:1','original:2']}},{id:'loaded:ac',kind:'imports',source:{artifact_id:'canonical:a'},target:{artifact_id:'canonical:c'}}]},selection:{type:'artifact',id:'canonical:a'},transient:true};
const scene={scopeId:null,mode:'orbit',viewMode:'model',yaw:774*Math.PI/180,pitch:-51*Math.PI/180,transformOptions:{axis:'screen'},nodes:new Map([['canonical:a',{position:[0,0,0]}],['canonical:b',{position:[1,0,0]}]]),relations:[],fitted:false,requestDraw(){calls.push('draw');},updateViewport(){},fit(){},setTransformOptions(p){Object.assign(this.transformOptions,p);},setMode(mode){this.mode=mode;},setViewMode(mode,id){const r=active.project.relations.find(r=>r.id===id);if(mode==='relation'&&!r)return false;this.viewMode=mode;this.isolatedRelationId=mode==='relation'?id:null;if(r){this.nodes=new Map([r.source.artifact_id,r.target.artifact_id].map(id=>[id,{position:[0,0,0]}]));}return true;},focusSelection(){calls.push(['focus',this.selection]);return !!this.selection;},selectedRelation(){return active.project.relations.find(r=>r.id===this.selection?.id);}};
scene.relations=[active.project.relations[0]];
const studio={scene,state:{project:operatorProject,selection:{type:'artifact',id:'operator:a'},undoCount:0,redoCount:0},getSceneContext:()=>active,selectRelation(id,opts){assert(active.project.relations.some(r=>r.id===id));calls.push(['select',id,opts]);active.selection={type:'relation',id};scene.selection=active.selection;for(const fn of winEvents['lion:selfselection']||[])fn();return true;}};
const window={LionStudio:studio,addEventListener(type,fn){(winEvents[type]??=[]).push(fn);}};
async function verify(){
const shell=fs.readFileSync('src/lion_studio/web/workspace-shell.js','utf8');
const {setWindowControl}=await import('data:text/javascript;base64,'+Buffer.from(shell).toString('base64'));
const context=vm.createContext({document,window,console,setWindowControl,Option:class extends Element{constructor(label,value){super('option');this.value=value;this.textContent=label;}}});
const source=fs.readFileSync('src/lion_studio/web/scene-controls.js','utf8');
assert(source.startsWith("import {setWindowControl} from './workspace-shell.js';"));
vm.runInContext(source.replace(/^import \{setWindowControl\} from '\.\/workspace-shell\.js';\n/,''),context);
const panel=window.LionSceneControls.panel,q=id=>{const n=panel.querySelector('#'+id);assert(n,'Missing '+id);return n;};
function change(id,value){const target=q(id);target.value=value;for(const fn of panel.listeners.change||[])fn({target});}
 assert(q('cad-relation').children.some(o=>o.value==='aggregate:ab'));assert(!q('cad-relation').children.some(o=>o.value==='operator:rel'));
 assert(q('cad-x').disabled);assert.equal(q('cad-selection').textContent,'A');assert.equal(q('cad-orientation-readout').textContent,'54° / -51°');checks.push('controls_follow_active_projection_instead_of_operator_project');
 change('cad-relation','aggregate:ab');assert.equal(calls.filter(c=>Array.isArray(c)&&c[0]==='select').at(-1)[1],'aggregate:ab');assert.equal(calls.filter(c=>Array.isArray(c)&&c[0]==='select').at(-1)[2].focus,false);assert.equal(scene.viewMode,'model');assert(q('cad-relation-detail').textContent.includes('A → B · 2 relacji źródłowych'));assert(!q('cad-relation-detail').hidden);assert(!calls.some(c=>Array.isArray(c)&&['original:1','original:2'].includes(c[1])));checks.push('dropdown_change_selects_and_highlights_actual_aggregate_without_phantom_members');
 change('cad-relation','loaded:ac');assert.equal(scene.viewMode,'relation');assert.equal(scene.isolatedRelationId,'loaded:ac');assert(scene.nodes.has('canonical:c'));assert.equal(active.selection.id,'loaded:ac');checks.push('loaded_relation_outside_scope_isolates_real_endpoints');
 active={...active,selection:{type:'artifact',id:'canonical:c'}};for(const fn of winEvents['lion:selfselection']||[])fn();assert.equal(q('cad-selection').textContent,'C');
 active={...active,transient:false};for(const fn of winEvents['lion:selfselection']||[])fn();assert(!q('cad-x').disabled);checks.push('self_selection_refreshes_numeric_identity_and_readonly_controls');
 // Exercise the real enter/return handlers and the real Navigator click handler together.
 const app=fs.readFileSync('src/lion_studio/web/app.js','utf8');
 const historyCode=fs.readFileSync('src/lion_studio/web/source-view-history.js','utf8');
 const {SourceViewHistory}=await import('data:text/javascript;base64,'+Buffer.from(historyCode).toString('base64'));
 const sourceHistory=new SourceViewHistory();
 const project={project_id:'draft',metadata:{},artifacts:[{id:'a'},{id:'b',parent_id:'a'},{id:'neighbor'}],relations:[]};
 const live={project,scope:null,sceneTrail:[],expanded:new Set(),dirty:true,undo:['operator edit']};
 let enteredCatalog=null;
 const nav=vm.createContext({state:live,window,scene:{fit(){}},CustomEvent:class{constructor(type){this.type=type;}},
  sourceViewHistory:sourceHistory,selfProjection:null,artifact:id=>live.project.artifacts.find(x=>x.id===id),
  architectureView:()=>live.project.metadata.catalog_view,navigation:()=>live.project.metadata.navigation,
  navigationTarget:a=>a?.id,render(){},clearObjectFilters(){},
  clearSimulation(){calls.push('clear-simulation');},
  navigateArchitecture:async(scope,options)=>{enteredCatalog={scope,options};live.scope=scope;live.project.metadata.navigation={node_id:scope,mode:'git',offset:options?.offset??0,limit:10,context_limit:3};return true;},
  returnSelfProjection(){nav.selfProjection=null;return true;},
  returnSourceView(){const prior=sourceHistory.back(live);if(!prior)return false;Object.assign(live,prior);return true;}
 });
 window.dispatchEvent=e=>{for(const fn of winEvents[e.type]||[])fn(e);};
 vm.runInContext(app.slice(app.indexOf('function enterLocal('),app.indexOf('async function navigateArchitecture(')),nav);
 vm.runInContext(app.slice(app.indexOf('async function enter(id)'),app.indexOf('async function hydrateNavigation(')),nav);
 Object.defineProperty(studio,'sceneReturnLabel',{get:()=>nav.sceneReturnLabel()});
 studio.goBackInScene=()=>nav.goBackInScene();
 const control=q('cad-back'); async function clickBack(){assert.equal(control.disabled,false);for(const cb of panel.listeners.click)await cb({target:control});}
 window.LionSceneControls.refresh();assert.equal(control.disabled,true);
 const countClears=()=>calls.filter(call=>call==='clear-simulation').length;
 const beforeScopes=countClears();
 await nav.enter('a');await nav.enter('b');await nav.enter('neighbor');
 assert.equal(countClears()-beforeScopes,3,'each scope change releases the previous simulation camera');
 nav.enterLocal('neighbor');
 assert.equal(countClears()-beforeScopes,3,'staying in the same scope preserves the camera');
 await clickBack();assert.equal(live.scope,'b','cross-branch entry returns to the previous scope');
 await clickBack();assert.equal(live.scope,'a');await clickBack();assert.equal(live.scope,null);assert.equal(control.disabled,true);
 assert.equal(live.dirty,true);assert.deepEqual(live.undo,['operator edit']);
 const catalog={project_id:'catalog',metadata:{catalog_view:{revision:1,mode:'git'},navigation:{node_id:'page',mode:'git',offset:20,limit:10,context_limit:3}},artifacts:[{id:'page'},{id:'sub'}],relations:[]};
 sourceHistory.enter(live,catalog);Object.assign(live,{project:catalog,scope:'page',sceneTrail:[]});
 await nav.enter('sub');await clickBack();assert.equal(enteredCatalog.scope,'page');assert.equal(enteredCatalog.options.offset,20);
 nav.selfProjection={project:{project_id:'help'}};window.LionSceneControls.refresh();await clickBack();
 assert.equal(nav.selfProjection,null);assert.equal(live.project.project_id,'catalog');assert.equal(sourceHistory.depth,1);
 await clickBack();assert.equal(live.project.project_id,'draft');assert.equal(sourceHistory.depth,0);assert.equal(control.disabled,true);
 sourceHistory.enter(live,catalog);live.project={project_id:'another-project',metadata:{},artifacts:[]};
 window.LionSceneControls.refresh();assert.equal(control.disabled,true);assert.equal(await nav.goBackInScene(),false);
 assert.equal(sourceHistory.depth,1);assert.equal(sourceHistory.hasDirty,true);
 checks.push('navigator_returns_nested_scopes_cross_branch_catalog_page_and_project_without_consuming_stale_history');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_EVENT_HANDLERS_WITH_DOM_SURROGATE',checks}));
}
verify().catch(error=>{console.error(error);process.exitCode=1;});
