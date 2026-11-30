/* Exercise production communication UI with isolated HTTP doubles and a strict DOM.
 * This checks state transitions and mounted controls, not browser rendering or SaaS. */
const fs=require('fs'), vm=require('vm'), path=require('path'), assert=require('assert');
const config=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const root=path.resolve(__dirname,'../..');
class Element {
 constructor(tag='div'){Object.assign(this,{tagName:tag.toUpperCase(),children:[],listeners:{},attrs:{},dataset:{},parentElement:null,_text:'',_class:'',_value:'',disabled:false,hidden:false,inert:false,open:false,scrollHeight:100,scrollTop:0,clientHeight:100});this.classList={add:(v)=>{this._class+=' '+v},toggle:(v,force)=>{const s=new Set(this._class.split(' ').filter(Boolean));if(force??!s.has(v))s.add(v);else s.delete(v);this._class=[...s].join(' ')}};}
 get className(){return this._class} set className(v){this._class=String(v)}
 get textContent(){return this._text+this.children.map(n=>n.textContent).join('')}set textContent(v){this._text=String(v);this.children=[]}
 get value(){if(this.tagName==='SELECT'){const options=this.children.filter(n=>n.tagName==='OPTION');return this._value||options.find(n=>'selected'in n.attrs)?.value||options[0]?.value||''}return this._value}set value(v){this._value=String(v)}
 get isConnected(){let n=this;while(n){if(n===body)return true;n=n.parentElement}return false}
 append(...children){for(const c of children){const n=c instanceof Element?c:new Text(String(c));n.parentElement=this;this.children.push(n)}}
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
const functionalButton=new Element('button'),navigation=new Element('section');functionalButton.id='functional-spaces-button';navigation.id='functional-space-navigation';body.append(functionalButton,navigation);
Element.prototype.getAttribute=function(k){return this.attrs[k]??null;};Element.prototype.removeAttribute=function(k){delete this.attrs[k];};Element.prototype.focus=function(){document.activeElement=this;};
const document={body,createElement:t=>new Element(t),createTextNode:t=>new Text(t),querySelector:s=>body.querySelector(s)};

const calls=[],checks=[],storage={},listeners={};let scene=structuredClone(config.scene),dirty=false,serial=0;
const api=async(url,args)=>{calls.push({url,args:structuredClone(args)});const response=await fetch(config.url+url,args===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Lion-Token':config.token},body:JSON.stringify(args)});const result=await response.json();if(!response.ok)throw Error(result.error||response.status);return result;};
const window={LionStudio:{apiWorkbench:api,getSceneContext:()=>structuredClone(scene),get state(){return{project:structuredClone(scene.project),selection:structuredClone(scene.selection),dirty,sourceRoot:config.source_root};}},addEventListener:(type,fn)=>(listeners[type]??=[]).push(fn),dispatchEvent:event=>(listeners[event.type]||[]).forEach(fn=>fn(event)),confirm:()=>true};
const context=vm.createContext({document,window,Node:Element,structuredClone,URL,URLSearchParams,crypto:{randomUUID:()=>String(++serial)},localStorage:{getItem:key=>storage[key]??null,setItem:(key,value)=>storage[key]=value},CustomEvent:class{constructor(type,{detail}={}){this.type=type;this.detail=detail;}},Event:class{constructor(type){this.type=type;}},confirm:()=>true,setTimeout,clearTimeout,console});
async function settle(){for(let i=0;i<20;i++)await Promise.resolve();}
function q(selector){const node=document.querySelector(selector);assert(node,'Missing '+selector);return node;}
async function waitBusy(){for(let i=0;i<200;i++){if(!window.LionCommunication?.state.busy&&!window.LionFunctionalSpaces?.state.busy){await settle();return;}await new Promise(resolve=>setTimeout(resolve,10));}throw Error('UI stayed busy');}
(async()=>{
 for(const name of ['communication-devices.js','functional-spaces.js'])vm.runInContext('(()=>{'+fs.readFileSync(path.join(root,'src/lion_studio/web',name),'utf8')+'})()',context);
 await window.LionCommunication.open();assert.equal(window.LionCommunication.state.tab,'FUNCTION');await q('#cm-artifact-analysis').click();await waitBusy();
 let state=window.LionFunctionalSpaces.state;assert.equal(state.selectedArtifactId,config.artifact_id);assert.equal(state.artifactDetail.source.currentness,'SOURCE_CHANGED');assert.equal(state.artifactDetail.source.symbols[0].name,'after_change');assert(q('#fs-artifact-context').textContent.includes(config.name));assert.equal(state.descriptionDraft.present,'Rzeczywista rola');checks.push('scene_to_backend_to_real_catalog_resolve_and_live_ast_analysis');
 await q('#fs-tab-future').click();assert.equal(q('#fs-description-future').value,'Następna realizacja');assert.equal(window.LionFunctionalSpaces.state.selectedArtifactId,config.artifact_id);await q('#fs-tab-triggers').click();assert.equal(window.LionFunctionalSpaces.state.selectedArtifactId,config.artifact_id);checks.push('real_authored_profile_and_compatibility_routes_keep_artifact_context');
 q('#functional-spaces').close();scene=structuredClone(config.historical_scene);await window.LionCommunication.open();await q('#cm-artifact-analysis').click();await waitBusy();state=window.LionFunctionalSpaces.state;assert.equal(state.artifactContext.snapshot_id,config.snapshot_id);assert.equal(state.artifactDetail.source.currentness,'PINNED_SNAPSHOT');assert.equal(state.artifactDetail.source.symbols[0].name,'before_change');assert.equal(state.artifactDetail.context.snapshot_digest,config.snapshot_digest);checks.push('historical_backend_handoff_reads_real_frozen_bytes_instead_of_live_file');
 q('#functional-spaces').close();scene=structuredClone(config.scene);scene.project.artifacts[0].description='Opis szkicu operatora';dirty=true;await window.LionCommunication.open();await q('#cm-artifact-analysis').click();await waitBusy();state=window.LionFunctionalSpaces.state;assert.equal(state.artifactDetail.context.currentness,'CLIENT_DRAFT_NOT_PERSISTED');assert.equal(state.artifactDetail.summary.present,'Opis szkicu operatora');assert.equal(state.artifactDetail.profile.revision,0);checks.push('unsaved_scene_frame_is_analyzed_read_only_without_saved_identity_substitution');
 assert(calls.filter(call=>call.url.includes('/api/functional-spaces/catalog.resolve')).every(call=>{const args=call.args;return args.artifact_id?!args.project_id&&!args.object_id:Boolean(args.project_id&&args.object_id);}));assert(!calls.some(call=>call.url.includes('/api/devices/execute')||call.url.includes('/api/devices/session/create')));checks.push('real_http_contracts_use_one_resolution_mode_and_never_send_messages');
 console.log(JSON.stringify({status:'PASS',qualification:'STRICT_DOM_WITH_REAL_HTTP_AND_SQLITE_NOT_BROWSER_OR_SAAS',checks,api_calls:calls.length}));
})().catch(error=>{console.error(error);console.error(JSON.stringify({requests:calls.map(call=>call.url),artifact_id:window.LionFunctionalSpaces?.state.selectedArtifactId,currentness:window.LionFunctionalSpaces?.state.artifactDetail?.context?.currentness}));process.exitCode=1;});
