const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<150;n++)await Promise.resolve();}
(async()=>{
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(namespace,tag)=>{const n=new Element(tag);n.namespaceURI=namespace;return n;};
 const timers=new Map();let serial=0,uuid=0,prepares=0,starts=0,repairs=0,lost=true,prepared;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 ctx.setMissionGeometry(JSON.parse(fs.readFileSync(path.join(__dirname,'mission_geometry_modeler_r16_9.json'),'utf8')).geometry);
 const capture=JSON.parse(fs.readFileSync(path.join(__dirname,'verification_wait_r16_9_7.json'),'utf8'));
 const candidate='c'.repeat(64),provider='d'.repeat(64),parentDigest='a'.repeat(64);
 const obligation={need_id:'n1',kind:'VERIFICATION',predicate:'Measure the actual expanded width'};
 const parent={...capture,id:'saved-cad',state:'NEEDS_VERIFICATION',description:'Wider manipulator',execution_mode:'IMPLEMENT',digest:parentDigest,revision:4,
  budget:{max_seconds:1800},branch:{nodes:[],relations:[]},verification_control:{policy:'SAVED_CANDIDATE_VERIFICATION_V1',parent_id:'original-mission',
   candidate_digest:candidate,bundle_digest:'b'.repeat(64),can_prepare:false,can_start:false,no_source_reselection:true,status:'WAITING_EVIDENCE',missing:[obligation],
   checker_preparation:{provider:{id:'CAD_UI_NATIVE_BROWSER_V1'},provider_digest:provider,obligations:[obligation],maximum_local_invocations:0,automatic_start:false,
    prepare:{parent_id:'saved-cad',expected_parent_revision:4,expected_parent_digest:parentDigest,expected_candidate_digest:candidate}}}};
 let observed=structuredClone(parent);const argsSeen=[];
 const api=async(url,args)=>{
  if(url.startsWith('/api/development/runs?'))return {items:[structuredClone(observed)]};
  if(url.startsWith('/api/development/run?id=')||url==='/api/development/observe')return {run:structuredClone(observed)};
  if(url==='/api/development/verification/prepare'){
   prepares++;argsSeen.push(JSON.parse(JSON.stringify(args)));
   assert.deepStrictEqual(JSON.parse(JSON.stringify(args.checker_selection)),{provider_digest:provider,need_ids:['n1'],specification:{provider:'CAD_UI_NATIVE_BROWSER_V1',width_ratio:2}});
   if(!prepared)prepared={...structuredClone(parent),id:args.id,state:'PREPARED',digest:'new-program',verification_control:{...structuredClone(parent.verification_control),parent_id:parent.id,checker_preparation:null,status:'READY',can_start:true}};
   if(lost){lost=false;throw Error('lost checker preparation acknowledgement');}
   observed=structuredClone(prepared);return {run:structuredClone(observed)};
  }
  if(url==='/api/development/start'){starts++;observed={...observed,state:'REJECTED',verification_control:{...observed.verification_control,can_start:false,status:'BLOCKED',repair_preparation:{can_prepare:true,automatic_start:false}}};return {run:structuredClone(observed)};}
  if(url==='/api/development/prepare'){repairs++;assert.equal(args.predecessor_id,'verification-1');assert.equal(args.planning_strategy,'DECOMPOSE_REQUIRED_CONTEXT');assert.deepStrictEqual(JSON.parse(JSON.stringify(args.source_selection)),JSON.parse(JSON.stringify(parent.source_pins)));return {run:{...structuredClone(parent),id:args.id,state:'PREPARED',verification_control:undefined}};}
  throw Error('Unexpected model activation or source discovery '+url);
 };
 const context={project_id:'cad-ui',object_id:'a',artifact_id:'a',revision:1,digest:'context',selection_type:'artifact',label:'CAD',record:{id:'a',name:'CAD'},subject:{ref:{kind:'SOURCE_FILE',id:'run_studio.py'},context:{}},project:{artifacts:[{id:'a',name:'CAD'}],relations:[]}};
 parent.subject_ref=structuredClone(context.subject.ref);observed.subject_ref=structuredClone(context.subject.ref);
 const host=e('div','cad-proof-host',body),controller=ctx.mountBranchDevelopment({host,context,client:ctx.createBranchClient(api)});await settle();
 const card=host.querySelector('[data-mission-id="saved-cad"]');assert(card,host.textContent.slice(-1600));await card.click();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 assert(q('bd-goal').readOnly);assert(q('bd-discover-sources').disabled);assert.equal(prepares,0);assert.equal(starts,0);
 const ratio=q('bd-checker-width-ratio');ratio.value='2';await ratio.fire('input');
 for(const tick of timers.values())tick();await settle();assert.equal(q('bd-checker-width-ratio').value,'2');
 await q('bd-prepare-cad-checker').click();assert.equal(prepares,1);assert.equal(starts,0);assert.equal(controller.getState().mission.id,parent.id);
 await q('bd-prepare-cad-checker').click();assert.equal(prepares,2);assert.equal(starts,0);assert.deepStrictEqual(argsSeen[0],argsSeen[1]);
 assert.equal(q('bd-start').textContent,'Uruchom weryfikację');await q('bd-start').click();assert.equal(starts,1);
 await q('bd-prepare-cad-repair').click();assert.equal(repairs,1);assert.equal(starts,1);
 controller.destroy();assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',checks_count:5,qualification:'PRODUCTION_UI_CLIENT_WITH_DOM_DOUBLE;NO_NATIVE_BROWSER_CLAIM'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
