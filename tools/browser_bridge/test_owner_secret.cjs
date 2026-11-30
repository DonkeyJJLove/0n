'use strict';
const assert=require('node:assert/strict');
const {createMediatorHeaders}=require('./owner-secret.cjs');
const base={platform:'win32',python:'C:\\Studio\\.venv\\Scripts\\python.exe',helper:'C:\\Studio\\owner-secret.py'};
let calls=0;
const secret='fixture-not-production-'.padEnd(80,'x');
const get=createMediatorHeaders({...base,spawn:(exe,args,options)=>{
 calls++;assert.equal(exe,base.python);assert.deepEqual(args,[base.helper]);
 assert.deepEqual(options.stdio,['ignore','pipe','pipe']);assert.equal(options.windowsHide,true);
 assert.equal(options.env,undefined);return {status:0,stdout:secret,stderr:''};
}});
assert.equal(get()['X-LION-Mediator-Key'],secret);assert.equal(get()['X-LION-Mediator-Key'],secret);assert.equal(calls,1);
for(const output of [{status:2,stdout:secret,stderr:secret},{status:0,stdout:'short'},{status:0,stdout:secret+'\ninjection'},{status:0,error:Error(secret),stdout:secret}]){
 const rejected=createMediatorHeaders({...base,spawn:()=>output});
 assert.throws(rejected,error=>error.message==='EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE');
}
let attempted=false;
for(const invalid of [{platform:'linux'},{python:'python.exe'},{helper:'relative.py'}]){
 assert.throws(createMediatorHeaders({...base,...invalid,spawn:()=>{attempted=true}}),/EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE/);
}
assert.equal(attempted,false);
assert.throws(createMediatorHeaders({...base,spawn:()=>{throw Error(secret)}}),error=>error.message==='EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE');
console.log(JSON.stringify({status:'PASS',checks:10,qualification:'INERT_SECRET_PIPE_FIXTURE_NO_REAL_CREDENTIAL_DECRYPTED'}));
