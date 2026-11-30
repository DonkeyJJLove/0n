/* Production LOCAL outline control, exact owner readback and bounded recovery.
 * Strict DOM and HTTP doubles only; no inference, SaaS, or project writes. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 document.createElementNS=(namespace,tag)=>{const node=new Element(tag);node.namespaceURI=namespace;return node;};
 const timers=new Map(),calls=[];let timerSerial=0,uuid=0,currentRun=null,startCount=0,saasCount=0,observeCount=0,ownerReads=0,readMode='UNKNOWN',releaseRead=null,readPromise=null;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 ctx.setMissionGeometry(JSON.parse(fs.readFileSync(path.join(__dirname,'mission_geometry_modeler_r16_9.json'),'utf8')).geometry);
 const context={project_id:'P-outline-r1692',object_id:'A',artifact_id:'A',revision:1,digest:'owner-source',selection_type:'artifact',label:'Selected source',record:{id:'A',name:'Selected source'},
  subject:{ref:{kind:'SOURCE_FILE',id:'core.py'},context:{}},project:{artifacts:[{id:'A',name:'Core',path:'core.py'},{id:'B',name:'Helper',path:'helper.py'}],relations:[{id:'AB',kind:'calls',source:{artifact_id:'A'},target:{artifact_id:'B'}}]}};
 const pins=[{path:'core.py',sha256:'a'.repeat(64)},{path:'helper.py',sha256:'b'.repeat(64)}],goal='Dodaj podsumowanie działania programu.';
 const control=(classification,count,options={})=>({policy:'LOCAL_OUTLINE_BOUNDED_RECOVERY_V1',classification,attempt_count:count,max_attempts:2,remaining:Math.max(0,2-count),token_schedule:[2048,4096],maximum_total_output_tokens:6144,reason:options.reason||'',progress:options.progress||'',
   readback:{allowed:classification==='OUTCOME_UNKNOWN',invocation_id:'local-attempt-'+Math.max(1,count),invocation_context_digest:'input-'+Math.max(1,count)},repair:{allowed:classification==='REPAIR_READY'},successor:{allowed:false},...options});
 const base={description:goal,execution_mode:'IMPLEMENT',state:'PREPARED',digest:'program-admission',revision:1,outline_policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',outline_recovery_policy:'LOCAL_OUTLINE_BOUNDED_RECOVERY_V1',deadline_unix:1800000000,outline_deadline_unix:1799998500,budget:{max_seconds:1800},
   source_pins:pins,branch:{nodes:context.project.artifacts,relations:context.project.relations},logical_fleet:[{id:'drone:analyst',name:'Analityk',provider:'LOCAL',state:'INFERENCE'},{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'DECLARED'}],outline_control:control('READY',0)};
 const valid=()=>({...currentRun,state:'OUTLINE_READY',revision:currentRun.revision+1,outline_control:control('VALID',2),task_outline:{proposal:{title:'Zarys zadania',summary:'Dodaj końcowe podsumowanie.',steps:[],needs:[],unknowns:[]},provenance:{input_digest:'pinned-input'}}});
 const api=async(url,args)=>{calls.push({url,args:args===undefined?undefined:structuredClone(args)});
  if(url.startsWith('/api/development/runs?'))return {items:currentRun?[structuredClone(currentRun)]:[]};
  if(url==='/api/development/prepare'){currentRun={...structuredClone(base),id:args.id,description:args.description};return {run:structuredClone(currentRun)};}
  if(url==='/api/development/start'){startCount++;assert.equal(args.id,currentRun.id);assert.equal(args.expected_digest,'program-admission');
   if(currentRun.state==='OUTLINE_READY'){saasCount++;currentRun={...currentRun,state:'SUBMITTED'};}
   else {assert(['PREPARED','OUTLINE_REPAIR_READY'].includes(currentRun.state));const count=currentRun.state==='OUTLINE_REPAIR_READY'?2:1;currentRun={...currentRun,state:'LOCAL_OUTLINE_RUNNING',outline_control:control('RUNNING',count,{progress:count===1?'Pierwsza dopuszczona próba.':'Druga dopuszczona próba, ten sam termin.'})};}
   return {run:structuredClone(currentRun)};
  }
  if(url==='/api/development/observe'){observeCount++;return {run:structuredClone(currentRun)};}
  if(url==='/api/development/outline-readback'){
   ownerReads++;assert.deepStrictEqual(plain(args),{id:currentRun.id,expected_revision:currentRun.revision,invocation_id:currentRun.outline_control.readback.invocation_id,invocation_context_digest:currentRun.outline_control.readback.invocation_context_digest});
   if(readPromise)await readPromise;
   if(readMode==='ERROR')throw Error('LOCAL_OWNER_READBACK_UNAVAILABLE');
   if(readMode==='FOREIGN')return {run:{...structuredClone(currentRun),id:'foreign-run',state:'OUTLINE_READY'}};
   if(readMode==='VALID')currentRun=valid();
   return {run:structuredClone(currentRun)};
  }
  throw Error('Unexpected API '+url);
 };
 const host=e('div','outline-r1692',body),controller=ctx.mountBranchDevelopment({host,context,client:ctx.createBranchClient(api)});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 q('bd-goal').value=goal;await q('bd-goal').fire('input');await q('bd-start').click();const originalId=currentRun.id,deadline=currentRun.deadline_unix;
 assert.equal(startCount,1);assert.equal(saasCount,0);assert(q('bd-outline').textContent.includes('Próba 1/2'));assert(q('bd-outline').textContent.includes('Budżet misji'));assert(q('bd-outline').textContent.includes('Wspólny termin'));assert(q('bd-outline').textContent.includes('6144 tokenów'));assert(q('bd-outline').textContent.includes('2048 + 4096'));assert(q('bd-status').textContent.includes('Próba 1/2'));
 mark('fresh_launch_shows_first_of_two_owner_bound_attempts_goal_and_shared_budget_without_saas');
 const artifact=host.querySelector('[data-scene-node="artifact:core.py"]'),face=artifact.querySelector('polygon');await host.querySelector('[data-scene-edge="relation:AB"]').click();
 const controls=q('bd-outline').querySelector('[data-view-key="outline-control"]'),controlJSON=controls.querySelector('details');controlJSON.open=true;controlJSON.querySelector('summary').focus();controlJSON.querySelector('pre').scrollTop=17;
 currentRun={...currentRun,revision:2,outline_control:control('RUNNING',2,{reason:'LOCAL_OUTLINE_OUTPUT_TRUNCATED',progress:'Poprzednia odpowiedź zakończyła się limitem; trwa zwarta korekta.'})};await controller.refresh();
 assert(q('bd-outline').textContent.includes('Próba 2/2'));assert(q('bd-outline').textContent.includes('LOCAL_OUTLINE_OUTPUT_TRUNCATED'));assert(q('bd-status').textContent.includes('zwartą korektę'));assert.equal(currentRun.deadline_unix,deadline);assert.equal(startCount,1);assert.equal(saasCount,0);
 assert.strictEqual(host.querySelector('[data-scene-node="artifact:core.py"]'),artifact);assert.strictEqual(artifact.querySelector('polygon'),face);assert.strictEqual(q('bd-outline').querySelector('[data-view-key="outline-control"]'),controls);assert(controlJSON.open);assert.equal(controlJSON.querySelector('pre').scrollTop,17);assert.strictEqual(document.activeElement,controlJSON.querySelector('summary'));assert.equal(host.querySelector('[data-scene-edge="relation:AB"]').getAttribute('aria-pressed'),'true');
 mark('automatic_second_attempt_displays_known_cause_without_extra_ui_start_or_resetting_deadline_and_preserves_readers');
 currentRun={...currentRun,state:'OUTLINE_OUTCOME_UNKNOWN',revision:3,outline_control:control('OUTCOME_UNKNOWN',2,{reason:'LOCAL_INVOCATION_READBACK_REQUIRED',progress:'Końcowy wynik nie jest potwierdzony.'})};await controller.refresh();
 assert(q('bd-status').textContent.includes('Nie potwierdzono zakończenia'));assert(!q('bd-status').textContent.includes('przygotowuje zwartą'));assert.equal(q('bd-start').textContent,'Odczytaj wywołanie LOCAL');assert(!q('bd-start').disabled);assert(q('bd-refresh').hidden);
 const analyst=host.querySelector('[data-scene-node="drone:analyst"]');assert.equal(analyst.getAttribute('data-state'),'OUTCOME_UNKNOWN');assert(!analyst.textContent.includes('pracuje'));assert(host.querySelector('[data-scene-node="worker:outline"]'));assert(!host.querySelector('.bd-scene-working'));
 const observedBefore=observeCount;for(let i=0;i<3;i++){for(const tick of timers.values())tick();await settle();}assert.equal(observeCount,observedBefore);assert.equal(ownerReads,0);assert.equal(startCount,1);
 mark('unknown_transition_clears_running_message_and_role_label_and_pauses_automatic_polling_without_replay');
 const beforeUnknown=plain(controller.getState().mission);await q('bd-start').click();assert.equal(ownerReads,1);assert.equal(startCount,1);assert.equal(saasCount,0);assert.equal(controller.getState().mission.id,originalId);assert.equal(controller.getState().goal,goal);assert(q('bd-status').textContent.includes('Nie potwierdzono zakończenia'));assert(controlJSON.open);assert.equal(controlJSON.querySelector('pre').scrollTop,17);
 mark('explicit_primary_reads_exact_invocation_identity_and_pending_result_stays_uncertain_without_inference');
 readMode='FOREIGN';await q('bd-start').click();assert(q('bd-status').textContent.includes('LOCAL_OUTLINE_READBACK_IDENTITY_MISMATCH'));assert.equal(controller.getState().mission.id,originalId);readMode='ERROR';await q('bd-start').click();assert(q('bd-status').textContent.includes('LOCAL_OWNER_READBACK_UNAVAILABLE'));assert.equal(controller.getState().mission.state,'OUTLINE_OUTCOME_UNKNOWN');assert.equal(startCount,1);
 readMode='UNKNOWN';readPromise=new Promise(resolve=>{releaseRead=resolve;});const readOne=q('bd-start').click();await settle();const readsInFlight=ownerReads;await q('bd-start').click();assert.equal(ownerReads,readsInFlight);releaseRead();await readOne;readPromise=null;
 mark('foreign_or_unavailable_readback_preserves_current_attempt_and_single_flight_prevents_duplicate_owner_reads');
 readMode='VALID';await q('bd-start').click();assert.equal(controller.getState().mission.state,'OUTLINE_READY');assert.equal(q('bd-start').textContent,'Uruchom flotę');assert.equal(startCount,1);assert.equal(saasCount,0);assert.deepStrictEqual(plain(controller.getState().mission.source_pins),pins);assert.equal(controller.getState().goal,goal);assert.equal(controller.getState().mission.deadline_unix,deadline);
 await q('bd-start').click();assert.equal(startCount,2);assert.equal(saasCount,1);assert(q('bd-outline').textContent.includes('Dodaj końcowe podsumowanie'));assert.equal(controller.getState().mission.outline_control.classification,'VALID');assert.equal(host.querySelector('[data-scene-node="drone:analyst"]').getAttribute('data-state'),'PROPOSED');assert(!host.querySelector('[data-scene-node="drone:analyst"]').classList.contains('bd-scene-working'));controller.destroy();
 mark('validated_readback_restores_outline_ready_with_same_goal_pins_budget_and_requires_separate_saas_start');
 const makePanel=async(name,run,clientExtra={})=>{const panel=e('div',name,body);let observed=structuredClone(run);const client={...ctx.createBranchClient(api),async list(){return {items:[structuredClone(observed)]};},async get(){return structuredClone(observed);},async observe(){return structuredClone(observed);},...clientExtra};const control=ctx.mountBranchDevelopment({host:panel,context:{...context,project_id:name},client});await settle();await panel.querySelector('[data-mission-id="'+run.id+'"]').click();return {panel,control};};
 const legacy={...structuredClone(base),id:'legacy-long',state:'OUTLINE_BLOCKED',outline_policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',outline_recovery_policy:undefined,outline_control:control('KNOWN_REJECTED',1,{policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',max_attempts:1,remaining:0,token_schedule:[2048],maximum_total_output_tokens:2048,reason:'RUNTIME_MODEL_OUTPUT_TRUNCATED',progress:'Historyczne wywołanie zakończone zbyt długim wynikiem.',readback:{allowed:false},successor:{allowed:true}})};let successorPrepared=0;
 const legacyPanel=await makePanel('legacy-outline-r1692',legacy,{async prepare(args){successorPrepared++;assert.equal(args.predecessor_id,legacy.id);assert.equal(args.description,goal);assert.deepStrictEqual(plain(args.source_selection),pins);return {...structuredClone(base),id:args.id};}});
 assert.equal(legacyPanel.panel.querySelector('#bd-start').textContent,'Przygotuj nowy zarys');assert(!legacyPanel.panel.querySelector('#bd-start').disabled);assert(!legacyPanel.panel.querySelector('.bd-scene-working'));await legacyPanel.panel.querySelector('#bd-start').click();assert.equal(successorPrepared,1);assert.equal(legacyPanel.control.getState().mission,null);assert.equal(legacyPanel.control.getState().predecessorId,legacy.id);assert(legacyPanel.panel.querySelector('[data-mission-id="legacy-long"]'));assert.equal(startCount,2);assert.equal(saasCount,1);legacyPanel.control.destroy();
 mark('known_legacy_truncation_exposes_real_successor_prepare_with_same_goal_pins_and_predecessor_without_launch');
 const exhausted={...structuredClone(base),id:'finite-rejected',state:'OUTLINE_BLOCKED',outline_control:control('KNOWN_REJECTED',2,{reason:'LOCAL_OUTLINE_INVALID_PROPOSAL',progress:'Dwie zakończone odpowiedzi nie spełniły kontraktu.'})};const exhaustedPanel=await makePanel('exhausted-outline-r1692',exhausted);assert(exhaustedPanel.panel.querySelector('#bd-start').disabled);assert(exhaustedPanel.panel.querySelector('#bd-outline').textContent.includes('zakończyło się, ale wynik nie spełnia kontraktu'));assert(!exhaustedPanel.panel.querySelector('.bd-scene-working'));assert(exhaustedPanel.panel.querySelector('#bd-outline').textContent.includes('Próba 2/2'));exhaustedPanel.control.destroy();
 mark('finite_rejected_result_is_distinct_from_unknown_and_exhausted_budget_has_no_replay_action');
 const recoveryReady={...structuredClone(base),id:'repair-admitted',state:'OUTLINE_REPAIR_READY',outline_control:control('REPAIR_READY',1,{reason:'KNOWN_REJECTED_FIRST_ATTEMPT'})};let repairStarts=0;const repairPanel=await makePanel('repair-outline-r1692',recoveryReady,{async start(run){repairStarts++;assert.equal(run.id,recoveryReady.id);assert.equal(run.digest,recoveryReady.digest);return {...run,state:'LOCAL_OUTLINE_RUNNING',outline_control:control('RUNNING',2)};}});
 assert.equal(repairPanel.panel.querySelector('#bd-start').textContent,'Dokończ korektę LOCAL');assert(!repairPanel.panel.querySelector('#bd-start').disabled);await repairPanel.panel.querySelector('#bd-start').click();assert.equal(repairStarts,1);assert.equal(repairPanel.control.getState().mission.id,recoveryReady.id);assert(repairPanel.panel.querySelector('#bd-outline').textContent.includes('Próba 2/2'));assert.equal(saasCount,1);repairPanel.control.destroy();
 mark('recovered_unadmitted_second_attempt_uses_explicit_owner_allowed_start_on_same_program_without_saas');
 const noReceipt={...structuredClone(base),id:'unknown-unbound',state:'OUTLINE_OUTCOME_UNKNOWN',outline_control:control('OUTCOME_UNKNOWN',1,{readback:{allowed:true,invocation_id:'missing-context'},reason:'EXACT_RUNTIME_RECEIPT_UNAVAILABLE'})};const noReceiptPanel=await makePanel('no-receipt-r1692',noReceipt);assert(noReceiptPanel.panel.querySelector('#bd-start').disabled);assert(noReceiptPanel.panel.querySelector('#bd-refresh').disabled);assert(noReceiptPanel.panel.querySelector('#bd-outline').textContent.includes('Brak dostępnego, jednoznacznego odczytu'));assert(!noReceiptPanel.panel.querySelector('.bd-scene-working'));noReceiptPanel.control.destroy();assert.equal(timers.size,0);
 mark('unknown_without_exact_context_identity_offers_no_fake_read_or_replay_control');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_CLIENT_AND_STRICT_DOM_NO_NATIVE_LAYOUT_OR_LIVE_MODELS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
