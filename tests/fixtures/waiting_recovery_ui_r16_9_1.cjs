/* Exact retired-request readback, truthful pending results and explicit closure.
 * Production client + strict DOM doubles only; no model or network effects. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name),plain=value=>JSON.parse(JSON.stringify(value));
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 document.createElementNS=(namespace,tag)=>{const node=new Element(tag);node.namespaceURI=namespace;return node;};
 const timers=new Map(),calls=[];let timerSerial=0,uuid=0,currentRun=null,startCount=0,readCount=0,closeCount=0,recoveryMode='OBSERVED',readState='WAITING_TURN_COMPLETION',readMismatch=false,readError=false,closeMode='CLOSED';
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 ctx.setMissionGeometry(JSON.parse(fs.readFileSync(path.join(__dirname,'mission_geometry_modeler_r16_9.json'),'utf8')).geometry);
 const context={project_id:'P-recovery-r1691',object_id:'A',artifact_id:'A',revision:1,digest:'owner-source',selection_type:'artifact',label:'Selected source',record:{id:'A',name:'Selected source'},
  subject:{ref:{kind:'SOURCE_FILE',id:'core.py'},context:{}},project:{artifacts:[{id:'A',name:'Selected source',path:'core.py'}],relations:[]}};
 const old={run_id:'retired-old',revision:7,description:'Zakończona poprzednia misja',state:'TIMED_OUT',exchange_id:'old-exchange',canonical_request_id:'canonical-old',can_close_waiting:true,reason:'RETIRED_RUN_WAITING_FOR_EXACT_RESPONSE'};
 const recovery=()=>recoveryMode==='UNAVAILABLE'?{schema:'lion.development-recovery/v1',status:'UNAVAILABLE',items:[],reason:'BROWSER_READBACK_UNAVAILABLE'}:
  {schema:'lion.development-recovery/v1',status:'OBSERVED',items:recoveryMode==='OBSERVED'?[structuredClone(old)]:[],blocker_count:recoveryMode==='CLEAR'?0:1,unmatched_blocker_count:recoveryMode==='UNMATCHED'?1:0,scan_truncated:recoveryMode==='INCOMPLETE',historical_read_failures:0,external_send_count:0};
 const base={description:'Dodaj komentarz',execution_mode:'IMPLEMENT',state:'PREPARED',digest:'current-admission',revision:1,outline_policy:'LOCAL_OUTLINE_SAAS_PLAN_V1',
  source_pins:[{path:'core.py',sha256:'a'.repeat(64)}],branch:{nodes:context.project.artifacts,relations:[]},logical_fleet:[{id:'drone:analyst',name:'Analityk',provider:'LOCAL',state:'PROPOSED'}],
  task_outline:{proposal:{title:'Zachowany zarys LOCAL',summary:'Oryginalne zadanie i zakres pozostają bez zmian.',steps:[],needs:[],unknowns:[]},provenance:{input_digest:'local-input'}}};
 const api=async(url,args)=>{calls.push({url,args:args===undefined?undefined:structuredClone(args)});
  if(url.startsWith('/api/development/runs?'))return {items:[]};
  if(url==='/api/development/prepare'){currentRun={...structuredClone(base),id:args.id,description:args.description};return {run:structuredClone(currentRun)};}
  if(url==='/api/development/start'){startCount++;currentRun={...currentRun,state:'OUTLINE_READY',...(startCount>1?{reason:'CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK',saas_blocker:{reason:'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'}}:{})};return {run:structuredClone(currentRun)};}
  if(url==='/api/development/observe')return {run:structuredClone(currentRun)};
  if(url==='/api/development/recovery'){assert.equal(args,undefined);return recovery();}
  if(url==='/api/development/read-waiting'){
    readCount++;assert.deepStrictEqual(plain(args),{id:old.run_id,expected_revision:old.revision,expected_canonical_request_id:old.canonical_request_id});
    if(readError)throw Error('OWNER_READBACK_UNAVAILABLE');
    if(!readMismatch)old.revision++;
    return {schema:'lion.development-read-waiting/v1',readback:{run_id:old.run_id,exchange_id:old.exchange_id,canonical_request_id:readMismatch?'wrong-request':old.canonical_request_id,
      state:readState,answer_observed:readState==='ANSWER_OBSERVED',reason:'EXACT_OLD_OBSERVATION',external_send_count:0,...(readState==='ANSWER_OBSERVED'?{response:'Historical answer only'}:{})},
      run:{id:old.run_id,revision:old.revision,state:'TIMED_OUT',description:'MUST NEVER REPLACE CURRENT TASK'},recovery:recovery(),external_send_count:0};
  }
  if(url==='/api/development/close-waiting'){
    closeCount++;assert.deepStrictEqual(plain(args),{id:old.run_id,expected_revision:old.revision,expected_canonical_request_id:old.canonical_request_id});
    if(closeMode==='ERROR')throw Error('DEVELOPMENT_STALE_REVISION');
    if(closeMode==='CLOSED')recoveryMode='CLEAR';
    return {closed:closeMode==='CLOSED',reason:closeMode==='PENDING'?'OWNER_TERMINAL_PROOF_PENDING':null,retirement:{request_id:old.canonical_request_id,state:closeMode==='CLOSED'?'ABANDONED_NO_RESPONSE':'WAITING_OWNER_DELIVERY',answer_observed:false},
      run:{id:old.run_id,revision:old.revision,state:'TIMED_OUT',description:'MUST NEVER REPLACE CURRENT TASK'},recovery:recovery(),external_send_count:0};
  }
  throw Error('Unexpected API '+url);
 };
 const host=e('div','waiting-r1691',body),controller=ctx.mountBranchDevelopment({host,context,client:ctx.createBranchClient(api)});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 const row=()=>host.querySelector('[data-view-key="waiting:retired-old"]'),read=()=>host.querySelector('[data-read-waiting="retired-old"]'),close=()=>host.querySelector('[data-close-waiting="retired-old"]');
 const saved=()=>plain({id:controller.getState().mission?.id,goal:controller.getState().goal,digest:controller.getState().mission?.digest,outline:controller.getState().mission?.task_outline});
 q('bd-goal').value='Dodaj komentarz';await q('bd-goal').fire('input');await q('bd-start').click();await q('bd-start').click();const current=saved(),artifact=host.querySelector('[data-scene-node="artifact:core.py"]');
 assert.equal(startCount,2);assert.equal(readCount,0);assert(q('bd-start').textContent==='Uruchom flotę');assert(!q('bd-recovery-callout').hidden);assert(!q('bd-recovery-shell').open);
 assert(q('bd-workspace').childNodes.indexOf(q('bd-recovery-callout'))<q('bd-workspace').childNodes.indexOf(q('bd-mission-board')));
 await q('bd-open-recovery').click();assert(q('bd-recovery-shell').open);assert(read());assert(close());assert.equal(readCount,0);assert.equal(closeCount,0);assert.equal(startCount,2);
 mark('blocked_task_exposes_compact_recovery_entry_and_open_list_does_not_claim_or_invoke_readback');
 await read().click();assert.equal(readCount,1);assert.deepStrictEqual(saved(),current);assert(q('bd-recovery-callout').textContent.includes('Poprzednia misja zakończyła się, ale nie otrzymano odpowiedzi. Zakończ jej oczekiwanie, aby zwolnić transport.'));
 assert(q('bd-recovery-callout').textContent.includes(old.run_id));assert(q('bd-recovery-callout').textContent.includes(old.canonical_request_id));assert(q('bd-close-previous-waiting'));assert.equal(closeCount,0);assert.equal(startCount,2);
 assert(!q('bd-status').textContent.includes('wymaga odczytu'));assert(!q('bd-recovery').textContent.includes('Historical answer only'));assert(!close().disabled);
 mark('exact_targeted_pending_read_reports_no_answer_and_offers_explicit_close_without_replacing_or_starting_current_task');
 const identity=row().querySelector('details');identity.open=true;identity.querySelector('summary').focus();identity.querySelector('pre').scrollTop=19;
 await q('bd-read-previous-response').click();await controller.refresh();assert(q('bd-recovery-callout').textContent.includes('Zakończ jej oczekiwanie'));assert(!q('bd-status').textContent.includes('wymaga odczytu'));
 assert.strictEqual(row().querySelector('details'),identity);assert(identity.open);assert.equal(identity.querySelector('pre').scrollTop,19);assert.strictEqual(document.activeElement,identity.querySelector('summary'));assert.strictEqual(host.querySelector('[data-scene-node="artifact:core.py"]'),artifact);assert.deepStrictEqual(saved(),current);
 mark('successful_pending_read_remains_actionable_after_list_and_mission_refresh_with_json_and_geometry_stable');
 closeMode='PENDING';await q('bd-close-previous-waiting').click();assert.equal(closeCount,1);assert(close());assert(q('bd-status').textContent.includes('OWNER_TERMINAL_PROOF_PENDING'));assert.deepStrictEqual(saved(),current);assert.equal(startCount,2);
 closeMode='ERROR';await close().click();assert(q('bd-recovery').textContent.includes('DEVELOPMENT_STALE_REVISION'));assert(close());assert.deepStrictEqual(saved(),current);assert.equal(startCount,2);
 mark('pending_or_failed_close_preserves_exact_old_identity_and_current_admission_without_resend');
 readMismatch=true;await read().click();assert(q('bd-recovery').textContent.includes('DEVELOPMENT_READ_WAIT_IDENTITY_MISMATCH'));assert(!q('bd-recovery').textContent.includes('wrong-request'));assert.deepStrictEqual(saved(),current);readMismatch=false;
 readError=true;await read().click();assert(q('bd-recovery').textContent.includes('OWNER_READBACK_UNAVAILABLE'));assert(close());assert.deepStrictEqual(saved(),current);readError=false;
 mark('readback_identity_mismatch_and_transport_error_do_not_project_a_foreign_answer_or_discard_current_task');
 recoveryMode='UNAVAILABLE';await q('bd-read-previous-response').click();assert(q('bd-recovery').textContent.includes('Nie udało się odczytać stanu poprzednich wysyłek'));assert(!q('bd-recovery').textContent.includes('Nie ma otwartych oczekiwań'));assert(row());assert(close().disabled);assert(!q('bd-recovery-callout').hidden);
 recoveryMode='UNMATCHED';await q('bd-read-previous-response').click();assert(!row());assert(q('bd-recovery').textContent.includes('nie powiązano jej z zakończoną misją'));assert(!q('bd-recovery').textContent.includes('Transport nie zgłasza otwartych oczekiwań'));assert(!q('bd-recovery-callout').hidden);
 recoveryMode='INCOMPLETE';await q('bd-read-previous-response').click();assert(q('bd-recovery').textContent.includes('Odczyt historii jest niepełny'));assert(!q('bd-recovery-callout').hidden);
 mark('unavailable_unmatched_and_incomplete_observations_never_masquerade_as_zero_open_waits');
 recoveryMode='OBSERVED';await q('bd-read-previous-response').click();readState='READBACK_UNKNOWN';await read().click();assert(q('bd-status').textContent.includes('Stan poprzedniej wysyłki pozostaje nieznany'));assert(!host.querySelector('#bd-close-previous-waiting'));assert(!q('bd-recovery').textContent.includes('Historical answer only'));
 readState='READBACK_UNAVAILABLE';await read().click();assert(q('bd-status').textContent.includes('Jej wynik pozostaje niepotwierdzony'));assert.equal(startCount,2);assert.deepStrictEqual(saved(),current);
 mark('unknown_and_unavailable_targeted_reads_report_uncertainty_without_inventing_a_response');
 readState='TERMINAL_NO_RESPONSE';await read().click();assert(q('bd-status').textContent.includes('nie otrzymano odpowiedzi'));assert(q('bd-close-previous-waiting'));assert.equal(closeCount,2);assert.equal(startCount,2);
 mark('terminal_no_response_is_concrete_and_requires_explicit_exact_close');
 readState='ANSWER_OBSERVED';await read().click();assert(q('bd-status').textContent.includes('potwierdzenie odpowiedzi'));assert(q('bd-recovery').textContent.includes('Historical answer only'));assert(!host.querySelector('#bd-close-previous-waiting'));assert.deepStrictEqual(saved(),current);assert.equal(startCount,2);
 mark('observed_old_answer_is_shown_separately_and_does_not_become_current_mission_result');
 readState='WAITING_OWNER_DELIVERY';await read().click();closeMode='CLOSED';const oldRevision=old.revision;await q('bd-close-previous-waiting').click();assert.equal(closeCount,3);assert(!close());assert(q('bd-status').textContent.includes('„Uruchom flotę”'));assert(q('bd-status').textContent.includes('Nie wysłano nowego żądania'));
 assert(q('bd-recovery-callout').textContent.includes('Transport')||q('bd-recovery-callout').textContent.includes('Poprzednie oczekiwanie zakończone'));assert.deepStrictEqual(saved(),current);assert.equal(startCount,2);
 assert.equal(calls.filter(c=>c.url==='/api/development/close-waiting').at(-1).args.expected_revision,oldRevision);await controller.refresh();assert(!q('bd-status').textContent.includes('wymaga odczytu'));assert(q('bd-status').textContent.includes('„Uruchom flotę”'));
 mark('successful_close_uses_fresh_old_revision_and_guides_explicit_current_start_without_autoactivation');
 const reloadHost=e('div','waiting-reload-r1691',body),reloadRun=structuredClone(currentRun);let reloadReads=0;
 const stored={state:'WAITING_TURN_COMPLETION',answer_observed:false,closed:false,reason:'STORED_PENDING_ONLY',observed_at:'2026-10-21T13:00:00Z',qualification:'LAST_STORED_OBSERVATION;NOT_FRESH_OWNER_EVIDENCE'};
 const reloadRecovery=()=>({schema:'lion.development-recovery/v1',status:'OBSERVED',items:[{...structuredClone(old),can_close_waiting:true,last_readback:structuredClone(stored)}],blocker_count:1,unmatched_blocker_count:0});
 const reloadClient={...ctx.createBranchClient(api),async list(){return {items:[structuredClone(reloadRun)]};},async get(){return structuredClone(reloadRun);},async observe(){return structuredClone(reloadRun);},async recovery(){return reloadRecovery();},
   async readWaiting(item){reloadReads++;assert.equal(item.canonical_request_id,old.canonical_request_id);return {schema:'lion.development-read-waiting/v1',readback:{run_id:old.run_id,exchange_id:old.exchange_id,canonical_request_id:old.canonical_request_id,state:'WAITING_OWNER_DELIVERY',answer_observed:false,reason:'FRESH_EXACT_READ',external_send_count:0},run:{id:old.run_id},recovery:reloadRecovery(),external_send_count:0};}};
 const reloadController=ctx.mountBranchDevelopment({host:reloadHost,context:{...context,project_id:'P-reloaded-r1691'},client:reloadClient});await settle();await reloadHost.querySelector('[data-mission-id="'+reloadRun.id+'"]').click();
 const reloadBefore=plain(reloadController.getState().mission);await reloadHost.querySelector('#bd-open-recovery').click();
 assert(reloadHost.querySelector('#bd-recovery-callout').textContent.includes('Ostatni zapisany odczyt:'));assert(reloadHost.querySelector('#bd-recovery').textContent.includes('To zapis historyczny'));
 assert(reloadHost.querySelector('#bd-close-previous-waiting'));assert.equal(reloadReads,0);assert.equal(startCount,2);assert.deepStrictEqual(plain(reloadController.getState().mission),reloadBefore);
 mark('new_panel_mount_hydrates_exact_historical_pending_with_label_and_current_close_admission_without_read_or_task_replacement');
 await reloadHost.querySelector('[data-read-waiting="retired-old"]').click();assert.equal(reloadReads,1);assert(!reloadHost.querySelector('#bd-recovery-callout').textContent.includes('Ostatni zapisany odczyt:'));
 assert(reloadHost.querySelector('#bd-recovery').textContent.includes('FRESH_EXACT_READ'));await reloadHost.querySelector('#bd-read-previous-response').click();assert(reloadHost.querySelector('#bd-recovery').textContent.includes('FRESH_EXACT_READ'));assert(!reloadHost.querySelector('[data-view-key="recovery-read-result"]').textContent.includes('STORED_PENDING_ONLY'));
 assert.deepStrictEqual(plain(reloadController.getState().mission),reloadBefore);assert.equal(startCount,2);reloadController.destroy();
 mark('stored_annotation_never_overwrites_a_newer_explicit_readback_in_the_current_panel');
 assert(calls.filter(c=>c.url==='/api/development/read-waiting').every(c=>c.args.id===old.run_id&&c.args.expected_canonical_request_id===old.canonical_request_id));assert(!calls.some(c=>/resume|execute|dispatch/.test(c.url)));assert.equal(startCount,2);controller.destroy();assert.equal(timers.size,0);
 mark('all_targeted_readbacks_keep_exact_old_request_and_never_use_resume_execute_or_dispatch');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_CLIENT_AND_STRICT_DOM_NO_LIVE_TRANSPORT_OR_MODELS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
