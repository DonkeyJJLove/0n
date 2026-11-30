/* Production UI and client with a DOM double; no browser or live transport. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
(async()=>{
 const plain=x=>JSON.parse(JSON.stringify(x)),checks=[],mark=x=>checks.push(x);
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(ns,tag)=>new Element(tag);
 const ctx=vm.createContext({document,structuredClone,URL,console,crypto:{randomUUID:()=> 'new-r81'},
  setInterval:()=>1,clearInterval:()=>{}});
 vm.runInContext('(()=>{'+fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,'')+';globalThis.createBranchClient=createBranchClient;})()',ctx);
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/problem-solving.js'),'utf8').replace(/^export /gm,''),ctx);
 const call={id:'q',purpose:'PLAN_REVIEW',provider:'SAAS',role:'Recenzent planu',status:'WAITING_TRANSPORT'};
 const run={id:'mission',state:'REASONING',active_call:'q',calls:[call],goal:'Preserved goal',step:9,
  execution_status:{active:false,waiting_for_model:false,presentation_state:'WAITING_TRANSPORT',
   wait:{call_id:'q',paused:true,can_resume:true,token:'exact-token',send_admission:'NOT_ADMITTED',external_send_count:0,reason:'EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED'}}};
 let out=ctx.problemExecution(run);
 assert(out.text.includes('pytanie nie zostało jeszcze wysłane'));assert(!out.text.includes('Oczekiwanie na odpowiedź'));
 assert.equal(out.waiting,false);assert.equal(out.transportWaiting,true);mark('unsent_wait_is_not_presented_as_model_thinking');
 const graph=ctx.problemScene(run);assert(graph.nodes.every(n=>!n.active&&!n.waiting));mark('no_inference_animation_for_queued_turn');
 const unknown=structuredClone(run);unknown.execution_status.wait.send_admission='UNCONFIRMED_CURRENT_READBACK';
 assert(ctx.problemExecution(unknown).text.includes('nie można potwierdzić'));mark('outage_is_not_falsely_reported_as_known_zero_send');
 const automatic=structuredClone(run);automatic.execution_status.wait.paused=false;
 assert(ctx.problemExecution(automatic).text.includes('zwolnienie poprzedniej tury'));mark('bounded_pre_send_continuation_is_explicit');
 const calls=[];const client=ctx.createBranchClient(async(url,args)=>{calls.push({url,args:plain(args)});return {run:plain(run)};});
 await client.resumeProblemTransport(run);
 assert.deepStrictEqual(calls,[{url:'/api/development/problem/resume-transport',args:{id:'mission',call_id:'q',wait_token:'exact-token'}}]);
 mark('explicit_control_binds_same_problem_call_and_current_wait_token');
 assert.equal(run.goal,'Preserved goal');assert.equal(run.step,9);mark('view_and_control_do_not_change_goal_or_budget');
 const expired=structuredClone(run);expired.state='OUTCOME_UNKNOWN';expired.calls[0].status='OUTCOME_UNKNOWN';
 expired.execution_status.presentation_state='RESPONSE_OBSERVATION_PAUSED';
 expired.execution_status.wait={call_id:'q',paused:true,external_send_count:1,reason:'EXACT_RESPONSE_OBSERVATION_TIMEOUT'};
 const paused=ctx.problemExecution(expired);assert(paused.stopped);assert(!paused.waiting);assert(paused.text.includes('nieustalony'));
 assert(ctx.problemScene(expired).nodes.every(n=>!n.active&&!n.waiting));
 console.log(JSON.stringify({status:'PASS',checks_count:checks.length,checks,qualification:'PRODUCTION_UI_CLIENT_WITH_DOM_DOUBLE;NO_LIVE_PROVIDER'}));
})().catch(e=>{console.error(e.stack||e);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
