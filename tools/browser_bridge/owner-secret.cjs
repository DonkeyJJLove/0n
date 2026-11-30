'use strict';
// Credential remains in the main process. No renderer IPC, status value,
// command-line secret, environment secret or plaintext credential file.
const cp=require('node:child_process');
const path=require('node:path');
function createMediatorHeaders({python,helper,spawn=cp.spawnSync,platform=process.platform}){
 let cached=null;
 return ()=>{
  if(cached===null){
   if(platform!=='win32'||typeof python!=='string'||!path.win32.isAbsolute(python)||typeof helper!=='string'||!path.win32.isAbsolute(helper))throw Error('EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE');
   let output;
   try{output=spawn(python,[helper],{encoding:'utf8',windowsHide:true,timeout:10000,maxBuffer:16384,stdio:['ignore','pipe','pipe']})}
   catch{throw Error('EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE')}
   const value=String(output?.stdout||'').trim();
   if(output?.status!==0||output?.error||value.length<64||value.length>8192||!/^[!-~]+$/.test(value))throw Error('EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE');
   cached=value;
  }
  return {'X-LION-Mediator-Key':cached};
 };
}
module.exports={createMediatorHeaders};
