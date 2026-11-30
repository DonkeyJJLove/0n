/* This strict DOM surrogate verifies production workflows and getter semantics.
 * It deliberately makes no browser rendering claim. */
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'../..');
class Element {
 constructor(tag='div') { Object.assign(this,{tagName:tag.toUpperCase(),children:[],listeners:{},attrs:{},value:'',disabled:false,hidden:false,readOnly:false,dataset:{},open:false,parentElement:null,style:{setProperty(k,v){this[k]=String(v)},getPropertyValue(k){return this[k]||''}},clientHeight:200,clientWidth:600,scrollTop:0,scrollLeft:0,selectionStart:0,selectionEnd:0,_text:'',_class:''}); this.classList={add:(...v)=>{const s=new Set(this._class.split(' ').filter(Boolean));v.forEach(x=>s.add(x));this._class=[...s].join(' ')},remove:(...v)=>{this._class=this._class.split(' ').filter(x=>!v.includes(x)).join(' ')},toggle:(v,force)=>{const has=this._class.split(' ').includes(v),next=force??!has;if(next)this.classList.add(v);else this.classList.remove(v);return next},contains:v=>this._class.split(' ').includes(v)}; }
 get value(){return this._value||''} set value(v){this._value=String(v);this.selectionStart=this.selectionEnd=this._value.length} get scrollHeight(){return Math.max(this.clientHeight,this.value.split('\n').length*18+24)} get scrollWidth(){return this.clientWidth} get className(){return this._class} set className(v){this._class=String(v)}
 get textContent(){return this._text+this.children.map(n=>n.textContent).join('')} set textContent(v){this._text=String(v);this.children=[]}
 get list(){return null} set list(v){throw TypeError('input.list is read-only')}
 append(...children){for(const child of children){const node=child instanceof Element?child:new Text(String(child));node.parentElement=this;this.children.push(node)}}
 prepend(...children){for(const child of [...children].reverse()){child.parentElement=this;this.children.unshift(child)}}
 replaceChildren(...children){this.children=[];this._text='';this.append(...children)}
 setAttribute(k,v){this.attrs[k]=String(v);if(k==='id')this.id=String(v);if(k.startsWith('data-'))this.dataset[k.slice(5).replace(/-([a-z])/g,(_,x)=>x.toUpperCase())]=String(v)}
 getAttribute(k){return this.attrs[k]??null} hasAttribute(k){return k in this.attrs} removeAttribute(k){delete this.attrs[k]}removeEventListener(k,fn){this.listeners[k]=(this.listeners[k]||[]).filter(x=>x!==fn);if(this.captureListeners)this.captureListeners[k]=(this.captureListeners[k]||[]).filter(x=>x!==fn)} addEventListener(k,fn,options={}){const capture=typeof options==='boolean'?options:Boolean(options.capture);const registry=capture?(this.captureListeners??={}):this.listeners;(registry[k]??=[]).push(fn)}
 async fire(k,e={}){const path=[];for(let current=this;current;current=current.parentElement)path.push(current);if(path.includes(body))path.push(document);let stopped=false,immediate=false;const event={target:this,defaultPrevented:false,preventDefault(){this.defaultPrevented=true},stopPropagation(){stopped=true},stopImmediatePropagation(){stopped=true;immediate=true},...e};for(const current of [...path].reverse()){event.currentTarget=current;for(const fn of current.captureListeners?.[k]||[]){await fn(event);if(immediate)break}if(stopped)break}if(!stopped)for(const current of path){event.currentTarget=current;for(const fn of current.listeners?.[k]||[]){await fn(event);if(immediate)break}if(stopped)break}await settle();return event}
 async click(){if(!this.disabled)await this.fire('click')}
 select(){this.setSelectionRange(0,this.value.length)} focus(){document.activeElement=this}setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b}setRangeText(replacement,start,end,mode='preserve'){this.value=this.value.slice(0,start)+replacement+this.value.slice(end);if(mode==='select')this.setSelectionRange(start,start+replacement.length);else this.setSelectionRange(start+replacement.length,start+replacement.length)} scrollTo(options,y){if(typeof options==='object'){this.scrollTop=options.top??this.scrollTop;this.scrollLeft=options.left??this.scrollLeft}else{this.scrollLeft=options;this.scrollTop=y}} remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(n=>n!==this)}showModal(){this.open=true}close(){this.open=false}scrollIntoView(){}getBoundingClientRect(){return {top:10,right:240,width:230,height:200}}
 contains(target){return this===target||this.children.some(n=>n.contains(target))} closest(selector){return this.matches(selector)?this:this.parentElement?.closest(selector)||null} matches(selector){return matchesSelector(this,selector)}
 querySelectorAll(selector){const out=[];const walk=n=>{for(const child of n.children){if(matchesSelector(child,selector))out.push(child);walk(child)}};walk(this);return out}querySelector(s){return this.querySelectorAll(s)[0]||null}
}
function matchesSelector(node, selector){
 if(selector.includes(','))return selector.split(',').some(s=>matchesSelector(node,s.trim()));
 let test=selector.trim();
 if(test.includes('>')){const parts=test.split('>').map(s=>s.trim());return matchesSelector(node,parts.at(-1))&&node.parentElement&&matchesSelector(node.parentElement,parts.slice(0,-1).join('>'));}
 if(test.includes(' ')){const parts=test.split(/\s+/),last=parts.pop();let parent=node.parentElement;if(!matchesSelector(node,last))return false;while(parent){if(matchesSelector(parent,parts.join(' ')))return true;parent=parent.parentElement;}return false;}
 if(test.endsWith(':not(:disabled)')){if(node.disabled)return false;test=test.slice(0,-16);}
 if(test==='*')return true;
 const tag=test.match(/^[a-z][a-z\d-]*/i)?.[0];if(tag&&node.tagName!==tag.toUpperCase())return false;
 for(const id of test.matchAll(/#([\w-]+)/g))if(node.id!==id[1])return false;
 for(const cls of test.matchAll(/\.([\w-]+)/g))if(!node.classList.contains(cls[1]))return false;
 for(const attr of test.matchAll(/\[([\w-]+)(?:=['"]?([^\]'"=]+)['"]?)?\]/g)){
  const key=attr[1],actual=key==='id'?node.id:key.startsWith('data-')?node.dataset[key.slice(5).replace(/-([a-z])/g,(_,x)=>x.toUpperCase())]:node.attrs[key];
  if(actual===undefined)return false;if(attr[2]!==undefined&&String(actual)!==attr[2])return false;
 }
 return true;
}
class Text extends Element{constructor(text){super('#text');this._text=text}}
const body=new Element('body'),sidebar=new Element('aside');sidebar.id='sidebar';body.append(sidebar);const oldChildren=[];for(const id of ['heading','filters','tree','footer']){const n=new Element('div');n.id=id;sidebar.append(n);oldChildren.push(n)}
const document={body,activeElement:null,createElement:tag=>new Element(tag),createElementNS:(_,tag)=>new Element(tag),createTextNode:s=>new Text(s),querySelector:s=>body.querySelector(s),querySelectorAll:s=>body.querySelectorAll(s),listeners:{},removeEventListener(k,fn){this.listeners[k]=(this.listeners[k]||[]).filter(x=>x!==fn)},addEventListener(k,fn){(this.listeners[k]??=[]).push(fn)}};
let text='def hello():\n    return 1\n',deleted=false,conflict=false;const calls=[],scenes=[],events=[];
const file=()=>({path:'src/a.py',kind:'file',text,bytes:text.length,sha256:'sha-'+text,readonly:false,symbols:[{name:'hello',qualified_name:'hello',kind:'function',line:1,start_line:1,end_line:2}],imports:[],calls:[{name:'other'}],sections:[],diagnostics:[]});
let lastPlan,lastBefore;
const api=async(path,args)=>{calls.push({path,args});const url=new URL(path,'http://localhost'),op=url.pathname.split('/').at(-1),p=args?.path??url.searchParams.get('path')??'';if(op==='info')return{source_root:'C:\\Studio',scope:'SOURCE_ROOT'};if(op==='list')return{path:p,items:p===''?[{name:'src',path:'src',kind:'directory',readonly:false}]:[{name:'a.py',path:'src/a.py',kind:'file',readonly:false},{name:'.git',path:'src/.git',kind:'directory',readonly:true,reason:'PROTECTED_GIT'}],total:p===''?1:2,tree_digest:'tree-sha'};if(op==='read'){if(p==='src')return{path:p,kind:'directory',tree_digest:'tree-sha',manifest:[{path:'src/a.py'}],readonly:false};if(deleted)throw Error('SOURCE_NOT_FOUND');return file()};if(op==='analyze'&&p==='protected.py')return{...file(),path:p,readonly:true,reason:'PROTECTED_TEST'};if(op==='analyze')return{...file(),project:{project_id:'source',artifacts:[],relations:[]}};if(op==='plan'){if(conflict)throw Error('SOURCE_CHANGED');lastBefore=text;lastPlan={plan_id:'p1',plan_digest:'pd1',kind:args.kind,path:p,preview:{files:[{path:p,before_sha256:args.expected_sha256,after_sha256:args.kind.startsWith('delete')?null:'after'}],diff:'-old\n+new'},impact:{qualification:'STATIC_CANDIDATES',items:[]}};lastPlan.content=args.content;return lastPlan};if(op==='execute'){if(lastPlan.kind==='replace_text')text=lastPlan.content;else deleted=true;return{receipt_id:'r1',receipt_digest:'rd1',status:'APPLIED',path:lastPlan.path}};if(op==='restore'){text=lastBefore;deleted=false;return{receipt_id:'r2',receipt_digest:'rd2',status:'RESTORED',path:'src/a.py'}};if(op==='plans')return{items:lastPlan?[lastPlan]:[]};if(op==='receipts')return{items:[]};throw Error('Unexpected '+op)};
const window={LionStudio:{apiWorkbench:api,revealSourceArtifact:async result=>{assert(!document.querySelector('#source-file-dialog').open);scenes.push(result);return true}},confirm:()=>true,innerWidth:1000,innerHeight:700,addEventListener(){},dispatchEvent:event=>events.push(event)};
const ctx=vm.createContext({document,window,Node:Element,structuredClone,URL,URLSearchParams,setTimeout,clearTimeout,console,CustomEvent:class{constructor(type,opts){this.type=type;this.detail=opts.detail}},getComputedStyle:()=>({lineHeight:'18px',paddingTop:'12px',paddingBottom:'12px',fontSize:'12px',fontFamily:'monospace',font:'12px/18px monospace',borderTopWidth:'0px'}),requestAnimationFrame:fn=>{fn();return 1},cancelAnimationFrame(){},ResizeObserver:class{constructor(fn){this.callback=fn}observe(){}disconnect(){}},MutationObserver:class{observe(){}disconnect(){}}});
const browserModules=new Map();
function loadBrowserModule(relative){
 const filename=path.resolve(root,'src/lion_studio/web',relative);
 if(browserModules.has(filename))return browserModules.get(filename);
 let code=fs.readFileSync(filename,'utf8');const exported=[];
 code=code.replace(/^import\s+\{([^}]+)\}\s+from\s+['"]([^'"]+)['"];?\s*$/gm,(_,names,source)=>`const {${names}} = __loadBrowserModule(${JSON.stringify(source)});`);
 code=code.replace(/\bexport\s+(function|const|let|class)\s+([\w$]+)/g,(_,type,name)=>{exported.push(name);return `${type} ${name}`});
 code=code.replace(/\bexport\s*\{([^}]+)\};?/g,(_,names)=>{exported.push(...names.split(',').map(s=>s.trim()));return ''});
 const result=vm.runInContext(`(()=>{${code}\n;return {${exported.join(',')}}})()`,ctx,{filename});browserModules.set(filename,result);return result;
}
ctx.__loadBrowserModule=loadBrowserModule;
let explorerCode=fs.readFileSync(path.join(root,'src/lion_studio/web/source-explorer.js'),'utf8');
explorerCode=explorerCode.replace(/^import\s+\{([^}]+)\}\s+from\s+['"]([^'"]+)['"];?\s*$/gm,(_,names,source)=>`const {${names}} = __loadBrowserModule(${JSON.stringify(source)});`);
vm.runInContext(explorerCode,ctx);
const q=id=>{const n=document.querySelector('#'+id);assert(n,'Missing '+id);return n};
async function settle(){for(let n=0;n<35;n++)await Promise.resolve()}
(async()=>{
 assert(window.LionSourceExplorer);assert(oldChildren.every(n=>sidebar.children.includes(n)));
 await q('se-tab-files').click();assert(sidebar.classList.contains('se-files-mode'));assert(calls.some(c=>c.path.includes('/list')));assert(oldChildren.every(n=>sidebar.children.includes(n)));
 const input=vm.runInContext("el('input',{list:'choices',readonly:true})",ctx);assert.equal(input.attrs.list,'choices');assert(input.readOnly);
 await window.LionSourceExplorer.openForArtifact({metadata:{self_source:{path:'src/a.py'}}});assert(q('source-file-dialog').open);assert(q('se-editor').readOnly);
 const sourcePath=await window.LionSourceExplorer.sourcePathFor({metadata:{navigation:{source_location:{path:'src/a.py',local_path:'c:\\studio\\src\\a.py'}}}});assert.equal(sourcePath,'src/a.py');
 await assert.rejects(()=>window.LionSourceExplorer.sourcePathFor({metadata:{navigation:{source_location:{path:'src/a.py',local_path:'C:\\Other\\src\\a.py'}}}}),/nie wskazuje/);
 await q('se-edit').click();assert(!q('se-editor').readOnly);q('se-editor').value='def hello():\n    return 2\n';await q('se-editor').fire('input');assert(window.LionSourceExplorer.state.dirty);
 conflict=true;await q('se-save').click();assert(window.LionSourceExplorer.state.dirty);assert.equal(q('se-editor').value,'def hello():\n    return 2\n');assert(!calls.some(c=>c.path.endsWith('/execute')));assert.equal(events.length,0);conflict=false;
 await q('se-save').click();assert(q('se-execute'));assert.equal(calls.filter(c=>c.path.endsWith('/execute')).length,0);assert.equal(text,'def hello():\n    return 1\n');
 await q('se-execute').click();assert.equal(text,'def hello():\n    return 2\n');assert(!window.LionSourceExplorer.state.dirty);assert(q('se-editor').readOnly);assert.equal(q('se-editor').value,'def hello():\n    return 1\n');assert.equal(window.LionSourceExplorer.state.sha256,'sha-def hello():\n    return 1\n');assert(events.some(e=>e.type==='lion:sourcechanged'&&e.detail.operation==='replace_text'));
 await q('se-restore').click();assert.equal(text,'def hello():\n    return 1\n');assert(q('se-editor').readOnly);assert.equal(q('se-editor').value,'def hello():\n    return 1\n');assert(q('se-reanalyze'));assert(events.some(e=>e.type==='lion:sourcechanged'&&e.detail.operation==='restore'));
 await window.LionSourceExplorer.inspectArtifact({metadata:{self_source:{path:'src/a.py',qualified_name:'hello'}}});assert.equal(scenes.length,1);assert.equal(calls.filter(c=>c.path.endsWith('/analyze')).at(-1).args.symbol.qualified_name,'hello');
 await window.LionSourceExplorer.planDeleteSource({kind:'function',metadata:{self_source:{path:'src/a.py',qualified_name:'hello'}}});assert.equal(lastPlan.kind,'delete_symbol');assert.equal(calls.filter(c=>c.path.endsWith('/execute')).length,1);
 await window.LionSourceExplorer.reviewPlanArgs({kind:'replace_text',path:'src/a.py',expected_sha256:'sha-'+text,content:'new',dependencies:[{path:'docs/a.md',sha256:'d'}]}, {kind:'DOC_TO_CODE'});assert(q('se-plan').textContent.includes('DOC_TO_CODE'));
 await window.LionSourceExplorer.planDeleteSource({kind:'function',metadata:{self_source:{path:'src/a.py',qualified_name:'missing'}}});assert(q('se-file-status').textContent.includes('cały plik nie zostanie usunięty'));
 const planCount=calls.filter(c=>c.path.endsWith('/plan')).length;await window.LionSourceExplorer.planDeleteSource({kind:'callsite',metadata:{source_workspace:{fragment:true},self_source:{path:'src/a.py'}}});assert.equal(calls.filter(c=>c.path.endsWith('/plan')).length,planCount);
 await window.LionSourceExplorer.open('src');await q('se-delete').click();assert.equal(lastPlan.kind,'delete_tree');assert.equal(calls.filter(c=>c.path.endsWith('/plan')).at(-1).args.expected_sha256,'tree-sha');
 await window.LionSourceExplorer.inspectArtifact({metadata:{self_source:{path:'protected.py'}}});assert(q('source-file-dialog').open);assert(q('se-file-body').textContent.includes('PROTECTED_TEST'));
 await q('se-tab-structure').click();assert(!sidebar.classList.contains('se-files-mode'));assert(oldChildren.every(n=>sidebar.children.includes(n)));
 console.log(JSON.stringify({status:'PASS',qualification:'STRICT_DOM_SURROGATE_NOT_BROWSER',api_calls:calls.length,checks:[
  'project_structure_dom_remains_mounted_across_sidebar_switches',
  'files_tab_loads_actual_api_directory_lazily',
  'getter_only_input_list_uses_attribute_and_textarea_readonly_uses_property',
  'external_absolute_source_never_falls_back_to_relative_studio_file',
  'edit_conflict_preserves_draft_and_emits_no_success_event',
  'plan_preview_never_executes_without_explicit_apply',
  'explicit_apply_emits_pinned_sourcechanged_event',
  'restore_preserves_historical_editor_and_offers_explicit_reanalysis',
  'historical_buffer_matches_original_source_pin_after_apply_and_restore',
  'semantic_interior_closes_file_dialog_before_scene_open',
  'function_delete_uses_pinned_ast_symbol',
  'unresolved_function_and_synthetic_fragment_never_delete_entire_file',
  'documentation_review_preserves_crossfile_dependencies',
  'directory_delete_uses_tree_digest',
  'readonly_source_without_project_shows_its_reason_in_dialog'
 ]}));
})().catch(e=>{console.error(e);process.exitCode=1});
