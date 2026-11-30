'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {waitAndClickOnce,installSendEvidence}=require('./send-once.cjs');
const {reconcileReviewedPreclick}=require('./preclick-recovery.cjs');
const incident=require('./reviewed-preclick-incident.json');
class Browser{
 constructor(behavior){this.contents={executeJavaScriptInIsolatedWorld:async(_w,[{code}])=>behavior(code)};this._sleep=async()=>{}}
 async send(admitted=()=>true,options){return waitAndClickOnce(this,'READY','CLICK',admitted,options)}
 async sendToConversation(...args){return this.send(...args)}
 async createProjectConversationWithPrompt(...args){return this.send(...args)}
}
installSendEvidence(Browser);
test('delayed send readiness is polled without clicking, then precisely one click',async()=>{
 let polls=0,clicks=0;const b=new Browser(code=>code==='READY'?++polls>=4:(clicks++,true));
 await b.send();assert.equal(polls,4);assert.equal(clicks,1);assert.equal(b.sendEvidence.phase,'CLICK_COMMITTED');
});
test('disabled button exhausts readiness budget with proven zero send',async()=>{
 let clicks=0;const b=new Browser(code=>code==='READY'?false:(clicks++,true));
 await assert.rejects(b.send(()=>true,{timeout:0}),e=>e.message==='SEND_BUTTON_NOT_READY_NO_SEND'&&e.no_send_attempt===true&&e.external_send_count===0);
 assert.equal(clicks,0);
});
test('click acknowledgement loss never retries or classifies as no-send',async()=>{
 let clicks=0;const b=new Browser(code=>{if(code==='READY')return true;clicks++;throw Error('ACK_LOST')});
 await assert.rejects(b.sendToConversation(),e=>e.message==='ACK_LOST'&&e.no_send_attempt!==true);assert.equal(clicks,1);
});
test('guard can refuse between readiness and click without an external send',async()=>{
 const b=new Browser(code=>code==='READY');await assert.rejects(b.send(),e=>e.no_send_attempt===true&&e.external_send_count===0);assert.equal(b.sendEvidence.phase,'NO_CLICK');
});
test('revoked admission before click cannot send',async()=>{
 let admitted=0,clicks=0;const b=new Browser(code=>code==='READY'?true:(clicks++,true));
 await assert.rejects(b.send(()=>++admitted===1),e=>e.no_send_attempt===true);assert.equal(clicks,0);
});
function recovery(row=incident.dispatch,entry=incident.ledger){
 const settings={canonical_exact_dispatch_once_v1:JSON.stringify({[incident.request_id]:entry})};
 const c={enabled:false,running:false,dispatchMap:{[incident.request_id]:structuredClone(row)},now:()=>123,store:{setting:k=>settings[k],setSetting:(k,v)=>settings[k]=v},_persist(){settings.canonical_dispatch_map=JSON.stringify(this.dispatchMap)}};
 return {c,settings};
}
test('only reviewed exact legacy incident releases gate; admission stays consumed',()=>{
 const {c,settings}=recovery();const report=reconcileReviewedPreclick(c);assert.equal(report.recovered,1);
 const row=c.dispatchMap[incident.request_id];assert.equal(row.state,'NO_SEND');assert.equal(row.preclick_recovery.replay_allowed,false);
 const ledger=JSON.parse(settings.canonical_exact_dispatch_once_v1)[incident.request_id];assert.equal(ledger.state,'FINISHED');assert.equal(ledger.result.external_send_count,0);
 assert.deepEqual(ledger.exact,incident.ledger.exact);assert.equal(reconcileReviewedPreclick(c).status,'ALREADY_RECONCILED');
});
test('modified legacy incident and arbitrary uncertain sends remain unresolved',()=>{
 for(const row of [{...incident.dispatch,error:'ACK_LOST'},{...incident.dispatch,sent_at:99},{...incident.dispatch,turn_id:'another'}, {...incident.dispatch,observed_at:incident.dispatch.observed_at+1}]){
  const {c}=recovery(row);assert.equal(reconcileReviewedPreclick(c).recovered,0);assert.equal(c.dispatchMap[incident.request_id].state,'SEND_UNKNOWN');
 }
 const {c}=recovery();c.running=true;assert.equal(reconcileReviewedPreclick(c).recovered,0);
});
