'use strict';
// Existing admitted turns and remote owners are inert fixtures. These tests
// never create/complete a real turn, invoke a model, or send a browser message.
const test=require('node:test'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const {installScopedDispatch,RESULT,READ_PROTOCOL,READ_RESULT,READ_REVISION,FIELDS,LEDGER_KEY}=require('./scoped-dispatch.cjs');
const {KEY:RELAY_KEY,payloadFor,requestHash}=require('./exact-relay.cjs');
const {observeClaimClock}=require('./claim-clock.cjs');
const {createHttp}=require('./scoped-http-r16_5.cjs');
const {REVISION}=require('./exact-turn-lookup.cjs');
const T=Date.parse('2026-10-21T14:00:00.000Z');
const hash=value=>createHash('sha256').update(typeof value==='string'?value:JSON.stringify(value)).digest('hex');
const clone=value=>JSON.parse(JSON.stringify(value));

function fixture({turnStatus='COMPLETED',brokerStatus='WAITING_SUPERVISOR',earlier=0}={}){
 const settings=new Map(),calls=[],rows={},brokers={},turns={},conversations={},transcripts={},relay={},ledger={};
 const state={loseRespondAck:false,respondUnknown:false,failLedgerWrite:false,failRelayWrite:false,terminalProof:false};
 const add=(id,status)=>{
  const c={request_id:'saas-'+id,conversation_id:'conv-'+id,request_message_id:'message-'+id,binding_epoch:1,lane_id:'lane-'+id,
   causation_id:'cause-'+id,correlation_id:'corr-'+id,context_digest:'a'.repeat(64),shared_context_digest:'b'.repeat(64),synchronization_checkpoint_digest:null};
  const question='Question for '+id+'\n'+JSON.stringify(c);c.projection_digest=hash(question);
  const exact=Object.fromEntries(FIELDS.map(key=>[key,c[key]]));
  const broker={request_id:c.request_id,status:'WAITING_SUPERVISOR',question,question_digest:c.projection_digest,
   scope_type:'CONTROL_PLANE',scope_id:'GLOBAL_SUPERVISOR_CHANNEL',mission_id:null,thread_id:null,
   authority_effect:'NONE',transport:'CHATGPT_SENTINELX_MCP',claim_generation:0};
  const payload=payloadFor(c,broker),turn={...payload,turn_id:'turn_'+id,request_hash:requestHash(payload),status};
  if(status==='COMPLETED'){turn.response={text:'Existing completed answer for '+id};turn.completed_by='chatgpt-saas-sentinelx'}
  const d={state:'SEND_COMMITTED',exact:{...c},bridge_id:'bridge-'+id,external_thread_ref:'native-'+id,
   turn_id:turn.turn_id,turn_request_hash:turn.request_hash,shared_context_digest:c.shared_context_digest,
   projection_digest:c.projection_digest,actual_payload_bytes_digest:'c'.repeat(64),dispatch_evidence_recorded_at:T-9000};
  const result={schema:RESULT,...exact,dispatch_digest:hash(exact),state:'SEND_COMMITTED',external_send_count:1,
   send_budget:1,consumer_enabled:false,automatic_queue_dispatch:false,authority_effect:'NONE',
   reply_effect:'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT',idempotent:false};
  rows[c.request_id]=d;brokers[c.request_id]=broker;turns[turn.turn_id]=turn;
  ledger[c.request_id]={state:'FINISHED',exact,dispatch_digest:hash(exact),admitted_at:T-10000,result};
  relay[c.request_id]={schema:'lion.exact-turn-relay/v1',candidate:c,state:'TURN_READY',turn_id:turn.turn_id,
   turn_request_hash:turn.request_hash,turn_input:turn.input,turn_cursor:turn.cursor};
  conversations[c.conversation_id]={conversation_id:c.conversation_id,state:'ACTIVE',authority_effect:'NONE',
   current_binding:{binding_epoch:1},external_bridges:[{bridge_id:d.bridge_id,external_system:'CHATGPT_SAAS',external_thread_ref:d.external_thread_ref}],
   lanes:[{conversation_id:c.conversation_id,binding_epoch:1,lane_id:c.lane_id,provider:'SAAS',state:'ACTIVE'}]};
  const evidence={request_id:c.request_id,binding_epoch:1,lane_id:c.lane_id,shared_context_digest:d.shared_context_digest,
   projection_digest:d.projection_digest,actual_payload_bytes_digest:d.actual_payload_bytes_digest,turn_request_hash:d.turn_request_hash,
   turn_id:d.turn_id,bridge_id:d.bridge_id,external_thread_ref:d.external_thread_ref,dispatch_state:'SEND_COMMITTED',authority_effect:'NONE'};
  transcripts[c.conversation_id]={conversation_id:c.conversation_id,messages:[{message_id:c.request_message_id,
   conversation_id:c.conversation_id,role:'USER',binding_epoch:1,lane_id:c.lane_id,metadata:{dispatch_evidence:evidence}}]};
  return {c,exact,broker,turn,d};
 };
 for(let i=0;i<earlier;i++)add('pending-'+i,'PENDING');
 const target=add('target',turnStatus);target.broker.status=brokerStatus;
 settings.set(LEDGER_KEY,JSON.stringify(ledger));settings.set(RELAY_KEY,JSON.stringify(relay));
 class Consumer{
  constructor(){
   this.enabled=false;this.running=false;this.inFlight=new Set();this.dispatchMap=clone(rows);this.turnMap={};this.now=()=>T;
   this.store={setting:key=>settings.get(key),setSetting:(key,value)=>{if(state.failLedgerWrite&&key===LEDGER_KEY)throw Error('FIXTURE_LEDGER_WRITE_FAILED');if(state.failRelayWrite&&key===RELAY_KEY)throw Error('FIXTURE_RELAY_WRITE_FAILED');settings.set(key,value)},
    tx:fn=>{const before=new Map(settings);try{return fn()}catch(error){settings.clear();for(const [key,value]of before)settings.set(key,value);throw error}}};
   this._persist=()=>this.store.setSetting('canonical_dispatch_map',JSON.stringify(this.dispatchMap));
   this._validate=(candidate,turn,broker)=>{assert.equal(broker.request_id,candidate.request_id);assert.equal(turn.command_id,'MC-'+candidate.request_id)};
   this._dispatch=async()=>{throw Error('NO_BROWSER_SEND_PERMITTED')};
   this._turnFor=async()=>{throw Error('NO_TURN_LOOKUP_OR_CREATION_PERMITTED')};
   this.ingress=async(path,method='GET')=>{calls.push({kind:'INGRESS',path,method});assert.equal(method,'GET','readback must never complete/create a turn');assert(/^\/v1\/turns\/turn_[A-Za-z0-9-]+$/.test(path));return {turn:clone(turns[path.split('/').at(-1)])}};
   this.mc=async(path,method='GET',body)=>{
    calls.push({kind:'MC',path,method});
    const match=path.match(/^\/api\/v3\/saas-broker\/requests\/(saas-[A-Za-z0-9-]+)(\/(claim|respond))?$/);
    assert(match,'only an exact owner request may be read');const broker=brokers[match[1]];assert(broker);
    if(method==='GET'){assert(!match[2]);return clone(broker)}
    assert.equal(method,'POST');assert(match[3]==='claim'||match[3]==='respond','no cancellation or new send');
    if(match[3]==='claim'){
     assert.deepEqual(body,{});assert.notEqual(broker.status,'CLAIMED');broker.status='CLAIMED';broker.claim_generation++;
     return observeClaimClock({request_id:broker.request_id,question_digest:broker.question_digest,response_token:'fixture-private-token'.repeat(3),
      claim_generation:broker.claim_generation,claim_expires_at:new Date(T+300000).toISOString()},new Date(T).toUTCString(),0);
    }
    assert.equal(body.claim_generation,broker.claim_generation);
    if(!state.respondUnknown)Object.assign(broker,{status:'RESPONDED',response_text:body.answer,response_digest:hash(body.answer),receipt_digest:hash('receipt:'+body.answer)});
    if(state.loseRespondAck||state.respondUnknown)throw Error('FIXTURE_RESPOND_ACK_LOST');
    return {request_id:broker.request_id,status:'RESPONDED'};
   };
   this.panel=async path=>{
    calls.push({kind:'GATEWAY',path,method:'GET'});
    const match=path.match(/^\/api\/conversations\/(conv-[A-Za-z0-9-]+)(\/messages|\/events\?consumer_id=studio-exact-close-wait&after=0&limit=500)?$/);assert(match);
    if(match[2]==='/messages')return clone(transcripts[match[1]]);
    if(match[2]?.startsWith('/events'))return {conversation_id:target.c.conversation_id,authority_effect:'NONE',events:state.terminalProof?[{
     event_id:'terminal-target',conversation_id:target.c.conversation_id,binding_epoch:1,lane_id:target.c.lane_id,
     message_id:target.c.request_message_id,context_digest:target.c.context_digest,state:'FAILED',response_message_id:null,response_message:null}]:[]};
    const conversation=clone(conversations[match[1]]);if(state.terminalProof)conversation.lanes[0].state='FAILED';return conversation;
   };
  }
 }
 installScopedDispatch(Consumer);const consumer=new Consumer();consumer._persist();
 const dto={schema:READ_PROTOCOL,...target.exact,dispatch_digest:hash(target.exact),expires_at:new Date(T+60000).toISOString()};
 return {consumer,dto,target,state,calls,settings,brokers,turns,transcripts,conversations,
  ledger:()=>JSON.parse(settings.get(LEDGER_KEY)),setEntry:mutate=>{const value=JSON.parse(settings.get(LEDGER_KEY));mutate(value[target.c.request_id]);settings.set(LEDGER_KEY,JSON.stringify(value))}};
}
const writes=f=>f.calls.filter(call=>call.method==='POST');
const claims=f=>writes(f).filter(call=>call.path.endsWith('/claim'));
const responses=f=>writes(f).filter(call=>call.path.endsWith('/respond'));

function sessionFixture(f,{busy=false,foreign=false,race=false,unavailable=false}={}){
 let reads=0,inspections=0;
 f.consumer.browser={
  bindingReport:()=>({id:foreign||race&&reads++>0?'native-other':f.target.d.external_thread_ref,error:null}),
  inspect:async()=>{inspections++;if(unavailable)throw Error('PRIVATE_UI_ERROR_MUST_NOT_ESCAPE');
   return {state:'COMPOSER_OBSERVED_MCP_UNVERIFIED',busy,composer:true,empty:true,
    readiness:{observed_at:T-10000000},input:'PRIVATE_INPUT_MUST_NOT_ESCAPE'}},
  sendToConversation:()=>assert.fail('no send'),navigateExact:()=>assert.fail('no navigation'),
 };
 return ()=>inspections;
}

test('R114 pending ingress plus idle exact native UI remains unresolved with dated separate observations',async()=>{
 const f=fixture({turnStatus:'PENDING'}),inspections=sessionFixture(f),before=[...f.settings];
 const out=await f.consumer.readExactWaiting(f.dto);
 assert.equal(out.state,'WAITING_TURN_COMPLETION');assert.equal(out.turn_status,'PENDING');
 assert.equal(out.turn_observed_at,T);assert.equal(out.closed,false);assert.equal(out.response_observed,false);
 assert.equal(out.session_observation.generation_observed,'IDLE');assert.equal(out.session_observation.observed_at,T);
 assert.equal(out.session_observation.native_thread_matches,true);
 assert.equal(out.session_observation.qualification,'UI_HEURISTIC_NOT_MODEL_LIVENESS_OR_COMPLETION');
 assert.equal(inspections(),1);assert.equal(writes(f).length,0);assert.deepEqual([...f.settings],before);
 assert.equal(out.external_send_count,0);assert.equal(f.consumer.dispatchMap[f.dto.request_id].state,'SEND_COMMITTED');
 assert(!JSON.stringify(out).includes('PRIVATE_'));assert(!JSON.stringify(out).includes('readiness'));
});

test('R114 generating UI is diagnostic only and cannot complete or extend an existing request',async()=>{
 const f=fixture({turnStatus:'PENDING'});sessionFixture(f,{busy:true});
 const out=await f.consumer.readExactWaiting(f.dto);
 assert.equal(out.session_observation.generation_observed,'GENERATING');assert.equal(out.state,'WAITING_TURN_COMPLETION');
 assert.equal(out.closed,false);assert.equal(out.response_observed,false);assert.equal(writes(f).length,0);
 assert.equal(f.ledger()[f.dto.request_id].admitted_at,T-10000);
});

test('R114 failed cancelled absent and future ingress states never masquerade as live completion waits',async()=>{
 for(const turnStatus of ['FAILED','CANCELLED','RUNNING_FUTURE',null,'private input\nsecret']){
  const f=fixture({turnStatus});sessionFixture(f);
  const out=await f.consumer.readExactWaiting(f.dto);
  assert.equal(out.state,'READBACK_UNKNOWN');assert.equal(out.closed,false);assert.equal(out.response_observed,false);
  assert.equal(out.turn_status,/^[A-Z][A-Z_0-9]{0,47}$/.test(turnStatus||'')?turnStatus:'UNKNOWN');
  assert.equal(out.reason,'EXACT_RELAY_INGRESS_STATE_REQUIRES_READBACK');assert.equal(writes(f).length,0);
  assert.equal(f.consumer.dispatchMap[f.dto.request_id].state,'SEND_COMMITTED');
 }
});

test('R114 foreign native thread is never inspected or adopted as the exact response session',async()=>{
 const f=fixture({turnStatus:'PENDING'}),inspections=sessionFixture(f,{foreign:true});
 const out=await f.consumer.readExactWaiting(f.dto);
 assert.equal(inspections(),0);assert.equal(out.session_observation.generation_observed,'UNKNOWN');
 assert.equal(out.session_observation.native_thread_matches,false);assert.equal(writes(f).length,0);
});

test('R114 navigation during inspection discards UI state while preserving exact ingress observation',async()=>{
 const f=fixture({turnStatus:'PENDING'});sessionFixture(f,{race:true});
 const out=await f.consumer.readExactWaiting(f.dto);
 assert.equal(out.turn_status,'PENDING');assert.equal(out.session_observation.generation_observed,'UNKNOWN');
 assert.equal(out.session_observation.native_thread_matches,false);assert.equal(writes(f).length,0);
});

test('R114 unavailable UI cannot destroy readback or expose private exceptions',async()=>{
 const f=fixture({turnStatus:'PENDING'});sessionFixture(f,{unavailable:true});
 const out=await f.consumer.readExactWaiting(f.dto);
 assert.equal(out.state,'WAITING_TURN_COMPLETION');assert.equal(out.turn_status,'PENDING');
 assert.equal(out.session_observation.generation_observed,'UNKNOWN');assert(!JSON.stringify(out).includes('PRIVATE_'));
 assert.equal(writes(f).length,0);
});

test('R114 completed answer and canonical receipt take precedence over UI observations',async()=>{
 for(const brokerStatus of ['WAITING_SUPERVISOR','RESPONDED']){
  const f=fixture({brokerStatus}),inspections=sessionFixture(f,{foreign:true,unavailable:true});
  if(brokerStatus==='RESPONDED')Object.assign(f.target.broker,{response_text:f.target.turn.response.text,
   response_digest:hash(f.target.turn.response.text),receipt_digest:hash('receipt')});
  const out=await f.consumer.readExactWaiting(f.dto);
  assert.equal(out.state,'RESPONDED');assert.equal(out.closed,true);assert.equal(out.response_observed,true);
  assert.equal(inspections(),0);assert(!Object.hasOwn(out,'session_observation'));
  assert.equal(f.consumer.dispatchMap[f.dto.request_id].state,'RECONCILED');
 }
});

test('R114 stalled UI observation has a bounded deadline and cannot keep readback locked',async()=>{
 const f=fixture({turnStatus:'PENDING'});sessionFixture(f);
 f.consumer.browser.inspect=()=>new Promise(()=>{});
 const started=performance.now(),out=await f.consumer.readExactWaiting(f.dto);
 assert(performance.now()-started<2500);assert.equal(out.state,'WAITING_TURN_COMPLETION');
 assert.equal(out.session_observation.generation_observed,'UNKNOWN');assert.equal(f.consumer.running,false);
 assert.equal(f.consumer.enabled,false);assert.equal(writes(f).length,0);
});

test('R114 changed exact pins refuse before ingress or native session access',async()=>{
 const f=fixture({turnStatus:'PENDING'}),inspections=sessionFixture(f);f.dto.conversation_id='conv-foreign';
 await assert.rejects(()=>f.consumer.readExactWaiting(f.dto),/DISPATCH_DIGEST_MISMATCH/);
 assert.equal(f.calls.length,0);assert.equal(inspections(),0);assert.equal(writes(f).length,0);
});

function fullLedger({closed=true}={}){
 const f=fixture({earlier:511}),ledger=f.ledger(),relay=JSON.parse(f.settings.get(RELAY_KEY));
 if(closed)for(const [id,entry]of Object.entries(ledger)){
  if(id===f.dto.request_id)continue; // The one live wait is never archived.
  const text='Retained answer '+id,response_digest=hash(text),receipt_digest=hash('receipt '+id);
  Object.assign(f.brokers[id],{status:'RESPONDED',response_text:text,response_digest,receipt_digest});
  Object.assign(f.consumer.dispatchMap[id],{state:'RECONCILED',response_digest,receipt_digest});
  Object.assign(entry.result,{state:'RECONCILED',response_digest,receipt_digest});
  const record=relay[id],payload=payloadFor(record.candidate,f.brokers[id]);
  Object.assign(record,{state:'RECONCILED',payload,payload_request_hash:requestHash(payload),response_digest,receipt_digest});
  Object.assign(f.turns[record.turn_id],{status:'COMPLETED',response:{text},completed_by:'chatgpt-saas-sentinelx'});
 }
 f.settings.set(LEDGER_KEY,JSON.stringify(ledger));f.settings.set(RELAY_KEY,JSON.stringify(relay));f.consumer._persist();return f;
}

test('full hot ledger archives only exact reconciled receipts, preserving live waits and all history',()=>{
 const {ARCHIVE_PREFIX}=require('./scoped-dispatch.cjs');
 const f=fullLedger(),before=f.ledger(),map=clone(f.consumer.dispatchMap);
 const report=f.consumer.archiveClosedExactLedger();
 assert.equal(report.archived,128);assert.equal(report.active,384);assert.equal(report.external_send_count,0);
 assert.equal(report.relay_archived,128);assert.equal(report.relay_active,384);
 assert.deepEqual(f.consumer.dispatchMap,map);assert.deepEqual(f.ledger()[f.dto.request_id],before[f.dto.request_id]);
 const archived=[...f.settings.keys()].filter(key=>key.startsWith(ARCHIVE_PREFIX));assert.equal(archived.length,128);
 for(const key of archived){const value=JSON.parse(f.settings.get(key));assert.deepEqual(value.entry,before[value.request_id]);
  assert.equal(value.entry_digest,hash(value.entry));assert.deepEqual(value.dispatch_row,map[value.request_id])}
 assert.equal(Object.keys(f.ledger()).length+archived.length,512);assert.equal(f.calls.length,0);
});

test('relay-only saturation reuses immutable R1 dispatch history without rewriting its hot journal',()=>{
 const {ARCHIVE_PREFIX}=require('./scoped-dispatch.cjs'),{ARCHIVE_PREFIX:RELAY_ARCHIVE}=require('./exact-relay.cjs');
 const f=fullLedger(),originalRelay=f.settings.get(RELAY_KEY);f.consumer.archiveClosedExactLedger();
 for(const key of [...f.settings.keys()])if(key.startsWith(RELAY_ARCHIVE))f.settings.delete(key);
 f.settings.set(RELAY_KEY,originalRelay);
 const oldHot=f.settings.get(LEDGER_KEY),oldCold=[...f.settings].filter(([key])=>key.startsWith(ARCHIVE_PREFIX)),
  oldMap=f.settings.get('canonical_dispatch_map'),report=f.consumer.archiveClosedExactLedger();
 assert.equal(report.archived,0);assert.equal(report.relay_archived,128);assert.equal(report.requests_archived,128);
 assert.equal(report.active,384);assert.equal(report.relay_active,384);
 assert.equal(f.settings.get(LEDGER_KEY),oldHot);assert.equal(f.settings.get('canonical_dispatch_map'),oldMap);
 assert.deepEqual([...f.settings].filter(([key])=>key.startsWith(ARCHIVE_PREFIX)),oldCold);
 const all=JSON.parse(f.settings.get(RELAY_KEY));
 for(const [key,raw]of f.settings)if(key.startsWith(RELAY_ARCHIVE)){
  const archive=JSON.parse(raw);assert(!all[archive.request_id]);all[archive.request_id]=archive.record;
 }
 assert.deepEqual(all,JSON.parse(originalRelay));assert.equal(f.calls.length,0);
 assert.equal(f.consumer.exactLedgerCapacity().maintenance_required,false);
});

test('failure while writing the second hot journal rolls back both histories and both indices',()=>{
 const f=fullLedger(),before=[...f.settings];f.state.failRelayWrite=true;
 assert.throws(()=>f.consumer.archiveClosedExactLedger(),/FIXTURE_RELAY_WRITE_FAILED/);
 assert.deepEqual([...f.settings],before);assert.equal(f.calls.length,0);
});

test('archived relay only reads its exact completed receipt and cannot create a new turn or claim',async()=>{
 const {ARCHIVE_PREFIX:RELAY_ARCHIVE,ensureExactTurn,reconcileExactRequest}=require('./exact-relay.cjs');
 const f=fullLedger();f.consumer.archiveClosedExactLedger();
 const cold=JSON.parse(f.settings.get([...f.settings.keys()].find(key=>key.startsWith(RELAY_ARCHIVE)))),
  record=cold.record,before=[...f.settings],broker=f.brokers[cold.request_id];
 await assert.rejects(()=>ensureExactTurn(f.consumer,record.candidate,broker),/ARCHIVED_REQUEST_NO_NEW_TURN/);
 assert.equal(f.calls.length,0);
 const result=await reconcileExactRequest(f.consumer,record.candidate);
 assert.equal(result.status,'RESPONDED');assert.equal(result.history_source,'IMMUTABLE_CLOSED_ARCHIVE');
 assert.deepEqual([...f.settings],before);assert.equal(writes(f).length,0);
 broker.status='WAITING_SUPERVISOR';
 await assert.rejects(()=>reconcileExactRequest(f.consumer,record.candidate),/RESPONSE_RECEIPT_MISMATCH/);
 assert.deepEqual([...f.settings],before);assert.equal(writes(f).length,0);
});

test('a closed dispatch receipt cannot archive a pending, uncertain, foreign or damaged relay record',()=>{
 for(const alter of [r=>{r.state='TURN_READY'},r=>{r.state='TURN_CREATE_UNKNOWN'},
  r=>{r.candidate.context_digest='e'.repeat(64)},r=>{r.receipt_digest='e'.repeat(64)},
  r=>{r.turn_id='turn_foreign'},r=>{r.payload.input+=' changed'},r=>{r.payload_request_hash='e'.repeat(64)}]){
  const f=fullLedger(),relay=JSON.parse(f.settings.get(RELAY_KEY)),ids=Object.keys(relay);
  for(const id of ids)if(id!==f.dto.request_id)alter(relay[id]);
  f.settings.set(RELAY_KEY,JSON.stringify(relay));const raw=f.settings.get(RELAY_KEY),report=f.consumer.archiveClosedExactLedger();
  assert.equal(report.relay_archived,0);assert.equal(f.settings.get(RELAY_KEY),raw);
  assert.equal(f.consumer.exactLedgerCapacity().maintenance_required,true);assert.equal(f.calls.length,0);
 }
});

test('corrupted relay archive bytes and changed exact pins cannot acknowledge or replay history',async()=>{
 const {ARCHIVE_PREFIX:RELAY_ARCHIVE,ensureExactTurn,reconcileExactRequest}=require('./exact-relay.cjs');
 const f=fullLedger();f.consumer.archiveClosedExactLedger();
 const key=[...f.settings.keys()].find(key=>key.startsWith(RELAY_ARCHIVE)),cold=JSON.parse(f.settings.get(key)),
  record=cold.record,broker=f.brokers[cold.request_id];
 await assert.rejects(()=>ensureExactTurn(f.consumer,{...record.candidate,context_digest:'e'.repeat(64)},broker),/REPLAY_PIN_MISMATCH/);
 cold.record.receipt_digest='f'.repeat(64);f.settings.set(key,JSON.stringify(cold));
 await assert.rejects(()=>reconcileExactRequest(f.consumer,record.candidate),/ARCHIVE_BINDING_OR_DIGEST_MISMATCH/);
 assert.equal(f.calls.length,0);
});

test('one fresh admitted dispatch relieves both full journals and still sends only once',async()=>{
 const {PROTOCOL}=require('./scoped-dispatch.cjs'),f=fullLedger(),id=f.dto.request_id,
  text='Closed last fixture request',response_digest=hash(text),receipt_digest=hash('last fixture receipt'),
  ledger=f.ledger(),relay=JSON.parse(f.settings.get(RELAY_KEY));
 Object.assign(f.brokers[id],{status:'RESPONDED',response_text:text,response_digest,receipt_digest});
 Object.assign(f.consumer.dispatchMap[id],{state:'RECONCILED',response_digest,receipt_digest});
 Object.assign(ledger[id].result,{state:'RECONCILED',response_digest,receipt_digest});
 const payload=payloadFor(relay[id].candidate,f.brokers[id]);
 Object.assign(relay[id],{state:'RECONCILED',payload,payload_request_hash:requestHash(payload),response_digest,receipt_digest});
 f.settings.set(LEDGER_KEY,JSON.stringify(ledger));f.settings.set(RELAY_KEY,JSON.stringify(relay));f.consumer._persist();
 const candidate={...f.target.c,request_id:'saas-fresh',conversation_id:'conv-fresh',request_message_id:'message-fresh',
  lane_id:'lane-fresh',binding_context_digest:'f'.repeat(64)},broker={...f.target.broker,request_id:'saas-fresh',
  status:'WAITING_SUPERVISOR',question:'New independent fixture question'};
 candidate.projection_digest=hash(broker.question);broker.question_digest=candidate.projection_digest;
 f.consumer.panel=async()=>({candidates:[candidate]});f.consumer.mc=async()=>broker;
 f.consumer.exactMediatorReady=async()=>true;f.consumer._turnFor=async()=>null;
 f.consumer.ingress=async(path,method,body)=>{
  assert.equal(path,'/v1/turns');assert.equal(method,'POST');f.calls.push({kind:'TURN_CREATE',method});
  return {turn:{...body,turn_id:'turn_fresh',request_hash:requestHash(body),status:'PENDING'}};
 };
 f.consumer._dispatch=async c=>{f.calls.push({kind:'BROWSER_SEND',method:'POST'});
  f.consumer.dispatchMap[c.request_id]={state:'SEND_COMMITTED'};};
 const dto={schema:PROTOCOL,...Object.fromEntries(FIELDS.map(k=>[k,candidate[k]])),expires_at:f.dto.expires_at};
 const result=await f.consumer.dispatchExactOnce(dto),again=await f.consumer.dispatchExactOnce(dto);
 assert.equal(result.external_send_count,1);assert.equal(again.idempotent,true);
 assert.equal(Object.keys(f.ledger()).length,385);assert.equal(Object.keys(JSON.parse(f.settings.get(RELAY_KEY))).length,385);
 assert.equal(f.calls.filter(c=>c.kind==='TURN_CREATE').length,1);assert.equal(f.calls.filter(c=>c.kind==='BROWSER_SEND').length,1);
});

test('capacity observation reports both saturated journals without archiving or sending',()=>{
 const f=fullLedger(),before=[...f.settings],capacity=f.consumer.exactLedgerCapacity();
 assert.equal(capacity.dispatch.active,512);assert.equal(capacity.turn_relay.active,512);
 assert.equal(capacity.maintenance_required,true);assert.deepEqual([...f.settings],before);assert.equal(f.calls.length,0);
});

test('an archived request keeps its exact idempotency gate and targeted remote receipt readback',async()=>{
 const {ARCHIVE_PREFIX,PROTOCOL}=require('./scoped-dispatch.cjs');
 const f=fullLedger();f.consumer.archiveClosedExactLedger();
 const value=JSON.parse(f.settings.get([...f.settings.keys()].find(key=>key.startsWith(ARCHIVE_PREFIX))));
 const dto={schema:READ_PROTOCOL,...value.entry.exact,dispatch_digest:value.entry.dispatch_digest,
  expires_at:new Date(T+60000).toISOString()};
 const hot=f.settings.get(LEDGER_KEY),result=await f.consumer.readExactWaiting(dto);
 assert.equal(result.state,'RESPONDED');assert.equal(result.history_source,'IMMUTABLE_CLOSED_ARCHIVE');
 assert.equal(result.external_send_count,0);assert.equal(f.settings.get(LEDGER_KEY),hot);
 const replay={...dto,schema:PROTOCOL};delete replay.dispatch_digest;
 const prior=await f.consumer.dispatchExactOnce(replay);assert.equal(prior.idempotent,true);
 assert.equal(prior.response_digest,value.entry.result.response_digest);assert.equal(writes(f).length,0);
 await assert.rejects(()=>f.consumer.dispatchExactOnce({...replay,context_digest:'e'.repeat(64)}),/REPLAY_PIN_MISMATCH/);
});

test('archive and hot-index removal roll back together on storage failure',()=>{
 const f=fullLedger(),before=[...f.settings],map=clone(f.consumer.dispatchMap);f.state.failLedgerWrite=true;
 assert.throws(()=>f.consumer.archiveClosedExactLedger(),/FIXTURE_LEDGER_WRITE_FAILED/);
 assert.deepEqual([...f.settings],before);assert.deepEqual(f.consumer.dispatchMap,map);
 assert.equal(f.calls.length,0);
});

test('uncertain and pending admissions cannot be archived to make space',async()=>{
 const {PROTOCOL}=require('./scoped-dispatch.cjs');const f=fullLedger({closed:false}),before=f.settings.get(LEDGER_KEY);
 const report=f.consumer.archiveClosedExactLedger();assert.equal(report.archived,0);assert.equal(report.active,512);
 assert.equal(f.settings.get(LEDGER_KEY),before);
 const dto={schema:PROTOCOL,...f.target.exact,request_id:'saas-new-unadmitted',expires_at:new Date(T+60000).toISOString()};
 await assert.rejects(()=>f.consumer.dispatchExactOnce(dto),/LEDGER_BUDGET_REQUIRES_OPERATOR/);
 assert.equal(writes(f).length,0);assert.equal(Object.keys(f.ledger()).length,512);
});

test('changed archive bytes are never used to reopen or acknowledge an old send',async()=>{
 const {ARCHIVE_PREFIX,PROTOCOL}=require('./scoped-dispatch.cjs');const f=fullLedger();f.consumer.archiveClosedExactLedger();
 const key=[...f.settings.keys()].find(key=>key.startsWith(ARCHIVE_PREFIX)),value=JSON.parse(f.settings.get(key));
 value.entry.result.receipt_digest='e'.repeat(64);f.settings.set(key,JSON.stringify(value));
 const dto={schema:PROTOCOL,...value.entry.exact,expires_at:new Date(T+60000).toISOString()};
 await assert.rejects(()=>f.consumer.dispatchExactOnce(dto),/ARCHIVE_BINDING_OR_DIGEST_MISMATCH/);
 assert.equal(writes(f).length,0);
});

test('targeted completed answer bypasses earlier pending rows and closes only exact admitted send',async()=>{
 const f=fixture({earlier:6});assert.equal((await f.consumer.reconcileExactResponsesOnly({limit:4})).pending,4);
 const before=f.calls.length,result=await f.consumer.readExactWaiting(f.dto),after=f.calls.slice(before);
 assert.equal(result.schema,READ_RESULT);assert.equal(result.readback_revision,READ_REVISION);
 assert.equal(result.state,'RESPONDED');assert.equal(result.closed,true);assert.equal(result.response_observed,true);
 assert.equal(result.prior_external_send_count,1);assert.equal(result.external_send_count,0);assert.equal(result.authority_effect,'NONE');
 assert.equal(claims(f).length,1);assert.equal(responses(f).length,1);
 assert(after.every(call=>!call.path.includes('pending-')));
 assert.equal(f.consumer.dispatchMap['saas-target'].state,'RECONCILED');
 assert.equal(f.consumer.exactDispatchBlockers().blocker_count,6);
 assert.equal(f.ledger()['saas-target'].result.external_send_count,1);
 assert.equal(f.calls.some(call=>call.kind==='INGRESS'&&call.method!=='GET'),false);
 assert.equal(JSON.stringify([...f.settings.values()]).includes('fixture-private-token'),false);
});
test('pending existing turn cannot acquire a claim, complete turn, or clear gate',async()=>{
 const f=fixture({turnStatus:'PENDING'}),before=f.settings.get(LEDGER_KEY),result=await f.consumer.readExactWaiting(f.dto);
 assert.equal(result.state,'WAITING_TURN_COMPLETION');assert.equal(result.closed,false);assert.equal(result.response_observed,false);
 assert.equal(writes(f).length,0);assert.equal(f.consumer.exactDispatchBlockers().blocker_count,1);
 assert.equal(f.settings.get(LEDGER_KEY),before);assert.equal(f.consumer.enabled,false);assert.equal(f.consumer.running,false);
});
test('canonical receipt is read directly without ingress or another claim/respond',async()=>{
 const f=fixture();Object.assign(f.target.broker,{status:'RESPONDED',response_text:'old answer',response_digest:hash('old answer'),receipt_digest:hash('old receipt')});
 f.consumer.ingress=async()=>{throw Error('INGRESS_MUST_NOT_BE_NEEDED')};
 const first=await f.consumer.readExactWaiting(f.dto),second=await f.consumer.readExactWaiting(f.dto);
 assert.equal(first.state,'RESPONDED');assert.equal(second.state,'RESPONDED');assert.equal(first.receipt_digest,second.receipt_digest);
 assert.equal(writes(f).length,0);assert.equal(f.consumer.exactDispatchBlockers().blocker_count,0);
});
test('lost successful respond acknowledgement is recovered by owner receipt, never another send',async()=>{
 const f=fixture();f.state.loseRespondAck=true;
 assert.equal((await f.consumer.readExactWaiting(f.dto)).state,'RESPONDED');
 assert.equal((await f.consumer.readExactWaiting(f.dto)).state,'RESPONDED');
 assert.equal(claims(f).length,1);assert.equal(responses(f).length,1);
});
test('uncommitted response preserves pending claim and never repeats it while claimed',async()=>{
 const f=fixture();f.state.respondUnknown=true;
 assert.equal((await f.consumer.readExactWaiting(f.dto)).state,'RESPONSE_OUTCOME_UNKNOWN');
 assert.equal((await f.consumer.readExactWaiting(f.dto)).state,'WAITING_EXISTING_CLAIM');
 assert.equal(claims(f).length,1);assert.equal(responses(f).length,1);
 assert.equal(f.consumer.exactDispatchBlockers().blocker_count,1);
});
test('identity, expiry, exact admission and native evidence refusals precede all owner access',async()=>{
 for(const change of [dto=>{dto.extra=true},dto=>{dto.schema='other'},dto=>{dto.request_id='saas-foreign'},dto=>{dto.dispatch_digest='0'.repeat(64)},
  dto=>{dto.binding_epoch='1'},dto=>{dto.expires_at=new Date(T-1).toISOString()},dto=>{dto.expires_at=new Date(T+121000).toISOString()},dto=>{dto.synchronization_checkpoint_digest='8'.repeat(64)}]){
  const f=fixture(),dto=clone(f.dto);change(dto);await assert.rejects(()=>f.consumer.readExactWaiting(dto));assert.equal(f.calls.length,0);
 }
 for(const change of [f=>{delete f.consumer.dispatchMap['saas-target'].bridge_id},f=>{f.consumer.dispatchMap['saas-target'].actual_payload_bytes_digest='invalid'},
  f=>f.setEntry(entry=>{entry.state='ADMITTED'}),f=>f.setEntry(entry=>{entry.result.external_send_count='UNKNOWN'}),
  f=>{f.consumer.dispatchMap['saas-target'].exact.request_id='saas-other'}]){
  const f=fixture();change(f);await assert.rejects(()=>f.consumer.readExactWaiting(f.dto),/CONFIRMED_SENT_ADMISSION/);assert.equal(f.calls.length,0);
 }
});
test('paused idle execution excludes navigation, timer and concurrent readbacks',async()=>{
 for(const change of [f=>{f.consumer.enabled=true},f=>{f.consumer.running=true},f=>{f.consumer.inFlight.add('anything')}]){
  const f=fixture();change(f);await assert.rejects(()=>f.consumer.readExactWaiting(f.dto),/PAUSED_IDLE/);assert.equal(f.calls.length,0);
 }
 const f=fixture();let release;const mc=f.consumer.mc;
 f.consumer.mc=async(...args)=>{await new Promise(resolve=>{release=resolve});return mc(...args)};
 const first=f.consumer.readExactWaiting(f.dto);await assert.rejects(()=>f.consumer.readExactWaiting(f.dto),/PAUSED_IDLE/);
 f.consumer.mc=mc;release();assert.equal((await first).state,'RESPONDED');
});
test('changed server evidence or binding refuses handoff and leaves gate unresolved',async()=>{
 for(const change of [f=>{f.transcripts['conv-target'].messages[0].metadata.dispatch_evidence.turn_id='turn_other'},
  f=>{f.conversations['conv-target'].current_binding.binding_epoch=2},f=>{f.target.broker.question+='drift'}]){
  const f=fixture();change(f);const result=await f.consumer.readExactWaiting(f.dto);
  assert.equal(result.state,'READBACK_UNKNOWN');assert.equal(result.closed,false);assert.equal(writes(f).length,0);
  assert.equal(f.consumer.exactDispatchBlockers().blocker_count,1);
 }
});
test('terminal owner state closes only with canonical failed-delivery proof and never cancels',async()=>{
 const f=fixture({brokerStatus:'CANCELLED'}),first=await f.consumer.readExactWaiting(f.dto);
 assert.equal(first.state,'TERMINAL_NO_RESPONSE');assert.equal(first.closed,false);assert.equal(writes(f).length,0);
 assert.equal(f.consumer.exactDispatchBlockers().blocker_count,1);f.state.terminalProof=true;
 const second=await f.consumer.readExactWaiting(f.dto);assert.equal(second.state,'TERMINAL_NO_RESPONSE');assert.equal(second.closed,true);
 assert.equal(second.response_observed,false);assert.equal(writes(f).length,0);assert.equal(f.consumer.exactDispatchBlockers().blocker_count,0);
 assert.equal((await f.consumer.readExactWaiting(f.dto)).closed,true);
});
test('atomic local projection failure keeps sent evidence and next read uses existing owner receipt',async()=>{
 const f=fixture(),map=f.settings.get('canonical_dispatch_map'),ledger=f.settings.get(LEDGER_KEY);f.state.failLedgerWrite=true;
 const first=await f.consumer.readExactWaiting(f.dto);assert.equal(first.state,'READBACK_UNKNOWN');assert.equal(first.closed,false);
 assert.equal(f.settings.get('canonical_dispatch_map'),map);assert.equal(f.settings.get(LEDGER_KEY),ledger);
 assert.equal(f.consumer.dispatchMap['saas-target'].state,'SEND_COMMITTED');
 f.state.failLedgerWrite=false;assert.equal((await f.consumer.readExactWaiting(f.dto)).state,'RESPONDED');
 assert.equal(claims(f).length,1);assert.equal(responses(f).length,1);
});
test('owner unavailable readback is typed without a fabricated response or closure',async()=>{
 const f=fixture();f.consumer.mc=async()=>{throw Error('private error with a prompt')};
 const result=await f.consumer.readExactWaiting(f.dto);assert.equal(result.state,'READBACK_UNKNOWN');assert.equal(result.error,'EXACT_READ_OWNER_UNAVAILABLE');
 assert.equal(result.closed,false);assert.equal(result.response_observed,false);assert.equal(result.external_send_count,0);
 assert.equal(JSON.stringify(result).includes('private'),false);assert.equal(f.consumer.exactDispatchBlockers().blocker_count,1);
});
test('expired handoff or mismatched returned answer cannot clear the exact gate',async()=>{
 const f=fixture(),original=f.consumer.mc;let clock=T;f.consumer.now=()=>clock;
 f.consumer.mc=async(...args)=>{const result=await original(...args);clock=T+61000;return result};
 const expired=await f.consumer.readExactWaiting(f.dto);assert.equal(expired.state,'READBACK_UNKNOWN');
 assert.match(expired.error,/EXPIRY/);assert.equal(writes(f).length,0);assert.equal(f.calls.some(call=>call.kind==='INGRESS'),false);
 const other=fixture({brokerStatus:'RESPONDED'});Object.assign(other.target.broker,{response_text:'changed',response_digest:hash('original'),receipt_digest:hash('receipt')});
 const mismatch=await other.consumer.readExactWaiting(other.dto);assert.equal(mismatch.state,'READBACK_UNKNOWN');
 assert.equal(mismatch.error,'EXACT_READ_RESPONSE_TEXT_DIGEST_MISMATCH');assert.equal(other.consumer.exactDispatchBlockers().blocker_count,1);
});
test('HTTP readback uses ingress auth, fixed exact route and capability revision',async t=>{
 const f=fixture({turnStatus:'PENDING'}),server=createHttp({store:{},token:'c'.repeat(64),ingressToken:'i'.repeat(64),
  source:{sha256:'a'.repeat(64),turn_lookup_revision:REVISION,background_revision:'HIDDEN_SAAS_RECOVERY_V1'},canonicalConsumer:f.consumer});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve)}));
 const url='http://127.0.0.1:'+server.address().port,headers={'content-type':'application/json','x-lion-token':'i'.repeat(64)};
 const health=await(await fetch(url+'/health')).json();assert.equal(health.readback_revision,READ_REVISION);
 const post=(extra={},dto=f.dto,path='/v1/canonical/read-wait')=>fetch(url+path,{method:'POST',headers:{...headers,...extra},body:JSON.stringify(dto)});
 assert.equal((await post({'x-lion-token':''})).status,401);assert.equal((await post({'x-lion-token':'',authorization:'Bearer '+'c'.repeat(64)})).status,401);
 assert.equal((await post({origin:'http://evil.invalid'})).status,403);assert.equal((await post({},[])).status,400);
 assert.equal((await post({},f.dto,'/v1/canonical/read-wait?all=true')).status,401);assert.equal(f.calls.length,0);
 const response=await post();assert.equal(response.status,200);assert.equal((await response.json()).state,'WAITING_TURN_COMPLETION');
 const invalid=await post({}, {...f.dto,extra:true});assert.equal(invalid.status,409);
 const refusal=await invalid.json();assert.equal(refusal.authority_effect,'NONE');assert.equal(refusal.automatic_queue_dispatch,false);assert.match(refusal.error,/^EXACT_/);
 const observed=await(await fetch(url+'/v1/canonical/status',{headers})).json();assert.equal(observed.readback_revision,READ_REVISION);
 assert.equal(observed.blocker_count,1);assert.equal(writes(f).length,0);
 Object.assign(f.target.turn,{status:'COMPLETED',response:{text:'Already completed HTTP fixture answer'},completed_by:'chatgpt-saas-sentinelx'});
 const completed=await post();assert.equal(completed.status,200);assert.equal((await completed.json()).state,'RESPONDED');
 assert.equal(claims(f).length,1);assert.equal(responses(f).length,1);
 assert.equal(f.consumer.exactDispatchBlockers().blocker_count,0);
});
