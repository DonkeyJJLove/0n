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
 const requestDigest='b'.repeat(64),plan={path:'run_studio.py',digest:requestDigest,allowed:false,reason:'META_SBOM_APPROVAL_REQUIRED'};
 save({...head,revision:3,step:2,state:'WAITING_META_SBOM',active_call:null,source_effect:'NONE',deadline_unix:Date.now()/1000+120,
   source_publication_wait:{plans:[plan]},git_review:{head:'1234567890ab00',remote_pr:{status:'NOT_CREATED'}},
   digest:'digest3',goal_agenda_view:{enabled:true,obligations:[{id:'real-task',kind:'IMPLEMENTATION',description:'Nowy opis etapu bieżącego',status:'PASS'}]}});
 for(const tick of [...timers.values()])await tick();await settle();
 assert.equal(controller.getState().run.revision,3);assert.equal(controller.getState().processPreview.revision,2);assert.equal(q('.ps-task-column').dataset.liveRevision,'3');
 assert(q('.ps-task-column').textContent.includes('Usuń napis z nagłówka panelu głównego'));assert(!q('.ps-task-column').textContent.includes('Nowy opis etapu bieżącego'));
 assert(q('.ps-replay-live-state').textContent.includes('Formularz i przyciski wykonania dotyczą stanu bieżącego'));
 const card=q('#ps-publication-wait');
 assert.equal(card.hidden,false);assert.equal(card.parentElement.children[1],card);
 assert(card.textContent.includes('Misja nie zapisała zmian w źródłach'));assert(card.textContent.includes('1234567890ab'));
 assert(card.textContent.includes('brak utworzonego PR'));assert(card.textContent.includes(plan.path));
 await q('[aria-controls="ps-publication-wait"]').click();assert.equal(document.activeElement,card);
 const observed=[],target={digest:requestDigest,path:plan.path,state:'PENDING'};
 let found=true,fail=false,operatorPanel;
 Object.defineProperties(Element.prototype,{firstElementChild:{get(){return this.children[0];}},childElementCount:{get(){return this.children.length;}}});
 const meta=vm.createContext({document,URLSearchParams});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/meta-sbom.js'),'utf8').replace(/^export /gm,''),meta);
 ctx.window={LionControlDeck:{async openMetaRequest(digest,onRead){
   assert.equal(digest,requestDigest);
   operatorPanel=meta.createMetaSbomPanel(async(route,body)=>{
     assert.equal(body,undefined);observed.push(route);
     if(fail)throw Error('test read');
     const other={digest:'f'.repeat(64),path:'inne.py',state:'PENDING'};
     const rows=route.includes('request_offset=32')?[found?target:other]:Array(32).fill(other);
     return {protected:true,paused:false,generation:7,requests:rows,events:[],request_total:33};
   },{digest,onRead});
   await operatorPanel.refresh();operatorPanel.focusRequest();
 }}};
 await card.querySelector('.ps-publication-request').querySelector('button').click();
 assert.deepEqual(observed,['/api/meta-sbom/status','/api/meta-sbom/status?request_offset=32']);
 assert.equal(operatorPanel.element.querySelectorAll('.meta-request').length,1);assert(!operatorPanel.element.textContent.includes('inne.py'));
 assert(card.textContent.includes('Odczyt w panelu operatora · Oczekuje na decyzję'));
 target.state='APPROVED';await operatorPanel.refresh();
 assert(card.textContent.includes('Odczyt w panelu operatora · Dopuszczony'));assert.equal(received.filter(row=>row[0]==='start').length,1);
 target.state='REVOKED';await operatorPanel.refresh();assert(card.textContent.includes('Odczyt w panelu operatora · Cofnięty'));
 found=false;await operatorPanel.refresh();assert.equal(operatorPanel.element.querySelectorAll('.meta-request').length,0);
 assert(card.textContent.includes('Brak wniosku w odczycie operatora'));
 fail=true;await operatorPanel.refresh();assert(card.textContent.includes('Stan nieznany po błędzie odczytu'));operatorPanel.dispose();
 head.deadline_unix=Date.now()/1000-2;head.source_effect='PARTIALLY_APPLIED';
 for(const tick of [...timers.values()])await tick();await settle();
 assert(card.textContent.includes('Upłynął termin publikacji'));assert(card.textContent.includes('Część zmian została zapisana'));
 assert.equal(q('#ps-resume-publication').hidden,true);assert.equal(q('#ps-resume-publication').disabled,true);
 await q('#ps-cancel').click();await settle();assert.equal(cancelInput.revision,3);assert.equal(controller.getState().run.state,'CANCELLED');assert.equal(controller.getState().processPreview.revision,2);
 await q('#ps-replay-live').click();await settle();assert.equal(controller.getState().processPreview.mode,'LIVE');assert.equal(q('.ps-task-column').dataset.viewRevision,'4');assert(q('.ps-task-column').textContent.includes('Nowy opis etapu bieżącego'));assert.equal(q('.ps-task-column').querySelector('[data-waiting="true"]'),null);
 const hold=deferred();readHold=hold;q('#ps-replay-slider').value='0';await q('#ps-replay-slider').fire('input');await settle();await q('#ps-replay-live').click();hold.resolve({run:versions.get(1),revision:1,basis:{historical:true}});await settle();assert.equal(controller.getState().processPreview.mode,'LIVE');
 const unknown=ctx.problemScene({state:'OUTCOME_UNKNOWN',active_call:'C',calls:[{id:'C',role:'R',provider:'SAAS',status:'IN_PROGRESS'}]});assert.equal(unknown.nodes[0].waiting,false);assert.equal(unknown.nodes[0].state,'OUTCOME_UNKNOWN');
 const ended=ctx.problemScene({state:'CANCELLED',active_call:'C',calls:[{id:'C',role:'R',provider:'SAAS',status:'IN_PROGRESS'}]});assert.equal(ended.nodes[0].waiting,false);assert.equal(ended.nodes[0].active,false);
 assert.equal(received.filter(row=>row[0]==='start').length,1);assert.equal(received.filter(row=>row[0]==='cancel').length,1);
 const completed=structuredClone(head);
 delete completed.source_publication_wait;
 Object.assign(completed,{state:'RESULT_READY',source_effect:'APPLIED_AND_READBACK_RECONCILED',
   git_finalization:{enabled:true,commit:'1234567890ab00',stages:[{id:'FAST_FORWARD',status:'DONE',label:'Zapis liniowy historii'}]},
   publication:{receipts:[{receipt_id:'source-receipt-R',path:plan.path,plan_id:'plan-P',kind:'EXECUTE',
     status:'APPLIED',meta_sbom_digest:requestDigest,meta_readback:'CONFIRMED',readback:{verified:true}}],
     readback:[{path:plan.path,sha256:'c'.repeat(64)}]}});
 const completeHost=e('section','reopened-result',body),completeClient={...client,resolveSelection:undefined,async prepareProblem(){return completed;}};
 const resultView=ctx.mountProblemSolving({host:completeHost,client:completeClient,context:{label:'Drugi projekt',revision:22},initialGoal:'Sprawdź publikację'});
 await settle();await completeHost.querySelector('#ps-prepare').click();await settle();
 const resultCard=completeHost.querySelector('#ps-publication-wait');
 assert.equal(resultCard.hidden,false);assert.equal(resultCard.dataset.applied,'true');assert(resultCard.textContent.includes('Zmiany zapisane w źródłach'));
 assert(resultCard.textContent.includes('potwierdzono fast-forward'));assert(resultCard.textContent.includes('brak utworzonego PR'));
 assert(resultCard.textContent.includes('source-receipt-R'));assert(resultCard.textContent.includes('c'.repeat(64)));
 assert(!resultCard.textContent.includes('Upłynął'));assert(!resultCard.textContent.includes('Wstrzymana'));assert.equal(completeHost.querySelector('#ps-resume-publication').hidden,true);
 found=true;fail=false;target.state='APPLIED';await resultCard.querySelector('.ps-publication-request').querySelector('button').click();
 assert(resultCard.textContent.includes('Odczyt w panelu operatora · Zapisany'));operatorPanel.dispose();
 resultView.destroy();
 const beforeDestroy=host.textContent;controller.destroy();assert.equal(timers.size,0);assert.equal(host.textContent,beforeDestroy);
 console.log(JSON.stringify({status:'PASS',checks:10,qualification:'PRODUCTION_GENERATION_UI_AND_REPLAY;DOM_DOUBLE;CONTROLLED_READ_ONLY_HISTORY;NATIVE_IMPORT_AND_RENDER_SEPARATE'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
