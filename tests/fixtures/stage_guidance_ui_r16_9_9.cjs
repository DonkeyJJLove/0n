/* Stage-owned actions and messages over the real client UI; no providers. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<160;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 document.createElementNS=(namespace,tag)=>{const node=new Element(tag);node.namespaceURI=namespace;return node;};
 const timers=new Map();let timerSerial=0,serial=0,uuid=0;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 ctx.setMissionGeometry(JSON.parse(fs.readFileSync(path.join(__dirname,'mission_geometry_modeler_r16_9.json'),'utf8')).geometry);
 const context={object_id:'source-run',artifact_id:'source-run',revision:1,digest:'source-observation',selection_type:'artifact',label:'run_studio.py',
  record:{id:'source-run',name:'run_studio.py'},subject:{ref:{kind:'SOURCE_FILE',id:'run_studio.py'},context:{}},
  project:{artifacts:[{id:'source-run',name:'Launcher',path:'run_studio.py'}],relations:[]}};
 const obsolete='Odczytaj dokładny wynik workera. Nowe wykonanie wymaga osobnego programu i jawnego startu.';
 const workerDefault={policy:'SAVED_WORKER_CONTINUATION_V1',parent_id:null,status:'BLOCKED',can_prepare:false,can_start:false,can_readback:false,
  no_source_reselection:false,next_step:obsolete,reason:'SAVED_WORKER_SCOPE_REQUIRED',tasks:[]};
 const verificationDefault={policy:'SAVED_CANDIDATE_VERIFICATION_V1',can_prepare:false,can_start:false,no_source_reselection:false,
  next_step:'Wymagany jawny program i dowód z zarejestrowanego checkera;',checks:{},missing:[]};
 const base=state=>({id:'guidance-'+(++serial),state,revision:1,digest:'bound-'+serial,description:'Dodaj statystyki zakończenia programu.',
  execution_mode:'IMPLEMENT',workflow:'lion.fleet-development/v1',outline_policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',
  subject_ref:context.subject.ref,budget:{max_seconds:1800,worker_seconds:300,review_seconds:300},
  source_pins:[{path:'run_studio.py',sha256:'a'.repeat(64)}],branch:{nodes:context.project.artifacts,relations:[]},tasks:{},
  worker_control:structuredClone(workerDefault),verification_control:structuredClone(verificationDefault)});
 async function mount(mission,overrides={}){
  let current=structuredClone(mission);const calls=[];
  const record=(op,args)=>calls.push({op,args:args===undefined?undefined:structuredClone(args)});
  const client={async list(){return {items:[structuredClone(current)]};},async get(){record('get');return structuredClone(current);},
   async observe(){record('observe');return structuredClone(current);},
   async start(args){record('start',args);throw Error('Unexpected execution');},
   async prepare(args){record('prepare',args);return {...base('PREPARED'),id:args.id,description:args.description};},
   async discoverSources(args){record('discover',args);return {candidates:[],recommended:[],coverage:{}};},
   async readWorkerOutput(args){record('workerReadback',args);throw Error('Unexpected worker readback');},
   async prepareWorkerContinuation(args){record('workerPrepare',args);throw Error('Unexpected worker continuation');},
   async prepareVerification(args){record('verificationPrepare',args);throw Error('Unexpected verification preparation');},
   ...overrides};
  const host=e('div','guidance-host-'+serial,body),controller=ctx.mountBranchDevelopment({host,context:{...context,project_id:'guidance-'+serial},client});
  await settle();await host.querySelector('[data-mission-id="'+mission.id+'"]').click();await settle();
  return {host,controller,calls,client,set:value=>{current=structuredClone(value);},q:id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;}};
 }
 const next=ui=>ui.host.querySelector('[data-view-key="next-action"]').textContent;
 // Unqualified legacy projections must not invent a worker or proof phase.
 for(const state of ['PREPARED','LOCAL_OUTLINE_RUNNING','OUTLINE_READY','SENT']){
  const mission=base(state),ui=await mount(mission);
  assert(!next(ui).includes(obsolete));assert(!next(ui).includes('zarejestrowanego checkera'));
  assert.equal(ui.host.querySelector('[data-view-key="worker-output-control"]'),null);
  assert.equal(ctx.workerControlView(mission).stage,'NONE');
  if(state==='PREPARED')assert.equal(ui.q('bd-start').textContent,'Rozpisz lokalnie');
  if(state==='OUTLINE_READY'){assert.equal(ui.q('bd-start').textContent,'Uruchom flotę');assert(!ui.q('bd-start').disabled);}
  assert(!ui.calls.some(row=>['start','workerReadback','workerPrepare','verificationPrepare'].includes(row.op)));ui.controller.destroy();
 }
 mark('initial_outline_and_planning_ignore_unqualified_worker_and_verification_fallbacks_without_inventing_an_admitted_worker');
 for(const [status,outcome,label] of [['KNOWN_REJECTED','COMPLETED','Propozycja odrzucona'],['OUTPUT_LIMIT','TRUNCATED','Osiągnięto limit wyjścia']]){
  const value={...base('WORKER_FAILED'),worker_control:{...structuredClone(workerDefault),stage:'WORKER',applicable:true,hint_applicable:false,status,
   tasks:[{id:'t1',state:'FAILED',outcome,attempt_count:2,frames_complete:0,frame_limit:4,attempt_limit:2}]}};
  const ui=await mount(value),panel=ui.host.querySelector('[data-view-key="worker-output-control"]');assert(panel.textContent.includes(label));
  assert(!panel.textContent.includes(status==='KNOWN_REJECTED'?'Osiągnięto limit wyjścia':'Propozycja odrzucona'));
  assert(!ui.calls.some(row=>['start','workerReadback','workerPrepare'].includes(row.op)));ui.controller.destroy();
 }
 mark('proved_anchor_rejection_is_labelled_rejected_proposal_and_true_truncation_retains_its_output_limit_label');
 // The guidance text itself never controls dispatch: explicit normal start stays normal.
 let starts=0;const initial=base('PREPARED'),initialUI=await mount(initial,{async start(args){starts++;assert.equal(args.id,initial.id);return {...initial,state:'LOCAL_OUTLINE_RUNNING'};}});
 for(const tick of timers.values())tick();await settle();assert.equal(starts,0);
 await initialUI.q('bd-start').click();assert.equal(starts,1);assert(!initialUI.calls.some(row=>row.op==='workerReadback'));initialUI.controller.destroy();
 mark('only_explicit_normal_start_runs_initial_local_outline_and_worker_guidance_never_dispatches_or_halts_it');
 // Captured incident pattern: round 1 produced code/review; round 2 has no new invocation.
 const gap={...base('NEEDS_SOURCE'),candidate_round:2,worker_stage:'CONTEXT_PREFLIGHT',reason:'FLEET_REQUIRED_SOURCE_RANGE_UNAVAILABLE',
  tasks:{t1:{state:'WAITING_INPUT',spec:{drone_id:'drone:builder-01',order:{source_refs:['run_studio.py']}},worker_output:{state:'READY',attempts:[],frames:[]}}},
  candidate_history:[{candidate_round:1,tasks:{t1:{state:'PROPOSED',worker_output:{attempts:[{state:'COMPLETED'}]}}}}],
  coordination:{generation:1,next_step:'Uzupełnij wymagany zakres run_studio.py przed kolejnym wykonaniem.',needs:[{kind:'READ_RANGE',path:'run_studio.py',start_line:1,end_line:11,reason:'Wymagany zakres wymaga właściwego SHA.'}]},
  worker_control:{...structuredClone(workerDefault),stage:'NONE',applicable:false,hint_applicable:false,candidate_round:2,
   current_attempt_count:0,prior_attempt_count:1,tasks:[{id:'t1',state:'WAITING_INPUT',attempt_count:0,frames_complete:0,frame_limit:4,attempt_limit:2}]}};
 const gapUI=await mount(gap);assert(next(gapUI).includes('run_studio.py'));assert(!next(gapUI).includes(obsolete));
 assert(!gapUI.q('bd-discover-sources').disabled);assert(!gapUI.q('bd-start').disabled);assert.equal(gapUI.q('bd-start').textContent,'Przygotuj wymagane zakresy');
 const metrics=gapUI.host.querySelector('[data-view-key="worker-output-control"]').textContent;
 assert(metrics.includes('Runda kandydata: 2'));assert(metrics.includes('w tej rundzie: 0'));assert(metrics.includes('wcześniejszych rund: 1'));
 const geometry=gapUI.host.querySelector('[data-scene-node="artifact:run_studio.py"]');
 const details=gapUI.host.querySelector('[data-view-key="worker-output-control"] details');details.open=true;details.querySelector('summary').focus();details.querySelector('pre').scrollTop=17;
 gapUI.set({...gap,revision:2});await gapUI.controller.refresh();assert.strictEqual(gapUI.host.querySelector('[data-scene-node="artifact:run_studio.py"]'),geometry);
 assert(details.open);assert.equal(details.querySelector('pre').scrollTop,17);assert.strictEqual(document.activeElement,details.querySelector('summary'));
 await gapUI.q('bd-start').click();const prepared=gapUI.calls.find(row=>row.op==='prepare');assert(prepared);assert.equal(prepared.args.predecessor_id,gap.id);
 assert.deepStrictEqual(plain(prepared.args.source_selection),plain(gap.source_pins));assert(!gapUI.calls.some(row=>['start','workerPrepare','workerReadback'].includes(row.op)));gapUI.controller.destroy();
 mark('source_preflight_gap_preserves_round_history_and_exposes_source_correction_without_readback_or_inference_and_preserves_reader');
 // A proven saved-plan remedy is the only exception to generic source repair.
 const proved={...structuredClone(gap),id:'proved-repair-gap',worker_control:{...structuredClone(gap.worker_control),stage:'WORKER',applicable:true,hint_applicable:true,
  no_source_reselection:true,can_prepare:true,next_step:'Przygotuj kontynuację zachowanej korekty.',
  prepare:{parent_id:'proved-repair-gap',expected_parent_revision:1,expected_parent_digest:'p'.repeat(64),expected_tasks_digest:'t'.repeat(64)}}};
 let proofPrepare=0;const proofUI=await mount(proved,{async prepareWorkerContinuation(args){proofPrepare++;return {...proved,id:args.id,state:'PREPARED',
  worker_control:{...proved.worker_control,parent_id:proved.id,can_prepare:false,can_start:true,prepare:undefined}};}});
 assert.equal(proofUI.q('bd-start').textContent,'Przygotuj kontynuację workera');await proofUI.q('bd-start').click();assert.equal(proofPrepare,1);
 assert(!proofUI.calls.some(row=>['prepare','start','workerReadback'].includes(row.op)));assert.equal(proofUI.controller.getState().mission.worker_control.parent_id,proved.id);proofUI.controller.destroy();
 mark('only_owner_proven_repair_gap_uses_exact_saved_worker_preparation_and_still_requires_separate_start');
 const planningFailure={...base('NEEDS_CAPABILITY'),worker_stage:'PLAN_PREFLIGHT',reason:'LOCAL_INPUT_BUDGET_OR_TASK_DECOMPOSITION',
  tasks:{t1:{state:'QUEUED',spec:{drone_id:'drone:builder-01',order:{source_refs:['run_studio.py']}}}},
  coordination:{next_step:'Przeplanuj mniejsze zadania dla dostępnego wejścia.',needs:[{kind:'CAPABILITY',capability:'LOCAL_INPUT_BUDGET_OR_TASK_DECOMPOSITION',reason:'Zadanie przekracza wejście.'}]}};
 const failedUI=await mount(planningFailure);assert(next(failedUI).includes('Przeplanuj mniejsze zadania'));assert(!next(failedUI).includes(obsolete));
 assert.equal(failedUI.host.querySelector('[data-view-key="worker-output-control"]'),null);assert(!failedUI.q('bd-replan-context-budget').disabled);
 await failedUI.q('bd-replan-context-budget').click();assert(failedUI.calls.some(row=>row.op==='prepare'&&row.args.planning_strategy==='DECOMPOSE_REQUIRED_CONTEXT'));
 assert(!failedUI.calls.some(row=>['start','workerPrepare','workerReadback'].includes(row.op)));failedUI.controller.destroy();
 mark('planning_failure_exposes_its_actual_capability_and_bounded_replanning_action_without_inventing_worker_readback');
 const child={...base('WORKER_RUNNING'),id:'stage-child',outline_policy:undefined,worker_continuation_policy:'SAVED_WORKER_CONTINUATION_V1',
  worker_stage:'LOCAL_WORKER',candidate_round:1,local_worker:undefined,
  tasks:{t1:{state:'RUNNING',spec:{drone_id:'drone:builder-01',order:{source_refs:['run_studio.py']}}}},
  worker_control:{...structuredClone(workerDefault),parent_id:'saved-parent',stage:'WORKER',applicable:true,hint_applicable:true,status:'RUNNING',no_source_reselection:true,
   next_step:'Worker LOCAL wykonuje bieżącą jednostkę.',current_attempt_count:1,prior_attempt_count:0,
   tasks:[{id:'t1',state:'RUNNING',outcome:'IN_PROGRESS',attempt_count:1,frames_complete:0,frame_limit:4,attempt_limit:2,invocation_id:'exact-current',local_capacity:{context_tokens:8192,input_tokens:2100,effective_output_tokens:4096}}]}};
 const activeUI=await mount(child);assert(next(activeUI).includes('Worker LOCAL'));assert(activeUI.q('bd-start').disabled);assert(activeUI.q('bd-goal').readOnly);
 assert(activeUI.host.querySelector('[data-view-key="worker-output-control"]').textContent.includes('wejście: 2100'));
 const verified={...child,state:'WORKER_RUNNING',worker_stage:'VERIFY_CHANGES',local_worker:{output_digest:'saved-proposal'},
  worker_control:{...child.worker_control,stage:'VERIFY',applicable:false,hint_applicable:false,next_step:obsolete}};
 activeUI.set(verified);await activeUI.controller.refresh();assert(activeUI.host.querySelector('[data-stage="verify"]').getAttribute('aria-current')==='step');
 assert(next(activeUI).includes('sprawdza'));assert.equal(activeUI.q('bd-start').textContent,'Sprawdzanie kandydata…');assert(!next(activeUI).includes(obsolete));
 const review={...verified,state:'REVIEW_PENDING',worker_stage:'SAAS_REVIEW',worker_control:{...verified.worker_control,stage:'REVIEW'}};
 activeUI.set(review);await activeUI.controller.refresh();assert(next(activeUI).includes('ocena SaaS'));assert.equal(activeUI.q('bd-start').textContent,'Ocena SaaS…');
 assert.equal(activeUI.host.querySelector('[data-stage="review"]').getAttribute('aria-current'),'step');
 const write={...review,state:'WORKER_RUNNING',worker_stage:'APPLY_CHANGES',worker_control:{...review.worker_control,stage:'WRITE'}};
 activeUI.set(write);await activeUI.controller.refresh();assert(next(activeUI).includes('zapis i odczyt'));assert.equal(activeUI.q('bd-start').textContent,'Zapis i odczyt…');
 assert.equal(activeUI.host.querySelector('[data-stage="write"]').getAttribute('aria-current'),'step');assert(activeUI.q('bd-goal').readOnly);activeUI.controller.destroy();
 mark('worker_verify_review_and_source_owner_phases_have_distinct_guidance_and_rail_without_losing_immutable_child_identity');
 // A worker continuation can hand its preserved candidate to verification.
 const missing={...verified,state:'NEEDS_VERIFICATION',worker_stage:'VERIFY_CHANGES',candidate_changes:[{path:'run_studio.py',content:'# preserved candidate'}],
  verification_control:{...structuredClone(verificationDefault),candidate_digest:'c'.repeat(64),can_prepare:true,no_source_reselection:true,next_step:'Sprawdź zachowanego kandydata bez ponawiania workera.',
   prepare:{parent_id:verified.id,expected_parent_revision:1,expected_parent_digest:'p'.repeat(64),expected_candidate_digest:'c'.repeat(64)}}};
 let verificationPrepares=0;const missingUI=await mount(missing,{async prepareVerification(args){verificationPrepares++;return {...base('PREPARED'),id:args.id,
  verification_control:{...structuredClone(verificationDefault),parent_id:missing.id,can_start:true,no_source_reselection:true},worker_control:structuredClone(workerDefault)};}});
 assert.equal(missingUI.q('bd-start').textContent,'Sprawdź zachowanego kandydata');assert(!missingUI.q('bd-start').disabled);assert(next(missingUI).includes('Sprawdź zachowanego kandydata'));
 await missingUI.q('bd-start').click();assert.equal(verificationPrepares,1);assert(!missingUI.calls.some(row=>['start','workerReadback','workerPrepare'].includes(row.op)));
 assert.equal(missingUI.q('bd-start').textContent,'Uruchom weryfikację');assert(missingUI.q('bd-goal').readOnly);missingUI.controller.destroy();
 mark('missing_verification_of_worker_child_enables_the_verification_owner_preparation_and_requires_its_own_explicit_start');
 for(const state of ['CANCELLED','CHANGES_APPLIED']){
  const stopped={...child,state,worker_control:{...child.worker_control,stage:'WORKER',applicable:true,hint_applicable:true,can_start:true}};
  const ui=await mount(stopped);assert(!next(ui).includes(obsolete));assert(!next(ui).includes('Worker LOCAL wykonuje'));assert(ui.q('bd-start').disabled);
  assert(next(ui).includes(state==='CANCELLED'?'zatrzymana':'zapisana'));assert(ui.q('bd-goal').readOnly);ui.controller.destroy();
 }
 mark('cancelled_and_applied_children_report_terminal_results_without_worker_readback_instructions_or_reactivation');
 // A pending exact invocation remains read-only until its owner attests it.
 const pending={...child,state:'OUTCOME_UNKNOWN',worker_control:{...child.worker_control,stage:'WORKER',status:'WAITING_READBACK',can_readback:true,
  readback:{id:child.id,expected_revision:1,expected_tasks_digest:'r'.repeat(64)},next_step:'Odczytaj dokładnie wskazane wywołanie.'}};
 let reads=0;const pendingUI=await mount(pending,{async readWorkerOutput(args){reads++;assert.deepStrictEqual(plain(args),plain(pending.worker_control.readback));return structuredClone(pending);}});
 for(const tick of timers.values())tick();await settle();assert.equal(reads,0);assert.equal(pendingUI.q('bd-start').textContent,'Odczytaj wynik workera');
 await pendingUI.q('bd-start').click();assert.equal(reads,1);assert(!pendingUI.calls.some(row=>['start','prepare','workerPrepare'].includes(row.op)));pendingUI.controller.destroy();
 mark('unknown_worker_exposes_only_exact_owner_readback_and_polling_never_starts_or_prepares_any_inference');
 assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_UI_AND_STRICT_DOM;NO_PROVIDERS_OR_NATIVE_LAYOUT',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
