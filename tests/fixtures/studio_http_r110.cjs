'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const root=path.resolve(__dirname,'../..'),web=path.join(root,'src/lion_studio/web');
const sourceURL=name=>'data:text/javascript;base64,'+Buffer.from(fs.readFileSync(path.join(web,name),'utf8')).toString('base64');
const response=(value,status=200)=>({ok:status<400,status,json:async()=>value});
const checks=[];const mark=name=>checks.push(name);
(async()=>{
 const {createStudioApi}=await import(sourceURL('studio-http.js'));
 // Exercise genuine loopback resets, a body that never ends, and a new session.
 let liveToken='first',posts=0,gets=0;
 const server=http.createServer((req,res)=>{
  if(req.url==='/api/reset'){req.socket.destroy();return;}
  if(req.url==='/api/hanging-body'){res.writeHead(200,{'Content-Type':'application/json'});res.write('{');return;}
  if(req.url==='/api/state'){gets++;res.end(JSON.stringify({token:liveToken,project:{id:'server-project'}}));return;}
  posts++;
  if(req.headers['x-lion-token']!==liveToken){res.writeHead(403);res.end(JSON.stringify({error:'Brak tokenu sesji. Odśwież Studio.'}));return;}
  req.resume();req.on('end',()=>res.end(JSON.stringify({observed:true})));
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 try{
  const origin='http://127.0.0.1:'+server.address().port;
  let token='first';const draft={text:'unsaved operator draft'};
  const api=createStudioApi({getToken:()=>token,setToken:value=>token=value,
   fetchImpl:(url,options)=>fetch(origin+url,options),readTimeoutMs:100,writeTimeoutMs:1000});
  await assert.rejects(api('/api/reset'),e=>e.code==='STUDIO_HTTP_UNREACHABLE'&&!e.outcomeUnknown&&e.message.includes('Uruchom Studio'));
  mark('socket_reset_has_actionable_connection_error');
  await assert.rejects(api('/api/hanging-body'),e=>e.code==='STUDIO_HTTP_TIMEOUT'&&!e.outcomeUnknown);
  mark('deadline_covers_response_body_and_headers');
  liveToken='after-restart';
  await assert.rejects(api('/api/mutate',{id:'exact-mission',revision:58}),e=>e.code==='STUDIO_SESSION_RENEWED'&&e.status===403&&!e.outcomeUnknown);
  assert.equal(posts,1);assert.equal(gets,1);assert.equal(token,liveToken);assert.equal(draft.text,'unsaved operator draft');
  mark('restart_renews_token_without_replaying_post_or_replacing_draft');
  assert.deepEqual(await api('/api/mutate',{id:'exact-mission',revision:58}),{observed:true});assert.equal(posts,2);
  mark('subsequent_explicit_action_uses_renewed_session');
 }finally{server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}

 let calls=[],signals=[];
 const stalled=createStudioApi({readTimeoutMs:10,writeTimeoutMs:10,fetchImpl:(url,options)=>{
  calls.push({url,options});signals.push(options.signal);return new Promise(()=>{});
 }});
 await assert.rejects(stalled('/api/development/problem/run?id=exact'),e=>e.code==='STUDIO_HTTP_TIMEOUT');
 await assert.rejects(stalled('/api/development/problem/start',{id:'exact',expected_digest:'pinned'}),e=>e.code==='STUDIO_HTTP_TIMEOUT'&&e.outcomeUnknown);
 assert.equal(calls.length,2);assert(signals.every(signal=>signal.aborted));
 mark('unresponsive_fetch_settles_and_aborts_even_without_abort_ack');
 mark('uncertain_write_is_one_attempt_and_never_retried');

 let late;const delayed=createStudioApi({readTimeoutMs:10,fetchImpl:()=>new Promise(resolve=>{late=resolve;})});
 await assert.rejects(delayed('/api/state'),e=>e.code==='STUDIO_HTTP_TIMEOUT');late(response({old:true}));
 await new Promise(resolve=>setImmediate(resolve));mark('late_reply_cannot_resolve_expired_request');

 let token='old',refreshes=0,mutations=0;
 const concurrent=createStudioApi({getToken:()=>token,setToken:value=>token=value,fetchImpl:async url=>{
  if(url==='/api/state'){refreshes++;await new Promise(resolve=>setImmediate(resolve));return response({token:'fresh'});}
  mutations++;return response({error:'Brak tokenu sesji. Odśwież Studio.'},403);
 }});
 const renewed=await Promise.allSettled([concurrent('/api/one',{}),concurrent('/api/two',{})]);
 assert(renewed.every(value=>value.status==='rejected'&&value.reason.code==='STUDIO_SESSION_RENEWED'));
 assert.equal(refreshes,1);assert.equal(mutations,2);mark('concurrent_expired_requests_share_one_credential_read');

 const accesses=[];
 const secured=createStudioApi({getToken:()=>'fixture-session',fetchImpl:async(url,init)=>{
   accesses.push({url,headers:init.headers,redirect:init.redirect});return response({});
 }});
 const statusPath='/api/meta-sbom/status?request_offset=32&event_offset=100';
 await secured(statusPath);
 assert.deepEqual(accesses[0].headers,{'X-Lion-Token':'fixture-session'});
 assert.equal(accesses[0].redirect,'error');
 await secured('/api/meta-sbom/control',{action:'pause',expected_generation:2},{metaOperatorKey:'fixture-code'});
 assert.equal(accesses[1].headers['X-Lion-Meta-Operator'],'fixture-code');
 assert.equal(accesses[1].redirect,'error');
 await assert.rejects(secured('https://example.invalid/api/meta-sbom/control',{}, {metaOperatorKey:'fixture-code'}),
   e=>e.code==='STUDIO_OPERATOR_ROUTE_REJECTED');
 assert.equal(accesses.length,2);
 await secured('https://example.invalid/api/meta-sbom/status');
 assert.deepEqual(accesses[2].headers,{});
 mark('operator_and_session_credentials_are_scoped_to_exact_routes_with_no_redirect');

 let policyCalls=0;
 const policy=createStudioApi({fetchImpl:async()=>{policyCalls++;return response({error:'Niedozwolone pochodzenie żądania'},403);}});
 await assert.rejects(policy('/api/mutate',{}),e=>e.status===403&&e.code==='STUDIO_HTTP_REJECTED');
 assert.equal(policyCalls,1);mark('other_403_is_not_treated_as_session_restart');
 const conflict=createStudioApi({fetchImpl:async()=>response({error:'REVISION_CHANGED',issues:[{path:'source'}]},409)});
 await assert.rejects(conflict('/api/mutate',{}),e=>e.status===409&&e.issues[0].path==='source');
 mark('revision_conflict_and_validation_details_survive');
 const failed=createStudioApi({fetchImpl:async()=>response({error:'server failure'},500)});
 await assert.rejects(failed('/api/mutate',{}),e=>e.outcomeUnknown&&e.status===500);mark('server_500_does_not_claim_mutation_failed_before_effect');
 const invalid=createStudioApi({fetchImpl:async()=>({ok:true,status:200,json:async()=>{throw SyntaxError('private body');}})});
 await assert.rejects(invalid('/api/mutate',{}),e=>e.outcomeUnknown&&e.code==='STUDIO_HTTP_RESPONSE_UNREADABLE'&&!e.message.includes('private'));
 mark('unreadable_success_body_preserves_unknown_write_outcome');

 // The production connection panel's shared promise must recover on its next read.
 let offline=true;calls=[];
 global.window={LionStudio:{apiWorkbench:createStudioApi({readTimeoutMs:10,fetchImpl:async url=>{
  calls.push(url);if(offline)return new Promise(()=>{});
  return response(url.includes('canonical')?{status:'READY',browser:{blockers:[]}}:{services:{}});
 }})}};
 const connection=await import(sourceURL('canonical-connection.js'));
 const first=await connection.readConnection();assert.equal(first.ready,false);assert.equal(calls.length,2);
 offline=false;const second=await connection.readConnection();assert.equal(second.ready,true);assert.equal(calls.length,4);
 assert(calls.every(url=>url.endsWith('/status')));delete global.window;
 mark('production_connection_read_clears_pending_after_stall_and_recovers');
 console.log(JSON.stringify({status:'PASS',checks_count:checks.length,checks,new_saas_sends:0}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
