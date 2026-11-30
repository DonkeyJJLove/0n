/* Production R16.9 mission workspace, original modeler geometry and controlled
 * LOCAL/SaaS boundaries. No provider, browser or source writes are performed. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 document.createElementNS=(namespace,tag)=>{const node=new Element(tag);node.namespaceURI=namespace;return node;};
 const timers=new Map();let timerSerial=0,uuid=0,currentRun=null,localCalls=0,saasSends=0,startCalls=0,readCalls=0,saasBlocked=false,recoveryReads=0,closeCalls=0;
 const footer=[],ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 const source=fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8');vm.runInContext(source.replace(/^export /gm,''),ctx);
 const geometry=JSON.parse(fs.readFileSync(path.join(__dirname,'mission_geometry_modeler_r16_9.json'),'utf8'));
 assert.equal(geometry.geometry.vertices.length,24);assert.equal(geometry.geometry.faces.length,14);assert.equal(geometry.source.sha256,'656637508935af555c66af1dca0478dadf215ca8d838d91b6da93f469f6377e2');
 ctx.setMissionGeometry(geometry.geometry);assert.throws(()=>ctx.setMissionGeometry({profile:'cube',vertices:[],faces:[]}),/MISSION_MODELER_GEOMETRY_REQUIRED/);
 const context={project_id:'P-r169',object_id:'A',artifact_id:'A',revision:1,digest:'source-pinned',selection_type:'artifact',label:'Core',record:{id:'A',name:'Core',kind:'component'},
  subject:{ref:{kind:'SOURCE_FILE',id:'core.py'},context:{}},project:{artifacts:[{id:'A',name:'Core',kind:'component',path:'core.py',parent_id:null},{id:'B',name:'Helper',kind:'code',path:'helper.py',parent_id:'A'}],relations:[{id:'AB',kind:'calls',source:{artifact_id:'A'},target:{artifact_id:'B'}}]}};
 const pins=[{path:'core.py',sha256:'a'.repeat(64)},{path:'helper.py',sha256:'b'.repeat(64)}];
 const fleet=[{id:'drone:analyst',name:'Analityk',provider:'LOCAL',state:'DECLARED'},{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'DECLARED'},{id:'drone:builder-01',name:'Konstruktor',provider:'LOCAL',state:'DECLARED'},{id:'drone:reviewer',name:'Recenzent',provider:'SAAS',state:'DECLARED'}];
 const base={description:'Dodaj komentarz w core',execution_mode:'IMPLEMENT',state:'PREPARED',digest:'owner-digest',revision:1,outline_policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',source_pins:pins,
  branch:{nodes:context.project.artifacts,relations:context.project.relations},logical_fleet:fleet,prompt_preview:'LPCL/1.2 original task',coverage:{functional_source_selection:{basis:'MODEL_INTERPRETATION_SOURCE_CONTEXT_V1',paths:pins.map(p=>p.path)}}};
 const client={async list(){return {items:[]};},async prepare(args){currentRun={...structuredClone(base),id:args.id,description:args.description};return structuredClone(currentRun);},
  async start(run){startCalls++;assert.equal(run.digest,'owner-digest');if(run.state==='PREPARED'){localCalls++;currentRun={...run,state:'LOCAL_OUTLINE_RUNNING',logical_fleet:structuredClone(fleet).map(d=>({...d,state:d.id==='drone:analyst'?'INFERENCE':'DECLARED'}))};}
   else if(run.state==='OUTLINE_READY'){if(saasBlocked)currentRun={...run,reason:'CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK',saas_blocker:{reason:'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'}};
    else {saasSends++;currentRun={...run,state:'SUBMITTED',reason:null,logical_fleet:run.logical_fleet.map(d=>({...d,state:d.id==='drone:architect'?'AWAITING_SAAS':d.id==='drone:analyst'?'PROPOSED':d.state}))};}}
   else throw Error('Unexpected start state '+run.state);return structuredClone(currentRun);},
  async observe(){readCalls++;return structuredClone(currentRun);},async get(){return structuredClone(currentRun);},
  async recovery(){recoveryReads++;return {items:[{run_id:'retired-old',revision:5,description:'Poprzednia misja',state:'TIMED_OUT',exchange_id:'old-exchange',canonical_request_id:'saas-old',can_close_waiting:true,reason:'Odczyt starego wysłania'}]};},
  async closeWaiting(item){closeCalls++;assert.equal(item.run_id,'retired-old');return {closed:true,run:{id:'retired-old',state:'CLOSED_WAITING'},recovery:{items:[]},retirement:{request_id:'saas-old',answer_observed:false}};}};
 const host=e('div','mission-r169',body),controller=ctx.mountBranchDevelopment({host,context,client,onStatus:(text,error)=>footer.push({text,error})});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 assert(q('bd-mission-board'));assert(q('bd-scene-host'));assert.equal(q('bd-start').textContent,'Rozpisz lokalnie');assert.equal(q('bd-stage-rail').querySelectorAll('[data-stage]').length,5);
 assert(!q('bd-tools').open);assert(!q('bd-preview-shell').open);assert(!q('bd-history').open);assert(!q('bd-result-shell').open);assert(q('bd-recovery-shell').hidden);
 mark('compact_initial_surface_places_scene_stage_rail_and_one_primary_before_collapsed_tools');
 const artifact=host.querySelector('[data-kind="ARTIFACT"]');assert(artifact);assert.equal(artifact.getAttribute('data-geometry-profile'),'truncated-octahedron-14');assert.equal(artifact.getAttribute('data-geometry-faces'),'14');
 const faces=artifact.querySelectorAll('polygon');assert(faces.length>=5);assert(faces.some(face=>face.getAttribute('data-face-shape')==='hexagon'));assert(faces.some(face=>face.getAttribute('data-face-shape')==='square'));
 assert(faces.every(face=>geometry.geometry.faces.some(original=>original.face_id===face.getAttribute('data-face-id'))));
 const relation=host.querySelector('[data-scene-edge="relation:AB"]');assert(relation);await relation.fire('keydown',{key:'Enter'});assert.equal(relation.getAttribute('aria-pressed'),'true');assert(q('bd-scene-host').querySelector('.bd-scene-inspector').textContent.includes('Relacja'));
 mark('actual_modeler_polyhedra_and_real_relation_hit_targets_are_keyboard_selectable');
 q('bd-goal').value='Dodaj komentarz w core';await q('bd-goal').fire('input');await q('bd-start').click();
 assert.equal(localCalls,1);assert.equal(saasSends,0);assert.equal(startCalls,1);assert.equal(controller.getState().mission.state,'LOCAL_OUTLINE_RUNNING');assert(q('bd-start').disabled);await q('bd-start').click();assert.equal(startCalls,1);
 const active=plain(ctx.fleetSceneModel(currentRun)).nodes.filter(n=>n.active).map(n=>n.id);assert.deepStrictEqual(active,['drone:analyst','worker:outline']);
 assert(q('bd-stage-rail').querySelector('[data-stage="outline"]').classList.contains('bd-stage-running'));
 mark('first_start_invokes_local_outline_only_and_only_actual_analyst_work_animates');
 currentRun={...currentRun,state:'OUTLINE_READY',task_outline:{proposal:{title:'Komentarz w wybranym miejscu',summary:'Zachowaj działanie i dodaj krótki komentarz w core.',steps:[{id:'s1',description:'Wstaw komentarz w istniejącej funkcji.',source_refs:['core.py'],verification:['Sprawdź składnię i odczytaj plik.']}],needs:[],unknowns:[]},
   provenance:{input_digest:'c'.repeat(64),generation:1},runtime_model_receipt:{provider:'local_model',model_inference_observed:true}},logical_fleet:currentRun.logical_fleet.map(d=>({...d,state:d.id==='drone:analyst'?'PROPOSED':d.state}))};
 await controller.refresh();assert.equal(saasSends,0);assert.equal(localCalls,1);assert.equal(q('bd-start').textContent,'Uruchom flotę');assert(!q('bd-start').disabled);assert(q('bd-outline').textContent.includes(currentRun.task_outline.proposal.summary));
 assert(q('bd-stage-rail').querySelector('[data-stage="outline"]').classList.contains('bd-stage-done'));assert(q('bd-stage-rail').querySelector('[data-stage="plan"]').classList.contains('bd-stage-ready'));
 mark('observed_outline_remains_visible_and_saas_requires_explicit_second_start');
 // Optional visual artifact uses the actual production SVG and CSS, not a drawn mockup.
 const output=process.env.MISSION_PREVIEW_DIR;if(output){fs.mkdirSync(output,{recursive:true});const esc=value=>String(value).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
  const serialize=node=>node.tagName==='TEXT'&&!node.namespaceURI?esc(node.textContent):'<'+node.tagName.toLowerCase()+' '+Object.entries(node.attrs).map(([k,v])=>k+'="'+esc(v)+'"').join(' ')+'>'+node.childNodes.map(serialize).join('')+'</'+node.tagName.toLowerCase()+'>';
  let svg=serialize(q('bd-scene-host').querySelector('svg'));svg=svg.replace('<svg ','<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="480" ');svg=svg.replace('>','><style>'+fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.css'),'utf8')+'</style><rect x="0" y="0" width="760" height="400" fill="#081823"/>');fs.writeFileSync(path.join(output,'mission-scene-outline-ready.svg'),svg);
 }
 saasBlocked=true;await q('bd-start').click();assert.equal(saasSends,0);assert.equal(localCalls,1);assert.equal(controller.getState().mission.state,'OUTLINE_READY');assert(q('bd-outline').textContent.includes('krótki komentarz'));
 assert(q('bd-status').textContent.includes('Zarys gotowy; poprzednia wysyłka wymaga odczytu'));assert(!q('bd-status').textContent.includes('CANONICAL_CONNECTION_BLOCKED'));assert(!footer.at(-1).text.includes('CANONICAL_CONNECTION_BLOCKED'));
 assert.equal(recoveryReads,1);assert(!q('bd-recovery-shell').hidden);assert(!q('bd-recovery-shell').open);const newId=controller.getState().mission.id;
 q('bd-recovery-shell').open=true;await host.querySelector('[data-close-waiting="retired-old"]').click();assert.equal(closeCalls,1);assert.equal(controller.getState().mission.id,newId);assert.equal(controller.getState().goal,'Dodaj komentarz w core');assert.equal(saasSends,0);assert.equal(q('bd-start').textContent,'Uruchom flotę');
 mark('saas_block_keeps_local_outline_and_compact_exact_old_recovery_never_replaces_current_task');
 saasBlocked=false;await q('bd-start').click();assert.equal(localCalls,1);assert.equal(saasSends,1);assert.equal(controller.getState().mission.state,'SUBMITTED');
 assert(q('bd-stage-rail').querySelector('[data-stage="plan"]').classList.contains('bd-stage-running'));
 mark('second_explicit_start_uses_same_outline_and_admission_without_reinvoking_local');
 currentRun={...currentRun,state:'WORKER_RUNNING',result:{title:'Plan SaaS',summary:'Implementacja komentarza z kontrolą wyniku',steps:[{id:'s1',title:'Komentarz',description:'Wstawienie komentarza',source_refs:['core.py'],verification:['Odczyt'],depends_on:[]}],unknowns:[],changes:[],worker_tasks:[]},
  tasks:{t1:{state:'RUNNING',spec:{id:'t1',drone_id:'drone:builder-01',depends_on:[],order:{source_refs:['core.py']}}}},logical_fleet:currentRun.logical_fleet.map(d=>({...d,state:d.id==='drone:builder-01'?'INFERENCE':d.id==='drone:architect'?'PROPOSED':d.state}))};
 await controller.refresh();const stableArtifact=host.querySelector('[data-scene-node="artifact:core.py"]'),stableFace=stableArtifact.querySelector('polygon'),outlineDetails=q('bd-outline').querySelector('details');
 outlineDetails.open=true;outlineDetails.querySelector('summary').focus();outlineDetails.querySelector('pre').scrollTop=23;
 const sourceEdge=host.querySelector('[data-edge-kind="SOURCE"]');assert(sourceEdge);await sourceEdge.click();assert.equal(sourceEdge.getAttribute('aria-pressed'),'true');
 await controller.refresh();assert.strictEqual(host.querySelector('[data-scene-node="artifact:core.py"]'),stableArtifact);assert.strictEqual(stableArtifact.querySelector('polygon'),stableFace);assert.strictEqual(q('bd-outline').querySelector('details'),outlineDetails);assert(outlineDetails.open);assert.equal(outlineDetails.querySelector('pre').scrollTop,23);assert.strictEqual(document.activeElement,outlineDetails.querySelector('summary'));assert.equal(sourceEdge.getAttribute('aria-pressed'),'true');
 mark('poll_preserves_native_polyhedral_faces_relation_selection_outline_json_focus_and_scroll');
 const callsBefore=startCalls;await q('bd-stage-rail').querySelector('[data-stage="plan"]').click();assert(q('bd-result-shell').open);assert(q('bd-result').textContent.includes('Implementacja komentarza'));assert.equal(startCalls,callsBefore);
 assert(host.querySelector('[data-kind="DRONE"]').querySelector('.bd-role-antenna'));assert(host.querySelector('[data-kind="WORKER"]').querySelector('.bd-role-base'));
 mark('stage_inspection_opens_evidence_only_and_roles_have_distinct_figures');
 currentRun={...currentRun,state:'REVIEW_PENDING',tasks:{t1:{...currentRun.tasks.t1,state:'PROPOSED'}},logical_fleet:currentRun.logical_fleet.map(d=>({...d,state:d.id==='drone:reviewer'?'AWAITING_SAAS':d.id==='drone:builder-01'?'PROPOSED':d.state}))};await controller.refresh();
 assert(q('bd-stage-rail').querySelector('[data-stage="worker"]').classList.contains('bd-stage-done'));assert(q('bd-stage-rail').querySelector('[data-stage="review"]').classList.contains('bd-stage-running'));
 assert(!host.querySelector('[data-scene-node="worker:t1"]').classList.contains('bd-scene-working'));
 currentRun={...currentRun,state:'CHANGES_APPLIED',saas_review:{verdict:'APPROVE'},source_effect:'SOURCE_CHANGED',completion_evidence:{source_change:'APPLIED_AND_READBACK_RECONCILED',behavioral_tests:'NOT_RUN',goal_verified:false}};await controller.refresh();assert(!host.querySelector('.bd-scene-working'));assert(!plain(ctx.fleetSceneModel(currentRun)).nodes.some(n=>n.active));
 assert(q('bd-stage-rail').querySelector('[data-stage="write"]').classList.contains('bd-stage-done'));assert(q('bd-progress').textContent.includes('NOT_RUN'));
 mark('review_and_write_rail_follow_observed_results_and_terminal_scene_has_no_fake_activity');
 await q('bd-new-description').click();q('bd-goal').value='Nowy zarys';await q('bd-goal').fire('input');await q('bd-start').click();assert.equal(localCalls,2);
 currentRun={...currentRun,state:'OUTLINE_OUTCOME_UNKNOWN'};await controller.refresh();assert(q('bd-start').disabled);assert(!host.querySelector('#bd-new-description'));assert(!host.querySelector('.bd-scene-working'));const localBefore=localCalls,saasBefore=saasSends;for(const tick of timers.values())tick();await settle();assert.equal(localCalls,localBefore);assert.equal(saasSends,saasBefore);
 mark('uncertain_local_outline_only_reads_receipts_and_never_reinvokes_or_sends');
 currentRun={...currentRun,state:'OUTLINE_BLOCKED',reason:'LOCAL_OUTLINE_CAPACITY',needs:[{kind:'CAPABILITY',capability:'LOCAL_MODEL_CONTEXT',reason:'Required context is unavailable'}],outline_failure:{reason:'LOCAL_OUTLINE_CAPACITY'}};await controller.refresh();
 assert(q('bd-outline').textContent.includes('Zarys nie został przyjęty'));assert(q('bd-outline').textContent.includes('LOCAL_MODEL_CONTEXT'));assert(q('bd-start').disabled);assert(host.querySelector('#bd-new-description'));assert.equal(localCalls,localBefore);assert.equal(saasSends,saasBefore);
 mark('known_local_failure_shows_typed_need_and_exact_reason_without_saas_or_hidden_retry');
 const scopeHost=e('div','scope-r169',body),scopeEvents=[];let scopeCancelFails=true,scopePrepared=0;
 const scopeOld={...structuredClone(base),id:'scope-outline',revision:8,state:'OUTLINE_READY',task_outline:{proposal:{title:'Zarys ze źródłem',summary:'Potrzebny nowy zakres.',steps:[],needs:[{kind:'INPUT_FILE',path:'new.py',reason:'Required owner'}],unknowns:[]},normalized_needs:[{kind:'INPUT_FILE',path:'new.py',reason:'Required owner'}]}};
 const scopeClient={...client,async list(){return {items:[scopeOld]};},async get(){return structuredClone(scopeOld);},async observe(){return structuredClone(scopeOld);},
  async discoverSources(args){scopeEvents.push('DISCOVER');assert.equal(args.id,scopeOld.id);return {candidates:[...pins,{path:'new.py',sha256:'e'.repeat(64)}].map(row=>({...row,bytes:200,reason:'READ_CONTEXT',symbols:[],excerpt:{content:'source',start_line:1,end_line:2,complete:true}})),recommended:['new.py'],coverage:{}};},
  async cancel(run){scopeEvents.push(scopeCancelFails?'CANCEL_FAILED':'CANCEL');assert.equal(run.id,scopeOld.id);assert.equal(run.revision,8);if(scopeCancelFails)throw Error('PREDECESSOR_STILL_ACTIVE');return {...structuredClone(scopeOld),revision:9,state:'CANCELLED'};},
  async prepare(args){scopeEvents.push('PREPARE');scopePrepared++;assert.equal(args.predecessor_id,scopeOld.id);assert.equal(args.description,scopeOld.description);assert.deepStrictEqual(plain(args.source_selection).map(row=>row.path),['core.py','helper.py','new.py']);return {...structuredClone(base),id:args.id,state:'PREPARED'};}};
 const scopeController=ctx.mountBranchDevelopment({host:scopeHost,context:{...context,project_id:'P-scope-r169',digest:'scope-owner'},client:scopeClient});await settle();await scopeHost.querySelector('[data-mission-id="scope-outline"]').click();
 assert(!scopeHost.querySelector('#bd-discover-sources').disabled);await scopeHost.querySelector('#bd-outline-sources').click();assert.deepStrictEqual(scopeEvents,['DISCOVER']);assert.equal(scopeController.getState().mission.state,'OUTLINE_READY');
 await scopeHost.querySelector('#bd-use-functional-sources').click();assert.equal(scopePrepared,0);assert.equal(scopeController.getState().mission.state,'OUTLINE_READY');scopeCancelFails=false;await scopeHost.querySelector('#bd-use-functional-sources').click();
 assert.deepStrictEqual(scopeEvents,['DISCOVER','CANCEL_FAILED','CANCEL','PREPARE']);assert.equal(scopePrepared,1);assert.equal(scopeController.getState().mission,null);assert.equal(localCalls,localBefore);assert.equal(saasSends,saasBefore);assert(scopeHost.querySelector('[data-mission-id="scope-outline"]'));scopeController.destroy();
 mark('outline_scope_commit_requires_exact_cancel_before_successor_and_discovery_alone_never_retires');
 const oldContext={...context,project_id:'P-legacy',digest:'old-mission'},oldHost=e('div','legacy-r169',body),legacy={...base,id:'historical',state:'PLAN_READY',outline_policy:undefined,result:{title:'Historyczny plan',summary:'Odczyt starszej misji',steps:[],unknowns:[],changes:[]}};
 const oldClient={...client,async list(){return {items:[legacy]};},async get(){return structuredClone(legacy);}};const oldController=ctx.mountBranchDevelopment({host:oldHost,context:oldContext,client:oldClient});await settle();await oldHost.querySelector('[data-mission-id="historical"]').click();assert(oldHost.textContent.includes('Historyczny plan'));assert.equal(oldHost.querySelector('#bd-stage-rail').querySelectorAll('[data-stage]').length,4);assert.equal(saasSends,saasBefore);oldController.destroy();controller.destroy();assert.equal(timers.size,0);
 mark('historical_missions_without_outline_policy_remain_readable_without_retroactive_local_calls');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_UI_AND_SHARED_GEOMETRY_WITH_STRICT_DOM_NOT_BROWSER_OR_LIVE_MODELS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
