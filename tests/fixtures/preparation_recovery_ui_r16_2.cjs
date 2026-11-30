/* Execute production prepare/start/read handlers with lost acknowledgements. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const marker='const catalog=';
const tests=String.raw`
async function settle(){for(let i=0;i<80;i++)await Promise.resolve();}
(async()=>{
 const checks=[],plain=x=>JSON.parse(JSON.stringify(x));let uuid=0;
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 const timers=new Map();let timerId=0;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{},setInterval:fn=>{timers.set(++timerId,fn);return timerId;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 const {mountBranchDevelopment,createBranchClient}=ctx;
 const context=n=>({project_id:'P',project_revision:1,object_id:n,artifact_id:n,revision:1,digest:n,selection_type:'artifact',label:'src',
  subject:{ref:{kind:'SOURCE_FILE',id:'src'},context:{source_sha:n}},project:{artifacts:[{id:n,name:'src',parent_id:null}],relations:[]}});
 const host=e('div','prepare-recovery-host',body),q=id=>{const n=host.querySelector('#'+id);assert(n,'Missing '+id);return n;};
 const goal=async text=>{q('bd-goal').value=text;await q('bd-goal').fire('input');};
 let calls=[],failure='BRANCH_BUDGET_EXCEEDED: src';
 const failing=createBranchClient(async(url,args)=>{
  calls.push({url,args:structuredClone(args)});
  if(url.startsWith('/api/development/runs?'))return{items:[]};
  if(url==='/api/development/prepare')throw Error(failure);
  throw Error('UNEXPECTED_GHOST_READ '+url);
 });
 let controller=mountBranchDevelopment({host,context:context('source-failure'),client:failing});await settle();
 assert(q('bd-refresh').disabled);await goal('Plan rozwoju?');await q('bd-start').click();
 assert.equal(q('bd-status').textContent,failure);assert.equal(controller.getState().mission,null);
 assert.equal(q('bd-refresh').textContent,'Sprawdź przygotowanie');assert(!q('bd-refresh').disabled);
 const first=plain(calls.find(c=>c.url==='/api/development/prepare'));
 assert.equal(first.args.ref.id,'src');assert.equal(first.args.context.source_sha,'source-failure');
 await q('bd-refresh').click();
 assert.equal(q('bd-status').textContent,failure);assert(!q('bd-status').textContent.includes('REGISTRY_OBJECT_NOT_FOUND'));
 const retry=plain(calls.filter(c=>c.url==='/api/development/prepare').at(-1));assert.deepStrictEqual(retry,first);
 for(const tick of timers.values())tick();await settle();
 assert.equal(calls.filter(c=>c.url==='/api/development/prepare').length,2);
 assert(!calls.some(c=>c.url==='/api/development/observe'||c.url.startsWith('/api/development/run?')||c.url==='/api/development/start'));
 controller.destroy();controller=mountBranchDevelopment({host,context:context('source-failure'),client:failing});await settle();
 assert.equal(q('bd-status').textContent,failure);controller.destroy();
 checks.push('selected_source_prepare_error_survives_explicit_check_and_remount_without_ghost_observation_or_start');

 calls=[];const saved=new Map();let dropAck=true,listSaved=false;
 const recovering=createBranchClient(async(url,args)=>{
  calls.push({url,args:structuredClone(args)});
  if(url.startsWith('/api/development/runs?'))return{items:listSaved?[...saved.values()]:[]};
  if(url==='/api/development/prepare'){
   if(!saved.has(args.id))saved.set(args.id,{id:args.id,digest:'prepared-sha',state:'PREPARED',revision:1,description:args.description,prompt:'Pinned src context',subject_ref:args.ref});
   if(dropAck){dropAck=false;throw Error('PREPARE_ACK_LOST');}return{run:structuredClone(saved.get(args.id))};
  }
  if(url==='/api/development/observe')return{run:structuredClone(saved.get(args.id))};
  if(url==='/api/development/start')return{run:{...structuredClone(saved.get(args.id)),state:'SUBMITTED'}};
  throw Error('UNEXPECTED '+url);
 });
 controller=mountBranchDevelopment({host,context:context('lost-ack'),client:recovering});await settle();
 await goal('Plan rozwoju w tle');await q('bd-start').click();assert.equal(q('bd-status').textContent,'PREPARE_ACK_LOST');
 const original=plain(calls.find(c=>c.url==='/api/development/prepare'));
 listSaved=true;controller.destroy();controller=mountBranchDevelopment({host,context:context('lost-ack'),client:recovering});await settle();
 assert.equal(controller.getState().mission,null);assert.equal(controller.getState().pendingPreparations.length,1);assert.equal(q('bd-status').textContent,'PREPARE_ACK_LOST');
 await q('bd-refresh').click();
 assert.equal(saved.size,1);assert.deepStrictEqual(plain(calls.filter(c=>c.url==='/api/development/prepare').at(-1)),original);
 assert.equal(controller.getState().pendingPreparations.length,0);assert(q('bd-preview-result').textContent.includes('Pinned src context'));
 assert(!calls.some(c=>c.url==='/api/development/start'||c.url==='/api/development/observe'));
 assert.equal(q('bd-refresh').textContent,'Odczytaj stan');await q('bd-refresh').click();
 assert.deepStrictEqual(plain(calls.filter(c=>c.url==='/api/development/observe').map(c=>c.args)),[{id:original.args.id}]);
 await q('bd-start').click();
 assert.deepStrictEqual(plain(calls.filter(c=>c.url==='/api/development/start').map(c=>c.args)),[{id:original.args.id,expected_digest:'prepared-sha'}]);
 assert.equal(calls.filter(c=>c.url==='/api/development/prepare').length,2);assert.equal(saved.size,1);controller.destroy();
 checks.push('lost_ack_repeats_identical_prepare_then_observes_confirmed_run_and_requires_explicit_single_start');

 calls=[];saved.clear();dropAck=true;listSaved=false;
 controller=mountBranchDevelopment({host,context:context('edited-draft'),client:recovering});await settle();
 await goal('Pierwszy opis');await q('bd-preview').click();
 const old=plain(calls.find(c=>c.url==='/api/development/prepare'));
 await goal('Nowy opis');assert.equal(controller.getState().pendingPreparations.length,1);assert.equal(controller.getState().intentId,null);
 await q('bd-refresh').click();
 assert.deepStrictEqual(plain(calls.filter(c=>c.url==='/api/development/prepare').at(-1)),old);
 assert.equal(q('bd-goal').value,'Nowy opis');assert.equal(controller.getState().mission,null);assert.equal(controller.getState().intentId,null);
 assert(host.querySelector('[data-mission-id="'+old.args.id+'"]'));assert(q('bd-status').textContent.includes('Zachowano bieżący szkic'));
 await q('bd-preview').click();
 const next=plain(calls.filter(c=>c.url==='/api/development/prepare').at(-1));assert.notEqual(next.args.id,old.args.id);assert.equal(next.args.description,'Nowy opis');
 assert.equal(saved.size,2);assert(!calls.some(c=>c.url==='/api/development/start'||c.url==='/api/development/observe'));controller.destroy();
 assert.equal(timers.size,0);
 checks.push('editing_keeps_old_pending_body_and_recovers_it_to_history_without_replacing_new_draft_or_sending');
 console.log(JSON.stringify({status:'PASS',checks,qualification:'ACTUAL_UI_EVENT_HANDLERS_CONTROLLED_PREPARE_ACK_BOUNDARY_NOT_LIVE_SAAS'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf(marker))+tests)(require,__dirname);
