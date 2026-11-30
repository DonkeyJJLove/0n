/* Actual communication client navigation: a rejected second open is explicit. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'manual_preparation_r66.cjs'),'utf8');
const tests=String.raw`
(async()=>{
 const artifact=(id,name)=>({id,name,revision:3,kind:'component',metadata:{artifact_registry:{artifact_id:'canonical:'+id,revision:3,digest:'digest:'+id}},parent_id:null});
 const a=artifact('a','Panel A'),b=artifact('b','Panel B'),project={project_id:'project:1',revision:4,metadata:{},artifacts:[a,b],relations:[]};
 scene={project,selection:{type:'artifact',id:'a'},transient:false};
 execute(fs.readFileSync(path.join(root,'src/lion_studio/web/communication-devices.js'),'utf8'));
 const targetA=window.LionCommunication.captureContext();scene.selection={type:'artifact',id:'b'};const targetB=window.LionCommunication.captureContext();
 const held=deferred();holdCatalog=held;
 const older=window.LionCommunication.openDevelopment(targetA);await settle();
 assert.equal(execute('S.busy'),true);assert(q('#cm-body').textContent.includes('odczyt konfiguracji'));
 const rejected=await window.LionCommunication.openDevelopment(targetB);
 assert.strictEqual(rejected,false);assert.equal(q('#cm-body').attrs['aria-busy'],'true');assert(q('#cm-body').querySelector('.cm-loader'));assert(q('#cm-status').textContent.includes('Panel B'));assert(q('#cm-status').textContent.includes('Nie otwarto'));assert(q('#cm-status').className.includes('cm-error'));
 held.resolve(clone(catalog));assert.strictEqual(await older,true);assert.equal(window.LionCommunication.state.context.object_id,'a');
 assert(q('#cm-context').textContent.includes('Panel A'));assert(q('#cm-status').textContent.includes('Nie otwarto Manual dla „Panel B”'));
 const failed=deferred();holdCatalog=failed;const failure=window.LionCommunication.openDevelopment(targetB);await settle();failed.reject(Error('controlled catalog failure'));
 assert.strictEqual(await failure,false);assert.equal(execute('S.busy'),false);assert.equal(q('#cm-body').attrs['aria-busy'],'false');assert(!q('#cm-body').querySelector('.cm-loader'));assert(q('#cm-status').textContent.includes('controlled catalog failure'));
 assert.strictEqual(await window.LionCommunication.openDevelopment(targetB),true);assert.equal(window.LionCommunication.state.context.object_id,'b');
 assert(!calls.some(item=>['/api/devices/plan','/api/devices/execute'].includes(item.path)));
 console.log(JSON.stringify({status:'PASS',checks_count:5,new_saas_sends:0,qualification:'ACTUAL_COMMUNICATION_CLIENT_WITH_DOM_AND_HTTP_DOUBLES'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('(async()=>{'))+tests)(require,__dirname);
