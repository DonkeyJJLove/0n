/* LOCAL hypotheses and an unaccepted SaaS proposal are separate UI evidence.
 * Controlled records reproduce the captured incident; no model or source I/O. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 document.createElementNS=(namespace,tag)=>{const node=new Element(tag);node.namespaceURI=namespace;return node;};
 const timers=new Map();let serial=0,starts=0;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 ctx.setMissionGeometry(JSON.parse(fs.readFileSync(path.join(__dirname,'mission_geometry_modeler_r16_9.json'),'utf8')).geometry);
 const context={project_id:'hypotheses-16910',object_id:'launcher',artifact_id:'launcher',revision:1,digest:'pinned-launcher',selection_type:'artifact',label:'Launcher',record:{id:'launcher',name:'Launcher'},
  subject:{ref:{kind:'SOURCE_FILE',id:'run_studio.py'},context:{}},project:{artifacts:[{id:'launcher',name:'Launcher',path:'run_studio.py'},{id:'server',name:'Server',path:'server.py'}],relations:[{id:'launches',kind:'calls',source:{artifact_id:'launcher'},target:{artifact_id:'server'}}]}};
 const rawNeeds=[{kind:'CAPABILITY',capability:'run_arbitrary_commands',destination:'UNSPECIFIED',reason:'Wrapper must invoke run_studio.py as a subprocess'},
  {kind:'OUTPUT_ARTIFACT',destination:'FILE',path:'studio_launch.log',start_line:1,end_line:1,reason:'Store monitoring results'}];
 let observed={id:'incident-hypotheses',description:'Stwórz monitoring uruchomienia programu: czas trwania, etc…',execution_mode:'IMPLEMENT',state:'REJECTED',revision:1,digest:'owner-digest',
  reason:'PORT_EXTRA: fleet_plan.worker_tasks/0.order; unexpected=unknown_executor',
  plan_validation_failure:{schema:'lion.port-validation-diagnostic/v1',code:'PORT_EXTRA',field_path:'fleet_plan.worker_tasks/0.order',unexpected_fields:['unknown_executor'],allowed_fields:['schema','instruction'],authority_effect:'NONE',automatic_retry:false},outline_policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',
  source_pins:[{path:'run_studio.py',sha256:'a'.repeat(64)},{path:'server.py',sha256:'b'.repeat(64)}],branch:{nodes:context.project.artifacts,relations:context.project.relations},
  logical_fleet:[{id:'drone:analyst',name:'Analityk',provider:'LOCAL',state:'PROPOSED'},{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'REJECTED'}],
  task_outline:{authority_effect:'NONE',proposal:{title:'Monitoring Studio Launch Execution',summary:'Create an auxiliary wrapper and a log file.',steps:[],needs:rawNeeds,unknowns:[]},
   normalized_needs:[{kind:'OUTPUT_ARTIFACT',destination:'FILE',path:'studio_launch.log',need_id:'output',reason:'Store monitoring results'},
    {kind:'UNCLASSIFIED',need_id:'invalid',reason:'COORDINATION_OUTPUT_DESTINATION_KIND: needs/0'}],
   semantic_findings:[{code:'COORDINATION_OUTPUT_DESTINATION_KIND',index:0,path:'needs/0',message:'COORDINATION_OUTPUT_DESTINATION_KIND: needs/0',qualification:'UNRESOLVED_ADVISORY_NEED;SAAS_MUST_REASSESS;NO_AUTHORITY'}]},
  plan_proposal:{title:'Pomiar czasu i wyniku uruchomienia Studio',summary:'Jedna podmiana w istniejącym launcherze; wynik STDOUT. Bez wrappera i pliku logu.',needs:[{kind:'OUTPUT_ARTIFACT',destination:'STDOUT',reason:'One monitoring line.'}],worker_tasks:[{id:'t1',order:{source_requirements:[{kind:'READ_RANGE',path:'run_studio.py',start_line:8,end_line:12}]}}]},
  plan_format:{changes:[],policy:'FULL_SCHEMA_AND_SEMANTIC_VALIDATION_REQUIRED'}};
 const original=JSON.stringify(observed),hypotheses=plain(ctx.outlineHypothesesView(observed));
 assert.equal(hypotheses[0].need.kind,'CAPABILITY');assert.equal(hypotheses[0].need.destination,'UNSPECIFIED');assert.equal(hypotheses[0].status,'ADVISORY_INVALID');assert.equal(hypotheses[0].authority,'NONE');
 assert(hypotheses[0].explanation.includes('destination nie pasuje do CAPABILITY'));assert.equal(hypotheses[1].need.path,'studio_launch.log');assert(hypotheses[1].caption.includes('Hipoteza LOCAL'));
 assert.equal(JSON.stringify(observed),original);mark('raw_need_order_and_invalid_fields_are_preserved_in_advisory_projection');
 const client={async list(){return {items:[structuredClone(observed)]};},async get(){return structuredClone(observed);},async observe(){return structuredClone(observed);},async start(){starts++;throw Error('No provider start in evidence UI');}};
 const host=e('div','hypotheses-ui-16910',body),controller=ctx.mountBranchDevelopment({host,context,client});await settle();await host.querySelector('[data-mission-id="incident-hypotheses"]').click();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 const rows=host.querySelector('[data-view-key="outline-hypotheses"]');assert(rows);assert(rows.textContent.includes('Hipoteza LOCAL · Rezultat · studio_launch.log'));assert(!rows.textContent.includes('Planowany rezultat'));
 const invalid=host.querySelector('[data-view-key="outline-hypothesis:0"]');assert.equal(invalid.getAttribute('data-hypothesis-status'),'ADVISORY_INVALID');assert(invalid.textContent.includes('run_arbitrary_commands'));assert(invalid.textContent.includes('destination nie pasuje do CAPABILITY'));assert(invalid.textContent.includes('nie potwierdza zdolności ani rezultatu'));
 assert(q('bd-outline').textContent.includes('Wymagania wykonania określa przyjęty plan SaaS.'));assert.equal(starts,0);mark('local_log_and_capability_are_hypotheses_with_readable_field_mismatch_not_accepted_requirements');
 const rejection=host.querySelector('[data-view-key="saas-plan-proposal-status"]');assert(rejection);assert(rejection.textContent.includes('Plan SaaS nie został przyjęty'));assert(rejection.textContent.includes('PORT_EXTRA: fleet_plan.worker_tasks/0.order'));
 assert(host.querySelector('[data-view-key="saas-plan-proposal"]').textContent.includes('wynik STDOUT'));assert(!q('bd-stage-rail').querySelector('[data-stage="plan"]').classList.contains('bd-stage-done'));assert(q('bd-start').disabled);
 assert(rejection.textContent.includes('niedozwolone pola: unknown_executor'));assert(host.querySelector('[data-view-key="details:Szczegóły kontraktu"]'));
 mark('current_saas_rejection_and_stdout_proposal_are_distinct_from_local_log_hypothesis');
 const raw=host.querySelector('[data-view-key="details:Oryginalna propozycja SaaS · nieprzyjęta"]');raw.open=true;raw.querySelector('summary').focus();raw.querySelector('pre').scrollTop=29;
 const artifact=host.querySelector('[data-scene-node="artifact:run_studio.py"]'),face=artifact.querySelector('polygon'),relation=host.querySelector('[data-scene-edge="relation:launches"]');await relation.click();
 observed={...observed,revision:2,plan_effective_proposal:{...observed.plan_proposal,title:'Projekcja formatu · nadal nieprzyjęta'},plan_format:{...observed.plan_format,changes:[{path:'worker_tasks/0/order/source_requirements',kind:'FORMAT_ONLY'}]}};
 await controller.refresh();assert.strictEqual(host.querySelector('[data-view-key="saas-plan-proposal-status"]'),rejection);assert.strictEqual(host.querySelector('[data-view-key="outline-hypotheses"]'),rows);
 assert.strictEqual(host.querySelector('[data-view-key="details:Oryginalna propozycja SaaS · nieprzyjęta"]'),raw);assert(raw.open);assert.equal(raw.querySelector('pre').scrollTop,29);assert.strictEqual(document.activeElement,raw.querySelector('summary'));
 assert.strictEqual(host.querySelector('[data-scene-node="artifact:run_studio.py"]'),artifact);assert.strictEqual(artifact.querySelector('polygon'),face);assert.equal(relation.getAttribute('aria-pressed'),'true');
 assert(host.querySelector('[data-view-key="saas-plan-proposal"]').textContent.includes('nadal nieprzyjęta'));assert.equal(ctx.saasPlanProposalView(observed).status,'REJECTED');assert(q('bd-start').disabled);assert.equal(starts,0);
 mark('format_projection_does_not_grant_execution_and_refresh_preserves_json_focus_scroll_and_scene_selection');
 observed={...observed,revision:3,state:'WORKER_RUNNING',reason:null,result:{title:'Przyjęty plan SaaS',summary:'Dopuszczone zadanie ze STDOUT.',steps:[],needs:[{kind:'OUTPUT_ARTIFACT',destination:'STDOUT',reason:'One line.'}]}};
 await controller.refresh();assert.equal(ctx.saasPlanProposalView(observed),null);assert.equal(host.querySelector('[data-view-key="saas-plan-proposal-status"]'),null);assert.equal(host.querySelector('[data-view-key="saas-plan-proposal"]'),null);
 assert(q('bd-result').textContent.includes('Przyjęty plan SaaS'));assert(q('bd-stage-rail').querySelector('[data-stage="plan"]').classList.contains('bd-stage-done'));assert(rows.textContent.includes('Hipoteza LOCAL · Rezultat · studio_launch.log'));
 assert.equal(JSON.stringify(observed.task_outline.proposal.needs),JSON.stringify(rawNeeds));assert.equal(starts,0);controller.destroy();assert.equal(timers.size,0);
 mark('only_validated_plan_field_advances_plan_stage_and_historical_local_hypotheses_remain_qualified');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_UI_WITH_STRICT_DOM_CONTROLLED_INCIDENT_NO_NATIVE_LAYOUT_OR_MODEL_CALLS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
