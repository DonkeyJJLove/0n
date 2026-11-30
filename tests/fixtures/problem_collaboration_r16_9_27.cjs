const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(namespace,tag)=>{const n=new Element(tag);n.namespaceURI=namespace;return n;};
 const timers=new Map();let serial=0,uuid=0,prepares=0,starts=0,gets=0,cancels=0,lost=true;
 const ctx=vm.createContext({document,structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/problem-solving.js'),'utf8').replace(/^export /gm,''),ctx);
 const seen=[];let run;
 const client={
  async prepareProblem(args){prepares++;seen.push(structuredClone(args));
   run={id:args.id,goal:args.description,state:'PREPARED',revision:1,digest:'prepared',step:0,model_calls:0,
    budget:{max_steps:24,max_model_calls:48},nodes:{root:{id:'root',goal:args.description,kind:'GOAL',state:'OPEN'}},
    artifacts:{},calls:[],events:[],criteria_status:[],program:{canonical_source:'RUN=bound'}};
   if(lost){lost=false;throw Error('lost preparation ACK');}return structuredClone(run);},
  async startProblem(value){starts++;assert.equal(value.digest,'prepared');run={...run,state:'REASONING',revision:2};return structuredClone(run);},
  async getProblem(id){gets++;assert.equal(id,run.id);return structuredClone(run);},
  async listProblems(){return {items:[]};},
  async readProblem(id){return structuredClone(run);},
  async cancelProblem(value){cancels++;assert.equal(value.revision,run.revision);run={...run,state:'CANCELLED',revision:run.revision+1};return structuredClone(run);}
 };
 const context={label:'Selected artifact',subject:{ref:{kind:'SOURCE_FILE',id:'a.py'},context:{}}};
 const host=e('div','problem-host',body),controller=ctx.mountProblemSolving({host,context,client,initialGoal:'Solve a new problem'});
 await settle();assert.equal(prepares,0);assert.equal(starts,0);
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 await q('ps-prepare').click();await settle();assert.equal(prepares,1);assert.equal(starts,0);
 await q('ps-prepare').click();await settle();assert.equal(prepares,2);assert.deepStrictEqual(seen[0],seen[1]);
 assert.equal(seen[1].ref.id,'a.py');assert.equal(seen[1].coordinator,'SAAS');
 await q('ps-start').click();await settle();assert.equal(starts,1);assert(q('ps-goal').readOnly);
 const details=q('ps-details'),json=q('ps-json');details.open=true;json.textContent='Operator reading preserved JSON';
 run={...run,revision:3,step:1,events:[{seq:1,at:'2026-10-23T08:00:00Z',kind:'OPERATION',message:'Observed first action'}],
  calls:[{id:'call1',purpose:'REASON',provider:'LOCAL',role:'Coordinator',status:'COMPLETED',duration_seconds:2},
         {id:'call2',purpose:'REASON',provider:'LOCAL',role:'Coordinator',status:'COMPLETED',duration_seconds:4}]};
 for(const tick of timers.values())await tick();await settle();
 assert.equal(gets,1);assert.equal(starts,1);assert.strictEqual(q('ps-details'),details);assert(details.open);
 assert.equal(json.textContent,'Operator reading preserved JSON');assert(host.textContent.includes('Observed first action'));
 assert(host.textContent.includes('3.0 s'));const firstEvent=host.querySelector('[data-event-seq="1"]');
 run={...run,revision:4,materialization:{source_inputs:2,worker_calls:1,
  source_candidates:[{id:'code',paths:['src/feature.js']}],source_effect:'NONE',checks:[{capability:'source.check',status:'PASS'}]},
  events:[...run.events,{seq:2,at:'2026-10-23T08:00:01Z',message:'Second action'}]};
 for(const tick of timers.values())await tick();await settle();assert.strictEqual(host.querySelector('[data-event-seq="1"]'),firstEvent);
 assert(q('ps-materialization').textContent.includes('Zlecenia workerów: 1'));
 assert(q('ps-materialization').textContent.includes('src/feature.js'));
 // The role is actually waiting; a bound pending operation is still queued.
 const scene=ctx.problemScene({state:'REASONING',artifacts:{a:{kind:'DATA',value:{x:1}}},
  calls:[...run.calls.slice(0,-1),{...run.calls.at(-1),status:'IN_PROGRESS',dispatch_started:true,input_refs:['a']}],
  active_call:'call2',pending:{id:'op',capability:'data.aggregate'}});
 assert.equal(scene.nodes.filter(x=>x.kind==='ARTIFACT').length,1);assert.equal(scene.nodes.filter(x=>x.kind==='DRONE').length,1);
 assert.equal(scene.nodes.filter(x=>x.kind==='WORKER').length,1);assert(scene.edges.some(x=>x.active));
 assert.equal(scene.nodes.find(x=>x.kind==='WORKER').active,false);assert.equal(scene.nodes.find(x=>x.kind==='DRONE').waiting,true);
 const reviewNode=q('ps-review-feedback');
 run={...run,revision:5,last_review:{value:{blocking_issues:['Implement the remaining behavior'],unverified:[]}}};
 for(const tick of timers.values())await tick();await settle();assert(!reviewNode.hidden);reviewNode.open=true;
 run={...run,revision:6,materialization:{...run.materialization,working_candidate:{artifact_id:'code',last_delivery:{completion:'CONTINUE'}}}};
 for(const tick of timers.values())await tick();await settle();
 assert.strictEqual(q('ps-review-feedback'),reviewNode);assert(reviewNode.open);
 assert(q('ps-materialization').textContent.includes('implementacja trwa przed oceną całości'));
 await q('ps-cancel').click();await settle();assert.equal(cancels,1);assert.equal(controller.getState().run.state,'CANCELLED');
 controller.destroy();assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',checks_count:13,qualification:'PRODUCTION_UI_WITH_DOM_DOUBLE;NO_NATIVE_BROWSER_CLAIM'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
