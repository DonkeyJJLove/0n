/* Production forecast and timeout view with the established strict DOM.
 * This test observes controls and node identity, not browser pixels or SaaS. */
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
const tests=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 const checks=[],mark=name=>checks.push(name);
 document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
 const timers=new Map();let timerSerial=0,uuid=0,current=null,starts=0;
 const ctx=vm.createContext({document,window:{dispatchEvent(){}},structuredClone,URL,crypto:{randomUUID:()=>String(++uuid)},console,
  Event:class{constructor(type){this.type=type;}},CustomEvent:class{constructor(type,init={}){this.type=type;this.detail=init.detail;}},
  setInterval:fn=>{timers.set(++timerSerial,fn);return timerSerial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/branch-development.js'),'utf8').replace(/^export /gm,''),ctx);
 const context={project_id:'P-forecast',object_id:'A',artifact_id:'A',revision:1,digest:'source-a',selection_type:'artifact',label:'Launcher',
  subject:{ref:{kind:'SOURCE_FILE',id:'run_studio.py'},context:{}},project:{artifacts:[{id:'A',name:'Launcher',parent_id:null}],relations:[]}};
 const forecast={context_packet_count:0,total_calls:1,data_characters:2600,source_file_count:2,source_bytes:950,qualification:'PRE_START_CALL_COUNT_FORECAST'};
 const base={description:'Add comment',execution_mode:'IMPLEMENT',state:'PREPARED',digest:'program',revision:1,planning_transport:forecast,prompt_preview:'LPCL/1.2',
  source_pins:[{path:'run_studio.py',sha256:'a'.repeat(64)}],branch:{nodes:[{id:'A',name:'Launcher'}],relations:[]},
  logical_fleet:[{id:'drone:architect',name:'Architekt',provider:'SAAS',state:'AWAITING_SAAS'}]};
 const client={async list(){return {items:[]};},async prepare(args){current={...structuredClone(base),id:args.id};return structuredClone(current);},
  async start(run){starts++;current={...run,state:'RUNNING'};return structuredClone(current);},async get(){return structuredClone(current);}};
 const host=e('div','forecast-test',body),controller=ctx.mountBranchDevelopment({host,context,client});await settle();
 const q=id=>{const node=host.querySelector('#'+id);assert(node,'Missing '+id);return node;};
 q('bd-goal').value='Add comment';await q('bd-goal').fire('input');await q('bd-preview').click();
 const preview=q('bd-preview-result').querySelector('.bd-planning-transport');assert(preview);
 assert(preview.textContent.includes('1 tura'));assert(preview.textContent.includes('pakiety kontekstu: 0'));assert(preview.textContent.includes('Pliki: 2'));
 assert(preview.textContent.includes('źródła: 950 B'));assert(preview.textContent.includes('dane: 2600 znaków'));assert.equal(starts,0);
 mark('preview_shows_zero_context_packets_as_one_planning_turn_before_start');
 assert(preview.textContent.includes('obliczona przed wysłaniem'));assert(preview.textContent.includes('Wykonanie i czas są mierzone osobno'));
 assert(!/szacunkowo jeszcze|średnia|minut|sekund/.test(preview.textContent));mark('forecast_is_qualified_as_call_count_without_eta_or_execution_claim');
 await q('bd-start').click();const fleet=q('bd-progress').querySelector('.bd-fleet');assert(fleet.querySelector('.bd-planning-transport'));assert.equal(starts,1);
 const forecastDetails=fleet.querySelector('.bd-planning-transport').querySelector('details');forecastDetails.open=true;forecastDetails.querySelector('summary').focus();forecastDetails.querySelector('pre').scrollTop=12;
 const solid=host.querySelector('[data-scene-node="drone:architect"]');assert(solid);
 current.planning_transport={...forecast,context_packet_count:5,total_calls:6,data_characters:11200};await controller.refresh();
 const refreshed=fleet.querySelector('.bd-planning-transport');assert(refreshed.textContent.includes('6 tur'));assert(refreshed.textContent.includes('pakiety kontekstu: 5'));assert(refreshed.textContent.includes('11200 znaków'));
 assert.strictEqual(refreshed.querySelector('details'),forecastDetails);assert(forecastDetails.open);assert.equal(forecastDetails.querySelector('pre').scrollTop,12);assert.strictEqual(document.activeElement,forecastDetails.querySelector('summary'));
 assert.strictEqual(host.querySelector('[data-scene-node="drone:architect"]'),solid);mark('fleet_forecast_updates_in_place_preserving_json_focus_scroll_and_3d_node');
 const literal='<img src=x onerror="bad()"> Odpowiedź nie wróciła w budżecie planowania.';
 current={...current,state:'TIMED_OUT',timeout_diagnosis:{message:literal,code:'PLANNING_TIME_BUDGET',context_packet_count:5}};await controller.refresh();
 const diagnosis=q('bd-progress').querySelector('.bd-timeout-diagnosis');assert(diagnosis);assert(diagnosis.textContent.includes(literal));assert(!diagnosis.querySelector('img'));
 assert(q('bd-start').disabled);mark('timeout_message_is_literal_text_and_does_not_offer_implicit_retry');
 const timeoutDetail=diagnosis.querySelector('details');timeoutDetail.open=true;timeoutDetail.querySelector('pre').scrollTop=8;await controller.refresh();
 assert.strictEqual(q('bd-progress').querySelector('.bd-timeout-diagnosis').querySelector('details'),timeoutDetail);assert(timeoutDetail.open);assert.equal(timeoutDetail.querySelector('pre').scrollTop,8);
 mark('timeout_json_disclosure_stays_open_across_status_readback');
 delete current.planning_transport;delete current.timeout_diagnosis;await controller.refresh();
 assert(!q('bd-progress').querySelector('.bd-planning-transport'));assert(!q('bd-progress').querySelector('.bd-timeout-diagnosis'));assert(q('bd-progress').textContent.includes('Przekroczono czas oczekiwania'));
 assert.equal(timers.size,1);controller.destroy();assert.equal(timers.size,0);mark('older_missions_without_forecast_or_diagnosis_remain_readable');
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_UI_WITH_STRICT_DOM_NOT_NATIVE_PIXELS_OR_LIVE_SAAS',checks_count:checks.length,checks}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+tests)(require,__dirname);
