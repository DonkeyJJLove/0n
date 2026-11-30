/* Saved-candidate proof flow over production UI and a strict DOM owner double. */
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
 const captured=JSON.parse(fs.readFileSync(path.join(__dirname,'verification_wait_r16_9_7.json'),'utf8'));
 const candidateDigest=captured.behavior_verification.candidate_digest,bundleDigest='b'.repeat(64),parentDigest='p'.repeat(64);
 const requirement=captured.needs.find(row=>row.kind==='VERIFICATION');
 const context={object_id:'source-run',artifact_id:'source-run',revision:1,digest:'source-observation',selection_type:'artifact',label:'run_studio.py',
  record:{id:'source-run',name:'run_studio.py'},subject:{ref:{kind:'SOURCE_FILE',id:'run_studio.py'},context:{}},
  project:{artifacts:[{id:'source-run',name:'Launcher',path:'run_studio.py'}],relations:[]}};
 const parent={...structuredClone(captured),state:'BLOCKED',execution_mode:'IMPLEMENT',digest:parentDigest,revision:11,
  subject_ref:context.subject.ref,workflow:'lion.fleet-development/v1',verification_contract:'lion.fleet-source-review/v1',budget:{max_seconds:1800,review_seconds:300},
  change_bundle:{id:'saved-candidate-bundle',status:'PLANNED',revision:1,steps:[{path:'run_studio.py',preview:{diff:'preserved candidate diff'}}],receipts:[]},
  branch:{nodes:context.project.artifacts,relations:[]},coordination:{needs:captured.needs,generation:1},
  reason:'BROWSER_WAIT_TIMEOUT',fleet_active_transport:{state:'FAILED',canonical_status:'NO_SEND',canonical_can_dispatch:false,send_count:0},
  logical_fleet:[{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'PROPOSED'},{id:'drone:reviewer',name:'Recenzent',provider:'SAAS',state:'WAITING_EVIDENCE'}],
  verification_control:{policy:'SAVED_CANDIDATE_VERIFICATION_V1',candidate_digest:candidateDigest,bundle_digest:bundleDigest,
   missing:[{need_id:requirement.need_id,capability:requirement.capability,predicate:requirement.predicate,status:'UNAVAILABLE',provider:'LAUNCHER_STATS_STUB_CASES_V2',qualification:'REGISTERED_RUNNER_NOT_YET_OBSERVED'}],
   checks:{syntax:{status:'PASS',provider:'PYTHON_AST_PARSE',qualification:'STATIC_ONLY'},behavioral_tests:{status:'NOT_RUN',provider:'LAUNCHER_STATS_STUB_CASES_V2',qualification:'NO_EXECUTION_OBSERVED'}},review_verdict:'NEEDS_EVIDENCE',unverified:captured.saas_review.unverified,
   continuation_kind:'SAVED_CANDIDATE_UNSENT_REVIEW_V1',can_prepare:true,prepare:{parent_id:captured.id,expected_parent_revision:11,expected_parent_digest:parentDigest,expected_candidate_digest:candidateDigest},
   can_start:false,status:'WAITING_EVIDENCE',no_source_reselection:true,next_step:'Przygotuj sprawdzenie zachowanego kandydata przez wskazanego wykonawcę.'}};
 const baseChild=id=>({...structuredClone(parent),id,state:'PREPARED',revision:1,digest:'child-program-admission',outline_policy:undefined,outline_control:undefined,
  reason:null,fleet_active_transport:undefined,worker_stage:'VERIFICATION_PREPARED',program:{canonical_source_digest:'compiled-five-phase-program',phase_ids:['BIND_SAVED_CANDIDATE','VERIFY_SAVED_CANDIDATE','SAAS_VERIFICATION_REVIEW','APPLY_CHANGES','RECONCILE_CHANGES']},
  verification_control:{...structuredClone(parent.verification_control),parent_id:parent.id,status:'READY',can_prepare:false,prepare:undefined,can_start:true,
   review_verdict:'NOT_RUN',unverified:[],next_step:'Przejrzyj program i budżet; uruchom weryfikację.'}});
 const calls=[];let observed=structuredClone(parent),child=null,starts=0,prepares=0;
 const api=async(url,args)=>{
  calls.push({url,args:args===undefined?undefined:structuredClone(args)});
  if(url.startsWith('/api/development/runs?'))return {items:[...(child?[structuredClone(child)]:[]),structuredClone(parent)]};
  if(url.startsWith('/api/development/run?id=')){const id=decodeURIComponent(url.split('=')[1]);return {run:structuredClone(child&&id===child.id?child:observed)};}
  if(url==='/api/development/observe')return {run:structuredClone(child&&args.id===child.id?child:observed)};
  if(url==='/api/functional-spaces/changes.get')return {bundle:structuredClone(parent.change_bundle)};
  if(url==='/api/development/verification/prepare'){
   prepares++;assert.deepStrictEqual(plain(args),{id:'verification-1',...parent.verification_control.prepare});
   child=baseChild(args.id);return {run:structuredClone(child)};
  }
  if(url==='/api/development/start'){
   starts++;assert.equal(args.id,child.id);assert.equal(args.expected_digest,child.digest);
   child={...child,state:'WORKER_RUNNING',worker_stage:'VERIFY_SAVED_CANDIDATE',revision:child.revision+1,
    verification_control:{...child.verification_control,status:'RUNNING',can_start:false,next_step:'Sprawdzenia zachowanego kandydata trwają.'}};
   return {run:structuredClone(child)};
  }
  throw Error('Forbidden unrelated API '+url);
 };
 const host=e('div','saved-verification-ui',body),controller=ctx.mountBranchDevelopment({host,context:{...context,project_id:'saved-verification-ui'},client:ctx.createBranchClient(api)});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 await host.querySelector('[data-mission-id="'+parent.id+'"]').click();
 const panel=host.querySelector('[data-view-key="verification-control"]');assert(panel);
 assert(panel.textContent.includes(requirement.predicate));assert(panel.textContent.includes('LAUNCHER_STATS_STUB_CASES_V2'));
 assert(panel.textContent.includes('składnia PASS'));assert(panel.textContent.includes('zachowanie NOT_RUN'));assert(panel.textContent.includes('NEEDS_EVIDENCE'));
 assert(panel.textContent.includes(candidateDigest));assert(panel.textContent.includes(captured.saas_review.unverified[0]));
 assert.equal(q('bd-start').textContent,'Dokończ recenzję kandydata');assert(!q('bd-start').disabled);assert(q('bd-discover-sources').disabled);
 assert(q('bd-goal').readOnly);assert(panel.textContent.includes('PYTHON_AST_PARSE'));assert(panel.textContent.includes('NO_EXECUTION_OBSERVED'));
 assert.equal(host.querySelector('#bd-execute-changes'),null);assert.equal(host.querySelector('#bd-restore-changes'),null);assert.equal(host.querySelector('#bd-reconcile-changes'),null);
 const checksStep=host.querySelector('[data-step="checks"]');assert(!checksStep.classList.contains('bd-done'));assert(checksStep.textContent.includes('NOT_RUN'));
 assert.equal(starts,0);assert.equal(prepares,0);
 mark('captured_missing_predicate_named_provider_and_actual_check_status_are_visible_without_false_pass_or_source_search');
 const details=panel.querySelector('details');details.open=true;details.querySelector('summary').focus();details.querySelector('pre').scrollTop=29;
 const artifact=host.querySelector('[data-scene-node="artifact:run_studio.py"]'),face=artifact.querySelector('polygon');
 const edge=host.querySelector('[data-scene-edge="context:artifact:run_studio.py:drone:architect"]');assert(edge);await edge.click();
 observed={...observed,revision:12,verification_control:{...observed.verification_control,unverified:['<script>proof text remains data</script>',...observed.verification_control.unverified]}};
 await controller.refresh();assert.strictEqual(host.querySelector('[data-view-key="verification-control"]'),panel);assert.strictEqual(panel.querySelector('details'),details);
 assert(details.open);assert.equal(details.querySelector('pre').scrollTop,29);assert.strictEqual(document.activeElement,details.querySelector('summary'));
 assert.strictEqual(host.querySelector('[data-scene-node="artifact:run_studio.py"]'),artifact);assert.strictEqual(artifact.querySelector('polygon'),face);
 assert.equal(host.querySelector('[data-scene-edge="context:artifact:run_studio.py:drone:architect"]').getAttribute('aria-pressed'),'true');
 assert(panel.textContent.includes('<script>proof text remains data</script>'));assert.equal(host.querySelector('script'),null);
 assert.equal(starts,0);assert.equal(prepares,0);
 mark('proof_refresh_keeps_open_reader_focus_scroll_artifact_geometry_and_relation_selection_and_treats_text_as_data');
 await q('bd-start').click();assert.equal(prepares,1);assert.equal(starts,0);assert.equal(controller.getState().mission.id,child.id);
 assert.equal(q('bd-start').textContent,'Uruchom weryfikację');assert(!q('bd-start').disabled);assert(q('bd-goal').readOnly);assert(q('bd-discover-sources').disabled);
 assert(host.querySelector('[data-view-key="verification-preview"]').textContent.includes('30 min'));
 assert(host.querySelector('[data-view-key="verification-preview"]').textContent.includes('compiled-five-phase-program'));
 assert(q('bd-preview-shell').open);assert(host.querySelector('[data-mission-id="'+parent.id+'"]'));assert(host.querySelector('[data-mission-id="'+child.id+'"]'));
 assert(q('bd-outline').textContent.includes('Program weryfikacji'));assert(!q('bd-outline').textContent.includes('Najpierw rozpisanie zadania'));
 assert.equal(host.querySelectorAll('[data-stage="outline"]').length,0);assert.equal(host.querySelectorAll('[data-stage="plan"]').length,0);assert.equal(host.querySelectorAll('[data-stage="worker"]').length,0);
 assert(host.querySelector('[data-stage="verify"]'));assert(host.querySelector('#bd-verification-parent').textContent.includes(parent.id));
 await q('bd-preview').click();assert.equal(prepares,1);assert.equal(starts,0);assert.equal(controller.getState().mission.id,child.id);
 for(let n=0;n<3;n++){for(const tick of timers.values())tick();await settle();}assert.equal(starts,0);assert.equal(prepares,1);
 assert(!calls.some(row=>row.url==='/api/development/prepare'||row.url==='/api/development/sources/discover'));
 mark('prepare_creates_a_linked_child_preview_with_its_budget_and_requires_a_separate_start_without_local_outline_or_replanning');
 const childPanel=host.querySelector('[data-view-key="verification-control"]');
 await q('bd-start').click();assert.equal(starts,1);assert.equal(prepares,1);assert(q('bd-start').disabled);
 assert.equal(host.querySelector('[data-stage="verify"]').getAttribute('aria-current'),'step');
 child={...child,state:'CHANGES_APPLIED',revision:3,worker_stage:'RECONCILE_CHANGES',verification_control:{...child.verification_control,status:'COMPLETE',can_start:false,
  checks:{syntax:'PASS',behavioral_tests:'PASS'},review_verdict:'APPROVE',missing:[],unverified:[],next_step:'Odczytano zapis sprawdzonego kandydata.'}};
 await controller.refresh();assert.strictEqual(host.querySelector('[data-view-key="verification-control"]'),childPanel);assert(childPanel.textContent.includes('zachowanie PASS'));
 assert.equal(host.querySelector('[data-stage="write"]').classList.contains('bd-stage-done'),true);assert.equal(starts,1);
 await q('bd-verification-parent').click();assert.equal(controller.getState().mission.id,parent.id);assert.equal(controller.getState().intentId,parent.id);assert.equal(controller.getState().mission.state,'BLOCKED');
 assert.equal(starts,1);assert(host.querySelector('[data-mission-id="'+child.id+'"]'));controller.destroy();
 mark('only_explicit_child_start_activates_verification_and_parent_history_remains_readable_after_completion');
 // A lost preparation acknowledgement must reuse one exact child request.
 let attempt=0,created=null;const retryCalls=[];const retryHost=e('div','verification-preparation-recovery',body);
 const retryApi=async(url,args)=>{
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(parent)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(parent)};
  if(url==='/api/functional-spaces/changes.get')return {bundle:structuredClone(parent.change_bundle)};
  if(url==='/api/development/verification/prepare'){
   retryCalls.push(structuredClone(args));attempt++;
   if(!created)created=baseChild(args.id);
   if(attempt===1)throw Error('PREPARATION_ACK_LOST');
   if(attempt===2)return {run:{...structuredClone(created),id:'foreign-child'}};
   return {run:structuredClone(created)};
  }
  throw Error('Preparation may not activate or replan: '+url);
 };
 const retry=ctx.mountBranchDevelopment({host:retryHost,context:{...context,project_id:'verification-preparation-recovery'},client:ctx.createBranchClient(retryApi)});await settle();
 await retryHost.querySelector('[data-mission-id="'+parent.id+'"]').click();
 const retryStart=retryHost.querySelector('#bd-start');await retryStart.click();assert.equal(retry.getState().mission.id,parent.id);assert.equal(retry.getState().pendingVerificationPreparations.length,1);
 await retryStart.click();assert(retryHost.querySelector('#bd-status').textContent.includes('VERIFICATION_PREPARATION_IDENTITY_MISMATCH'));assert.equal(retry.getState().mission.id,parent.id);
 await retryStart.click();assert.equal(retry.getState().mission.id,created.id);assert.equal(retry.getState().pendingVerificationPreparations.length,0);
 assert.deepStrictEqual(plain(retryCalls[0]),plain(retryCalls[1]));assert.deepStrictEqual(plain(retryCalls[1]),plain(retryCalls[2]));retry.destroy();
 mark('lost_acknowledgement_and_foreign_child_keep_parent_and_reuse_one_exact_preparation_identity_without_activation');
 const denied={...structuredClone(parent),id:'owner-denied',verification_control:{...structuredClone(parent.verification_control),can_prepare:false,status:'BLOCKED',reason:'SOURCE_CHANGED',next_step:'Bieżące źródła różnią się od przypiętej wersji.'}};
 const denyHost=e('div','verification-owner-denied',body);let deniedStarts=0;
 const denyClient={async list(){return {items:[structuredClone(denied)]};},async get(){return structuredClone(denied);},async observe(){return structuredClone(denied);},async prepareVerification(){deniedStarts++;throw Error('Owner denied preparation');}};
 const deny=ctx.mountBranchDevelopment({host:denyHost,context:{...context,project_id:'verification-owner-denied'},client:denyClient});await settle();await denyHost.querySelector('[data-mission-id="owner-denied"]').click();
 assert(denyHost.querySelector('#bd-start').disabled);assert(denyHost.querySelector('[data-view-key="verification-control"]').textContent.includes('Bieżące źródła różnią'));
 assert.equal(deniedStarts,0);deny.destroy();assert.equal(timers.size,0);
 mark('owner_blocked_verification_exposes_specific_next_step_without_a_source_reselection_or_invented_activation_action');
 // Restart/readback may expose ADMITTED or an owner-declared review gap, never a new preparation.
 const admittedHost=e('div','verification-admitted-child',body);let admittedCalls=0;
 let admitted={...baseChild('verification-admitted'),state:'ADMITTED',revision:2};
 const admittedApi=async(url,args)=>{
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(admitted)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(admitted)};
  if(url==='/api/functional-spaces/changes.get')return {bundle:structuredClone(parent.change_bundle)};
  if(url==='/api/development/start'){
   admittedCalls++;assert.equal(args.id,'verification-admitted');assert.equal(args.expected_digest,admitted.digest);
   if(admittedCalls===1)throw Error('ADMITTED_ACK_LOST');
   admitted={...admitted,state:'REVIEW_PENDING',revision:admitted.revision+1,worker_stage:'SAAS_VERIFICATION_REVIEW',
    verification_control:{...admitted.verification_control,status:'RUNNING',can_start:admittedCalls===2,next_step:'Odczytaj lub jawnie kontynuuj ten sam program.'}};
   return {run:structuredClone(admitted)};
  }
  throw Error('Admitted continuation must never prepare/execute unrelated work: '+url);
 };
 const admittedController=ctx.mountBranchDevelopment({host:admittedHost,context:{...context,project_id:'verification-admitted-child'},client:ctx.createBranchClient(admittedApi)});await settle();
 await admittedHost.querySelector('[data-mission-id="verification-admitted"]').click();
 const admittedStart=admittedHost.querySelector('#bd-start');assert(!admittedStart.disabled);assert.equal(admittedStart.textContent,'Uruchom weryfikację');
 await admittedStart.click();assert.equal(admittedController.getState().mission.id,'verification-admitted');assert.equal(admittedCalls,1);assert(!admittedStart.disabled);
 await admittedStart.click();assert.equal(admittedCalls,2);assert.equal(admittedController.getState().mission.state,'REVIEW_PENDING');assert(!admittedStart.disabled);
 await admittedStart.click();assert.equal(admittedCalls,3);assert(admittedStart.disabled);admittedController.destroy();
 mark('admitted_and_owner_declared_review_gap_continue_the_exact_child_after_lost_ack_without_regular_preparation');
 // Unknown writes offer only explicitly allowed owner reconciliation, never generic bundle execution.
 const readHost=e('div','verification-owner-readback',body);let readCalls=0;
 let unread={...baseChild('verification-owner-readback'),state:'OUTCOME_UNKNOWN',revision:7,worker_stage:'APPLY_CHANGES',
  saas_review:{verdict:'APPROVE'},verification_control:{...baseChild('unused').verification_control,status:'BLOCKED',can_start:false,can_reconcile:true,review_verdict:'APPROVE',next_step:'Odczytaj istniejący zapis; nie zapisuj ponownie.'}};
 const readApi=async(url,args)=>{
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(unread)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(unread)};
  if(url==='/api/functional-spaces/changes.get')return {bundle:structuredClone(parent.change_bundle)};
  if(url==='/api/development/worker/reconcile'){
   readCalls++;assert.deepStrictEqual(plain(args),{id:'verification-owner-readback',expected_revision:7});
   if(readCalls===1)return {run:{...structuredClone(unread),id:'foreign-readback'}};
   unread={...unread,state:'CHANGES_APPLIED',revision:8,verification_control:{...unread.verification_control,status:'COMPLETE',can_reconcile:false,checks:{syntax:'PASS',behavioral_tests:'PASS'}}};
   return {run:structuredClone(unread)};
  }
  throw Error('Readback must not activate, send or write: '+url);
 };
 const readController=ctx.mountBranchDevelopment({host:readHost,context:{...context,project_id:'verification-owner-readback'},client:ctx.createBranchClient(readApi)});await settle();
 await readHost.querySelector('[data-mission-id="verification-owner-readback"]').click();assert(readHost.querySelector('#bd-start').disabled);
 assert.equal(readHost.querySelector('#bd-execute-changes'),null);assert.equal(readHost.querySelector('#bd-reconcile-worker'),null);assert.equal(readCalls,0);
 await readHost.querySelector('#bd-verification-readback').click();assert.equal(readController.getState().mission.state,'OUTCOME_UNKNOWN');assert(readHost.querySelector('#bd-status').textContent.includes('VERIFICATION_READBACK_IDENTITY_MISMATCH'));
 await readHost.querySelector('#bd-verification-readback').click();assert.equal(readCalls,2);assert.equal(readController.getState().mission.state,'CHANGES_APPLIED');assert.equal(readHost.querySelector('#bd-verification-readback'),null);
 readController.destroy();assert.equal(timers.size,0);
 mark('owner_declared_write_readback_validates_child_identity_without_generic_bundle_write_or_model_activation');
 console.log(JSON.stringify({status:'PASS',qualification:'UNSENT_REVIEW_WITH_PRODUCTION_CLIENT_AND_STRICT_DOM;NO_NATIVE_LAYOUT_OR_REAL_MODEL_CALLS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
