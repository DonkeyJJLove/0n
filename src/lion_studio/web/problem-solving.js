/* A stable projection of the adaptive mission; no model/transport owner. */
const mountConnection=host=>{if(globalThis.LionCanonicalConnection)return globalThis.LionCanonicalConnection.mount(host);host.textContent='Połączenie: moduł jeszcze niedostępny. Odśwież aplikację.';};

// Exact goal input carrier; textarea is a display/editor projection only.
export const GOAL_MAX_CHARACTERS=65536,GOAL_MAX_BYTES=131072;
export function goalMetrics(value){
  const characters=Array.from(value).length,bytes=new TextEncoder().encode(value).length;
  const malformed=Array.from(value).some(ch=>ch.length===1&&ch.charCodeAt(0)>=0xd800&&ch.charCodeAt(0)<=0xdfff);
  const error=malformed?'Niepoprawne kodowanie Unicode.':value.includes('\0')?'Cel zawiera niedozwolony znak NUL.':
    !value.trim()?'Opisz oczekiwany rezultat.':characters>GOAL_MAX_CHARACTERS||bytes>GOAL_MAX_BYTES?
      'Cel przekracza limit pełnego wejścia. Zachowano cały tekst; nie przygotowano misji.':'';
  return {characters,bytes,error};
}
export function goalDisplay(value){return value.replace(/\r\n?/g,'\n');}
function literalOffset(value,displayOffset){
  let raw=0,display=0;
  while(raw<value.length&&display<displayOffset){
    raw+=value[raw]==='\r'&&value[raw+1]==='\n'?2:1;display++;
  }
  return raw;
}
export function replaceGoalRange(raw,start,end,insert){
  return raw.slice(0,literalOffset(raw,start))+insert+raw.slice(literalOffset(raw,end));
}
export function editGoal(raw,display){
  const prior=goalDisplay(raw);
  if(prior===display)return raw;
  let start=0,endOld=prior.length,endNew=display.length;
  while(start<endOld&&start<endNew&&prior[start]===display[start])start++;
  while(endOld>start&&endNew>start&&prior[endOld-1]===display[endNew-1]){endOld--;endNew--;}
  return replaceGoalRange(raw,start,endOld,display.slice(start,endNew));
}
export async function goalPin(value){
  const metrics=goalMetrics(value);
  if(metrics.error)throw Error(metrics.error);
  const raw=new TextEncoder().encode(value);
  const hash=await crypto.subtle.digest('SHA-256',raw);
  return {schema:'lion.operator-goal-input/v1',encoding:'UTF-8',characters:metrics.characters,
    bytes:metrics.bytes,sha256:Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('')};
}
export function decodeGoalFile(raw){
  const value=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(raw);
  const encoded=new TextEncoder().encode(value);
  if(encoded.length!==raw.byteLength||encoded.some((n,i)=>n!==raw[i]))throw Error('Nie można zachować dokładnych bajtów dokumentu.');
  return value;
}

const sessions=new Map();
const ended=run=>['RESULT_READY','DEFERRED','CANCELLED','TIMED_OUT'].includes(run?.state);
const captions={PREPARED:'Program gotowy do uruchomienia',REASONING:'Rozważanie następnego działania',
  OPERATING:'Praca nad wybranym podproblemem',OUTCOME_UNKNOWN:'Potrzebny dokładny odczyt wywołania',
  FINISHING:'Sprawdzenie i publikacja wyniku',RESULT_READY:'Wynik zachowany',DEFERRED:'Misja zatrzymana',
  CANCELLED:'Anulowano',TIMED_OUT:'Wyczerpano budżet czasu'};
const eventFailures={FAILED:'Nie wykonano',REJECTED:'Odrzucono',REJECTED_PROPOSAL:'Odrzucono propozycję',
  PROVIDER_UNAVAILABLE:'Wykonawca niedostępny',TRUNCATED:'Wynik ucięty'};

export function problemEventText(event={}) {
  const failure=eventFailures[event.status];
  const diagnostic=(failure||event.state==='DEFERRED')&&
    (typeof event.reason==='string'?event.reason:typeof event.error_type==='string'?event.error_type:'');
  const reason=diagnostic?diagnostic.replace(/\s+/g,' ').trim():'';
  // The owner retains the complete observation. The live log shows enough to
  // distinguish the failed contract without flooding its compact scroll area.
  const bounded=reason.length>400?reason.slice(0,399)+'…':reason;
  return (event.message||'')+(failure?' · '+failure:'')+(bounded?' · '+bounded:'');
}

export function problemPerspectives(run={}) {
  const rows=run.briefs||[],accepted=rows.filter(row=>row.value&&typeof row.value==='object');
  const current=accepted.at(-1)||null;
  const perspective=[...accepted].reverse().find(row=>['hypothesis','counter_hypothesis','falsifier']
    .some(key=>typeof row.value[key]==='string'&&row.value[key].trim()))||null;
  return {current,perspective,rejected:rows.at(-1)?.rejected?rows.at(-1):null};
}

function responsePauseText(wait={}) {
  const owner=wait.owner_readback||{},progress=wait.provider_progress||{};
  const status=owner.turn_status||progress.turn_status;
  const session=owner.session_observation||progress.session_observation;
  const answered=owner.state==='RESPONDED'&&owner.response_observed===true;
  let text='Upłynął czas obserwacji odpowiedzi SaaS. '+(answered?
    'Właściciel zapisał odpowiedź; jej odbiór przez aplikację wymaga uzgodnienia. ':
    'Brak potwierdzonej odpowiedzi. Stan pracy modelu jest nieustalony. ');
  if(typeof status==='string'&&/^[A-Z][A-Z_0-9]{0,47}$/.test(status))text+='Turn zwrotny: '+status+'. ';
  if(session?.qualification==='UI_HEURISTIC_NOT_MODEL_LIVENESS_OR_COMPLETION'&&
      session.native_thread_matches===true&&['IDLE','GENERATING'].includes(session.generation_observed)&&
      Number.isSafeInteger(session.observed_at)&&session.observed_at>=0&&session.observed_at<=8640000000000000)
    text+='Obserwacja interfejsu SaaS: '+(session.generation_observed==='IDLE'?'bezczynny':'generowanie')+
      ' ('+new Date(session.observed_at).toISOString()+'); nie potwierdza wyniku modelu. ';
  return text+'Odczytaj to samo wywołanie lub zatrzymaj misję i uzgodnij oczekiwanie.';
}

function connectionRefusalText(run) {
  const blocked=value=>value?.status==='PROVIDER_CONNECTION_BLOCKED'&&(!value.provider||value.provider==='SAAS');
  const calls=Array.isArray(run.calls)?run.calls:[];
  const missing=run.defer?.missing;
  const bound=missing?.call_id||missing?.reason?.call_id;
  const availability=run.provider_availability;
  const failure=blocked(missing)?missing:
    blocked(availability)&&(!bound||availability.call_id===bound)?availability:null;
  const id=bound||failure?.call_id||failure?.reason?.call_id;
  // A run can have several SaaS calls. Only an explicitly bound call or a
  // unique, typed admission refusal can explain this stop.
  const candidates=calls.filter(row=>row?.provider==='SAAS'&&blocked(row.admission_failure));
  const call=id?calls.find(row=>row?.provider==='SAAS'&&row.id===id):candidates.length===1?candidates[0]:null;
  const record=failure||call?.admission_failure;
  const cause=record?.reason?.reason??record?.reason??(typeof missing==='string'?missing:null)??
    (call?.outcome_summary?.status==='REJECTED'?call.outcome_summary.reason:null);
  const code=typeof cause==='string'?cause:typeof cause?.code==='string'?cause.code:'';
  const short=code.replace(/^CANONICAL_CONNECTION_BLOCKED:\s*/,'');
  const labels={
    CANONICAL_COMPONENTS_UNAVAILABLE:'Podczas wywołania co najmniej jedna z usług połączenia SaaS była niedostępna.',
    CANONICAL_SCOPED_SAAS_TRANSPORT_UNAVAILABLE:'Przypisany transport SaaS był niedostępny.',
    PROBLEM_SAAS_TRANSPORT_UNAVAILABLE_BEFORE_ADMISSION:'Transport SaaS był niedostępny przed przyjęciem wywołania.',
    CANONICAL_NODE_TRANSPORT_NOT_READY:'Transport SaaS nie był gotowy.',
    LOGIN_REQUIRED:'Sesja SaaS wymagała zalogowania.',
    CANONICAL_SESSION_NOT_OBSERVED:'Studio nie potwierdziło sesji SaaS.',
    EXACT_UNRESOLVED_SEND_REQUIRES_READBACK:'W chwili odmowy wcześniejsza wysyłka SaaS wymagała odczytu jej wyniku.'};
  let text=Object.hasOwn(labels,short)?labels[short]:code.startsWith('CANONICAL_CONNECTION_TIMEOUT:')?
    'Upłynął czas przygotowania połączenia SaaS.':'Połączenie SaaS zostało wstrzymane. Brak rozpoznanej przyczyny w zapisie misji.';
  const receipt=record?.receipt,proof=receipt?.preparation_refusal,request=record?.call_id||call?.id;
  if(typeof request==='string'&&request&&receipt?.request_id===request&&receipt.state==='FAILED'&&
      receipt.canonical_status==='PREPARATION_BLOCKED'&&receipt.canonical_request_id===null&&receipt.send_count===0&&
      proof?.schema==='lion.problem-saas-preparation-refusal/v1'&&proof.request_id===request&&
      proof.broker_state==='NOT_FOUND'&&proof.execute_called===false&&proof.external_send_count===0&&proof.authority_effect==='NONE'&&
      typeof call?.context_digest==='string'&&call.context_digest&&proof.invocation_context_digest===call.context_digest)
    text+=' Potwierdzenie tego wywołania wskazuje zero wysyłek.';
  return text;
}

function adapterConflictText(reason,run={}) {
  if(reason==='PROBLEM_ADAPTER_PROCESS_RESTART_REQUIRED')
    return 'Przygotowanie zablokowane. Wersja adaptera w tym procesie Studio nie odpowiada plikom na dysku. Po uzgodnieniu trwających operacji uruchom ponownie proces Studio i wybierz „Przygotuj program”.';
  if(reason!=='PROBLEM_ADAPTER_CONTRACT_CHANGED')return null;
  const message='Misja korzysta z wcześniejszej wersji adaptera. Kod adaptera zmienił się na dysku. ';
  if(run.active_call)return message+'Odczytaj wyłącznie zapisane wywołanie przez „Odczytaj wywołanie”.';
  if(run.source_publication_plans?.length)return message+'Uzgodnij wynik zapisanej publikacji przez „Odczytaj wywołanie”.';
  return message+'W tej misji nie ma operacji w toku. Po zakończeniu innych operacji uruchom ponownie proces Studio, wybierz „Nowe zadanie” i „Przygotuj program”. Historia misji pozostaje dostępna.';
}

function publicationExpired(run) {
  return Number.isFinite(run.deadline_unix) && Date.now() / 1000 > run.deadline_unix;
}

const publicationReasons={
  META_SBOM_APPROVAL_REQUIRED:'Oczekuje na decyzję operatora',
  META_SBOM_PAUSED:'Operator wstrzymał obsługę zapisów',
  META_SBOM_REVOKED:'Operator cofnął dopuszczenie',
  META_SBOM_STALE:'Źródła zmieniły się od utworzenia wniosku',
  META_SBOM_NEEDS_REVIEW:'Wymaga przeglądu operatora',
  META_SBOM_MANDATE_MISMATCH:'Zakres wniosku jest niezgodny z mandatem',
  APPROVED:'Dopuszczony do wykonania', UNENROLLED:'Poza zakresem ochrony'
};

function publishedSourceRows(run){
  const result=run.publication||{};
  const rows=new Map((result.readback||[]).map(file=>[file.path,{path:file.path,sha256:file.sha256}]));
  const receipts=result.receipts||run.source_publication_receipts||
    (result.readbacks||run.publication_readback||[]).flatMap(plan=>plan.receipts||[]);
  for(const receipt of receipts){
    if(receipt.kind!=='EXECUTE'||receipt.status!=='APPLIED'||!receipt.path)continue;
    rows.set(receipt.path,{...rows.get(receipt.path),path:receipt.path,receipt:receipt.receipt_id,digest:receipt.meta_sbom_digest});
  }
  return [...rows.values()];
}

export function problemExecution(run={}) {
  if(run.state==='WAITING_META_SBOM')return {
    stopped:true,contextBlocked:false,waiting:false,transportWaiting:false,
    text:publicationExpired(run)?'Publikacja wstrzymana przez META-SBOM. Upłynął termin wznowienia tej misji.':
      'Publikacja wstrzymana przez META-SBOM. Operator może sprawdzić wniosek w panelu bieżącej misji.',
    reason:run.source_publication_wait?.reason||'META_SBOM_APPROVAL_REQUIRED',obstacles:[]};
  const retirement=run.transport_retirement;
  if(run.state==='CANCELLED'&&retirement)return {
    stopped:true,contextBlocked:false,waiting:false,transportWaiting:false,
    text:retirement.closed?'Anulowano misję · oczekiwanie transportu uzgodnione. Historia zachowana.':
      'Anulowano misję · pozostało oczekiwanie SaaS: '+retirement.reason+'. Wybierz Uzgodnij oczekiwanie.',
    reason:retirement.reason,obstacles:[]};
  if(run.execution_status?.presentation_state==='RESPONSE_OBSERVATION_PAUSED')return {
    stopped:true,contextBlocked:false,waiting:false,transportWaiting:false,
    text:responsePauseText(run.execution_status?.wait),
    reason:'EXACT_RESPONSE_OBSERVATION_TIMEOUT',obstacles:run.execution_status?.last_obstacles||[]};
  if(run.state==='PREPARED'&&run.execution_status?.presentation_state==='START_BLOCKED')return {
    stopped:true,contextBlocked:false,waiting:false,transportWaiting:false,
    text:'Nie uruchomiono misji · wcześniejsza wysyłka SaaS wymaga odczytu. Otwórz Połączenie SaaS / LOCAL; po uzgodnieniu ponownie wybierz Uruchom.',
    reason:'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK',obstacles:[]};
  if(run.execution_status?.presentation_state==='EXECUTION_DEADLINE_EXPIRED')return {
    stopped:true,contextBlocked:false,waiting:false,transportWaiting:false,
    text:'Upłynął czas wykonania misji · zachowane wywołanie wymaga odczytu. Nowa odpowiedź nie wznowi wygasłej misji.',
    reason:'PROBLEM_GLOBAL_TIME_BUDGET_EXHAUSTED',obstacles:[]};
  const reason=run.defer?.reason||run.reason;
  const contextBlocked=run.state==='OUTCOME_UNKNOWN'&&!run.active_call&&!run.source_publication_plans?.length&&
    ['PROBLEM_SEMANTIC_CONTEXT_CHANGED','PROBLEM_BOUND_INPUT_CHANGED','PROBLEM_ADAPTER_CONTRACT_CHANGED'].includes(reason);
  const stopped=ended(run)||contextBlocked;
  const call=(run.calls||[]).find(item=>item.id===run.active_call),wait=run.execution_status?.wait;
  const externalWait=run.execution_status?.presentation_state==='WAITING_EXTERNAL_RESPONSE'&&wait?.call_id===run.active_call;
  const preparationWait=run.execution_status?.presentation_state==='PREPARING_PROVIDER'&&wait?.call_id===run.active_call;
  const transportWait=run.execution_status?.presentation_state==='WAITING_TRANSPORT'&&wait?.call_id===run.active_call;
  const started=externalWait?wait.started_unix:call?.started_unix;
  const elapsed=Number.isFinite(externalWait?wait.elapsed_seconds:null)?Math.max(0,Math.floor(wait.elapsed_seconds)):Number.isFinite(started)?Math.max(0,Math.floor(Date.now()/1000-started)):null;
  const waitingText=transportWait?(wait.send_admission==='ADMISSION_PENDING'?'Przekazywanie żądania do SaaS'+(wait.paused?' · upłynął czas obserwacji przekazania':' · trwa odczyt etapu dopuszczenia'):
    (wait.send_admission==='NOT_ADMITTED'?'Transport SaaS · pytanie nie zostało jeszcze wysłane':'Transport SaaS · nie można potwierdzić bieżącego stanu żądania')+(wait.paused?' · wstrzymano kontynuację':' · oczekiwanie na zwolnienie poprzedniej tury'))+' · '+(wait.reason||''):
    preparationWait?'Przygotowanie połączenia SaaS · pytanie nie zostało jeszcze wysłane'+(elapsed===null?'':' · '+Math.floor(elapsed/60)+' min '+elapsed%60+' s')+'. Pozostaw Studio otwarte. Uruchomienie usług może potrwać kilka minut.':
    (call?.status==='IN_PROGRESS'||externalWait)&&['REASONING','OPERATING'].includes(run.state)?'Oczekiwanie na odpowiedź · '+(call?.role||call?.purpose||wait?.purpose||'model')+' / '+(call?.provider||wait?.provider||'UNKNOWN')+' · wywołanie '+run.active_call+(elapsed===null?'':' · czas wywołania '+Math.floor(elapsed/60)+' min '+elapsed%60+' s'):null;
  const explanations={STUDIO_CLOSED_BEFORE_SAAS_ADMISSION:'Zamknięto Studio podczas przygotowania połączenia. Pytanie nie zostało wysłane. Cel i historia pozostały zapisane.',
    OBSERVATIONS_DID_NOT_REDUCE_UNCERTAINTY:'Kolejne działania nie przyniosły postępu.',
    NO_ADMISSIBLE_PROGRESS:'Nie udało się uzyskać poprawnego następnego działania.',
    PROVIDER_INPUT_BLOCKED:'Wiadomość przekracza limit transportu SaaS. Nie wysłano pytania i nie ponowiono nieskutecznej pracy LOCAL. Szczegóły zawierają rozmiar dokumentu i limit; potrzebny jest podział kontekstu.',
    PROVIDER_CONTEXT_BLOCKED:'Wejście nie mieści się w kontekście modelu nawet po redukcji powielonych metadanych. Nie wykonano inferencji; potrzebny jest większy kontekst modelu lub mniejszy zakres wejścia.',
    PROVIDER_UNAVAILABLE:'Model LOCAL jest niedostępny. Nie wykonano inferencji; sprawdź usługę modelu w Panelu A.',
    DEFERRAL_REVIEW_UNAVAILABLE:'Druga ocena propozycji odroczenia jest niedostępna. Odroczenie nie zostało potwierdzone; szczegóły odmowy recenzenta są zachowane.',
    DEFERRAL_REVIEW_INPUT_BUDGET:'Wejście drugiej oceny przekracza limit recenzenta. Ocena nie została wysłana; propozycja odroczenia pozostaje niepotwierdzona.',
    DEFERRAL_REVIEW_INVALID:'Odpowiedź recenzenta odroczenia nie spełnia kontraktu. Nie wykonano proponowanego działania ani nie potwierdzono odroczenia.',
    STEP_BUDGET_EXHAUSTED:'Wyczerpano budżet działań.',MODEL_CALL_BUDGET_EXHAUSTED:'Wyczerpano budżet wywołań modeli.',
    PROBLEM_GLOBAL_TIME_BUDGET_EXHAUSTED:'Upłynął czas całej misji.'};
  const connectionBlocked=run.state==='DEFERRED'&&reason==='PROVIDER_CONNECTION_BLOCKED';
  return {stopped,contextBlocked,connectionBlocked,waiting:!stopped&&Boolean(run.active_call)&&!transportWait,transportWaiting:Boolean(transportWait),
    text:(adapterConflictText(reason,run)||(contextBlocked?'Misja wstrzymana · konflikt kontekstu. Brak operacji w toku.':run.execution_status?.exact_readback_only?'Odczytywanie wyniku tej samej wysyłki':waitingText||captions[run.state]||run.state||'Program nie został przygotowany'))+
      (run.state==='DEFERRED'?` ${Number.isSafeInteger(run.step)?'· krok '+run.step+'. ':''}${connectionBlocked?connectionRefusalText(run):explanations[reason]||'Szczegóły przeszkody są zapisane poniżej.'} Brak wykonywanej operacji.`:''),
    reason,obstacles:run.execution_status?.last_obstacles||[]};
}

const purposes={REASON:'Wybiera następne działanie i analizuje obserwacje.',PLAN_REVIEW:'Sprawdza pokrycie celu i spójność przyszłego planu.',
  PLAN_REPAIR:'Koryguje plan na podstawie oceny i diagnostyki walidatora.',SOURCE_WORKER:'Przygotowuje propozycję zmiany kodu.',
  REVIEW:'Ocenia kandydata i zakres dowodów.',REVIEW_CLARIFICATION:'Wyjaśnia brakujące warunki oceny.'};
const callStates={NOT_SUBMITTED:'Pytanie nie zostało wysłane',COMPLETED:'Odpowiedź odebrana',ACCEPTED_FOR_EXECUTION:'Propozycja dopuszczona do wykonania',
  REJECTED_PROPOSAL:'Propozycja odrzucona',IN_PROGRESS:'Oczekiwanie na odpowiedź',ADMISSION_PENDING:'Oczekiwanie na dopuszczenie',
  WAITING_TRANSPORT:'Transport oczekuje · brak odpowiedzi modelu',TRUNCATED:'Odpowiedź ucięta',FAILED:'Błąd wykonania',REJECTED:'Odmowa wykonawcy',UNKNOWN:'Stan nieoznaczony'};

export function problemScene(run={},width=660) {
  const nodes=[],edges=[];
  const artifacts=Object.entries(run.artifacts||{});
  const sources=Object.entries(run.source_pins||{}).slice(0,4);
  const top=[...sources.map(([id,sha256])=>({id:'source:'+id,label:id,kind:'ARTIFACT',data:{path:id,sha256,qualification:'PINNED_SOURCE'}})),
    ...artifacts.slice(0,8-sources.length).map(([id,a])=>({id:'artifact:'+id,label:id,kind:'ARTIFACT',data:a}))];
  top.forEach(node=>nodes.push({...node,description:node.data.path||'Zachowany kandydat; jego dostępność nie potwierdza realizacji celu.',active:false,waiting:false,
    state:node.data.path?'PINNED':'RETAINED',statusLabel:node.data.path?'Przypięte źródło':'Zachowany artefakt'}));
  const roles=new Map();
  for(const call of run.calls||[])roles.set(call.provider+':'+call.role,call);
  const activeCall=(run.calls||[]).find(call=>call.id===run.active_call),uncertainCall=run.state==='OUTCOME_UNKNOWN'||Boolean(run.execution_status?.exact_readback_only),
    activeId=!ended(run)&&run.execution_status?.active!==false&&!uncertainCall&&run.execution_status?.presentation_state!=='WAITING_TRANSPORT'?activeCall?.id:null;
  const visibleRoles=[...roles].slice(-7);
  if(activeCall&&!visibleRoles.some(([,call])=>call.id===activeCall.id))visibleRoles.push([activeCall.provider+':'+activeCall.role,activeCall]);
  visibleRoles.forEach(([id,call])=>{const active=activeId===call.id,waiting=active&&call.status==='IN_PROGRESS',unknown=uncertainCall&&run.active_call===call.id;
    nodes.push({id:'drone:'+id,label:call.role+' · '+call.provider,kind:'DRONE',
      description:purposes[call.purpose]||'Rola modelu w bieżącej misji.',
      state:unknown?'OUTCOME_UNKNOWN':waiting?'IN_PROGRESS':call.proposal_status||call.status||'UNKNOWN',
      statusLabel:unknown?'Wynik nieustalony · odczyt tej samej wysyłki':callStates[waiting?'IN_PROGRESS':call.proposal_status||call.status]||call.status||'Stan nieoznaczony',
      data:call,callId:call.id,active,waiting});});
  const pending=run.pending;
  if(pending)nodes.push({id:'worker:'+pending.id,label:pending.capability,kind:'WORKER',
    description:pending.arguments?.task||'Wykonawca związanego działania.',data:pending,state:'QUEUED',statusLabel:'Działanie oczekuje wykonania',waiting:false,active:false});
  for(const [id,call] of roles)for(const ref of call.input_refs||[])if(run.artifacts?.[ref])
    edges.push({from:'artifact:'+ref,to:'drone:'+id,active:activeId===call.id});
  for(const [id,call] of roles)for(const ref of call.input_refs||[])if(run.source_pins?.[ref])
    edges.push({from:'source:'+ref,to:'drone:'+id,active:activeId===call.id});
  for(const [id,bases] of Object.entries(run.candidate_source_bases||{}))for(const path of Object.keys(bases))
    edges.push({from:'source:'+path,to:'artifact:'+id,active:false});
  if(pending){
    const builder=[...(run.calls||[])].reverse().find(call=>call.purpose==='REASON');
    if(builder)edges.push({from:'drone:'+builder.provider+':'+builder.role,to:'worker:'+pending.id,active:false});
    const reference=pending.arguments?.artifact_id||pending.arguments?.id;
    if(reference&&run.artifacts?.[reference])edges.push({from:'artifact:'+reference,to:'worker:'+pending.id,active:false});
    if(pending.arguments?.path&&run.source_pins?.[pending.arguments.path])
      edges.push({from:'source:'+pending.arguments.path,to:'worker:'+pending.id,active:false});
  }
  const canvasWidth=Math.max(280,Number(width)||660);
  const columns=Math.max(1,Math.floor(canvasWidth/280)),cell=canvasWidth/columns;
  nodes.forEach((node,index)=>{const x=(index%columns)*cell,y=Math.floor(index/columns)*140;
    node.x=x+28;node.y=y+50;node.card={x:x+64,y:y+8,width:cell-72,height:124};});
  return {nodes,edges,width:canvasWidth,height:Math.max(150,Math.ceil(nodes.length/columns)*140+8)};
}

export function problemStatistics(run={}) {
  if(run.history_projection&&run.timing_reference)return run.timing_reference.map(row=>({label:row.provider+' · '+row.purpose,samples:row.samples,mean:row.mean_seconds}));
  const groups=new Map();
  for(const call of run.calls||[])if(call.status==='COMPLETED'&&Number.isFinite(call.duration_seconds)){
    const key=call.provider+' · '+call.purpose;
    if(!groups.has(key))groups.set(key,[]);groups.get(key).push(call.duration_seconds);
  }
  return [...groups].map(([label,values])=>({label,samples:values.length,
    mean:values.reduce((a,b)=>a+b,0)/values.length}));
}

export function problemAgenda(run={}) {
  const view=run.goal_agenda_view||{};
  const enabled=view.enabled??run.acceptance_policy==='GOAL_OBLIGATIONS_V1';
  const rows=Array.isArray(view.obligations)?view.obligations:[];
  const labels={UNKNOWN:'Potrzebna praca lub dowód',BLOCKED:'Zależność wymaga uzupełnienia',
    READY_TO_IMPLEMENT:'Źródło dostępne · potrzebna implementacja',NEEDS_INPUT:'Worker potrzebuje wejścia',NEEDS_REPAIR:'Próba wymaga naprawy',PROPOSED:'Szkic zachowany',OBSERVED:'Źródło odczytane',AVAILABLE:'Zdolność zarejestrowana',
    PASS:'Dowód potwierdzony',FAIL:'Kontrprzykład — potrzebna poprawa'};
  return {enabled,planning:enabled&&Boolean(view.planning_required??!rows.length),
    rows:rows.map(row=>({...row,label:labels[row.status]||row.status||'Potrzebna praca lub dowód'})),
    verified:Boolean(view.declared_outcome_verified),
    text:!enabled?'Historyczny program propozycji; zakres dowodów jest pokazany osobno.':
      view.planning_required||!rows.length?'Model określa konkretne części rezultatu i sposób ich sprawdzenia.':
      view.declared_outcome_verified?'Obserwacje potwierdzają zadeklarowane warunki; pozostała ocena całego celu.':
      `${rows.length} obowiązków · ${rows.filter(row=>['PASS','OBSERVED','AVAILABLE'].includes(row.status)).length} z obserwacją · ${rows.filter(row=>row.status==='PROPOSED').length} szkiców.`,
    qualification:view.qualification||'Warunki wyprowadzone z celu; propozycja modelu nie jest dowodem.'};
}

export function mountProblemSolving({host,context,client,initialGoal='',predecessorId=null,onStatus,additionalTools}={}) {
  const doc=host.ownerDocument||document;
  const key=JSON.stringify({ref:context?.subject?.ref||null,revision:context?.revision,digest:context?.digest,project_revision:context?.project_revision,origin:context?.selection_origin||context?.origin,selection_digest:context?.bound_subject?.selection_digest,snapshot:context?.snapshot_id,live:context?.subject?.context?.project?.metadata?.live_generation,
    liveScope:context?.subject?.context?.project?.metadata?.live_scope,liveParent:context?.subject?.context?.project?.metadata?.source_model?.live_parent,
    liveHistory:context?.subject?.context?.live_history});
  let state=sessions.get(key);
  if(!state){state={goal:initialGoal,run:null,requestId:null,predecessorId,coordinator:'SAAS',reviewer:'AUTO',
    maxSteps:64,maxCalls:128,maxSeconds:3600,publish:true,maxArtifactBytes:384000,deliveryMode:'AUTO',semanticLogic:'TIGER',analysis:{}};sessions.set(key,state);}
  let analysisWidget=null,analysisModule=null,productTimer=null,productSequence=0,analysisHistoryPin=null;
  let destroyed=false,busy=false,busyLabel='',polling=false,timer=null,geometry=null,lastRevision=null,eventCount=0,nativeScene=null,artifactBrowser=null,budgetTouched=false,replay=null,replayView=null,replayPlaying=null;
  let control=null,controlSequence=0,logicChoices=['TIGER'];
  const logNodes=new Map(),sceneNodes=new Map();let sceneEdges=null,sceneItems=null;
  const selectionRequired=typeof client.resolveSelection==='function';
  let preparationStarted=null,preparationTimer=null;
  let preview=context?.bound_subject||null,previewState=preview?.status==='READY'?'READY':selectionRequired?'RESOLVING':'LEGACY',previewError='',resolveSequence=0;
  const origin=context?.selection_origin||context?.origin||preview?.origin||'CONFIGURATION';
  const el=(tag,attrs={},...children)=>{
    const node=doc.createElement(tag);
    for(const [name,value] of Object.entries(attrs)){
      if(name.startsWith('on'))node.addEventListener(name.slice(2),value);
      else if(name==='class')node.className=value;
      else if(name.startsWith('aria-')||name.startsWith('data-'))node.setAttribute(name,String(value));
      else node[name]=value;
    }
    for(const child of children.flat())if(child!==null&&child!==undefined)node.append(typeof child==='object'?child:doc.createTextNode(String(child)));
    return node;
  };
  const button=(title,fn,attrs={})=>el('button',{type:'button',onclick:()=>act(fn,title),...attrs},title);
  const say=(message,error=false)=>{status.textContent=message;status.classList.toggle('ps-error',error);onStatus?.(message,error);};
  const root=el('section',{class:'ps-workspace','aria-label':'Generacja rozwiązania dla wybranego artefaktu'});
  const status=el('p',{class:'ps-status',role:'status','aria-live':'polite'});
  const showConnection=el('button',{type:'button',hidden:true,onclick:()=>connectionPanel?.open?.()},'Pokaż bieżący stan połączenia SaaS');
  const operationLabel=el('span',{}),operationStatus=el('div',{class:'ps-operation',id:'ps-operation',role:'status','aria-live':'polite','data-active':'false'},
    el('span',{class:'ps-loader','aria-hidden':'true'}),operationLabel);
  let goalSequence=0,checkedGoal=null,checkedPin=null;
  const goalNote=el('p',{id:'ps-goal-integrity',class:'bd-note',role:'status','aria-live':'polite'});
  const goal=el('textarea',{id:'ps-goal',rows:2,value:goalDisplay(state.goal),
    placeholder:'Jaki rezultat chcesz uzyskać?',oninput:event=>setGoalDraft(editGoal(state.goal,event.target.value)),
    onpaste:event=>{
      if(goal.readOnly)return;
      const literal=event.clipboardData?.getData('text/plain');
      if(typeof literal!=='string')return;
      event.preventDefault();
      const start=goal.selectionStart,end=goal.selectionEnd;
      setGoalDraft(replaceGoalRange(state.goal,start,end,literal));
      goal.setSelectionRange(start+goalDisplay(literal).length,start+goalDisplay(literal).length);
    }});
  const goalFile=el('input',{id:'ps-goal-file',type:'file',accept:'.md,.txt,text/plain,text/markdown',
    'aria-label':'Importuj pełny cel UTF-8',onchange:()=>act(async()=>{
      const file=goalFile.files?.[0];goalFile.value='';if(!file)return;
      if(state.run&&!ended(state.run)&&state.run.state!=='PREPARED')throw Error('Zakończ bieżącą misję przed zmianą celu.');
      if(file.size>GOAL_MAX_BYTES)throw Error('Plik przekracza limit '+GOAL_MAX_BYTES+' bajtów. Nie zastąpiono celu.');
      const raw=new Uint8Array(await file.arrayBuffer());if(destroyed)return;
      setGoalDraft(decodeGoalFile(raw));
    },'Importuję pełny cel…')});
  function setGoalDraft(value){
    state.goal=value;state.requestId=null;
    if(goal.value!==goalDisplay(value))goal.value=goalDisplay(value);
    scheduleGoalPin();scheduleProduct();updateControls();
  }
  function scheduleGoalPin(){
    const value=state.goal,seq=++goalSequence;
    checkedGoal=null;checkedPin=null;
    const m=goalMetrics(value);
    if(m.error){updateGoalNote();return;}
    goalPin(value).then(pin=>{
      if(destroyed||seq!==goalSequence||value!==state.goal)return;
      checkedGoal=value;checkedPin=pin;updateControls();
    }).catch(error=>{if(!destroyed&&seq===goalSequence){goalNote.textContent=error.message;goalNote.classList.add('ps-error');}});
    updateGoalNote();
  }
  function updateGoalNote(){
    const m=goalMetrics(state.goal),stored=state.run?.context?.goal_input;
    const legacy=state.run&&state.run.goal===state.goal&&!stored;
    const mismatch=state.run?.state==='PREPARED'&&state.run.goal!==state.goal;
    goalNote.classList.toggle('ps-error',Boolean(m.error||mismatch||legacy&&m.characters===6000));
    goalNote.textContent=m.characters+' znaków · '+m.bytes+' bajtów UTF-8. '+
      (m.error||mismatch&&'Cel zmieniony po przygotowaniu; przygotuj nowy program.'||
       (legacy?'Historyczny cel bez potwierdzenia kompletności. ': '')+
       (checkedGoal===state.goal&&checkedPin?'SHA-256 '+checkedPin.sha256:'Sprawdzam pełne wejście…'));
  }
  const provider=el('select',{id:'ps-provider',value:state.coordinator,'aria-label':'Pierwszy koordynator',
    onchange:event=>{state.coordinator=event.target.value;state.requestId=null;}},
    el('option',{value:'SAAS'},'Koordynator SaaS'),el('option',{value:'LOCAL'},'Koordynator LOCAL'));
  // A native select resolves value against its options. Assign after append,
  // including when remounting an operator's explicit LOCAL choice.
  provider.value=state.coordinator;
  const semanticLogic=el('select',{id:'ps-semantic-logic','aria-label':'Logika semantyczna procesu',onchange:event=>{state.semanticLogic=event.target.value;state.requestId=null;updateControls();}},
    el('option',{value:'TIGER'},'Tiger'));
  semanticLogic.value=state.semanticLogic||'TIGER';
  const reviewer=el('select',{id:'ps-reviewer',value:state.reviewer||'AUTO','aria-label':'Lokalizacja recenzenta',
    onchange:event=>{state.reviewer=event.target.value;state.requestId=null;}},
    el('option',{value:'AUTO'},'Dobierana podczas pracy'),el('option',{value:'LOCAL'},'LOCAL'),el('option',{value:'SAAS'},'SaaS'));
  state.maxCalls??=Math.min(256,state.maxSteps*2);
  const steps=el('input',{id:'ps-steps',type:'number',min:2,max:128,value:state.maxSteps,
    onchange:event=>{budgetTouched=true;state.maxSteps=Number(event.target.value);state.maxCalls=Math.min(Number(calls.max)||8192,state.maxSteps*2);calls.value=state.maxCalls;state.requestId=null;}});
  const calls=el('input',{id:'ps-calls',type:'number',min:2,max:256,value:state.maxCalls,
    onchange:event=>{budgetTouched=true;state.maxCalls=Number(event.target.value);state.requestId=null;}});
  const seconds=el('select',{id:'ps-seconds',value:state.maxSeconds,onchange:event=>{budgetTouched=true;state.maxSeconds=Number(event.target.value);state.requestId=null;}},
    ...[[1800,'30 min'],[3600,'60 min'],[7200,'120 min'],[14400,'240 min']].map(([value,label])=>el('option',{value},label)));
  const deliveryMode=el('select',{id:'ps-delivery-mode',value:state.deliveryMode||'AUTO','aria-label':'Rodzaj rezultatu',onchange:event=>{state.deliveryMode=event.target.value;state.requestId=null;scheduleProduct();}},
    ...[['AUTO','Rozpoznaj z celu'],['ANALYSIS','Raport analityczny'],['SOURCE_CHANGE','Zmiana oprogramowania'],['DESIGN','Projekt rozwiązania'],['DATA','Wynik danych']].map(([value,label])=>el('option',{value},label)));
  const productNote=el('p',{class:'aa-product',id:'ps-product','aria-live':'polite'}),analysisHost=el('div',{id:'ps-artifact-analysis'});
  const budgetProfile=el('select',{id:'ps-budget-profile','aria-label':'Profil budżetu'},el('option',{value:'CUSTOM'},'Własny'));
  const artifactBytes=el('input',{id:'ps-artifact-bytes',type:'number',min:1024,max:2000000,step:1024,value:state.maxArtifactBytes||384000,onchange:event=>{budgetTouched=true;state.maxArtifactBytes=Number(event.target.value);state.requestId=null;}});
  const publish=el('input',{id:'ps-publish',type:'checkbox',checked:state.publish,
    onchange:event=>{state.publish=event.target.checked;state.requestId=null;}});
  const prepare=button('Przygotuj program',prepareProgram,{id:'ps-prepare'});
  const start=button('Uruchom w tle',startProgram,{id:'ps-start',class:'primary'});
  const resumeTransport=button('Wznów to niewysłane żądanie',async()=>{state.run=await client.resumeProblemTransport(state.run);render();},{id:'ps-resume-transport',hidden:true});
  const publicationNotes=el('section',{class:'ps-publication-wait',id:'ps-publication-wait',hidden:true,'aria-label':'Publikacja bieżącej misji'});
  const publicationMessage=el('div',{'aria-live':'polite'});
  const publicationRequests=el('div',{class:'ps-publication-requests'});
  const publicationJump=el('button',{type:'button',hidden:true,'aria-controls':'ps-publication-wait',
    onclick:()=>{publicationNotes.tabIndex=-1;publicationNotes.focus();}},'Zapis wstrzymany · szczegóły');
  let publicationKey='',observedRevision='';
  const observedRequests=new Map();
  const resumePublication=button('Wznów zapis tej misji',async()=>{
    const run=state.run;
    if(run?.state!=='WAITING_META_SBOM'||!run.id||!run.digest||publicationExpired(run))throw Error('Sprawdź stan i termin wstrzymanej misji.');
    state.run=await client.resumeProblemPublication(run);render();
  },{id:'ps-resume-publication',hidden:true});
  publicationNotes.append(publicationMessage,publicationRequests,resumePublication);
  const read=button('Odczytaj wywołanie',async()=>{state.run=await client.readProblem(state.run.id);render();},{id:'ps-readback'});
  const cancel=button('Zatrzymaj',async()=>{state.run=await client.cancelProblem(state.run);render();},{id:'ps-cancel',title:'Anuluj misję i uzgodnij wyłącznie jej oczekiwanie SaaS; historia pozostaje zachowana.'});
  const fresh=button('Nowe zadanie',()=>{if(state.run&&!ended(state.run)&&state.run.state!=='PREPARED')throw Error('Najpierw zatrzymaj bieżącą misję.');
    state.predecessorId=state.run?.id||state.predecessorId;state.run=null;state.requestId=null;lastRevision=null;eventCount=0;feed.replaceChildren();logNodes.clear();render();if(selectionRequired)resolvePreview();});
  const correction=el('textarea',{id:'ps-correction',rows:2,maxLength:4000,placeholder:'Co zmienić w dalszej pracy? Cel poprzedniej misji pozostaje w historii.'});
  const controlStatus=el('p',{class:'bd-note',id:'ps-control-status',role:'status','aria-live':'polite'},'Sprawdź możliwość wznowienia lub przygotowania dalszej pracy.');
  const inspectControl=button('Sprawdź możliwość kontynuacji',refreshControl,{id:'ps-control-check'});
  const resume=button('Wznów misję',async()=>{const current=await refreshControl();if(!current?.actions?.resume)throw Error('Nie potwierdzono możliwości wznowienia tej misji.');state.run=await client.resumeProblem(state.run,current);control=null;render();},{id:'ps-control-resume',disabled:true});
  const continueProgram=button('Przygotuj kontynuację',async()=>{const current=await refreshControl();if(!current?.actions?.continue)throw Error('Kontynuacja wymaga rozwiązania wskazanych przeszkód.');
    state.run=await client.prepareProblemContinuation(state.run,current,correction.value,{max_steps:state.maxSteps,max_model_calls:state.maxCalls,max_seconds:state.maxSeconds,max_artifact_bytes:state.maxArtifactBytes||384000});
    state.requestId=state.run.id;state.goal=state.run.goal;goal.value=goalDisplay(state.goal);scheduleGoalPin();control=null;lastRevision=null;render();
    say('Kontynuacja jest przygotowana. Sprawdź program i uruchom go osobno.');},{id:'ps-control-continue',disabled:true});
  const processControl=el('details',{id:'ps-control',class:'bd-details',hidden:typeof client.problemControl!=='function'},
    el('summary',{},'Kontrola procesu · wznowienie i korekta'),controlStatus,
    el('label',{htmlFor:'ps-correction'},'Korekta dalszej pracy',correction),el('div',{class:'ps-actions'},inspectControl,resume,continueProgram));
  const brief=el('section',{class:'ps-brief'}),agenda=el('div',{class:'ps-agenda'});
  const agendaStats=el('strong',{}),agendaSummary=el('p',{class:'bd-note'}),obligationList=el('div',{id:'ps-obligations'}),
    legacyNodes=el('div',{}),agendaNext=el('p',{class:'bd-note'}),obligationNodes=new Map();
  agenda.append(agendaStats,agendaSummary,obligationList,legacyNodes,agendaNext);
  const scene=doc.createElementNS('http://www.w3.org/2000/svg','svg');scene.setAttribute('viewBox','0 0 660 215');scene.setAttribute('aria-label','Artefakty, role modeli i aktualny wykonawca');scene.classList.add('ps-scene');scene.dataset.geometryProfile='truncated-octahedron-14';
  const sceneFrame=el('div',{class:'ps-scene-frame'},scene);
  const replayStatus=el('p',{class:'ps-replay-status',role:'status','aria-live':'polite'}),replayLiveState=el('p',{class:'ps-replay-live-state'});
  const replayButton=(label,action,attrs={})=>el('button',{type:'button',onclick:action,...attrs},label);
  const replayPrevious=replayButton('←',()=>{stopReplay();replay?.step(-1);},{id:'ps-replay-prev','aria-label':'Poprzedni zapisany etap'}),
    replayNext=replayButton('→',()=>{stopReplay();replay?.step(1);},{id:'ps-replay-next','aria-label':'Następny zapisany etap'}),
    replayPlay=replayButton('Odtwórz',()=>toggleReplay(),{id:'ps-replay-play'}),
    replayLive=replayButton('Bieżący stan',()=>{stopReplay();replay?.live();},{id:'ps-replay-live'}),
    replaySlider=el('input',{id:'ps-replay-slider',type:'range',min:0,max:0,value:0,'aria-label':'Etap podglądu trwającej misji',oninput:event=>{stopReplay();replay?.choose(Number(event.target.value));}}),
    replayStages=el('select',{id:'ps-replay-stage','aria-label':'Zapisany etap trwającej misji',onchange:event=>{stopReplay();replay?.choose(Number(event.target.value));}}),
    replayOlder=replayButton('Wcześniejsze etapy',()=>replay?.older(),{id:'ps-replay-older'});
  const replayTimeline=el('nav',{class:'ps-process-timeline','aria-label':'Podgląd przebiegu bez zmiany wykonania',hidden:true},
    el('div',{class:'ps-replay-controls'},replayPrevious,replayPlay,replayNext,replaySlider,replayStages,replayLive,replayOlder),replayStatus,replayLiveState);
  let replayStageKey='';
  function stopReplay(){if(replayPlaying!==null)clearInterval(replayPlaying);replayPlaying=null;replayPlay.textContent='Odtwórz';}
  function toggleReplay(){
    if(replayPlaying!==null){stopReplay();return;}if(!replayView?.items.length)return;
    replayPlay.textContent='Pauza';
    if(replayView.mode==='LIVE')replay?.choose(0);
    replayPlaying=setInterval(()=>{if(!replayView||replayView.loading)return;
      if(replayView.index>=replayView.items.length-1){stopReplay();return;}replay?.step(1);},1100);
  }
  function showReplay(value){
    if(destroyed)return;replayView=value;
    replayTimeline.hidden=!value.missionId;root.dataset.viewMode=value.mode;replayTimeline.dataset.viewMode=value.mode;
    const stageKey=value.items.map(row=>row.revision).join(',');
    if(stageKey!==replayStageKey){replayStageKey=stageKey;replayStages.replaceChildren(...value.items.map((row,index)=>el('option',{value:index},
      'r'+row.revision+' · krok '+(row.step??0)+' · '+(row.message||row.state||'Zapis'))));}
    replaySlider.max=Math.max(0,value.items.length-1);
    if(!value.loading){const index=value.mode==='HISTORY'?Math.max(0,value.index):Math.max(0,value.items.length-1);replaySlider.value=index;replayStages.value=value.outOfPage?'':index;}
    const empty=!value.items.length;replaySlider.disabled=empty;replayStages.disabled=empty;replayPrevious.disabled=empty||value.loading||value.mode==='HISTORY'&&value.index<=0;
    replayNext.disabled=empty||value.loading||value.mode==='LIVE'||value.index>=value.items.length-1;replayPlay.disabled=empty;
    replayLive.disabled=value.mode==='LIVE'&&!value.loading;replayOlder.hidden=!value.hasMore;replayOlder.disabled=value.timelineLoading;
    const row=value.items.find(row=>row.revision===value.selected?.revision);
    replayStatus.textContent=value.error?'Nie udało się odczytać etapu: '+value.error:value.loading?'Odczytuję wybrany zapis; dotychczasowy podgląd pozostaje widoczny.':
      value.mode==='HISTORY'?'Podgląd zapisu r'+value.selected.revision+' · krok '+(value.run?.step??0)+(row?.created_at?' · '+row.created_at:'')+' · tylko odczyt':
      value.timelineLoading?'Bieżący stan · odczytuję zapisane etapy…':value.items.length?'Bieżący stan · '+value.items.length+' zapisanych etapów w tym zakresie': 'Bieżący stan · brak dostępnych zapisanych etapów.';
    if(value.items.length)replayStatus.textContent+=' · zakres r'+value.items[0].revision+'–r'+value.items.at(-1).revision+(value.outOfPage?' · wybrany zapis znajduje się poza tą stroną':'');
    replayStatus.classList.toggle('ps-error',Boolean(value.error));
    replayLiveState.textContent=value.liveRun?'Wykonanie misji '+value.liveRun.id+': '+problemExecution(value.liveRun).text+
      (value.mode==='HISTORY'?' · Formularz i przyciski wykonania dotyczą stanu bieżącego; cofanie zmienia wyłącznie podgląd.':' · Cofanie podglądu nie zatrzymuje misji.') : '';
    renderIdentity();renderTaskStack(displayedRun(),displayBasis());drawScene();
  }
  function displayedRun(){return replayView?.mode==='HISTORY'?replayView.run:state.run;}
  function displayBasis(){return replayView?.mode==='HISTORY'?{...replayView.basis,bound_subject:replayView.run?.bound_subject||null}:
    {historical:false,revision:state.run?.revision,bound_subject:state.run?(state.run.bound_subject||null):preview};}

  const sceneView=state.sceneView||{zoom:1,left:0,top:0};state.sceneView=sceneView;
  const sceneScale=el('output',{'aria-live':'polite'},'100%');
  const sceneToolbar=el('nav',{class:'ps-scene-tools','aria-label':'Nawigacja grafu'},
    button('−',()=>zoomScene(1/1.15),{'aria-label':'Oddal graf'}),sceneScale,
    button('＋',()=>zoomScene(1.15),{'aria-label':'Przybliż graf'}),
    button('100%',()=>{sceneView.zoom=1;sceneView.left=0;sceneView.top=0;drawScene();sceneFrame.scrollTo(0,0);},{title:'Czytelna skala i początek grafu'}),
    el('span',{},'Przeciągnij tło lub przewijaj · nazwy obok brył'));
  function zoomScene(factor){sceneView.zoom=Math.max(.85,Math.min(1.8,sceneView.zoom*factor));drawScene();}
  sceneFrame.addEventListener('scroll',()=>{sceneView.left=sceneFrame.scrollLeft;sceneView.top=sceneFrame.scrollTop;});
  let scenePan=null;
  sceneFrame.addEventListener('pointerdown',event=>{
    if(nativeScene)return;
    if(event.button!==0||event.target.closest('[data-monitor-id],button,a,input,summary'))return;
    scenePan={id:event.pointerId,x:event.clientX,y:event.clientY,left:sceneFrame.scrollLeft,top:sceneFrame.scrollTop};
    sceneFrame.setPointerCapture(event.pointerId);sceneFrame.classList.add('ps-panning');event.preventDefault();
  });
  sceneFrame.addEventListener('pointermove',event=>{if(scenePan?.id!==event.pointerId)return;
    sceneFrame.scrollLeft=scenePan.left+scenePan.x-event.clientX;sceneFrame.scrollTop=scenePan.top+scenePan.y-event.clientY;});
  const stopPan=event=>{if(scenePan?.id!==event.pointerId)return;scenePan=null;sceneFrame.classList.remove('ps-panning');
    if(sceneFrame.hasPointerCapture(event.pointerId))sceneFrame.releasePointerCapture(event.pointerId);};
  sceneFrame.addEventListener('pointerup',stopPan);sceneFrame.addEventListener('pointercancel',stopPan);sceneFrame.addEventListener('lostpointercapture',stopPan);
  const feed=el('div',{id:'ps-feed',class:'ps-feed',role:'log','aria-live':'polite'});
  const logSearch=el('input',{id:'ps-log-search',type:'search',placeholder:'Szukaj roli, przyczyny lub identyfikatora',oninput:filterLog});
  const logPhase=el('select',{id:'ps-log-phase','aria-label':'Rodzaj zdarzeń',onchange:filterLog},
    ...[['ALL','Wszystkie zdarzenia'],['ERROR','Odmowy i błędy'],['MODEL','Wywołania modeli'],['VALIDATION','Walidacja'],['OPERATION','Działania']]
      .map(([value,label])=>el('option',{value},label)));
  const logFollow=el('input',{id:'ps-log-follow',type:'checkbox',checked:true});
  const exportLog=button('Eksportuj dziennik JSON',async()=>{
    if(!state.run)return;
    const payload=client.problemLog?await client.problemLog(state.run.id):{schema:'lion.problem-log-export/v1',problem_id:state.run.id,goal:state.run.goal,
      state:state.run.state,journal:state.run.journal||{events:state.run.events||[]},
      calls:(state.run.calls||[]).map(call=>({id:call.id,provider:call.provider,purpose:call.purpose,status:call.status,
        proposal_status:call.proposal_status,archive_ref:call.archive_ref,prompt_sha256:call.prompt_sha256,context_digest:call.context_digest}))};
    const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));
    const link=el('a',{href:url,download:'lion-problem-'+state.run.id.replace(/[^a-zA-Z0-9_-]/g,'_')+'.json'});
    link.click();URL.revokeObjectURL(url);
  },{id:'ps-export-log'});
  const activity=el('section',{class:'ps-activity-journal'},
    el('div',{class:'ps-log-tools'},logSearch,logPhase,el('label',{},logFollow,'Śledź nowe zdarzenia'),exportLog),feed);
  const stats=el('div',{id:'ps-statistics',class:'ps-statistics'});
  const result=el('section',{id:'ps-result',class:'ps-result'});
  const delivery=el('div',{id:'ps-materialization',class:'ps-materialization','aria-label':'Stan realizacji i zapisu'});
  const reviewItems=el('div',{}),reviewDetails=el('details',{id:'ps-review-feedback',class:'bd-details',hidden:true},
    el('summary',{},'Uwagi do dalszej pracy'),reviewItems);
  const json=el('pre',{id:'ps-json'}),jsonDetails=el('details',{id:'ps-details',class:'bd-details'},el('summary',{},'Stan problemu i ślad dowodowy'),
    button('Odczytaj aktualny JSON',()=>{json.textContent=JSON.stringify(state.run,null,2);}),json);
  const history=el('div',{class:'ps-history'});
  const identity=el('div',{class:'ps-bound-identity',id:'ps-bound-identity','aria-live':'polite'});
  const monitor=el('section',{class:'ps-monitor-column','aria-label':'Monitoring artefaktów, dronów i wykonawców'},
    el('div',{class:'ps-monitor-heading'},el('strong',{},'Przestrzeń generacji'),el('span',{},'Źródła · relacje · modele · wykonawcy')),
    sceneToolbar,sceneFrame);
  const tools=el('aside',{class:'ps-tools-column','data-execution-scope':'LIVE','aria-label':'Sterowanie, dziennik i rezultat bieżącej misji'},
    el('h3',{},'Wykonanie bieżącej misji'),publicationNotes,
    el('div',{class:'ps-goal-context'},el('strong',{},context?.label||'Artefakt w kontekście projektu'),
      el('span',{class:'bd-note'},'Cel i wykonanie zostają związane z podanym obok artefaktem. Zmiana wyboru wymaga jawnego nowego zadania.')),
    el('label',{htmlFor:'ps-goal'},'Oczekiwany rezultat'),goal,goalFile,goalNote,el('label',{},'Logika procesu',semanticLogic),el('label',{},'Rodzaj rezultatu',deliveryMode),productNote,analysisHost,
    el('div',{class:'ps-actions'},prepare,start,read,resumeTransport,cancel,fresh),operationStatus,processControl,
    el('details',{class:'bd-details'},el('summary',{},'Zakres i budżet'),
      el('div',{class:'ps-options'},el('label',{},'Profil budżetu',budgetProfile),el('label',{},'Pierwszy koordynator',provider),el('label',{},'Recenzent',reviewer),
        el('label',{},'Maksymalna liczba działań',steps),el('label',{},'Maksymalna liczba wywołań',calls),el('label',{},'Budżet całej misji',seconds),el('label',{},'Budżet artefaktu (bajty)',artifactBytes),
        el('label',{},publish,'Zapis zmian źródeł po sprawdzeniach i odrębnej ocenie')),
      el('p',{class:'bd-note'},'Role LOCAL i SaaS są dobierane podczas pracy. Zakres obejmuje źródła bieżącego projektu, chronione przez istniejący backend. Każde wywołanie i jego wynik pozostają rozliczalne.')),
    status,showConnection,el('details',{class:'bd-details ps-reasoning'},el('summary',{},'Bieżące rozważanie · wykonanie teraz'),brief),el('div',{class:'ps-activity'},activity,stats),delivery,reviewDetails,result,jsonDetails,
    el('p',{},'Wykonania, porównania i wersje źródeł znajdziesz w zakładce Historia.'));
  const connection=el('section',{class:'ps-connection-host'});tools.insertBefore(connection,status);
  const connectionPanel=mountConnection(connection);
  if(connectionPanel?.id)showConnection.setAttribute('aria-controls',connectionPanel.id);
  const taskMode=el('p',{class:'ps-task-viewmode','aria-live':'polite'}),taskBudget=el('p',{class:'ps-task-budget'}),taskCurrent=el('section',{class:'ps-task-current','aria-label':'Wybrane działanie i aktywna rola'}),
    taskCalls=el('section',{class:'ps-task-calls','aria-label':'Ostatnie wywołania modeli'}),taskDetails=new Map();
  const gitStages=el('section',{class:'ps-task-current','aria-label':'Zakończenie misji i lokalna historia Git'});
  const taskColumn=el('aside',{class:'ps-task-column','aria-label':'Stos zadań wyświetlanego etapu'},
    el('div',{class:'ps-task-heading'},el('h3',{},'Stos zadań'),el('p',{class:'bd-note'},'Plan, zależności, wykonawcy i dowody jednego etapu.')),
    taskMode,taskBudget,taskCurrent,agenda,gitStages,taskCalls);
  if(additionalTools)tools.append(additionalTools);
  root.append(el('div',{class:'ps-heading'},el('h2',{},'Generacja'),el('p',{},
    'Cel → rozpoznanie → propozycja → sprawdzenie → korekta → użyteczny artefakt.'),identity,publicationJump,replayTimeline),
    el('div',{class:'ps-layout'},monitor,tools,taskColumn));
  host.replaceChildren(root);
  if(typeof client.analysisProfiles==='function')import('./artifact-analysis.js').then(module=>{
    if(destroyed)return;analysisModule=module;analysisWidget=module.mountArtifactAnalysis({host:analysisHost,client,
      getSubject:()=>state.run?.bound_subject||preview,getContext:()=>context?.subject?.context||{},allowCapture:false,
      options:state.analysis||{},onOptions:value=>{state.analysis=value;state.requestId=null;}});
    lastRevision=null;render();
  }).catch(error=>{if(!destroyed)analysisHost.textContent='Analiza niedostępna: '+error.message;});
  scheduleGoalPin();scheduleProduct();
  if(typeof client.problemLogics==='function')client.problemLogics().then(packet=>{
    if(destroyed)return;const rows=packet.logics||[];logicChoices=rows.filter(row=>row.available!==false).map(row=>row.id);
    semanticLogic.replaceChildren(...rows.map(row=>el('option',{value:row.id,disabled:row.available===false},row.name||row.id)));
    // An unavailable selection stays explicit; it is never changed to Tiger.
    if(!logicChoices.includes(state.semanticLogic||'TIGER'))semanticLogic.append(el('option',{value:state.semanticLogic,disabled:true},state.semanticLogic+' · niedostępna'));
    semanticLogic.value=state.semanticLogic||'TIGER';updateControls();
  }).catch(error=>{if(!destroyed){logicChoices=[];say('Nie odczytano logik procesu: '+error.message,true);updateControls();}});
  if(typeof client.historyTimeline==='function'&&typeof client.historySnapshot==='function'){
    import('./process-replay.js').then(module=>{if(destroyed)return;
      replay=module.createProcessReplay({client,onChange:showReplay});replay.setLive(state.run);
    }).catch(error=>{if(!destroyed){replayTimeline.hidden=false;replayStatus.textContent='Podgląd przebiegu niedostępny: '+error.message;}});
  }
  if(typeof window!=='undefined'&&typeof window.HTMLCanvasElement==='function'){
    const sceneHost=el('div',{class:'ps-native-scene'}),browserHost=el('section');
    sceneFrame.append(sceneHost);const resources=el('details',{class:'ps-resources',open:true},el('summary',{},'Artefakty i źródła tego kontekstu'),browserHost);tools.insertBefore(resources,status);
    Promise.all([import('./process-scene.js'),import('./artifact-browser.js')]).then(async([canvas,browser])=>{
      if(destroyed)return;artifactBrowser=browser.mountArtifactBrowser({host:browserHost,onSelect:item=>nativeScene?.select(item.id)});
      const controller=await canvas.mountProcessScene({host:sceneHost,id:key,onSelect:node=>artifactBrowser?.select(node.id),viewState:state.processView||={}});
      if(destroyed){controller.destroy();return;}nativeScene=controller;sceneFrame.classList.add('ps-native-active');sceneToolbar.hidden=true;drawScene();
    }).catch(error=>{if(!destroyed)say('Scena: '+error.message,true);});
    client.workspaceContract?.().then(packet=>{
      if(destroyed)return;const profiles=packet.budgets.profiles,bounds=packet.budgets.bounds;
      steps.max=bounds.max_steps[1];calls.max=bounds.max_model_calls[1];
      for(const value of [21600,43200,86400,172800,259200,604800])seconds.append(el('option',{value},value>=86400?value/86400+' dni':value/3600+' godzin'));
      budgetProfile.replaceChildren(el('option',{value:'CUSTOM'},'Własny'),...profiles.map(item=>el('option',{value:item.id},item.label)));
      const apply=id=>{const row=profiles.find(item=>item.id===id);if(!row)return;state.maxSteps=row.max_steps;state.maxCalls=row.max_model_calls;state.maxSeconds=row.max_seconds;state.maxArtifactBytes=row.max_artifact_bytes;artifactBytes.value=state.maxArtifactBytes;steps.value=state.maxSteps;calls.value=state.maxCalls;seconds.value=state.maxSeconds;state.requestId=null;};
      budgetProfile.addEventListener('change',()=>{budgetTouched=true;apply(budgetProfile.value);});
      if(!budgetTouched&&!state.run){budgetProfile.value='STANDARD';apply('STANDARD');}
    }).catch(error=>{if(!destroyed)say('Kontrakt budżetu: '+error.message,true);});
  }

  if(typeof window!=='undefined'&&window.document)import('./renderer.js').then(module=>{if(!destroyed){geometry=module.GEOMETRY;drawScene();}})
    .catch(()=>{if(!destroyed)scene.setAttribute('aria-label','Geometria modelera niedostępna; stan ról pozostaje w dzienniku.');});
  async function act(fn,label='Operacja w toku'){if(busy||destroyed)return;busy=true;busyLabel=label==='Przygotuj program'?'Przygotowywanie programu…':label+'…';updateControls();try{await fn();}
    catch(error){if(!destroyed)say(adapterConflictText(error.message,state.run||{})||error.message||String(error),true);}finally{busy=false;busyLabel='';if(!destroyed)updateControls();}}
  async function refreshControl(){
    if(!state.run||typeof client.problemControl!=='function')throw Error('Najpierw wybierz zapisaną misję.');
    const id=state.run.id,sequence=++controlSequence;controlStatus.textContent='Sprawdzanie stanu, przypięć i możliwości kontynuacji…';
    const value=await client.problemControl(id);
    if(destroyed||sequence!==controlSequence||state.run?.id!==id)return null;
    if(value.problem_id!==id)throw Error('Odpowiedź kontroli dotyczy innej misji.');
    control=value;
    const reasons={EXACT_CALL_READBACK_REQUIRED:'Najpierw odczytaj wynik tego samego wywołania.',SELECTED_ARTIFACT_CHANGED:'Wybrany artefakt zmienił wersję.',SOURCE_PIN_CHANGED:'Źródło zmieniło się od poprzedniego odczytu.',CANDIDATE_BASE_CHANGED:'Baza zachowanego kandydata jest inna.',SOURCE_CREATED_SINCE_CAPTURE:'W miejscu planowanego nowego pliku jest już źródło.',SOURCE_UNAVAILABLE:'Nie można odczytać przypiętego źródła.',PUBLICATION_RECONCILIATION_REQUIRED:'Zapis źródeł wymaga uzgodnienia.',PENDING_OPERATION_RECONCILIATION_REQUIRED:'Najpierw uzgodnij zachowaną operację.'};
    const blockers=(value.blockers||[]).map(item=>{const code=typeof item==='string'?item:item.reason||item.code;return (reasons[code]||code||JSON.stringify(item))+(item.path?' '+item.path:'');});
    const labels={READBACK_REQUIRED:'Odpowiedź wymaga dokładnego odczytu.',CONTINUATION_AVAILABLE:'Można przygotować kontynuację z zachowanym kandydatem.',RESUME_AVAILABLE:'Można wznowić ten sam program.',BLOCKED:'Kontynuacja wymaga wyjaśnienia przeszkód.'};
    controlStatus.textContent=(value.message||labels[value.status]||value.status||'Odczytano stan procesu')+(value.expired?' Czas tej misji upłynął.':'')+' Kandydaci: '+(value.candidate_count??0)+'.'+(blockers.length?' '+blockers.join(' · '):'');
    updateControls();return value;
  }
  async function resolvePreview(throwOnFailure=false){
    if(!selectionRequired)return preview;
    const current=++resolveSequence,previousDigest=previewState==='READY'?preview?.selection_digest:null;
    if(!context?.subject?.ref){preview=null;previewState='MISSING';previewError='Brak wybranego artefaktu. Wybierz obiekt na scenie lub wskaż go w panelu.';render();if(throwOnFailure)throw Error(previewError);return null;}
    previewState='RESOLVING';previewError='';preparationStarted=Date.now();
    clearInterval(preparationTimer);preparationTimer=setInterval(()=>{if(!destroyed&&previewState==='RESOLVING')renderIdentity();},1000);render();
    try{
      const response=await client.resolveSelection(structuredClone(context.subject.ref),structuredClone(context.subject.context||{}),origin);
      if(destroyed||current!==resolveSequence)return null;
      preview=response?.selection||response;previewState=preview?.status==='READY'?'READY':'UNAVAILABLE';
      if(previewState!=='READY')throw Error('Artefakt nie jest gotowy do pracy.');
      if(throwOnFailure&&previousDigest&&previousDigest!==preview.selection_digest){
        previewError='Wersja artefaktu zmieniła się. Sprawdź nowe wskazanie i przygotuj program ponownie.';render();
        const error=Error(previewError);error.selectionChanged=true;throw error;
      }
      render();return preview;
    }catch(error){if(destroyed||current!==resolveSequence)return null;if(!error.selectionChanged){preview=null;previewState='UNAVAILABLE';}previewError=error.message||String(error);render();if(throwOnFailure)throw error;return null;}finally{if(current===resolveSequence){clearInterval(preparationTimer);preparationTimer=null;}}
  }
  function renderIdentity(){
    const viewRun=displayedRun(),historical=replayView?.mode==='HISTORY',subject=viewRun?(viewRun.bound_subject||null):preview,record=subject?.artifact;
    identity.dataset.selectionStatus=subject?.status||(viewRun?'UNAVAILABLE':previewState);identity.dataset.primaryArtifactId=record?.id||'';identity.dataset.subjectRevision=String(record?.revision??'');identity.dataset.selectionDigest=subject?.selection_digest||'';
    identity.classList.toggle('ps-pending',!viewRun&&previewState==='RESOLVING');identity.setAttribute('aria-busy',String(!viewRun&&previewState==='RESOLVING'));
    if(!record){identity.replaceChildren(el('strong',{},viewRun?'Starsza misja bez przypiętej materializacji artefaktu':previewState==='RESOLVING'?'Rozpoznawanie wskazanego artefaktu':'Brak zweryfikowanego wyboru'),
      el('span',{},viewRun?'Widok zachowuje źródła i proces tej misji. Bieżący wybór nie zastępuje brakującej wersji historycznej.':previewError||(previewState==='RESOLVING'?'W toku: weryfikacja wskazania i materializacja źródeł · '+Math.floor((Date.now()-(preparationStarted||Date.now()))/1000)+' s. Następnie: podgląd i przygotowanie misji. Cel możesz już wpisać.':'Wybierz artefakt. Pusta scena nie zastępuje go przykładowym obiektem.')));return;}
    const origins={SCENE:'scena źródłowa',PANEL:'wybór w panelu',CONFIGURATION:'konfiguracja',HISTORY:'zapis historyczny'};
    identity.replaceChildren(el('strong',{},record.name||record.id),el('span',{},record.id+' · '+(record.revision===undefined?'wersja nieustalona':'r'+record.revision)+' · '+(record.digest||subject.selection_digest||'').slice(0,12)),
      el('small',{},'Wybór: '+(origins[subject.origin]||subject.origin||origin)+(viewRun?' · kontekst misji '+viewRun.id+' zamrożony':' · podgląd przed uruchomieniem')+(historical?' · zapis etapu r'+replayView.selected.revision+' · tylko odczyt':subject.historical?' · wersja historyczna, tylko odczyt':'')));
    if(subject?.selection_resolution?.source_unverified)identity.append(el('small',{},'Źródło bez potwierdzonych bajtów · tylko odczyt struktury.'));
    if(previewError&&!state.run)identity.append(el('span',{class:'ps-error'},previewError));
  }
  function scheduleProduct(){if(typeof client.resolveProduct!=='function')return;clearTimeout(productTimer);const sequence=++productSequence;
    if(goalMetrics(state.goal).error){state.product=null;return;}if(typeof client.resolveProduct!=='function')return;
    const literal=state.goal;
    productTimer=setTimeout(async()=>{try{const pin=await goalPin(literal);if(destroyed||sequence!==productSequence||literal!==state.goal)return;
      const value=await client.resolveProduct(literal,state.deliveryMode||'AUTO',pin);
      if(destroyed||sequence!==productSequence)return;state.product=value;updateProduct();
    }catch(error){if(!destroyed&&sequence===productSequence)productNote.textContent='Nie rozpoznano rezultatu: '+error.message;}},250);}
  function updateProduct(){const product=state.run?.product_resolution||state.product,mode=state.run?.delivery_mode||product?.mode||state.deliveryMode;
    const labels={ANALYSIS:'raport analityczny',SOURCE_CHANGE:'zmiana oprogramowania',DESIGN:'projekt rozwiązania',DATA:'wynik danych'};
    productNote.textContent=(mode==='AUTO'||!mode?'Rodzaj rezultatu zostanie rozpoznany z celu.':'Rezultat: '+(labels[mode]||mode))+
      (mode==='ANALYSIS'?' · badanie źródeł i opis ról; zapis raportu w pamięci aplikacji; bez zmian kodu.':'')+
      (state.run?' · kontrakt tej misji zamrożony.':product?.basis==='GOAL_CLASSIFICATION'?' · możesz zmienić rodzaj przed przygotowaniem.':'');
    analysisHost.hidden=mode!=='ANALYSIS';publish.disabled=busy||Boolean(state.run&&!ended(state.run))||mode==='ANALYSIS';
  }
  async function prepareProgram(){
    const literal=state.goal,pin=await goalPin(literal);
    if(destroyed||literal!==state.goal)throw Error('Cel zmienił się podczas przygotowania.');
    if(!logicChoices.includes(state.semanticLogic||'TIGER'))throw Error('Wybrana logika procesu jest niedostępna.');
    if(selectionRequired){await resolvePreview(true);if(previewState!=='READY'||!preview?.artifact)throw Error(previewError||'Wymagany jest rozpoznany artefakt.');if(preview.historical)throw Error('Wersja historyczna służy do odczytu. Wybierz bieżący artefakt dla nowej misji.');if(preview.selection_resolution?.source_unverified)throw Error('Brak potwierdzonego odczytu bajtów tego źródła.');}
    state.requestId ||= 'problem-'+crypto.randomUUID();
    if(destroyed||literal!==state.goal)throw Error('Cel zmienił się podczas przygotowania.');
    const args={id:state.requestId,description:literal,goal_input:pin,semantic_logic:state.semanticLogic||'TIGER',coordinator:state.coordinator,review_provider:state.reviewer||'AUTO',publish_sources:state.publish,
      acceptance_policy:'GOAL_OBLIGATIONS_V1',
      planning_review_policy:'MODEL_PLAN_REVIEW_V1',
      coordination_policy:'GENERATION_WORK_FRONTIER_V1',
      perception_policy:'SOURCE_BOUND_UI_V1',version_control:'GIT_REVIEW_V1',delivery_mode:state.deliveryMode||'AUTO',retention_policy:'BOUNDED_ARCHIVE_V1',
      budget:{max_steps:state.maxSteps,max_model_calls:state.maxCalls,max_seconds:state.maxSeconds,max_artifact_bytes:state.maxArtifactBytes||384000},
      ...(context?.subject?.ref?{ref:structuredClone(context.subject.ref),context:structuredClone(context.subject.context||{})}:{}),
      ...(selectionRequired?{selection_policy:'BOUND_ARTIFACT_V1',selection:{origin:preview.origin,context_digest:preview.context_digest,selection_digest:preview.selection_digest}}:{}),
      ...(state.predecessorId?{predecessor_id:state.predecessorId}:{})};
    const product=typeof client.resolveProduct==='function'?await client.resolveProduct(literal,state.deliveryMode||'AUTO',pin):null;
    if(product?.mode==='ANALYSIS'||state.deliveryMode==='ANALYSIS')args.analysis=analysisWidget?.getOptions()||state.analysis||{};
    if(destroyed||literal!==state.goal)throw Error('Cel zmienił się podczas przygotowania.');
    const prepared=await client.prepareProblem(args);
    if(prepared.goal!==literal||prepared.context?.goal_input?.sha256!==pin.sha256||prepared.context?.goal_input?.characters!==pin.characters||prepared.context?.goal_input?.bytes!==pin.bytes)
      throw Error('Odczyt przygotowanego celu nie jest zgodny z pełnym wejściem. Nie uruchomiono misji.');
    state.run=prepared;render();
  }
  async function startProgram(){if(!state.run||state.run.state!=='PREPARED')throw Error('Najpierw przygotuj konkretny program.');
    if(state.run.goal!==state.goal)throw Error('Cel zmieniony po przygotowaniu.');
    if(state.run.context?.goal_input){const pin=await goalPin(state.goal);if(pin.sha256!==state.run.context.goal_input.sha256)throw Error('Cel niezgodny z przygotowanym programem.');}
    state.run=await client.startProblem(state.run);render();loadHistory();}
  async function loadHistory(){if(selectionRequired&&!context?.subject?.ref){history.replaceChildren();return;}try{const response=await client.listProblems(context?.subject?.ref);
    if(destroyed)return;history.replaceChildren(...(response.items||[]).map(item=>button(item.goal+' · '+(captions[item.state]||item.state),
      async()=>{state.run=await client.getProblem(item.id);state.goal=state.run.goal;goal.value=goalDisplay(state.goal);scheduleGoalPin();
        eventCount=0;feed.replaceChildren();logNodes.clear();lastRevision=null;render();})));}catch(error){if(!destroyed)history.textContent=error.message;}}
  function showPublication(run){
    const waiting=run?.state==='WAITING_META_SBOM';
    const applied=run?.source_effect==='APPLIED_AND_READBACK_RECONCILED';
    const review=run?.source_publication_wait;
    publicationNotes.hidden=!(waiting||applied||review&&ended(run));
    publicationJump.hidden=!(waiting||applied);
    publicationJump.textContent=applied?'Zapis potwierdzony · szczegóły':'Zapis wstrzymany · szczegóły';
    publicationJump.dataset.applied=publicationNotes.dataset.applied=String(applied);
    const revision=run ? [run.id,run.state,run.revision].join('/') : '';
    if(observedRevision!==revision||publicationNotes.hidden){
      observedRequests.clear();observedRevision=revision;publicationKey='';
    }
    if(publicationNotes.hidden){resumePublication.hidden=true;resumePublication.disabled=true;return;}
    const plans=applied?publishedSourceRows(run):Array.isArray(review?.plans)?review.plans:[];
    const expired=!applied&&(waiting&&publicationExpired(run)||run.state==='TIMED_OUT');
    resumePublication.hidden=!waiting||expired;
    resumePublication.disabled=resumePublication.hidden||busy||!run.digest||typeof client.resumeProblemPublication!=='function';
    const commit=run.git_finalization?.commit||run.git_review?.head;
    const remote=run.git_review?.remote_pr;
    const integrated=run.git_finalization?.stages?.find(stage=>['FAST_FORWARD','MERGE'].includes(stage.id)&&stage.status==='DONE');
    const key=JSON.stringify([run.id,run.state,run.source_effect,plans,expired,run.deadline_unix,commit,remote,integrated]);
    if(key===publicationKey)return;
    publicationKey=key;
    const effect=run.source_effect==='NONE'?'Kandydat zachowany. Misja nie zapisała zmian w źródłach.':
      run.source_effect==='PARTIALLY_APPLIED'?'Część zmian została zapisana. Poniżej pozostałe plany publikacji.':
      run.source_effect==='APPLIED_AND_READBACK_RECONCILED'?'Zapis w źródłach potwierdzono odczytem.':'Brak potwierdzonego wyniku zapisu w źródłach.';
    const deadline=!applied&&Number.isFinite(run.deadline_unix)?new Date(run.deadline_unix*1000).toLocaleString('pl-PL',{timeZoneName:'short'}):null;
    publicationMessage.replaceChildren(el('strong',{},applied?'Zmiany zapisane w źródłach':expired?'Upłynął termin publikacji':waiting?'Zapis wstrzymany przez META-SBOM':'Publikacja zakończonej misji'),
      el('p',{},effect),...(commit?[el('p',{},'Lokalny commit kandydata ',el('code',{},commit.slice(0,12)))]:[]),
      ...(integrated?[el('p',{},integrated.id==='FAST_FORWARD'?'Git lokalny · potwierdzono fast-forward':'Git lokalny · potwierdzono scalenie')]:[]),
      ...(remote?.status?[el('p',{},'GitHub · '+({NOT_CREATED:'brak utworzonego PR',DRAFT_CREATED:'utworzono szkic PR',OPEN:'otwarty PR'}[remote.status]||remote.status),
        /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/pull\/\d+$/.test(remote.url)?el('a',{href:remote.url,target:'_blank',rel:'noopener noreferrer'},' · Otwórz PR'):null)]:[]),
      ...(!applied?[el('p',{},waiting&&!expired?'Operator sprawdza wnioski. Po dopuszczeniu wszystkich wymaganych zmian wybierz „Wznów zapis tej misji”.':
        expired&&waiting?'Aby rozpocząć nowe zadanie, wybierz „Zatrzymaj”, a następnie „Nowe zadanie”.':
        expired?'Aby przygotować kolejną misję, wybierz „Nowe zadanie”.':'Wnioski tej misji są dostępne do przeglądu.')]:[]),
      el('small',{},'Misja '+run.id+(deadline?' · termin '+deadline:'')));
    publicationRequests.replaceChildren(...plans.map(item=>{
      const read=observedRequests.get(item.digest);
      const reason=publicationReasons[item.reason]||item.reason||'Brak odczytu decyzji';
      const row=el('div',{class:'ps-publication-request'},el('strong',{},item.path||'Ścieżka nieustalona'),
        el('span',{'data-publication-status':item.digest},read?'Odczyt w panelu operatora · '+read:
          applied?'Zapis potwierdzony':'Przy sprawdzeniu przez misję · '+reason));
      if(item.receipt)row.append(el('small',{},'Świadectwo ',el('code',{},item.receipt)));
      if(item.sha256)row.append(el('small',{},'SHA-256 pliku ',el('code',{},item.sha256)));
      if(/^[a-f0-9]{64}$/.test(item.digest)){
        row.append(el('button',{type:'button',onclick:()=>openPublicationRequest(run.id,item.digest),'aria-label':'Otwórz wniosek META-SBOM dla '+item.path},'Otwórz wniosek META-SBOM'),
          el('small',{},'SHA-256 wniosku ',el('code',{},item.digest)));
      }
      return row;
    }));
    if(!plans.length)publicationRequests.append(el('p',{},applied?'Brak szczegółów plików w tym odczycie.':'Szczegóły wniosków są niedostępne w tym odczycie.'));
  }
  async function openPublicationRequest(missionId,digest){
    try{
      const deck=globalThis.window?.LionControlDeck;
      if(!deck?.openMetaRequest)throw Error('Panel operatora META-SBOM jest niedostępny. Odśwież Studio.');
      await deck.openMetaRequest(digest,label=>{
        if(destroyed||state.run?.id!==missionId)return;
        observedRequests.set(digest,label);
        const statusRow=publicationRequests.querySelector('[data-publication-status="'+digest+'"]');
        if(statusRow)statusRow.textContent='Odczyt w panelu operatora · '+label;
      });
    }catch(error){say(error.message||String(error),true);}
  }
  function updateControls(){const wait=state.run?.execution_status?.wait;resumeTransport.hidden=!(state.run?.execution_status?.presentation_state==='WAITING_TRANSPORT'&&wait?.paused&&wait?.can_resume&&typeof client.resumeProblemTransport==='function');
    showPublication(state.run);
    if(control&&control.problem_id!==state.run?.id){control=null;controlSequence++;}
    const active=state.run&&!ended(state.run)&&state.run.state!=='PREPARED';
    const resolving=!state.run&&selectionRequired&&previewState==='RESOLVING';root.setAttribute('aria-busy',String(busy||resolving));operationStatus.dataset.active=String(busy||resolving);
    operationLabel.textContent=busy?busyLabel:resolving?'Materializacja wskazanego artefaktu i odczyt źródeł…':'Gotowe do działania';
    prepare.textContent=busy&&busyLabel==='Przygotowywanie programu…'?'Przygotowuję…':'Przygotuj program';
    goal.readOnly=busy||Boolean(active);goalFile.disabled=goal.readOnly;updateGoalNote();
    prepare.disabled=busy||Boolean(active)||checkedGoal!==state.goal||!checkedPin||!logicChoices.includes(state.semanticLogic||'TIGER')||Boolean(goalMetrics(state.goal).error)||(selectionRequired&&(previewState!=='READY'||preview?.historical||preview?.selection_resolution?.source_unverified));
    start.disabled=busy||state.run?.state!=='PREPARED'||state.run.goal!==state.goal||Boolean(goalMetrics(state.goal).error)||
      (state.run.context?.goal_input&&(checkedGoal!==state.goal||checkedPin?.sha256!==state.run.context.goal_input.sha256))||(selectionRequired&&(!state.run?.bound_subject||state.run.bound_subject.historical));read.disabled=busy||problemExecution(state.run||{}).contextBlocked||!(state.run?.active_call||state.run?.state==='OUTCOME_UNKNOWN'||state.run?.state==='FINISHING');
    const retirementPending=state.run?.state==='CANCELLED'&&state.run?.transport_retirement?.closed===false;
    cancel.disabled=busy||!state.run||(ended(state.run)&&!retirementPending);
    cancel.textContent=retirementPending?'Uzgodnij oczekiwanie':'Zatrzymaj';for(const input of [provider,reviewer,semanticLogic,steps,calls,seconds,publish,deliveryMode,budgetProfile,artifactBytes])input.disabled=busy||Boolean(active);
    const boundLogic=state.run?.context?.semantic_process_logic?.id;
    if(boundLogic)semanticLogic.value=boundLogic;
    semanticLogic.disabled=busy||Boolean(state.run&&!ended(state.run));
    inspectControl.disabled=busy||!state.run;resume.disabled=busy||!state.run||!control?.actions?.resume;continueProgram.disabled=busy||!state.run||!control?.actions?.continue;correction.disabled=busy||!state.run;
    processControl.hidden=typeof client.problemControl!=='function'||!state.run;analysisWidget?.setDisabled(busy||Boolean(active));updateProduct();}
  function renderTaskStack(run,basis={}){
    const git=run?.git_finalization;gitStages.hidden=!git?.enabled;
    if(git?.enabled){
      const labels={DONE:'potwierdzono',WAITING:'oczekuje',NOT_REQUIRED:'bez zmian',HISTORICAL_RECORD:'zapis historyczny'};
      gitStages.replaceChildren(el('strong',{},'Zakończenie · Git lokalny'),
        ...(git.stages||[]).map(stage=>el('p',{class:'bd-note'},stage.label+' · '+(labels[stage.status]||stage.status))),
        ...(git.branch?[el('small',{},'Gałąź: '+git.branch)]:[]),
        ...(git.commit?[el('p',{class:'bd-note'},'Commit: '+git.commit.slice(0,12))]:[]),
        ...(git.merge_commit?[el('p',{class:'bd-note'},'Merge: '+git.merge_commit.slice(0,12))]:[]),
        el('small',{},'Publikacja zdalna jest osobnym działaniem.'));
    }
    const historical=Boolean(basis.historical);taskColumn.dataset.viewMode=historical?'HISTORY':'LIVE';
    taskColumn.dataset.viewRevision=String(historical?basis.revision??'':run?.revision??'');taskColumn.dataset.liveRevision=String(state.run?.revision??'');taskColumn.dataset.missionId=run?.id||'';
    taskBudget.textContent=run?'Działania '+(run.step??0)+' / '+(run.budget?.max_steps??'?')+' · wywołania '+(run.model_calls??0)+' / '+(run.budget?.max_model_calls??'?'):'';
    const cognition=run?.cognitive_progress;
    if(cognition){taskBudget.textContent+=' · źródła: '+cognition.model_delivery.source_characters+' / '+cognition.acquisition.source_characters+' znaków przekazanych / pobranych';
      taskBudget.title='Przekazane zakresy źródeł są liczone raz dla danej wersji. Odczyty i opinie modeli nie potwierdzają realizacji celu. Kandydatów plików: '+cognition.implementation.candidate_paths+'.';}
    else taskBudget.title='';
    taskMode.textContent=run?(historical?'Zapis etapu r'+basis.revision+' · tylko podgląd':'Bieżący stos misji')+' · '+run.id:'Stos powstanie po przygotowaniu programu.';
    if(!run){taskCurrent.replaceChildren(el('p',{class:'bd-note'},'Nie ma jeszcze wybranego działania ani wywołania modelu.'));
      taskCalls.replaceChildren();taskDetails.clear();return;}
    const actualCall=(run.calls||[]).find(call=>call.id===run.active_call),uncertainCall=run.state==='OUTCOME_UNKNOWN'||Boolean(run.execution_status?.exact_readback_only),active=!ended(run)&&run.execution_status?.active!==false&&!uncertainCall&&run.execution_status?.presentation_state!=='WAITING_TRANSPORT'&&Boolean(actualCall),
      waiting=active&&actualCall.status==='IN_PROGRESS',pending=run.pending,open=taskCurrent.querySelector('details')?.open;
    const current=el('details',{open:Boolean(open)},el('summary',{},pending?'Wybrane działanie: '+pending.capability:actualCall?'Rola: '+(actualCall.role||actualCall.purpose):'Brak wybranego działania'),
      el('p',{class:'bd-note'},pending?'Identyfikator działania: '+pending.id:actualCall?'Identyfikator wywołania: '+actualCall.id:'Następne działanie nie zostało jeszcze zapisane.'),
      el('pre',{},JSON.stringify(pending||actualCall||{},null,2)));
    if(pending)current.append(button('Pokaż wykonawcę na grafie',()=>{nativeScene?.select('worker:'+pending.id);}));
    else if(actualCall)current.append(button('Pokaż rolę na grafie',()=>{nativeScene?.select('drone:'+actualCall.provider+':'+actualCall.role);}));
    taskCurrent.replaceChildren(current);
    const obligations=problemAgenda(run);
    agendaStats.textContent='Plan realizacji · '+obligations.rows.length+' obowiązków';
    agendaSummary.textContent=obligations.text;agendaNext.textContent=run.next_action||'';
    const retained=new Set();
    for(const[index,row]of obligations.rows.entries()){
      retained.add(row.id);let nodes=obligationNodes.get(row.id);
      if(!nodes){const kind=el('span',{class:'ps-obligation-kind'}),title=el('strong',{class:'ps-task-title'}),label=el('span',{class:'ps-task-status'}),
        description=el('p',{}),dependencies=el('small',{class:'ps-task-dependencies'}),proof=el('pre',{}),
        inspect=button('Pokaż powiązany artefakt',()=>{const current=nodes.row,target=current.artifact_id?'artifact:'+current.artifact_id:current.kind==='SOURCE'&&current.target?'source:'+current.target:null;if(target)nativeScene?.select(target);}),
        details=el('details',{class:'ps-obligation','data-obligation-id':row.id},el('summary',{},kind,title,label),dependencies,description,inspect,proof);
        nodes={details,kind,title,label,description,dependencies,inspect,proof,row};obligationNodes.set(row.id,nodes);obligationList.append(details);}
      nodes.row=row;nodes.kind.textContent=(index+1)+'. '+row.kind;nodes.title.textContent=row.description||row.id;nodes.label.textContent=row.label;
      nodes.details.dataset.status=row.status||'UNKNOWN';nodes.description.textContent='Identyfikator obowiązku: '+row.id;
      nodes.dependencies.textContent=(row.depends_on||[]).length?'Zależności: '+row.depends_on.join(' → '):'Brak zależności zapisanych w planie.';
      nodes.inspect.hidden=!row.artifact_id&&!(row.kind==='SOURCE'&&row.target);
      const at=obligationList.children[index];if(at!==nodes.details){if(at)obligationList.insertBefore(nodes.details,at);else obligationList.append(nodes.details);}
      const literal=JSON.stringify({id:row.id,depends_on:row.depends_on||[],paths:row.paths||[],evidence:row.evidence||[],
        ...(row.target?{target:row.target}:{}),...(row.artifact_id?{artifact_id:row.artifact_id}:{}),...(row.candidate_digest?{candidate_digest:row.candidate_digest}:{})},null,2);
      if(nodes.proof.textContent!==literal)nodes.proof.textContent=literal;
    }
    for(const[id,nodes]of obligationNodes)if(!retained.has(id)){nodes.details.remove();obligationNodes.delete(id);}
    legacyNodes.replaceChildren(...Object.values(run.nodes||{}).slice(0,16).map(node=>el('div',{class:'ps-node'},el('span',{},node.kind),el('span',{},node.goal))));
    if(!taskCalls.querySelector('h4'))taskCalls.prepend(el('h4',{},'Wywołania modeli'));
    const calls=[...(run.calls||[])].slice(-8).reverse();if(actualCall&&!calls.some(call=>call.id===actualCall.id))calls.unshift(actualCall);
    const visible=new Set();
    for(const[callIndex,call]of calls.entries()){visible.add(call.id);let item=taskDetails.get(call.id);
      if(!item){const name=el('strong',{}),status=el('span',{}),dot=el('span',{class:'ps-state-dot','aria-hidden':'true'}),proof=el('pre',{}),
        details=el('details',{class:'ps-task-call','data-call-id':call.id},el('summary',{},dot,name,status),proof);item={details,name,status,proof};taskDetails.set(call.id,item);taskCalls.append(details);}
      const at=taskCalls.children[callIndex+1];if(at!==item.details){if(at)taskCalls.insertBefore(item.details,at);else taskCalls.append(item.details);}
      const isCurrent=active&&call.id===actualCall.id,isWaiting=isCurrent&&call.status==='IN_PROGRESS';
      item.details.dataset.waiting=String(!historical&&isWaiting);item.details.dataset.status=call.proposal_status||call.status||'UNKNOWN';
      item.name.textContent=(call.role||call.purpose||'Rola modelu')+' · '+call.provider;
      const label=uncertainCall&&call.id===actualCall?.id?'Wynik nieustalony · odczyt tej samej wysyłki':callStates[isWaiting?'IN_PROGRESS':call.proposal_status||call.status]||call.status||'Stan nieoznaczony';
      item.status.textContent=(historical?'Wtedy: ':call.status==='IN_PROGRESS'&&!isCurrent?'Zapisany stan: ':'')+label;
      const capacity=call.outcome_summary?.local_capacity;
      if(capacity?.context_tokens){const output=capacity.effective_output_tokens??capacity.available_output_tokens??0;
        item.status.textContent+=' · kontekst '+capacity.input_tokens+'/'+capacity.context_tokens+' · odpowiedź '+output+' tokenów';}
      const literal=JSON.stringify(call,null,2);if(item.proof.textContent!==literal)item.proof.textContent=literal;
    }
    for(const[id,item]of taskDetails)if(!visible.has(id)){item.details.remove();taskDetails.delete(id);}
    if(!calls.length){const empty=el('p',{class:'bd-note ps-task-no-calls'},'Brak zapisanych wywołań modeli.');if(!taskCalls.querySelector('.ps-task-no-calls'))taskCalls.append(empty);}
    else taskCalls.querySelector('.ps-task-no-calls')?.remove();
  }
  function render(){
    if(destroyed)return;const run=state.run;updateControls();if(replay)replay.setLive(run);renderIdentity();renderTaskStack(displayedRun(),displayBasis());
    if(!run){showConnection.hidden=true;status.textContent='Przygotuj program dla opisanego celu.';brief.replaceChildren();
      agendaStats.textContent='Plan realizacji';agendaSummary.textContent='Powstanie z opisu zadania i zostanie związany z jego źródłami.';
      obligationList.replaceChildren();obligationNodes.clear();legacyNodes.replaceChildren();agendaNext.textContent='';
      result.replaceChildren();delivery.replaceChildren();reviewDetails.hidden=true;drawScene();return;}
    const execution=problemExecution(run);
    status.textContent=execution.text;
    showConnection.hidden=!(execution.connectionBlocked&&connectionPanel?.open);
    status.classList.toggle('ps-error',['DEFERRED','TIMED_OUT'].includes(run.state)||
      run.state==='OUTCOME_UNKNOWN'&&!run.execution_status?.exact_readback_only);
    if(lastRevision===run.revision)return;lastRevision=run.revision;
    const perspectives=problemPerspectives(run),current=perspectives.current,value=current?.value;
    const decisionNotes=[];
    if(typeof value?.reason==='string')decisionNotes.push(el('p',{},'Uzasadnienie działania: '+value.reason));
    if(perspectives.rejected)decisionNotes.push(el('small',{},'Ostatnia propozycja została odrzucona; poniżej zachowana perspektywa modelu.'));
    if(perspectives.perspective)decisionNotes.push(el('small',{},
      'Perspektywa modelu · krok '+perspectives.perspective.step+' · INFER · bez potwierdzenia wyniku'));
    for(const [key,label] of [['hypothesis','Hipoteza'],
      ['counter_hypothesis','Kontrhipoteza'],['falsifier','Próba rozstrzygająca']]){
      const annotation=perspectives.perspective?.value?.[key];
      if(typeof annotation==='string')decisionNotes.push(el('p',{},label+': '+annotation));
    }
    brief.replaceChildren(el('strong',{},value?.core?.unknown||(value?.reason?'Bieżąca decyzja':'Rozpoznanie centralnej niewiadomej')),
      ...decisionNotes);
    const obligations=problemAgenda(run);
    const atBottom=feed.scrollHeight-feed.scrollTop-feed.clientHeight<24;
    for(const event of run.journal?.events||run.events||[]){
      const key=event.id||String(event.seq);let item=logNodes.get(key);
      if(!item){const message=el('span',{}),meta=el('small',{}),proof=el('pre',{});
        const details=el('details',{'data-event-seq':event.seq??key,'data-status':event.status||event.state||'',
          class:'ps-log-entry'+(event.level==='ERROR'||eventFailures[event.status]||event.state==='DEFERRED'?' ps-error':'')},
          el('summary',{},el('time',{},new Date(event.at).toLocaleTimeString()),message),meta,proof);
        item={details,message,meta,proof,event};logNodes.set(key,item);feed.append(details);}
      item.event=event;item.message.textContent=problemEventText(event);
      item.meta.textContent=[event.phase||event.kind,event.provider,event.role,event.purpose].filter(Boolean).join(' · ');
      const literal=JSON.stringify(event,null,2);if(item.proof.textContent!==literal)item.proof.textContent=literal;
    }
    if(run.history_projection)while(logNodes.size>500){const [key,item]=logNodes.entries().next().value;item.details.remove();logNodes.delete(key);}
    filterLog();eventCount=(run.events||[]).length;if(atBottom&&logFollow.checked)feed.scrollTop=feed.scrollHeight;
    stats.replaceChildren(...problemStatistics(run).map(item=>el('p',{},`${item.label}: średnio ${item.mean.toFixed(1)} s · n=${item.samples}`)),
      ...(run.journal?[el('p',{},`Odpowiedzi modeli: ${run.journal.counts.model_responses}`),
        el('p',{},`Odrzucone propozycje: ${run.journal.counts.rejected_proposals}`),
        el('p',{},`Propozycje kodu: ${run.journal.counts.worker_proposals}`),
        el('p',{},run.journal.counts.published?'Zapis potwierdzony odczytem':'Zapis kodu niepotwierdzony')]:[]),
      el('small',{},'Czasy dotyczą odpowiedzi modelu. Walidacja propozycji i efekt działania są rozliczane osobno.'));
    const material=run.materialization;
    delivery.replaceChildren();
    if(material){
      const paths=material.source_candidates.flatMap(a=>a.paths);
      delivery.append(el('strong',{},'Realizacja celu'),
        el('div',{},`Przypięte pliki: ${material.source_inputs} · Zlecenia workerów: ${material.worker_calls} · Pliki kandydatów: ${paths.length}`),
        el('div',{},material.source_effect==='APPLIED_AND_READBACK_RECONCILED'?'Zapis potwierdzony odczytem':paths.length?
          material.working_candidate?.last_delivery?.completion==='CONTINUE'?'Wspólny szkic · implementacja trwa przed oceną całości':'Kandydat czeka na ocenę i zapis':'Zmiana kodu jeszcze nie powstała'),
        ...paths.map(path=>el('code',{},path)),
        ...material.checks.map(check=>el('span',{class:'bd-note'},`${check.capability}: ${check.status} `)));
      if(material.working_candidate?.artifact_id)delivery.append(el('small',{},'Wspólny kandydat: '+material.working_candidate.artifact_id));
      if(obligations.enabled)delivery.append(el('small',{},obligations.verified?
        'Dowody zadeklarowanych warunków zachowane; ocena pokrycia całego celu jest osobnym krokiem.':
        'Wynik wymaga jeszcze dowodów zadeklarowanych warunków.'));
    }
    const review=run.last_review?.value,issues=[...(review?.blocking_issues||[]),...(review?.unverified||[])];
    reviewDetails.hidden=!issues.length;reviewItems.replaceChildren(...issues.map(text=>el('p',{},text)));
    result.replaceChildren();
    if(run.result){result.append(el('strong',{},run.result.summary||'Zachowany wynik'),
      el('p',{},run.source_effect==='APPLIED_AND_READBACK_RECONCILED'?'Zmiany zapisano i potwierdzono odczytem.':'Artefakt wyniku zachowano w bazie.'),
      el('p',{class:'bd-note'},run.goal_verified?'Jawne warunki operatora potwierdzono.':run.declared_outcome_verified||run.outcome_verified?
        'Dowody zadeklarowanego odbioru potwierdzono; szczegółowy zakres jest pokazany w planie.':
        'Zachowany wynik nie potwierdza jeszcze realizacji całego celu. Zakres dowodów jest pokazany w planie.'));
      const artifact=run.artifacts?.[run.result.artifact_id];if(artifact?.kind==='ANALYSIS_REPORT'&&analysisModule){
        const reportHost=el('div',{'data-analysis-result':'true'});result.append(reportHost);analysisModule.renderAnalysisReport(reportHost,artifact.value,{client});
        const pin=run.analysis_report?.digest;if(pin&&pin!==analysisHistoryPin){analysisHistoryPin=pin;analysisWidget?.refreshHistory().catch(()=>{});}
      }else if(artifact)result.append(el('pre',{},JSON.stringify(artifact.value,null,2)));}
    if(run.defer){
      result.append(el('strong',{},'Ta misja nie wykonuje już zadań.'),el('p',{},execution.text));
      for(const obstacle of execution.obstacles)result.append(el('p',{},
        obstacle.capability+' · '+String(typeof obstacle.reason==='string'?obstacle.reason:JSON.stringify(obstacle.reason))));
      result.append(el('p',{class:'bd-note'},'Historia i kandydaci są zachowane. Nowe zadanie może korzystać z tych doświadczeń.'));
    }
    if(run.blockage)result.append(el('p',{},'Wykonawca: '+run.blockage.provider+' · potrzebny odczyt tego samego żądania.'),
      el('pre',{},JSON.stringify(run.blockage,null,2)));
    if(!jsonDetails.open)json.textContent=JSON.stringify(run,null,2);
    drawScene();
  }
  function drawScene(){
    if(nativeScene){
      const run=displayedRun()||{artifacts:{},bound_subject:preview};
      const basis=displayBasis();
      nativeScene.setData(problemScene(run),basis);artifactBrowser?.setData(run,basis);return;
    }
    if(!geometry)return;
    const model=problemScene(displayedRun()||{},Math.max(640,(sceneFrame.clientWidth||660)-18)),byId=new Map(model.nodes.map(n=>[n.id,n]));
    scene.setAttribute('viewBox',`0 0 ${model.width} ${model.height}`);scene.setAttribute('height',String(model.height));
    scene.style.width=model.width*sceneView.zoom+'px';scene.style.height=model.height*sceneView.zoom+'px';
    sceneScale.textContent=Math.round(sceneView.zoom*100)+'%';
    const svg=(tag,attrs)=>{const node=doc.createElementNS('http://www.w3.org/2000/svg',tag);for(const[k,v]of Object.entries(attrs))node.setAttribute(k,String(v));return node;};
    if(!sceneEdges){sceneEdges=svg('g',{});sceneItems=svg('g',{});scene.append(sceneEdges,sceneItems);}
    sceneEdges.replaceChildren();
    for(const edge of model.edges){const a=byId.get(edge.from),b=byId.get(edge.to);if(a&&b)sceneEdges.append(svg('line',{
      x1:a.x,y1:a.y,x2:b.x,y2:b.y,class:edge.active?'ps-link ps-active':'ps-link'}));}
    const retained=new Set();
    for(const node of model.nodes){retained.add(node.id);let item=sceneNodes.get(node.id);
      if(!item){const group=svg('g',{tabindex:0,role:'button','data-monitor-id':node.id}),solid=svg('g',{}),
        leader=svg('line',{class:'ps-label-leader'}),label=svg('foreignObject',{'data-monitor-label':node.id}),
        title=el('strong',{}),description=el('span',{}),meta=el('small',{}),card=el('div',{class:'ps-callout'},title,description,meta);
        label.append(card);group.append(leader,solid,label);sceneItems.append(group);item={group,solid,leader,label,title,description,meta,node};
        const inspect=()=>{state.selectedMonitorId=item.node.id;jsonDetails.open=true;json.textContent=JSON.stringify(item.node.data,null,2);drawScene();};
        group.addEventListener('click',inspect);group.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();inspect();}});
        sceneNodes.set(node.id,item);}
      item.node=node;item.group.setAttribute('class','ps-solid ps-'+node.kind.toLowerCase()+(node.active?' ps-active':'')+(state.selectedMonitorId===node.id?' ps-selected':''));
      item.group.setAttribute('aria-pressed',String(state.selectedMonitorId===node.id));
      item.group.setAttribute('aria-label',node.label+' · '+node.description);
      item.title.textContent=node.label;item.description.textContent=node.description.length>120?
        node.description.slice(0,119)+'… (szczegóły po wyborze)':node.description;
      item.meta.textContent=(node.active?'W toku · ':'')+(callStates[node.state]||node.state||
        {ARTIFACT:'Artefakt / przypięte źródło',DRONE:'Dron logiczny',WORKER:'Wykonawca działania'}[node.kind]||node.kind);
      for(const [key,value]of Object.entries(node.card))item.label.setAttribute(key,String(value));
      for(const[key,value]of Object.entries({x1:node.x+19,y1:node.y,x2:node.card.x-5,y2:node.y}))item.leader.setAttribute(key,String(value));
      item.solid.replaceChildren();
      const projected=geometry.vertices.map(([x,y,z])=>[node.x+(x*.82+z*.40)*10,node.y+(y*.77-z*.28)*10]);
      const faces=geometry.faces.filter(face=>face.normal[0]*.40+face.normal[1]*-.28+face.normal[2]*.82>0)
        .sort((a,b)=>(a.centroid[0]*.40-a.centroid[1]*.28+a.centroid[2]*.82)-(b.centroid[0]*.40-b.centroid[1]*.28+b.centroid[2]*.82));
      for(const face of faces)item.solid.append(svg('polygon',{points:face.vertices.map(i=>projected[i].join(',')).join(' ')}));
    }
    for(const[id,item]of sceneNodes)if(!retained.has(id)){item.group.remove();sceneNodes.delete(id);}
    sceneFrame.scrollLeft=sceneView.left;sceneFrame.scrollTop=sceneView.top;
  }
  function filterLog(){const search=(logSearch.value||'').toLocaleLowerCase(),phase=logPhase.value||'ALL';
    for(const item of logNodes.values()){const e=item.event,p=e.phase||e.kind||'';
      item.details.hidden=Boolean(search&&!JSON.stringify(e).toLocaleLowerCase().includes(search))||
        !(phase==='ALL'||phase==='ERROR'&&(e.level==='ERROR'||Boolean(eventFailures[e.status]))||
          phase==='MODEL'&&(p==='MODEL_REQUEST'||p==='MODEL_RESPONSE'||e.kind==='COGNITION'||e.kind==='OBSERVATION')||p===phase);}}
  const resize=typeof ResizeObserver==='undefined'?null:new ResizeObserver(()=>{if(!destroyed)drawScene();});
  resize?.observe(sceneFrame);
  render();
  if(state.uiView){
    for(const detail of root.querySelectorAll('details')){const key=detail.id||detail.querySelector('summary')?.textContent;
      if(Object.hasOwn(state.uiView.details,key))detail.open=state.uiView.details[key];}
    tools.scrollTop=state.uiView.toolsScroll;
    if(jsonDetails.open&&state.uiView.jsonText!==undefined)json.textContent=state.uiView.jsonText;
  }
  loadHistory();
  if(selectionRequired&&previewState!=='READY')resolvePreview();
  timer=setInterval(async()=>{if(destroyed||busy||polling||!state.run||ended(state.run)||state.run.state==='PREPARED'||host.closest?.('[hidden]'))return;
    polling=true;const requestedId=state.run.id;try{const run=await client.getProblem(requestedId);if(!destroyed&&state.run?.id===requestedId&&run.id===requestedId&&
      (!Number.isInteger(run.revision)||!Number.isInteger(state.run.revision)||run.revision>=state.run.revision)){state.run=run;render();}}
    catch(error){if(!destroyed)say(error.message||String(error),true);}finally{polling=false;}},2000);
  return Object.freeze({setGoal(value){if(busy||state.run&&!ended(state.run)){say('Zakończ bieżącą misję przed zmianą celu.',true);return false;}state.predecessorId=state.run?.id||state.predecessorId;state.run=null;state.requestId=null;setGoalDraft(String(value));render();return true;},focus(){nativeScene?.refreshLayout?.();goal.focus({preventScroll:true});},attachTools(node){if(node)tools.append(node);},getState(){return structuredClone({...state,processPreview:replayView?{mode:replayView.mode,missionId:replayView.missionId,revision:replayView.selected?.revision,loading:replayView.loading}:null});},
    destroy(){state.uiView={toolsScroll:tools.scrollTop,jsonText:jsonDetails.open?json.textContent:undefined,details:Object.fromEntries([...root.querySelectorAll('details')]
      .map(detail=>[detail.id||detail.querySelector('summary')?.textContent,detail.open]))};
      destroyed=true;goalSequence++;connectionPanel?.destroy?.();controlSequence++;clearInterval(preparationTimer);productSequence++;if(productTimer!==null)clearTimeout(productTimer);analysisWidget?.destroy();resolveSequence++;stopReplay();replay?.destroy();clearInterval(timer);resize?.disconnect();nativeScene?.destroy();artifactBrowser?.destroy();}});
}
