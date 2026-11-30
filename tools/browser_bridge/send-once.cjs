'use strict';
// Poll readiness only. Invoke the external send at most once, even if its
// acknowledgement is lost. A resolved false means the guarded script did not click.
const REVISION='READINESS_THEN_SINGLE_CLICK_V1';
const READINESS_REVISION='EXACT_CONVERSATION_READINESS_V1';
function sameConversation(observed,expected,project){
 const {conversationInfo}=require('./conversation.cjs');
 try{return conversationInfo(observed,project).id===conversationInfo(expected,project).id}catch{return false}
}
// Self-contained because the same guard also runs inside the isolated renderer.
// A project route must name the configured project, even for a matching thread.
function conversationGuard(address,id,key){
 try{
  const u=new URL(address);
  if(u.origin!=='https://chatgpt.com'||u.username||u.password||u.search||u.hash)return false;
  const plain=u.pathname.match(/^\/c\/([A-Za-z0-9-]{1,160})\/?$/);
  if(plain)return plain[1]===id;
  const scoped=u.pathname.match(/^\/g\/(g-p-[A-Za-z0-9-]+)\/c\/([A-Za-z0-9-]{1,160})\/?$/);
  if(!scoped)return false;
  const actual=scoped[1].match(/^g-p-([a-f0-9]{32})(?:-|$)/)?.[1]||scoped[1];
  return actual===key&&scoped[2]===id;
 }catch{return false}
}
function conversationGuardCode(expected,project){
 const {conversationInfo,projectInfo}=require('./conversation.cjs');
 const info=conversationInfo(expected,project),key=projectInfo(project).key;
 return '('+conversationGuard.toString()+')(location.href,'+JSON.stringify(info.id)+','+JSON.stringify(key)+')';
}
function readinessObservation(browser,expected,ui={},state){
 const matches=!browser.contents.isDestroyed()&&sameConversation(browser.contents.getURL(),expected,browser.projectUrl);
 const reason=state||(!matches?'CONVERSATION_MISMATCH':ui.experience==='WORK'?'WORK_MODE_FORBIDDEN':
  ui.busy===true?'GENERATION_IN_PROGRESS':ui.composer!==true?'COMPOSER_UNAVAILABLE':
  ui.empty!==true?'DRAFT_PRESENT':'READY');
 const observation={revision:READINESS_REVISION,reason,conversation_matches:matches,
  composer:ui.composer===true,empty:ui.empty===true,busy:ui.busy===true,observed_at:Date.now()};
 browser.lastReadiness=observation;return observation;
}
function readinessError(browser){
 const reason=browser.lastReadiness?.reason||'COMPOSER_UNAVAILABLE';
 const codes={CONVERSATION_MISMATCH:'EXACT_BROWSER_CONVERSATION_NOT_READY_NO_ATTEMPT_ADMITTED',
  GENERATION_IN_PROGRESS:'EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED',
  COMPOSER_UNAVAILABLE:'EXACT_BROWSER_COMPOSER_NOT_READY_NO_ATTEMPT_ADMITTED',
  DRAFT_PRESENT:'EXACT_BROWSER_DRAFT_PRESENT_NO_ATTEMPT_ADMITTED',
  WORK_MODE_FORBIDDEN:'EXACT_BROWSER_WORK_MODE_NO_ATTEMPT_ADMITTED',
  RENDERER_UNAVAILABLE:'EXACT_BROWSER_RENDERER_NOT_READY_NO_ATTEMPT_ADMITTED'};
 const error=Error(codes[reason]||codes.COMPOSER_UNAVAILABLE);
 error.readiness=browser.lastReadiness;return error;
}
async function waitAndClickOnce(browser,readyCode,clickCode,admitted,{timeout=12000,interval=250}={}){
 const evaluate=code=>browser.contents.executeJavaScriptInIsolatedWorld(1001,[{code}]);
 const until=Date.now()+timeout;
 while(true){
  if(!admitted())throw Error('ADMISSION_REVOKED_BEFORE_CLICK');
  if(await evaluate(readyCode))break;
  if(Date.now()>=until)throw Error('SEND_BUTTON_NOT_READY_NO_SEND');
  await browser._sleep(interval);
 }
 if(!admitted())throw Error('ADMISSION_REVOKED_BEFORE_CLICK');
 browser.sendEvidence={revision:REVISION,phase:'CLICK_ATTEMPTED'};
 const clicked=await evaluate(clickCode); // Never repeat this evaluation.
 if(clicked!==true){
  browser.sendEvidence={revision:REVISION,phase:'NO_CLICK'};
  throw Error('SEND_GUARD_REFUSED_NO_SEND');
 }
 browser.sendEvidence={revision:REVISION,phase:'CLICK_COMMITTED'};
 return true;
}
function installSendEvidence(Browser){
 for(const name of ['send','sendToConversation','createProjectConversationWithPrompt']){
  const original=Browser.prototype[name];
  Browser.prototype[name]=async function(...args){
   const outer=!this.sendEvidenceDepth;
   if(outer)this.sendEvidence={revision:REVISION,phase:'PRE_CLICK'};
   this.sendEvidenceDepth=(this.sendEvidenceDepth||0)+1;
   try{return await original.apply(this,args)}catch(error){
    if(!['CLICK_ATTEMPTED','CLICK_COMMITTED'].includes(this.sendEvidence?.phase)){
     error.no_send_attempt=true;error.external_send_count=0;
     error.send_evidence={...this.sendEvidence};
     if(this.lastReadiness)error.readiness={...this.lastReadiness};
    }
    throw error;
   }finally{this.sendEvidenceDepth--}
  };
 }
}
module.exports={REVISION,READINESS_REVISION,waitAndClickOnce,installSendEvidence,
 sameConversation,conversationGuard,conversationGuardCode,readinessObservation,readinessError};
