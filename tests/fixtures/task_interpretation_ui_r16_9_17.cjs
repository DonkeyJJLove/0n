/* Precise LOCAL diagnostics and advisory findings; strict DOM, no providers. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name);
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 document.createElementNS=(namespace,tag)=>{const node=new Element(tag);node.namespaceURI=namespace;return node;};
 const timers=new Map();let timerSerial=0;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,console,crypto:require("node:crypto"),
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 ctx.setMissionGeometry(JSON.parse(fs.readFileSync(path.join(__dirname,'mission_geometry_modeler_r16_9.json'),'utf8')).geometry);
 const context={object_id:'A',artifact_id:'A',revision:1,digest:'owner-source',selection_type:'artifact',label:'Selected source',record:{id:'A',name:'Selected source'},
  subject:{ref:{kind:'SOURCE_FILE',id:'core.py'},context:{}},project:{artifacts:[{id:'A',name:'Core',path:'core.py'},{id:'B',name:'Helper',path:'helper.py'}],relations:[{id:'AB',kind:'calls',source:{artifact_id:'A'},target:{artifact_id:'B'}}]}};
 const base={id:'diagnostic-mission',description:'Dodaj podsumowanie działania programu.',execution_mode:'IMPLEMENT',state:'OUTLINE_BLOCKED',digest:'prepared-owner',revision:1,
  outline_policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',outline_recovery_policy:'LOCAL_OUTLINE_BOUNDED_RECOVERY_V1',deadline_unix:1800000000,outline_deadline_unix:1799998500,budget:{max_seconds:1800},
  source_pins:[{path:'core.py',sha256:'a'.repeat(64)},{path:'helper.py',sha256:'b'.repeat(64)}],branch:{nodes:context.project.artifacts,relations:context.project.relations},
  logical_fleet:[{id:'drone:analyst',name:'Analityk',provider:'LOCAL',state:'BLOCKED'},{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'DECLARED'}],
  outline_control:{policy:'LOCAL_OUTLINE_BOUNDED_RECOVERY_V1',classification:'KNOWN_REJECTED',attempt_count:2,max_attempts:2,remaining:0,
   reason:'LOCAL_OUTLINE_INVALID_PROPOSAL',progress:'Dwie odpowiedzi zostały odrzucone.',readback:{allowed:false},repair:{allowed:false},successor:{allowed:false},
   diagnostic:{reason:'LOCAL_OUTLINE_INVALID_PROPOSAL',validation_reason:'COORDINATION_NEED_CAPABILITY: needs/1.capability',attempt_id:'diagnostic-mission-local-outline-2',attempt_ordinal:2,response_sha256:'b'.repeat(64)},
   attempt_diagnostics:[{reason:'LOCAL_OUTLINE_INVALID_PROPOSAL',validation_reason:'PORT_LENGTH: outline.summary',attempt_id:'diagnostic-mission-local-outline-1',attempt_ordinal:1,response_sha256:'a'.repeat(64)},
    {reason:'LOCAL_OUTLINE_INVALID_PROPOSAL',validation_reason:'COORDINATION_NEED_CAPABILITY: needs/1.capability',attempt_id:'diagnostic-mission-local-outline-2',attempt_ordinal:2,response_sha256:'b'.repeat(64)}]}};
 let observed=structuredClone(base),reads=0,sends=0,preparations=[];
 const client={async list(){return {items:[structuredClone(observed)]};},async get(){reads++;return structuredClone(observed);},async observe(){reads++;return structuredClone(observed);},
  async prepare(body){preparations.push(structuredClone(body));return {...structuredClone(base),id:body.id,state:"PREPARED",digest:"new-program",description:body.description};},async start(){sends++;throw Error('Diagnostic UI must not start a provider');}};
 const host=e('div','outline-diagnostics-1696',body),controller=ctx.mountBranchDevelopment({host,context:{...context,project_id:'outline-diagnostics-1696'},client});await settle();
 await host.querySelector('[data-mission-id="diagnostic-mission"]').click();
 const q=id=>{const n=host.querySelector('#'+id);assert(n,'Missing '+id);return n;};
 const diagnostic=host.querySelector('[data-view-key="outline-validation-diagnostic"]');
 assert(diagnostic);assert(diagnostic.textContent.includes('needs/1.capability'));assert(diagnostic.textContent.includes('diagnostic-mission-local-outline-2'));
 const attempts=host.querySelector('[data-view-key="outline-attempt-diagnostics"]');assert(attempts);assert(attempts.textContent.includes('PORT_LENGTH: outline.summary'));assert(attempts.textContent.includes('needs/1.capability'));
 assert(host.querySelector('[data-view-key="next-action"]').textContent.includes('needs/1.capability'));assert(q('bd-start').disabled);assert.equal(sends,0);
 mark('exact_current_and_both_attempt_validation_errors_are_visible_without_replay_action');

 const controls=host.querySelector('[data-view-key="outline-control"]'),raw=controls.querySelector('details');raw.open=true;raw.querySelector('summary').focus();raw.querySelector('pre').scrollTop=23;
 const artifact=host.querySelector('[data-scene-node="artifact:core.py"]'),face=artifact.querySelector('polygon');await host.querySelector('[data-scene-edge="relation:AB"]').click();
 observed={...observed,revision:2};observed.outline_control.diagnostic.validation_reason='PORT_TYPE: outline.steps/0.verification <script>untrusted</script>';
 await controller.refresh();assert.strictEqual(host.querySelector('[data-view-key="outline-control"]'),controls);assert.strictEqual(host.querySelector('[data-view-key="outline-validation-diagnostic"]'),diagnostic);
 assert.strictEqual(controls.querySelector('details'),raw);assert(raw.open);assert.equal(raw.querySelector('pre').scrollTop,23);assert.strictEqual(document.activeElement,raw.querySelector('summary'));
 assert.strictEqual(host.querySelector('[data-scene-node="artifact:core.py"]'),artifact);assert.strictEqual(artifact.querySelector('polygon'),face);assert.equal(host.querySelector('[data-scene-edge="relation:AB"]').getAttribute('aria-pressed'),'true');
 assert(diagnostic.textContent.includes('<script>untrusted</script>'));assert.equal(host.querySelector('script'),null);assert.equal(sends,0);
 mark('diagnostic_refresh_is_text_only_and_preserves_open_json_scroll_focus_geometry_and_selection');

 observed={...observed,state:'OUTLINE_READY',revision:3,subject_profile:{name:'Manipulator sceny',kind:'UI_COMPONENT'},interpretation_contract:{policy:'CONTEXTUAL_TASK_DESIGN_DISCRETION_V1'},task_outline:{proposal:{title:'Zarys lokalny',summary:'Przygotuj końcowe podsumowanie programu.',steps:[{id:'s1',description:'Wprowadź raport po zakończeniu.',source_refs:['core.py']}],needs:[],unknowns:['Wariant szerokości jest założeniem projektu.']},interpretation_evidence:{annotations:[{path:'outline',fields:{source_refs:['core.py']}}]},normalized_needs:[],
  semantic_findings:[{index:1,path:'needs/1',code:'COORDINATION_NEED_CAPABILITY',message:'Niepełne wskazanie modelu przekazane do oceny SaaS.',qualification:'ADVISORY_NOT_CAPABILITY_OR_AUTHORITY'}]},
  outline_control:{...observed.outline_control,classification:'VALID',reason:null,progress:'Zarys zachowany.',diagnostic:null,attempt_diagnostics:[]}};
 await controller.refresh();const findings=host.querySelector('[data-view-key="outline-semantic-findings"]');assert(findings);assert(findings.textContent.includes('needs/1'));assert(findings.textContent.includes('do oceny SaaS'));assert(findings.textContent.includes('nie potwierdzają dostępności zdolności ani uprawnień'));
 assert.equal(q('bd-start').textContent,'Uruchom flotę');assert.equal(sends,0);assert(host.querySelector('[data-view-key="outline-subject"]').textContent.includes('Manipulator sceny'));assert(host.querySelector('[data-view-key="outline-design-notes"]').textContent.includes('założeniem projektu'));mark('subject_identity_and_design_notes_are_visible_without_granting_authority');assert(!host.querySelector('.bd-scene-working'));
 observed={...structuredClone(base),state:'NEEDS_DECISION',revision:4};observed.outline_control.successor={allowed:true,interpretation_upgrade:{successor_contract_digest:'c'.repeat(64)}};
 observed.outline_control.diagnostic.validation_issues=[{code:'PORT_REQUIRED',field_path:'outline.needs',expected_type:'array',received_type:'null'},
  {code:'PORT_TYPE',field_path:'outline.steps/1',expected_type:'object',received_type:'string'}];
 await controller.refresh();const issues=host.querySelector('[data-view-key="outline-port-issues"]');assert(issues);assert(issues.textContent.includes('outline.needs'));assert(issues.textContent.includes('outline.steps/1'));
 assert.equal(q('bd-start').textContent,'Przygotuj ponowną interpretację');assert(!q('bd-start').disabled);
 await q('bd-start').click();await settle();assert.equal(preparations.length,1);assert.equal(preparations[0].predecessor_id,base.id);
 assert.equal(preparations[0].description,base.description);assert.deepEqual(preparations[0].source_selection,base.source_pins);
 assert.equal(sends,0);assert.equal(q('bd-start').textContent,'Rozpisz lokalnie');
 mark('all_port_issues_visible_and_successor_preparation_preserves_scope_without_model_start');
 controller.destroy();assert.equal(timers.size,0);assert(reads>=3);
 mark('accepted_advisory_need_findings_are_distinct_from_rejection_and_do_not_grant_capability_or_start_saas');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_UI_WITH_STRICT_DOM_AND_CONTROLLED_RECORDS_NO_NATIVE_LAYOUT_OR_MODEL_CALLS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
