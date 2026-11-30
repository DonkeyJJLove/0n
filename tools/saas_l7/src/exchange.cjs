'use strict';
// Main-process only. Provider/UI observations enter through a pinned adapter;
// renderer pages and models never receive a reference to this object.
const {DatabaseSync}=require('node:sqlite');
const {createHash}=require('node:crypto');
const digest=x=>createHash('sha256').update(typeof x==='string'?x:JSON.stringify(x)).digest('hex');
const copy=x=>JSON.parse(JSON.stringify(x));
const assert=(x,c)=>{if(!x)throw Error(c)};
const PIN_FIELDS=['conversation_id','binding_epoch','lane_id','request_message_id','correlation_id','causation_id','context_digest','shared_context_digest','projection_digest','binding_context_digest'];
function pins(p){
 assert(p&&typeof p==='object','PINS_REQUIRED');
 for(const k of PIN_FIELDS)assert(k==='binding_epoch'?Number.isSafeInteger(p[k])&&p[k]>0:typeof p[k]==='string'&&p[k].length>0,'PIN_REQUIRED_'+k);
 for(const k of PIN_FIELDS.filter(k=>k.endsWith('digest')))assert(/^[a-f0-9]{64}$/.test(p[k]),'INVALID_DIGEST_'+k);
 return Object.fromEntries(PIN_FIELDS.map(k=>[k,p[k]]));
}
class Exchanges{
 constructor(file){
  this.db=new DatabaseSync(file);this.db.exec('PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;');
  this.db.exec(`CREATE TABLE IF NOT EXISTS l7_exchange(id TEXT PRIMARY KEY, identity_digest TEXT NOT NULL, session_key TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, body TEXT NOT NULL);
   CREATE UNIQUE INDEX IF NOT EXISTS l7_exclusive_session ON l7_exchange(session_key) WHERE active=1;
   CREATE TABLE IF NOT EXISTS l7_event(seq INTEGER PRIMARY KEY, exchange_id TEXT NOT NULL, state TEXT NOT NULL, observed_at TEXT NOT NULL);`);
 }
 close(){this.db.close()}
 get(id){const r=this.db.prepare('SELECT body FROM l7_exchange WHERE id=?').get(id);return r?JSON.parse(r.body):null}
 save(r,active=true){
  this.db.prepare('UPDATE l7_exchange SET active=?,body=? WHERE id=?').run(active?1:0,JSON.stringify(r),r.id);
  this.db.prepare('INSERT INTO l7_event(exchange_id,state,observed_at) VALUES(?,?,?)').run(r.id,r.transport,new Date().toISOString());
 }
 tx(fn){this.db.exec('BEGIN IMMEDIATE');try{const r=fn();this.db.exec('COMMIT');return r}catch(e){this.db.exec('ROLLBACK');throw e}}
 admit(input){
  assert(/^[A-Za-z0-9._:-]{1,192}$/.test(input.id||''),'EXCHANGE_ID_REQUIRED');
  const p=pins(input.pins);assert(typeof input.payload==='string'&&input.payload.length>0,'PAYLOAD_REQUIRED');
  assert(input.payload.length<=1000000,'PAYLOAD_BUDGET');
  const s=input.session;
  for(const k of ['owner_ref','account_scope_ref','partition_ref','instance_ref','adapter_revision','profile_digest'])assert(typeof s?.[k]==='string'&&s[k],'SESSION_PIN_REQUIRED_'+k);
  const project=new URL(input.project_url);assert(project.origin==='https://chatgpt.com'&&!project.search&&!project.hash&&!project.username&&!project.password&&/^\/g\/g-p-[A-Za-z0-9-]+\/project\/?$/.test(project.pathname),'PROJECT_REQUIRED');
  const target=input.target||{mode:'CREATE'};
  assert(['CREATE','REUSE'].includes(target.mode),'TARGET_MODE_REQUIRED');
  if(target.mode==='REUSE'){
   assert(typeof target.external_thread_ref==='string'&&target.external_thread_ref&&typeof target.bridge_id==='string'&&target.bridge_id,'EXACT_BRIDGE_REQUIRED');
  }
  const identity={id:input.id,pins:p,session:copy(s),project_url:project.href,target:copy(target),actual_payload_bytes_digest:digest(input.payload),response_transport:'SENTINELX_MCP',turn_id:input.turn_id,turn_request_hash:input.turn_request_hash};
  assert(typeof identity.turn_id==='string'&&identity.turn_id&&/^[a-f0-9]{64}$/.test(identity.turn_request_hash||''),'EXACT_TURN_REQUIRED');
  const h=digest(identity),key=digest([s.owner_ref,s.account_scope_ref,s.partition_ref]);
  return this.tx(()=>{
   const old=this.get(input.id);if(old){assert(old.identity_digest===h,'EXCHANGE_PIN_CONFLICT');return {record:old,admitted:false}}
   const r={...identity,identity_digest:h,session_key:key,transport:'ADMITTED',result:'NOT_OBSERVED',send_admissions:1,bridge:null,evidence:null,error:null};
   try{this.db.prepare('INSERT INTO l7_exchange(id,identity_digest,session_key,body) VALUES(?,?,?,?)').run(r.id,h,key,JSON.stringify(r))}catch(e){if(this.db.prepare('SELECT id FROM l7_exchange WHERE session_key=? AND active=1').get(key))throw Error('SESSION_HAS_UNRESOLVED_EXCHANGE');throw e}
   this.save(r);return {record:r,admitted:true};
  });
 }
 change(id,fn){return this.tx(()=>{const r=this.get(id);assert(r,'EXCHANGE_MISSING');fn(r);this.save(r,r.transport!=='DELIVERED');return r})}
}
function attest(r,o){
 assert(o&&o.schema==='lion.l7-owner-observation/v1','OWNER_OBSERVATION_REQUIRED');
 for(const k of Object.keys(r.session))assert(o[k]===r.session[k],'OWNER_INSTANCE_MISMATCH_'+k);
 assert(o.ready===true&&o.decoder_qualified===true&&o.control_plane_ready===true,'L7_RUNTIME_NOT_READY');
 assert(o.persistent_history===true,'PERSISTENT_HISTORY_REQUIRED');
 assert(o.project_url===r.project_url,'WRONG_PROJECT');
 assert(o.composer_empty===true,'OPERATOR_DRAFT_PRESENT');
}
function receipt(r,e){
 assert(e?.schema==='lion.l7-server-readback/v1','SERVER_READBACK_REQUIRED');
 assert(e.adapter_revision===r.session.adapter_revision&&e.instance_ref===r.session.instance_ref&&e.account_scope_ref===r.session.account_scope_ref&&e.partition_ref===r.session.partition_ref,'SERVER_SESSION_MISMATCH');
 assert(e.request_payload_digest===r.actual_payload_bytes_digest,'SERVER_PAYLOAD_MISMATCH');
 assert(e.history_enabled===true&&e.project_url===r.project_url,'SERVER_PERSISTENCE_OR_PROJECT_UNPROVEN');
 for(const k of ['external_thread_ref','native_user_message_id','native_request_ref','observation_digest'])assert(typeof e[k]==='string'&&e[k],'SERVER_IDENTITY_REQUIRED_'+k);
 assert(/^[a-f0-9]{64}$/.test(e.observation_digest),'OBSERVATION_DIGEST_REQUIRED');
 assert(e.outbound_observed===true&&e.server_acknowledged===true&&e.persisted_message_readback===true,'SERVER_READBACK_INCOMPLETE');
 if(r.target.mode==='REUSE')assert(e.external_thread_ref===r.target.external_thread_ref,'SERVER_THREAD_MISMATCH');
 return copy(e);
}
class ExchangeCoordinator{
 constructor({ledger,browser,canonical}){Object.assign(this,{ledger,browser,canonical})}
 async send(input){
  // Admission and send budget are durable before any UI side effect. A restart
  // always takes the readback path, including a crash immediately after admit.
  const {record:r,admitted}=this.ledger.admit(input);
  if(!admitted)return this.ledger.get(r.id);
  try{
   const observed=await this.browser.observeOwner(r);attest(r,observed);
   this.ledger.change(r.id,x=>{x.transport='OWNER_VERIFIED'});
   // Arm the passive observer before UI preparation; never direct HTTP replay.
   await this.browser.arm(r);
   await this.browser.prepare(r,input.payload); // must preserve all operator drafts
   this.ledger.change(r.id,x=>{x.transport='SUBMIT_INTENT'});
   await this.browser.submitOnce(r); // one call; must never poll/re-click send
   this.ledger.change(r.id,x=>{x.transport='AWAITING_SERVER_READBACK'});
   return await this.reconcile(r.id);
  }catch(e){
   return this.ledger.change(r.id,x=>{x.error=/^[A-Z0-9_]+$/.test(e?.message||'')?e.message:'L7_ADAPTER_FAILURE';if(!x.bridge)x.transport=x.evidence?'BIND_PENDING':['SUBMIT_INTENT','AWAITING_SERVER_READBACK'].includes(x.transport)?'SEND_UNKNOWN':'PREPARATION_BLOCKED'})
  }
 }
 async reconcile(id){
  let r=this.ledger.get(id);assert(r,'EXCHANGE_MISSING');
  if(r.transport==='DELIVERED')return r;
  if(!r.evidence){
   const found=await this.browser.readback(r); // observation only, never submit
   if(!found)return r;
   const e=receipt(r,found);
   r=this.ledger.change(id,x=>{x.evidence=e;x.transport='NATIVE_MESSAGE_PERSISTED';x.error=null});
  }
  if(!r.bridge){
   const current=await this.canonical.currentPins(r.pins.conversation_id);
   if(JSON.stringify(pins(current))!==JSON.stringify(r.pins))return this.ledger.change(id,x=>{x.transport='STALE_CANONICAL';x.error='CANONICAL_PINS_CHANGED'});
   // Owner must implement idempotent create/readback by this immutable key.
   const b=await this.canonical.bindOrReadback({idempotency_key:r.identity_digest,pins:r.pins,external_thread_ref:r.evidence.external_thread_ref,context_snapshot_digest:r.pins.binding_context_digest,evidence:r.evidence,session:r.session});
   assert(b?.bridge_id&&b.external_thread_ref===r.evidence.external_thread_ref&&b.binding_epoch===r.pins.binding_epoch&&b.context_snapshot_digest===r.pins.binding_context_digest&&b.idempotency_key===r.identity_digest,'BRIDGE_READBACK_MISMATCH');
   r=this.ledger.change(id,x=>{x.bridge=copy(b);x.transport='BOUND_WAITING_MCP_RESULT'});
  }
  return r;
 }
 async acceptMcpResult(id,result){
  const r=this.ledger.get(id);assert(r?.bridge,'BOUND_BRIDGE_REQUIRED');
  assert(result?.transport==='SENTINELX_MCP'&&result.turn_id===r.turn_id&&result.turn_request_hash===r.turn_request_hash&&result.exchange_id===r.id&&result.external_thread_ref===r.evidence.external_thread_ref&&typeof result.text==='string'&&result.text.length>0&&result.response_digest===digest(result.text),'EXACT_MCP_RESULT_REQUIRED');
  if(['RECEIVED','DELIVERED'].includes(r.result)){assert(r.response_digest===result.response_digest,'RESULT_CONFLICT');return r}
  return this.ledger.change(id,x=>{x.result='RECEIVED';x.response_digest=result.response_digest});
 }
 async markDelivered(id,receipt){
  const r=this.ledger.get(id);assert(r?.result==='RECEIVED','RESULT_REQUIRED');
  assert(receipt?.exchange_id===r.id&&receipt.conversation_id===r.pins.conversation_id&&receipt.binding_epoch===r.pins.binding_epoch&&receipt.lane_id===r.pins.lane_id&&receipt.request_message_id===r.pins.request_message_id&&receipt.bridge_id===r.bridge.bridge_id&&receipt.external_thread_ref===r.evidence.external_thread_ref&&receipt.response_digest===r.response_digest&&/^[a-f0-9]{64}$/.test(receipt.canonical_receipt_digest||''),'CANONICAL_DELIVERY_RECEIPT_REQUIRED');
  return this.ledger.change(id,x=>{x.transport='DELIVERED';x.result='DELIVERED';x.delivery_receipt=copy(receipt)});
 }
}
module.exports={Exchanges,ExchangeCoordinator,attest,receipt,digest,PIN_FIELDS};
