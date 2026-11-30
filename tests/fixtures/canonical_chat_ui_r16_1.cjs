/* Production Broker chat retains canonical readback and truthful Node startup feedback. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r12_communication_ui.cjs'),'utf8');
const marker='(async()=>{';
const tests=String.raw`
(async()=>{
 let connection={status:'BLOCKED',error:'INGRESS_UNAVAILABLE'},connects=0;
 const original=window.LionStudio.apiWorkbench;
 window.LionStudio.apiWorkbench=async(p,args)=>{if(p==='/api/holomosaic/browser/start'){connects++;calls.push({path:p,args:clone(args)});return clone(connection);}return original(p,args);};
 execute(fs.readFileSync(path.join(root,'src/lion_studio/web/communication-devices.js'),'utf8'));
 window.LionCommunication.mountChat(host);await settle();
 const connect=()=>{const n=host.querySelectorAll('button').find(n=>n.textContent==='Połączenie SaaS');assert(n);return n;};
 await connect().click();assert.equal(connects,1);assert(host.querySelector('.cm-chat-status').textContent.includes('BLOCKED'));assert(host.querySelector('.cm-chat-status').textContent.includes('INGRESS_UNAVAILABLE'));assert(!host.querySelector('.cm-chat-status').textContent.includes('Otwieram sesję'));
 connection={status:'STARTING'};await connect().click();assert(host.querySelector('.cm-chat-status').textContent.includes('STARTING'));assert.equal(calls.filter(c=>c.path==='/api/devices/execute').length,0);
 assert.deepStrictEqual(calls.filter(c=>c.path==='/api/holomosaic/browser/start').map(c=>c.args),[{show:false},{show:false}]);
 const uncertain={id:'canonical-request',driver:'SAAS',response_transport:'CHATGPT_SENTINELX_MCP',canonical_conversation_id:'actual-canonical',state:'RECOVERY_REQUIRED',input:{message:'pending'},output:null,raw_response:null};ctx.uncertain=uncertain;
 execute('C.timeline={items:[uncertain],total:1};renderTranscript()');
 let pane=host.querySelector('.cm-transcript');assert.equal(pane.querySelectorAll('input').length,0);assert(pane.textContent.includes('adres aktywnej karty nie zmienia związania'));
 const read=pane.querySelectorAll('button').find(n=>n.textContent==='Odczytaj wynik kanoniczny');assert(read);await read.click();
 assert.equal(calls.filter(c=>c.path==='/api/holomosaic/recover').length,0);assert.equal(calls.filter(c=>c.path==='/api/devices/execute').length,0);
 catalog.runtime.transport='CHATGPT_SENTINELX_MCP';await execute('refresh()');
 execute("C.timeline={items:[{...uncertain,id:'legacy-native',response_transport:'CHATGPT_NATIVE_UI_READBACK',canonical_conversation_id:null}],total:1};renderTranscript()");
 pane=host.querySelector('.cm-transcript');assert.equal(pane.querySelectorAll('input').length,0);assert(pane.textContent.includes('historyczne żądanie poprzedniego transportu'));assert(!pane.querySelectorAll('button').some(n=>n.textContent==='Odzyskaj przez odczyt'));
 assert.equal(calls.filter(c=>c.path==='/api/holomosaic/recover').length,0);
 catalog.runtime.transport='CHATGPT_NATIVE_UI_READBACK';await execute('refresh()');
 execute("C.timeline={items:[{...uncertain,id:'legacy-native',response_transport:'CHATGPT_NATIVE_UI_READBACK',canonical_conversation_id:null}],total:1};renderTranscript()");
 pane=host.querySelector('.cm-transcript');assert.equal(pane.querySelectorAll('input').length,1);assert(pane.querySelectorAll('button').some(n=>n.textContent==='Odzyskaj przez odczyt'));
 window.LionCommunication.unmountChat();
 console.log(JSON.stringify({status:'PASS',checks:4,qualification:'ACTUAL_BROKER_CHAT_CONTROLLED_CANONICAL_RESPONSES_NOT_LIVE_SAAS'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf(marker))+tests)(require,__dirname);
