'use strict';
const {observeClaimClock}=require('./claim-clock.cjs');
// The original pinned Consumer methods are exercised, including _dispatch,
// _turnFor, _validate and bridge/evidence persistence. Browser and MC are inert
// fixtures. The ingress fixture uses durable SQLite and the captured HTTP
// contract; it is not a production service or a real SaaS inference.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),http=require('node:http');
const {createHash}=require('node:crypto');
const {DatabaseSync}=require('node:sqlite');
const {Module}=require('node:module');
const {installScopedDispatch,PROTOCOL,FIELDS,LEDGER_KEY,ExactPreDispatchError}=require('./scoped-dispatch.cjs');
const {requestHash,KEY:RELAY_KEY}=require('./exact-relay.cjs');
const {MAX_PAGES}=require('./exact-turn-lookup.cjs');
const fixture=path.resolve(__dirname,'../../tests/fixtures/browser_upstream_pr432');
const sha=value=>createHash('sha256').update(typeof value==='string'?value:JSON.stringify(value)).digest('hex');
assert.equal(sha(fs.readFileSync(path.join(fixture,'canonical-conversation-consumer.cjs')).toString()),'8e54b08c36546414897e470c11c09c7e3d2468ca67ed98057f850a35be850fe1');
assert.equal(sha(fs.readFileSync(path.join(fixture,'conversation.cjs')).toString()),'5a49df7923e2536a914bebd7da8e1252fbd53c2bb90790379cabc14b637fdab9');
// Apply the same narrowly checked bridge-context correction as the production
// builder to these verified upstream bytes. All Consumer methods remain real.
const consumerPath=path.join(fixture,'canonical-conversation-consumer.cjs');
const originalConsumer=fs.readFileSync(consumerPath,'utf8');
const before='context_snapshot_digest:candidate.context_digest,';
assert.equal(originalConsumer.split(before).length-1,1);
const compiled=new Module(consumerPath,module);compiled.filename=consumerPath;compiled.paths=Module._nodeModulePaths(fixture);
compiled._compile(originalConsumer.replace(before,'context_snapshot_digest:candidate.binding_context_digest,'),consumerPath);
const {CanonicalConversationSaaSConsumer:Upstream}=compiled.exports;
class Consumer extends Upstream{}
installScopedDispatch(Consumer);
const CLOCK=Date.parse('2026-10-18T18:00:00.000Z');
const PROJECT='https://chatgpt.com/g/g-p-0123456789abcdef0123456789abcdef-lion/project';
const clone=value=>JSON.parse(JSON.stringify(value));
const pins=row=>Object.fromEntries(FIELDS.map(key=>[key,row[key]]));
const questionFor=value=>['LION MODEL CHAT — immutable context snapshot.',...['conversation_id','binding_epoch','lane_id','request_message_id','causation_id','correlation_id','context_digest','shared_context_digest'].map(k=>k+'='+value[k]),'USER: fixture question'].join('\n');
function candidate(){
 const value={request_id:'saas-current',conversation_id:'conv-current',request_message_id:'message-current',binding_epoch:1,lane_id:'lane-current',causation_id:'cause-current',correlation_id:'correlation-current',context_digest:'1'.repeat(64),shared_context_digest:'2'.repeat(64),binding_context_digest:'9'.repeat(64)};
 const question=questionFor(value);
 value.projection_digest=sha(question);return {value,question};
}
async function setup(t){
 const directory=fs.mkdtempSync(path.join(os.tmpdir(),'lion-exact-flow-'));
 const db=new DatabaseSync(path.join(directory,'fixture.sqlite3'));
 db.exec('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);CREATE TABLE turns(id TEXT PRIMARY KEY,command_id TEXT UNIQUE NOT NULL,document TEXT NOT NULL);CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT,document TEXT NOT NULL)');
 const store={setting:key=>db.prepare('SELECT value FROM settings WHERE key=?').get(key)?.value,setSetting:(key,value)=>db.prepare('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value').run(key,value)};
 const {value:c,question}=candidate(),calls=[],external=[],messages=[{message_id:c.request_message_id,conversation_id:c.conversation_id,binding_epoch:1,lane_id:c.lane_id,role:'USER',content:'fixture question',metadata:{}}],delivery=[];
 const conversation={conversation_id:c.conversation_id,state:'ACTIVE',current_binding:{binding_epoch:1,context_digest:c.binding_context_digest},external_bridges:[]};
 const broker={request_id:c.request_id,request_code:'FIXTURE',status:'WAITING_SUPERVISOR',scope_type:'CONTROL_PLANE',scope_id:'GLOBAL_SUPERVISOR_CHANNEL',mission_id:null,thread_id:null,transport:'CHATGPT_SENTINELX_MCP',authority_effect:'NONE',question,question_digest:c.projection_digest,claim_generation:0};
 const f={c,question,calls,external,messages,delivery,conversation,broker,store,clock:CLOCK,createCount:0,claims:0,responses:0,failAfterTurnCreate:false,failAfterExternalSend:false,mediatorReady:true};
 const publicTurn=turn=>{const {metadata,completed_by,...out}=turn;return out};
 const readTurn=id=>{const row=db.prepare('SELECT document FROM turns WHERE id=?').get(id);return row?JSON.parse(row.document):null};
 const saveTurn=turn=>db.prepare('UPDATE turns SET document=? WHERE id=?').run(JSON.stringify(turn),turn.turn_id);
 f.turns=()=>db.prepare('SELECT document FROM turns ORDER BY id').all().map(r=>JSON.parse(r.document));
 const server=http.createServer(async(req,res)=>{
  const send=(code,value)=>{res.writeHead(code,{'content-type':'application/json'});res.end(JSON.stringify(value))};
  if(req.headers['x-lion-token']!=='inert-fixture-ingress-token')return send(401,{error:'AUTH_REQUIRED'});
  const url=new URL(req.url,'http://127.0.0.1');let raw='';for await(const part of req)raw+=part;
  const body=raw?JSON.parse(raw):null;calls.push(['ingress',req.method,url.pathname+url.search]);
  if(req.method==='GET'&&url.pathname==='/v1/events'){
   const after=Number(url.searchParams.get('after')||0);
   const events=db.prepare('SELECT seq,document FROM events WHERE seq>? ORDER BY seq').all(after).map(r=>({seq:r.seq,...JSON.parse(r.document)}));
   return send(200,{events});
  }
  if(req.method==='POST'&&url.pathname==='/v1/turns'){
   const digest=requestHash(body),prior=db.prepare('SELECT document FROM turns WHERE command_id=?').get(body.command_id);
   if(prior){const turn=JSON.parse(prior.document);return turn.request_hash===digest?send(200,{duplicate:true,turn:publicTurn(turn)}):send(409,{error:'COMMAND_ID_PAYLOAD_CONFLICT'})}
   const turn={...body,turn_id:'turn_'+(f.turns().length+1),request_hash:digest,status:'PENDING',created_at:new Date(f.clock).toISOString()};
   db.prepare('INSERT INTO turns VALUES(?,?,?)').run(turn.turn_id,turn.command_id,JSON.stringify(turn));
   db.prepare('INSERT INTO events(document) VALUES(?)').run(JSON.stringify({type:'turn.pending',data:{turn_id:turn.turn_id,command_id:turn.command_id}}));
   f.createCount++;
   if(f.failAfterTurnCreate){res.destroy();return}
   return send(201,{duplicate:false,turn:publicTurn(turn)});
  }
  const match=url.pathname.match(/^\/v1\/turns\/(turn_[A-Za-z0-9-]+)(\/complete)?$/);
  if(match){
   const turn=readTurn(match[1]);if(!turn)return send(404,{error:'TURN_NOT_FOUND'});
   if(req.method==='GET'&&!match[2])return send(200,{turn:publicTurn(turn)});
   if(req.method==='POST'&&match[2]){
    if(body.actor!=='chatgpt-saas-sentinelx'||!body.response||typeof body.response.text!=='string')return send(400,{error:'COMPLETION_SCHEMA'});
    if(turn.status==='COMPLETED')return send(200,{duplicate:true,turn:publicTurn(turn)});
    turn.status='COMPLETED';turn.response=body.response;turn.completed_by=body.actor;turn.completed_at=new Date(f.clock).toISOString();saveTurn(turn);
    db.prepare('INSERT INTO events(document) VALUES(?)').run(JSON.stringify({type:'turn.completed',data:{turn_id:turn.turn_id,command_id:turn.command_id}}));
    return send(200,{duplicate:false,turn:publicTurn(turn)});
   }
  }
  return send(404,{error:'FIXTURE_ROUTE_MISSING'});
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 t.after(async()=>{server.closeAllConnections();await new Promise(resolve=>server.close(resolve));db.close();fs.rmSync(directory,{recursive:true,force:true})});
 f.ingress=async(route,method='GET',body)=>{
  const response=await fetch('http://127.0.0.1:'+server.address().port+route,{method,headers:{'x-lion-token':'inert-fixture-ingress-token','content-type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});
  const value=await response.json();if(!response.ok)throw Error(value.error);return value;
 };
 f.mc=async(route,method='GET',body)=>{
  calls.push(['mc',method,route]);
  assert(!route.endsWith('/pending'),'a selected request must not inspect or consume a global MC queue');
  const prefix='/api/v3/saas-broker/requests/'+c.request_id;
  if(route===prefix&&method==='GET')return clone(broker);
  if(route===prefix+'/claim'&&method==='POST'){
   assert(['WAITING_SUPERVISOR','WAITING_OPERATOR_OVERDUE'].includes(broker.status));f.claims++;
   broker.status='CLAIMED';broker.claim_generation++;broker.claim_expires_at=new Date(f.clock+300000).toISOString();
   return observeClaimClock({request_id:c.request_id,question_digest:c.projection_digest,claim_generation:broker.claim_generation,claim_expires_at:broker.claim_expires_at,response_token:'x'.repeat(64)},new Date(f.clock).toUTCString(),0);
  }
  if(route===prefix+'/respond'&&method==='POST'){
   assert.equal(broker.status,'CLAIMED');assert.equal(body.claim_generation,broker.claim_generation);assert.equal(body.response_token,'x'.repeat(64));
   assert.deepEqual(Object.keys(body).sort(),['answer','attestation_class','claim_generation','model_identity','response_token','transport']);
   assert.equal(body.transport,'CHATGPT_SENTINELX_MCP');f.responses++;
   Object.assign(broker,{status:'RESPONDED',response_text:body.answer,response_digest:sha(body.answer),receipt_digest:sha('fixture-receipt:'+body.answer)});
   return {receipt:{receipt_digest:broker.receipt_digest}};
  }
  throw Error('FIXTURE_MC_ROUTE_MISSING');
 };
 f.importCanonicalReceipt=()=>{
  // Controlled stand-in for upstream delivery_loop, tested natively against
  // real ThreadStore separately. This fixture never claims real canonical SQL.
  if(broker.status!=='RESPONDED'||delivery.length)return;
  const response={message_id:'response-current',role:'ASSISTANT',content:broker.response_text};messages.push(response);
  delivery.push({event_id:'delivered-current',state:'DELIVERED',provider:'SAAS',conversation_id:c.conversation_id,binding_epoch:1,lane_id:c.lane_id,request_message_id:c.request_message_id,correlation_id:c.correlation_id,response_message_id:response.message_id,response_message:response});
 };
 f.panel=async(route,method='GET',body)=>{
  calls.push(['panel',method,route]);
  const prefix='/api/conversations/'+c.conversation_id;
  if(route==='/api/conversations/saas/pending?limit=128')return {candidates:broker.status==='RESPONDED'?[]:[clone(c)]};
  if(route===prefix&&method==='GET')return clone(conversation);
  if(route===prefix+'/messages'&&method==='GET'){f.importCanonicalReceipt();return {conversation_id:c.conversation_id,messages:clone(messages)}}
  if(route===prefix+'/bridges'&&method==='POST'){
   assert.equal(body.context_snapshot_digest,conversation.current_binding.context_digest,'bridge snapshot must use the current binding digest, not frozen USER context');
   const bridge={...body,bridge_id:'bridge-current',provenance_json:JSON.stringify({supplied:body.provenance})};conversation.external_bridges.push(bridge);return clone(bridge);
  }
  if(route==='/api/conversations/saas/dispatch'&&method==='POST'){
   const message=messages.find(row=>row.message_id===body.request_message_id);assert(message);
   message.metadata.dispatch_evidence={...clone(body),authority_effect:'NONE'};return {status:'RECORDED'};
  }
  throw Error('FIXTURE_PANEL_ROUTE_MISSING');
 };
 f.browser={
  async createProjectConversationWithPrompt(prompt,admitted){assert(admitted());external.push({kind:'CREATE_NATIVE_THREAD',prompt});if(f.failAfterExternalSend)throw Error('SIMULATED_EXTERNAL_SEND_ACK_LOSS');return {conversation_url:'https://chatgpt.com/c/fixture-thread',external_thread_ref:'fixture-thread'}},
  async sendToConversation(url,prompt,admitted){assert(admitted());external.push({kind:'SEND_EXISTING_THREAD',url,prompt});if(f.failAfterExternalSend)throw Error('SIMULATED_EXTERNAL_SEND_ACK_LOSS')},
 };
 f.restart=()=>{const consumer=new Consumer({store,panel:f.panel,mc:f.mc,ingress:f.ingress,browser:f.browser,projectUrl:PROJECT,now:()=>f.clock});consumer.exactMediatorReady=()=>f.mediatorReady;f.consumer=consumer;return consumer};
 f.restart();
 f.advanceRequest=()=>{
  Object.assign(c,{request_id:'saas-next',request_message_id:'message-next',causation_id:'cause-next',correlation_id:'correlation-next'});
  const nextQuestion=questionFor(c);c.projection_digest=sha(nextQuestion);
  for(const key of Object.keys(broker))delete broker[key];
  Object.assign(broker,{request_id:c.request_id,request_code:'NEXT',status:'WAITING_SUPERVISOR',scope_type:'CONTROL_PLANE',scope_id:'GLOBAL_SUPERVISOR_CHANNEL',mission_id:null,thread_id:null,transport:'CHATGPT_SENTINELX_MCP',authority_effect:'NONE',question:nextQuestion,question_digest:c.projection_digest,claim_generation:0});
  messages.push({message_id:c.request_message_id,conversation_id:c.conversation_id,binding_epoch:1,lane_id:c.lane_id,role:'USER',content:'fixture next question',metadata:{}});
 };
 f.dto=()=>({schema:PROTOCOL,...pins(c),expires_at:new Date(f.clock+90000).toISOString()});
 f.complete=async(text='Fixture cognitive answer.')=>{const turn=f.turns()[0];assert(turn);return f.ingress('/v1/turns/'+turn.turn_id+'/complete','POST',{actor:'chatgpt-saas-sentinelx',response:{text}})};
 return f;
}

test('actual pinned Consumer creates exact turn, external thread, bridge and receipt through real helper',async t=>{
 const f=await setup(t);
 assert.equal(await Upstream.prototype._turnFor.call(f.consumer,f.c.request_id),null);
 const sent=await f.consumer.dispatchExactOnce(f.dto());
 assert.equal(sent.state,'BOUND_SENT');assert.equal(sent.external_send_count,1);assert.equal(f.createCount,1);assert.equal(f.external.length,1);assert.equal(f.claims,0);
 assert.equal(f.conversation.external_bridges.length,1);assert(f.messages[0].metadata.dispatch_evidence);
 const publicRead=await f.ingress('/v1/turns/'+f.turns()[0].turn_id);assert(!Object.hasOwn(publicRead.turn,'metadata'));
 assert(f.external[0].prompt.includes('/usr/local/bin/lion-sentinelx-turn get '+publicRead.turn.turn_id));
 assert.equal((await f.consumer.reconcileExactResponsesOnly()).pending,1);assert.equal(f.claims,0);
 await f.complete();
 const completed=await f.consumer.reconcileExactResponsesOnly();assert.equal(completed.responded,1,JSON.stringify(f.consumer.lastExactResponseRelay));assert.equal(f.claims,1);assert.equal(f.responses,1);
 assert.equal(f.consumer.dispatchMap[f.c.request_id].state,'RECONCILED');
 assert.equal(JSON.parse(f.store.setting(LEDGER_KEY))[f.c.request_id].result.state,'RECONCILED');
 assert.equal((await f.consumer.reconcileExactResponsesOnly()).checked,0);
 assert.equal((await f.consumer.reconcileExactReceiptsOnly()).verified,0);
 assert.equal(f.delivery.length,0,'local send gate closure does not manufacture canonical DELIVERED');
 await f.panel('/api/conversations/'+f.c.conversation_id+'/messages');
 assert.equal(f.delivery.length,1);assert.equal(f.delivery[0].response_message.content,'Fixture cognitive answer.');assert.equal(f.consumer.enabled,false);
 await f.consumer.dispatchExactOnce(f.dto());await f.consumer.reconcileExactResponsesOnly();assert.equal(f.external.length,1);assert.equal(f.responses,1);
});

test('restart after acknowledged native send reconciles exact completed turn without browser replay',async t=>{
 const f=await setup(t);await f.consumer.dispatchExactOnce(f.dto());f.restart();await f.complete('After restart.');
 assert.equal((await f.consumer.reconcileExactResponsesOnly()).responded,1,JSON.stringify(f.consumer.lastExactResponseRelay));assert.equal(f.external.length,1);assert.equal(f.createCount,1);assert.equal(f.responses,1);
 assert.equal((await f.consumer.reconcileExactReceiptsOnly()).verified,0);assert.equal((await f.consumer.reconcileExactResponsesOnly()).checked,0);
});

test('late SaaS result obtains a fresh short claim only after completion',async t=>{
 const f=await setup(t);await f.consumer.dispatchExactOnce(f.dto());f.clock+=3600000;f.broker.status='WAITING_OPERATOR_OVERDUE';
 await f.complete('A bounded late result.');assert.equal(f.claims,0);
 assert.equal((await f.consumer.reconcileExactResponsesOnly()).responded,1,JSON.stringify(f.consumer.lastExactResponseRelay));assert.equal(f.claims,1);assert.equal(f.responses,1);assert.equal(f.external.length,1);
});

test('verified response pump releases next exact request without any UI status read',async t=>{
 const f=await setup(t),firstRequest=f.c.request_id;
 await f.consumer.dispatchExactOnce(f.dto());await f.complete('First exact result.');
 assert.equal((await f.consumer.reconcileExactResponsesOnly()).responded,1);assert.equal(f.consumer.dispatchMap[firstRequest].state,'RECONCILED');
 const before=f.calls.length;assert.equal((await f.consumer.reconcileExactResponsesOnly()).checked,0);assert.equal(f.calls.length,before);
 f.advanceRequest();
 const next=await f.consumer.dispatchExactOnce(f.dto());
 assert.equal(next.request_id,'saas-next');assert.equal(next.external_send_count,1);assert.equal(f.createCount,2);assert.equal(f.external.length,2);
 assert.equal(f.external[1].kind,'SEND_EXISTING_THREAD');assert.equal(f.responses,1);assert.equal(f.consumer.enabled,false);
});

test('lost ingress create acknowledgement is recovered by actual lookup, never another turn',async t=>{
 const f=await setup(t);f.failAfterTurnCreate=true;
 await assert.rejects(()=>f.consumer.dispatchExactOnce(f.dto()),error=>error instanceof ExactPreDispatchError&&error.toJSON().attempt_admitted===false);
 assert.equal(f.createCount,1);assert.equal(f.external.length,0);assert.equal(f.store.setting(LEDGER_KEY),undefined);
 f.failAfterTurnCreate=false;f.restart();
 assert.equal((await f.consumer.dispatchExactOnce(f.dto())).external_send_count,1);assert.equal(f.createCount,1);assert.equal(f.external.length,1);
});

test('uncertain browser send remains readback-only and cannot manufacture bridge or response',async t=>{
 const f=await setup(t);f.failAfterExternalSend=true;
 const result=await f.consumer.dispatchExactOnce(f.dto());assert.equal(result.state,'SEND_UNKNOWN');assert.equal(result.external_send_count,'UNKNOWN');
 f.restart();await f.consumer.dispatchExactOnce(f.dto());await f.complete();
 assert.equal((await f.consumer.reconcileExactResponsesOnly()).errors,1);assert.equal(f.responses,0);assert.equal(f.claims,0);assert.equal(f.external.length,1);assert.equal(f.conversation.external_bridges.length,0);
});

test('canonical evidence mismatch blocks late claim even with local SENT state',async t=>{
 const f=await setup(t);await f.consumer.dispatchExactOnce(f.dto());await f.complete();
 f.messages[0].metadata.dispatch_evidence.turn_id='turn_another';
 assert.equal((await f.consumer.reconcileExactResponsesOnly()).errors,1);assert.equal(f.claims,0);assert.equal(f.responses,0);
});

test('mediator gap is typed before turn creation or browser-send budget admission',async t=>{
 const f=await setup(t);f.mediatorReady=false;
 await assert.rejects(()=>f.consumer.dispatchExactOnce(f.dto()),error=>{
  const proof=error.toJSON();assert.equal(proof.stage,'EXACT_TURN_PREPARATION');assert.equal(proof.error,'EXACT_RELAY_MEDIATOR_NOT_READY');assert.equal(proof.attempt_admitted,false);assert.equal(proof.external_send_count,0);return true;
 });
 assert.equal(f.createCount,0);assert.equal(f.external.length,0);assert.equal(f.store.setting(LEDGER_KEY),undefined);
 f.mediatorReady=true;await f.consumer.dispatchExactOnce(f.dto());assert.equal(f.external.length,1);
});

test('owner credential unavailability preserves the closed waiting reason before every mutation',async t=>{
 const f=await setup(t);f.consumer.exactMediatorReady=()=>{throw Error('EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE')};
 await assert.rejects(()=>f.consumer.dispatchExactOnce(f.dto()),error=>{
  assert(error instanceof ExactPreDispatchError);const proof=error.toJSON();
  assert.equal(proof.error,'EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE');assert.equal(proof.state,'WAITING_TURN_READY');assert.equal(proof.attempt_admitted,false);return true;
 });
 assert.equal(f.createCount,0);assert.equal(f.external.length,0);assert.equal(f.store.setting(LEDGER_KEY),undefined);assert.equal(f.store.setting(RELAY_KEY),undefined);
});

test('completed turn for an unadmitted request cannot be claimed by the completion pump',async t=>{
 const f=await setup(t);await f.consumer._turnFor(f.c.request_id);
 f.consumer.dispatchMap[f.c.request_id]={state:'SEND_COMMITTED'};
 assert.equal((await f.consumer.reconcileExactResponsesOnly()).checked,0);assert.equal(f.claims,0);assert.equal(f.responses,0);
});

test('changed canonical question is blocked before ingress creation, with exact typed proof',async t=>{
 const f=await setup(t);f.broker.question+='\nAltered without a new digest.';
 await assert.rejects(()=>f.consumer.dispatchExactOnce(f.dto()),error=>{
  assert(error instanceof ExactPreDispatchError);const proof=error.toJSON();
  assert.equal(proof.state,'PRE_DISPATCH_BLOCKED');assert.equal(proof.error,'EXACT_RELAY_QUESTION_DIGEST_MISMATCH');
  assert.equal(proof.request_id,f.c.request_id);assert.equal(proof.external_send_count,0);assert.equal(proof.attempt_admitted,false);return true;
 });
 assert.equal(f.createCount,0);assert.equal(f.external.length,0);assert.equal(f.store.setting(LEDGER_KEY),undefined);
});

test('missing binding-context digest blocks before producer or browser admission without altering USER pins',async t=>{
 const f=await setup(t),frozen=f.c.context_digest;delete f.c.binding_context_digest;
 assert(!Object.hasOwn(f.dto(),'binding_context_digest'));
 await assert.rejects(()=>f.consumer.dispatchExactOnce(f.dto()),error=>{
  assert(error instanceof ExactPreDispatchError);const proof=error.toJSON();
  assert.equal(proof.error,'EXACT_BINDING_CONTEXT_DIGEST_REQUIRED');assert.equal(proof.state,'PRE_DISPATCH_BLOCKED');
  assert.equal(proof.context_digest,frozen);assert.equal(proof.external_send_count,0);assert.equal(proof.attempt_admitted,false);return true;
 });
 assert.equal(f.createCount,0);assert.equal(f.external.length,0);assert.equal(f.store.setting(LEDGER_KEY),undefined);assert.equal(f.store.setting(RELAY_KEY),undefined);
});

test('malformed or nonadvancing lookup responses cannot produce a turn or browser attempt',async t=>{
 const f=await setup(t);
 for(const response of [{events:{}},{events:[{seq:0,type:'turn.pending',data:{}}]},{events:[{seq:1,type:'other',data:{}},{seq:1,type:'other',data:{}}]}]){
  f.consumer.ingress=async()=>response;
  await assert.rejects(()=>f.consumer._turnFor(f.c.request_id),/EXACT_TURN_LOOKUP_(INVALID_RESPONSE|NONADVANCING_SEQUENCE)/);
 }
 assert.equal(f.createCount,0);assert.equal(f.external.length,0);assert.equal(f.store.setting(LEDGER_KEY),undefined);
});

test('lookup rejects duplicate command mappings, identity changes and exhausted event budgets',async t=>{
 const f=await setup(t),valid=f.consumer.ingress;
 f.consumer.ingress=async()=>({events:[{seq:1,type:'turn.pending',data:{command_id:'MC-'+f.c.request_id,turn_id:'turn_a'}},{seq:2,type:'turn.pending',data:{command_id:'MC-'+f.c.request_id,turn_id:'turn_b'}}]});
 await assert.rejects(()=>f.consumer._turnFor(f.c.request_id),/LOOKUP_DUPLICATE/);
 f.consumer.ingress=async route=>({events:[{seq:Number(route.split('=').at(-1))+1,type:'unrelated',data:{}}]});
 await assert.rejects(()=>f.consumer._turnFor(f.c.request_id),/BUDGET_EXHAUSTED/);
 assert.equal(f.external.length,0);f.consumer.ingress=valid;
 await f.consumer.dispatchExactOnce(f.dto());f.consumer.turnMap[f.c.request_id].request_hash='f'.repeat(64);
 await assert.rejects(()=>f.consumer._turnFor(f.c.request_id),/LOOKUP_IDENTITY_MISMATCH/);
 assert(MAX_PAGES<100);assert.equal(f.external.length,1);
});

test('deployed restart history with overlapping event seq admits exactly one new request',async t=>{
 const f=await setup(t),original=f.consumer.ingress;
 const seq=[1,2,3,4,2,3,3,3,4,5];
 const history=seq.map((seq,index)=>({seq,type:'turn.completed',data:{command_id:'MC-unrelated-'+index,turn_id:'turn_unrelated'+index}}));
 f.consumer.ingress=async(route,...args)=>route.startsWith('/v1/events?')?
  {after:Number(route.split('=').at(-1)),events:history.filter(e=>e.seq>Number(route.split('=').at(-1)))}:original(route,...args);
 assert.equal(await f.consumer._turnFor(f.c.request_id),null);
 assert.equal(f.consumer.lastExactTurnLookup.nonincreasing_events,3);
 assert.equal(f.consumer.lastExactTurnLookup.last_sequence,5);
 assert.equal((await f.consumer.dispatchExactOnce(f.dto())).state,'BOUND_SENT');
 assert.equal(f.createCount,1);assert.equal(f.external.length,1);
 await f.consumer.dispatchExactOnce(f.dto());assert.equal(f.createCount,1);assert.equal(f.external.length,1);
});

test('overlapping unrelated seq after a lost create ACK recovers the exact existing turn',async t=>{
 const f=await setup(t);f.failAfterTurnCreate=true;
 await assert.rejects(()=>f.consumer.dispatchExactOnce(f.dto()),ExactPreDispatchError);
 assert.equal(f.createCount,1);assert.equal(f.external.length,0);
 f.failAfterTurnCreate=false;f.restart();const original=f.consumer.ingress;
 f.consumer.ingress=async(route,...args)=>{
  if(!route.startsWith('/v1/events?'))return original(route,...args);
  const after=Number(route.split('=').at(-1)),existing=await original(route,...args);
  const history=[{seq:4,type:'turn.completed',data:{}},{seq:2,type:'turn.accepted',data:{}},...existing.events];
  return {after,events:history.filter(e=>e.seq>after)};
 };
 assert.equal((await f.consumer.dispatchExactOnce(f.dto())).state,'BOUND_SENT');
 assert.equal(f.createCount,1);assert.equal(f.external.length,1);
});

test('duplicate exact turns remain blocked even when their event sequences are identical',async t=>{
 const f=await setup(t);
 f.consumer.ingress=async()=>({after:0,events:['turn_a','turn_b'].map(turn_id=>({seq:2,type:'turn.pending',data:{command_id:'MC-'+f.c.request_id,turn_id}}))});
 await assert.rejects(()=>f.consumer._turnFor(f.c.request_id),/LOOKUP_DUPLICATE/);
 assert.equal(f.consumer.lastExactTurnLookup.error,'EXACT_TURN_LOOKUP_DUPLICATE_NO_ATTEMPT_ADMITTED');
 assert.equal(f.createCount,0);assert.equal(f.external.length,0);
});
