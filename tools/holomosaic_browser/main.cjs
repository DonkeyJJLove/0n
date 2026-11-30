'use strict';
// 0!n native SaaS worker: no MC queue, no ingress and no model-executed callback.
const {app,BrowserWindow}=require('electron');
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {readbackScript,REVISION}=require('./ui-readback.cjs');
const configPath=process.argv[2];if(!configPath)throw Error('HM_CONFIG_REQUIRED');
const cfg=JSON.parse(fs.readFileSync(configPath,'utf8'));const base=new URL(cfg.studio_url);
if(base.protocol!=='http:'||base.hostname!=='127.0.0.1'||base.username||base.password||base.pathname!=='/'||base.search||base.hash)throw Error('HM_LOOPBACK_REQUIRED');
const project=new URL(cfg.project_url);if(project.origin!=='https://chatgpt.com'||!/^\/g\/g-p-[A-Za-z0-9-]+\/project\/?$/.test(project.pathname)||project.search||project.hash)throw Error('HM_PROJECT_REQUIRED');
if(typeof cfg.worker_token!=='string'||cfg.worker_token.length<32)throw Error('HM_WORKER_TOKEN_REQUIRED');
app.setPath('userData',cfg.user_data);app.enableSandbox();
const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
const sourceDigest=hash(Buffer.concat([fs.readFileSync(__filename),fs.readFileSync(path.join(__dirname,'ui-readback.cjs'))]));
const pause=ms=>new Promise(r=>setTimeout(r,ms));let win,timer,pulse,busy=false,stopping=false,starting=true,lastError=null,lastProbe=null,activeRequest=null,stage='STARTING';
const allowedHosts=new Set(['chatgpt.com','auth.openai.com','auth0.openai.com','accounts.google.com','login.microsoftonline.com','login.live.com','appleid.apple.com']);
const allowed=u=>{try{const x=new URL(u);return x.protocol==='https:'&&allowedHosts.has(x.hostname)&&!x.username&&!x.password}catch{return false}};
async function api(operation,body={}){
 const r=await fetch(new URL('/api/holomosaic/worker/'+operation,base),{method:'POST',headers:{'Content-Type':'application/json','X-Lion-Broker-Token':cfg.worker_token},body:JSON.stringify({...body,instance:cfg.instance}),signal:AbortSignal.timeout(15000),redirect:'error'});
 if(!r.ok){const error=Error('HM_CONTROL_HTTP_'+r.status);let value;try{value=await r.json()}catch{}if(typeof value?.error==='string'&&/^[A-Z0-9_]+$/.test(value.error))error.control_error=value.error;throw error}const value=await r.json();if(value.action==='SHOW'&&win){win.show();win.focus()}return value;
}
const nativeInfo=raw=>{const u=new URL(raw);if(u.origin!=='https://chatgpt.com'||u.search||u.hash)throw Error('HM_NATIVE_URL_REQUIRED');const m=u.pathname.match(/^\/(?:g\/g-p-[A-Za-z0-9-]+\/)?c\/([A-Za-z0-9-]{1,160})\/?$/);if(!m)throw Error('HM_NATIVE_URL_REQUIRED');return {native_url:u.href,native_thread_ref:m[1]}};
async function bounded(operation,ms,code,onTimeout){
 let alarm;
 try{return await Promise.race([Promise.resolve().then(operation),new Promise((_,reject)=>{alarm=setTimeout(()=>{try{onTimeout?.()}catch{}reject(Error(code))},ms)})])}
 finally{clearTimeout(alarm)}
}
async function navigate(url){return bounded(()=>win.webContents.loadURL(url),45000,'HM_NAVIGATION_TIMEOUT',()=>win.webContents.stop())}
async function evaluate(code){if(!win||win.webContents.isDestroyed())throw Error('HM_RENDERER_UNAVAILABLE');return bounded(()=>win.webContents.executeJavaScriptInIsolatedWorld(1071,[{code}]),15000,'HM_RENDERER_TIMEOUT')}
const inspectCode=`(() => {
 const p=[...document.querySelectorAll('#prompt-textarea[contenteditable="true"],#prompt-textarea,textarea[data-testid="prompt-textarea"],div.ProseMirror[contenteditable="true"]')].find(n=>n.getClientRects().length>0);
 const form=p?.closest('form');const send=(form||document).querySelector('button[data-testid="send-button"],button[aria-label*="Wyślij" i],button[aria-label*="Send" i]');
 const value=p?('value' in p?String(p.value||''):String(p.innerText||p.textContent||'')):'';
 const work=/(^|\\/)work(\\/|$)/i.test(location.pathname)||!!document.querySelector('[role="radio"][data-state="on"][aria-label="Work"]');
 return {composer:!!p&&p.getClientRects().length>0,empty:!value.trim(),busy:!!document.querySelector('button[data-testid="stop-button"],button[aria-label*="Stop generating" i]'),send_ready:!!send&&!send.disabled,work,url:location.origin+location.pathname};
})()`;
async function inspect(){try{if(new URL(win.webContents.getURL()).origin!=='https://chatgpt.com')return {state:'LOGIN_REQUIRED'};const ui=await evaluate(inspectCode);return {...ui,state:ui.work?'WORK_MODE_UNSUPPORTED':ui.composer?'COMPOSER_OBSERVED':'LOGIN_REQUIRED'}}catch{return {state:'UI_UNAVAILABLE'}}}
async function waitFor(fn,ms=60000){const end=Date.now()+ms;while(Date.now()<end&&!stopping){const x=await fn();if(x)return x;await pause(450)}throw Error('HM_UI_TIMEOUT')}
const norm=x=>String(x||'').replace(/\s+/gu,' ').trim();
async function transcript(job){
 const result=await evaluate(readbackScript(job));
 lastProbe={...result,text:undefined};return result;
}
async function prepare(job){
 stage='OPENING_BOUND_TARGET';
 const target=job.native_url||cfg.project_url;
 if(job.native_url)nativeInfo(target);
 await navigate(target);
 let ui;try{ui=await waitFor(async()=>{const x=await inspect();if(x.state==='COMPOSER_OBSERVED')return x;return false},30000)}catch{throw Error('HM_LOGIN_OR_COMPOSER_REQUIRED')}
 if(ui.work)throw Error('HM_WORK_MODE_UNSUPPORTED');if(!ui.empty)throw Error('HM_OPERATOR_DRAFT_PRESENT');if(ui.busy)throw Error('HM_NATIVE_THREAD_BUSY');
 if(job.native_thread_ref&&nativeInfo(win.webContents.getURL()).native_thread_ref!==job.native_thread_ref)throw Error('HM_NATIVE_THREAD_CHANGED');
 if(!job.native_url){const u=new URL(win.webContents.getURL());if(u.origin!==project.origin||u.pathname!==project.pathname)throw Error('HM_PROJECT_TARGET_CHANGED')}
 stage='PREPARING_COMPOSER';
 const fill=`(() => {
 const p=[...document.querySelectorAll('#prompt-textarea[contenteditable="true"],#prompt-textarea,textarea[data-testid="prompt-textarea"],div.ProseMirror[contenteditable="true"]')].find(n=>n.getClientRects().length>0);
 if(!p||('value' in p?String(p.value||''):String(p.innerText||p.textContent||'')).trim())return false;
 p.focus();const text=${JSON.stringify(job.payload)};
 if('value' in p){const setter=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value')?.set;if(!setter)return false;setter.call(p,text);p.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText',data:text}));return true}
 const result=document.execCommand('insertText',false,text);p.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText',data:text}));return result;
 })()`;
 if(!await evaluate(fill))throw Error('HM_COMPOSER_FILL_FAILED');
 await waitFor(async()=>{const x=await inspect();return x.send_ready&&!x.busy},15000);
}
async function send(job){
 let submitted=false,intentAttempted=false;activeRequest=job.id;lastError=null;stage=job.recovery?'READBACK_RECOVERY':'PREPARING';
 try{
  if(job.recovery){
   const native=nativeInfo(job.native_url);
   await navigate(native.native_url);
   let previous=null,since=0;
   const observed=await waitFor(async()=>{const ui=await inspect(),t=await transcript(job);if(ui.busy||!t.matched||!t.text||t.turn_complete===false){previous=null;return false}if(previous!==t.text){previous=t.text;since=Date.now();return false}return Date.now()-since>=3000?t:false},60000);
   await api('event',{request_id:job.id,state:'REPLY_OBSERVED',...native});
   await navigate(native.native_url);
   const t=await waitFor(async()=>{const x=await transcript(job);return x.matched&&x.text===observed.text?x:false},60000);
   await api('complete',{request_id:job.id,text:t.text,...native,evidence:{method:'NATIVE_UI_REOPEN_READBACK',reopened:true,project_url:cfg.project_url,payload_digest:hash(job.payload),payload_digest_scope:'COMPILED_COMPOSER_TEXT_UTF8_NOT_HTTP_BYTES',response_digest:hash(t.text),user_marker:job.id,decoder_revision:t.profile,native_user_message_id:t.native_user_message_id,native_assistant_message_id:t.native_assistant_message_id,readback_only:true,instance:cfg.instance,source_digest:sourceDigest,observed_at:new Date().toISOString()}});
   stage='RESULT_RECORDED';
   return;
  }
  await prepare(job);
  // Persist intent and require its response BEFORE the single click.
  stage='RECORDING_SUBMIT_INTENT';intentAttempted=true;
  await api('event',{request_id:job.id,state:'SUBMIT_INTENT'});submitted=true;stage='SUBMITTING';
  const click=`(() => {
   const p=[...document.querySelectorAll('#prompt-textarea[contenteditable="true"],#prompt-textarea,textarea[data-testid="prompt-textarea"],div.ProseMirror[contenteditable="true"]')].find(n=>n.getClientRects().length>0);
   const normalize=${norm.toString()};const value=p?('value' in p?String(p.value||''):String(p.innerText||p.textContent||'')):'';
   const form=p?.closest('form');const button=(form||document).querySelector('button[data-testid="send-button"],button[aria-label*="Wyślij" i],button[aria-label*="Send" i]');
   if(!p||normalize(value)!==normalize(${JSON.stringify(job.payload)})||!button||button.disabled)return false;
   button.click();return true;
  })()`;
  if(!await evaluate(click))throw Error('HM_CLICK_OUTCOME_UNKNOWN');
  stage='WAITING_NATIVE_THREAD';
  const native=await waitFor(async()=>{try{const x=nativeInfo(win.webContents.getURL());if(job.native_thread_ref&&x.native_thread_ref!==job.native_thread_ref)throw Error('HM_NATIVE_THREAD_CHANGED');return x}catch{return false}},45000);
  await api('event',{request_id:job.id,state:'SUBMIT_INTENT',...native});
  stage='WAITING_MODEL_RESPONSE';
  let stableText=null,stableSince=0;
  const observed=await waitFor(async()=>{
   const ui=await inspect(),t=await transcript(job);
   if(ui.busy||!t.matched||!t.text||t.turn_complete===false){stableText=null;stableSince=0;return false}
   if(t.text!==stableText){stableText=t.text;stableSince=Date.now();return false}
   return Date.now()-stableSince>=3000?t:false;
  },240000);
  await api('event',{request_id:job.id,state:'REPLY_OBSERVED',...native});
  stage='REOPENING_PERSISTED_THREAD';
  // A separate load of the saved URL validates a native persisted account view.
  await navigate(native.native_url);
  const readback=await waitFor(async()=>{const ui=await inspect(),t=await transcript(job);return !ui.busy&&t.matched&&t.text===observed.text?t:false},60000);
  await api('complete',{request_id:job.id,text:readback.text,...native,evidence:{method:'NATIVE_UI_REOPEN_READBACK',reopened:true,project_url:cfg.project_url,payload_digest:hash(job.payload),payload_digest_scope:'COMPILED_COMPOSER_TEXT_UTF8_NOT_HTTP_BYTES',response_digest:hash(readback.text),user_marker:job.id,native_user_message_id:readback.native_user_message_id,native_assistant_message_id:readback.native_assistant_message_id,decoder_revision:readback.profile,instance:cfg.instance,source_digest:sourceDigest,observed_at:new Date().toISOString()}});
  stage='RESULT_RECORDED';
 }catch(error){
  lastError=/^[A-Z0-9_]+$/.test(error.message||'')?error.message:'HM_NATIVE_BROWSER_FAILURE_'+String(error.name||'ERROR').replace(/[^A-Za-z0-9_]/g,'').toUpperCase();
  const failedState=job.recovery?'RECOVERY_REQUIRED':submitted||intentAttempted?'SEND_UNKNOWN':lastError==='HM_OPERATOR_DRAFT_PRESENT'?'DRAFT_PRESENT':lastError==='HM_LOGIN_OR_COMPOSER_REQUIRED'?'WAITING_LOGIN':'FAILED';
  stage=failedState;
  try{await api('event',{request_id:job.id,state:failedState,error:lastError})}
  catch(transitionError){
   // The intent POST can fail after persisting. Try the conservative unknown
   // state first. A precise transition refusal proves it stayed pre-submit;
   // only then may this no-click attempt be marked failed instead of hanging.
   if(intentAttempted&&!submitted&&transitionError.control_error==='HM_ILLEGAL_TRANSITION'){
    try{await api('event',{request_id:job.id,state:'FAILED',error:lastError})}catch{}
   }
  }
 }finally{activeRequest=null;}
}
async function heartbeatPulse(){
 try{const ui=starting?{state:'STARTING'}:await inspect();await api('heartbeat',{state:starting?'STARTING':busy?'PROCESSING':ui.state,source_digest:sourceDigest,session_observation:ui,diagnostic:lastProbe,error:lastError,active_request_id:activeRequest,stage})}catch{}
}
async function tick(){
 if(busy||stopping)return;
 busy=true;
 try{
  const ui=await inspect();await api('heartbeat',{state:ui.state,source_digest:sourceDigest,session_observation:ui,diagnostic:lastProbe,error:lastError,active_request_id:activeRequest,stage});
  // A view is observation, not account attestation. No job is claimed at login.
  if(ui.state!=='COMPOSER_OBSERVED'||ui.busy||!ui.empty)return;
  const {job}=await api('claim');if(job)await send(job);
 }catch{lastError='HM_STUDIO_UNREACHABLE'}finally{busy=false}
}
app.on('before-quit',()=>{stopping=true;clearInterval(timer);clearInterval(pulse)});
if(!app.requestSingleInstanceLock()){
 api('heartbeat',{state:'PROFILE_IN_USE',source_digest:sourceDigest,error:'HM_PREDECESSOR_PROFILE_STILL_OWNED'}).finally(()=>app.quit());
}else {
app.on('second-instance',()=>{if(win&&!win.isDestroyed()){win.show();win.focus()}});
app.whenReady().then(async()=>{
 win=new BrowserWindow({width:1120,height:850,title:'0!n — sesja SaaS',show:cfg.show!==false,webPreferences:{partition:cfg.partition,contextIsolation:true,nodeIntegration:false,sandbox:true,webSecurity:true,backgroundThrottling:false}});
 win.webContents.on('will-navigate',(e,url)=>{if(!allowed(url))e.preventDefault()});win.webContents.on('will-redirect',(e,url)=>{if(!allowed(url))e.preventDefault()});
 win.webContents.setWindowOpenHandler(({url})=>allowed(url)?{action:'allow',overrideBrowserWindowOptions:{webPreferences:{partition:cfg.partition,contextIsolation:true,nodeIntegration:false,sandbox:true}}}:{action:'deny'});
 win.webContents.session.setPermissionRequestHandler((_w,_p,cb)=>cb(false));win.webContents.on('will-attach-webview',e=>e.preventDefault());
 win.on('closed',()=>{stopping=true;app.quit()});
 // Heartbeat is independent of initial navigation and never advertises a
 // composer until initialization has completed.
 pulse=setInterval(heartbeatPulse,5000);await heartbeatPulse();
 stage='OPENING_PROJECT';
 try{await navigate(cfg.project_url)}catch{lastError='HM_INITIAL_NAVIGATION_FAILED'}
 starting=false;timer=setInterval(tick,2000);await tick();
}).catch(async error=>{try{await api('heartbeat',{state:'FAILED',source_digest:sourceDigest,error:'HM_BROWSER_STARTUP_FAILED'})}finally{app.quit()}});
}
