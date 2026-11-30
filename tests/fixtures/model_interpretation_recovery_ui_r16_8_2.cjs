/* Production client and UI: model-produced plan summary plus exact retired-wait
 * controls. Strict DOM/HTTP doubles; no provider, browser or source effects. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 const timers=new Map(),calls=[];let timerSerial=0,uuid=0,currentRun=null,startAttempts=0,blocked=true,closeMode='PENDING';
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 const context={project_id:'P-model-context',object_id:'A',artifact_id:'A',revision:1,digest:'source-a',selection_type:'artifact',label:'Launcher',
  subject:{ref:{kind:'SOURCE_FILE',id:'run_studio.py'},context:{}},project:{artifacts:[{id:'A',name:'Launcher',parent_id:null}],relations:[]}};
 const description='Dodaj na końcu podsumowanie działania aplikacji.';
 const old={run_id:'old-timeout',revision:7,description:'Poprzednie zadanie',state:'TIMED_OUT',exchange_id:'old-exchange-13',canonical_request_id:'saas-exact-old',can_close_waiting:true,reason:'Oczekiwanie na wynik pakietu 13'};
 const base={description,execution_mode:'IMPLEMENT',state:'PREPARED',digest:'prepared-source-digest',revision:1,subject_ref:context.subject.ref,prompt_preview:'LPCL/1.2 '+description,
  source_pins:[{path:'run_studio.py',sha256:'a'.repeat(64)}],coverage:{functional_source_selection:{basis:'MODEL_INTERPRETATION_SOURCE_CONTEXT_V1',paths:['run_studio.py'],bytes:420}},
  branch:{nodes:[{id:'A',name:'Launcher'}],relations:[]},logical_fleet:[{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'AWAITING_SAAS'}]};
 const api=async(url,args)=>{
  calls.push({url,args:args===undefined?undefined:structuredClone(args)});
  if(url.startsWith('/api/development/runs?'))return {items:[]};
  if(url==='/api/development/prepare'){currentRun={...structuredClone(base),id:args.id};return {run:structuredClone(currentRun)};}
  if(url==='/api/development/start'){startAttempts++;if(blocked)throw Error('CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK');currentRun={...currentRun,state:'SUBMITTED'};return {run:structuredClone(currentRun)};}
  if(url==='/api/development/observe')return {run:structuredClone(currentRun)};
  if(url==='/api/canonical/status')return {status:'BLOCKED',reason:'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'};
  if(url==='/api/development/recovery')return {schema:'lion.development-recovery/v1',items:[structuredClone(old)]};
  if(url==='/api/development/close-waiting'){
    assert.deepStrictEqual(plain(args),{id:old.run_id,expected_revision:old.revision,expected_canonical_request_id:old.canonical_request_id});
    if(closeMode==='ERROR')throw Error('OWNER_REVISION_CHANGED');
    return {closed:closeMode==='CLOSED',reason:closeMode==='PENDING'?'EXACT_OLD_RESULT_STILL_PENDING':null,retirement:{source_effect:'NONE',canonical_request_id:old.canonical_request_id},
      run:{...old,state:'CLOSED_WAITING'},recovery:{schema:'lion.development-recovery/v1',items:[]}};
  }
  throw Error('Unexpected API '+url);
 };
 const host=e('div','model-recovery-test',body),controller=ctx.mountBranchDevelopment({host,context,client:ctx.createBranchClient(api)});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 q('bd-goal').value=description;await q('bd-goal').fire('input');await q('bd-preview').click();
 const prompt=q('bd-preview-result').querySelector('details'),intent=controller.getState().intentId,preparedPreview=q('bd-preview-result').childNodes.slice();
 assert(q('bd-preview-result').textContent.includes('Kontekst do analizy zadania'));assert(q('bd-preview-result').textContent.includes('Model otrzyma wybrany artefakt i oryginalne zadanie'));
 assert(q('bd-preview-result').textContent.includes(description));assert.equal(startAttempts,0);assert.deepStrictEqual(plain(calls.find(call=>call.url==='/api/development/prepare').args.description),description);
 mark('selected_artifact_and_original_task_preview_has_no_extra_classifier_or_send');
 await q('bd-start').click();assert.equal(startAttempts,1);assert(q('bd-recovery').textContent.includes('Poprzednie zadanie'));assert(q('bd-recovery').textContent.includes('pakietu 13'));
 assert.strictEqual(q('bd-preview-result').querySelector('details'),prompt);assert.equal(controller.getState().intentId,intent);assert.equal(controller.getState().mission,null);assert.equal(q('bd-goal').value,description);
 assert(calls.some(call=>call.url==='/api/development/recovery'&&call.args===undefined));mark('blocked_start_reads_exact_old_waits_without_overwriting_new_draft');
 const oldDetail=q('bd-recovery').querySelector('details');oldDetail.open=true;oldDetail.querySelector('summary').focus();oldDetail.querySelector('pre').scrollTop=18;
 await q('bd-connection-status').click();assert.strictEqual(q('bd-preview-result').querySelector('details'),prompt);assert.strictEqual(q('bd-recovery').querySelector('details'),oldDetail);
 assert(oldDetail.open);assert.strictEqual(document.activeElement,oldDetail.querySelector('summary'));assert.equal(oldDetail.querySelector('pre').scrollTop,18);assert.equal(startAttempts,1);
 mark('unresolved_connection_status_refreshes_recovery_preserving_prompt_and_json_reader');
 const close=()=>host.querySelector('[data-close-waiting="old-timeout"]');assert(close());await close().click();
 assert(close());assert(q('bd-status').textContent.includes('EXACT_OLD_RESULT_STILL_PENDING'));assert.equal(controller.getState().mission,null);assert.equal(controller.getState().intentId,intent);assert.strictEqual(q('bd-preview-result').querySelector('details'),prompt);assert.equal(startAttempts,1);
 mark('close_false_keeps_old_wait_and_current_draft_with_no_implicit_start');
 closeMode='ERROR';await close().click();assert(close());assert(q('bd-recovery').textContent.includes('OWNER_REVISION_CHANGED'));assert.equal(q('bd-goal').value,description);assert.strictEqual(q('bd-preview-result').querySelector('details'),prompt);assert.equal(startAttempts,1);
 mark('close_error_preserves_old_identity_revision_and_current_task');
 closeMode='CLOSED';await close().click();assert(!close());assert(q('bd-status').textContent.includes('uruchom je przyciskiem'));assert(q('bd-recovery').textContent.includes('nie potwierdza otrzymania odpowiedzi'));
 assert.equal(controller.getState().intentId,intent);assert.equal(controller.getState().mission,null);assert.strictEqual(q('bd-preview-result').querySelector('details'),prompt);assert.equal(startAttempts,1);assert(!q('bd-start').disabled);
 const closure=calls.filter(call=>call.url==='/api/development/close-waiting');assert.equal(closure.length,3);assert(closure.every(call=>call.args.id==='old-timeout'));mark('exact_successful_wait_close_changes_only_recovery_and_requires_normal_start');
 blocked=false;await q('bd-start').click();assert.equal(startAttempts,2);
 currentRun={...currentRun,state:'WORKER_QUEUED',result:{title:'Podsumowanie procesu',summary:'Po zakończeniu aplikacja przedstawi podsumowanie pracy procesu.',steps:[{id:'s1',title:'Podsumowanie',description:'Wyprowadzenie podsumowania',source_refs:['run_studio.py'],depends_on:[],verification:['Odczytaj wynik']}],unknowns:[],changes:[],worker_tasks:[]}};
 await controller.refresh();const interpretation=q('bd-result').querySelector('.bd-task-interpretation');assert(interpretation);assert(interpretation.textContent.includes(currentRun.result.summary));assert(interpretation.textContent.includes(description));
 assert(q('bd-result').childNodes.indexOf(interpretation)<q('bd-result').childNodes.indexOf(q('bd-result').querySelector('.bd-plan-steps')));
 const solid=host.querySelector('[data-scene-node="drone:architect"]');const interpretedDetails=interpretation.querySelector('details');interpretedDetails.open=true;await controller.refresh();
 assert.strictEqual(q('bd-result').querySelector('.bd-task-interpretation'),interpretation);assert(interpretedDetails.open);assert.strictEqual(host.querySelector('[data-scene-node="drone:architect"]'),solid);
 mark('existing_planner_summary_is_visible_interpretation_before_tasks_and_stable_3d');
 currentRun={...currentRun,state:'PLAN_READY',result:{title:'Starszy plan',objective:'Zachowana treść starszego planu',steps:[],unknowns:[],changes:[]}};await controller.refresh();
 assert(q('bd-result').textContent.includes('Zachowana treść starszego planu'));assert(!q('bd-result').querySelector('.bd-task-interpretation'));assert.equal(controller.getState().goal,description);assert.equal(timers.size,1);controller.destroy();assert.equal(timers.size,0);
 mark('legacy_plan_without_summary_remains_readable_and_poll_lifecycle_unchanged');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_UI_WITH_STRICT_DOM_NOT_NATIVE_PIXELS_OR_LIVE_SAAS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
