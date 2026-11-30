'use strict';
const {observeClaimClock}=require('./claim-clock.cjs');
const assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const {ensureExactTurn,reconcileExactRequest,KEY,TRANSPORT,requestHash}=require('./exact-relay.cjs');
const hash=s=>createHash('sha256').update(s).digest('hex');
function fixture(){
 let clock=Date.parse('2026-10-19T00:00:00Z');
 const settings=new Map(),effects=[];
 const candidate={request_id:'saas-fixture',conversation_id:'conv-fixture',binding_epoch:1,lane_id:'lane-fixture',request_message_id:'message-fixture',causation_id:'cause-fixture',correlation_id:'corr-fixture',context_digest:'a'.repeat(64),shared_context_digest:'b'.repeat(64),projection_digest:'',synchronization_checkpoint_digest:null};
 const question=Object.entries(candidate).filter(([k])=>!['projection_digest','synchronization_checkpoint_digest','request_id'].includes(k)).map(([k,v])=>k+'='+v).join('\n')+'\nbroker_request_id='+candidate.request_id+'\nHuman question: identify the model.';
 candidate.projection_digest=hash(question);
 const broker={request_id:candidate.request_id,question,question_digest:hash(question),scope_type:'CONTROL_PLANE',scope_id:'model-chat:conv-fixture',mission_id:null,thread_id:null,status:'WAITING_SUPERVISOR',transport:TRANSPORT,authority_effect:'NONE'};
 const state={turn:null,conversation:null,transcript:null,loseTurn:false,rejectTurn:false,loseRespond:false,uncommittedRespond:false,claimGeneration:0};
 const consumer={store:{setting:k=>settings.get(k),setSetting:(k,v)=>settings.set(k,v)},turnMap:{},dispatchMap:{},now:()=>clock,_persist(){},exactMediatorReady:()=>true,
  _validate(c,t,b){
   assert.equal(t.command_id,'MC-'+c.request_id);assert.equal(t.parent_event_id,'saas_request:'+c.request_id);assert.equal(t.thread_id,null);
   for(const key of ['conversation_id','binding_epoch','lane_id','request_message_id','causation_id','correlation_id','context_digest','shared_context_digest'])assert.match(t.input,new RegExp('(?:^|\\n)'+key+'='+c[key]+'(?:\\n|$)'));
   assert.equal(b.request_id,c.request_id);
   // Match the original pinned Consumer._validate return shape exactly.
   const {request_id,...rest}=c;return {...rest,broker_request_id:request_id};
  },
  async _turnFor(){return state.turn},
  async ingress(path,method='GET',body){
   if(method==='POST'){
    effects.push({kind:'TURN_POST',path,body});
    if(!state.rejectTurn)state.turn={...body,turn_id:'turn_fixture-1',request_hash:requestHash(body),status:'PENDING'};
    if(state.loseTurn||state.rejectTurn)throw Error('TEST_LOST_TURN_RESPONSE');
    return {turn:state.turn};
   }
   assert.equal(path,'/v1/turns/turn_fixture-1');return {turn:state.turn};
  },
  async mc(path,method='GET',body){
   const base='/api/v3/saas-broker/requests/'+candidate.request_id;
   if(method==='GET'){assert.equal(path,base);return {...broker}}
   effects.push({kind:path.endsWith('/claim')?'CLAIM':'RESPOND',path,body});
   if(path===base+'/claim'){
    assert.deepEqual(body,{});assert.notEqual(broker.status,'CLAIMED');
    broker.status='CLAIMED';state.claimGeneration++;
    return observeClaimClock({request_id:candidate.request_id,question_digest:candidate.projection_digest,response_token:'test-secret-'.repeat(8),claim_generation:state.claimGeneration,claim_expires_at:new Date(clock+300000).toISOString()},new Date(clock).toUTCString(),0);
   }
   assert.equal(path,base+'/respond');assert.deepEqual(Object.keys(body).sort(),['response_token','claim_generation','answer','model_identity','transport','attestation_class'].sort());
   if(!state.uncommittedRespond)Object.assign(broker,{status:'RESPONDED',response_text:body.answer,response_digest:hash(body.answer),receipt_digest:'e'.repeat(64)});
   if(state.loseRespond||state.uncommittedRespond)throw Error('TEST_LOST_RESPOND_RESPONSE');
   return {status:'RESPONDED'};
  },
  async panel(path){
   if(path==='/api/conversations/'+candidate.conversation_id)return state.conversation;
   assert.equal(path,'/api/conversations/'+candidate.conversation_id+'/messages');return state.transcript;
  },
 };
 function sent(){
  const d={state:'BOUND_SENT',exact:consumer._validate(candidate,state.turn,broker),bridge_id:'bridge-native',external_thread_ref:'actual-chatgpt-thread',turn_id:state.turn.turn_id,turn_request_hash:state.turn.request_hash,shared_context_digest:candidate.shared_context_digest,projection_digest:candidate.projection_digest,actual_payload_bytes_digest:'c'.repeat(64),dispatch_evidence_recorded_at:clock};
  consumer.dispatchMap[candidate.request_id]=d;
  state.conversation={conversation_id:candidate.conversation_id,state:'ACTIVE',current_binding:{binding_epoch:1},external_bridges:[{bridge_id:d.bridge_id,external_system:'CHATGPT_SAAS',external_thread_ref:d.external_thread_ref}]};
  state.transcript={conversation_id:candidate.conversation_id,messages:[{message_id:candidate.request_message_id,conversation_id:candidate.conversation_id,role:'USER',binding_epoch:1,lane_id:candidate.lane_id,metadata:{dispatch_evidence:{request_id:candidate.request_id,binding_epoch:1,lane_id:candidate.lane_id,shared_context_digest:d.shared_context_digest,projection_digest:d.projection_digest,actual_payload_bytes_digest:d.actual_payload_bytes_digest,turn_request_hash:d.turn_request_hash,turn_id:d.turn_id,bridge_id:d.bridge_id,external_thread_ref:d.external_thread_ref,dispatch_state:'BOUND_SENT',authority_effect:'NONE'}}}]};
 }
 function completed(){sent();state.turn.status='COMPLETED';state.turn.response={text:'Actual fixture answer'};state.turn.completed_by='chatgpt-saas-sentinelx'}
 return {candidate,broker,state,consumer,effects,settings,sent,completed,advance:ms=>{clock+=ms}};
}
async function main(){
 const cases=[];
 async function test(name,run){await run();cases.push(name)}
 await test('new request creates one turn before any claim',async()=>{const f=fixture();const t=await ensureExactTurn(f.consumer,f.candidate,f.broker);assert.equal(t.status,'PENDING');assert.deepEqual(f.effects.map(e=>e.kind),['TURN_POST']);await ensureExactTurn(f.consumer,f.candidate,f.broker);assert.equal(f.effects.length,1)});
 await test('foreign transport cannot create a turn',async()=>{const f=fixture();f.broker.transport='FOREIGN';await assert.rejects(ensureExactTurn(f.consumer,f.candidate,f.broker),/BROKER_SCOPE_MISMATCH/);assert.equal(f.effects.length,0)});
 await test('missing owner mediator preflight blocks before every mutation',async()=>{const f=fixture();f.consumer.exactMediatorReady=()=>false;await assert.rejects(ensureExactTurn(f.consumer,f.candidate,f.broker),/MEDIATOR_NOT_READY/);assert.equal(f.effects.length,0)});
 await test('canonical identity must validate before ingress POST',async()=>{const f=fixture();f.candidate.conversation_id='conv-foreign';await assert.rejects(ensureExactTurn(f.consumer,f.candidate,f.broker));assert.equal(f.effects.length,0)});
 await test('lost accepted turn POST recovers by exact readback without resend',async()=>{const f=fixture();f.state.loseTurn=true;await assert.rejects(ensureExactTurn(f.consumer,f.candidate,f.broker));await ensureExactTurn(f.consumer,f.candidate,f.broker);assert.equal(f.effects.filter(e=>e.kind==='TURN_POST').length,1)});
 await test('unknown unobserved turn outcome forbids a second POST',async()=>{const f=fixture();f.state.rejectTurn=true;await assert.rejects(ensureExactTurn(f.consumer,f.candidate,f.broker));await assert.rejects(ensureExactTurn(f.consumer,f.candidate,f.broker),/OUTCOME_UNKNOWN_NO_RETRY/);assert.equal(f.effects.length,1)});
 await test('existing canonical turn is adopted without mutation',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.settings.delete(KEY);f.state.turn.cursor=null;f.state.turn.request_hash='f'.repeat(64);f.effects.length=0;await ensureExactTurn(f.consumer,f.candidate,f.broker);await ensureExactTurn(f.consumer,f.candidate,f.broker);assert.equal(f.effects.length,0)});
 await test('incomplete turn cannot acquire a claim',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);const r=await reconcileExactRequest(f.consumer,f.candidate);assert.equal(r.status,'WAITING_TURN_COMPLETION');assert.equal(f.effects.filter(e=>e.kind==='CLAIM').length,0)});
 await test('ten minute model delay receives a fresh late claim and canonical receipt',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.advance(600000);f.broker.status='WAITING_OPERATOR_OVERDUE';f.completed();const r=await reconcileExactRequest(f.consumer,f.candidate);assert.equal(r.status,'RESPONDED');assert.deepEqual(f.effects.map(e=>e.kind),['TURN_POST','CLAIM','RESPOND']);assert(!f.settings.get(KEY).includes('test-secret'))});
 await test('restart readback of reconciled receipt never repeats respond',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();await reconcileExactRequest(f.consumer,f.candidate);await reconcileExactRequest({...f.consumer},f.candidate);assert.equal(f.effects.filter(e=>e.kind==='RESPOND').length,1)});
 await test('lost successful respond is closed by broker GET receipt',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();f.state.loseRespond=true;assert.equal((await reconcileExactRequest(f.consumer,f.candidate)).status,'RESPONDED');assert.equal(f.effects.filter(e=>e.kind==='RESPOND').length,1)});
 await test('unknown respond waits for an existing claim then reclaims after expiry',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();f.state.uncommittedRespond=true;assert.equal((await reconcileExactRequest(f.consumer,f.candidate)).status,'RESPONSE_OUTCOME_UNKNOWN');assert.equal((await reconcileExactRequest(f.consumer,f.candidate)).status,'WAITING_EXISTING_CLAIM');f.advance(300001);f.broker.status='WAITING_OPERATOR_OVERDUE';f.state.uncommittedRespond=false;assert.equal((await reconcileExactRequest(f.consumer,f.candidate)).status,'RESPONDED');assert.equal(f.effects.filter(e=>e.kind==='TURN_POST').length,1);assert.equal(f.effects.filter(e=>e.kind==='CLAIM').length,2)});
 await test('server dispatch receipt mismatch prevents every claim',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();f.state.transcript.messages[0].metadata.dispatch_evidence.turn_id='turn_foreign';await assert.rejects(reconcileExactRequest(f.consumer,f.candidate),/SERVER_DISPATCH_EVIDENCE_MISMATCH/);assert.equal(f.effects.filter(e=>e.kind==='CLAIM').length,0)});
 await test('fake bridge cannot admit completion',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();f.state.conversation.external_bridges=[];await assert.rejects(reconcileExactRequest(f.consumer,f.candidate),/NATIVE_BRIDGE_REQUIRED/);assert.equal(f.effects.filter(e=>e.kind==='CLAIM').length,0)});
 await test('successor binding cannot inherit a completion',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();f.state.conversation.current_binding.binding_epoch=2;await assert.rejects(reconcileExactRequest(f.consumer,f.candidate),/CONVERSATION_BINDING_CHANGED/);assert.equal(f.effects.filter(e=>e.kind==='CLAIM').length,0)});
 await test('unadmitted or partial request identity cannot reconcile',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();await assert.rejects(reconcileExactRequest(f.consumer,{request_id:f.candidate.request_id}),/ADMITTED_RECORD_REQUIRED/);assert.equal(f.effects.filter(e=>e.kind==='CLAIM').length,0)});
 await test('original Consumer broker_request_id identity reconciles unchanged',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();const exact=f.consumer.dispatchMap[f.candidate.request_id].exact;assert(!Object.hasOwn(exact,'request_id'));assert.equal(exact.broker_request_id,f.candidate.request_id);assert.equal((await reconcileExactRequest(f.consumer,exact)).status,'RESPONDED')});
 await test('conflicting aliases and unknown exact fields cannot acquire claims',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();const exact=f.consumer.dispatchMap[f.candidate.request_id].exact;await assert.rejects(reconcileExactRequest(f.consumer,{...exact,request_id:'saas-other'}),/ADMITTED_RECORD_REQUIRED/);await assert.rejects(reconcileExactRequest(f.consumer,{...exact,unexpected_field:'injected'}),/ADMITTED_RECORD_REQUIRED/);f.consumer.dispatchMap[f.candidate.request_id].exact={...exact,request_id:'saas-other'};await assert.rejects(reconcileExactRequest(f.consumer,f.candidate),/NATIVE_SEND_EVIDENCE_REQUIRED/);assert.equal(f.effects.filter(e=>e.kind==='CLAIM').length,0)});
 await test('reconciliation error survives later CLAIMED observations without secrets',async()=>{
  const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();
  const original=f.consumer.mc;f.consumer.mc=async(...args)=>{const v=await original(...args);if(args[0].endsWith('/claim'))return {...v};return v};
  await assert.rejects(reconcileExactRequest(f.consumer,f.candidate),/CLAIM_CLOCK_UNAVAILABLE/);
  const pending=await reconcileExactRequest(f.consumer,f.candidate);
  assert.equal(pending.status,'WAITING_EXISTING_CLAIM');assert.equal(pending.turn_status,'COMPLETED');assert.equal(pending.last_failure.code,'EXACT_RELAY_CLAIM_CLOCK_UNAVAILABLE');
  const persisted=f.settings.get(KEY);assert(!persisted.includes('test-secret'));assert.equal(JSON.parse(persisted)[f.candidate.request_id].failure_history.length,1);
 });
 await test('optional wrong completion actor cannot become model receipt',async()=>{const f=fixture();await ensureExactTurn(f.consumer,f.candidate,f.broker);f.completed();f.state.turn.completed_by='manual-other';await assert.rejects(reconcileExactRequest(f.consumer,f.candidate),/COMPLETION_ACTOR_MISMATCH/);assert.equal(f.effects.filter(e=>e.kind==='CLAIM').length,0)});
 console.log(JSON.stringify({schema:'lion.studio-exact-relay-tests/v1',status:'PASS',cases:cases.length,checks:cases,production_requests:0,actual_saas_answer:false}));
}
main().catch(error=>{console.error(error);process.exitCode=1});
