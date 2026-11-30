'use strict';
// Local presentation observation is separate from account and delivery proof.
const {UNRESOLVED}=require('./scoped-dispatch.cjs');
const LOGIN='https://chatgpt.com/auth/login';
function createSessionControl({browser,contents,window,selectSaaS,projectUrl,consumer,presentLogin,hideLogin,loginVisible,now=()=>new Date().toISOString()}){
 const project=new URL(projectUrl);
 if(project.origin!=='https://chatgpt.com'||project.username||project.password||project.search||project.hash)throw Error('SESSION_FIXED_PROJECT_REQUIRED');
 let navigating=false,lastNavigation=null;
 async function observe(){
  let observed={state:'RENDERER_UNAVAILABLE'};
  if(!contents.isDestroyed())try{observed=await browser.inspect()}catch{observed={state:'AUTH_OR_UI_REQUIRED'}}
  const state=observed.state==='COMPOSER_OBSERVED_MCP_UNVERIFIED'?'COMPOSER_OBSERVED':['WORK_MODE_FORBIDDEN','RENDERER_UNAVAILABLE'].includes(observed.state)?observed.state:'AUTH_OR_UI_REQUIRED';
  let origin=null,surface='UNKNOWN';
  try{const u=new URL(contents.getURL());origin=u.origin;surface=u.origin===project.origin?(u.pathname===project.pathname?'PROJECT':/^\/auth(?:\/|$)/.test(u.pathname)?'LOGIN':/\/c\//.test(u.pathname)?'EXTERNAL_THREAD':'CHATGPT'):['auth.openai.com','auth0.openai.com','accounts.google.com','login.microsoftonline.com','login.live.com','appleid.apple.com'].includes(u.hostname)?'AUTH_PROVIDER':'OTHER'}catch{}
  return {schema:'lion.browser-session-observation/v1',observed_at:now(),transport_ready:true,session_observed:state,observation_source:'UI_HEURISTIC',session_attestation:'NOT_ASSERTED',canonical_binding:'NOT_ASSERTED',current_origin:origin,surface,navigation_in_progress:navigating,last_navigation:lastNavigation,consumer_enabled:consumer.enabled===true,automatic_queue_dispatch:false,external_send_count:0,authority_effect:'NONE',panel_visible:window.isVisible(),login_window_visible:loginVisible(),presentation_revision:'SAAS_LOGIN_WINDOW_ONLY_V1'};
 }
 async function open(input){
  if(!input||typeof input!=='object'||Array.isArray(input)||Object.keys(input).some(k=>k!=='target')||!['project','login'].includes(input.target))throw Error('SESSION_FIXED_TARGET_REQUIRED');
  if(navigating||consumer.enabled||consumer.running||Object.values(consumer.dispatchMap||{}).some(v=>v&&UNRESOLVED.has(v.state)))throw Error('SESSION_NAVIGATION_REQUIRES_PAUSED_NO_UNRESOLVED_SEND');
  if(contents.isDestroyed()||window.isDestroyed())throw Error('SESSION_WINDOW_UNAVAILABLE');
  if(typeof presentLogin!=='function'||typeof hideLogin!=='function'||typeof loginVisible!=='function')throw Error('SESSION_LOGIN_PRESENTATION_REQUIRED');
  const target=input.target==='login'?LOGIN:project.href;
  navigating=true;consumer.running=true;lastNavigation={target:input.target,status:'OPEN_REQUESTED',requested_at:now()};
  try{
   if(input.target==='login')presentLogin();else hideLogin();
   const pending=contents.loadURL(target);
   Promise.resolve(pending).then(()=>{lastNavigation={...lastNavigation,status:'LOADED'}},()=>{lastNavigation={...lastNavigation,status:'NAVIGATION_FAILED'}}).finally(()=>{navigating=false;consumer.running=false});
  }catch{navigating=false;consumer.running=false;lastNavigation={...lastNavigation,status:'NAVIGATION_FAILED'};throw Error('SESSION_NAVIGATION_FAILED')}
  return {schema:'lion.browser-session-open/v1',status:'OPEN_REQUESTED',target:input.target,operator_login_required:input.target==='login',ui_mode:input.target==='login'?'SAAS_LOGIN_ONLY':'BACKGROUND',automatic_queue_dispatch:false,external_send_count:0,authority_effect:'NONE'};
 }
 return {observe,open};
}
module.exports={createSessionControl,LOGIN};
