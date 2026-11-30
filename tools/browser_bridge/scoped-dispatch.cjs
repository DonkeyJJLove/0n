'use strict';
// Explicit one-request admission. Never enables the background queue consumer.
const {createHash}=require('node:crypto');
const {installExactTurnLookup,REVISION}=require('./exact-turn-lookup.cjs');
const {ensureExactTurn,reconcileExactRequest,KEY:RELAY_KEY,ARCHIVE_PREFIX:RELAY_ARCHIVE_PREFIX,
 loadLedger:loadRelayLedger,closedRelayMatches,relayArchive,archivedRelayRecord}=require('./exact-relay.cjs');
const PROTOCOL='lion.canonical-saas-dispatch-once/v1';
const RESULT='lion.canonical-saas-dispatch-once-result/v1';
const CLOSE_PROTOCOL='lion.canonical-saas-close-wait/v1';
const CLOSE_RESULT='lion.canonical-saas-close-wait-result/v1';
const CLOSE_REVISION='EXACT_TERMINAL_WAIT_CLOSURE_V1';
const READ_PROTOCOL='lion.canonical-saas-read-wait/v1';
const READ_RESULT='lion.canonical-saas-read-wait-result/v1';
const READ_REVISION='EXACT_ADMITTED_RESPONSE_READBACK_V1';
const TERMINAL_NO_RESPONSE=new Set(['CANCELLED','SUPERSEDED']);
const CANCELLABLE=new Set(['PENDING','CREATED','QUEUED','WAITING_SUPERVISOR','WAITING_OPERATOR_OVERDUE','CLAIMED']);
const FIELDS=['request_id','conversation_id','request_message_id','binding_epoch','lane_id','context_digest','shared_context_digest','projection_digest'];
const UNRESOLVED=new Set(['PROVISIONING','DISPATCHING','SEND_COMMITTED','BOUND_SENT','SEND_UNKNOWN','RESULT_OBSERVED']);
const LEDGER_KEY='canonical_exact_dispatch_once_v1';
const ARCHIVE_PREFIX='canonical_exact_dispatch_archive_v1:';
const hash=value=>createHash('sha256').update(JSON.stringify(value)).digest('hex');
const fail=code=>{throw Error(code)};
const BROWSER_READINESS_CODES=new Set([
 'EXACT_BROWSER_CONVERSATION_NOT_READY_NO_ATTEMPT_ADMITTED','EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED',
 'EXACT_BROWSER_COMPOSER_NOT_READY_NO_ATTEMPT_ADMITTED','EXACT_BROWSER_DRAFT_PRESENT_NO_ATTEMPT_ADMITTED',
 'EXACT_BROWSER_WORK_MODE_NO_ATTEMPT_ADMITTED','EXACT_BROWSER_RENDERER_NOT_READY_NO_ATTEMPT_ADMITTED',
]);
const PRE_DISPATCH_CODES=new Set([
 ...BROWSER_READINESS_CODES,
 'EXACT_RELAY_MEDIATOR_NOT_READY','EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE','EXACT_RELAY_BROKER_NOT_WAITING','EXACT_RELAY_TURN_OUTCOME_UNKNOWN_NO_RETRY',
 'EXACT_RELAY_NEW_TURN_NOT_PENDING','EXACT_RELAY_LEDGER_BUDGET','EXACT_RELAY_LEDGER_INVALID',
 'EXACT_RELAY_ARCHIVED_REQUEST_NO_NEW_TURN','EXACT_RELAY_ARCHIVE_BINDING_OR_DIGEST_MISMATCH',
 'EXACT_RELAY_BROKER_SCOPE_MISMATCH','EXACT_RELAY_QUESTION_DIGEST_MISMATCH','EXACT_RELAY_REPLAY_PIN_MISMATCH',
 'EXACT_RELAY_PAYLOAD_DRIFT','EXACT_RELAY_TURN_CHANGED','EXACT_RELAY_TURN_CONTENT_CHANGED',
 'EXACT_RELAY_TURN_IDENTITY_MISMATCH','EXACT_RELAY_CREATED_TURN_HASH_MISMATCH','EXACT_RELAY_CREATED_TURN_CONTENT_MISMATCH',
 'EXACT_RELAY_BINDING_EPOCH_REQUIRED','EXACT_RELAY_CANDIDATE_REQUIRED','EXACT_RELAY_DIGEST_REQUIRED',
 'EXACT_RELAY_ID_REQUIRED','EXACT_RELAY_REQUEST_ID_REQUIRED','EXACT_RELAY_CANONICAL_VALIDATOR_REQUIRED',
 'EXACT_BINDING_CONTEXT_DIGEST_REQUIRED',
 'EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED','EXACT_EXPIRY_OUTSIDE_120_SECONDS',
 ...['REQUEST_ID','INGRESS_UNAVAILABLE','IDENTITY_MISMATCH','INVALID_RESPONSE','NONADVANCING_SEQUENCE','DUPLICATE','BUDGET_EXHAUSTED'].map(part=>'EXACT_TURN_LOOKUP_'+part+'_NO_ATTEMPT_ADMITTED'),
 ...['BROKER_MISMATCH','PROJECTION_DIGEST_MISMATCH','TURN_REQUEST_MISMATCH','TURN_LEGACY_THREAD_DENIED','TURN_SESSION_MISMATCH','TURN_BROKER_ID_MISMATCH','DIGEST_REQUIRED','BINDING_EPOCH_REQUIRED'].map(part=>'CANONICAL_'+part),
 ...['CONVERSATION_ID','BINDING_EPOCH','LANE_ID','REQUEST_MESSAGE_ID','CAUSATION_ID','CORRELATION_ID','CONTEXT_DIGEST','SHARED_CONTEXT_DIGEST','SYNCHRONIZATION_CHECKPOINT_DIGEST'].map(part=>'CANONICAL_TURN_IDENTITY_MISMATCH_'+part),
]);
const WAITING_PRE_DISPATCH_CODES=new Set(['EXACT_RELAY_MEDIATOR_NOT_READY','EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE','EXACT_RELAY_TURN_OUTCOME_UNKNOWN_NO_RETRY','EXACT_RELAY_NEW_TURN_NOT_PENDING','EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED','EXACT_TURN_LOOKUP_INGRESS_UNAVAILABLE_NO_ATTEMPT_ADMITTED','EXACT_TURN_LOOKUP_BUDGET_EXHAUSTED_NO_ATTEMPT_ADMITTED']);
for(const code of BROWSER_READINESS_CODES)if(!code.includes('DRAFT_PRESENT')&&!code.includes('WORK_MODE'))WAITING_PRE_DISPATCH_CODES.add(code);
class ExactPreDispatchError extends Error{
 constructor(exact,error){
  const code=PRE_DISPATCH_CODES.has(error?.message)?error.message:'EXACT_TURN_PREPARATION_UNAVAILABLE';
  super(code);this.name='ExactPreDispatchError';this.code=code;this.exact={...exact};
  this.readiness=BROWSER_READINESS_CODES.has(code)?error.readiness:null;
  this.blocked=code!=='EXACT_TURN_PREPARATION_UNAVAILABLE'&&!WAITING_PRE_DISPATCH_CODES.has(code);
 }
 toJSON(){return {schema:'lion.canonical-saas-pre-dispatch-refusal/v1',turn_lookup_revision:REVISION,...this.exact,
  error:this.code,stage:'EXACT_TURN_PREPARATION',state:this.blocked?'PRE_DISPATCH_BLOCKED':'WAITING_TURN_READY',
  ...(this.readiness?{readiness:this.readiness}:{}),
  attempt_admitted:false,external_send_count:0,authority_effect:'NONE',automatic_queue_dispatch:false,
  reply_effect:'NO_SEND_ATTEMPT_ADMITTED',retry_policy:'EXPLICIT_RECHECK_SAME_REQUEST_ONLY'};}
}
function validate(input,now){
 if(!input||typeof input!=='object'||Array.isArray(input))fail('EXACT_BODY_REQUIRED');
 const keys=new Set(['schema','expires_at',...FIELDS,'synchronization_checkpoint_digest']);
 if(Object.keys(input).some(k=>!keys.has(k))||input.schema!==PROTOCOL)fail('EXACT_SCHEMA_OR_FIELDS');
 for(const key of FIELDS){
  const v=input[key];
  if(key==='binding_epoch'){if(!Number.isSafeInteger(v)||v<1)fail('EXACT_BINDING_EPOCH_REQUIRED')}
  else if(key.endsWith('_digest')){if(typeof v!=='string'||!/^[a-f0-9]{64}$/.test(v))fail('EXACT_DIGEST_REQUIRED')}
  else if(typeof v!=='string'||!/^[A-Za-z0-9][A-Za-z0-9._:-]{0,191}$/.test(v))fail('EXACT_ID_REQUIRED');
 }
 if(!/^saas-[A-Za-z0-9-]+$/.test(input.request_id))fail('EXACT_REQUEST_ID_REQUIRED');
 if(input.synchronization_checkpoint_digest!==undefined&&!/^[a-f0-9]{64}$/.test(input.synchronization_checkpoint_digest))fail('EXACT_CHECKPOINT_DIGEST_REQUIRED');
 if(typeof input.expires_at!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(input.expires_at))fail('EXACT_EXPIRY_REQUIRED');
 const expires=Date.parse(input.expires_at);
 if(!Number.isFinite(expires)||expires<=now||expires-now>120000)fail('EXACT_EXPIRY_OUTSIDE_120_SECONDS');
 return Object.fromEntries([...FIELDS,'synchronization_checkpoint_digest'].filter(k=>input[k]!==undefined).map(k=>[k,input[k]]));
}
function load(store){
 const raw=store.setting(LEDGER_KEY);
 if(!raw)return {};
 const value=JSON.parse(raw);
 if(!value||typeof value!=='object'||Array.isArray(value))fail('EXACT_LEDGER_INVALID');
 return value;
}
function samePins(value,exact,{consumerAlias=false}={}){
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const rid=consumerAlias?(value.request_id??value.broker_request_id):value.request_id;
 if(rid!==exact.request_id||(consumerAlias&&value.broker_request_id!==undefined&&value.broker_request_id!==rid))return false;
 return FIELDS.filter(k=>k!=='request_id').every(k=>value[k]===exact[k])&&(value.synchronization_checkpoint_digest||null)===(exact.synchronization_checkpoint_digest||null);
}
async function observeExactResponseSession(consumer,row,request_id){
 // The stored admitted native thread anchors this diagnostic. The active URL
 // never supplies canonical identity, an answer, or permission to retry.
 const value={schema:'lion.exact-response-session-observation/v1',request_id,
  observed_at:consumer.now(),generation_observed:'UNKNOWN',native_thread_matches:false,
  qualification:'UI_HEURISTIC_NOT_MODEL_LIVENESS_OR_COMPLETION'};
 const browser=consumer.browser,thread=row?.external_thread_ref;
 if(typeof thread!=='string'||!/^[A-Za-z0-9-]{1,160}$/.test(thread)||
    typeof browser?.bindingReport!=='function'||typeof browser?.inspect!=='function')
  return {...value,reason:'EXACT_RESPONSE_SESSION_UNAVAILABLE'};
 let timer;
 try{
  const before=browser.bindingReport();
  if(before?.error||before?.id!==thread)return {...value,reason:'EXACT_RESPONSE_NATIVE_THREAD_MISMATCH'};
  const observed=await Promise.race([browser.inspect(),new Promise(resolve=>{
   timer=setTimeout(()=>resolve(null),1500);
  })]);
  const after=browser.bindingReport();
  if(after?.error||after?.id!==thread)return {...value,observed_at:consumer.now(),reason:'EXACT_RESPONSE_NATIVE_THREAD_CHANGED'};
  const generation=observed?.state==='COMPOSER_OBSERVED_MCP_UNVERIFIED'?
   observed.busy===true?'GENERATING':observed.busy===false?'IDLE':'UNKNOWN':'UNKNOWN';
  return {...value,observed_at:consumer.now(),native_thread_matches:true,generation_observed:generation,
   reason:generation==='UNKNOWN'?'EXACT_RESPONSE_SESSION_UNAVAILABLE':'EXACT_RESPONSE_SESSION_OBSERVED'};
 }catch{return {...value,observed_at:consumer.now(),reason:'EXACT_RESPONSE_SESSION_UNAVAILABLE'}}
 finally{clearTimeout(timer)}
}
function knownSentAdmission(id,entry,row){
 return !!(entry&&entry.state==='FINISHED'&&entry.exact?.request_id===id&&entry.dispatch_digest===hash(entry.exact)&&Number.isSafeInteger(entry.admitted_at)&&
  entry.result?.schema===RESULT&&samePins(entry.result,entry.exact)&&entry.result.dispatch_digest===entry.dispatch_digest&&entry.result.external_send_count===1&&
  entry.result.authority_effect==='NONE'&&entry.result.automatic_queue_dispatch===false&&entry.result.consumer_enabled===false&&entry.result.send_budget===1&&
  ['SEND_COMMITTED','BOUND_SENT'].includes(entry.result.state)&&row&&['SEND_COMMITTED','BOUND_SENT'].includes(row.state)&&samePins(row.exact,entry.exact,{consumerAlias:true}));
}
function brokerIdentity(broker,exact){
 if(!broker||broker.request_id!==exact.request_id||broker.scope_type!=='CONTROL_PLANE'||broker.scope_id!=='GLOBAL_SUPERVISOR_CHANNEL'||broker.thread_id!==null||broker.mission_id!==null||broker.authority_effect!=='NONE'||broker.transport!=='CHATGPT_SENTINELX_MCP'||typeof broker.question!=='string'||createHash('sha256').update(broker.question).digest('hex')!==exact.projection_digest||broker.question_digest!==exact.projection_digest)fail('EXACT_CLOSE_BROKER_IDENTITY_MISMATCH');
}
function applyReceipt(consumer,id,entry,ledger,broker){
 const old=consumer.dispatchMap?.[id]||{};
 if(broker.request_id!==id||broker.authority_effect!=='NONE'||broker.question_digest!==entry.exact.projection_digest||!/^[a-f0-9]{64}$/.test(broker.response_digest||'')||!/^[a-f0-9]{64}$/.test(broker.receipt_digest||'')||(old.response_digest&&old.response_digest!==broker.response_digest)||(old.receipt_digest&&old.receipt_digest!==broker.receipt_digest))fail('EXACT_CLOSE_RECEIPT_MISMATCH');
 const result=entry.result||{schema:RESULT,...entry.exact,dispatch_digest:entry.dispatch_digest,external_send_count:'UNKNOWN',send_budget:1,consumer_enabled:false,automatic_queue_dispatch:false,authority_effect:'NONE',reply_effect:'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT',idempotent:false};
 consumer.dispatchMap[id]={...old,state:'RECONCILED',response_digest:broker.response_digest,receipt_digest:broker.receipt_digest,receipt_reconciliation:'EXACT_ADMITTED_REQUEST_READBACK_NO_SEND',observed_at:consumer.now()};
 ledger[id]={...entry,state:'FINISHED',result:{...result,state:'RECONCILED',response_digest:broker.response_digest,receipt_digest:broker.receipt_digest}};
}
async function terminalDeliveryProof(consumer,exact,broker){
 const conversation=await consumer.panel('/api/conversations/'+encodeURIComponent(exact.conversation_id));
 if(conversation?.conversation_id!==exact.conversation_id||conversation.authority_effect!=='NONE'||!Array.isArray(conversation.lanes)||!conversation.lanes.some(lane=>lane.conversation_id===exact.conversation_id&&lane.binding_epoch===exact.binding_epoch&&lane.lane_id===exact.lane_id&&lane.provider==='SAAS'&&lane.state==='FAILED'))return null;
 const events=await consumer.panel('/api/conversations/'+encodeURIComponent(exact.conversation_id)+'/events?consumer_id=studio-exact-close-wait&after=0&limit=500');
 if(events?.conversation_id!==exact.conversation_id||events.authority_effect!=='NONE'||!Array.isArray(events.events)||events.events.length>500)return null;
 const event=events.events.find(row=>row.conversation_id===exact.conversation_id&&row.binding_epoch===exact.binding_epoch&&row.lane_id===exact.lane_id&&row.message_id===exact.request_message_id&&row.context_digest===exact.context_digest&&row.state==='FAILED'&&row.response_message_id===null&&row.response_message===null);
 if(!event||typeof event.event_id!=='string')return null;
 return {schema:'lion.exact-terminal-delivery-readback/v1',revision:CLOSE_REVISION,broker_status:broker.status,request_id:exact.request_id,question_digest:broker.question_digest,conversation_id:exact.conversation_id,binding_epoch:exact.binding_epoch,lane_id:exact.lane_id,request_message_id:exact.request_message_id,canonical_event_id:event.event_id,canonical_event_digest:hash(event),observed_at:consumer.now(),response_observed:false,external_generation_cancelled:'NOT_ASSERTED',replay_allowed:false,late_turn_policy:'ARCHIVAL_ONLY_NO_NEW_MISSION_EFFECT',authority_effect:'NONE'};
}
function applyTerminalClosure(consumer,id,entry,ledger,proof){
 const old=consumer.dispatchMap[id];
 consumer.dispatchMap[id]={...old,state:'ABANDONED_NO_RESPONSE',terminal_closure:proof,observed_at:consumer.now()};
 // Keep the original admitted send count and all native send evidence. Closing
 // an operator wait is neither a model answer nor a cancellation of generation.
 ledger[id]={...entry,state:'FINISHED',result:{...entry.result,state:'ABANDONED_NO_RESPONSE',terminal_closure:proof}};
}
function persistExactState(consumer,ledger,previousMap,{atomic=false}={}){
 try{
  const write=()=>{consumer._persist();consumer.store.setSetting(LEDGER_KEY,JSON.stringify(ledger))};
  if(typeof consumer.store.tx==='function')consumer.store.tx(write);
  else if(atomic)fail('EXACT_CLOSE_ATOMIC_STORE_REQUIRED');
  else write();
 }catch(error){consumer.dispatchMap=previousMap;throw error}
}
function closeResult(entry,state,closed,extra={}){
 return {schema:CLOSE_RESULT,...entry.exact,dispatch_digest:entry.dispatch_digest,state,closed,prior_external_send_count:entry.result.external_send_count,external_send_count:0,automatic_queue_dispatch:false,authority_effect:'NONE',recovery_revision:CLOSE_REVISION,...extra};
}
function readResult(entry,state,closed,extra={}){
 return {schema:READ_RESULT,...entry.exact,dispatch_digest:entry.dispatch_digest,state,closed,response_observed:state==='RESPONDED'&&closed,
  prior_external_send_count:entry.result.external_send_count,external_send_count:0,automatic_queue_dispatch:false,
  authority_effect:'NONE',readback_revision:READ_REVISION,...extra};
}
function readResponseGuard(broker){
 if(typeof broker.response_text==='string'&&createHash('sha256').update(broker.response_text).digest('hex')!==broker.response_digest)fail('EXACT_READ_RESPONSE_TEXT_DIGEST_MISMATCH');
}
function nativeSentEvidence(row,exact){
 return !!(row&&samePins(row.exact,exact,{consumerAlias:true})&&
  typeof row.bridge_id==='string'&&row.bridge_id&&row.bridge_id!=='sentinelx-mcp'&&
  typeof row.external_thread_ref==='string'&&row.external_thread_ref&&row.external_thread_ref!==row.turn_id&&
  /^turn_[A-Za-z0-9-]+$/.test(row.turn_id||'')&&/^[a-f0-9]{64}$/.test(row.turn_request_hash||'')&&
  /^[a-f0-9]{64}$/.test(row.actual_payload_bytes_digest||'')&&Number.isSafeInteger(row.dispatch_evidence_recorded_at)&&row.dispatch_evidence_recorded_at>0);
}
function readAdmission(entry,row,exact){
 if(!entry||entry.state!=='FINISHED'||entry.dispatch_digest!==hash(entry.exact)||!samePins(entry.exact,exact)||
  !Number.isSafeInteger(entry.admitted_at)||entry.result?.schema!==RESULT||!samePins(entry.result,exact)||
  entry.result.dispatch_digest!==entry.dispatch_digest||entry.result.external_send_count!==1||
  entry.result.authority_effect!=='NONE'||entry.result.automatic_queue_dispatch!==false||
  entry.result.consumer_enabled!==false||entry.result.send_budget!==1||!nativeSentEvidence(row,exact))return false;
 return knownSentAdmission(exact.request_id,entry,row)||
  (row.state==='RECONCILED'&&entry.result.state==='RECONCILED'&&/^[a-f0-9]{64}$/.test(row.response_digest||'')&&
   /^[a-f0-9]{64}$/.test(row.receipt_digest||'')&&row.response_digest===entry.result.response_digest&&row.receipt_digest===entry.result.receipt_digest)||
  (row.state==='ABANDONED_NO_RESPONSE'&&entry.result.state==='ABANDONED_NO_RESPONSE'&&
   /^[a-f0-9]{64}$/.test(row.terminal_closure?.canonical_event_digest||'')&&
   row.terminal_closure.canonical_event_digest===entry.result.terminal_closure?.canonical_event_digest);
}
function archivedEntry(consumer,id){
 const raw=consumer.store.setting(ARCHIVE_PREFIX+id);if(!raw)return null;
 let value;try{value=JSON.parse(raw)}catch{fail('EXACT_ARCHIVE_INVALID')}
 const entry=value?.entry,row=value?.dispatch_row;
 if(value?.schema!=='lion.exact-closed-dispatch-archive/v1'||value.request_id!==id||
  value.entry_digest!==hash(entry)||value.dispatch_row_digest!==hash(row)||
  !entry?.exact||entry.exact.request_id!==id||entry.result?.state!=='RECONCILED'||row?.state!=='RECONCILED'||
  !readAdmission(entry,row,entry.exact)||entry.result.response_digest!==row.response_digest||
  entry.result.receipt_digest!==row.receipt_digest)fail('EXACT_ARCHIVE_BINDING_OR_DIGEST_MISMATCH');
 return value;
}
function installScopedDispatch(Consumer){
 if(Consumer.prototype.dispatchExactOnce)fail('EXACT_EXTENSION_ALREADY_INSTALLED');
 installExactTurnLookup(Consumer);
 Consumer.prototype.closedExactDispatchHistory=function(id){return archivedEntry(this,id)};
 Consumer.prototype.exactLedgerCapacity=function(){
  const dispatch=Object.keys(load(this.store)).length,relay=Object.keys(loadRelayLedger(this)).length;
  return {schema:'lion.exact-journal-capacity/v1',revision:'COUPLED_CLOSED_HISTORY_V1',
   dispatch:{active:dispatch,limit:512},turn_relay:{active:relay,limit:512},
   maintenance_required:dispatch>=512||relay>=512,external_send_count:0,authority_effect:'NONE',
   qualification:'LOCAL_JOURNAL_CAPACITY_ONLY;NOT_SESSION_READINESS_OR_MODEL_RESULT'};
 };
 Consumer.prototype.exactDispatchBlockers=function({limit=16}={}){
  if(!Number.isSafeInteger(limit)||limit<1||limit>16)fail('EXACT_BLOCKER_LIMIT');
  const ledger=load(this.store),ids=new Set([...Object.entries(this.dispatchMap||{}).filter(([,row])=>row&&UNRESOLVED.has(row.state)).map(([id])=>id),...Object.entries(ledger).filter(([,entry])=>entry?.state==='ADMITTED').map(([id])=>id)]);
  return {blocker_count:ids.size,blockers:[...ids].slice(0,limit).map(id=>{const entry=ledger[id],row=this.dispatchMap?.[id],trusted=entry?.exact?.request_id===id&&entry.dispatch_digest===hash(entry.exact);return {request_id:id,state:row?.state||'ADMISSION_UNRESOLVED',admission_state:entry?.state||'NOT_ADMITTED',...(trusted?{...Object.fromEntries([...FIELDS,'synchronization_checkpoint_digest'].filter(key=>entry.exact[key]!==undefined).map(key=>[key,entry.exact[key]])),dispatch_digest:entry.dispatch_digest}:{}),recovery_eligible:knownSentAdmission(id,entry,row),recovery_revision:CLOSE_REVISION}}),blockers_truncated:ids.size>limit,recovery_revision:CLOSE_REVISION};
 };
 Consumer.prototype.archiveClosedExactLedger=function({limit=128}={}){
  if(!Number.isSafeInteger(limit)||limit<1||limit>128)fail('EXACT_ARCHIVE_LIMIT');
  if(this.enabled||this.running||this.inFlight?.size)fail('EXACT_ARCHIVE_REQUIRES_PAUSED_IDLE_CONSUMER');
  const raw=this.store.setting(LEDGER_KEY),relayRaw=this.store.setting(RELAY_KEY),
   mapRaw=this.store.setting('canonical_dispatch_map'),ledger=load(this.store),relay=loadRelayLedger(this),
   size=Object.keys(ledger).length,relaySize=Object.keys(relay).length;
  if(size<512&&relaySize<512)return {status:'EXACT_LEDGER_BELOW_LIMIT',archived:0,relay_archived:0,
   requests_archived:0,active:size,relay_active:relaySize,external_send_count:0,authority_effect:'NONE'};
  if(typeof this.store.tx!=='function')fail('EXACT_ARCHIVE_ATOMIC_STORE_REQUIRED');
  const candidates=[];
  for(const id of new Set([...Object.keys(ledger),...Object.keys(relay)])){
   const cold=archivedEntry(this,id),entry=ledger[id]||cold?.entry,row=this.dispatchMap?.[id];
   if(!entry?.exact||entry.exact.request_id!==id||entry.result?.state!=='RECONCILED'||row?.state!=='RECONCILED'||
    !readAdmission(entry,row,entry.exact)||entry.result.response_digest!==row.response_digest||
    entry.result.receipt_digest!==row.receipt_digest)continue;
   if(cold&&(cold.entry_digest!==hash(entry)||cold.dispatch_row_digest!==hash(row)))fail('EXACT_ARCHIVE_HISTORY_CONFLICT');
   const primary=cold||{schema:'lion.exact-closed-dispatch-archive/v1',request_id:id,
    entry_digest:hash(entry),dispatch_row_digest:hash(row),entry,dispatch_row:row,archived_at:this.now(),
    qualification:'IMMUTABLE_CLOSED_REQUEST_HISTORY;NOT_NEW_SEND_OR_MODEL_PROOF'};
   candidates.push({id,entry,primary,cold,dispatch:!!ledger[id],relay:!!relay[id]&&closedRelayMatches(relay[id],primary)});
  }
  // First relieve every full journal, then reduce toward the existing hot
  // target. Already archived primary history is reused, never rewritten.
  const chosen=[];let remaining=size,relayRemaining=relaySize;
  while(chosen.length<limit){
   const score=c=>(size>=512&&remaining>384&&c.dispatch?(remaining>=512?4:1):0)+
    (relaySize>=512&&relayRemaining>384&&c.relay?(relayRemaining>=512?4:1):0);
   candidates.sort((a,b)=>score(b)-score(a)||Number(a.dispatch)-Number(b.dispatch)||
    a.entry.admitted_at-b.entry.admitted_at||a.id.localeCompare(b.id));
   const next=candidates[0];if(!next||!score(next))break;
   candidates.shift();chosen.push(next);remaining-=Number(next.dispatch);relayRemaining-=Number(next.relay);
  }
  if(!chosen.length)return {status:'EXACT_CLOSED_HISTORY_NOT_AVAILABLE',archived:0,relay_archived:0,
   requests_archived:0,active:size,relay_active:relaySize,external_send_count:0,authority_effect:'NONE'};
  this.store.tx(()=>{
   if(this.store.setting(LEDGER_KEY)!==raw||this.store.setting(RELAY_KEY)!==relayRaw||
    this.store.setting('canonical_dispatch_map')!==mapRaw)fail('EXACT_ARCHIVE_LEDGER_CHANGED');
   for(const {id,primary,cold,dispatch,relay:removeRelay} of chosen){
    if(!cold)this.store.setSetting(ARCHIVE_PREFIX+id,JSON.stringify(primary));
    if(!archivedEntry(this,id))fail('EXACT_ARCHIVE_READBACK_REQUIRED');
    if(removeRelay){
     const old=archivedRelayRecord(this,id);
     if(old&&old.record_digest!==hash(relay[id]))fail('EXACT_RELAY_ARCHIVE_HISTORY_CONFLICT');
     if(!old)this.store.setSetting(RELAY_ARCHIVE_PREFIX+id,JSON.stringify(relayArchive(relay[id],primary,this.now())));
     if(!archivedRelayRecord(this,id))fail('EXACT_RELAY_ARCHIVE_READBACK_REQUIRED');
     delete relay[id];
    }
    if(dispatch)delete ledger[id];
   }
   if(remaining!==size)this.store.setSetting(LEDGER_KEY,JSON.stringify(ledger));
   if(relayRemaining!==relaySize)this.store.setSetting(RELAY_KEY,JSON.stringify(relay));
  });
  this.lastExactLedgerArchive={status:'EXACT_CLOSED_JOURNALS_ARCHIVED',revision:'COUPLED_CLOSED_HISTORY_V1',
   requests_archived:chosen.length,archived:size-remaining,relay_archived:relaySize-relayRemaining,
   active:Object.keys(ledger).length,relay_active:Object.keys(relay).length,external_send_count:0,authority_effect:'NONE'};
  return this.lastExactLedgerArchive;
 };
 Consumer.prototype.closeExactWaiting=async function(input){
  if(!input||typeof input!=='object'||Array.isArray(input)||input.schema!==CLOSE_PROTOCOL||!/^[a-f0-9]{64}$/.test(input.dispatch_digest||''))fail('EXACT_CLOSE_SCHEMA_OR_DIGEST');
  const {dispatch_digest,schema,...request}=input;
  const exact=validate({schema:PROTOCOL,...request},this.now()),pin=hash(exact);
  if(dispatch_digest!==pin)fail('EXACT_CLOSE_DISPATCH_DIGEST_MISMATCH');
  if(this.enabled||this.running||this.inFlight?.size)fail('EXACT_CLOSE_REQUIRES_PAUSED_IDLE_CONSUMER');
  const ledger=load(this.store),cold=ledger[exact.request_id]?null:archivedEntry(this,exact.request_id),
   entry=ledger[exact.request_id]||cold?.entry,row=this.dispatchMap?.[exact.request_id],previousMap={...this.dispatchMap};
  if(!entry||entry.dispatch_digest!==pin||entry.dispatch_digest!==hash(entry.exact)||!samePins(entry.exact,exact))fail('EXACT_CLOSE_ADMITTED_IDENTITY_REQUIRED');
  if(row?.state==='ABANDONED_NO_RESPONSE'&&entry.state==='FINISHED'&&entry.result?.state==='ABANDONED_NO_RESPONSE'&&entry.result.terminal_closure&&row.terminal_closure?.canonical_event_digest===entry.result.terminal_closure.canonical_event_digest)return closeResult(entry,'ABANDONED_NO_RESPONSE',true,{terminal_closure:entry.result.terminal_closure,idempotent:true});
  if(row?.state==='RECONCILED'&&entry.result?.state==='RECONCILED')return closeResult(entry,'RECONCILED',true,{response_digest:entry.result.response_digest,receipt_digest:entry.result.receipt_digest,idempotent:true});
  if(!knownSentAdmission(exact.request_id,entry,row))fail('EXACT_CLOSE_CONFIRMED_SENT_ADMISSION_REQUIRED');
  this.running=true;
  try{
   let broker=await this.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(exact.request_id));
   brokerIdentity(broker,exact);
   if(!TERMINAL_NO_RESPONSE.has(broker.status)&&broker.status!=='RESPONDED'){
    if(!CANCELLABLE.has(broker.status))fail('EXACT_CLOSE_BROKER_STATE_NOT_CANCELLABLE');
    validate({schema:PROTOCOL,...request},this.now());
    // Only the explicit authenticated close-wait action may invoke cancellation.
    // A timed-out POST never proves cancellation; the next action reads first.
    await this.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(exact.request_id)+'/cancel','POST',{});
    broker=await this.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(exact.request_id));
    brokerIdentity(broker,exact);
   }
   if(broker.status==='RESPONDED'){
    applyReceipt(this,exact.request_id,entry,ledger,broker);persistExactState(this,ledger,previousMap,{atomic:true});
    return closeResult(ledger[exact.request_id],'RECONCILED',true,{response_digest:broker.response_digest,receipt_digest:broker.receipt_digest});
   }
   if(!TERMINAL_NO_RESPONSE.has(broker.status))fail('EXACT_CLOSE_OWNER_TERMINAL_READBACK_REQUIRED');
   let proof=null;try{proof=await terminalDeliveryProof(this,exact,broker)}catch{}
   if(!proof)return closeResult(entry,'WAITING_CANONICAL_TERMINAL_READBACK',false,{terminal_closure:{broker_status:broker.status,canonical_delivery:'NOT_OBSERVED',replay_allowed:false}});
   applyTerminalClosure(this,exact.request_id,entry,ledger,proof);persistExactState(this,ledger,previousMap,{atomic:true});
   return closeResult(ledger[exact.request_id],'ABANDONED_NO_RESPONSE',true,{terminal_closure:proof});
  }finally{this.running=false;this.enabled=false}
 };
 Consumer.prototype.readExactWaiting=async function(input){
  if(!input||typeof input!=='object'||Array.isArray(input)||input.schema!==READ_PROTOCOL||!/^[a-f0-9]{64}$/.test(input.dispatch_digest||''))fail('EXACT_READ_SCHEMA_OR_DIGEST');
  const {dispatch_digest,schema,...request}=input;
  const exact=validate({schema:PROTOCOL,...request},this.now()),pin=hash(exact);
  if(dispatch_digest!==pin)fail('EXACT_READ_DISPATCH_DIGEST_MISMATCH');
  if(this.enabled||this.running||this.inFlight?.size)fail('EXACT_READ_REQUIRES_PAUSED_IDLE_CONSUMER');
  const ledger=load(this.store),cold=ledger[exact.request_id]?null:archivedEntry(this,exact.request_id),
   entry=ledger[exact.request_id]||cold?.entry,row=this.dispatchMap?.[exact.request_id],previousMap={...this.dispatchMap};
  if(!readAdmission(entry,row,exact))fail('EXACT_READ_CONFIRMED_SENT_ADMISSION_REQUIRED');
  this.running=true;
  try{
   // Read this exact MC owner before consulting ingress. A durable owner
   // receipt can settle an interrupted local projection without another relay.
   let broker=await this.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(exact.request_id));
   brokerIdentity(broker,exact);
   if(broker.status==='RESPONDED'){
    readResponseGuard(broker);
    if(cold){
     if(broker.response_digest!==entry.result.response_digest||broker.receipt_digest!==entry.result.receipt_digest)
      fail('EXACT_ARCHIVE_REMOTE_RECEIPT_CHANGED');
     return readResult(entry,'RESPONDED',true,{response_digest:broker.response_digest,receipt_digest:broker.receipt_digest,
      owner_status:broker.status,history_source:'IMMUTABLE_CLOSED_ARCHIVE'});
    }
    applyReceipt(this,exact.request_id,entry,ledger,broker);persistExactState(this,ledger,previousMap,{atomic:true});
    return readResult(ledger[exact.request_id],'RESPONDED',true,{response_digest:broker.response_digest,receipt_digest:broker.receipt_digest,owner_status:broker.status});
   }
   if(TERMINAL_NO_RESPONSE.has(broker.status)){
    const proof=await terminalDeliveryProof(this,exact,broker);
    if(!proof)return readResult(entry,'TERMINAL_NO_RESPONSE',false,{owner_status:broker.status,reason:'WAITING_CANONICAL_TERMINAL_READBACK'});
    applyTerminalClosure(this,exact.request_id,entry,ledger,proof);persistExactState(this,ledger,previousMap,{atomic:true});
    return readResult(ledger[exact.request_id],'TERMINAL_NO_RESPONSE',true,{owner_status:broker.status,terminal_closure:proof});
   }
   // A closed local projection cannot be reopened by a contradictory owner
   // state, and no foreign/unknown owner status may acquire a response claim.
   if(!knownSentAdmission(exact.request_id,entry,row))fail('EXACT_READ_CLOSED_OWNER_STATE_MISMATCH');
   validate({schema:PROTOCOL,...request},this.now());
   const result=await reconcileExactRequest(this,entry.exact);
   this.lastExactResponseRelay={request_id:exact.request_id,...result};
   if(result?.status==='RESPONDED'){
    broker=await this.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(exact.request_id));
    brokerIdentity(broker,exact);
    if(broker.status!=='RESPONDED'||result.request_id!==exact.request_id||result.authority_effect!=='NONE'||
     broker.response_digest!==result.response_digest||broker.receipt_digest!==result.receipt_digest)fail('EXACT_READ_RESPONSE_RECEIPT_MISMATCH');
    readResponseGuard(broker);
    applyReceipt(this,exact.request_id,entry,ledger,broker);persistExactState(this,ledger,previousMap,{atomic:true});
    return readResult(ledger[exact.request_id],'RESPONDED',true,{response_digest:broker.response_digest,receipt_digest:broker.receipt_digest,owner_status:broker.status});
   }
   const state=['WAITING_TURN_COMPLETION','WAITING_EXISTING_CLAIM','RESPONSE_OUTCOME_UNKNOWN'].includes(result?.status)?result.status:'READBACK_UNKNOWN';
   const session_observation=await observeExactResponseSession(this,row,exact.request_id);
   return readResult(entry,state,false,{owner_status:result?.status||'NOT_OBSERVED',
    ...(result?.turn_status?{turn_status:result.turn_status,turn_observed_at:result.turn_observed_at}:{}),
    ...(result?.reason?{reason:result.reason}:{}),session_observation});
  }catch(error){
   const reason=/^[A-Z][A-Z_0-9]{0,127}$/.test(error?.message||'')?error.message:'EXACT_READ_OWNER_UNAVAILABLE';
   this.lastExactResponseRelay={request_id:exact.request_id,status:'READBACK_UNKNOWN',error:reason};
   return readResult(entry,'READBACK_UNKNOWN',false,{error:reason,reason});
  }finally{this.running=false;this.enabled=false}
 };
 Consumer.prototype.reconcileExactResponsesOnly=async function({limit=4}={}){
  if(!Number.isSafeInteger(limit)||limit<1||limit>4)fail('EXACT_RESPONSE_RECONCILIATION_LIMIT');
  if(this.enabled||this.running)return {status:'BUSY_OR_NOT_PAUSED',checked:0,responded:0,external_send_count:0};
  const ledger=load(this.store);
  const rows=Object.entries(ledger).filter(([id,entry])=>entry&&['ADMITTED','FINISHED'].includes(entry.state)&&entry.exact&&entry.exact.request_id===id&&entry.dispatch_digest===hash(entry.exact)&&Number.isSafeInteger(entry.admitted_at)&&this.dispatchMap?.[id]&&UNRESOLVED.has(this.dispatchMap[id].state));
  const report={status:'EXACT_ADMITTED_RESULT_RECONCILIATION',checked:0,responded:0,pending:0,errors:0,external_send_count:0,authority_effect:'NONE'};
  this.running=true;
  try{
   for(const [id,entry] of rows.slice(0,limit)){
    report.checked++;
    try{
     const result=await reconcileExactRequest(this,entry.exact);
     this.lastExactResponseRelay={request_id:id,...result};
     if(result?.status==='RESPONDED'){
      const old=this.dispatchMap[id];
      if(result.request_id!==id||result.authority_effect!=='NONE'||!/^[a-f0-9]{64}$/.test(result.response_digest||'')||!/^[a-f0-9]{64}$/.test(result.receipt_digest||'')||(old.response_digest&&old.response_digest!==result.response_digest)||(old.receipt_digest&&old.receipt_digest!==result.receipt_digest))fail('EXACT_RESPONSE_RECONCILIATION_RECEIPT_MISMATCH');
      // The helper has read back the exact remote receipt. Release only this
      // local send gate, without waiting for a UI GET or writing upstream again.
      this.dispatchMap[id]={...old,state:'RECONCILED',response_digest:result.response_digest,receipt_digest:result.receipt_digest,receipt_reconciliation:'EXACT_ADMITTED_COMPLETED_TURN_RECEIPT_NO_RESEND',observed_at:this.now()};
      const previous=entry.result||{schema:RESULT,...entry.exact,dispatch_digest:entry.dispatch_digest,external_send_count:'UNKNOWN',send_budget:1,consumer_enabled:false,automatic_queue_dispatch:false,authority_effect:'NONE',reply_effect:'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT',idempotent:false};
      ledger[id]={...entry,state:'FINISHED',result:{...previous,state:'RECONCILED',response_digest:result.response_digest,receipt_digest:result.receipt_digest}};
      this._persist();this.store.setSetting(LEDGER_KEY,JSON.stringify(ledger));
      report.responded++;
     }else report.pending++;
    }catch(error){
     report.errors++;
     this.lastExactResponseRelay={request_id:id,status:'RECONCILIATION_BLOCKED',error:/^[A-Z_0-9]+$/.test(error?.message||'')?error.message:'EXACT_RESPONSE_RECONCILIATION_FAILED'};
    }
   }
   return report;
  }finally{this.running=false}
 };
 Consumer.prototype.reconcileExactReceiptsOnly=async function({limit=16}={}){
  if(!Number.isSafeInteger(limit)||limit<1||limit>16)fail('EXACT_RECONCILIATION_LIMIT');
  if(this.enabled||this.running)return {status:'BUSY_OR_NOT_PAUSED',checked:0,verified:0,external_send_count:0};
  this.lastPreclickRecovery=require('./preclick-recovery.cjs').reconcileReviewedPreclick(this);
  const ledger=load(this.store);
  const previousMap={...this.dispatchMap};
  const rows=Object.entries(ledger).filter(([id,entry])=>entry&&entry.exact&&((this.dispatchMap?.[id]&&UNRESOLVED.has(this.dispatchMap[id].state))||entry.state==='ADMITTED'));
  this.running=true;
  const report={status:'RECEIPT_READBACK_ONLY',checked:0,verified:0,pending:0,errors:0,external_send_count:0,read_model_effect:'LOCAL_EXACT_RECEIPT_RECONCILIATION_ONLY'};
  try{
   for(const [id,entry] of rows.slice(0,limit)){
    report.checked++;
    let broker;
    try{broker=await this.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(id))}catch{report.errors++;continue}
    if(TERMINAL_NO_RESPONSE.has(broker?.status)&&knownSentAdmission(id,entry,this.dispatchMap?.[id])){
     try{
      brokerIdentity(broker,entry.exact);
      const proof=await terminalDeliveryProof(this,entry.exact,broker);
      if(proof){applyTerminalClosure(this,id,entry,ledger,proof);report.verified++;report.terminal_closed=(report.terminal_closed||0)+1}else report.pending++;
     }catch{report.errors++}
     continue;
    }
    if(broker?.status!=='RESPONDED'){report.pending++;continue}
    const old=this.dispatchMap?.[id]||{};
    if(broker.request_id!==id||broker.authority_effect!=='NONE'||broker.question_digest!==entry.exact.projection_digest||!/^[a-f0-9]{64}$/.test(broker.response_digest||'')||!/^[a-f0-9]{64}$/.test(broker.receipt_digest||'')||(old.response_digest&&old.response_digest!==broker.response_digest)||(old.receipt_digest&&old.receipt_digest!==broker.receipt_digest)){
     report.errors++;continue;
    }
    this.dispatchMap[id]={...old,state:'RECONCILED',response_digest:broker.response_digest,receipt_digest:broker.receipt_digest,receipt_reconciliation:'EXACT_ADMITTED_REQUEST_READBACK_NO_SEND',observed_at:this.now()};
    const result=entry.result||{schema:RESULT,...entry.exact,dispatch_digest:entry.dispatch_digest,external_send_count:'UNKNOWN',send_budget:1,consumer_enabled:false,automatic_queue_dispatch:false,authority_effect:'NONE',reply_effect:'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT',idempotent:false};
    ledger[id]={...entry,state:'FINISHED',result:{...result,state:'RECONCILED',response_digest:broker.response_digest,receipt_digest:broker.receipt_digest}};
    report.verified++;
   }
   if(report.verified)persistExactState(this,ledger,previousMap,{atomic:!!report.terminal_closed});
   return report;
  }finally{this.running=false}
 };
 Consumer.prototype.dispatchExactOnce=async function(input){
  const exact=validate(input,this.now());
  const pin=hash(exact);
  if(this.enabled||this.running)fail('EXACT_REQUIRES_PAUSED_EXCLUSIVE_CONSUMER');
  await this.reconcileExactReceiptsOnly();
  if(this.enabled||this.running)fail('EXACT_REQUIRES_PAUSED_EXCLUSIVE_CONSUMER');
  this.archiveClosedExactLedger();
  const ledger=load(this.store),prior=ledger[exact.request_id]||archivedEntry(this,exact.request_id)?.entry;
  if(prior){
   if(prior.dispatch_digest!==pin)fail('EXACT_REPLAY_PIN_MISMATCH');
   if(prior.result)return {...prior.result,idempotent:true};
   return {schema:RESULT,...exact,dispatch_digest:pin,state:'OPERATOR_REQUIRED',error:'EXACT_PRIOR_ATTEMPT_REQUIRES_READBACK',idempotent:true,external_send_count:'UNKNOWN',send_budget:1,consumer_enabled:false,automatic_queue_dispatch:false,authority_effect:'NONE',reply_effect:'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT'};
  }
  if(Object.keys(ledger).length>=512)fail('EXACT_LEDGER_BUDGET_REQUIRES_OPERATOR');
  if(Object.values(ledger).some(v=>v?.state==='ADMITTED'))fail('EXACT_UNRESOLVED_ADMISSION_REQUIRES_READBACK');
  if(Object.values(this.dispatchMap||{}).some(v=>v&&UNRESOLVED.has(v.state)))fail('EXACT_UNRESOLVED_SEND_REQUIRES_READBACK');
  if(this.dispatchMap?.[exact.request_id])fail('EXACT_EXISTING_DISPATCH_REQUIRES_READBACK');
  this.running=true;
  try{
   const pending=await this.panel('/api/conversations/saas/pending?limit=128');
   if(!Array.isArray(pending.candidates)||pending.candidates.length>128)fail('EXACT_BOUNDED_CANDIDATES_REQUIRED');
   const matches=pending.candidates.filter(v=>v&&FIELDS.every(k=>v[k]===exact[k])&&(v.synchronization_checkpoint_digest||null)===(exact.synchronization_checkpoint_digest||null));
   if(matches.length!==1)fail('EXACT_REQUEST_NOT_UNIQUELY_IN_BOUNDED_CANDIDATES');
   if(this.conversationFilter&&this.conversationFilter!==exact.conversation_id)fail('EXACT_PROCESS_CONVERSATION_FILTER_MISMATCH');
   const broker=await this.mc('/api/v3/saas-broker/requests/'+encodeURIComponent(exact.request_id));
   if(broker?.status==='RESPONDED')fail('EXACT_ALREADY_RESPONDED_REQUIRES_READBACK');
   // The producer admits only this already selected operator request. It
   // validates its canonical projection before any ingress turn creation and
   // retains creation uncertainty in its own durable journal. A gap here does
   // not consume this request's single browser-send admission.
   try{
    // Bridge creation uses the current canonical binding snapshot, which is
    // distinct from the frozen USER-message context carried by dispatch pins.
    if(typeof matches[0].binding_context_digest!=='string'||! /^[a-f0-9]{64}$/.test(matches[0].binding_context_digest))fail('EXACT_BINDING_CONTEXT_DIGEST_REQUIRED');
    const turn=await ensureExactTurn(this,matches[0],broker);
    if(!turn||turn.status!=='PENDING')fail('EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED');
    this._validate(matches[0],turn,broker);
    // UI readiness is an observation before durable send admission. A slow
    // final ChatGPT turn must not consume the next request's single click.
    if(typeof this.browser?.navigateExact==='function'){
     const conversation=await this.panel('/api/conversations/'+encodeURIComponent(exact.conversation_id));
     if(conversation.state==='FROZEN'||conversation.current_binding?.binding_epoch!==exact.binding_epoch)
      fail('EXACT_BROWSER_CONVERSATION_NOT_READY_NO_ATTEMPT_ADMITTED');
     const bridge=this._bridgeFor(conversation);
     const rotate=JSON.parse(this.store.setting('canonical_force_new_bridge')||'{}')[exact.conversation_id]===true;
     if(bridge&&!rotate)await this.browser.navigateExact(this._conversationUrl(bridge),{deadline:Date.parse(input.expires_at)});
    }
    validate(input,this.now());
   }catch(error){throw new ExactPreDispatchError(exact,error)}
   // Durable admission consumes this request's single attempt before any send.
   ledger[exact.request_id]={dispatch_digest:pin,exact,admitted_at:this.now(),state:'ADMITTED'};
   this.store.setSetting(LEDGER_KEY,JSON.stringify(ledger));
   this.exactDispatchDeadline=Date.parse(input.expires_at);
   let error=null;
   try{await this._dispatch(matches[0])}
   catch(e){error=/^[A-Z_0-9]+$/.test(e?.message||'')?e.message:'EXACT_DISPATCH_FAILED_REQUIRES_READBACK'}
   const entry=this.dispatchMap?.[exact.request_id];
   const state=entry?.state||this.state||'OPERATOR_REQUIRED';
   const sends=entry&&['SEND_COMMITTED','BOUND_SENT','RESULT_OBSERVED'].includes(entry.state)?1:entry&&['PROVISIONING','DISPATCHING','SEND_UNKNOWN'].includes(entry.state)?'UNKNOWN':0;
   const result={schema:RESULT,...exact,dispatch_digest:pin,state,...(Number.isSafeInteger(entry?.sent_at)?{sent_at:new Date(entry.sent_at).toISOString()}:{}),external_send_count:sends,send_budget:1,consumer_enabled:false,automatic_queue_dispatch:false,authority_effect:'NONE',reply_effect:'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT',idempotent:false,...(entry?.readiness?{readiness:entry.readiness}:{}),...(error?{error}: {})};
   ledger[exact.request_id]={...ledger[exact.request_id],state:'FINISHED',result};
   this.store.setSetting(LEDGER_KEY,JSON.stringify(ledger));
   return result;
  }finally{this.running=false;this.enabled=false;this.exactDispatchDeadline=null}
 };
}
module.exports={installScopedDispatch,PROTOCOL,RESULT,CLOSE_PROTOCOL,CLOSE_RESULT,CLOSE_REVISION,READ_PROTOCOL,READ_RESULT,READ_REVISION,FIELDS,UNRESOLVED,LEDGER_KEY,ARCHIVE_PREFIX,validate,ExactPreDispatchError};
