const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(__dirname,'r13_self_model_ui.cjs'),'utf8');
async function exercise({fs,path,vm,assert,root,document,body,Element}) {
  const requests=[],timers=new Map();let next=0;
  document.createTextNode=text=>{const node=new Element('text');node.textContent=text;return node;};
  document.createElementNS=(_,tag)=>new Element(tag);
  const window={LionStudio:{async apiWorkbench(endpoint,body){
    assert.equal(body,undefined,'opening details must not post');requests.push(endpoint);
    if(endpoint==='/api/canonical/status')return {status:'READY',session:{session_observed:'COMPOSER_OBSERVED'}};
    assert.equal(endpoint,'/api/runtime/status');return {services:{local_model:{status:'CONNECTED'}}};
  }}};
  const ctx=vm.createContext({document,window,structuredClone,URL,console,crypto:{randomUUID:()=>'fixture-run'},setInterval(fn){timers.set(++next,fn);return next;},clearInterval(id){timers.delete(id);}});
  // Both independent browser modules have lexically isolated bindings.
  for(const name of ['canonical-connection','problem-solving']){
    const source=fs.readFileSync(path.join(root,'src/lion_studio/web',name+'.js'),'utf8').replace(/^export /gm,'');
    vm.runInContext('{'+source+(name==='problem-solving'?'\nglobalThis.problemExecution=problemExecution;globalThis.mountProblemSolving=mountProblemSolving;':'')+'\n}',ctx);
  }
  const run={id:'fixture-run',goal:'Cel testowy',state:'DEFERRED',revision:1,step:1,artifacts:{},nodes:{},budget:{},events:[],
    defer:{reason:'PROVIDER_CONNECTION_BLOCKED',missing:{status:'PROVIDER_CONNECTION_BLOCKED',provider:'SAAS',call_id:'fixture-call',external_send_count:0,
      reason:'CANONICAL_CONNECTION_BLOCKED: CANONICAL_COMPONENTS_UNAVAILABLE',receipt:{state:'FAILED',request_id:'fixture-call',canonical_request_id:null,
      send_count:0,canonical_status:'PREPARATION_BLOCKED',preparation_refusal:{schema:'lion.problem-saas-preparation-refusal/v1',invocation_context_digest:'fixture-context',
      request_id:'fixture-call',execute_called:false,broker_state:'NOT_FOUND',external_send_count:0,authority_effect:'NONE'}}}},
    calls:[{id:'fixture-call',context_digest:'fixture-context',provider:'SAAS',purpose:'REASON',status:'REJECTED',dispatch_started:true}]};
  const text=value=>ctx.problemExecution(value).text;
  for(const [reason,intended] of [ ['LOGIN_REQUIRED','zalogowania'],['CANONICAL_SESSION_NOT_OBSERVED','nie potwierdziło sesji'],
    ['EXACT_UNRESOLVED_SEND_REQUIRES_READBACK','wcześniejsza wysyłka'], ['CANONICAL_SCOPED_SAAS_TRANSPORT_UNAVAILABLE','transport SaaS'],
    ['UNKNOWN_PRIVATE_DIAGNOSTIC','Brak rozpoznanej przyczyny'] ]) {
    const copy=structuredClone(run);copy.defer.missing={status:'PROVIDER_CONNECTION_BLOCKED',provider:'SAAS',reason};
    assert(text(copy).includes(intended));assert(!text(copy).includes('zero wysyłek'));assert(!text(copy).includes('UNKNOWN_PRIVATE_DIAGNOSTIC'));
  }
  for(const alter of [v=>v.defer.missing.receipt.request_id='other',v=>v.calls[0].context_digest='other',v=>delete v.defer.missing.receipt,
    v=>v.defer.missing.receipt.canonical_request_id='other',v=>v.defer.missing.receipt.preparation_refusal.execute_called=true]){
    const copy=structuredClone(run);alter(copy);assert(!text(copy).includes('zero wysyłek'));
  }
  const historical={state:'DEFERRED',defer:{reason:'PROVIDER_CONNECTION_BLOCKED'}};
  assert(text(historical).includes('Brak rozpoznanej przyczyny'));assert(!text(historical).includes('undefined'));
  const unrelated={...historical,calls:[{id:'other',provider:'SAAS',outcome_summary:{status:'REJECTED',reason:'LOGIN_REQUIRED'}}]};
  assert(!text(unrelated).includes('zalogowania'));
  const stale={...historical,defer:{...historical.defer,missing:{call_id:'current'}},provider_availability:{provider:'SAAS',status:'PROVIDER_CONNECTION_BLOCKED',call_id:'other',reason:'LOGIN_REQUIRED'}};
  assert(!text(stale).includes('zalogowania'));
  const admission={...historical,calls:[{id:'one',provider:'SAAS',admission_failure:{status:'PROVIDER_CONNECTION_BLOCKED',provider:'SAAS',reason:'LOGIN_REQUIRED'}}]};
  assert(text(admission).includes('zalogowania'));admission.calls.push({...admission.calls[0],id:'two'});assert(!text(admission).includes('zalogowania'));
  const source=()=>JSON.stringify(run),before=source();
  let prepares=0;
  const client={listProblems:async()=>({items:[]}),prepareProblem:async()=>{prepares++;return structuredClone(run);}};
  const host=new Element('section');body.append(host);
  const operator=ctx.mountProblemSolving({host,context:{subject:{ref:{kind:'SOURCE_FILE',id:'fixture.py'}}},client,initialGoal:'Cel testowy'});
  async function settle(){for(let i=0;i<80;i++)await Promise.resolve();}
  await settle();const link=host.querySelector('button[aria-controls]');assert(link.hidden);
  await host.querySelector('#ps-prepare').click();await settle();assert.equal(prepares,1);
  const status=host.querySelector('.ps-status');assert(status.textContent.includes('usług połączenia SaaS była niedostępna'));
  assert(!status.textContent.includes('logowania')&&!status.textContent.includes('wcześniejsza wysyłka'));assert(status.textContent.includes('zero wysyłek'));
  assert.equal(link.hidden,false);const panel=host.querySelector('#'+link.getAttribute('aria-controls'));assert(!panel.open);
  const beforeOpen=requests.length;await link.click();await settle();assert(panel.open);assert.equal(document.activeElement,panel.querySelector('summary'));
  assert.deepEqual(requests.slice(beforeOpen),['/api/canonical/status','/api/runtime/status']);assert(panel.textContent.includes('SaaS: gotowy'));
  assert(status.textContent.includes('była niedostępna'));assert.equal(before,source());assert.equal(prepares,1);operator.destroy();
  const staleAdapter={state:'OUTCOME_UNKNOWN',reason:'PROBLEM_ADAPTER_CONTRACT_CHANGED'};
  const idle=ctx.problemExecution(staleAdapter);
  assert(idle.contextBlocked);
  for(const detail of ['wcześniejszej wersji','na dysku','ponownie proces Studio','Nowe zadanie','Przygotuj program'])
    assert(idle.text.includes(detail));
  const pending=ctx.problemExecution({...staleAdapter,active_call:'sent-once',execution_status:{exact_readback_only:true}});
  assert(!pending.contextBlocked);
  assert(pending.text.includes('Odczytaj wywołanie'));
  assert(!pending.text.includes('uruchom ponownie'));
  const publication=ctx.problemExecution({...staleAdapter,source_publication_plans:['existing-plan']});
  assert(!publication.contextBlocked);
  assert(publication.text.includes('zapisanej publikacji'));

  const blockedHost=new Element('section');
  body.append(blockedHost);
  let attempts=0;
  const blockedClient={...client,async prepareProblem(){attempts++;throw Error('PROBLEM_ADAPTER_PROCESS_RESTART_REQUIRED');}};
  const blocked=ctx.mountProblemSolving({host:blockedHost,context:{subject:{ref:{kind:'SOURCE_FILE',id:'other.py'}}},client:blockedClient,initialGoal:'Sprawdź wersję'});
  await settle();
  await blockedHost.querySelector('#ps-prepare').click();
  await settle();
  const message=blockedHost.querySelector('.ps-status').textContent;
  assert.equal(attempts,1);
  assert(message.includes('procesie Studio')&&message.includes('na dysku')&&message.includes('Przygotuj program'));
  blocked.destroy();
}
const setup=harness.slice(0,harness.indexOf('const catalog='));
Function('require','__dirname','exercise',setup+'\nasync function settle(){for(let i=0;i<60;i++)await Promise.resolve();}\nexercise({fs,path,vm,assert,root,document,body,Element}).catch(e=>{console.error(e);process.exitCode=1;});')(require,__dirname,exercise);
