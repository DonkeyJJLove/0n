'use strict';
// Actual transformed Browser and scoped-dispatch owner; only DOM/HTTP are inert.
const test=require('node:test'),assert=require('node:assert/strict'),path=require('node:path'),vm=require('node:vm');
const fs=require('node:fs'),crypto=require('node:crypto');
const root=process.env.LION_TEST_BROWSER_ROOT;
const {EmbeddedBrowser,observeScript}=require(path.join(root,'browser.cjs'));
const {sameConversation,conversationGuard,READINESS_REVISION}=require(path.join(root,'send-once.cjs'));
const {installScopedDispatch,PROTOCOL,LEDGER_KEY,ExactPreDispatchError,FIELDS}=require(path.join(root,'scoped-dispatch.cjs'));
const {requestHash}=require(path.join(root,'exact-relay.cjs'));
const project='https://chatgpt.com/g/g-p-0123456789abcdef0123456789abcdef-fixture-label/project';
const key='0123456789abcdef0123456789abcdef',id='00000000-0000-4000-8000-000000000001';
const plain='https://chatgpt.com/c/'+id,scoped=project.replace('/project','/c/'+id);
function browser({url=scoped,ui={},redirect=null,afterFill=null,clickThrows=false}={}){
 const state={url,ui:{composer:true,empty:true,busy:false,experience:'CHAT',...ui},loads:[],clicks:0,filled:'',polls:0};
 const p={textContent:'',focus(){},dispatchEvent(){},closest:()=>form};
 const button={disabled:false,click(){state.clicks++;if(clickThrows)throw Error('ACK_LOST')}};
 const form={querySelector:()=>button};
 const contents={isDestroyed:()=>false,getURL:()=>state.url,loadURL:async value=>{state.loads.push(value);state.url=redirect||value},
  async executeJavaScriptInIsolatedWorld(_world,[{code}]){
   if(code===observeScript){state.polls++;return {...state.ui}}
   const location=new URL(state.url),document={querySelector:selector=>selector.startsWith('button')?button:p,
    execCommand(_command,_show,text){p.textContent=text;state.filled=text;if(afterFill)state.url=afterFill;return true}};
   return vm.runInNewContext(code,{URL,location,document,InputEvent:class{},Event:class{}},{timeout:1000});
  }};
 const b=new EmbeddedBrowser(contents,project);return {b,state,p,button};
}
test('exact captured timeout is zero-click and does not prove historical UI cause',()=>{
 const f=JSON.parse(fs.readFileSync(process.env.LION_TEST_INCIDENT,'utf8'));
 assert.equal(f.reason,'BROWSER_WAIT_TIMEOUT');assert.equal(f.node_ledger.result.state,'NO_SEND');
 assert.equal(f.node_ledger.result.external_send_count,0);assert.equal(f.node_dispatch.send_evidence.phase,'PRE_CLICK');
 assert.equal(f.node_dispatch.conversation_url,f.later_browser_observation.binding.url);
 assert.match(f.qualification,/EXACT_UI_CONDITION_AT_TIMEOUT_NOT_ARCHIVED/);
});
test('same thread accepts both routes and a changed project label without navigation',async()=>{
 for(const url of [plain,scoped,scoped.replace('fixture-label','renamed-project')]){
  const {b,state}=browser({url});await b.navigateExact(plain);assert.equal(state.loads.length,0);
  assert.equal(b.lastReadiness.reason,'READY');assert.equal(b.lastReadiness.revision,READINESS_REVISION);
 }
});
test('conversation guard rejects other threads, project, query, fragment, credentials and origin',()=>{
 for(const url of [plain+'?q=secret',plain+'#auth',plain.replace(id,'another-id'),
  scoped.replace(key,'f'.repeat(32)),plain.replace('chatgpt.com','evil.test'),plain.replace('https://','https://user:secret@'),project]){
  assert.equal(sameConversation(url,plain,project),false,url);assert.equal(conversationGuard(url,id,key),false,url);
 }
});
test('canonical redirect during navigation preserves identity and permits one send',async()=>{
 const {b,state}=browser({url:plain.replace(id,'different'),redirect:scoped});
 await b.sendToConversation(plain,'LPCL/1.2 request',()=>true);
 assert.deepEqual(state.loads,[plain]);assert.equal(state.clicks,1);assert.equal(b.sendEvidence.phase,'CLICK_COMMITTED');
});
test('route alias between fill and click is guarded by native identity',async()=>{
 const {b,state}=browser({url:plain,afterFill:scoped});await b.sendToConversation(plain,'exact prompt',()=>true);
 assert.equal(state.clicks,1);assert.equal(state.filled,'exact prompt');
});
test('different thread between fill and click cannot receive this prompt',async()=>{
 const {b,state}=browser({url:plain,afterFill:plain.replace(id,'foreign')});b._sleep=async()=>{};
 let clock=0;const original=Date.now;Date.now=()=>clock; b._sleep=async ms=>{clock+=ms};
 try{await assert.rejects(b.sendToConversation(plain,'exact prompt',()=>true),e=>e.external_send_count===0&&e.no_send_attempt===true)}finally{Date.now=original}
 assert.equal(state.clicks,0);
});
test('each readiness refusal keeps bounded booleans and never copies editor text',async()=>{
 for(const [ui,reason] of [[{busy:true},'GENERATION_IN_PROGRESS'],[{empty:false},'DRAFT_PRESENT'],[{composer:false},'COMPOSER_UNAVAILABLE'],[{experience:'WORK'},'WORK_MODE_FORBIDDEN']]){
  const {b,state}=browser({ui});b._wait=async check=>{assert.equal(await check(),false);throw Error('BROWSER_WAIT_TIMEOUT')};
  await assert.rejects(b.navigateExact(scoped),e=>e.readiness.reason===reason&&/^EXACT_BROWSER_/.test(e.message));
  assert.equal(state.clicks,0);assert(!JSON.stringify(b.lastReadiness).includes('prompt'));
 }
});
test('existing exact-request lease bounds polling and retains click time reserve',async()=>{
 const {b}=browser({ui:{busy:true}});const original=Date.now;Date.now=()=>100000;
 let timeout;b._wait=async(_check,ms)=>{timeout=ms;throw Error('BROWSER_WAIT_TIMEOUT')};
 try{await assert.rejects(b.navigateExact(scoped,{deadline:190000}));assert.equal(timeout,65000);
  await assert.rejects(b.navigateExact(scoped,{deadline:110000}));assert.equal(timeout,0);
 }finally{Date.now=original}
});
test('generation can settle while readiness is polled without clicking',async()=>{
 const {b,state}=browser({ui:{busy:true}});let polls=0;b._sleep=async()=>{if(++polls===3)state.ui.busy=false};
 await b.navigateExact(scoped);assert.equal(polls,3);assert.equal(state.clicks,0);assert.equal(b.lastReadiness.reason,'READY');
});
test('lost click acknowledgement never becomes a proven no-send',async()=>{
 const {b,state}=browser({clickThrows:true});await assert.rejects(b.sendToConversation(scoped,'exact prompt',()=>true),e=>e.no_send_attempt!==true);
 assert.equal(state.clicks,1);assert.equal(b.sendEvidence.phase,'CLICK_ATTEMPTED');
});
const sha=x=>crypto.createHash('sha256').update(x).digest('hex');
function setup(ui={}){
 const question=r=>['conversation_id','binding_epoch','lane_id','request_message_id','causation_id','correlation_id','context_digest','shared_context_digest'].map(k=>k+'='+r[k]).join('\n');
 const candidate={request_id:'saas-readiness',conversation_id:'conv-readiness',request_message_id:'msg-readiness',binding_epoch:1,lane_id:'lane-readiness',causation_id:'cause-readiness',correlation_id:'corr-readiness',context_digest:'1'.repeat(64),shared_context_digest:'2'.repeat(64),binding_context_digest:'3'.repeat(64)};
 candidate.projection_digest=sha(question(candidate));const settings=new Map(),turns=new Map(),f=browser({ui});let dispatches=0;
 class Consumer{
  constructor(){this.enabled=false;this.running=false;this.inFlight=new Set();this.dispatchMap={};this.turnMap={};this.now=Date.now;this.browser=f.b;this.store={setting:k=>settings.get(k),setSetting:(k,v)=>settings.set(k,v)};this.exactMediatorReady=()=>true;}
  async panel(route){return route.includes('/pending?')?{candidates:[candidate]}:{state:'OPEN',current_binding:{binding_epoch:1}}}
  async mc(){return {request_id:candidate.request_id,status:'WAITING_SUPERVISOR',scope_type:'CONTROL_PLANE',scope_id:'GLOBAL_SUPERVISOR_CHANNEL',mission_id:null,thread_id:null,authority_effect:'NONE',transport:'CHATGPT_SENTINELX_MCP',question:question(candidate),question_digest:candidate.projection_digest}}
  async ingress(route,method,body){
   if(route.startsWith('/v1/events?'))return {events:[]};
   if(route==='/v1/turns'&&method==='POST'){const turn={...body,turn_id:'turn_readiness',status:'PENDING',request_hash:requestHash(body)};turns.set(turn.turn_id,turn);return {turn}}
   return {turn:turns.get(decodeURIComponent(route.split('/').at(-1)))};
  }
  _validate(){} _persist(){} _bridgeFor(){return {external_thread_ref:id}} _conversationUrl(){return scoped}
  async _dispatch(row){dispatches++;await this.browser.sendToConversation(scoped,'LPCL/1.2 bound prompt',()=>true);this.dispatchMap[row.request_id]={state:'SEND_COMMITTED'}}
 }
 installScopedDispatch(Consumer);const c=new Consumer(),dto={schema:PROTOCOL,...Object.fromEntries(FIELDS.map(k=>[k,candidate[k]])),expires_at:new Date(Date.now()+90000).toISOString()};
 return {...f,c,settings,dto,get dispatches(){return dispatches}};
}
test('busy preflight returns authenticated no-admission and later exact request succeeds once',async()=>{
 const f=setup({busy:true});f.b._wait=async()=>{throw Error('BROWSER_WAIT_TIMEOUT')};
 await assert.rejects(f.c.dispatchExactOnce(f.dto),e=>e instanceof ExactPreDispatchError&&e.toJSON().state==='WAITING_TURN_READY'&&e.toJSON().attempt_admitted===false&&e.toJSON().readiness.reason==='GENERATION_IN_PROGRESS');
 assert.equal(f.settings.has(LEDGER_KEY),false);assert.equal(f.dispatches,0);assert.equal(f.state.clicks,0);
 f.state.ui.busy=false;const result=await f.c.dispatchExactOnce(f.dto);assert.equal(result.external_send_count,1);assert.equal(f.state.clicks,1);
 await f.c.dispatchExactOnce(f.dto);assert.equal(f.dispatches,1);assert.equal(f.state.clicks,1);assert.equal(f.c.enabled,false);
});
test('draft blocks before admission and is never cleared or overwritten',async()=>{
 const f=setup({empty:false});f.p.textContent='operator draft';f.b._wait=async()=>{throw Error('BROWSER_WAIT_TIMEOUT')};
 await assert.rejects(f.c.dispatchExactOnce(f.dto),e=>e.toJSON().state==='PRE_DISPATCH_BLOCKED'&&e.toJSON().readiness.reason==='DRAFT_PRESENT');
 assert.equal(f.settings.has(LEDGER_KEY),false);assert.equal(f.p.textContent,'operator draft');assert.equal(f.state.clicks,0);
});
test('old NO_SEND admission remains terminal and cannot be automatically replayed',async()=>{
 const f=setup();const incident=JSON.parse(fs.readFileSync(process.env.LION_TEST_INCIDENT,'utf8'));
 const exact=Object.fromEntries(FIELDS.map(k=>[k,f.dto[k]])),pin=sha(JSON.stringify(exact));
 const result={...incident.node_ledger.result,...exact,dispatch_digest:pin};
 f.settings.set(LEDGER_KEY,JSON.stringify({[exact.request_id]:{...incident.node_ledger,exact,dispatch_digest:pin,result}}));
 const observed=await f.c.dispatchExactOnce(f.dto);assert.equal(observed.state,'NO_SEND');assert.equal(observed.idempotent,true);
 assert.equal(f.dispatches,0);assert.equal(f.state.clicks,0);
});
test('expired lease after readiness cannot admit or click',async()=>{
 const f=setup();f.b.navigateExact=async()=>{f.c.now=()=>Date.parse(f.dto.expires_at)+1};
 await assert.rejects(f.c.dispatchExactOnce(f.dto),/EXPIRY/);assert.equal(f.settings.has(LEDGER_KEY),false);assert.equal(f.state.clicks,0);
});
