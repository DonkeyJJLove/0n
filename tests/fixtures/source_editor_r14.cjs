/* Reuse the production-flow DOM harness, adding R14 buffer/pin regressions.
 * Geometry assertions are deliberately left to native browser acceptance. */
const fs = require('node:fs');
const path = require('node:path');
const harness = fs.readFileSync(path.join(__dirname, 'source_explorer_r8.cjs'), 'utf8');
const marker = '(async()=>{';
if (!harness.includes(marker)) throw Error('Missing legacy DOM harness boundary');
const tests = String.raw`
(async()=>{
 let checks = 0;
 const probe = expression => vm.runInContext(expression, ctx);
 const facts = probe("textFacts({text:'\\ufeffŻółć😀\\r\\nA\\r\\n'})");
 assert.equal(facts.bom,true);assert.equal(facts.newline_mode,'CRLF');assert(facts.trailing_newline);checks++;
 assert.equal(probe("displayText({text:'\\ufeffŻółć😀\\r\\nA\\r\\n'})"),'Żółć😀\nA\n');checks++;
 assert.equal(probe("draftText({text:'\\ufeffŻółć😀\\r\\nA\\r\\n'},'Żółć😀\\nB\\n')"),'\ufeffŻółć😀\r\nB\r\n');checks++;
 assert.equal(probe("draftText({text:'a\\r\\nb\\n'},'a\\nb\\n')"),'a\r\nb\n');
 assert.throws(()=>probe("draftText({text:'a\\r\\nb\\n'},'a\\nb!\\n')"),/mieszane/);checks++;
 assert.equal(probe("draftText({text:'a\\r\\nb\\n'},'a\\nb!\\n','CRLF')"),'a\r\nb!\r\n');checks++;
 assert.equal(probe("editorPosition('Ż😀é\\nx',4).column"),4); // UTF-16 4 = Ż+astral+e, three Unicode points.
 assert.equal(probe("editorPosition('Ż😀é\\nx',7).line"),2);checks++;
 text='\ufeffŻółć😀\r\n\tline 2\r\n';
 await window.LionSourceExplorer.open('src/a.py');
 assert.equal(q('se-editor').value,'Żółć😀\n\tline 2\n');assert.equal(q('se-editor').attrs.wrap,'off');
 assert.equal(q('se-line-numbers').textContent,'1\n2\n3');
 assert(q('se-file-body').textContent.includes('BOM · CRLF'));checks++;
 await q('se-edit').click();await q('se-editor').fire('input');assert.equal(window.LionSourceExplorer.state.dirty,false);checks++;
 q('se-editor').value='Żółć😀\n\tnew\n';await q('se-editor').fire('input');await q('se-save').click();
 assert.equal(lastPlan.content,'\ufeffŻółć😀\r\n\tnew\r\n');checks++;
 text=Array.from({length:100},(_,i)=>'line '+(i+1)).join('\n');
 await window.LionSourceExplorer.open('src/a.py');q('se-editor').scrollTop=900;await q('se-editor').fire('scroll');
 // The viewport starts after the 12px textarea padding; retain one overscan row.
 assert.equal(q('se-line-numbers').textContent.split('\n')[0],'49');
 assert(q('se-line-numbers').textContent.split('\n').length<20);checks++;
 q('se-line').value='10';await q('se-line').parentElement.fire('submit');
 assert.equal(q('se-editor').selectionStart,text.indexOf('line 10'));
 assert(q('se-position').textContent.startsWith('Wiersz 10, kolumna 1'));checks++;
 q('se-line').value='101';await q('se-line').parentElement.fire('submit');assert(q('se-editor-message').textContent.includes('od 1 do 100'));checks++;
 await q('source-file-dialog').fire('keydown',{ctrlKey:true,key:'g'});assert.equal(document.activeElement,q('se-line'));checks++;
 text='a\r\nb\n';await window.LionSourceExplorer.open('src/a.py');await q('se-edit').click();q('se-editor').value='a\nb!\n';await q('se-editor').fire('input');
 const countBefore=calls.filter(c=>c.path.endsWith('/plan')).length;await q('se-save').click();assert.equal(calls.filter(c=>c.path.endsWith('/plan')).length,countBefore);
 q('se-newline').value='LF';await q('se-newline').fire('change');await q('se-save').click();assert.equal(lastPlan.content,'a\nb!\n');checks++;
 const previousReadCount=calls.filter(c=>c.path.includes('/read?')).length;
 await window.LionSourceExplorer.openForArtifact({metadata:{self_source:{path:'src/a.py',sha256:'sha-old'}}});
 assert.equal(window.LionSourceExplorer.state.file,undefined);assert(q('se-file-body').textContent.includes('expected_sha256'));assert(!q('se-file-body').textContent.includes('line 100'));checks++;
 const originalApi=window.LionStudio.apiWorkbench, pinned='history 😀\r\nold\r\n';let snapshotReads=0;
 window.LionStudio.apiWorkbench=async(url,args)=>{
   if(url.startsWith('/api/functional-spaces/snapshot-source?')){snapshotReads++;return{read:{path:'src/a.py',content:pinned,sha256:'sha-history',source_root:'C:\\Other',encoding:'UTF-8',newline_mode:'CRLF',bom:false,trailing_newline:true},historical:true,currentness:'STALE'}};
   return originalApi(url,args);
 };
 const context={scope_id:'scope-broker',snapshot_id:'snap-1',snapshot_digest:'snap-digest',artifact_id:'canonical-a',source_sha256:'sha-history',reasons:[{kind:'SEED'}],relations:[{kind:'IMPLEMENTS',source:'canonical-a',target:'contract-a',qualification:'DECLARED'}]};
 await window.LionSourceExplorer.openForArtifact({name:'a.py',metadata:{self_source:{path:'src/a.py',sha256:'sha-history'},functional_space:context}});
 assert.equal(snapshotReads,1);assert.equal(q('se-editor').value,'history 😀\nold\n');assert(q('se-editor').readOnly);assert(q('se-edit').disabled);assert(q('se-interior').disabled);assert(q('se-reread').disabled);
 assert(q('se-file-body').textContent.includes('IMPLEMENTS'));assert(q('se-file-body').textContent.includes('STALE'));checks++;
 const plansBefore=calls.filter(c=>c.path.endsWith('/plan')).length;
 await window.LionSourceExplorer.planDeleteSource({name:'a.py',metadata:{functional_space:context}});assert.equal(calls.filter(c=>c.path.endsWith('/plan')).length,plansBefore);checks++;
 console.log(JSON.stringify({status:'PASS',qualification:'STRICT_DOM_SURROGATE_NOT_BROWSER',checks,coverage:['Unicode code-point columns','CRLF/BOM preservation','mixed EOL explicit choice','virtual line gutter','line navigation','snapshot source pin','foreign root no live fallback','relation metadata','historical mutation guard']}));
})().catch(error=>{console.error(error);process.exitCode=1});
`;
Function('require', '__dirname', harness.slice(0, harness.indexOf(marker)) + tests)(require, __dirname);
