/* Production UI in the existing strict DOM, with controlled API results. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 let uuid=0;const timers=new Map();let serial=0;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,console,
  crypto:{randomUUID:()=>String(++uuid)},Event:class{},CustomEvent:class{},
  setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 const pins=[{path:'core.py',sha256:'a'.repeat(64)}], required={path:'deep/required.css',sha256:'b'.repeat(64)};
 const needs=[{kind:'INPUT_FILE',path:required.path,reason:'Full current stylesheet'}];
 const base={description:'Make selected control readable',execution_mode:'IMPLEMENT',state:'PREPARED',revision:1,
  digest:'exact-program',source_pins:pins,prompt_preview:'LPCL/1.2',
  branch:{nodes:[{id:'A',name:'Control'}],relations:[]},logical_fleet:[],coordination:{needs:[]}};
 const context={project_id:'source-resolution',object_id:'A',artifact_id:'A',revision:1,digest:'A1',
  selection_type:'artifact',label:'Control',subject:{ref:{kind:'SOURCE_FILE',id:'core.py'},context:{}},
  project:{artifacts:[{id:'A',name:'Control',parent_id:null}],relations:[]}};
 let current=null,blocked=false;const prepares=[],starts=[],lookups=[];
 const client={async list(){return {items:[]};},async prepare(args){prepares.push(structuredClone(args));
   current={...structuredClone(base),id:args.id};return structuredClone(current);},
  async start(run){starts.push(run.id);current={...run,state:'RUNNING'};return structuredClone(current);},
  async get(){return structuredClone(current);},
  async discoverSources(args){lookups.push(args);const selection=[...pins,required];return {
   recommended:['decoy.css'],candidates:selection.map(row=>({...row,bytes:120,reason:'EXACT_TYPED_REQUIREMENT',matches:[],symbols:[],excerpt:{content:'input',start_line:1,end_line:1}})),
   coverage:{qualification:'EXACT_OWNER_LOOKUP'},resolution:{status:blocked?'BLOCKED':'READY',
    requirements:[{path:required.path,status:blocked?'SOURCE_CHANGED':'FOUND_NEW_SOURCE'}],
    selection:blocked?null:selection,files_read:2,baseline_bytes:240,failures:[],unresolved:[]}};}};
 const host=e('div','resolution-mission',body),controller=ctx.mountBranchDevelopment({host,context,client});await settle();
 const q=id=>{const n=host.querySelector('#'+id);assert(n,'Missing '+id);return n;};
 q('bd-goal').value=base.description;await q('bd-goal').fire('input');await q('bd-preview').click();await q('bd-start').click();
 current={...current,state:'NEEDS_SOURCE',coordination:{needs},result:{title:'Read exact inputs',summary:'Missing stylesheet',steps:[],unknowns:[],changes:[],worker_tasks:[],needs}};
 await controller.refresh();const first=current.id,oldStarts=starts.length;
 assert(!q('bd-start').disabled);assert(q('bd-start').textContent.includes('uzupełnij'));
 await q('bd-start').click();
 assert.equal(lookups.length,1);assert.equal(lookups[0].id,first);
 assert.equal(prepares.at(-1).predecessor_id,first);
 assert.deepStrictEqual(JSON.parse(JSON.stringify(prepares.at(-1).source_selection)),[...pins,required]);
 assert.equal(starts.length,oldStarts);assert.equal(prepares.at(-1).description,base.description);
 assert.notEqual(prepares.at(-1).id,first);
 await q('bd-start').click();current={...current,state:'NEEDS_SOURCE',coordination:{needs},result:{title:'Read',summary:'Source changed',steps:[],unknowns:[],changes:[],worker_tasks:[],needs}};
 await controller.refresh();blocked=true;const oldPrepares=prepares.length;
 await q('bd-start').click();assert.equal(prepares.length,oldPrepares);
 assert(q('bd-functional-sources').textContent.includes('SOURCE_CHANGED'));
 assert(q('bd-auto-functional-sources').disabled);assert(q('bd-use-functional-sources').disabled);
 assert.equal(controller.getState().mission.id,current.id);
 controller.destroy();assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',checks:6,qualification:'PRODUCTION_UI_STRICT_DOM;NO_BROWSER_PIXELS_OR_EXTERNAL_SEND'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
