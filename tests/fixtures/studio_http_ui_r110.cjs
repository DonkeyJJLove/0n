const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let i=0;i<100;i++)await Promise.resolve();}
(async()=>{
 const moduleURL='data:text/javascript;base64,'+Buffer.from(fs.readFileSync(path.join(root,'src/lion_studio/web/studio-http.js'),'utf8')).toString('base64');
 const {createStudioApi}=await import(moduleURL);
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(namespace,tag)=>{const n=new Element(tag);n.namespaceURI=namespace;return n;};
 let requests=0,stall=true;const notices=[];
 const made=id=>({id,goal:'Keep the operator goal',state:'PREPARED',revision:1,digest:'bound',step:0,model_calls:0,
  budget:{max_steps:64,max_model_calls:128},nodes:{root:{id:'root',goal:'Keep the operator goal',kind:'GOAL',state:'OPEN'}},
  artifacts:{},calls:[],events:[],criteria_status:[],program:{canonical_source:'RUN=exact'}});
 const api=createStudioApi({readTimeoutMs:15,writeTimeoutMs:15,fetchImpl:async(url,options)=>{
  requests++;if(stall)return new Promise(()=>{});
  return {ok:true,status:200,json:async()=>({run:made(JSON.parse(options.body).id)})};
 }});
 const timers=new Map();let serial=0;
 const ctx=vm.createContext({document,structuredClone,URL,crypto:{randomUUID:()=>String(++serial)},console,
  setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/problem-solving.js'),'utf8').replace(/^export /gm,''),ctx);
 const client={async problemLogics(){return{default:'TIGER',logics:[{id:'TIGER',name:'Tiger'}]};},
  async listProblems(){return{items:[]};},async prepareProblem(args){return(await api('/api/development/problem/prepare',args)).run;}};
 const host=new Element('section');body.append(host);ctx.host=host;ctx.client=client;ctx.notice=value=>notices.push(value);
 const panel=vm.runInContext("mountProblemSolving({host,context:{origin:'CONFIGURATION'},client,initialGoal:'Keep the operator goal',onStatus:notice})",ctx);
 for(let i=0;i<30;i++)await Promise.resolve();
 const prepare=host.querySelector('#ps-prepare');assert(prepare);const waiting=prepare.click();
 assert(prepare.disabled);await waiting;
 assert(!prepare.disabled);assert.equal(host.querySelector('.ps-workspace').getAttribute('aria-busy'),'false');
 assert.equal(panel.getState().run,null);assert.equal(requests,1);assert(notices.some(value=>String(value).includes('Brak potwierdzenia')));
 mark('production_mission_controls_unlock_after_transport_deadline_without_false_completion');
 stall=false;await prepare.click();for(let i=0;i<100;i++)await Promise.resolve();
 assert.equal(requests,2);assert.equal(panel.getState().run.state,'PREPARED');
 assert.equal(panel.getState().goal,'Keep the operator goal');mark('explicit_next_prepare_succeeds_and_keeps_operator_goal');
 panel.destroy();console.log(JSON.stringify({status:'PASS',checks_count:checks.length,checks,new_saas_sends:0,
  qualification:'PRODUCTION_MISSION_DOM_WITH_CONTROLLED_HTTP_OWNER'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
