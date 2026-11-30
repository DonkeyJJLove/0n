'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const file=path.join(__dirname,'../../src/lion_studio/web/problem-solving.js');
 const {problemExecution}=await import('data:text/javascript;base64,'+fs.readFileSync(file).toString('base64'));
 const run=wait=>({state:'OUTCOME_UNKNOWN',active_call:'call-owned',
  execution_status:{presentation_state:'RESPONSE_OBSERVATION_PAUSED',wait}});
 const session={qualification:'UI_HEURISTIC_NOT_MODEL_LIVENESS_OR_COMPLETION',
  native_thread_matches:true,generation_observed:'IDLE',observed_at:1793822000123};
 const paused=problemExecution(run({owner_readback:{turn_status:'PENDING',session_observation:session}}));
 assert.equal(paused.waiting,false);assert.equal(paused.stopped,true);
 assert(paused.text.includes('Stan pracy modelu jest nieustalony'));
 assert(paused.text.includes('Turn zwrotny: PENDING'));assert(paused.text.includes('bezczynny'));
 assert(paused.text.includes(new Date(session.observed_at).toISOString()));
 assert(!paused.text.includes('nadal oczekuje zakończenia odpowiedzi modelu'));
 const legacy=problemExecution(run({provider_progress:{stage:'WAITING_COGNITIVE_COMPLETION'}}));
 assert(legacy.text.includes('nieustalony'));assert(!legacy.text.includes('Wynik wysyłki pozostaje nieustalony'));
 const answered=problemExecution(run({owner_readback:{state:'RESPONDED',response_observed:true}}));
 assert(answered.text.includes('Właściciel zapisał odpowiedź'));assert(!answered.text.includes('Brak potwierdzonej odpowiedzi'));
 for(const bad of [{...session,native_thread_matches:false},{...session,observed_at:'bad'},
   {...session,qualification:'UNBOUND_UI'},{...session,generation_observed:'private draft'}]){
  const out=problemExecution(run({owner_readback:{session_observation:bad}}));
  assert(!out.text.includes('Obserwacja interfejsu SaaS'));assert(!out.text.includes('private draft'));
 }
 const generating=problemExecution(run({owner_readback:{session_observation:{...session,generation_observed:'GENERATING'}}}));
 assert(generating.text.includes('generowanie'));assert(generating.text.includes('nie potwierdza wyniku modelu'));
 const failed=problemExecution(run({owner_readback:{turn_status:'FAILED',state:'READBACK_UNKNOWN'}}));
 assert(failed.text.includes('Turn zwrotny: FAILED'));assert(!failed.text.includes('nadal oczekuje'));
 console.log(JSON.stringify({checks_count:10,status:'PASS',new_model_requests:0,new_missions:0}));
})().catch(error=>{console.error(error);process.exitCode=1});
