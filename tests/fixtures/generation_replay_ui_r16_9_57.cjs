const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<120;n++)await Promise.resolve();}
const deferred=()=>{let resolve;const promise=new Promise(done=>{resolve=done;});return {promise,resolve};};
(async()=>{
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 document.createElementNS=(namespace,tag)=>{const node=new Element(tag);node.namespaceURI=namespace;return node;};
 const timers=new Map();let timerId=0,uuid=0,head=null,readHold=null,cancelInput=null;
 const versions=new Map(),received=[],ctx=vm.createContext({document,structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
   setInterval:fn=>{timers.set(++timerId,fn);return timerId;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/process-replay.js'),'utf8').replace(/^export /gm,''),ctx);
 const source=fs.readFileSync(path.join(root,'src/lion_studio/web/problem-solving.js'),'utf8');
 assert(source.includes("import('./process-replay.js')"));
 vm.runInContext(source.replace(/^export /gm,'').replace("import('./process-replay.js')","Promise.resolve({createProcessReplay})"),ctx);
 const packet={status:'READY',ref:{kind:'ARTIFACT',id:'A',revision:5},origin:'SCENE',artifact:{id:'A',name:'Artefakt A',revision:5,digest:'a'.repeat(64)},selection_digest:'selectionA',context_digest:'contextA'};
 const save=(value)=>{head=structuredClone(value);versions.set(value.revision,structuredClone(value));return structuredClone(value);};
 const client={async resolveSelection(){return structuredClone(packet);},async listProblems(){return {items:[]};},
   async prepareProblem(args){received.push(['prepare',args.id]);return save({id:args.id,goal:args.description,state:'PREPARED',revision:1,digest:'digest1',step:0,model_calls:0,
     budget:{max_steps:256,max_model_calls:512,max_seconds:14400},bound_subject:structuredClone(packet),artifacts:{},calls:[],events:[],
     goal_agenda_view:{enabled:true,obligations:[{id:'real-task',kind:'IMPLEMENTATION',description:'Usuń napis z nagłówka panelu głównego',status:'READY_TO_IMPLEMENT',depends_on:['source'],paths:['ui.js']}]}});},
   async startProblem(run){received.push(['start',run.revision]);return save({...head,state:'REASONING',revision:2,digest:'digest2',step:1,model_calls:1,active_call:'C',
     calls:[{id:'C',role:'Projektant',provider:'SAAS',purpose:'REASON',status:'IN_PROGRESS',started_unix:Date.now()/1000-10}]});},
   async getProblem(id){received.push(['get',id]);return structuredClone(head);},
   async cancelProblem(run){cancelInput=structuredClone(run);received.push(['cancel',run.revision]);return save({...head,state:'CANCELLED',revision:head.revision+1});},
   async historyTimeline(id,before){received.push(['timeline',id,before]);return {items:[...versions.values()].map(run=>({revision:run.revision,step:run.step,state:run.state,message:'Etap '+run.revision})),has_more:false};},
   async historySnapshot(id,revision){received.push(['snapshot',id,revision]);if(readHold){const held=readHold;readHold=null;return held.promise;}
     return {run:structuredClone(versions.get(revision)),revision,digest:'digest'+revision,basis:{historical:true,revision}};}};
 const host=e('section','generation-replay-host',body),controller=ctx.mountProblemSolving({host,client,context:{label:'A',selection_origin:'SCENE',subject:{ref:packet.ref,context:{}}},initialGoal:'Usuń napis'}),q=selector=>host.querySelector(selector);
 await settle();await q('#ps-prepare').click();await settle();await q('#ps-start').click();await settle();
 const columns=q('.ps-layout').children;assert.deepStrictEqual(columns.map(node=>node.className),['ps-monitor-column','ps-tools-column','ps-task-column']);
 assert(q('.ps-task-column').textContent.includes('Usuń napis z nagłówka panelu głównego'));assert(q('.ps-task-column').querySelector('[data-waiting="true"]'));
 q('#ps-replay-slider').value='1';await q('#ps-replay-slider').fire('input');await settle();
 assert.equal(controller.getState().processPreview.mode,'HISTORY');assert.equal(controller.getState().processPreview.revision,2);
 assert.equal(q('.ps-task-column').dataset.viewRevision,'2');assert.equal(q('.ps-task-column').querySelector('[data-waiting="true"]'),null);
 assert(q('.ps-task-column').textContent.includes('Wtedy: Oczekiwanie na odpowiedź'));
 save({...head,revision:3,step:2,digest:'digest3',goal_agenda_view:{enabled:true,obligations:[{id:'real-task',kind:'IMPLEMENTATION',description:'Nowy opis etapu bieżącego',status:'PASS'}]}});
 for(const tick of [...timers.values()])await tick();await settle();
 assert.equal(controller.getState().run.revision,3);assert.equal(controller.getState().processPreview.revision,2);assert.equal(q('.ps-task-column').dataset.liveRevision,'3');
 assert(q('.ps-task-column').textContent.includes('Usuń napis z nagłówka panelu głównego'));assert(!q('.ps-task-column').textContent.includes('Nowy opis etapu bieżącego'));
 assert(q('.ps-replay-live-state').textContent.includes('Formularz i przyciski wykonania dotyczą stanu bieżącego'));
 await q('#ps-cancel').click();await settle();assert.equal(cancelInput.revision,3);assert.equal(controller.getState().run.state,'CANCELLED');assert.equal(controller.getState().processPreview.revision,2);
 await q('#ps-replay-live').click();await settle();assert.equal(controller.getState().processPreview.mode,'LIVE');assert.equal(q('.ps-task-column').dataset.viewRevision,'4');assert(q('.ps-task-column').textContent.includes('Nowy opis etapu bieżącego'));assert.equal(q('.ps-task-column').querySelector('[data-waiting="true"]'),null);
 const hold=deferred();readHold=hold;q('#ps-replay-slider').value='0';await q('#ps-replay-slider').fire('input');await settle();await q('#ps-replay-live').click();hold.resolve({run:versions.get(1),revision:1,basis:{historical:true}});await settle();assert.equal(controller.getState().processPreview.mode,'LIVE');
 const unknown=ctx.problemScene({state:'OUTCOME_UNKNOWN',active_call:'C',calls:[{id:'C',role:'R',provider:'SAAS',status:'IN_PROGRESS'}]});assert.equal(unknown.nodes[0].waiting,false);assert.equal(unknown.nodes[0].state,'OUTCOME_UNKNOWN');
 const ended=ctx.problemScene({state:'CANCELLED',active_call:'C',calls:[{id:'C',role:'R',provider:'SAAS',status:'IN_PROGRESS'}]});assert.equal(ended.nodes[0].waiting,false);assert.equal(ended.nodes[0].active,false);
 assert.equal(received.filter(row=>row[0]==='start').length,1);assert.equal(received.filter(row=>row[0]==='cancel').length,1);
 const beforeDestroy=host.textContent;controller.destroy();assert.equal(timers.size,0);assert.equal(host.textContent,beforeDestroy);
 console.log(JSON.stringify({status:'PASS',checks:10,qualification:'PRODUCTION_GENERATION_UI_AND_REPLAY;DOM_DOUBLE;CONTROLLED_READ_ONLY_HISTORY;NATIVE_IMPORT_AND_RENDER_SEPARATE'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
