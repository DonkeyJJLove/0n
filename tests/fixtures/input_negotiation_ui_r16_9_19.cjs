/* Production panel, strict DOM and inert server records; no providers. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name);
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(namespace,tag)=>{const n=new Element(tag);n.namespaceURI=namespace;return n;};
 const timers=new Map();let serial=0;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,console,crypto:require('node:crypto'),
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 const context={object_id:'A',artifact_id:'A',revision:1,digest:'scope',selection_type:'artifact',label:'Core',record:{id:'A',name:'Core'},
  subject:{ref:{kind:'SOURCE_FILE',id:'core.py'},context:{}},project:{artifacts:[{id:'A',name:'Core',path:'core.py'}],relations:[]}};
 const args={parent_id:'phase-parent',expected_parent_revision:3,expected_parent_digest:'a'.repeat(64),requirement_digest:'b'.repeat(64)};
 const row={requirement_digest:args.requirement_digest,phase:'BEFORE_APPLY',status:'MISSING_PROOF_PROVIDER',
  requirement:{kind:'CAPABILITY',capability:'run_generated_tests',reason:'Dowód po kandydacie <script>data</script>'},
  construction_proposal:{state:'PROPOSED_UNLAUNCHED',goal:'Zbuduj ograniczony adapter.'},prepare_construction:args};
 const base={id:'phase-parent',revision:3,digest:'p',description:'Podwój szerokość.',state:'NEEDS_CAPABILITY',execution_mode:'IMPLEMENT',
  outline_policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',source_pins:[{path:'core.py',sha256:'c'.repeat(64)}],
  branch:{nodes:context.project.artifacts,relations:[]},result:{title:'Plan',summary:'Kandydat i późniejszy dowód.',steps:[],changes:[],unknowns:[]},
  outline_control:{classification:'VALID',attempt_count:1,max_attempts:2,readback:{allowed:false},repair:{allowed:false},successor:{allowed:true,capability_upgrade:{plan_digest:'d'.repeat(64),measurements_digest:'f'.repeat(64)}}},
  capability_control:{requirements:[row],worker_envelopes:[{path:'core.py',whole_file:'REQUIRES_QUALIFIED_RANGES',metrics:{characters:15000,limit_characters:8000}}]}};
 let observed=structuredClone(base),starts=0,preparations=[],builds=[];
 const client={async list(){return {items:[structuredClone(observed)]};},async get(){return structuredClone(observed);},async observe(){return structuredClone(observed);},
  async prepare(body){preparations.push(structuredClone(body));return {...structuredClone(base),id:body.id,state:'PREPARED',description:body.description,capability_control:{requirements:[],worker_envelopes:[]},outline_control:{classification:'READY',successor:{allowed:false}}};},
  async prepareCapability(body){builds.push(structuredClone(body));return {...structuredClone(base),id:'capability-build-preview',state:'PREPARED',description:'Zbuduj ograniczony adapter.',source_pins:[{path:'adapter.py',sha256:'e'.repeat(64),bytes:10,readonly:false,role:'implementation'}],planning_strategy:'DECOMPOSE_REQUIRED_CONTEXT',context:{capability_origin:structuredClone(body)},capability_control:{requirements:[],worker_envelopes:[]},outline_control:{classification:'READY',successor:{allowed:false}}};},
  async start(){starts++;throw Error('Preparation cannot start a model');}};
 const host=e('div','capability-phase-host',body),controller=ctx.mountBranchDevelopment({host,context:{...context,project_id:'capability-phase-ui'},client});await settle();
 await host.querySelector('[data-mission-id="phase-parent"]').click();
 const pane=host.querySelector('[data-view-key="capability-phases"]');assert(pane);assert(pane.textContent.includes('Przed zapisem'));assert(pane.textContent.includes('run_generated_tests'));assert(pane.textContent.includes('MISSING_PROOF_PROVIDER'));assert(!host.querySelector('script'));mark('phase_and_missing_verifier_are_visible_as_safe_text');
 const details=pane.querySelector('details');details.open=true;details.querySelector('summary').focus();details.querySelector('pre').scrollTop=17;
 observed.revision++;await controller.refresh();assert.strictEqual(host.querySelector('[data-view-key="capability-phases"]'),pane);assert.strictEqual(pane.querySelector('details'),details);assert(details.open);assert.equal(details.querySelector('pre').scrollTop,17);assert.strictEqual(document.activeElement,details.querySelector('summary'));mark('capability_refresh_preserves_open_proposal_scroll_and_focus');
 const start=host.querySelector('#bd-start');assert.equal(start.textContent,'Przygotuj wykonalny program');assert(!start.disabled);
 await start.click();await settle();assert.equal(preparations.length,1);assert.equal(preparations[0].predecessor_id,base.id);assert.equal(preparations[0].planning_strategy,'DECOMPOSE_REQUIRED_CONTEXT');assert.equal(preparations[0].description,base.description);assert.equal(starts,0);mark('input_upgrade_prepares_same_goal_and_pins_without_starting_models');
 observed=structuredClone(base);await host.querySelector('[data-mission-id="phase-parent"]').click();
 const build=host.querySelector('[data-capability-prepare="'+args.requirement_digest+'"]');assert(build);await build.click();await settle();
 assert.equal(builds.length,1);assert.deepEqual(builds[0],args);assert.equal(starts,0);assert(host.textContent.includes('Zbuduj ograniczony adapter.'));mark('construction_prepares_bound_new_task_without_starting_or_rewriting_parent');
 const preparedCount=preparations.length;await host.querySelector('#bd-preview').click();await settle();
 assert.equal(preparations.length,preparedCount);assert.equal(builds.length,1);assert.equal(starts,0);assert(host.textContent.includes('capability-build-preview'));
 mark('construction_prompt_preview_retains_exact_prepared_program_without_a_new_request');
 const calls=[];const apiClient=ctx.createBranchClient(async(path,payload)=>{calls.push({path,payload});return {run:{id:'prepared'}};});await apiClient.prepareCapability(args);
 assert.equal(calls[0].path,'/api/development/capability/prepare');assert.deepEqual(calls[0].payload,args);mark('construction_client_uses_explicit_capability_preparation_endpoint');
 controller.destroy();assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',checks_count:checks.length,checks,qualification:'PRODUCTION_UI_STRICT_DOM;NO_NATIVE_LAYOUT_OR_MODEL_EXECUTION'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
