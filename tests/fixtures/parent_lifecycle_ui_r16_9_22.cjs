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

 let observed=baseChild('provider-blocked-review'),created=null,prepares=0,starts=0,failPrepare=true,blockStart=true;
 const calls=[],prepareArgs=[];
 const renewalArgs={...parent.verification_control.prepare,expected_parent_revision:12};
 observed={...observed,state:'ADMITTED',revision:5,reason:'VERIFICATION_CONTINUATION_PROVIDER_BLOCKED: CANONICAL_CONNECTION_BLOCKED: RUNTIME_HEALTH_PREDICATE_INVALID',
  verification_control:{...observed.verification_control,status:'EXPIRED',can_start:false,
   parent_observation:{status:'SAVED_MATERIAL_UNCHANGED',saved_revision:11,observed_revision:12,lifecycle_changed:true},
   last_provider_failure:{reason:'RUNTIME_HEALTH_PREDICATE_INVALID',observed_at:'2026-10-22T22:57:52Z'},
   renewal:{can_prepare:true,prepare:renewalArgs,candidate_digest:candidateDigest,maximum_local_invocations:0,
    reason:'EXPIRED_BEFORE_ANY_REVIEW_REQUEST',automatic_start:false}}};
 const expired=structuredClone(observed);
 const api=async(url,args)=>{
  calls.push({url,args:args===undefined?undefined:structuredClone(args)});
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(observed),structuredClone(parent)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(observed)};
  if(url==='/api/functional-spaces/changes.get')return {bundle:structuredClone(parent.change_bundle)};
  if(url==='/api/development/verification/prepare'){
   prepares++;prepareArgs.push(plain(args));assert.deepStrictEqual(plain(args),{id:'verification-1',...renewalArgs});
   if(!created)created=baseChild(args.id);
   if(failPrepare){failPrepare=false;throw Error('controlled lost preparation acknowledgement');}
   observed=structuredClone(created);return {run:structuredClone(observed)};
  }
  if(url==='/api/development/start'){
   starts++;assert.equal(args.id,'verification-1');assert.equal(args.expected_digest,created.digest);
   if(blockStart){blockStart=false;observed={...observed,state:'ADMITTED',reason:expired.reason,
    verification_control:{...observed.verification_control,status:'READY',can_start:true,
     last_provider_failure:{reason:expired.reason,observed_at:'2026-10-22T23:30:00Z'}}};}
   else observed={...observed,state:'REVIEW_PENDING',reason:null,
    verification_control:{...observed.verification_control,status:'RUNNING',can_start:false}};
   return {run:structuredClone(observed)};
  }
  throw Error('Unexpected activation, inference or source lookup '+url);
 };
 const host=e('div','parent-lifecycle-ui',body),controller=ctx.mountBranchDevelopment({host,context:{...context,project_id:'parent-lifecycle-ui'},client:ctx.createBranchClient(api)});await settle();
 await host.querySelector('[data-mission-id="'+expired.id+'"]').click();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 assert.equal(q('bd-start').textContent,'Przygotuj nowy program recenzji');assert(!q('bd-start').disabled);
 assert(q('bd-goal').readOnly);assert(q('bd-discover-sources').disabled);
 let panel=host.querySelector('[data-view-key="verification-control"]');
 assert(panel.textContent.includes('Budżet programu upłynął'));assert(panel.textContent.includes('Recenzja zachowuje rewizję 11'));
 assert(panel.textContent.includes('Ostatnia próba przygotowania połączenia'));
 mark('expired_child_separates_saved_snapshot_parent_lifecycle_and_last_provider_failure');
 const details=panel.querySelector('details');details.open=true;details.querySelector('pre').scrollTop=31;
 for(let n=0;n<2;n++){for(const tick of timers.values())tick();await settle();}
 assert.strictEqual(host.querySelector('[data-view-key="verification-control"]'),panel);
 assert(details.open);assert.equal(details.querySelector('pre').scrollTop,31);assert.equal(prepares,0);assert.equal(starts,0);
 mark('refresh_preserves_open_json_and_never_prepares_or_starts_automatically');
 for(const wrong of [{automatic_start:true},{maximum_local_invocations:1},{candidate_digest:'wrong'},
   {prepare:{...renewalArgs,parent_id:'foreign-parent'}},{prepare:{...renewalArgs,expected_parent_revision:0}}]){
  const forged=structuredClone(expired);forged.verification_control.renewal={...forged.verification_control.renewal,...wrong};
  assert.equal(ctx.verificationControlView(forged).canRenew,false);
 }
 mark('renewal_projection_requires_exact_parent_candidate_zero_local_and_explicit_start');
 await q('bd-verification-renew').click();assert.equal(prepares,1);assert.equal(starts,0);
 assert.equal(controller.getState().mission.id,expired.id);
 assert(q('bd-status').textContent.includes('controlled lost preparation acknowledgement'));
 await q('bd-start').click();assert.equal(prepares,2);assert.equal(starts,0);assert.deepStrictEqual(prepareArgs[0],prepareArgs[1]);
 assert.equal(controller.getState().mission.id,'verification-1');assert.equal(q('bd-start').textContent,'Uruchom weryfikację');
 assert(host.querySelector('[data-mission-id="'+expired.id+'"]'));assert(q('bd-goal').readOnly);
 mark('explicit_renewal_reuses_lost_ack_id_preserves_old_child_and_returns_unstarted_program');
 await q('bd-start').click();assert.equal(starts,1);assert.equal(controller.getState().mission.state,'ADMITTED');
 assert(q('bd-status').textContent.includes('Recenzja nie została wysłana'));
 assert(!q('bd-status').textContent.includes('Misja została uruchomiona'));
 mark('provider_block_is_not_reported_as_a_started_background_mission');
 await q('bd-start').click();assert.equal(starts,2);assert.equal(prepares,2);
 assert.equal(controller.getState().mission.state,'REVIEW_PENDING');assert(q('bd-start').disabled);
 assert(!calls.some(row=>row.url==='/api/development/prepare'||row.url==='/api/development/sources/discover'));
 controller.destroy();assert.equal(timers.size,0);
 mark('separate_explicit_start_uses_new_review_only_without_outline_worker_or_source_discovery');
 console.log(JSON.stringify({status:'PASS',checks_count:checks.length,checks,qualification:'PRODUCTION_UI_AND_CLIENT;STRICT_DOM;NO_LIVE_PROVIDER'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
