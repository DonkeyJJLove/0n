const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<120;n++)await Promise.resolve();}
(async()=>{
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(namespace,tag)=>{const n=new Element(tag);n.namespaceURI=namespace;return n;};
 const timers=new Map();let timerId=0,uuid=0,prepares=0,starts=0;
 const ctx=vm.createContext({document,structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
   setInterval:fn=>{timers.set(++timerId,fn);return timerId;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/problem-solving.js'),'utf8').replace(/^export /gm,''),ctx);
 const packet=(id,revision,origin='SCENE')=>({schema:'lion.bound-artifact/v1',status:'READY',ref:{kind:'ARTIFACT',id,revision},origin,
   artifact:{id,name:'Artifact '+id,kind:'software',revision,digest:'a'.repeat(64)},relations:[],dependencies:[],source_pins:[],
   context_digest:'ctx:'+id+':'+revision,selection_digest:'sel:'+id+':'+revision,historical:origin==='HISTORY'});
 const seen=[];let run,volatileReads=0;
 const client={async resolveSelection(ref,context,origin){if(ref.id==='stale')throw Error('SELECTION_STALE');const result=packet(ref.id,ref.revision,origin);if(ref.id==='volatile')result.selection_digest='volatile-version-'+Math.min(2,++volatileReads);return result;},
   async prepareProblem(args){prepares++;seen.push(structuredClone(args));run={id:args.id,goal:args.description,state:'PREPARED',revision:1,digest:'prepared',step:0,model_calls:0,
     budget:{max_steps:24,max_model_calls:48},artifacts:{},calls:[],events:[],criteria_status:[],bound_subject:packet(args.ref.id,args.ref.revision,args.selection.origin)};return structuredClone(run);},
   async startProblem(value){starts++;run={...run,state:'REASONING',revision:2};return structuredClone(run);},
   async listProblems(){return {items:[]};},async getProblem(){return structuredClone(run);},async cancelProblem(){return {...run,state:'CANCELLED',revision:3};}};
 const mount=(id,revision,origin='SCENE')=>{const host=e('section','host-'+(++uuid),body),context=id?{label:'Selected '+id,revision,selection_origin:origin,subject:{ref:{kind:'ARTIFACT',id,revision},context:{}}}:null;
   return {host,context,controller:ctx.mountProblemSolving({host,context,client,initialGoal:'Change selected object'}),q:selector=>host.querySelector(selector)};};
 const missing=mount(null);await settle();assert(missing.q('#ps-prepare').disabled);assert(missing.host.textContent.includes('Brak wybranego artefaktu'));assert.equal(prepares,0);missing.controller.destroy();
 const a=mount('A',7);await settle();assert.equal(a.q('#ps-bound-identity').dataset.primaryArtifactId,'A');assert.equal(a.q('#ps-bound-identity').dataset.subjectRevision,'7');assert(!a.q('#ps-prepare').disabled);
 await a.q('#ps-prepare').click();await settle();assert.equal(seen[0].ref.id,'A');assert.equal(seen[0].selection_policy,'BOUND_ARTIFACT_V1');assert.equal(seen[0].selection.selection_digest,'sel:A:7');assert.equal(seen[0].selection.context_digest,'ctx:A:7');
 await a.q('#ps-start').click();await settle();assert.equal(starts,1);a.context.subject.ref={kind:'ARTIFACT',id:'B',revision:9};
 for(const tick of timers.values())await tick();await settle();assert.equal(a.q('#ps-bound-identity').dataset.primaryArtifactId,'A');assert(a.q('#ps-bound-identity').textContent.includes('zamrożony'));
 const b=mount('B',9,'PANEL');await settle();assert.equal(b.q('#ps-bound-identity').dataset.primaryArtifactId,'B');assert.equal(b.controller.getState().run,null);assert.equal(a.controller.getState().run.bound_subject.artifact.id,'A');
 const configured=mount('UI:panel',3,'CONFIGURATION');await settle();await configured.q('#ps-prepare').click();await settle();assert.equal(seen.at(-1).selection.origin,'CONFIGURATION');assert.equal(seen.at(-1).ref.id,'UI:panel');
 const stale=mount('stale',1);await settle();assert(stale.q('#ps-prepare').disabled);assert(stale.host.textContent.includes('SELECTION_STALE'));
 const historical=mount('H',2,'HISTORY');await settle();assert(historical.q('#ps-prepare').disabled);assert(historical.q('#ps-bound-identity').textContent.includes('tylko odczyt'));
 const volatile=mount('volatile',1,'CONFIGURATION');await settle();const before=prepares;await volatile.q('#ps-prepare').click();await settle();assert.equal(prepares,before);assert(volatile.host.textContent.includes('przygotuj program ponownie'));assert.equal(volatile.q('#ps-bound-identity').dataset.selectionDigest,'volatile-version-2');await volatile.q('#ps-prepare').click();await settle();assert.equal(prepares,before+1);assert.equal(seen.at(-1).selection.selection_digest,'volatile-version-2');
 const waiting=ctx.problemExecution({state:'REASONING',active_call:'call-actual',calls:[{id:'call-actual',role:'Recenzent planu',provider:'SAAS',status:'IN_PROGRESS',started_unix:Date.now()/1000-10}]});
 assert(waiting.waiting);assert(waiting.text.includes('Oczekiwanie na odpowiedź'));assert(waiting.text.includes('Recenzent planu / SAAS'));assert(waiting.text.includes('call-actual'));
 run={...a.controller.getState().run,bound_subject:null,revision:99};for(const tick of timers.values())await tick();await settle();assert.equal(a.q('#ps-bound-identity').dataset.selectionStatus,'UNAVAILABLE');assert.equal(a.q('#ps-bound-identity').dataset.primaryArtifactId,'');assert(a.q('#ps-bound-identity').textContent.includes('Starsza misja'));
 for(const view of [a,b,configured,stale,historical,volatile])view.controller.destroy();assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',checks:10,qualification:'PRODUCTION_UI_WITH_DOM_DOUBLE;CONTROLLED_BACKEND;NATIVE_END_TO_END_SEPARATE'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
