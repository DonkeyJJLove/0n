/* Controlled network completions exercise production editor ownership, rather
 * than a duplicate implementation of the draft/plan comparison algorithm. */
const fs = require('node:fs');
const path = require('node:path');
const harness = fs.readFileSync(path.join(__dirname, 'source_explorer_r8.cjs'), 'utf8');
const marker = '(async()=>{';
if (!harness.includes(marker)) throw Error('Missing production-flow harness boundary');
const tests = String.raw`
(async()=>{
 let checks=0,planGate=null,executeGate=null,holdPlan=false,holdExecute=false,rejectExecute=false;
 const originalApi=window.LionStudio.apiWorkbench;
 window.LionStudio.apiWorkbench=async(url,args)=>{
  if(url.endsWith('/plan')&&holdPlan){
   const response=await originalApi(url,args);
   await new Promise(resolve=>{planGate=resolve});return response;
  }
  if(url.endsWith('/execute')&&holdExecute){
   await new Promise(resolve=>{executeGate=resolve});
   if(rejectExecute)throw Error('Injected delayed source owner failure');
  }
  return originalApi(url,args);
 };
 const input=async content=>{q('se-editor').value=content;await q('se-editor').fire('input',{inputType:'insertReplacementText'});};
 const initial='def hello():\n    return 1\n',second='def hello():\n    return 2\n',third='def hello():\n    return 3\n';
 text=initial;await window.LionSourceExplorer.open('src/a.py');await q('se-edit').click();await input(second);
 holdPlan=true;const pendingPlan=q('se-save').click();await settle();assert(planGate);assert(window.LionSourceExplorer.state.busy);checks++;
 await input(third);assert.equal(q('se-editor').value,third);assert(window.LionSourceExplorer.state.dirty);checks++;
 const readsBeforeBlockedOpen=calls.filter(c=>c.path.includes('/read?')).length;
 await window.LionSourceExplorer.open('src/other.py');assert.equal(calls.filter(c=>c.path.includes('/read?')).length,readsBeforeBlockedOpen);assert.equal(window.LionSourceExplorer.state.file,'src/a.py');checks++;
 planGate();await pendingPlan;holdPlan=false;
 assert.equal(q('se-editor').value,third);assert(window.LionSourceExplorer.state.dirty);assert(!window.LionSourceExplorer.state.plan);assert(!document.querySelector('#se-execute'));assert.equal(calls.filter(c=>c.path.endsWith('/execute')).length,0);checks++;
 // Escape can discard a draft while a preview is in flight; that response must never attach to the new controller.
 holdPlan=true;planGate=null;const controllerBeforeClose=q('se-editor');const closedPreview=q('se-save').click();await settle();assert(planGate);await q('source-file-dialog').fire('cancel');assert(!q('source-file-dialog').open);assert.notEqual(q('se-editor'),controllerBeforeClose);assert.equal(q('se-editor').value,initial);checks++;
 planGate();await closedPreview;holdPlan=false;assert(!window.LionSourceExplorer.state.plan);assert(!document.querySelector('#se-execute'));assert(!q('source-file-dialog').open);assert(!window.LionSourceExplorer.state.dirty);checks++;
 await window.LionSourceExplorer.openWorkspace();await q('se-edit').click();await input(third);
 await q('se-save').click();assert(q('se-execute'));assert.equal(lastPlan.content,third);checks++;
 await input(second);assert(!window.LionSourceExplorer.state.plan);assert(!document.querySelector('#se-execute'));assert(window.LionSourceExplorer.state.dirty);checks++;

 // Normalization is part of draft identity even when the display buffer is unchanged.
 text='a\r\nb\n';await window.LionSourceExplorer.open('src/a.py');await q('se-edit').click();await input('a\nb!\n');
 q('se-newline').value='LF';await q('se-newline').fire('change');holdPlan=true;planGate=null;
 const pendingFormat=q('se-save').click();await settle();assert(planGate);assert.equal(lastPlan.content,'a\nb!\n');checks++;
 q('se-newline').value='CRLF';await q('se-newline').fire('change');planGate();await pendingFormat;holdPlan=false;
 assert(!window.LionSourceExplorer.state.plan);assert(!document.querySelector('#se-execute'));assert.equal(q('se-editor').value,'a\nb!\n');assert(window.LionSourceExplorer.state.dirty);checks++;
 await q('se-save').click();assert.equal(lastPlan.content,'a\r\nb!\r\n');assert(q('se-execute'));checks++;
 holdExecute=true;rejectExecute=true;executeGate=null;const failedFormatEffect=q('se-execute').click();await settle();assert(executeGate);assert(q('se-editor').readOnly);assert(q('se-newline').disabled);checks++;
 executeGate();await failedFormatEffect;holdExecute=false;assert(!q('se-editor').readOnly);assert(!q('se-newline').disabled);assert.equal(q('se-newline').value,'CRLF');assert.equal(q('se-editor').value,'a\nb!\n');assert(window.LionSourceExplorer.state.dirty);checks++;

 // An effect request owns the displayed draft until its outcome is known.
 text=initial;await window.LionSourceExplorer.open('src/a.py');await q('se-edit').click();await input(third);await q('se-save').click();
 holdExecute=true;rejectExecute=true;executeGate=null;
 const failedEffect=q('se-execute').click();await settle();assert(executeGate);assert(q('se-editor').readOnly);assert(window.LionSourceExplorer.state.busy);checks++;
 await q('se-editor').fire('keydown',{ctrlKey:true,key:'z'});assert.equal(q('se-editor').value,third);
 await q('se-editor').fire('keydown',{key:'Tab'});assert.equal(q('se-editor').value,third);checks++;
 await q('source-file-dialog').fire('cancel');assert(q('source-file-dialog').open);assert.equal(q('se-editor').value,third);checks++;
 executeGate();await failedEffect;holdExecute=false;
 assert(!q('se-editor').readOnly);assert(window.LionSourceExplorer.state.dirty);assert.equal(q('se-editor').value,third);assert.equal(text,initial);assert(!events.some(e=>e.type==='lion:sourcechanged'));checks++;
 assert(q('se-file-status').textContent.includes('Injected delayed source owner failure'));checks++;
 // Failure did not discard the reviewable plan or make the source appear committed.
 assert(window.LionSourceExplorer.state.plan);assert(q('se-execute'));checks++;
 holdExecute=true;rejectExecute=false;executeGate=null;
 const successfulEffect=q('se-execute').click();await settle();assert(executeGate);assert(q('se-editor').readOnly);checks++;
 executeGate();await successfulEffect;holdExecute=false;
 assert.equal(text,third);assert.equal(q('se-editor').value,initial);assert(q('se-editor').readOnly);assert(!window.LionSourceExplorer.state.dirty);assert(events.some(e=>e.type==='lion:sourcechanged'&&e.detail.operation==='replace_text'));checks++;
 console.log(JSON.stringify({status:'PASS',qualification:'CONTROLLED_ASYNC_DOM_SURROGATE_NOT_BROWSER',checks,
  coverage:['late plan cannot bind newer draft','busy open preserves file identity','input invalidates reviewed plan','normalization invalidates in-flight plan','effect locks editor and close','failed effect restores editable draft and plan','successful effect preserves historical source pin']}));
})().catch(error=>{console.error(error);process.exitCode=1});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf(marker))+tests)(require,__dirname);
