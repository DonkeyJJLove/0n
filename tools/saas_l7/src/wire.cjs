'use strict';
// Framing only. [DONE], HTTP 200 and arbitrary JSON IDs never establish a
// persisted thread. Provider semantics belong to a separately qualified profile.
class SseFrames{
 constructor({maxBytes=1048576,maxEvents=4096}={}){this.decoder=new TextDecoder('utf-8',{fatal:true});this.buffer='';this.bytes=0;this.events=0;this.maxBytes=maxBytes;this.maxEvents=maxEvents;this.closed=false}
 push(bytes,final=false){
  if(this.closed)throw Error('WIRE_ALREADY_CLOSED');
  if(!(bytes instanceof Uint8Array))throw Error('WIRE_BYTES_REQUIRED');
  this.bytes+=bytes.byteLength;if(this.bytes>this.maxBytes)throw Error('WIRE_BYTE_BUDGET');
  this.buffer+=this.decoder.decode(bytes,{stream:!final});
  const output=[];
  // Normalize only complete CRLF/CR sequences; retain a trailing CR between chunks.
  this.buffer=this.buffer.replace(/\r\n/g,'\n').replace(/\r(?=[^\n])/g,'\n');
  if(final)this.buffer=this.buffer.replace(/\r$/,'\n');
  let at;
  while((at=this.buffer.indexOf('\n\n'))>=0){
   const frame=this.buffer.slice(0,at);this.buffer=this.buffer.slice(at+2);
   const data=[];let event='message',id=null;
   for(const line of frame.split('\n')){
    if(!line||line.startsWith(':'))continue;
    const colon=line.indexOf(':'),k=colon<0?line:line.slice(0,colon);let v=colon<0?'':line.slice(colon+1);if(v.startsWith(' '))v=v.slice(1);
    if(k==='data')data.push(v);else if(k==='event')event=v;else if(k==='id'&&!v.includes('\0'))id=v;
   }
   if(data.length){if(++this.events>this.maxEvents)throw Error('WIRE_EVENT_BUDGET');output.push({event,id,data:data.join('\n')})}
  }
  if(final){this.closed=true;if(this.buffer.trim())throw Error('WIRE_TRUNCATED_FRAME')}
  return output;
 }
}
function qualifiedProfile(profile){
 if(!profile||profile.status!=='QUALIFIED_LIVE_READBACK'||profile.fixture_only!==false||typeof profile.revision!=='string'||!profile.revision||typeof profile.matchRequest!=='function'||typeof profile.decodeResponse!=='function'||typeof profile.readback!=='function')throw Error('LIVE_PROTOCOL_PROFILE_REQUIRED');
 return profile;
}
module.exports={SseFrames,qualifiedProfile};
