'use strict';
// Local presentation observation is separate from account and delivery proof.
const {UNRESOLVED}=require('./scoped-dispatch.cjs');
const LOGIN='https://chatgpt.com/auth/login';
function createSessionControl({browser,contents,window,selectSaaS,projectUrl,consumer,presentLogin,hideLogin,loginVisible,debugFile=null,now=()=>new Date().toISOString()}){
 const project=new URL(projectUrl);
 if(project.origin!=='https://chatgpt.com'||project.username||project.password||project.search||project.hash)throw Error('SESSION_FIXED_PROJECT_REQUIRED');
 let navigating=false,lastNavigation=null,sequence=0;
 const epoch=require('node:crypto').randomUUID();const events=[];let debugStorageError=null;
 const fs=require('node:fs'),path=require('node:path');
 function record(event,details={}){const row={event_id:epoch+'.'+(++sequence),event,at:now(),...details};events.push(row);if(events.length>64)events.shift();if(debugFile)try{fs.mkdirSync(path.dirname(debugFile),{recursive:true});if(fs.existsSync(debugFile)&&fs.statSync(debugFile).size>262144)fs.renameSync(debugFile,debugFile+'.1');fs.appendFileSync(debugFile,JSON.stringify(row)+'\n',{encoding:'utf8',mode:0o600})}catch{debugStorageError='BROWSER_DEBUG_STORAGE_UNAVAILABLE'}}
 record('BROWSER_STARTED',{status:'PAUSED'});
 if(typeof contents.on==='function'){
  contents.on('did-fail-load',(_event,code)=>record('RENDERER_LOAD_FAILED',{error_code:'RENDERER_LOAD_FAILED',http_status:Number(code)||0}));
  contents.on('render-process-gone',()=>record('RENDERER_GONE',{error_code:'RENDERER_GONE'}));
 }

 async function observe(){
  let observed={state:'RENDERER_UNAVAILABLE'};
  if(!contents.isDestroyed())try{observed=await browser.inspect()}catch{observed={state:'AUTH_OR_UI_REQUIRED'}}
  const state=observed.state==='COMPOSER_OBSERVED_MCP_UNVERIFIED'?'COMPOSER_OBSERVED':['WORK_MODE_FORBIDDEN','RENDERER_UNAVAILABLE'].includes(observed.state)?observed.state:'AUTH_OR_UI_REQUIRED';
  let origin=null,surface='UNKNOWN';
  try{const u=new URL(contents.getURL());origin=u.origin;surface=u.origin===project.origin?(u.pathname===project.pathname?'PROJECT':/^\/auth(?:\/|$)/.test(u.pathname)?'LOGIN':/\/c\//.test(u.pathname)?'EXTERNAL_THREAD':'CHATGPT'):['auth.openai.com','auth0.openai.com','accounts.google.com','login.microsoftonline.com','login.live.com','appleid.apple.com'].includes(u.hostname)?'AUTH_PROVIDER':'OTHER'}catch{}
  return {schema:'lion.browser-session-observation/v1',observed_at:now(),transport_ready:true,session_observed:state,generation_observed:observed.busy===true?'GENERATING':observed.busy===false?'IDLE':'UNKNOWN',composer_observed:observed.composer===true,composer_empty:observed.empty===true,readiness:observed.readiness||null,observation_source:'UI_HEURISTIC',session_attestation:'NOT_ASSERTED',canonical_binding:'NOT_ASSERTED',current_origin:origin,surface,navigation_in_progress:navigating,last_navigation:lastNavigation,consumer_enabled:consumer.enabled===true,automatic_queue_dispatch:false,external_send_count:0,authority_effect:'NONE',panel_visible:window.isVisible(),login_window_visible:loginVisible(),presentation_revision:'SAAS_LOGIN_WINDOW_ONLY_V1',debug_events:events.slice(),debug_storage_error:debugStorageError};
 }
 async function open(input){
  if(!input||typeof input!=='object'||Array.isArray(input)||Object.keys(input).some(k=>k!=='target')||!['project','login'].includes(input.target))throw Error('SESSION_FIXED_TARGET_REQUIRED');
  if(contents.isDestroyed()||window.isDestroyed())throw Error('SESSION_WINDOW_UNAVAILABLE');
  if(typeof presentLogin!=='function'||typeof hideLogin!=='function'||typeof loginVisible!=='function')throw Error('SESSION_LOGIN_PRESENTATION_REQUIRED');
  if(navigating||consumer.enabled||consumer.running)throw Error('SESSION_NAVIGATION_REQUIRES_PAUSED_NO_UNRESOLVED_SEND');
  const current=await observe();
  // Observation yields to the consumer. Recheck its current admission before
  // revealing or navigating; an operation may have started in the meantime.
  if(navigating||consumer.enabled||consumer.running)throw Error('SESSION_NAVIGATION_REQUIRES_PAUSED_NO_UNRESOLVED_SEND');
  const unresolved=Object.values(consumer.dispatchMap||{}).some(v=>v&&UNRESOLVED.has(v.state));
  // Reveal the SAME owned authentication renderer. No loadURL, new tab,
  // cookie transfer, dispatch or pending conversation replacement occurs.
  if(input.target==='login'&&['LOGIN','AUTH_PROVIDER'].includes(current.surface)){
   presentLogin();record('LOGIN_WINDOW_SHOWN',{login_window_visible:true,navigation_performed:false});
   return {schema:'lion.browser-session-open/v1',status:'OPEN_REQUESTED',target:'login',operator_login_required:true,
    ui_mode:'SAAS_LOGIN_ONLY',navigation_performed:false,existing_renderer_revealed:true,
    unresolved_send_preserved:unresolved,automatic_queue_dispatch:false,external_send_count:0,authority_effect:'NONE'};
  }
  if(unresolved)throw Error('SESSION_NAVIGATION_REQUIRES_PAUSED_NO_UNRESOLVED_SEND');
  record('SESSION_OPEN_REQUESTED',{target:input.target});
  const target=input.target==='login'?LOGIN:project.href;
  navigating=true;consumer.running=true;lastNavigation={target:input.target,status:'OPEN_REQUESTED',requested_at:now()};
  try{
   if(input.target==='login'){presentLogin();record('LOGIN_WINDOW_SHOWN',{login_window_visible:true})}else{hideLogin();record('PROJECT_OPEN_BACKGROUND',{panel_visible:false})}
   const pending=contents.loadURL(target);
   Promise.resolve(pending).then(()=>{lastNavigation={...lastNavigation,status:'LOADED'}},()=>{lastNavigation={...lastNavigation,status:'NAVIGATION_FAILED'};record('SESSION_NAVIGATION_FAILED',{error_code:'SESSION_NAVIGATION_FAILED'})}).finally(()=>{navigating=false;consumer.running=false});
  }catch{navigating=false;consumer.running=false;lastNavigation={...lastNavigation,status:'NAVIGATION_FAILED'};record('SESSION_NAVIGATION_FAILED',{error_code:'SESSION_NAVIGATION_FAILED'});throw Error('SESSION_NAVIGATION_FAILED')}
  return {schema:'lion.browser-session-open/v1',status:'OPEN_REQUESTED',target:input.target,operator_login_required:input.target==='login',ui_mode:input.target==='login'?'SAAS_LOGIN_ONLY':'BACKGROUND',automatic_queue_dispatch:false,external_send_count:0,authority_effect:'NONE'};
 }
 return {observe,open,record};
}
module.exports={createSessionControl,LOGIN};
