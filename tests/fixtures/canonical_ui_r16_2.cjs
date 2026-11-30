/* Actual R16.2 view/client with a controlled DOM and canonical connection responses. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const marker='const catalog=';
const tests=String.raw`
async function settle(){for(let i=0;i<80;i++)await Promise.resolve();}
(async()=>{
 const checks=[];
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 const window={dispatchEvent(){}};
 const ctx=vm.createContext({document,window,structuredClone,URL,crypto:{randomUUID:()=> 'canonical-ui-intent'},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},setInterval:()=>1,clearInterval(){}});
 const source=fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8');
 vm.runInContext(source.replace(/^export /gm,''),ctx);
 const {createBranchClient,mountBranchDevelopment,canonicalConnectionState,canonicalTransportIdentity}=ctx;
 const plain=x=>JSON.parse(JSON.stringify(x));
 assert.equal(canonicalConnectionState({status:'BLOCKED',error:'INGRESS_UNAVAILABLE'}).error,true);
 assert(canonicalConnectionState({status:'BLOCKED',error:'INGRESS_UNAVAILABLE'}).message.includes('INGRESS_UNAVAILABLE'));
 assert(!canonicalConnectionState({status:'BLOCKED'}).message.includes('Otwarto'));
 assert.equal(canonicalConnectionState({status:'STARTING'}).error,false);
 assert(canonicalConnectionState({status:'STARTING'}).message.includes('Uruchamianie'));
 const ready=canonicalConnectionState({status:'READY',session:{session_observed:'COMPOSER_OBSERVED'}});
 assert.equal(ready.error,false);assert(ready.message.includes('COMPOSER_OBSERVED'));assert(ready.message.includes('nie potwierdza'));
 checks.push('connection_readiness_is_not_claimed_on_blocked_or_starting_and_ready_is_not_inference');
 const calls=[];const adapter=createBranchClient(async(url,args)=>{calls.push({url,args});return{status:'BLOCKED',error:'BROWSER_BRIDGE_UNAVAILABLE'};});
 await adapter.connectionStatus();assert.deepStrictEqual(plain(calls),[{url:'/api/canonical/status'}]);
 checks.push('connection_status_uses_read_only_canonical_endpoint_without_dispatch');
 const localMission={id:'development-local',program:{mission_id:'local-mission'},transport:{conversation_id:'hm-conv-local',binding_epoch:4,session_id:'local-session',
  canonical_conversation_id:'cv-upstream',canonical_request_id:'saas-request',canonical_request_message_id:'message-upstream',canonical_binding_epoch:2,canonical_lane_id:'lane-upstream',canonical_correlation_id:'correlation-upstream',canonical_context_digest:'ctx-upstream',native_url:'https://chatgpt.com/c/native-upstream'}};
 const identity=plain(canonicalTransportIdentity(localMission));
 assert.equal(identity.application.conversation_id,'hm-conv-local');assert.equal(identity.application.mission_id,'local-mission');
 assert.equal(identity.application.binding_epoch,4);assert.equal(identity.canonical.conversation_id,'cv-upstream');assert.equal(identity.canonical.binding_epoch,2);
 assert.equal(identity.canonical.request_id,'saas-request');assert.equal(identity.native_url,'https://chatgpt.com/c/native-upstream');
 assert.equal(canonicalTransportIdentity({transport:{native_url:'https://evil.test/c/no'}}).native_url,null);
 assert.equal(canonicalTransportIdentity({transport:{proof:{response_transport:'CHATGPT_NATIVE_UI_READBACK'}}}).transport,'CHATGPT_NATIVE_UI_READBACK');
 assert.equal(canonicalTransportIdentity({transport:{}}).transport,'UNKNOWN');
 checks.push('local_and_canonical_identifiers_are_kept_separate_and_native_link_is_validated');
 const context={project_id:'P',project_revision:1,object_id:'A',artifact_id:'A',revision:1,digest:'canonical-ui-branch',selection_type:'artifact',label:'Canonical branch',
  subject:{ref:{kind:'SOURCE_FILE',id:'core.py'},context:{}},project:{artifacts:[{id:'A',name:'A',parent_id:null}],relations:[]}};
 const host=e('div','canonical-ui-host',body);let connection={status:'BLOCKED',error:'INGRESS_UNAVAILABLE'},connects=0,logins=0,reads=0,starts=0;
 const mission={...localMission,state:'SUBMITTED',revision:1,digest:'run-digest',description:'Improve core',branch:{nodes:context.project.artifacts,relations:[],complete_subtree:true}};
 const client={list:async()=>({items:[mission]}),get:async()=>mission,connectionStatus:async()=>{reads++;return connection;},prepare:async()=>mission,start:async()=>{starts++;return mission;}};
 const controller=mountBranchDevelopment({host,context,client,onConfigure:async()=>{connects++;return connection;},onLogin:async()=>{logins++;return connection;}});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 await q('bd-configure').click();assert.equal(connects,1);assert(q('bd-status').textContent.includes('INGRESS_UNAVAILABLE'));assert(!q('bd-status').textContent.includes('Otwarto'));assert.equal(starts,0);
 connection={status:'STARTING',transport:'CHATGPT_SENTINELX_MCP'};await q('bd-configure').click();assert(q('bd-status').textContent.includes('Uruchamianie'));assert.equal(starts,0);
 connection={status:'READY',session:{session_observed:'COMPOSER_OBSERVED'},transport:'CHATGPT_SENTINELX_MCP'};await q('bd-connection-status').click();
 assert.equal(reads,1);assert(q('bd-status').textContent.includes('Broker Node.js odpowiada'));assert(q('bd-preview-result').textContent.includes('CHATGPT_SENTINELX_MCP'));assert.equal(starts,0);
 checks.push('mounted_connect_and_status_show_real_stage_without_starting_a_mission');
 assert.equal(logins,0);await q('bd-login').click();assert.equal(logins,1);assert(q('bd-status').textContent.includes('Zażądano okna logowania'));assert.equal(connects,2);assert.equal(reads,1);assert.equal(starts,0);
 connection={status:'BLOCKED',error:'LOGIN_BLOCKED'};await q('bd-login').click();assert(q('bd-status').textContent.includes('LOGIN_BLOCKED'));assert(!q('bd-status').textContent.includes('Zażądano okna'));assert.equal(starts,0);
 checks.push('explicit_login_is_separate_and_reports_request_not_observed_window');
 await host.querySelector('[data-mission-id="development-local"]').click();
 assert(q('bd-progress').textContent.includes('hm-conv-local'));assert(q('bd-progress').textContent.includes('cv-upstream'));assert(q('bd-progress').textContent.includes('lane-upstream'));
 assert(q('bd-progress').textContent.includes('Żądanie zapisane w brokerze'));assert(!q('bd-progress').textContent.includes('Zapytanie przekazane do SaaS'));
 checks.push('progress_exposes_both_identity_planes_without_claiming_queue_acceptance_is_delivery');
 controller.destroy();
 console.log(JSON.stringify({status:'PASS',qualification:'ACTUAL_UI_CODE_CONTROLLED_DOM_AND_CANONICAL_SERVICE_BOUNDARY_NOT_LIVE_SAAS',checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf(marker))+tests)(require,__dirname);
