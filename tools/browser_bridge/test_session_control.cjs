'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {createSessionControl,LOGIN}=require('./session-control.cjs');
const {createHttp}=require('./scoped-http.cjs');
function fixture(){
 const calls=[];let url='https://chatgpt.com/g/g-p-example/project',finish;
 const consumer={enabled:false,running:false,dispatchMap:{}};
 const contents={isDestroyed:()=>false,getURL:()=>url,loadURL:target=>{calls.push(['navigate',target]);url=target;return new Promise(resolve=>finish=resolve)}};
 const browser={inspect:async()=>({state:'COMPOSER_OBSERVED_MCP_UNVERIFIED',composer:true,composer_context:'private content never returned',buttons:[{text:'private'}]})};
 const control=createSessionControl({browser,contents,window:{isDestroyed:()=>false,show:()=>calls.push(['show']),focus:()=>calls.push(['focus'])},selectSaaS:()=>calls.push(['select']),projectUrl:url,consumer,now:()=> '2026-10-18T14:00:00.000Z'});
 return {control,calls,consumer,contents,browser,finish:()=>finish?.()};
}
test('session observation never claims account attestation or binding or leaks DOM content',async()=>{const f=fixture(),x=await f.control.observe();assert.equal(x.session_observed,'COMPOSER_OBSERVED');assert.equal(x.session_attestation,'NOT_ASSERTED');assert.equal(x.canonical_binding,'NOT_ASSERTED');assert.equal(x.transport_ready,true);assert.equal(x.observation_source,'UI_HEURISTIC');assert.equal(JSON.stringify(x).includes('private'),false);assert.equal(f.calls.length,0)});
test('operator login opens only fixed URL in same view and never resumes dispatch',async()=>{const f=fixture(),x=await f.control.open({target:'login'});assert.equal(x.status,'OPEN_REQUESTED');assert.deepEqual(f.calls,[['select'],['show'],['focus'],['navigate',LOGIN]]);assert.equal(f.consumer.enabled,false);assert.equal(f.consumer.running,true);assert.equal(x.external_send_count,0);assert.equal(x.automatic_queue_dispatch,false);f.finish();await new Promise(setImmediate);assert.equal(f.consumer.running,false)});
test('project opening uses exact fixed project and rejects arbitrary targets and payloads',async()=>{for(const dto of [{target:'https://evil.invalid'},{target:'login',message:'hidden'},{target:'login',url:'https://evil.invalid'},{target:'login',resume:true},null,[]]){const f=fixture();await assert.rejects(()=>f.control.open(dto),/FIXED_TARGET/);assert.equal(f.calls.length,0)}const f=fixture();await f.control.open({target:'project'});assert.equal(f.calls.at(-1)[1],'https://chatgpt.com/g/g-p-example/project');f.finish()});
test('navigation cannot interrupt busy or unresolved exact send',async()=>{for(const change of [{enabled:true},{running:true},{dispatchMap:{one:{state:'SEND_UNKNOWN'}}},{dispatchMap:{one:{state:'BOUND_SENT'}}}]){const f=fixture();Object.assign(f.consumer,change);await assert.rejects(()=>f.control.open({target:'login'}),/REQUIRES_PAUSED/);assert.equal(f.calls.length,0)}});
test('loading guard excludes concurrent navigation and releases after failed load',async()=>{const f=fixture();let reject;f.contents.loadURL=()=>new Promise((_,r)=>reject=r);await f.control.open({target:'login'});await assert.rejects(()=>f.control.open({target:'project'}),/REQUIRES_PAUSED/);reject(Error('private URL info'));await new Promise(setImmediate);const state=await f.control.observe();assert.equal(state.navigation_in_progress,false);assert.equal(state.last_navigation.status,'NAVIGATION_FAILED');assert.equal(f.consumer.running,false)});
test('UI failure and Work mode remain explicit and unverified',async()=>{const f=fixture();f.browser.inspect=async()=>{throw Error('private DOM')};assert.equal((await f.control.observe()).session_observed,'AUTH_OR_UI_REQUIRED');f.browser.inspect=async()=>({state:'WORK_MODE_FORBIDDEN'});assert.equal((await f.control.observe()).session_observed,'WORK_MODE_FORBIDDEN');f.contents.isDestroyed=()=>true;assert.equal((await f.control.observe()).session_observed,'RENDERER_UNAVAILABLE')});
test('session endpoints require private token and HTTP does not admit arbitrary navigation',async t=>{
 const f=fixture(),server=createHttp({store:{},token:'c'.repeat(64),ingressToken:'i'.repeat(64),canonicalConsumer:{dispatchExactOnce(){}},source:{sha256:'a'.repeat(64)},sessionControl:f.control});
 await new Promise(r=>server.listen(0,'127.0.0.1',r));t.after(()=>new Promise(r=>{server.closeAllConnections();server.close(r)}));const origin='http://127.0.0.1:'+server.address().port;
 assert.equal((await fetch(origin+'/v1/session/status')).status,401);
 const headers={'x-lion-token':'i'.repeat(64),'content-type':'application/json'};
 const status=await fetch(origin+'/v1/session/status',{headers});assert.equal(status.status,200);assert.equal((await status.json()).session_attestation,'NOT_ASSERTED');
 assert.equal((await fetch(origin+'/v1/session/open',{method:'POST',headers,body:JSON.stringify({target:'login',url:'https://evil.invalid'})})).status,409);assert.equal(f.calls.length,0);
 const opened=await fetch(origin+'/v1/session/open',{method:'POST',headers,body:'{"target":"login"}'});assert.equal(opened.status,202);assert.equal((await opened.json()).external_send_count,0);f.finish();
});
