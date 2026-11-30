import test from 'node:test';
import assert from 'node:assert/strict';
import {clearSaasObservation, startSaasObservation, observeSaasTimeline, saasReplyIndicator}
 from '../src/lion_studio/web/saas-indicator.js';

const plan = {id:'current',session_id:'selected',plan_digest:'plan',driver:'SAAS'};
function delivered() {
 const request = {message_id:'user',lane_id:'lane',correlation_id:'correlation',context_digest:'context',binding_epoch:2};
 const pins = {request_id:'canonical',conversation_id:'conv',request_message_id:'user',
  lane_id:'lane',context_digest:'context',binding_epoch:2};
 return {offset:0,session:{id:'selected'},items:[{...plan,send_count:1,transport_state:'DELIVERED',
  canonical_thread_ref:'native',canonical_leg:{saas_thread:{...pins,external_thread_ref:'native',state:'BOUND_AND_SENT',source:'CANONICAL_USER_DISPATCH_EVIDENCE'}},
  canonical_conversation_id:'conv',canonical_response_message_id:'assistant',canonical_request_id:'canonical',
  canonical_request_message_id:'user',canonical_context_digest:'context',canonical_lane_id:'lane',
  canonical_correlation_id:'correlation',canonical_binding_epoch:2,
  transport_proof:{method:'CANONICAL_DELIVERED_EVENT',response_transport:'CHATGPT_SENTINELX_MCP',
   canonical_request:request,dispatch_pins:pins,canonical_response_ref:{provider:'SAAS',event_id:'event',message_id:'assistant',conversation_id:'conv'}}}]};
}
test('only the current request with a consistent owner delivery can confirm the return', t=>{
 t.after(clearSaasObservation);
 observeSaasTimeline(delivered());
 assert.equal(saasReplyIndicator().state,'unknown');
 startSaasObservation(plan);
 observeSaasTimeline(delivered());
 assert.equal(saasReplyIndicator().state,'ok');
 for(const change of [
  page=>{page.offset=50;},page=>{page.session.id='elsewhere';},page=>{page.items[0].session_id='elsewhere';},
  page=>{page.items[0].id='earlier';},page=>{page.items[0].plan_digest='different';},
  page=>{delete page.items[0].canonical_leg;},page=>{page.items[0].canonical_thread_ref='other-native';},
  page=>{page.items[0].send_count=0;},page=>{page.items[0].transport_proof.method='MODEL_PROPOSAL';},
  page=>{page.items[0].transport_proof.canonical_response_ref.provider='LOCAL';},
  page=>{page.items[0].transport_proof.canonical_response_ref.conversation_id='other';},
  page=>{page.items[0].transport_proof.dispatch_pins.request_message_id='earlier';},
  page=>{page.items[0].transport_proof.dispatch_pins.binding_epoch++;},
  page=>{page.items[0].transport_proof.dispatch_pins=undefined;},
  page=>{page.items[0].canonical_response_message_id='another';},
  page=>{page.items[0].transport_proof.canonical_request.correlation_id='other';}]){
  const page=delivered();change(page);observeSaasTimeline(page);assert.equal(saasReplyIndicator().state,'unknown');
 }
});
test('readback with an admitted attempt can show no confirmed response', t=>{
 t.after(clearSaasObservation);startSaasObservation(plan);
 const page=delivered(), row=page.items[0];
 delete row.transport_proof;row.transport_state='QUEUED';row.canonical_readback_status='OBSERVED';
 observeSaasTimeline(page);assert.equal(saasReplyIndicator().label,'brak odpowiedzi');
 row.canonical_readback_status='UNAVAILABLE';observeSaasTimeline(page);assert.equal(saasReplyIndicator().state,'unknown');
});
test('expired, historical and unmounted observations cannot give a current green indicator', t=>{
 t.after(clearSaasObservation);t.mock.timers.enable({apis:['Date','setTimeout'],now:100});
 startSaasObservation(plan);observeSaasTimeline(delivered());assert.equal(saasReplyIndicator().state,'ok');
 t.mock.timers.tick(15001);assert.equal(saasReplyIndicator().state,'unknown');
 t.mock.timers.tick(15000);observeSaasTimeline(delivered());assert.equal(saasReplyIndicator().label,'wynik historyczny');
 clearSaasObservation();observeSaasTimeline(delivered());assert.equal(saasReplyIndicator().state,'unknown');
});
test('the route and the receipt are displayed independently', async t=>{
 t.after(clearSaasObservation);clearSaasObservation();
 const {projectIndicators}=await import('../src/lion_studio/web/modeler-layout.js');
 for(const [runtime,expected] of [
  [undefined,'niezweryfikowany'],[{status:'READY'},'dostępny lokalnie'],
  [{status:'BLOCKED',reason:'CANONICAL_NODE_TRANSPORT_NOT_READY'},'niedostępny']]){
  const rows=projectIndicators(null,{runtime});
  assert.equal(rows.find(row=>row.id==='saas-route').label,expected);
  assert.equal(rows.find(row=>row.id==='saas').state,'unknown');
 }
});
