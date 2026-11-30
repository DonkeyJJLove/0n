/* Actual output measurements through production UI and strict DOM owner doubles. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<150;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 document.createElementNS=(namespace,tag)=>{const node=new Element(tag);node.namespaceURI=namespace;return node;};
 const timers=new Map();let timerSerial=0,uuid=0;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 ctx.setMissionGeometry(JSON.parse(fs.readFileSync(path.join(__dirname,'mission_geometry_modeler_r16_9.json'),'utf8')).geometry);
 const context={object_id:'source-run',artifact_id:'source-run',revision:1,digest:'source-observation',selection_type:'artifact',label:'run_studio.py',
  record:{id:'source-run',name:'run_studio.py'},subject:{ref:{kind:'SOURCE_FILE',id:'run_studio.py'},context:{}},
  project:{artifacts:[{id:'source-run',name:'Launcher',path:'run_studio.py'}],relations:[]}};
 const contract={policy:'FINITE_WORKER_FRAMES_V1',max_frames:4,max_attempts_per_frame:2,max_output_tokens:4096,reasoning_effort:'low'};
 const control={policy:'SAVED_WORKER_CONTINUATION_V1',parent_id:null,status:'OUTPUT_LIMIT',can_prepare:true,can_start:false,can_readback:false,no_source_reselection:true,
  contract:{max_output_tokens:4096,reasoning_effort:'medium'},next_step:'Przygotuj kontynuację z zachowanym planem i poprawnymi wynikami.',reason:'KNOWN_RETURNED_TRUNCATED',
  prepare:{parent_id:'worker-truncated-parent',expected_parent_revision:11,expected_parent_digest:'d'.repeat(64),expected_tasks_digest:'t'.repeat(64)},
  tasks:[{id:'t1',state:'FAILED',outcome:'TRUNCATED',finish_reason:'length',frames_complete:0,frame_limit:1,attempt_count:1,attempt_limit:1,
   usage:{completion_tokens:4096,prompt_tokens:1965,total_tokens:6061},local_capacity:{context_tokens:8192,input_tokens:1965,requested_output_tokens:4096,effective_output_tokens:4096,reserve_tokens:64},
   final_text_characters:0,invocation_id:'local-observed-attempt',source_write_count:0}]};
 const parent={id:'worker-truncated-parent',state:'WORKER_FAILED',execution_mode:'IMPLEMENT',digest:'parent-admission',revision:11,
  description:'Zbuduj funkcje która pod koniec wykonywania programu, stworzy statystyki wykonania.',subject_ref:context.subject.ref,
  workflow:'lion.fleet-development/v1',verification_contract:'lion.fleet-source-review/v1',worker_control:control,
  local_inference_contract:{max_output_tokens:4096,reasoning_effort:'medium'},
  budget:{max_seconds:1800,worker_seconds:300,review_seconds:300},source_pins:[{path:'run_studio.py',sha256:'s'.repeat(64)}],
  branch:{nodes:context.project.artifacts,relations:[]},reason:'DEVELOPMENT_LOCAL_TRUNCATED',
  logical_fleet:[{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'PROPOSED'},{id:'drone:builder-01',name:'Autor',provider:'LOCAL',state:'FAILED'},{id:'drone:reviewer',name:'Recenzent',provider:'SAAS',state:'WAITING'}],
  tasks:{t1:{state:'FAILED',spec:{drone_id:'drone:builder-01',order:{source_refs:['run_studio.py']},depends_on:[]},failure:{reason:'DEVELOPMENT_LOCAL_TRUNCATED',inference_outcome:'NOT_ESTABLISHED'}}},
  result:{title:'Zachowany plan',summary:'Plan wykonania i sprawdzenia.',steps:[{id:'s1',title:'Zmiana launchera'}],worker_tasks:[{id:'t1'}],changes:[]}};
 const bundle={id:'saved-owner-bundle',status:'PLANNED',revision:1,steps:[{path:'run_studio.py',preview:{diff:'preserved diff'}}],receipts:[]};
 const baseChild=id=>({...structuredClone(parent),id,state:'PREPARED',revision:1,digest:'exact-child-admission',reason:null,
  worker_stage:'WORKER_CONTINUATION_PREPARED',worker_output_policy:'FINITE_WORKER_FRAMES_V1',worker_output_contract:contract,
  program:{canonical_source_digest:'six-phase-worker-program',phase_ids:['BIND_CONTEXT','LOCAL_WORKER','VERIFY_CHANGES','SAAS_REVIEW','APPLY_CHANGES','RECONCILE_CHANGES']},
  worker_control:{...structuredClone(control),contract,parent_id:parent.id,status:'READY',can_prepare:false,prepare:undefined,can_start:true,
   tasks:[{id:'t1',state:'QUEUED',outcome:'NOT_OBSERVED',frames_complete:0,frame_limit:4,attempt_count:0,attempt_limit:2}],next_step:'Przejrzyj budżet i uruchom kontynuację workera.'}});
 const calls=[];let observed=structuredClone(parent),child=null,starts=0,prepares=0;
 const api=async(url,args)=>{
  calls.push({url,args:args===undefined?undefined:structuredClone(args)});
  if(url.startsWith('/api/development/runs?'))return {items:[...(child?[structuredClone(child)]:[]),structuredClone(parent)]};
  if(url.startsWith('/api/development/run?id=')){const id=decodeURIComponent(url.split('=')[1]);return {run:structuredClone(child&&id===child.id?child:observed)};}
  if(url==='/api/development/observe')return {run:structuredClone(child&&args.id===child.id?child:observed)};
  if(url==='/api/functional-spaces/changes.get')return {bundle:structuredClone(bundle)};
  if(url==='/api/development/worker/continuation/prepare'){
   prepares++;assert.deepStrictEqual(plain(args),{id:'worker-continuation-1',...parent.worker_control.prepare});
   child=baseChild(args.id);return {run:structuredClone(child)};
  }
  if(url==='/api/development/start'){
   starts++;assert.equal(args.id,child.id);assert.equal(args.expected_digest,child.digest);
   child={...child,state:'WORKER_RUNNING',worker_stage:'LOCAL_WORKER',revision:child.revision+1,
    worker_control:{...child.worker_control,status:'RUNNING',can_start:false,next_step:'Trwa pozostała praca LOCAL.'}};
   return {run:structuredClone(child)};
  }
  throw Error('Forbidden unrelated API '+url);
 };
 const host=e('div','worker-output-ui',body),controller=ctx.mountBranchDevelopment({host,context:{...context,project_id:'worker-output-ui'},client:ctx.createBranchClient(api)});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 await host.querySelector('[data-mission-id="'+parent.id+'"]').click();
 const panel=host.querySelector('[data-view-key="worker-output-control"]');assert(panel);
 assert(panel.textContent.includes('Znany wynik · ucięta odpowiedź'));assert(panel.textContent.includes('Tekst końcowy: 0 znaków'));
 assert(panel.textContent.includes('Kontekst: 8192 · wejście: 1965'));assert(panel.textContent.includes('4096 / 4096'));
 assert(panel.textContent.includes('Zakończenie providera: length'));assert(panel.textContent.includes('effort medium'));
 assert(panel.textContent.includes('0 / 1'));assert(panel.textContent.includes('local-observed-attempt'));
 assert.equal(q('bd-start').textContent,'Przygotuj kontynuację workera');assert(!q('bd-start').disabled);assert(q('bd-discover-sources').disabled);assert(q('bd-goal').readOnly);
 assert.equal(starts,0);assert.equal(prepares,0);
 mark('known_truncation_empty_final_and_measured_capacity_are_visible_without_confusing_output_with_input_or_unknown_delivery');
 const details=panel.querySelector('details');details.open=true;details.querySelector('summary').focus();details.querySelector('pre').scrollTop=31;
 const artifact=host.querySelector('[data-scene-node="artifact:run_studio.py"]'),face=artifact.querySelector('polygon');
 const edge=host.querySelector('[data-scene-edge="context:artifact:run_studio.py:drone:architect"]');assert(edge);await edge.click();
 observed={...observed,revision:12,worker_control:{...observed.worker_control,reason:'<script>output remains data</script>'}};
 await controller.refresh();assert.strictEqual(host.querySelector('[data-view-key="worker-output-control"]'),panel);assert.strictEqual(panel.querySelector('details'),details);
 assert(details.open);assert.equal(details.querySelector('pre').scrollTop,31);assert.strictEqual(document.activeElement,details.querySelector('summary'));
 assert.strictEqual(host.querySelector('[data-scene-node="artifact:run_studio.py"]'),artifact);assert.strictEqual(artifact.querySelector('polygon'),face);
 assert.equal(host.querySelector('[data-scene-edge="context:artifact:run_studio.py:drone:architect"]').getAttribute('aria-pressed'),'true');
 assert(panel.textContent.includes('<script>output remains data</script>'));assert.equal(host.querySelector('script'),null);assert.equal(starts,0);
 mark('status_refresh_preserves_open_json_scroll_focus_solid_geometry_and_selected_relation_and_never_interprets_diagnostic_text');
 await q('bd-start').click();assert.equal(prepares,1);assert.equal(starts,0);assert.equal(controller.getState().mission.id,child.id);
 assert.equal(q('bd-start').textContent,'Uruchom kontynuację workera');assert(!q('bd-start').disabled);
 const preview=host.querySelector('[data-view-key="worker-continuation-preview"]');assert(preview.textContent.includes('30 min'));assert(preview.textContent.includes('six-phase-worker-program'));
 assert(host.querySelector('[data-view-key="worker-output-control"]').textContent.includes('effort low'));assert(host.querySelector('[data-view-key="worker-output-control"]').textContent.includes('0 / 4'));
 assert(q('bd-preview-shell').open);assert(q('bd-goal').readOnly);assert(q('bd-discover-sources').disabled);
 assert(host.querySelector('[data-mission-id="'+parent.id+'"]'));assert(host.querySelector('[data-mission-id="'+child.id+'"]'));
 assert.equal(host.querySelectorAll('[data-stage="outline"]').length,0);assert.equal(host.querySelectorAll('[data-stage="plan"]').length,0);assert(host.querySelector('[data-stage="worker"]'));
 assert(q('bd-outline').textContent.includes('Kontynuacja workera'));assert(!q('bd-outline').textContent.includes('Najpierw rozpisanie zadania'));
 await q('bd-preview').click();assert.equal(prepares,1);assert.equal(starts,0);
 for(let n=0;n<3;n++){for(const tick of timers.values())tick();await settle();}assert.equal(starts,0);
 assert(!calls.some(row=>row.url==='/api/development/prepare'||row.url==='/api/development/sources/discover'));
 mark('saved_plan_continuation_has_its_own_budget_preview_and_explicit_start_without_local_outline_or_saas_replanning');
 await q('bd-start').click();assert.equal(starts,1);assert(q('bd-start').disabled);
 child={...child,state:'CHANGES_APPLIED',revision:3,worker_stage:'DONE',local_worker:{output_digest:'verified-output'},
  worker_control:{...child.worker_control,status:'COMPLETE',can_start:false,next_step:'Zapis i odczyt potwierdzone.'}};
 await controller.refresh();assert(host.querySelector('[data-stage="write"]').classList.contains('bd-stage-done'));assert.equal(starts,1);
 await q('bd-worker-parent').click();assert.equal(controller.getState().mission.id,parent.id);assert.equal(controller.getState().mission.state,'WORKER_FAILED');assert.equal(starts,1);controller.destroy();
 mark('only_explicit_child_start_runs_the_remaining_worker_program_and_parent_history_stays_readable');
 // A lost preparation acknowledgement and a foreign response retain the exact request.
 let attempts=0,created=null;const retryCalls=[],retryHost=e('div','worker-prepare-retry',body);
 const retryApi=async(url,args)=>{
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(parent)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(parent)};
  if(url==='/api/development/worker/continuation/prepare'){
   retryCalls.push(structuredClone(args));attempts++;if(!created)created=baseChild(args.id);
   if(attempts===1)throw Error('PREPARE_ACK_LOST');if(attempts===2)return {run:{...structuredClone(created),id:'foreign-child'}};
   return {run:structuredClone(created)};
  }
  throw Error('Preparation cannot activate/replan '+url);
 };
 const retry=ctx.mountBranchDevelopment({host:retryHost,context:{...context,project_id:'worker-prepare-retry'},client:ctx.createBranchClient(retryApi)});await settle();
 await retryHost.querySelector('[data-mission-id="'+parent.id+'"]').click();const retryStart=retryHost.querySelector('#bd-start');
 await retryStart.click();assert.equal(retry.getState().mission.id,parent.id);assert.equal(retry.getState().pendingWorkerPreparations.length,1);
 await retryStart.click();assert.equal(retry.getState().mission.id,parent.id);assert(retryHost.querySelector('#bd-status').textContent.includes('WORKER_CONTINUATION_PREPARATION_IDENTITY_MISMATCH'));
 await retryStart.click();assert.equal(retry.getState().mission.id,created.id);assert.equal(retry.getState().pendingWorkerPreparations.length,0);
 assert.deepStrictEqual(plain(retryCalls[0]),plain(retryCalls[1]));assert.deepStrictEqual(plain(retryCalls[1]),plain(retryCalls[2]));retry.destroy();
 mark('lost_ack_and_foreign_prepare_response_keep_one_exact_child_identity_and_never_activate');
 // ADMITTED and owner-declared transport continuation must never fall back to normal prepare.
 let admittedCalls=0,admitted={...baseChild('worker-admitted-child'),state:'ADMITTED'};const admittedHost=e('div','worker-admitted-child',body);
 const admittedApi=async(url,args)=>{
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(admitted)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(admitted)};
  if(url==='/api/development/start'){
   admittedCalls++;assert.equal(args.id,admitted.id);assert.equal(args.expected_digest,admitted.digest);
   if(admittedCalls===1)throw Error('START_ACK_LOST');
   admitted={...admitted,state:'BLOCKED',worker_control:{...admitted.worker_control,status:'BLOCKED',can_start:admittedCalls===2}};return {run:structuredClone(admitted)};
  }
  throw Error('Exact admitted child cannot prepare or send unrelated work '+url);
 };
 const resumed=ctx.mountBranchDevelopment({host:admittedHost,context:{...context,project_id:'worker-admitted-child'},client:ctx.createBranchClient(admittedApi)});await settle();
 await admittedHost.querySelector('[data-mission-id="worker-admitted-child"]').click();const admittedStart=admittedHost.querySelector('#bd-start');
 await admittedStart.click();assert.equal(resumed.getState().mission.id,admitted.id);assert.equal(admittedCalls,1);assert(!admittedStart.disabled);
 await admittedStart.click();assert.equal(admittedCalls,2);assert(!admittedStart.disabled);await admittedStart.click();assert.equal(admittedCalls,3);assert(admittedStart.disabled);resumed.destroy();
 mark('admitted_and_proven_unsent_child_actions_reuse_the_exact_program_without_regular_prepare_fallback');
 // Unknown output is read-only until the owner attests a known terminal result.
 let readCalls=0;const unknownHost=e('div','worker-output-unknown',body);
 let unknown={...structuredClone(parent),id:'worker-unknown',state:'OUTCOME_UNKNOWN',revision:7,
  worker_control:{...structuredClone(control),status:'WAITING_READBACK',can_prepare:false,can_readback:true,
   prepare:undefined,readback:{id:'worker-unknown',expected_revision:7,expected_tasks_digest:'u'.repeat(64)},
   tasks:[{id:'t1',state:'UNKNOWN',outcome:'OUTCOME_UNKNOWN',invocation_id:'exact-unknown-attempt'}],next_step:'Odczytaj dokładne wywołanie; nie ponawiaj inferencji.'}};
 const readApi=async(url,args)=>{
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(unknown)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(unknown)};
  if(url==='/api/development/worker/readback'){
   readCalls++;assert.deepStrictEqual(plain(args),{id:'worker-unknown',expected_revision:7,expected_tasks_digest:'u'.repeat(64)});
   if(readCalls===1)return {run:{...structuredClone(unknown),id:'foreign-readback'}};
   unknown={...unknown,state:'WORKER_FAILED',worker_control:{...structuredClone(control),prepare:{...control.prepare,parent_id:unknown.id,expected_parent_revision:7},can_readback:false}};
   return {run:structuredClone(unknown),readback:{status:'KNOWN_TERMINAL',model_calls:0}};
  }
  throw Error('Unknown result may only read its exact owner result '+url);
 };
 const reader=ctx.mountBranchDevelopment({host:unknownHost,context:{...context,project_id:'worker-output-unknown'},client:ctx.createBranchClient(readApi)});await settle();
 await unknownHost.querySelector('[data-mission-id="worker-unknown"]').click();assert.equal(unknownHost.querySelector('#bd-start').textContent,'Odczytaj wynik workera');
 await unknownHost.querySelector('#bd-start').click();assert.equal(reader.getState().mission.state,'OUTCOME_UNKNOWN');assert(unknownHost.querySelector('#bd-status').textContent.includes('WORKER_OUTPUT_READBACK_IDENTITY_MISMATCH'));
 await unknownHost.querySelector('#bd-start').click();assert.equal(readCalls,2);assert.equal(reader.getState().mission.state,'WORKER_FAILED');assert.equal(unknownHost.querySelector('#bd-start').textContent,'Przygotuj kontynuację workera');reader.destroy();
 mark('unknown_output_uses_only_owner_declared_exact_readback_and_never_reinfers_or_auto_starts_a_successor');
 const lockedHost=e('div','worker-owner-write-readback',body);let reconcileCalls=0;
 let locked={...baseChild('worker-owner-write-readback'),state:'OUTCOME_UNKNOWN',revision:8,change_bundle:bundle,saas_review:{verdict:'APPROVE'},
  worker_control:{...baseChild('unused').worker_control,status:'BLOCKED',can_start:false,can_reconcile:true,next_step:'Odczytaj istniejące potwierdzenia zapisu.'}};
 const lockedApi=async(url,args)=>{
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(locked)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(locked)};
  if(url==='/api/functional-spaces/changes.get')return {bundle:structuredClone(bundle)};
  if(url==='/api/development/worker/reconcile'){
   reconcileCalls++;assert.deepStrictEqual(plain(args),{id:locked.id,expected_revision:8});
   locked={...locked,state:'CHANGES_APPLIED',revision:9,worker_control:{...locked.worker_control,status:'COMPLETE',can_reconcile:false}};return {run:structuredClone(locked)};
  }
  throw Error('Write reconciliation is not another write '+url);
 };
 const lockedController=ctx.mountBranchDevelopment({host:lockedHost,context:{...context,project_id:'worker-owner-write-readback'},client:ctx.createBranchClient(lockedApi)});await settle();
 await lockedHost.querySelector('[data-mission-id="worker-owner-write-readback"]').click();assert(lockedHost.querySelector('#bd-start').disabled);
 assert.equal(lockedHost.querySelector('#bd-execute-changes'),null);assert.equal(lockedHost.querySelector('#bd-restore-changes'),null);assert.equal(lockedHost.querySelector('#bd-reconcile-changes'),null);assert.equal(lockedHost.querySelector('#bd-reconcile-worker'),null);
 await lockedHost.querySelector('#bd-worker-write-readback').click();assert.equal(reconcileCalls,1);assert.equal(lockedController.getState().mission.state,'CHANGES_APPLIED');lockedController.destroy();
 assert.equal(timers.size,0);mark('saved_worker_scope_hides_generic_bundle_mutation_and_exposes_only_owner_declared_write_readback');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_CLIENT_AND_STRICT_DOM;NO_NATIVE_LAYOUT_OR_REAL_MODEL_CALLS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
