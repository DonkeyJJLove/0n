'use strict';
// Real HTTP producer and wire contract; cognitive and UI boundaries are inert.
const fs=require('node:fs'),path=require('node:path'),{Module}=require('node:module');
const [root,mode]=process.argv.slice(2),filename=path.join(root,'src/http.cjs');
const main=fs.readFileSync(path.join(root,'src/main.cjs'),'utf8');
const revision=main.match(/turn_lookup_revision:'([^']+)'/)[1];
let producer;
if(mode==='legacy'){
 const mod=new Module(filename,module);mod.filename=filename;mod.paths=Module._nodeModulePaths(path.dirname(filename));
 mod._compile(fs.readFileSync(process.env.LION_FIXTURE_LEGACY_HTTP,'utf8'),filename);producer=mod.exports;
}else producer=require(filename);
const {ExactPreDispatchError}=require(path.join(root,'src/scoped-dispatch.cjs'));
let posts=0;
const consumer={enabled:false,dispatchMap:{},
 async reconcileExactReceiptsOnly(){return {checked:0,verified:0,external_send_count:0}},
 async dispatchExactOnce(input){posts++;const {schema,...pins}=input;throw new ExactPreDispatchError(pins,Error('EXACT_RELAY_MEDIATOR_NOT_READY'))}};
const source={sha256:'a'.repeat(64),entrypoint:filename,turn_lookup_revision:mode==='mismatch'?'WRONG_REVISION':revision,background_revision:'HIDDEN_SAAS_DIAGNOSTICS_V1'};
let server;
try{
 server=producer.createHttp({token:'c'.repeat(64),ingressToken:'i'.repeat(64),canonicalConsumer:consumer,source,
  store:{stopped:()=>true,rows:()=>[]},status:async()=>({}),
  sessionControl:{record(){},async observe(){return {schema:'lion.browser-session-observation/v1',
   session_observed:'COMPOSER_OBSERVED',transport_ready:true,session_attestation:'NOT_ASSERTED',canonical_binding:'NOT_ASSERTED',
   automatic_queue_dispatch:false,authority_effect:'NONE',observation_source:'UI_HEURISTIC',panel_visible:false,login_window_visible:false}}}});
}catch(error){console.log(JSON.stringify({error:error.message,listening:false}));process.exit(0)}
server.listen(0,'127.0.0.1',()=>console.log(JSON.stringify({port:server.address().port,revision})));
const close=()=>{server.closeAllConnections();server.close(()=>{console.log(JSON.stringify({fixture_posts:posts,saas_sends:0}));process.exit(0)})};
process.stdin.resume();process.stdin.on('end',close);process.on('SIGTERM',close);
