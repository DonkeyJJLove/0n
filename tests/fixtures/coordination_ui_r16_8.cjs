/* Actual production UI against the existing strict DOM harness. No browser,
 * model, transport or source write occurs in this qualification. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 const timers=new Map();let timerSerial=0,uuid=0;
 const window={dispatchEvent(){}};
 const ctx=vm.createContext({document,window,structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 const context={project_id:'P-coordination',object_id:'A',artifact_id:'A',revision:1,digest:'pinned-a',selection_type:'artifact',label:'Server',
  subject:{ref:{kind:'SOURCE_FILE',id:'server.py'},context:{}},project:{artifacts:[{id:'A',name:'Server',parent_id:null}],relations:[]}};
 const calls=[];
 const api=async(url,args)=>{calls.push({url,args:structuredClone(args)});return {run:{id:args.id,state:'PREPARED'}};};
 await ctx.createBranchClient(api).prepare({id:'next',predecessor_id:'previous',planning_strategy:'DECOMPOSE_REQUIRED_CONTEXT',description:'Enable debug',context,execution_mode:'IMPLEMENT',source_selection:[{path:'server.py',sha256:'a'.repeat(64)}]});
 assert.equal(calls[0].args.predecessor_id,'previous');assert.equal(calls[0].args.planning_strategy,'DECOMPOSE_REQUIRED_CONTEXT');assert.equal(calls[0].args.ref.id,'server.py');
 assert(!('coordination' in calls[0].args));mark('prepare_passes_only_predecessor_identity_not_client_lineage_or_authority');
 const oldPins=[{path:'run_studio.py',sha256:'a'.repeat(64)},{path:'server.py',sha256:'b'.repeat(64)}];
 const discovery={recommended:['new_owner.py'],candidates:[{path:'server.py',sha256:'c'.repeat(64)},{path:'new_owner.py',sha256:'d'.repeat(64)}]};
 const merged=plain(ctx.successorSourceSelection({source_pins:oldPins},discovery));
 assert.deepStrictEqual(merged,[oldPins[0],{path:'server.py',sha256:'c'.repeat(64)},{path:'new_owner.py',sha256:'d'.repeat(64)}]);
 const manual=plain(ctx.successorSourceSelection({source_pins:oldPins},discovery,[{path:'new_owner.py',sha256:'d'.repeat(64)}]));
 assert.deepStrictEqual(manual,merged);mark('source_successor_retains_all_required_paths_and_current_discovered_shas');
 let current=null,prepares=[],starts=[],reads=0,prepareState='PREPARED';
 const needs=[{id:'read-server-main',kind:'READ_RANGE',path:'server.py',symbol:'main',start_line:1171,end_line:1231,reason:'Planner needs complete entry point.'}];
 const coordination={lineage_root:'root-task',generation:2,predecessor_id:'root-task',fingerprint:'f'.repeat(64),needs,
  read_coverage:[{path:'server.py',sha256:'b'.repeat(64),ranges:[[200,236],[1171,1231]],qualification:'SUPPLIED_PLANNING_BYTES_NOT_MODEL_COMPREHENSION'}]};
 const base={description:'Enable debug',execution_mode:'IMPLEMENT',state:'PREPARED',digest:'exact-program',revision:1,source_pins:oldPins,coordination,
  prompt_preview:'LPCL/1.2',branch:{nodes:[{id:'A',name:'Server'}],relations:[]},logical_fleet:[{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'AWAITING_SAAS'}]};
 const client={async list(){return {items:[]};},async prepare(args){prepares.push(structuredClone(args));current={...structuredClone(base),id:args.id,state:prepareState,planning_strategy:args.planning_strategy||'DEFAULT'};if(prepareState==='DEFERRED')current.coordination={...coordination,state:'DEFERRED',defer:{reason:'NO_NEW_EVIDENCE',missing_artifact:needs,resume_state:{generation:2},next_step:'Odczytaj nowy wymagany zakres.'}};return structuredClone(current);},
  async start(run){starts.push(structuredClone(run));current={...run,state:'RUNNING'};return structuredClone(current);},async get(){reads++;return structuredClone(current);},
  async discoverSources(){return {recommended:['run_studio.py','server.py','new_owner.py'],candidates:[...oldPins.map(row=>({...row,bytes:300,reason:'SELECTED_SOURCE',matches:[],symbols:[],excerpt:{content:'original',start_line:1,end_line:2,complete:false}})),{path:'new_owner.py',sha256:'d'.repeat(64),bytes:40,reason:'REQUESTED_INPUT_FILE',matches:[],symbols:[],excerpt:{content:'owner',start_line:1,end_line:1,complete:true}}],coverage:{qualification:'BOUNDED'}};}};
 const host=e('div','r16-8-mission',body),controller=ctx.mountBranchDevelopment({host,context,client});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 q('bd-goal').value='Enable debug';await q('bd-goal').fire('input');await q('bd-preview').click();await q('bd-start').click();
 current={...current,state:'NEEDS_SOURCE',result:{title:'Debug plan',summary:'Read exact entrypoint',steps:[],unknowns:[],changes:[],worker_tasks:[],needs},worker_input_preflight:{t1:{status:'READY',metrics:{characters:7420,bytes:7500,limit_characters:8000,source_characters:3600,provider_tokens:'MEASURED_AT_RUNTIME_ADMISSION'}}}};
 await controller.refresh();
 assert(q('bd-progress').textContent.includes('Generacja 2'));assert(q('bd-progress').textContent.includes('wiersze 1171–1231'));
 assert(q('bd-progress').textContent.includes('L200–236'));assert(q('bd-progress').textContent.includes('7420 / 8000'));
 assert(!q('bd-start').disabled);assert(q('bd-start').textContent.includes('uzupełnij'));assert(!host.querySelector('.bd-drone-active'));mark('typed_range_coverage_generation_and_exact_prompt_budget_are_visible');
 const detail=host.querySelector('.bd-obligation');detail.open=true;const summary=detail.querySelector('summary');summary.focus();detail.querySelector('pre').scrollTop=24;
 await controller.refresh();assert.strictEqual(host.querySelector('.bd-obligation'),detail);assert(detail.open);assert.strictEqual(document.activeElement,summary);assert.equal(detail.querySelector('pre').scrollTop,24);
 mark('new_obligation_disclosure_keeps_open_focus_and_json_scroll_during_poll');
 const previous=current.id,startsBefore=starts.length;await q('bd-resolve-source-ranges').click();
 assert.equal(prepares.at(-1).predecessor_id,previous);assert.deepStrictEqual(plain(prepares.at(-1).source_selection),oldPins);assert.equal(prepares.at(-1).description,'Enable debug');
 assert.equal(starts.length,startsBefore);assert.notEqual(prepares.at(-1).id,previous);assert.equal(controller.getState().mission,null);
 mark('range_successor_keeps_goal_and_pins_uses_new_intent_and_never_auto_starts');
 await q('bd-start').click();current={...current,state:'NEEDS_SOURCE',coordination};await controller.refresh();await q('bd-resolve-source-gap').click();
 assert(host.querySelector('[data-source-path="run_studio.py"]').disabled);assert(host.querySelector('[data-source-path="server.py"]').disabled);
 const sourcePrevious=current.id;await q('bd-auto-functional-sources').click();assert.equal(prepares.at(-1).predecessor_id,sourcePrevious);
 assert.deepStrictEqual(plain(prepares.at(-1).source_selection).map(p=>p.path),['run_studio.py','server.py','new_owner.py']);assert.equal(starts.length,startsBefore+1);
 mark('automatic_successor_adds_discovered_owner_without_discarding_old_launcher');
 await q('bd-start').click();
 const budgetNeed={kind:'CAPABILITY',capability:'LOCAL_INPUT_BUDGET_OR_TASK_DECOMPOSITION',reason:'LOCAL_INPUT_BUDGET'};
 current={...current,state:'NEEDS_CAPABILITY',planning_strategy:'DEFAULT',coordination:{...coordination,needs:[budgetNeed]},worker_input_preflight:{t1:{status:'DEFER',reason:'FLEET_WORKER_INPUT_BUDGET'}}};
 await controller.refresh();const budgetPrior=current.id,budgetStarts=starts.length;
 assert(q('bd-replan-context-budget').textContent.includes('Przeplanuj mniejsze zadania'));await q('bd-replan-context-budget').click();
 assert.equal(starts.length,budgetStarts);assert.equal(prepares.at(-1).predecessor_id,budgetPrior);assert.equal(prepares.at(-1).planning_strategy,'DECOMPOSE_REQUIRED_CONTEXT');
 assert.equal(prepares.at(-1).description,'Enable debug');assert.deepStrictEqual(plain(prepares.at(-1).source_selection),oldPins);assert.notEqual(prepares.at(-1).id,budgetPrior);
 assert.equal(controller.getState().planningStrategy,'DECOMPOSE_REQUIRED_CONTEXT');await q('bd-start').click();
 current={...current,state:'NEEDS_CAPABILITY',coordination:{...coordination,needs:[budgetNeed]}};await controller.refresh();
 assert(!host.querySelector('#bd-replan-context-budget'));assert(q('bd-start').disabled);
 mark('budget_replan_explicitly_changes_strategy_keeps_scope_and_does_not_send_or_repeat');
 for(const [state,kind,text]of [['NEEDS_CAPABILITY','CAPABILITY','Brak wykonawcy'],['NEEDS_VERIFICATION','VERIFICATION','Potrzebny dowód'],['NEEDS_DECISION','INTENT_AMBIGUITY','Potrzebne rozstrzygnięcie'],['DEFERRED','UNCLASSIFIED','Zatrzymano powtarzanie']]){
   current={...current,state,coordination:{...coordination,needs:[{kind,reason:'Precise gap'}],defer:{reason:'BLOCKED',missing_artifact:kind,resume_state:{generation:2},next_step:'Rozstrzygnij '+kind}}};
   await controller.refresh();assert(q('bd-progress').textContent.includes(text));assert(q('bd-status').textContent.includes('Rozstrzygnij '+kind));assert(q('bd-start').disabled);
   assert(!host.querySelector('#bd-resolve-source-gap'));assert(!host.querySelector('#bd-resolve-source-ranges'));assert(!host.querySelector('.bd-drone-active'));
 }
 mark('capability_verification_decision_and_defer_do_not_offer_more_sources_as_resolution');
 const readsBefore=reads;for(const tick of timers.values())tick();await settle();assert.equal(reads,readsBefore);mark('all_new_terminal_states_stop_background_ui_polling');
 current={...current,state:'CHANGES_APPLIED',completion_evidence:{source_change:'APPLIED_AND_READBACK_RECONCILED',behavioral_tests:'NOT_RUN',goal_verified:false}};
 await controller.refresh();assert(q('bd-progress').textContent.includes('APPLIED_AND_READBACK_RECONCILED'));assert(q('bd-progress').textContent.includes('Testy zachowania: NOT_RUN'));assert(q('bd-progress').textContent.includes('brak pełnego dowodu'));
 mark('applied_source_receipt_is_displayed_separately_from_goal_and_behavior_proof');
 await q('bd-new-description').click();q('bd-goal').value='Different goal';await q('bd-goal').fire('input');prepareState='DEFERRED';
 const startCount=starts.length;await q('bd-start').click();assert.equal(starts.length,startCount);assert.equal(prepares.at(-1).description,'Different goal');assert(!prepares.at(-1).predecessor_id);assert(!prepares.at(-1).planning_strategy);
 assert.equal(controller.getState().mission.state,'DEFERRED');assert(q('bd-start').disabled);assert(q('bd-status').textContent.includes('Odczytaj nowy wymagany zakres'));
 mark('new_goal_resets_lineage_and_prepare_defer_never_dispatches_saas');
 controller.destroy();assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_UI_WITH_STRICT_DOM_NOT_NATIVE_PIXELS_OR_LIVE_SAAS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
