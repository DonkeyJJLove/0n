'use strict';
// Request-scoped, read-only lookup. Never consumes a turn or enables a queue.
const REVISION='EXACT_REQUEST_TURN_RESOLUTION_V2';
const MAX_PAGES=32,MAX_EVENTS=16384,MAX_MILLISECONDS=10000;
const SHA=/^[a-f0-9]{64}$/,TURN=/^turn_[A-Za-z0-9-]+$/;
const fail=part=>{throw Error('EXACT_TURN_LOOKUP_'+part+'_NO_ATTEMPT_ADMITTED')};
function verifyTurn(turn,requestId,mapped){
 if(!turn||typeof turn!=='object'||Array.isArray(turn)||!TURN.test(turn.turn_id||'')
  ||turn.turn_id!==mapped.turn_id||!SHA.test(turn.request_hash||'')
  ||turn.command_id!=='MC-'+requestId||turn.parent_event_id!=='saas_request:'+requestId
  ||turn.thread_id!==null||(turn.session_id!==null&&turn.session_id!=='CHATGPT-SAAS')
  ||typeof turn.input!=='string'||!turn.input||typeof turn.status!=='string'
  ||(mapped.request_hash&&mapped.request_hash!==turn.request_hash))fail('IDENTITY_MISMATCH');
 // The actual public ingress GET deliberately omits private metadata. If a
 // compatible endpoint includes it, it must agree; absence is not a failure.
 if(turn.metadata!==undefined&&(turn.metadata===null||typeof turn.metadata!=='object'
  ||Array.isArray(turn.metadata)||turn.metadata.broker_request_id!==requestId))fail('IDENTITY_MISMATCH');
 return turn;
}
function installExactTurnLookup(Consumer){
 Consumer.prototype._turnFor=async function(requestId){
  if(typeof requestId!=='string'||!/^saas-[A-Za-z0-9-]+$/.test(requestId))fail('REQUEST_ID');
  if(typeof this.ingress!=='function')fail('INGRESS_UNAVAILABLE');
  this.turnMap=this.turnMap||{};
  let mapped=this.turnMap[requestId];
  if(mapped){
   const turn=verifyTurn((await this.ingress('/v1/turns/'+encodeURIComponent(mapped.turn_id))).turn,requestId,mapped);
   this.lastExactTurnLookup={revision:REVISION,request_id:requestId,status:'CACHE_BOUND',turn_id:turn.turn_id,pages:0,events:0};
   return turn;
  }
  const started=Date.now(),matches=new Map();let cursor=0,total=0,pages=0,complete=false,nonincreasing=0;
  const report=()=>({revision:REVISION,request_id:requestId,pages,events:total,last_sequence:cursor,nonincreasing_events:nonincreasing});
  const reject=part=>{this.lastExactTurnLookup={...report(),status:'BLOCKED',error:'EXACT_TURN_LOOKUP_'+part+'_NO_ATTEMPT_ADMITTED'};fail(part)};
  for(;pages<MAX_PAGES;){
   if(Date.now()-started>MAX_MILLISECONDS)reject('BUDGET_EXHAUSTED');
   const batch=await this.ingress('/v1/events?after='+cursor);pages++;
   if(Date.now()-started>MAX_MILLISECONDS)reject('BUDGET_EXHAUSTED');
   if(!batch||!Array.isArray(batch.events)||(batch.after!==undefined&&batch.after!==cursor))reject('INVALID_RESPONSE');
   total+=batch.events.length;
   if(total>MAX_EVENTS)reject('BUDGET_EXHAUSTED');
   if(batch.events.length===0){complete=true;break}
   let previous=cursor,maximum=cursor;
   for(const event of batch.events){
    // The deployed ingress reads its append log without sorting. Its restart
    // counter is restored from turn records, so historical event sequences can
    // overlap. Every row must pass the requested after filter, but ordering
    // within a returned page is not part of that public contract.
    if(!event||!Number.isSafeInteger(event.seq)||event.seq<=cursor)reject('NONADVANCING_SEQUENCE');
    if(event.seq<=previous)nonincreasing++;
    previous=event.seq;
    maximum=Math.max(maximum,event.seq);
    if(event.type!=='turn.pending'||event.data?.command_id!=='MC-'+requestId)continue;
    if(!TURN.test(event.data?.turn_id||''))reject('INVALID_RESPONSE');
    const old=matches.get(event.data.turn_id);
    if(old&&old.seq!==event.seq)reject('DUPLICATE');
    matches.set(event.data.turn_id,{turn_id:event.data.turn_id,seq:event.seq});
    if(matches.size>1)reject('DUPLICATE');
   }
   cursor=maximum;
  }
  if(!complete)reject('BUDGET_EXHAUSTED');
  this.lastExactTurnLookup={...report(),status:matches.size?'FOUND':'ABSENT'};
  if(matches.size===0)return null;
  mapped=matches.values().next().value;
  const turn=verifyTurn((await this.ingress('/v1/turns/'+encodeURIComponent(mapped.turn_id))).turn,requestId,mapped);
  this.turnMap[requestId]={...mapped,request_hash:turn.request_hash,parent_event_id:turn.parent_event_id};
  this._persist();
  this.lastExactTurnLookup.turn_id=turn.turn_id;
  return turn;
 };
}
module.exports={installExactTurnLookup,verifyTurn,REVISION,MAX_PAGES,MAX_EVENTS,MAX_MILLISECONDS};
