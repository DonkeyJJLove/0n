'use strict';
// Dependency-free loopback transport. The copied application intentionally has
// no node_modules and never relies on Electron inheriting NODE_PATH.
const http=require('node:http');
const {timingSafeEqual}=require('node:crypto');
const {PROTOCOL,UNRESOLVED,ExactPreDispatchError,READ_REVISION}=require('./scoped-dispatch.cjs');
const {REVISION:TURN_LOOKUP_REVISION}=require('./exact-turn-lookup.cjs');
const LIMIT=16*1024;
const code=error=>/^[A-Z_0-9]+$/.test(error?.message||'')?error.message:'CONTROL_OPERATION_REJECTED_REQUIRES_READBACK';
function reply(res,status,payload){
 if(res.destroyed||res.writableEnded)return;
 res.writeHead(status,{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});
 res.end(JSON.stringify(payload));
}
async function body(req){
 if(!/^application\/json(?:\s*;\s*charset=utf-8)?$/i.test(req.headers['content-type']||''))throw Error('JSON_CONTENT_TYPE_REQUIRED');
 if(req.headers['content-encoding'])throw Error('CONTENT_ENCODING_REJECTED');
 if(req.headers['content-length']&&(!/^\d+$/.test(req.headers['content-length'])||Number(req.headers['content-length'])>LIMIT))throw Error('BODY_LIMIT');
 let length=0;const chunks=[];
 for await(const chunk of req){length+=chunk.length;if(length>LIMIT)throw Error('BODY_LIMIT');chunks.push(chunk)}
 let value;try{value=JSON.parse(Buffer.concat(chunks).toString('utf8'))}catch{throw Error('INVALID_BODY')}
 if(!value||typeof value!=='object'||Array.isArray(value))throw Error('INVALID_BODY');
 return value;
}
function createHttp({store,token,status,canonicalConsumer,ingressToken,source,sessionControl}){
 if(typeof token!=='string'||token.length<32)throw Error('CONTROL_TOKEN_REQUIRED');
 if(source?.turn_lookup_revision!==TURN_LOOKUP_REVISION)throw Error('CONTROL_TURN_LOOKUP_REVISION_MISMATCH');
 const server=http.createServer(async(req,res)=>{
  const path=req.url||'';
  const traceId=/^[a-f0-9]{32}$/.test(req.headers['x-lion-trace']||'')?req.headers['x-lion-trace']:undefined;
  if(req.method==='POST'&&['/v1/session/open','/v1/canonical/dispatch','/v1/canonical/close-wait','/v1/canonical/read-wait'].includes(path))sessionControl?.record('CONTROL_REQUEST',{trace_id:traceId,operation:path==='/v1/session/open'?'SESSION_OPEN':path==='/v1/canonical/close-wait'?'EXACT_CLOSE_WAIT':path==='/v1/canonical/read-wait'?'EXACT_READ_WAIT':'EXACT_DISPATCH'});
  if(req.headers.origin||!['127.0.0.1','localhost','[::1]'].includes((req.headers.host||'').replace(/:\d+$/,''))){reply(res,403,{error:'ORIGIN_OR_HOST_REJECTED'});return}
  if(req.method==='GET'&&path==='/health'){reply(res,200,{schema:'lion.scoped-browser-transport/v1',status:'ok',protocol:PROTOCOL,turn_lookup_revision:TURN_LOOKUP_REVISION,background_revision:source.background_revision,readiness_revision:source.readiness_revision,readback_revision:READ_REVISION,consumer_enabled:canonicalConsumer?.enabled===true,automatic_queue_dispatch:false,source_sha256:source.sha256,authority_effect:'NONE',qualification:'TRANSPORT_CAPABILITY_ONLY_NOT_SAAS_SESSION_OR_INFERENCE'});return}
  const scoped=['/v1/canonical/status','/v1/canonical/dispatch','/v1/canonical/close-wait','/v1/canonical/read-wait','/v1/session/status','/v1/session/open'].includes(path);
  if(scoped&&(!ingressToken||typeof canonicalConsumer?.dispatchExactOnce!=='function')){reply(res,503,{error:'CANONICAL_INGRESS_CREDENTIAL_OR_PROVIDER_REQUIRED'});return}
  const given=Buffer.from(String(scoped?req.headers['x-lion-token']||'':req.headers.authorization||''));
  const expected=Buffer.from(scoped?ingressToken:'Bearer '+token);
  if(given.length!==expected.length||!timingSafeEqual(given,expected)){reply(res,401,{error:'CONTROL_AUTH_REQUIRED'});return}
  try{
   if(req.method==='GET'&&path==='/v1/canonical/status'){
    const reconciliation=await canonicalConsumer.reconcileExactReceiptsOnly({limit:16});
    const blockers=canonicalConsumer.exactDispatchBlockers({limit:16});
    const ledger_capacity=typeof canonicalConsumer.exactLedgerCapacity==='function'?canonicalConsumer.exactLedgerCapacity():null;
    reply(res,200,{schema:'lion.canonical-saas-dispatch-status/v1',protocol:PROTOCOL,turn_lookup_revision:TURN_LOOKUP_REVISION,background_revision:source.background_revision,readiness_revision:source.readiness_revision,readback_revision:READ_REVISION,consumer_enabled:canonicalConsumer.enabled===true,unresolved_count:Object.values(canonicalConsumer.dispatchMap||{}).filter(v=>v&&UNRESOLVED.has(v.state)).length,...blockers,ledger_capacity,source_sha256:source.sha256,source_entrypoint:source.entrypoint,send_budget:1,automatic_queue_dispatch:false,authority_effect:'NONE',reconciliation,turn_resolution:canonicalConsumer.lastExactTurnLookup||null,response_relay:canonicalConsumer.lastExactResponseRelay||null});return;
   }
   if(req.method==='POST'&&path==='/v1/canonical/dispatch'){reply(res,202,await canonicalConsumer.dispatchExactOnce(await body(req)));return}
   if(req.method==='POST'&&path==='/v1/canonical/close-wait'){reply(res,200,await canonicalConsumer.closeExactWaiting(await body(req)));return}
   if(req.method==='POST'&&path==='/v1/canonical/read-wait'){reply(res,200,await canonicalConsumer.readExactWaiting(await body(req)));return}
   if(req.method==='GET'&&path==='/v1/session/status'){
    if(!sessionControl)throw Error('SESSION_CONTROL_UNAVAILABLE');reply(res,200,await sessionControl.observe());return;
   }
   if(req.method==='POST'&&path==='/v1/session/open'){
    if(!sessionControl)throw Error('SESSION_CONTROL_UNAVAILABLE');reply(res,202,await sessionControl.open(await body(req)));return;
   }
   if(req.method==='GET'&&path==='/v1/status'){reply(res,200,{schema:'lion.browser-broker.status/v1',...await status(),stopped:store.stopped(),wakes:store.rows().map(r=>({request_id:r.request_id,state:r.state,sends:r.sends,reason:r.reason})),model_identity:'UNKNOWN',live_e2e:'NOT_PROVEN'});return}
   if(req.method==='POST'&&path==='/v1/wakes'){const r=store.enqueue(await body(req));reply(res,202,{request_id:r.request_id,state:r.state,meaning:'LOCAL_QUEUE_ACCEPTANCE_ONLY'});return}
   if(req.method==='POST'&&path==='/v1/stop'){await body(req);store.stop();canonicalConsumer.stop('EXPLICIT_CONTROL_STOP');reply(res,200,{stopped:true,external_cancellation:'NOT_GUARANTEED_READBACK_REQUIRED'});return}
   reply(res,404,{error:'CONTROL_ROUTE_NOT_FOUND'});
  }catch(error){sessionControl?.record('CONTROL_REJECTED',{trace_id:traceId,error_code:code(error)});
   if(error instanceof ExactPreDispatchError){reply(res,409,error.toJSON());return}
   reply(res,['JSON_CONTENT_TYPE_REQUIRED','CONTENT_ENCODING_REJECTED','INVALID_BODY'].includes(error?.message)?400:error?.message==='BODY_LIMIT'?413:409,{error:code(error),authority_effect:'NONE',automatic_queue_dispatch:false})
  }
 });
 // Bound incoming headers/body while preserving the existing 120-second exact
 // dispatch budget; a 15-second response socket timeout would create UNKNOWN.
 server.headersTimeout=10000;server.requestTimeout=15000;server.timeout=130000;
 return server;
}
module.exports={createHttp};
