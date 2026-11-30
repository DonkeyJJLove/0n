/* Actual production worker + real local broker HTTP; Electron renderer is a
 * controlled DOM boundary. No ChatGPT account, browser session or model call. */
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'../..'),entry=path.join(root,'tools/holomosaic_browser/main.cjs');
const cfg=JSON.parse(process.env.LION_NATIVE_WORKER_FIXTURE_CONFIG||'{}');
const job=JSON.parse(process.env.LION_NATIVE_WORKER_FIXTURE_JOB||'{}');
const mode=process.argv[2]||'success';
let checks=0,clock=0,currentUrl=job.project_url,clicks=0,reopens=0,visible=false,domJob=null,events=[],intentFaultUsed=false,rendererCalls=0,stopped=0;
const nativeUrl='https://chatgpt.com/c/native-worker-fixture';
const temporary=fs.mkdtempSync(path.join(os.tmpdir(),'lion-native-worker-dom-'));
const configFile=path.join(temporary,'config.json');fs.writeFileSync(configFile,JSON.stringify(cfg));
class Textarea {
 constructor(){this.buffer='';this.isContentEditable=false;this.tagName='TEXTAREA';}
 get value(){return this.buffer;}
 set value(value){this.buffer=String(value);}
 focus(){document.activeElement=this;}
 getClientRects(){return [{width:400,height:80}];}
 closest(){return form;}
 dispatchEvent(){return true;}
}
const composer=new Textarea();
const hiddenComposer=new Textarea();hiddenComposer.getClientRects=()=>[];
const sendButton={get disabled(){return !composer.value.trim();},click(){
 clicks++;if(mode==='click-failed')throw Error('CONTROLLED_CLICK_FAILURE');
 domJob={...job,payload:composer.value};composer.value='';currentUrl=nativeUrl;
}};
const form={querySelector:()=>sendButton};
function messageNode(attrs={},text='',queries={},parent=null){return {textContent:text,innerText:text,getAttribute:key=>attrs[key]??null,querySelector:key=>queries[key]||null,closest:()=>parent};}
function rows(){
 if(!domJob)return [];
 const turn=messageNode({'data-talvt-turn-state':'complete'});
 const bubble=messageNode({},domJob.payload);
 const user=messageNode({'data-chatgpt-search-unit-key':'fixture:user','data-chatgpt-search-message-ids':'native-user-fixture'},domJob.payload,{'[data-user-message-bubble]':bubble},turn);
 const text=mode==='payload-mismatch'?'Wrong message': 'Plan rozwoju gałęzi: analiza, zmiana, test i rollback.';
 const selection=messageNode({'data-chatgpt-selection-message-id':'native-assistant-fixture'},text);
 const answer=messageNode({'data-chatgpt-search-unit-key':'fixture:assistant'},text,{'[data-chatgpt-selection-message-id]':selection},turn);
 if(mode==='payload-mismatch'){bubble.textContent='[0N_MESSAGE_ID='+job.id+'] changed';bubble.innerText=bubble.textContent;}
 return [user,answer];
}
const document={activeElement:null,
 querySelector(selector){if(selector.includes('prompt-textarea'))return mode==='login-required'?null:hiddenComposer;if(selector.includes('send-button'))return sendButton;return null;},
 querySelectorAll(selector){if(selector.includes('prompt-textarea'))return mode==='login-required'?[]:[hiddenComposer,composer];return selector==='[data-message-author-role]'?[]:rows();},
 execCommand(_name,_ui,text){composer.value+=text;return true;}
};
const renderer=vm.createContext({document,HTMLTextAreaElement:Textarea,InputEvent:class {},get location(){const u=new URL(currentUrl);return {origin:u.origin,pathname:u.pathname};}});
const contents={isDestroyed:()=>false,getURL:()=>currentUrl,
 stop(){stopped++;},
 async loadURL(url){if(mode==='navigation-hung')return new Promise(()=>{});if(url===nativeUrl)reopens++;currentUrl=url;if(mode==='draft-present')composer.value='Operator draft';return true;},
 async executeJavaScriptInIsolatedWorld(world,scripts){rendererCalls++;assert.equal(world,1071);if(mode==='renderer-hung-after-intent'&&events.some(x=>x.state==='SUBMIT_INTENT'))return new Promise(()=>{});return vm.runInContext(scripts[0].code,renderer);}
};
const fakeWindow={webContents:contents,show(){visible=true;},focus(){},isDestroyed:()=>false};
const electron={app:{setPath(){},enableSandbox(){},on(){},requestSingleInstanceLock:()=>true,whenReady:()=>new Promise(()=>{}),quit(){}},BrowserWindow:class {}};
class ControlledDate extends Date {static now(){return clock;}}
const context=vm.createContext({require:name=>name==='electron'?electron:name==='./ui-readback.cjs'?require(path.join(root,'tools/holomosaic_browser/ui-readback.cjs')):require(name),
 __filename:entry,__dirname:path.dirname(entry),process:{argv:['electron',entry,configFile]},Buffer,URL,AbortSignal,Date:ControlledDate,
 setTimeout(fn,ms){
  if(ms>=10000){
   if((mode==='navigation-hung'&&ms===45000)||(mode==='renderer-hung-after-intent'&&ms===15000&&events.some(x=>x.state==='SUBMIT_INTENT'))){clock+=ms;queueMicrotask(fn);return {controlled:true};}
   return setTimeout(fn,ms);
  }
  clock+=ms;queueMicrotask(fn);return {controlled:true};
 },clearTimeout(timer){if(!timer?.controlled)clearTimeout(timer);},setInterval(){return 1;},clearInterval(){},fakeWindow,
 fetch:async(url,options)=>{
  assert.equal(new URL(url).origin,new URL(cfg.studio_url).origin);
  const body=JSON.parse(options.body);if(String(url).endsWith('/event'))events.push(body);
  if(!intentFaultUsed&&body.state==='SUBMIT_INTENT'&&['intent-ack-lost','intent-not-recorded'].includes(mode)){
   intentFaultUsed=true;
   if(mode==='intent-ack-lost'){const response=await fetch(url,options);assert.equal(response.status,200);await response.json();}
   throw TypeError('Controlled lost control response');
  }
  return fetch(url,options);
 }
});
async function getExchange(){const u=new URL('/api/holomosaic/exchange?id='+encodeURIComponent(job.id),cfg.studio_url);return (await fetch(u)).json();}
(async()=>{
 try {
  vm.runInContext(fs.readFileSync(entry,'utf8'),context,{filename:entry});
  vm.runInContext('win=fakeWindow',context);
  const worker=vm.runInContext('({send,inspect,tick,heartbeatPulse})',context);
  await worker.heartbeatPulse();
  assert.equal(rendererCalls,0);checks++;
  const startup=await (await fetch(new URL('/api/holomosaic/status',cfg.studio_url))).json();
  assert.equal(startup.runtime.state,'STARTING');checks++;
  vm.runInContext('starting=false',context);
  const before=await getExchange();assert.equal(before.state,'CLAIMED');checks++;
  if(mode==='recovery'){domJob={...job};currentUrl=nativeUrl;}
  await worker.send({...job,...(mode==='recovery'?{recovery:true,native_url:nativeUrl,native_thread_ref:'native-worker-fixture'}:{})});
  const after=await getExchange();
  if(mode==='success'||mode==='recovery'){
   assert.equal(after.state,'DELIVERED');assert.equal(after.native_thread_ref,'native-worker-fixture');checks++;
   assert.equal(after.response,'Plan rozwoju gałęzi: analiza, zmiana, test i rollback.');checks++;
   assert.equal(after.proof.evidence.native_user_message_id,'native-user-fixture');assert.equal(after.proof.evidence.native_assistant_message_id,'native-assistant-fixture');checks++;
   assert(reopens>=1);assert.equal(clicks,mode==='recovery'?0:1);checks++;
   assert.equal(after.send_count,1);assert.equal(after.proof.evidence.reopened,true);checks++;
  } else if(mode==='navigation-hung'){
   assert.equal(after.state,'FAILED');assert.equal(after.error,'HM_NAVIGATION_TIMEOUT');assert.equal(clicks,0);assert.equal(after.send_count,0);assert.equal(stopped,1);checks++;
  } else if(mode==='draft-present'||mode==='login-required') {
   assert.equal(after.state,mode==='draft-present'?'DRAFT_PRESENT':'WAITING_LOGIN');checks++;
   assert.equal(clicks,0);assert.equal(after.send_count,0);checks++;
   if(mode==='draft-present')assert.equal(composer.value,'Operator draft');checks++;
  } else if(mode==='intent-not-recorded') {
   assert.equal(after.state,'FAILED');assert.equal(after.send_count,0);assert.equal(clicks,0);checks++;
  } else {
   assert.equal(after.state,'SEND_UNKNOWN');assert.equal(after.send_count,1);checks++;
   assert.equal(clicks,['intent-ack-lost','renderer-hung-after-intent'].includes(mode)?0:1);assert.equal(after.response,null);checks++;
   const queued=await fetch(new URL('/api/holomosaic/worker/claim',cfg.studio_url),{method:'POST',headers:{'content-type':'application/json','X-Lion-Broker-Token':cfg.worker_token},body:JSON.stringify({instance:cfg.instance})});assert.equal((await queued.json()).job,null);checks++;
  }
  if(mode!=='recovery')assert.equal(events.filter(x=>x.state==='SUBMIT_INTENT').length,mode==='success'||mode==='payload-mismatch'?2:['click-failed','intent-ack-lost','intent-not-recorded','renderer-hung-after-intent'].includes(mode)?1:0);checks++;
  console.log(JSON.stringify({status:'PASS',mode,qualification:'ACTUAL_BROKER_HTTP_WITH_CONTROLLED_ELECTRON_RENDERER_NOT_SAAS',checks,clicks,reopens,visible,external_saas_sends:0}));
 }finally{fs.rmSync(temporary,{recursive:true,force:true});}
})().then(()=>process.exit(0),error=>{console.error(error);process.exit(1);});
