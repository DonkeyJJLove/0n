'use strict';
const {qualifiedProfile}=require('./wire.cjs');
// Observe only this WebContents, for one armed exchange. Never forwards headers,
// cookies, Authorization, browser profile files, or unrelated traffic.
class ElectronTap{
 constructor(contents,profile,{maxBodyBytes=2097152,onObservation=()=>{}}={}){
  this.contents=contents;this.profile=qualifiedProfile(profile);this.maxBodyBytes=maxBodyBytes;this.onObservation=onObservation;this.pending=new Map();this.seen=new Set();this.scope=null;this.poisoned=false;this.attached=false;
  this.message=(_event,method,p)=>{this.handle(method,p).catch(()=>this.onObservation({state:'WIRE_READ_UNKNOWN'}))};
 }
 async start(){
  const d=this.contents.debugger;if(d.isAttached())throw Error('DEBUGGER_ALREADY_OWNED');
  d.attach('1.3');this.attached=true;d.on('message',this.message);
  d.on('detach',this.detached=()=>{this.attached=false;this.onObservation({state:'WIRE_OBSERVER_DETACHED'})});
  try{await d.sendCommand('Network.enable',{maxTotalBufferSize:this.maxBodyBytes*2,maxResourceBufferSize:this.maxBodyBytes})}catch(e){this.close();throw e}
 }
 arm(scope){if(!this.attached)throw Error('WIRE_OBSERVER_NOT_READY');if(this.scope)throw Error('WIRE_EXCHANGE_ALREADY_ARMED');this.scope=Object.freeze({...scope})}
 async handle(method,p){
  if(!this.scope||this.poisoned)return;
  if(method==='Network.requestWillBeSent'){
   const req=p.request;if(!req||req.method!=='POST'||!req.postData)return;
   let u;try{u=new URL(req.url)}catch{return}
   if(u.origin!=='https://chatgpt.com'||u.username||u.password)return;
   if(Buffer.byteLength(req.postData)>this.maxBodyBytes)return;
   // profile inspects body in memory; only its normalized IDs/digests survive.
   const normalized=this.profile.matchRequest({path:u.pathname,body:req.postData,scope:this.scope});
   if(!normalized)return;
   if(this.seen.size){this.poisoned=true;this.pending.clear();this.onObservation({state:'WIRE_AMBIGUOUS_MATCH_READBACK_REQUIRED'});return}
   this.seen.add(p.requestId);this.pending.set(p.requestId,{normalized,status:null,mime:null,failed:false});
   this.onObservation({state:'OUTBOUND_OBSERVED',request_ref:p.requestId,normalized});
  }else if(method==='Network.responseReceived'&&this.pending.has(p.requestId)){
   const r=this.pending.get(p.requestId);r.status=p.response.status;r.mime=p.response.mimeType;
  }else if(method==='Network.loadingFailed'&&this.pending.has(p.requestId)){
   this.pending.delete(p.requestId);this.onObservation({state:'WIRE_SEND_OUTCOME_UNKNOWN',request_ref:p.requestId});
  }else if(method==='Network.loadingFinished'&&this.pending.has(p.requestId)){
   const r=this.pending.get(p.requestId);this.pending.delete(p.requestId);
   if(!(r.status>=200&&r.status<300)||p.encodedDataLength>this.maxBodyBytes){this.onObservation({state:'WIRE_RESPONSE_REJECTED',request_ref:p.requestId,status:r.status});return}
   const raw=await this.contents.debugger.sendCommand('Network.getResponseBody',{requestId:p.requestId});
   const bytes=Buffer.from(raw.body,raw.base64Encoded?'base64':'utf8');
   if(bytes.length>this.maxBodyBytes)throw Error('WIRE_BODY_BUDGET');
   const observation=this.profile.decodeResponse({request:r.normalized,bytes,mime:r.mime,scope:this.scope});
   // Decode results are observations. This does not call bind, submit or complete.
   this.onObservation({state:'WIRE_RESPONSE_DECODED',request_ref:p.requestId,observation});
  }
 }
 close(){const d=this.contents.debugger;d.removeListener('message',this.message);if(this.detached)d.removeListener('detach',this.detached);if(this.attached&&d.isAttached())d.detach();this.attached=false;this.pending.clear();this.seen.clear();this.scope=null;this.poisoned=false}
}
module.exports={ElectronTap};
