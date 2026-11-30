'use strict';
// This adapter owns only the explicitly admitted request. It never scans or
// enables the global broker queue and never fabricates a browser bridge.
const {createHash}=require('node:crypto');
const {validateClaimLease}=require('./claim-clock.cjs');
const KEY='canonical_exact_turn_relay_v1';
const ARCHIVE_PREFIX='canonical_exact_turn_relay_archive_v1:';
const TRANSPORT='CHATGPT_SENTINELX_MCP';
const ATTESTATION='OPERATOR_SESSION_PLUS_CONNECTOR_ROUNDTRIP';
const FULL=['request_id','conversation_id','binding_epoch','lane_id','request_message_id','causation_id','correlation_id','context_digest','shared_context_digest','projection_digest','synchronization_checkpoint_digest'];
const HASHES=new Set(['context_digest','shared_context_digest','projection_digest','synchronization_checkpoint_digest']);
const WAITING=new Set(['WAITING_SUPERVISOR','WAITING_OPERATOR_OVERDUE','CREATED','QUEUED']);
const SENT=new Set(['SEND_COMMITTED','BOUND_SENT','RESULT_OBSERVED','RECONCILED']);
const hash=s=>createHash('sha256').update(typeof s==='string'?s:JSON.stringify(s)).digest('hex');
const fail=code=>{throw Error(code)};
function canonical(candidate){
 if(!candidate||typeof candidate!=='object'||Array.isArray(candidate))fail('EXACT_RELAY_CANDIDATE_REQUIRED');
 const out={};
 for(const key of FULL){
  const value=candidate[key];
  if(key==='synchronization_checkpoint_digest'&&(value===null||value===undefined)){out[key]=null;continue}
  if(key==='binding_epoch'){if(!Number.isSafeInteger(value)||value<1)fail('EXACT_RELAY_BINDING_EPOCH_REQUIRED')}
  else if(HASHES.has(key)){if(typeof value!=='string'||!/^[a-f0-9]{64}$/.test(value))fail('EXACT_RELAY_DIGEST_REQUIRED')}
  else if(typeof value!=='string'||!/^[A-Za-z0-9][A-Za-z0-9._:-]{0,191}$/.test(value))fail('EXACT_RELAY_ID_REQUIRED');
  out[key]=value;
 }
 if(!/^saas-[A-Za-z0-9-]+$/.test(out.request_id))fail('EXACT_RELAY_REQUEST_ID_REQUIRED');
 return out;
}
function matchesExact(candidate,exact){
 const required=['request_id','conversation_id','binding_epoch','lane_id','request_message_id','context_digest','shared_context_digest','projection_digest'];
 if(!exact||typeof exact!=='object'||Array.isArray(exact)||Object.keys(exact).some(k=>!FULL.includes(k)&&k!=='broker_request_id'))return false;
 // The original canonical Consumer calls this identity broker_request_id.
 // Public exact-dispatch DTOs call the same identity request_id. Both names
 // are allowed only when they agree; no other aliases are inferred.
 const requestId=exact.request_id??exact.broker_request_id;
 if(requestId!==candidate.request_id||(exact.broker_request_id!==undefined&&exact.broker_request_id!==requestId))return false;
 const normalized={...exact,request_id:requestId};delete normalized.broker_request_id;
 return required.every(k=>Object.hasOwn(normalized,k))&&Object.keys(normalized).every(k=>k==='synchronization_checkpoint_digest'?(normalized[k]||null)===(candidate[k]||null):FULL.includes(k)&&normalized[k]===candidate[k]);
}
function load(consumer){
 const raw=consumer.store.setting(KEY);if(!raw)return {};
 let value;try{value=JSON.parse(raw)}catch{fail('EXACT_RELAY_LEDGER_INVALID')}
 if(!value||typeof value!=='object'||Array.isArray(value))fail('EXACT_RELAY_LEDGER_INVALID');
 return value;
}
// Closure is supplied by the dispatch owner's independently checked receipt
// archive. A relay state label alone cannot turn uncertain work into history.
function closedRelayMatches(record,primary){
 try{
  const entry=primary?.entry,row=primary?.dispatch_row,c=canonical(record?.candidate);
  return !!(record.schema==='lion.exact-turn-relay/v1'&&record.state==='RECONCILED'&&
   primary.request_id===c.request_id&&matchesExact(c,entry?.exact)&&
   primary.entry_digest===hash(entry)&&primary.dispatch_row_digest===hash(row)&&
   entry?.state==='FINISHED'&&entry.result?.state==='RECONCILED'&&row?.state==='RECONCILED'&&
   record.response_digest===entry.result.response_digest&&record.receipt_digest===entry.result.receipt_digest&&
   record.response_digest===row.response_digest&&record.receipt_digest===row.receipt_digest&&
   /^[a-f0-9]{64}$/.test(record.response_digest||'')&&/^[a-f0-9]{64}$/.test(record.receipt_digest||'')&&
   record.turn_id===row.turn_id&&record.turn_request_hash===row.turn_request_hash&&
   /^turn_[A-Za-z0-9-]+$/.test(record.turn_id||'')&&record.turn_cursor===0&&
   record.payload&&record.payload.command_id==='MC-'+c.request_id&&
   record.payload.metadata?.broker_request_id===c.request_id&&
   record.payload_request_hash===requestHash(record.payload)&&
   record.payload_request_hash===record.turn_request_hash&&
   typeof record.turn_input==='string'&&record.turn_input===record.payload.input);
 }catch{return false}
}
function relayArchive(record,primary,now){
 if(!closedRelayMatches(record,primary))fail('EXACT_RELAY_CLOSED_RECEIPT_PROOF_REQUIRED');
 return {schema:'lion.exact-closed-turn-relay-archive/v1',request_id:record.candidate.request_id,
  record_digest:hash(record),dispatch_entry_digest:primary.entry_digest,
  dispatch_row_digest:primary.dispatch_row_digest,record,archived_at:now,
  qualification:'IMMUTABLE_CLOSED_RELAY_HISTORY;NO_NEW_TURN_CLAIM_RESPONSE_OR_SEND'};
}
function archivedRelayRecord(consumer,id){
 const raw=consumer.store.setting(ARCHIVE_PREFIX+id);if(!raw)return null;
 let value;try{value=JSON.parse(raw)}catch{fail('EXACT_RELAY_ARCHIVE_INVALID')}
 if(typeof consumer.closedExactDispatchHistory!=='function')fail('EXACT_RELAY_ARCHIVE_DISPATCH_OWNER_REQUIRED');
 const primary=consumer.closedExactDispatchHistory(id);
 if(value?.schema!=='lion.exact-closed-turn-relay-archive/v1'||value.request_id!==id||
  value.record_digest!==hash(value.record)||value.dispatch_entry_digest!==primary?.entry_digest||
  value.dispatch_row_digest!==primary?.dispatch_row_digest||!closedRelayMatches(value.record,primary))
  fail('EXACT_RELAY_ARCHIVE_BINDING_OR_DIGEST_MISMATCH');
 return value;
}
function save(consumer,record){
 if(archivedRelayRecord(consumer,record.candidate.request_id))fail('EXACT_RELAY_ARCHIVED_READ_ONLY');
 const ledger=load(consumer);
 if(!ledger[record.candidate.request_id]&&Object.keys(ledger).length>=512)fail('EXACT_RELAY_LEDGER_BUDGET');
 ledger[record.candidate.request_id]=record;
 consumer.store.setSetting(KEY,JSON.stringify(ledger));
 return record;
}
function brokerGuard(consumer,candidate,broker,turn){
 if(!broker||broker.request_id!==candidate.request_id||broker.scope_type!=='CONTROL_PLANE'||broker.thread_id!==null||broker.mission_id!==null||broker.authority_effect!=='NONE'||broker.transport!==TRANSPORT)fail('EXACT_RELAY_BROKER_SCOPE_MISMATCH');
 if(typeof broker.question!=='string'||hash(broker.question)!==candidate.projection_digest||broker.question_digest!==candidate.projection_digest)fail('EXACT_RELAY_QUESTION_DIGEST_MISMATCH');
 if(typeof consumer._validate!=='function')fail('EXACT_RELAY_CANONICAL_VALIDATOR_REQUIRED');
 consumer._validate(candidate,turn,broker);
}
function payloadFor(candidate,broker){
 return {
  command_id:'MC-'+candidate.request_id,session_id:'CHATGPT-SAAS',mission_id:null,thread_id:null,cursor:0,
  parent_event_id:'saas_request:'+candidate.request_id,
  input:'LION Mission Control SaaS request.\nAuthority effect: NONE. This is a cognitive request, not permission for external effects.\nBroker request id: '+candidate.request_id+'\nQuestion:\n'+broker.question+'\n\nReturn the answer text to the enclosing SentinelX transport. Do not perform external effects from this turn input.',
  metadata:{source:'LION_MISSION_CONTROL',broker_request_id:candidate.request_id,parent_event_id:'saas_request:'+candidate.request_id,request_code:broker.request_code||null,scope_type:'CONTROL_PLANE',scope_id:broker.scope_id||null,mission_id:null,thread_id:null,transport:TRANSPORT,authority_effect:'NONE',producer:'STUDIO_EXACT_REQUEST_TURN_RESOLUTION_V1'},
 };
}
function requestHash(payload){
 // Matches the ingress requestCore key order; metadata is immutable too.
 return hash({command_id:payload.command_id,mission_id:payload.mission_id,session_id:payload.session_id,thread_id:payload.thread_id,cursor:payload.cursor,parent_event_id:payload.parent_event_id,input:payload.input,metadata:payload.metadata});
}
function turnGuard(consumer,record,broker,turn,{created=false}={}){
 brokerGuard(consumer,record.candidate,broker,turn);
 if(!turn||!/^turn_[A-Za-z0-9-]+$/.test(turn.turn_id||'')||!/^[a-f0-9]{64}$/.test(turn.request_hash||'')||typeof turn.input!=='string'||!turn.input.includes(broker.question)||turn.session_id!=='CHATGPT-SAAS'||turn.mission_id!==null)fail('EXACT_RELAY_TURN_IDENTITY_MISMATCH');
 if(record.turn_id&&(turn.input!==record.turn_input||turn.cursor!==record.turn_cursor))fail('EXACT_RELAY_TURN_CONTENT_CHANGED');
 if(created&&(turn.input!==record.payload.input||turn.cursor!==0))fail('EXACT_RELAY_CREATED_TURN_CONTENT_MISMATCH');
 if(record.turn_id&&(turn.turn_id!==record.turn_id||turn.request_hash!==record.turn_request_hash))fail('EXACT_RELAY_TURN_CHANGED');
 if(created&&turn.request_hash!==record.payload_request_hash)fail('EXACT_RELAY_CREATED_TURN_HASH_MISMATCH');
 return turn;
}
function remember(consumer,record,turn){
 const next=save(consumer,{...record,state:'TURN_READY',turn_id:turn.turn_id,turn_request_hash:turn.request_hash,turn_input:turn.input,turn_cursor:turn.cursor,observed_at:consumer.now()});
 consumer.turnMap[record.candidate.request_id]={turn_id:turn.turn_id,request_hash:turn.request_hash,parent_event_id:turn.parent_event_id};
 consumer._persist();
 return next;
}
async function ensureExactTurn(consumer,input,broker){
 const candidate=canonical(input),payload=payloadFor(candidate,broker);
 brokerGuard(consumer,candidate,broker,payload); // before any ingress mutation
 const cold=archivedRelayRecord(consumer,candidate.request_id);
 if(cold){
  if(hash(canonical(cold.record.candidate))!==hash(candidate))fail('EXACT_RELAY_REPLAY_PIN_MISMATCH');
  fail('EXACT_RELAY_ARCHIVED_REQUEST_NO_NEW_TURN');
 }
 if(!WAITING.has(broker.status))fail('EXACT_RELAY_BROKER_NOT_WAITING');
 if(typeof consumer.exactMediatorReady!=='function'||await consumer.exactMediatorReady()!==true)fail('EXACT_RELAY_MEDIATOR_NOT_READY');
 const ledger=load(consumer),prior=ledger[candidate.request_id];
 if(prior&&hash(prior.candidate)!==hash(candidate))fail('EXACT_RELAY_REPLAY_PIN_MISMATCH');
 const record=prior||{schema:'lion.exact-turn-relay/v1',candidate,payload,payload_request_hash:requestHash(payload),state:'PREPARED',created_at:consumer.now()};
 if(record.payload_request_hash!==requestHash(record.payload)||record.payload.input!==payload.input)fail('EXACT_RELAY_PAYLOAD_DRIFT');
 let turn;
 if(record.turn_id)turn=(await consumer.ingress('/v1/turns/'+encodeURIComponent(record.turn_id))).turn;
 else turn=await consumer._turnFor(candidate.request_id);
 if(turn){
  turnGuard(consumer,record,broker,turn,{created:!!prior&&!prior.turn_id});
  remember(consumer,record,turn);return turn;
 }
 if(prior&&['TURN_CREATE_INTENT','TURN_CREATE_UNKNOWN','TURN_READY'].includes(prior.state))fail('EXACT_RELAY_TURN_OUTCOME_UNKNOWN_NO_RETRY');
 save(consumer,{...record,state:'TURN_CREATE_INTENT',observed_at:consumer.now()});
 try{
  const result=await consumer.ingress('/v1/turns','POST',payload);
  turn=turnGuard(consumer,record,broker,result?.turn,{created:true});
  if(turn.status!=='PENDING')fail('EXACT_RELAY_NEW_TURN_NOT_PENDING');
  remember(consumer,record,turn);return turn;
 }catch(error){
  // A POST timeout may follow durable admission. Only exact readback may recover.
  save(consumer,{...record,state:'TURN_CREATE_UNKNOWN',observed_at:consumer.now()});
  throw error;
 }
}
function evidenceGuard(consumer,record,turn,conversation,transcript){
 const c=record.candidate,d=consumer.dispatchMap?.[c.request_id];
 if(!d||!SENT.has(d.state)||!d.dispatch_evidence_recorded_at||!matchesExact(c,d.exact)||!d.bridge_id||!d.external_thread_ref||d.turn_id!==turn.turn_id||d.turn_request_hash!==turn.request_hash||d.shared_context_digest!==c.shared_context_digest||d.projection_digest!==c.projection_digest||!/^[a-f0-9]{64}$/.test(d.actual_payload_bytes_digest||''))fail('EXACT_RELAY_NATIVE_SEND_EVIDENCE_REQUIRED');
 if(conversation?.conversation_id!==c.conversation_id||conversation.state==='FROZEN'||conversation.current_binding?.binding_epoch!==c.binding_epoch)fail('EXACT_RELAY_CONVERSATION_BINDING_CHANGED');
 const bridges=(conversation.external_bridges||[]).filter(b=>b.bridge_id===d.bridge_id&&b.external_system==='CHATGPT_SAAS'&&b.external_thread_ref===d.external_thread_ref);
 if(bridges.length!==1||d.external_thread_ref===turn.turn_id||d.bridge_id==='sentinelx-mcp')fail('EXACT_RELAY_NATIVE_BRIDGE_REQUIRED');
 if(transcript?.conversation_id!==c.conversation_id||!Array.isArray(transcript.messages))fail('EXACT_RELAY_TRANSCRIPT_REQUIRED');
 const messages=transcript.messages.filter(m=>m.message_id===c.request_message_id&&m.conversation_id===c.conversation_id&&m.role==='USER'&&m.binding_epoch===c.binding_epoch&&m.lane_id===c.lane_id);
 if(messages.length!==1)fail('EXACT_RELAY_REQUEST_MESSAGE_MISMATCH');
 const e=messages[0].metadata?.dispatch_evidence;
 const wanted={request_id:c.request_id,binding_epoch:c.binding_epoch,lane_id:c.lane_id,shared_context_digest:c.shared_context_digest,projection_digest:c.projection_digest,actual_payload_bytes_digest:d.actual_payload_bytes_digest,turn_request_hash:turn.request_hash,turn_id:turn.turn_id,bridge_id:d.bridge_id,external_thread_ref:d.external_thread_ref,authority_effect:'NONE'};
 if(!e||!['SEND_COMMITTED','BOUND_SENT'].includes(e.dispatch_state)||Object.keys(wanted).some(k=>e[k]!==wanted[k]))fail('EXACT_RELAY_SERVER_DISPATCH_EVIDENCE_MISMATCH');
 return d;
}
function receipt(broker,record,digest){
 if(broker?.request_id!==record.candidate.request_id||broker.status!=='RESPONDED'||broker.authority_effect!=='NONE'||broker.transport!==TRANSPORT||broker.question_digest!==record.candidate.projection_digest||broker.response_digest!==digest||!/^[a-f0-9]{64}$/.test(broker.receipt_digest||''))fail('EXACT_RELAY_RESPONSE_RECEIPT_MISMATCH');
 if(typeof broker.response_text==='string'&&hash(broker.response_text)!==digest)fail('EXACT_RELAY_RESPONSE_TEXT_DIGEST_MISMATCH');
 return {status:'RESPONDED',request_id:broker.request_id,response_digest:digest,receipt_digest:broker.receipt_digest,authority_effect:'NONE'};
}
async function reconcileExactRequestInner(consumer,exact){
 const ledger=load(consumer),id=exact?.request_id??exact?.broker_request_id,
  cold=archivedRelayRecord(consumer,id),record=ledger[id]||cold?.record;
 if(cold&&ledger[id]&&hash(ledger[id])!==cold.record_digest)fail('EXACT_RELAY_ARCHIVE_HISTORY_CONFLICT');
 if(!record||!record.turn_id||!matchesExact(record.candidate,exact))fail('EXACT_RELAY_ADMITTED_RECORD_REQUIRED');
 const c=record.candidate;
 let broker=await consumer.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(c.request_id));
 const turn=turnGuard(consumer,record,broker,(await consumer.ingress('/v1/turns/'+encodeURIComponent(record.turn_id))).turn);
 if(turn.status!=='COMPLETED'){
  if(cold)fail('EXACT_RELAY_ARCHIVED_COMPLETION_CHANGED');
  // PENDING records absence of a completed response, not model liveness.
  // Failed, cancelled, missing and future ingress states require readback;
  // none may become a claim, a new send or an implicit terminal closure.
  const turn_status=typeof turn.status==='string'&&/^[A-Z][A-Z_0-9]{0,47}$/.test(turn.status)?turn.status:'UNKNOWN';
  return {status:turn_status==='PENDING'?'WAITING_TURN_COMPLETION':'READBACK_UNKNOWN',
   request_id:c.request_id,turn_status,turn_observed_at:consumer.now(),
   ...(turn_status==='PENDING'?{}:{reason:'EXACT_RELAY_INGRESS_STATE_REQUIRES_READBACK'})};
 }
 if(turn.completed_by!==undefined&&turn.completed_by!=='chatgpt-saas-sentinelx')fail('EXACT_RELAY_COMPLETION_ACTOR_MISMATCH');
 if(!turn.response||typeof turn.response!=='object'||Array.isArray(turn.response)||Object.keys(turn.response).length!==1||typeof turn.response.text!=='string'||!turn.response.text.trim()||turn.response.text.trim().length>24000)fail('EXACT_RELAY_COMPLETION_TEXT_REQUIRED');
 const answer=turn.response.text.trim(),digest=hash(answer);
 if(record.response_digest&&record.response_digest!==digest)fail('EXACT_RELAY_RESPONSE_CHANGED');
 const conversation=await consumer.panel('/api/conversations/'+encodeURIComponent(c.conversation_id));
 const transcript=await consumer.panel('/api/conversations/'+encodeURIComponent(c.conversation_id)+'/messages');
 evidenceGuard(consumer,record,turn,conversation,transcript);
 if(cold){
  const result=receipt(broker,record,digest);
  if(result.receipt_digest!==record.receipt_digest)fail('EXACT_RELAY_ARCHIVED_RECEIPT_CHANGED');
  return {...result,history_source:'IMMUTABLE_CLOSED_ARCHIVE'};
 }
 if(broker.status==='RESPONDED'){
  const result=receipt(broker,record,digest);save(consumer,{...load(consumer)[c.request_id],state:'RECONCILED',response_digest:digest,receipt_digest:result.receipt_digest,observed_at:consumer.now()});return result;
 }
 if(broker.status==='CLAIMED')return {status:'WAITING_EXISTING_CLAIM',request_id:c.request_id,turn_status:'COMPLETED',claim_generation:broker.claim_generation,claim_expires_at:broker.claim_expires_at,last_failure:record.last_failure||null};
 if(!WAITING.has(broker.status))fail('EXACT_RELAY_BROKER_TERMINAL_OR_UNCLAIMABLE');
 // Claim only now, after a potentially long model call, with no persisted token.
 save(consumer,{...record,state:'CLAIM_INTENT',response_digest:digest,observed_at:consumer.now()});
 let claim;
 try{claim=await consumer.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(c.request_id)+'/claim','POST',{})}
 catch{save(consumer,{...record,state:'CLAIM_OUTCOME_UNKNOWN',response_digest:digest,observed_at:consumer.now()});return {status:'CLAIM_OUTCOME_UNKNOWN',request_id:c.request_id}}
 if(claim?.request_id!==c.request_id||claim.question_digest!==c.projection_digest||!Number.isSafeInteger(claim.claim_generation)||claim.claim_generation<1||typeof claim.response_token!=='string'||claim.response_token.length<32)fail('EXACT_RELAY_CLAIM_IDENTITY_MISMATCH');
 const lease=validateClaimLease(claim);
 save(consumer,{...load(consumer)[c.request_id],lease_clock:lease.basis,observed_at:consumer.now()});
 save(consumer,{...load(consumer)[c.request_id],state:'RESPOND_INTENT',response_digest:digest,claim_generation:claim.claim_generation,observed_at:consumer.now()});
 try{
  await consumer.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(c.request_id)+'/respond','POST',{response_token:claim.response_token,claim_generation:claim.claim_generation,answer,model_identity:'ChatGPT SaaS / exact native bridge + SentinelX MCP',transport:TRANSPORT,attestation_class:ATTESTATION});
 }catch{
  save(consumer,{...load(consumer)[c.request_id],state:'RESPOND_OUTCOME_UNKNOWN',response_digest:digest,claim_generation:claim.claim_generation,last_failure:{code:'EXACT_RELAY_RESPOND_OUTCOME_UNKNOWN',observed_at:consumer.now()},observed_at:consumer.now()});
 }
 // Neither a successful POST nor a local dispatch flag is final acknowledgement.
 broker=await consumer.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(c.request_id));
 if(broker?.status!=='RESPONDED')return {status:'RESPONSE_OUTCOME_UNKNOWN',request_id:c.request_id};
 const result=receipt(broker,record,digest);
 save(consumer,{...load(consumer)[c.request_id],state:'RECONCILED',response_digest:digest,receipt_digest:result.receipt_digest,observed_at:consumer.now()});
 return result;
}
async function reconcileExactRequest(consumer,exact){
 try{return await reconcileExactRequestInner(consumer,exact)}catch(error){
  const id=exact?.request_id??exact?.broker_request_id;
  const code=/^[A-Z][A-Z_0-9]{0,127}$/.test(error?.message||'')?error.message:'EXACT_RESPONSE_RECONCILIATION_FAILED';
  try{
   const record=load(consumer)[id];
   if(record&&matchesExact(record.candidate,exact)){
    const last_failure={code,observed_at:consumer.now()};
    const history=[...(Array.isArray(record.failure_history)?record.failure_history:[]),last_failure].slice(-8);
    save(consumer,{...record,last_failure,failure_history:history});
   }
  }catch{}
  throw error;
 }
}
module.exports={ensureExactTurn,reconcileExactRequest,KEY,ARCHIVE_PREFIX,TRANSPORT,ATTESTATION,canonical,payloadFor,requestHash,evidenceGuard,
 loadLedger:load,closedRelayMatches,relayArchive,archivedRelayRecord};
