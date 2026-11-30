const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
const defer=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
async function settle(){for(let n=0;n<120;n++)await Promise.resolve();}
(async()=>{
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(namespace,tag)=>{const n=new Element(tag);n.namespaceURI=namespace;return n;};
 const timers=new Map();let serial=0,uuid=0,prepares=0,starts=0,continuations=0;
 const ctx=vm.createContext({document,structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
   setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/problem-solving.js'),'utf8').replace(/^export /gm,''),ctx);
 const selection=defer(),preparation=defer();let resolving=true,heldPrepare=true,run;
 const bound={status:'READY',origin:'CONFIGURATION',selection_digest:'selection-1',context_digest:'context-1',artifact:{id:'UI-A',name:'Panel A',revision:7,digest:'a'.repeat(64)}};
 const made=(id,state='PREPARED',revision=1)=>({id,goal:'Improve the artifact',state,revision,digest:'prepared-'+id,step:0,model_calls:0,budget:{max_steps:64,max_model_calls:128},nodes:{root:{id:'root',goal:'Improve the artifact',kind:'GOAL',state:'OPEN'}},artifacts:{},calls:[],events:[],criteria_status:[],program:{canonical_source:'RUN=exact-'+id},bound_subject:structuredClone(bound)});
 const client={
  async resolveSelection(){if(resolving){resolving=false;return selection.promise;}return structuredClone(bound);},
  async problemLogics(){return {default:'TIGER',logics:[{id:'TIGER',name:'Tiger'}]};},
  async prepareProblem(args){prepares++;assert.equal(args.semantic_logic,'TIGER');if(heldPrepare){heldPrepare=false;return preparation.promise;}return run=made(args.id);},
  async startProblem(value){starts++;return run={...value,state:'DEFERRED',revision:value.revision+1};},
  async listProblems(){return {items:[]};},async getProblem(){return structuredClone(run);},
  async problemControl(id){return {problem_id:id,revision:run.revision,control_token:'control-'+run.revision,status:'CONTINUATION_AVAILABLE',actions:{readback:false,resume:false,continue:true},blockers:[]};},
  async prepareProblemContinuation(value,control,correction,budget){continuations++;assert.equal(control.problem_id,value.id);assert.equal(correction,'Use the preserved candidate and verify its scope');assert.equal(budget.max_steps,64);return run=made('successor-explicit');},
  async cancelProblem(value){return {...value,state:'CANCELLED'};},async readProblem(){return structuredClone(run);}
 };
 const host=e('div','control-r107-host',body),context={label:'Panel A',subject:{ref:{kind:'UI_COMPONENT',id:'ui:a'},context:{}}};
 const controller=ctx.mountProblemSolving({host,context,client,initialGoal:'Improve the artifact'});
 const q=id=>{const n=host.querySelector('#'+id);assert(n,'Missing '+id);return n;};
 assert.equal(q('ps-operation').dataset.active,'true');assert.equal(q('ps-bound-identity').getAttribute('aria-busy'),'true');assert(q('ps-prepare').disabled);mark('selection_materialization_has_visible_busy_state');
 selection.resolve(bound);await settle();assert.equal(q('ps-operation').dataset.active,'false');assert.equal(q('ps-bound-identity').dataset.primaryArtifactId,'UI-A');mark('materialization_preserves_exact_identity_and_settles');
 const preparing=q('ps-prepare').click();await settle();assert.equal(prepares,1);assert.equal(q('ps-operation').dataset.active,'true');assert.equal(q('ps-prepare').textContent,'Przygotowuję…');assert(q('ps-start').disabled);mark('prepare_shows_loader_before_network_completion');
 preparation.reject(Error('controlled preparation failure'));await preparing;await settle();assert.equal(q('ps-operation').dataset.active,'false');assert(!q('ps-prepare').disabled);assert(host.querySelector('.ps-status').textContent.includes('controlled preparation failure'));mark('error_clears_loader_and_restores_controls');
 q('ps-semantic-logic').value='UNKNOWN';await q('ps-semantic-logic').fire('change');assert(q('ps-prepare').disabled);assert.equal(prepares,1);mark('unavailable_semantic_logic_is_not_silently_replaced');
 q('ps-semantic-logic').value='TIGER';await q('ps-semantic-logic').fire('change');await q('ps-prepare').click();await settle();assert.equal(starts,0);assert.equal(controller.getState().run.state,'PREPARED');mark('preparation_never_starts_execution');
 await q('ps-start').click();await settle();assert.equal(starts,1);await q('ps-control-check').click();await settle();assert(q('ps-control-resume').disabled);assert(!q('ps-control-continue').disabled);mark('control_uses_explicit_backend_eligibility');
 q('ps-correction').value='Use the preserved candidate and verify its scope';await q('ps-control-continue').click();await settle();assert.equal(continuations,1);assert.equal(starts,1);assert.equal(controller.getState().run.id,'successor-explicit');assert.equal(controller.getState().run.state,'PREPARED');assert(host.querySelector('.ps-status').textContent.includes('uruchom go osobno'));mark('correction_prepares_distinct_successor_without_implicit_start');
 await q('ps-start').click();await settle();assert.equal(starts,2);mark('successor_requires_a_separate_operator_launch');controller.destroy();assert.equal(timers.size,0);
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/artifact-browser.js'),'utf8').replace(/^export /gm,''),ctx);
 const expanded=new Set(),tree=ctx.artifactJsonTree({value:{nested:{label:'pełny opis 😀',amount:7}}},{expanded});
 assert.equal(tree.children.length,1);tree.open=true;await tree.fire('toggle');const valueBranch=tree.querySelector('[data-json-path="/value"]');assert(valueBranch);assert.equal(valueBranch.children.length,1);mark('json_branches_are_collapsed_and_lazy');
 valueBranch.open=true;await valueBranch.fire('toggle');const nested=tree.querySelector('[data-json-path="/value/nested"]');nested.open=true;await nested.fire('toggle');assert(tree.textContent.includes('pełny opis 😀'));assert(tree.textContent.includes('7'));mark('json_disclosure_preserves_full_nested_values');
 const rebuilt=ctx.artifactJsonTree({value:{nested:{label:'pełny opis 😀',amount:8}}},{expanded});assert(rebuilt.open);assert(rebuilt.querySelector('[data-json-path="/value/nested"]').open);assert(rebuilt.textContent.includes('8'));mark('open_json_paths_survive_snapshot_refresh');
 // Only the current Ctrl+U operation may open Manual after subject lookup.
 const pending=defer();let subjectHeld=true,opened=0,subjectQueue=[];
 const catalog=[{component_id:'ui:fixture.panel',name:'Panel A',definition_revision:7,selectors:['#fixture-panel']}];
 const window={document,LionStudio:{state:{project:{project_id:'project',revision:1}},async apiWorkbench(route,body){
  if(route.startsWith('/api/self-model/catalog'))return {items:catalog};
  if(route.startsWith('/api/self-model/instances'))return {items:body.instances.map(item=>({...item,instance_id:'instance:'+item.mount_id}))};
  if(route.startsWith('/api/self-model/subject')){if(subjectQueue.length)return subjectQueue.shift().promise;if(subjectHeld){subjectHeld=false;return pending.promise;}throw Error('controlled materialization failure');}
  throw Error('Unexpected '+route);
 }},LionCommunication:{async openDevelopment(){opened++;return true;}},addEventListener(){},dispatchEvent(){}};
 const sx=vm.createContext({document,window,structuredClone,URLSearchParams,URL,Element,crypto:{randomUUID:()=>String(++uuid)},console,
  getComputedStyle:()=>({visibility:'visible'}),MutationObserver:class{observe(){}},queueMicrotask,
  setTimeout:()=>++serial,clearTimeout(){},CustomEvent:class{constructor(type,options={}){this.type=type;this.detail=options.detail;}}});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/self-model.js'),'utf8'),sx);await settle();
 const node=body.querySelector('#fixture-panel'),target=window.LionSelfModel.pinInspectionTarget(node,'ui:fixture.panel',{tag:'section',locator:'#fixture-panel'});
 const first=target.perform('manual');assert.equal(body.querySelector('#self-operation-status').getAttribute('aria-busy'),'true');await settle();
 pending.resolve({artifact:{id:'UI-A',revision:7},ref:{kind:'UI_COMPONENT',id:'ui:fixture.panel',revision:7},core:{name:'Panel A'},context:{}});await first;
 assert.equal(opened,1);assert(body.querySelector('#self-operation-status').hidden);mark('ctrl_u_materialization_loader_cleans_up_on_success');
 await assert.rejects(target.perform('manual'),/controlled materialization failure/);assert(body.querySelector('#self-operation-status').hidden);assert.equal(opened,1);mark('ctrl_u_error_never_opens_empty_manual_or_leaves_busy_state');
 const older=defer(),newer=defer();subjectQueue=[older,newer];const oldAction=target.perform('manual');await settle();const newAction=target.perform('manual');await settle();older.resolve({artifact:{id:'OLD',revision:1},ref:{kind:'UI_COMPONENT',id:'old'},core:{name:'Old'},context:{}});assert.equal(await oldAction,false);assert.equal(opened,1);assert.equal(body.querySelector('#self-operation-status').getAttribute('aria-busy'),'true');newer.resolve({artifact:{id:'UI-A',revision:7},ref:{kind:'UI_COMPONENT',id:'ui:fixture.panel'},core:{name:'Panel A'},context:{}});await newAction;assert.equal(opened,2);assert(body.querySelector('#self-operation-status').hidden);mark('late_ctrl_u_result_cannot_replace_newer_operation');
 const opening=defer();let openingCalls=0,closedDecks=0;window.LionCommunication.openDevelopment=async()=>++openingCalls===1?opening.promise:false;window.LionControlDeck={close(){closedDecks++;}};body.querySelector('#control-deck').open=true;const resolvedSubject={artifact:{id:'UI-A',revision:7},ref:{kind:'UI_COMPONENT',id:'ui:fixture.panel'},core:{name:'Panel A'},context:{}};subjectQueue=[{promise:Promise.resolve(resolvedSubject)},{promise:Promise.resolve(resolvedSubject)}];const oldOpening=target.perform('manual');await settle();assert.equal(openingCalls,1);assert.equal(await target.perform('manual'),false);assert.equal(closedDecks,0);opening.resolve(true);assert.equal(await oldOpening,false);assert.equal(closedDecks,0);mark('late_manual_open_ack_cannot_close_new_inspection_context');
 console.log(JSON.stringify({status:'PASS',checks_count:checks.length,checks,new_saas_sends:0,qualification:'PRODUCTION_DOM_DOUBLE_CONTROLLED_OWNERS;NOT_LIVE_BROWSER'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
