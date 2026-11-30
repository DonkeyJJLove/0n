'use strict';
// Run with the pinned electron.exe + ELECTRON_RUN_AS_NODE=1. No app, window,
// profile, token, browser session or network access is initialized here.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),Module=require('node:module');
function check(root=__dirname){
 const names=fs.readdirSync(root).filter(n=>n.endsWith('.cjs')).sort();
 const modules=new Set();
 for(const name of names){
  const source=fs.readFileSync(path.join(root,name),'utf8');new vm.Script(source,{filename:name});
  for(const match of source.matchAll(/\brequire\s*\(\s*['"]([^'"]+)['"]\s*\)/g)){
   const id=match[1];
   if(id.startsWith('./')||id.startsWith('../')){
    const resolved=path.resolve(root,id),relative=path.relative(root,resolved);
    if(relative.startsWith('..')||path.isAbsolute(relative)||!fs.statSync(resolved).isFile())throw Error('PREFLIGHT_RELATIVE_MODULE_OUTSIDE_COPY');
   }else if(id==='electron')modules.add(id);
   else if(Module.isBuiltin(id)){require(id);modules.add(id)}
   else throw Error('PREFLIGHT_EXTERNAL_DEPENDENCY_REJECTED');
  }
 }
 const {DatabaseSync}=require('node:sqlite');
 const db=new DatabaseSync(':memory:');try{db.exec('CREATE TABLE preflight(value TEXT)');db.prepare('INSERT INTO preflight VALUES (?)').run('ok');if(db.prepare('SELECT value FROM preflight').get().value!=='ok')throw Error('PREFLIGHT_SQLITE_FAILED')}finally{db.close()}
 const loaded=[];
 for(const name of names){if(['main.cjs','startup-preflight.cjs','local-preload.cjs','observer-preload.cjs'].includes(name))continue;require(path.join(root,name));loaded.push(name)}
 return {schema:'lion.browser-startup-preflight/v1',status:'READY',javascript_files:names.length,loaded_modules:loaded,builtin_modules:[...modules].sort(),external_dependencies_required:[],sqlite:'PASS',profile_opened:false,credentials_read:false,external_send_count:0,authority_effect:'NONE'};
}
if(require.main===module){try{console.log(JSON.stringify(check()))}catch(error){console.log(JSON.stringify({schema:'lion.browser-startup-preflight/v1',status:'BLOCKED',error:/^[A-Z_0-9]+$/.test(error?.message||'')?error.message:'PREFLIGHT_MODULE_LOAD_FAILED',profile_opened:false,credentials_read:false,external_send_count:0}));process.exitCode=2}}
module.exports={check};
