/* Exercise production communication UI with isolated HTTP doubles and a strict DOM.
 * This checks state transitions and mounted controls, not browser rendering or SaaS. */
const fs=require('fs'), vm=require('vm'), path=require('path'), assert=require('assert');
const root=path.resolve(__dirname,'../..');
class Element {
 constructor(tag='div'){Object.assign(this,{tagName:tag.toUpperCase(),children:[],listeners:{},attrs:{},dataset:{},parentElement:null,_text:'',_class:'',_value:'',disabled:false,hidden:false,inert:false,open:false,scrollHeight:100,scrollTop:0,clientHeight:100});this.classList={add:(v)=>{this._class+=' '+v},remove:v=>{this._class=this._class.split(' ').filter(x=>x!==v).join(' ')},toggle:(v,force)=>{const s=new Set(this._class.split(' ').filter(Boolean));if(force??!s.has(v))s.add(v);else s.delete(v);this._class=[...s].join(' ')}};}
 get className(){return this._class} set className(v){this._class=String(v)}
 get textContent(){return this._text+this.children.map(n=>n.textContent).join('')}set textContent(v){this._text=String(v);this.children=[]}
 get value(){if(this.tagName==='SELECT'){const options=this.children.filter(n=>n.tagName==='OPTION');return this._value||options.find(n=>'selected'in n.attrs)?.value||options[0]?.value||''}return this._value}set value(v){this._value=String(v)}
 get isConnected(){let n=this;while(n){if(n===body)return true;n=n.parentElement}return false}
 before(node){const parent=this.parentElement,index=parent.children.indexOf(this);node.parentElement=parent;parent.children.splice(index,0,node);}
 append(...children){for(const c of children){const n=c instanceof Element?c:new Text(String(c));if(n.parentElement)n.parentElement.children=n.parentElement.children.filter(x=>x!==n);n.parentElement=this;this.children.push(n)}}
 replaceChildren(...children){this.children.forEach(n=>n.parentElement=null);this.children=[];this._text='';this.append(...children)}
 setAttribute(k,v){this.attrs[k]=String(v);if(k==='id')this.id=String(v);if(k.startsWith('data-'))this.dataset[k.slice(5).replace(/-([a-z])/g,(_,x)=>x.toUpperCase())]=String(v)}
 addEventListener(k,fn){(this.listeners[k]??=[]).push(fn)}
 async fire(k,e={}){for(const fn of this.listeners[k]||[])await fn({target:this,preventDefault(){},stopImmediatePropagation(){},...e});await settle()}
 async click(){if(!this.disabled&&!this.closest('[inert]'))await this.fire('click')}
 closest(selector){let n=this;while(n){if(selector==='[hidden]'&&n.hidden||selector==='[inert]'&&n.inert)return n;n=n.parentElement}return null}
 querySelectorAll(selector){const out=[],selectors=selector.split(',');const matches=n=>selectors.some(s=>s.startsWith('#')?n.id===s.slice(1):s.startsWith('.')?n.className.split(' ').includes(s.slice(1)):n.tagName.toLowerCase()===s);const walk=n=>{for(const c of n.children){if(matches(c))out.push(c);walk(c)}};walk(this);return out}
 querySelector(s){return this.querySelectorAll(s)[0]||null}
 showModal(){this.open=true}close(){this.open=false}reportValidity(){return !this.validityError}setCustomValidity(v){this.validityError=v}remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(n=>n!==this)}
}
class Text extends Element{constructor(t){super('#text');this._text=t}}
const body=new Element('body'),openButton=new Element('button'),host=new Element('main');openButton.id='communication-devices-button';body.append(openButton,host);
const document={body,createElement:t=>new Element(t),createTextNode:t=>new Text(t),querySelector:s=>body.querySelector(s)};
const pin=r=>({id:r.id,revision:r.revision,digest:r.digest});
const record=(kind,id,data,revision=1)=>({kind,id,name:id,revision,digest:id+'-'+revision,status:'ACTIVE',data});
const contract=record('CONTRACT','contract',{input_schema:{type:'object',properties:{message:{type:'string'}},required:['message']}});
const binding=record('BINDING','binding',{device:{id:'device'},contract:pin(contract)});
const func=record('FUNCTION','function',{binding:pin(binding),defaults:{message:'default'},deck:true});
const device=record('DEVICE','device',{driver:'JSON_MAP'});
const session=id=>({id,name:'Conversation '+id,function:pin(func),binding:pin(binding),binding_epoch:1,status:'ACTIVE',participants:[{id:'drone:1',name:'Dron'}],created_at:'2026-10-19T08:00:00Z'});
let serial=0,failExecute=false,heldTimeline=null,holdCatalog=null;
const catalog={records:[device,binding,contract,func],sessions:[session('A'),session('B')],runtime:{state:'READY'},bridges:[],registry_pending:0};
const clone=x=>structuredClone(x),calls=[];
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return{promise,resolve,reject}}
const api=async(p,args)=>{calls.push({path:p,args:clone(args)});const u=new URL(p,'http://localhost'),op=u.pathname.slice('/api/devices/'.length);if(op==='catalog'){if(holdCatalog){const held=holdCatalog;holdCatalog=null;return held.promise}return clone(catalog)}if(op==='record'){const r=catalog.records.find(r=>r.kind===u.searchParams.get('kind')&&r.id===u.searchParams.get('id'));assert(r,'Unknown record');assert.equal(+u.searchParams.get('revision'),r.revision);return clone(r)}if(op==='session/create'){const s=session(args.session_id);catalog.sessions.push(s);return clone(s)}if(op==='session')return session(u.searchParams.get('id'));if(op==='timeline'){const id=u.searchParams.get('session_id');if(heldTimeline?.id===id){const held=heldTimeline;heldTimeline=null;return held.promise}return{session:session(id),items:[],total:0,offset:0}}if(op==='plan')return{id:args.request_id,plan_digest:'plan-'+(++serial),binding:pin(binding),state:'PLANNED',input:args.input};if(op==='execute'){if(failExecute)throw Error('SIMULATED_CONNECTION_FAILURE');return{state:'COMPLETED'}}throw Error('Unexpected API '+p)};
const intervals=new Map();let intervalId=0;
let scene,operator,dirty=false;const analyses=[],listeners={};
const window={LionStudio:{apiWorkbench:api,getSceneContext:()=>clone(scene),get state(){return{project:clone(operator||scene?.project),selection:clone(scene?.selection),dirty,sourceRoot:'C:/studio'};}},LionFunctionalSpaces:{analyzeArtifact:async context=>{analyses.push(clone(context));return true;}},addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),dispatchEvent:event=>(listeners[event.type]||[]).forEach(fn=>fn(event))};
const ctx=vm.createContext({document,window,Node:Element,structuredClone,URL,URLSearchParams,crypto:{randomUUID:()=>String(++serial)},confirm:()=>true,CustomEvent:class{constructor(t,options={}){this.type=t;this.detail=options.detail}},Event:class{constructor(t,options={}){this.type=t;this.detail=options.detail}},setTimeout,clearTimeout,setInterval:fn=>{intervals.set(++intervalId,fn);return intervalId},clearInterval:id=>intervals.delete(id),console});
const execute=code=>vm.runInContext(code,ctx);const checks=[];
const mark=x=>checks.push(x);
async function settle(){for(let i=0;i<60;i++)await Promise.resolve()}
function q(s){const n=body.querySelector(s);assert(n,'Missing '+s);return n}
(async()=>{
 const artifact=(id,name,revision=3)=>({id,name,revision,kind:'component',metadata:{artifact_registry:{artifact_id:'canonical:'+id,revision,digest:'digest:'+id},source_workspace:{source_root:'C:/studio',path:id+'.py',sha256:id}},parent_id:null});
 const a=artifact('a','Mechanizm A'),b=artifact('b','Mechanizm B'),project={project_id:'project:1',revision:4,metadata:{},artifacts:[a,b],relations:[]};
 const setScene=(record,projectValue=project)=>{scene={project:clone(projectValue),selection:record?{type:'artifact',id:record.id}:null,transient:false};};
 setScene(a);
 const scoped=record('BINDING','bound-a',{...binding.data,scope:{kind:'PROJECT',source:'REGISTRY',id:'canonical:a',root_id:'canonical:a',revision:3}});
 const related=record('FUNCTION','function-a',{binding:pin(scoped),defaults:{},deck:true});
 const unrelated=record('FUNCTION','function-global',{binding:pin(binding),defaults:{},deck:true});
 const stale=record('FUNCTION','function-old-pin',{binding:{...pin(scoped),revision:2},defaults:{},deck:true});
 catalog.records.push(scoped,related,unrelated,stale);
 execute(fs.readFileSync(path.join(root,'src/lion_studio/web/communication-devices.js'),'utf8'));
 const pendingCatalog=deferred();holdCatalog=pendingCatalog;
 const opening=window.LionCommunication.open();await settle();
 assert(q('#cm-body').textContent.includes('odczyt konfiguracji'));
 assert(q('#cm-status').textContent.includes('W toku'));
 pendingCatalog.resolve(clone(catalog));await opening;
 mark('delayed_catalog_has_visible_preparation_state');
 await openButton.click();assert.equal(window.LionCommunication.state.tab,'FUNCTION');assert.equal(window.LionCommunication.state.context.artifact_id,'canonical:a');assert(q('#cm-context').textContent.includes('Mechanizm A'));assert(q('#cm-artifact-analysis'));assert(q('#cm-body').querySelectorAll('button').some(n=>n.attrs['data-record']==='function-a'));assert(!q('#cm-body').querySelectorAll('button').some(n=>['function-global','function-old-pin'].includes(n.attrs['data-record'])));const createButton=q('#cm-body').querySelectorAll('button').find(node=>node.textContent==='＋ Nowy');await createButton.click();assert.equal(execute('S.editor.data.binding.id'),'bound-a');mark('backend_opens_artifact_functions_and_only_exact_matching_binding_pins');
 await q('#cm-tabs').children.find(n=>n.dataset.tab==='CONTRACT').click();assert.equal(window.LionCommunication.state.context.artifact_id,'canonical:a');assert(q('#cm-context').textContent.includes('Mechanizm A'));await q('#cm-tabs').children.find(n=>n.dataset.tab==='FUNCTION').click();mark('selected_artifact_context_survives_every_backend_tab');
 const filter=q('#cm-function-filter');filter.value='ALL';await filter.fire('change');assert(q('#cm-body').querySelectorAll('button').some(n=>n.attrs['data-record']==='function-global'));assert.equal(window.LionCommunication.state.context.artifact_id,'canonical:a');mark('global_function_list_is_explicit_and_keeps_pointed_artifact');
 await q('#cm-artifact-analysis').click();assert.equal(analyses.at(-1).artifact_id,'canonical:a');assert.equal(analyses.at(-1).record.id,'a');assert.equal(analyses.at(-1).subject.ref.id,'a');assert(!q('#communication-devices').open);mark('analysis_handoff_uses_frozen_artifact_identity_without_message_or_bind_creation');
 const held=deferred();holdCatalog=held;const pending=window.LionCommunication.open();await settle();setScene(b);held.resolve(clone(catalog));await pending;assert.equal(window.LionCommunication.state.context.object_id,'a');assert(q('#cm-context').textContent.includes('Scena ma inne zaznaczenie'));await q('#cm-use-scene-context').click();assert.equal(window.LionCommunication.state.context.object_id,'b');assert(q('#cm-context').textContent.includes('Mechanizm B'));mark('late_catalog_response_does_not_retarget_analysis_to_a_new_scene_selection');
 q('#communication-devices').close();await openButton.click();assert.equal(window.LionCommunication.state.context.object_id,'b');mark('reopening_backend_captures_the_latest_scene_selection');
 const historical=clone(project);historical.metadata.functional_space={snapshot_id:'snapshot:old',snapshot_digest:'e'.repeat(64)};historical.artifacts[0].metadata.functional_space={artifact_id:'canonical:a',snapshot_id:'snapshot:old',snapshot_digest:'e'.repeat(64)};setScene(a,historical);
 const histBinding=record('BINDING','bound-history',{...binding.data,scope:{kind:'PROJECT',source:'FUNCTIONAL_SNAPSHOT',snapshot_id:'snapshot:old',expected_digest:'e'.repeat(64)}}),wrongBinding=record('BINDING','wrong-history',{...binding.data,scope:{kind:'PROJECT',source:'FUNCTIONAL_SNAPSHOT',snapshot_id:'snapshot:old',expected_digest:'f'.repeat(64)}});
 catalog.records.push(histBinding,wrongBinding,record('FUNCTION','function-history',{binding:pin(histBinding),defaults:{},deck:true}),record('FUNCTION','function-wrong-history',{binding:pin(wrongBinding),defaults:{},deck:true}));
 await window.LionCommunication.open();assert(q('#cm-body').querySelectorAll('button').some(n=>n.attrs['data-record']==='function-history'));assert(!q('#cm-body').querySelectorAll('button').some(n=>n.attrs['data-record']==='function-wrong-history'));await q('#cm-artifact-binding').click();assert.equal(window.LionCommunication.state.tab,'BINDING');const scope=execute('structuredClone(S.editor.data.scope)');assert.equal(scope.source,'FUNCTIONAL_SNAPSHOT');assert.equal(scope.snapshot_id,'snapshot:old');assert.equal(scope.expected_digest,'e'.repeat(64));mark('historical_context_filters_and_bind_draft_preserve_exact_snapshot_digest');
 await window.LionCommunication.revealTab('FUNCTION');await q('#cm-artifact-analysis').click();assert.equal(analyses.at(-1).snapshot_digest,'e'.repeat(64));assert.equal(analyses.at(-1).subject.ref.kind,'FUNCTIONAL_OBJECT');mark('historical_analysis_handoff_never_falls_through_to_live_project');
 const rel={id:'rel:1',name:'Kontrakt A → B',revision:2,source:{artifact_id:'a'},target:{artifact_id:'b'},metadata:{}};scene={project:{...clone(project),relations:[rel]},selection:{type:'relation',id:rel.id},transient:false};await window.LionCommunication.open();assert.equal(window.LionCommunication.state.context.artifact_id,null);assert(!document.querySelector('#cm-artifact-binding'));await q('#cm-analyze-artifact').click();assert(q('#communication-devices').open);await q('#cm-relation-target').click();assert.equal(analyses.at(-1).selection_type,'artifact');assert.equal(analyses.at(-1).object_id,'b');assert.equal(analyses.at(-1).artifact_id,'canonical:b');mark('relation_selection_chooses_an_exact_endpoint_without_masquerading_as_an_artifact');
 setScene(null);await window.LionCommunication.open();assert.equal(window.LionCommunication.state.context,null);assert.equal(window.LionCommunication.state.tab,'BINDING');assert(q('#cm-context').textContent.includes('Konfiguracja całej aplikacji'));mark('no_selection_clears_previous_artifact_instead_of_reusing_stale_context');
 setScene(a);dirty=true;await window.LionCommunication.open();assert(q('#cm-artifact-binding').disabled);await q('#cm-artifact-analysis').click();assert(analyses.at(-1).dirty);assert.equal(analyses.at(-1).subject.context.project.project_id,project.project_id);mark('unsaved_draft_can_be_analyzed_without_binding_to_an_older_saved_project');dirty=false;
 operator={project_id:'operator:other',revision:1,artifacts:[],relations:[],metadata:{}};setScene(b);scene.transient=true;await window.LionCommunication.open();assert.equal(window.LionCommunication.state.context.object_id,'b');assert.equal(window.LionCommunication.state.context.project_id,'project:1');mark('self_projection_selection_uses_visible_scene_not_underlying_operator_project');
 assert(calls.every(c=>c.path==='/api/devices/catalog'));assert.equal(calls.filter(c=>c.path.includes('execute')||c.path.includes('session/create')).length,0);mark('context_navigation_performs_catalog_reads_only_and_never_sends_saas_messages');
 console.log(JSON.stringify({status:'PASS',qualification:'STRICT_DOM_SURROGATE_NOT_BROWSER_OR_LIVE_SAAS',checks,api_calls:calls.length}));
})().catch(error=>{console.error(error);process.exitCode=1;});
