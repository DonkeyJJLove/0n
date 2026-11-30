'use strict';
const assert=require('node:assert/strict'),vm=require('node:vm'),path=require('node:path');
const {observeScript}=require(path.resolve(process.argv[2],'src/browser.cjs'));
function probe({aria=null,testid=null,id='',owned=true,visible=true,disabled=false}={}){
 const stop={id,disabled,getClientRects:()=>visible?[{}]:[],getAttribute:name=>name==='aria-label'?aria:name==='data-testid'?testid:null,innerText:'',textContent:'',className:''};
 const form={contains:x=>owned&&x===stop,querySelectorAll:()=>owned?[stop]:[],outerHTML:''};
 const composer={value:'',textContent:'',closest:()=>form,getClientRects:()=>[{}]};
 const doc={querySelector:selector=>selector.includes('#prompt-textarea')?composer:selector.includes('stop-button')&&testid==='stop-button'?stop:null,
 querySelectorAll:selector=>selector==='button'?[stop]:[]};
 return vm.runInNewContext(observeScript,{document:doc,location:{pathname:'/c/exact',search:''}});
}
for(const aria of ['Zatrzymaj','Zatrzymaj generowanie','Stop','Stop generating','Stop generating response'])assert.equal(probe({aria}).busy,true,aria);
assert.equal(probe({testid:'stop-button'}).busy,true);
assert.equal(probe({aria:'Zatrzymaj',owned:false,id:'composer-submit-button'}).busy,true);
assert.equal(probe({aria:'Zatrzymaj',owned:false}).busy,false,'unrelated stop button');
assert.equal(probe({aria:'Zatrzymaj',visible:false}).busy,false,'hidden stale button');
assert.equal(probe({aria:'Zatrzymaj',disabled:true}).busy,false,'disabled stale button');
assert.equal(probe({aria:'Wyślij'}).busy,false);
assert.equal(probe().busy,false);
console.log(JSON.stringify({status:'PASS',cases:12,scope:'ACTUAL_RENDERER_OBSERVE_SCRIPT_WITH_SCOPED_DOM_FIXTURE'}));
