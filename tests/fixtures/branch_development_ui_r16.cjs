/* Production mission view/client against strict DOM and controlled network
 * completions. This fixture does not assert native pixels or SaaS access. */
const fs = require('node:fs');
const path = require('node:path');
const harness = fs.readFileSync(path.join(__dirname, 'r13_self_model_ui.cjs'), 'utf8');
const marker = 'const catalog=';
if (!harness.includes(marker)) throw Error('Missing strict DOM harness boundary');
const tests = String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 const timers=new Map(),emitted=[];let timerSerial=0,uuid=0;
 const window={dispatchEvent:event=>emitted.push(event)};
 const ctx=vm.createContext({document,window,structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 const source=fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8');
 vm.runInContext(source.replace(/^export /gm,''),ctx);
 const {mountBranchDevelopment,createBranchClient,safeSaaSURL,visibleBranch,branchContextKey}=ctx;
 const calls=[];
 const context={project_id:'P',project_revision:8,object_id:'A',artifact_id:'A',revision:3,digest:'pinned-a',selection_type:'artifact',label:'Core branch',
  subject:{ref:{kind:'SOURCE_FILE',id:'core.py'},context:{source_sha:'abc'}},
  project:{artifacts:[{id:'A',name:'A',parent_id:null},{id:'B',name:'B',parent_id:'A'},{id:'X',name:'X',parent_id:null}],relations:[{id:'AB',source:'A',target:'B'},{id:'AX',source:'A',target:'X'}]}};
 const api=async(url,args)=>{calls.push({url,args:structuredClone(args)});if(url.startsWith('/api/development/runs?'))return {has_more:true,items:[{id:'r1',subject_ref:{kind:'SOURCE_FILE',id:'core.py'}},{id:'r2',subject_ref:{kind:'SOURCE_FILE',id:'helper.py'}}]};return {run:{id:args?.id||'r1',digest:'d1'}};};
 const client=createBranchClient(api);
 await client.prepare({id:'intent',description:'Improve it',context});
 assert.deepStrictEqual(plain(calls.at(-1)),{url:'/api/development/prepare',args:{id:'intent',description:'Improve it',ref:context.subject.ref,context:context.subject.context}});
 await client.prepare({id:'implement-intent',description:'Add comment',context,execution_mode:'IMPLEMENT'});assert.equal(calls.at(-1).args.execution_mode,'IMPLEMENT');
 context.subject.context.source_sha='updated';assert.equal(calls.at(-1).args.context.source_sha,'abc');
 assert.throws(()=>client.prepare({description:'bad',context:{}}),/tożsamości/);
 await client.start({id:'run',digest:'exact'});assert.deepStrictEqual(plain(calls.at(-1).args),{id:'run',expected_digest:'exact'});
 assert.deepStrictEqual(plain(await client.list(context)),{items:[{id:'r1',subject_ref:{kind:'SOURCE_FILE',id:'core.py'}}],has_more:true});
 const historyURL=new URL(calls.at(-1).url,'http://fixture.invalid');assert.deepStrictEqual(JSON.parse(historyURL.searchParams.get('ref')),context.subject.ref);assert.equal(historyURL.searchParams.get('limit'),'50');
 await client.observe('readback-id');assert.deepStrictEqual(plain(calls.at(-1)),{url:'/api/development/observe',args:{id:'readback-id'}});
 await client.cancel({id:'run',revision:9});assert.deepStrictEqual(plain(calls.at(-1).args),{id:'run',expected_revision:9});
 await client.prepareChanges({id:'run',result_digest:'plan-sha'});assert.deepStrictEqual(plain(calls.at(-1).args),{id:'run',expected_plan_digest:'plan-sha'});
 await client.bundleAction('execute',{id:'bundle',revision:6});assert.deepStrictEqual(plain(calls.at(-1)),{url:'/api/functional-spaces/changes.execute',args:{id:'bundle',expected_revision:6}});mark('client_keeps_exact_reference_digest_revision_and_existing_change_owner');
 const native='https://chatgpt.com/c/thread-1';assert.equal(safeSaaSURL(native),native);
 assert(safeSaaSURL('https://chatgpt.com/g/g-p-test-project/c/thread-1/'));
 for(const url of ['https://evil.test/c/thread','https://chatgpt.com:443/c/thread?secret=x','https://chatgpt.com:443/c/thread','https://chatgpt.com:8888/c/thread','https://me:secret@chatgpt.com/c/thread','https://chatgpt.com/c/thread#fragment','https://chatgpt.com/evil/c/thread','javascript:alert(1)'])assert.equal(safeSaaSURL(url),null,url);
 mark('native_thread_link_has_same_strict_path_origin_and_no_query_as_broker');
 assert.deepStrictEqual(plain(visibleBranch(context)),{nodes:context.project.artifacts.slice(0,2),relations:[context.project.relations[0]],truncated:false});
 assert.deepStrictEqual(plain(visibleBranch({...context,selection_type:'relation'})),{nodes:[],relations:[],truncated:false});
 assert.notEqual(branchContextKey(context),branchContextKey({...context,digest:'new'}));mark('view_scope_is_selected_subtree_and_context_identity_changes_with_pin');
 const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return{promise,resolve,reject};};
 const host=e('div','branch-test',body);let prepareCalls=[],startCalls=[],currentRun=null,startGate=null,prepareGate=null,refreshGate=null,bundleActions=0,getCalls=0;
 const baseRun={id:'development-view',digest:'prepared-digest',description:'Make core clearer',state:'PREPARED',revision:1,branch:{complete_subtree:true,nodes:context.project.artifacts.slice(0,2),relations:[context.project.relations[0]]},prompt:'Pinned context only',subject_ref:context.subject.ref};
 const viewClient={
  async prepare(args){prepareCalls.push(structuredClone(args));if(prepareGate)return prepareGate.promise;currentRun={...structuredClone(baseRun),id:args.id};return structuredClone(currentRun);},
  async start(run){startCalls.push(structuredClone(run));if(startGate)return startGate.promise;currentRun={...structuredClone(run),state:'SUBMITTED',revision:3,transport:{state:'QUEUED'}};return structuredClone(currentRun);},
  async get(id){getCalls++;if(refreshGate)return refreshGate.promise;return structuredClone(currentRun||{...baseRun,id});},
  async list(){return {items:[]};},
  async cancel(run){currentRun={...run,state:'CANCELLED'};return structuredClone(currentRun);},
  async prepareChanges(run){currentRun={...run,state:'CHANGES_PREPARED',change_bundle:{id:'bundle'}};return {run:structuredClone(currentRun),bundle:{id:'bundle',revision:1,status:'PLANNED',steps:[{path:'core.py',preview:{diff:'- old\n+ new'}}]}};},
  async bundleAction(operation,bundle){bundleActions++;return {bundle:{...bundle,revision:2,status:'APPLIED',receipts:[{path:'core.py'}]},runtime_effect:'SOURCE_CHANGED'};}
 };
 const controller=mountBranchDevelopment({host,context,client:viewClient});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 assert(!q('bd-budget-max_tasks').disabled);assert(q('bd-budgets').textContent.includes('Budżet'));
 assert(q('bd-start').disabled);q('bd-goal').value='Make core clearer';await q('bd-goal').fire('input');
 await q('bd-preview').click();assert.equal(prepareCalls.length,1);assert.equal(startCalls.length,0);assert(q('bd-preview-result').textContent.includes('Pinned context only'));
 assert.equal(prepareCalls[0].execution_mode,'IMPLEMENT');assert.equal(prepareCalls[0].budget.max_tasks,4);assert.equal(prepareCalls[0].budget.max_seconds,3600);mark('budget_is_visible_and_bound_to_preparation');assert.equal(prepareCalls[0].context.object_id,'A');mark('preview_pins_selected_branch_and_never_starts_background_send');
 startGate=deferred();const pending=q('bd-start').click();await settle();await q('bd-start').click();
 assert.equal(startCalls.length,1);assert(q('bd-goal').readOnly);assert(q('bd-start').disabled);
 currentRun={...baseRun,id:prepareCalls[0].id,state:'BLOCKED',reason:'PROFILE_IN_USE',revision:2};startGate.resolve(structuredClone(currentRun));await pending;startGate=null;
 assert(q('bd-progress').textContent.includes('PROFILE_IN_USE'));assert(q('bd-status').textContent.includes('czeka'));assert(!q('bd-status').textContent.includes('została uruchomiona'));
 assert(!q('bd-start').disabled);assert.equal(q('bd-start').textContent,'Wznów tę misję');
 await q('bd-start').click();assert.equal(startCalls.length,2);assert.equal(prepareCalls.length,1);assert.equal(startCalls[1].id,startCalls[0].id);assert.equal(startCalls[1].digest,startCalls[0].digest);
 assert(q('bd-goal').readOnly);assert(q('bd-start').disabled);mark('single_flight_and_blocked_retry_keep_same_intent_and_show_actual_reason');
 currentRun={...currentRun,state:'PLAN_READY',revision:4,transport:{native_url:native},result_digest:'plan-digest',result:{title:'Core plan',summary:'Explain the change',steps:[{id:'s1',title:'Name the contract',description:'Clarify names',source_refs:['core.py'],target_refs:['A'],depends_on:[],verification:['Read back exact bytes']}],unknowns:[],changes:[{path:'core.py',content:'new'}]}};
 await controller.refresh();assert(q('bd-result').textContent.includes('Core plan'));assert(q('bd-result').textContent.includes('core.py'));assert(q('bd-result').textContent.includes('Read back exact bytes'));
 assert.equal(q('bd-progress').querySelector('a').getAttribute('href'),native);assert.equal(bundleActions,0);
 await q('bd-prepare-changes').click();assert(q('bd-result').textContent.includes('- old'));assert.equal(bundleActions,0);
 await q('bd-execute-changes').click();assert.equal(bundleActions,1);assert(q('bd-execute-changes').disabled);assert(emitted.some(event=>event.type==='lion:sourcechanged'));
 mark('validated_plan_exposes_scope_verification_and_explicit_existing_source_bundle_effect');
 // A stale read must not attach to a new description or a destroyed mount.
 refreshGate=deferred();const staleRead=controller.refresh();await settle();await q('bd-new-description').click();
 q('bd-goal').value='A newer goal';await q('bd-goal').fire('input');refreshGate.resolve({...currentRun,id:'OBSOLETE'});await staleRead;refreshGate=null;
 assert.equal(controller.getState().mission,null);assert.equal(q('bd-goal').value,'A newer goal');assert(!host.textContent.includes('OBSOLETE'));
 prepareGate=deferred();const stalePrepare=q('bd-start').click();await settle();controller.destroy();
 const nextContext={...context,object_id:'B',artifact_id:'B',digest:'different',label:'Second branch',subject:{ref:{kind:'SOURCE_FILE',id:'helper.py'},context:{}}};
 const next=mountBranchDevelopment({host,context:nextContext,client:viewClient});await settle();
 prepareGate.resolve({...baseRun,id:'OBSOLETE'});await stalePrepare;prepareGate=null;
 assert.equal(startCalls.length,2);assert(host.textContent.includes('Second branch'));assert(!host.textContent.includes('OBSOLETE'));assert.equal(next.getState().goal,'');
 mark('late_read_and_late_prepare_cannot_replace_new_description_or_new_branch');
 // An uncertain transport is observable and cannot be started again.
 currentRun={...baseRun,id:'uncertain',state:'OUTCOME_UNKNOWN',reason:'READBACK_REQUIRED'};
 next.getState();q('bd-goal').value='A finite question';await q('bd-goal').fire('input');
 await q('bd-preview').click();currentRun={...currentRun,id:prepareCalls.at(-1).id,state:'OUTCOME_UNKNOWN',reason:'READBACK_REQUIRED'};
 const getCountBeforeObserve=getCalls;let observeCalls=0;viewClient.observe=async id=>{observeCalls++;assert.equal(id,currentRun.id);return structuredClone(currentRun);};
 await next.refresh();assert.equal(observeCalls,1);assert.equal(getCalls,getCountBeforeObserve);assert(getCountBeforeObserve>0);mark('refresh_consumes_same_run_readback_and_falls_back_to_get_only_for_supplied_legacy_clients');
 assert(q('bd-start').disabled);assert(!host.querySelector('#bd-new-description'));assert(q('bd-progress').textContent.includes('nie jest ponawiana automatycznie'));
 mark('uncertain_send_has_no_retry_or_new_intent_control');
 currentRun={...currentRun,state:'REVIEW_PENDING',execution_mode:'IMPLEMENT',verification_contract:'lion.source-verification/v2',
  result:{title:'Work order',summary:'Proposed change',steps:[],unknowns:[],changes:[]},local_worker:{output_digest:'worker-result'},
  review_package:{checks:{syntax:'PASS',behavioral_tests:'NOT_RUN'}}};
 await next.refresh();assert(q('bd-progress').textContent.includes('SaaS ocenia zmianę workera'));
 assert(q('bd-progress').textContent.includes('Ocena SaaS'));assert(q('bd-result').textContent.includes('NOT_RUN'));
 assert(q('bd-start').disabled);assert.equal(bundleActions,1);
 mark('review_is_visible_separately_from_worker_static_checks_and_source_write');
 currentRun={...currentRun,logical_fleet:[{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'AWAITING_SAAS'},{id:'drone:builder-01',name:'Konstruktor 1',provider:'LOCAL',state:'PROPOSED'}],
  tasks:{t1:{spec:{drone_id:'drone:builder-01',depends_on:[]},state:'PROPOSED'}},budget_observation:{remaining_seconds:125,task_limit:4,tasks_proposed:1,stage:'SAAS_REVIEW',packet_index:2,packet_count:3,calls_admitted:6,worker_parallel_limit:2}};
 await next.refresh();assert(q('bd-progress').textContent.includes('Flota logiczna'));assert(q('bd-progress').textContent.includes('2:05'));assert(q('bd-progress').textContent.includes('pakiet 2/3'));
 assert(host.querySelector('.bd-drone-active'));assert(q('bd-budget-max_tasks').disabled);await host.querySelector('.bd-drone').click();assert(q('bd-progress').textContent.includes('AWAITING_SAAS'));
 mark('fleet_displays_real_roles_tasks_budget_and_clickable_inspector');
 currentRun={...currentRun,state:'REJECTED',reason:'FLEET_REPAIR_BUDGET_EXHAUSTED',budget_observation:{...currentRun.budget_observation,transport_phase:'WAITING_RESPONSE',packet_index:3,response_relay:{turn_status:'COMPLETED',status:'READY_TO_FORWARD'}}};
 await next.refresh();assert(!host.querySelector('.bd-drone-active'));
 const stoppedFleet=host.querySelector('.bd-fleet-budget');
 assert(stoppedFleet.textContent.includes('Odpowiedź wymaga poprawy'));assert(stoppedFleet.textContent.includes('FLEET_REPAIR_BUDGET_EXHAUSTED'));
 for(const stale of ['oczekiwanie','odbiór przez broker','pakiet 3/3'])assert(!stoppedFleet.textContent.includes(stale),stoppedFleet.textContent);
 assert(host.querySelector('.bd-fleet-top').textContent.includes('zatrzymano'));assert(!host.querySelector('.bd-fleet-top').textContent.includes('budżet 2:05'));
 mark('terminal_fleet_does_not_animate_running_work');
 currentRun={...currentRun,state:'REVIEW_PENDING',observations:{event_count:2,events:[
  {seq:1,at:'2026-10-20T15:16:26Z',stage:'SAAS_PLAN',level:'INFO',message:'Rozpoczęto: Plan SaaS',data:{}},
  {seq:2,at:'2026-10-20T15:20:32Z',stage:'SAAS_PLAN',level:'INFO',message:'Odebrano odpowiedź: Plan SaaS',data:{duration_seconds:246}}],
  counts:{delivered:1,proposed:0,errors:0},references:[{label:'Plan SaaS',closed_count:1,mean_seconds:246,median_seconds:246,p90_seconds:246,sample_count:1,excluded_count:0}],
  active:[{stage:'SAAS_REVIEW',status:'RUNNING',elapsed_seconds:60,mean_seconds:246,sample_count:1,estimated_remaining_seconds:186,past_observed_range:false}]}};
 await next.refresh();assert(q('bd-activity-log').textContent.includes('Odebrano odpowiedź'));assert(q('bd-progress').textContent.includes('średnia 4 min 6 s'));
 const journal=q('bd-activity-log');await next.refresh();assert.equal(q('bd-activity-log'),journal);assert.equal(journal.children.length,2);
 assert(q('bd-progress').textContent.includes('szacunkowo jeszcze 3 min 6 s'));mark('durable_activity_and_empirical_reference_render_without_duplicate_poll_rows');
 const identityDetail=q('bd-progress').querySelector('details[data-view-key="details:Rozmowa aplikacji i kanoniczna rozmowa ai_platform"]');
 assert(identityDetail);identityDetail.open=true;const identitySummary=identityDetail.querySelector('summary');identitySummary.focus();identityDetail.querySelector('pre').scrollTop=17;
 const stableSolid=host.querySelector('[data-scene-node="drone:architect"]');assert(stableSolid);
 const sceneSnapshot=plain(ctx.fleetSceneModel({...currentRun,source_pins:[{path:'core.py',sha256:'abc'}]}));
 assert(sceneSnapshot.nodes.some(n=>n.kind==='ARTIFACT'));assert(sceneSnapshot.nodes.some(n=>n.kind==='DRONE'));assert(sceneSnapshot.nodes.some(n=>n.kind==='WORKER'));
 assert(sceneSnapshot.edges.some(e=>e.kind==='CONTEXT'));mark('fixed_scene_has_pinned_artifacts_logical_roles_and_real_task_invocations');
 await next.refresh();assert.strictEqual(q('bd-progress').querySelector('details[data-view-key="details:Rozmowa aplikacji i kanoniczna rozmowa ai_platform"]'),identityDetail);assert(identityDetail.open);assert.strictEqual(document.activeElement,identitySummary);assert.equal(identityDetail.querySelector('pre').scrollTop,17);
 mark('poll_preserves_native_details_identity_focus_and_json_scroll');
 assert.strictEqual(host.querySelector('[data-scene-node="drone:architect"]'),stableSolid);
 await stableSolid.click();assert(q('bd-progress').querySelector('.bd-fleet-inspector').textContent.includes('Architekt'));
 await next.refresh();assert(q('bd-progress').querySelector('.bd-fleet-inspector').textContent.includes('Architekt'));mark('scene_selection_and_inspector_survive_status_refresh');
 const responseControl=host.querySelector('[data-step="response"]');await responseControl.click();const responseJson=q('bd-preview-result').querySelector('details');responseJson.open=true;
 await next.refresh();assert.strictEqual(q('bd-preview-result').querySelector('details'),responseJson);assert(responseJson.open);mark('process_json_preview_stays_open_while_mission_animates');
 assert(!plain(ctx.fleetSceneModel({...currentRun,state:'CANCELLED'})).nodes.some(n=>n.active));mark('terminal_3d_scene_has_no_fictitious_activity');

 currentRun.observations.active[0].past_observed_range=true;currentRun.observations.active[0].estimated_remaining_seconds=null;
 await next.refresh();assert(q('bd-progress').textContent.includes('dłużej niż dotychczasowe pomiary'));mark('late_reference_is_visible_without_claiming_completion_or_extending_budget');

 viewClient.discoverSources=async args=>{assert.equal(args.id,currentRun.id);return {candidates:[{path:'core.py',sha256:'a'.repeat(64),bytes:40,reason:'SELECTED_SOURCE',matches:['core'],symbols:[],excerpt:{start_line:1,end_line:2,complete:true,content:'source'}},{path:'stats.py',sha256:'b'.repeat(64),bytes:12000,reason:'QUERY_AND_SOURCE_MATCH',matches:['summary'],symbols:[{name:'summarize',line:12}],excerpt:{start_line:10,end_line:15,complete:false,content:'def summarize(tasks):'}}],recommended:['stats.py'],coverage:{qualification:'BOUNDED'}};};
 currentRun={...currentRun,state:'NEEDS_SOURCE',result:{title:'Statystyki',summary:'Potrzebne źródła',steps:[],unknowns:['Brak rejestru wykonania.'],changes:[],worker_tasks:[]},source_gap:{missing:['Brak rejestru wykonania.']}};
 await next.refresh();assert(q('bd-progress').textContent.includes('Plan potrzebuje źródeł'));assert(q('bd-result').textContent.includes('Statystyki'));assert(!host.querySelector('.bd-drone-active'));
 mark('source_gap_preserves_plan_and_stops_activity_without_worker_replay');
 await q('bd-resolve-source-gap').click();assert(q('bd-functional-sources').textContent.includes('stats.py'));assert.equal(host.querySelectorAll('[data-source-path]').length,2);
 const candidateDetail=q('bd-functional-sources').querySelector('details');candidateDetail.open=true;await next.refresh();assert(candidateDetail.open);
 mark('source_candidates_have_checkboxes_symbols_and_stable_details');
 const startsBeforeScope=startCalls.length;await q('bd-use-functional-sources').click();assert.equal(startCalls.length,startsBeforeScope);
 assert.deepStrictEqual(plain(prepareCalls.at(-1).source_selection),[{path:'stats.py',sha256:'b'.repeat(64)}]);assert.equal(next.getState().mission,null);
 mark('new_scope_preparation_pins_selected_paths_and_never_auto_starts');
 currentRun={...currentRun,state:'TIMED_OUT',result:null,response_observation:{accepted_for_execution:false,response:'preserved SaaS answer'}};
 await next.refresh();assert(q('bd-result').textContent.includes('preserved SaaS answer'));
 assert(q('bd-result').textContent.includes('Limit tej misji minął'));assert(q('bd-start').disabled);assert.equal(startCalls.length,2);
 mark('expired_answer_is_readable_without_restarting_worker_or_source_effects');
 const closed=e('dialog','closed-dialog',body);host.remove();closed.append(host);const readsBefore=getCalls;for(const tick of timers.values())tick();await settle();assert.equal(getCalls,readsBefore);mark('closed_dialog_stops_ui_poll_without_retiring_background_mission');
 next.destroy();assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',qualification:'CONTROLLED_ASYNC_DOM_SURROGATE_NOT_BROWSER_OR_LIVE_SAAS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf(marker))+tests)(require,__dirname);
