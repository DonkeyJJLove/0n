'use strict';
const incident=require('./reviewed-preclick-incident.json');
const {createHash}=require('node:crypto');
const canonical=x=>JSON.stringify(x&&typeof x==='object'?Array.isArray(x)?x.map(y=>JSON.parse(canonical(y))):Object.fromEntries(Object.keys(x).sort().map(k=>[k,JSON.parse(canonical(x[k]))])):x);
const hash=x=>createHash('sha256').update(canonical(x)).digest('hex');
// Reviewed incident, not a heuristic over arbitrary SEND_UNKNOWN rows. Retain
// the entire original event and consumed admission; never finish the remote turn.
function reconcileReviewedPreclick(consumer){
 if(consumer.enabled||consumer.running)return {status:'BUSY',recovered:0};
 const id=incident.request_id,row=consumer.dispatchMap?.[id];
 let ledger;try{ledger=JSON.parse(consumer.store.setting('canonical_exact_dispatch_once_v1')||'{}')}catch{return {status:'LEDGER_INVALID',recovered:0}}
 const entry=ledger[id];
 if(!row||!entry)return {status:'INCIDENT_ABSENT',recovered:0};
 if(row.preclick_recovery?.incident_digest===hash(incident))return {status:'ALREADY_RECONCILED',recovered:0};
 if(hash(row)!==hash(incident.dispatch)||hash(entry)!==hash(incident.ledger))return {status:'INCIDENT_CHANGED_REQUIRES_READBACK',recovered:0};
 const proof={schema:incident.schema,incident_digest:hash(incident),source_browser_sha256:incident.source_browser_sha256,source_consumer_sha256:incident.source_consumer_sha256,original_state:row.state,original_error:row.error,external_send_count:0,replay_allowed:false};
 consumer.dispatchMap[id]={...row,state:'NO_SEND',preclick_recovery:proof,observed_at:consumer.now()};
 // Persist map first: a crash leaves the old FINISHED ledger admission in
// place, which still refuses replay. Neither ordering can admit another send of id.
 consumer._persist();
 ledger[id]={...entry,state:'FINISHED',result:{...entry.result,state:'NO_SEND',external_send_count:0,error:'REVIEWED_LEGACY_PRECLICK_REFUSAL',preclick_recovery:proof}};
 consumer.store.setSetting('canonical_exact_dispatch_once_v1',JSON.stringify(ledger));
 return {status:'REVIEWED_PRECLICK_RECONCILED_NO_REPLAY',recovered:1,external_send_count:0,authority_effect:'NONE'};
}
module.exports={reconcileReviewedPreclick};
