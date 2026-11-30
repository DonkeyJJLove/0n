const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Element {
 constructor(tag='div'){Object.assign(this,{tagName:tag.toUpperCase(),children:[],listeners:{},attrs:{},className:'',value:'',disabled:false,hidden:false,readOnly:false,textContent:'',dataset:{},open:false,parentElement:null});this.classList={toggle(){},add(){},remove(){}}}
 append(...children){for(const child of children){const n=child instanceof Element?child:new Text(String(child));n.parentElement=this;this.children.push(n)}}
 replaceChildren(...children){this.children=[];this.append(...children)}
 setAttribute(k,v){this.attrs[k]=String(v);if(k==='id')this.id=String(v);if(['disabled','readonly','checked'].includes(k))this[k==='readonly'?'readOnly':k]=true;if(k.startsWith('data-'))this.dataset[k.slice(5).replace(/-([a-z])/g,(_,x)=>x.toUpperCase())]=String(v)}
 removeAttribute(k){delete this.attrs[k]} addEventListener(k,fn){(this.listeners[k]??=[]).push(fn)}
 async fire(k,e={}){for(const fn of this.listeners[k]||[])await fn({target:this,preventDefault(){},stopImmediatePropagation(){},...e});await settle()}
 async click(){if(!this.disabled)await this.fire('click')}
 focus(){} remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(n=>n!==this)} showModal(){this.open=true}close(){this.open=false;this.fire('close')}
 querySelectorAll(s){const m=n=>s.startsWith('#')?n.id===s.slice(1):s.startsWith('.')?n.className.split(' ').includes(s.slice(1)):['[role="tab"]','[role=tab]'].includes(s)?n.attrs.role==='tab':false,r=[];const w=n=>{for(const x of n.children){if(m(x))r.push(x);w(x)}};w(this);return r} querySelector(s){return this.querySelectorAll(s)[0]||null}
}
Object.defineProperty(Element.prototype, 'list', {get(){ return null; }, configurable:true});
class Text extends Element{constructor(s){super('#text');this.textContent=s}}
const body=new Element('body'),launcher=new Element('button');launcher.id='architecture-workbench-button';body.append(launcher);
const document={body,createElement:t=>new Element(t),createTextNode:s=>new Text(s),querySelector:s=>body.querySelector(s)};

let catalog={catalog_id:'c',name:'Model',revision:1,node_count:1,relation_count:0,repository_count:0,kinds:{application:1},layers:[],repositories:[],coverage:{status:'TEST'},archived:false};
const calls=[];let failArchive=false;
const client=async(path,body)=>{calls.push({path,body});const u=new URL(path,'http://127.0.0.1'),op=u.pathname.split('/').at(-1);
 if(op==='catalogs')return {catalogs:catalog.archived&&!u.searchParams.has('include_archived')?[]:[{...catalog}]};
 if(op==='query')return {items:[{id:'root',name:'App',kind:'application',child_count:0}],total:1};
 if(op==='node')return {node:{id:'root',name:'App',kind:'application',layer_ids:[],metadata:{}},ancestors:[],incoming:[],outgoing:[]};
 if(op==='catalog')return {...catalog,nodes:[],relations:[],processes:[]};
 if(op==='history')return {history:[{revision:1,created_at:'now',reason:'fixture',sha256:'abc'},{revision:catalog.revision,created_at:'now',reason:'archive',sha256:'def'}]};
 if(['archive','restore-archive'].includes(op)){if(failArchive)throw Error('CONFLICT');assert.equal(body.expected_revision,catalog.revision);catalog={...catalog,archived:op==='archive',revision:catalog.revision+1};return {...catalog};}
 throw Error('Unexpected API '+op);
};
const win={LionStudio:{apiWorkbench:client},confirm:()=>true};
const ctx=vm.createContext({document,window:win,Node:Element,structuredClone,URL,URLSearchParams,Blob,setTimeout,clearTimeout,console});
vm.runInContext("'use strict';\n"+fs.readFileSync('src/lion_studio/web/workbench.js','utf8'),ctx);
const q=id=>{const n=document.querySelector('#'+id);assert(n,'Missing '+id);return n};
const allText=n=>n.textContent+n.children.map(allText).join('');
async function settle(){for(let i=0;i<30;i++)await Promise.resolve()}
(async()=>{
 await win.LionArchitectureWorkbench.openAt();assert(q('architecture-workbench').open);
 assert(!q('wb-body').children.some(n=>n.tagName==='#TEXT'&&n.textContent==='null'));
 assert(!q('wb-merge-view').disabled);assert.equal(q('wb-include-archived').checked,undefined);
 failArchive=true;await q('wb-catalog-archive').click();assert.equal(catalog.revision,1);assert.equal(q('wb-status').textContent,'CONFLICT');
 failArchive=false;await q('wb-catalog-archive').click();assert.equal(catalog.revision,2);assert(catalog.archived);assert(q('wb-include-archived').checked);assert(q('wb-archived-notice'));assert(q('wb-merge-view').disabled);
 assert(allText(q('wb-catalog')).includes('[ARCHIWUM]'));assert(calls.some(c=>c.path.includes('include_archived=true')));
 await q('wb-catalog-json-button').click();assert(q('wb-catalog-json').readOnly);assert(q('wb-save-catalog-json').disabled);
 await q('wb-catalog-archive').click();assert.equal(catalog.revision,3);assert(!catalog.archived);assert(!q('wb-merge-view').disabled);assert(!document.querySelector('#wb-archived-notice'));
 await q('wb-catalog-archive').click();q('wb-include-archived').checked=false;await q('wb-include-archived').fire('change');assert.equal(win.LionArchitectureWorkbench.state.catalog_id,undefined);assert(q('wb-catalog-archive').disabled);assert(!q('wb-body').children.some(n=>n.tagName==='#TEXT'&&n.textContent==='null'));
 console.log('PASS R8 workbench native-null/coercion/catalog-archive/restore/conflict-preserves-state/read-only-archived/empty-active-list; calls='+calls.length);
})().catch(e=>{console.error(e);process.exitCode=1});
