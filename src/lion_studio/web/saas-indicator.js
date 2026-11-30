/* The sidebar observes only the request submitted by this Broker view. */
const unverified = () => ({
 state:'unknown', label:'niezweryfikowany', detail:'Brak bieżącego odczytu odpowiedzi dla wysłanej dyspozycji w tym wątku.'
});
let active = null;
let reply = unverified();
let expires;

function publish(value) {
 reply = value;
 globalThis.dispatchEvent?.(new Event('lion:saas-indicator'));
}
export function clearSaasObservation() {
 active = null;
 clearTimeout(expires);
 publish(unverified());
}
export function startSaasObservation(plan) {
 clearSaasObservation();
 if (plan?.driver === 'SAAS' && plan.id && plan.session_id && plan.plan_digest)
  active = {request:plan.id, session:plan.session_id, digest:plan.plan_digest};
}
export function observeSaasTimeline(timeline) {
 if (!active) return;
 const row = timeline?.items?.[0];
 let value = unverified();
 if (timeline?.offset === 0 && timeline.session?.id === active.session &&
     row?.session_id === active.session && row.id === active.request &&
     row.plan_digest === active.digest && row.driver === 'SAAS') {
  const proof = row.transport_proof;
  const response = proof?.canonical_response_ref;
  const request = proof?.canonical_request;
  const pins = proof?.dispatch_pins;
  const thread = row.canonical_leg?.saas_thread;
  const matches = (left,right) => typeof left === 'string' && left.length > 0 && left === right;
  if (row.transport_state === 'DELIVERED' && row.send_count === 1 &&
      proof?.method === 'CANONICAL_DELIVERED_EVENT' && proof.response_transport === 'CHATGPT_SENTINELX_MCP' &&
      response?.provider === 'SAAS' && typeof response.event_id === 'string' && response.event_id &&
      matches(response.message_id,row.canonical_response_message_id) && matches(response.conversation_id,row.canonical_conversation_id) &&
      matches(pins?.conversation_id,response.conversation_id) && matches(pins.request_id,row.canonical_request_id) &&
      thread?.state === 'BOUND_AND_SENT' && thread.source === 'CANONICAL_USER_DISPATCH_EVIDENCE' &&
      matches(thread.external_thread_ref,row.canonical_thread_ref) && matches(thread.request_id,pins.request_id) &&
      matches(thread.conversation_id,pins.conversation_id) && matches(thread.request_message_id,pins.request_message_id) &&
      matches(request?.message_id,row.canonical_request_message_id) && matches(pins.request_message_id,request.message_id) &&
      matches(request.lane_id,row.canonical_lane_id) && matches(pins.lane_id,request.lane_id) &&
      matches(request.context_digest,row.canonical_context_digest) && matches(pins.context_digest,request.context_digest) &&
      matches(request.correlation_id,row.canonical_correlation_id) && Number.isInteger(request.binding_epoch) &&
      request.binding_epoch > 0 && request.binding_epoch === row.canonical_binding_epoch && pins.binding_epoch === request.binding_epoch) {
   // Re-reading a completed row must not indefinitely renew a live signal.
   active.firstDeliveryAt ??= Date.now();
   if (Date.now() - active.firstDeliveryAt < 30000)
    value = {state:'ok',label:'odpowiedź potwierdzona',detail:'Właściciel rozmowy potwierdził dostarczenie odpowiedzi SaaS dla '+active.request+'.'};
   else
    value = {state:'unknown',label:'wynik historyczny',detail:'Ostatnie potwierdzenie dla '+active.request+' odczytano o '+new Date(active.firstDeliveryAt).toLocaleTimeString('pl-PL')+'.'};
  } else if (row.send_count === 1 && row.canonical_readback_status === 'OBSERVED' &&
             ['QUEUED','SUBMIT_INTENT','SEND_UNKNOWN','FAILED'].includes(row.transport_state)) {
   const relay = row.canonical_leg?.response_relay;
   const code = relay?.request_id && relay.request_id === row.canonical_request_id ? relay.error || relay.last_failure?.code : null;
   const failure = typeof code === 'string' && /^[A-Z][A-Z_0-9]{0,127}$/.test(code) ? ' Ostatni błąd powrotu: '+code+'.' : '';
   value = {state:'waiting',label:'brak odpowiedzi',detail:'Dla '+active.request+' odnotowano próbę wysłania. W ostatnim odczycie właściciela brak potwierdzenia dostarczenia.'+failure};
  }
 }
 clearTimeout(expires);
 // The mounted Broker normally refreshes its exact timeline every 2.5 seconds.
 if (value.state !== 'unknown') expires = setTimeout(()=>publish(unverified()), 15000);
 publish(value);
}
export function saasReplyIndicator() { return reply; }
