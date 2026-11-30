/* Actual backend navigation module; mounted mission control is observed through
 * its public integration boundary. No browser or SaaS requests are made. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'communication_context_r15.cjs'),'utf8');
const marker='(async()=>{';
const tests=String.raw`
(async()=>{
 const mounts=[],retired=[];let focused=0;
 window.LionBranchDevelopment={createClient:clientApi=>({api:clientApi}),mount:options=>{mounts.push(options);return{focus(){focused++;},destroy(){retired.push(options.context.object_id);}};}};
 const a={id:'a',name:'Branch A',revision:2,kind:'component',parent_id:null,metadata:{}},b={...a,id:'b',name:'Branch B'};
 const project={project_id:'mission-project',revision:4,artifacts:[a,b],relations:[],metadata:{}};
 scene={project,selection:{type:'artifact',id:'a'},transient:false};
 execute(fs.readFileSync(path.join(root,'src/lion_studio/web/communication-devices.js'),'utf8'));
 await window.LionCommunication.openDevelopment();assert.equal(window.LionCommunication.state.tab,'FUNCTION');assert.equal(mounts.length,1);assert.equal(mounts[0].context.object_id,'a');assert.equal(focused,1);assert(q('#cm-branch-development').isConnected);
 scene.selection={type:'artifact',id:'b'};window.dispatchEvent(new Event('lion:statechange'));assert.equal(mounts.at(-1).context.object_id,'a');
 await q('#cm-use-scene-context').click();assert.equal(mounts.at(-1).context.object_id,'b');assert(retired.includes('a'));
 await q('#cm-tabs').children.find(node=>node.dataset.tab==='CONTRACT').click();assert(retired.includes('b'));assert(!document.querySelector('#cm-branch-development'));
 const savedContext=clone(mounts[0].context);await window.LionCommunication.openDevelopment(savedContext);assert.equal(mounts.at(-1).context.object_id,'a');assert.equal(window.LionCommunication.state.context.object_id,'a');
 assert.equal(calls.filter(call=>call.path==='/api/development/start'||call.path==='/api/devices/execute').length,0);
 console.log(JSON.stringify({status:'PASS',qualification:'INTEGRATION_BOUNDARY_WITH_STRICT_DOM_NOT_BROWSER_OR_LIVE_SAAS',checks:5}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf(marker))+tests)(require,__dirname);
