/* A view of one finite branch-development mission. The client is supplied by
 * Panel A; this module owns no scheduler, transport or writes. */
const copy = value => structuredClone(value);
const list = value => Array.isArray(value) ? value : value?.items || [];
const pretty = value => JSON.stringify(value, null, 2);
const stores = new Map();
const unwrap = response => response?.run || response?.mission || response;
const duration = seconds => Number.isFinite(Number(seconds)) && seconds !== null ? (Number(seconds)<60 ? Math.round(Number(seconds))+' s' : Math.floor(Number(seconds)/60)+' min '+Math.round(Number(seconds)%60)+' s') : 'brak pomiarów';
const referenceIdentity = value => typeof value === 'string' ? {kind: value.startsWith('ui:') ? 'UI_COMPONENT' : 'REFERENCE', id: value} : {kind: value?.kind, id: value?.id, project_id: value?.project_id};
const sameReference = (a, b) => JSON.stringify(referenceIdentity(a)) === JSON.stringify(referenceIdentity(b));

// Reconcile owned view nodes in place. Native details.open, focus, text selection
// and scroll belong to the reader, not to an incoming status snapshot.
export function patchBranchView(parent, freshChildren) {
  const key = n => n.getAttribute?.('data-view-key') || n.id || n.getAttribute?.('data-drone') || n.getAttribute?.('data-step') || n.getAttribute?.('data-event');
  const tag = n => n.nodeType === 3 ? '#text' : n.tagName;
  const old = Array.from(parent.childNodes), used = new Set();
  freshChildren.forEach((fresh,index) => {
    const k=key(fresh), previous=k ? old.find(n=>!used.has(n)&&key(n)===k&&tag(n)===tag(fresh)) : old[index];
    let node=fresh;
    if(previous && !used.has(previous) && tag(previous)===tag(fresh) && key(previous)===k){
      node=previous;used.add(node);
      if(node!==fresh){
        if(tag(node)==='#text') {if(node.nodeValue!==fresh.nodeValue)node.nodeValue=fresh.nodeValue;}
        else {
          const attrs=fresh._bdAttrs||{};
          for(const name of Object.keys(node._bdAttrs||{}))if(!(name in attrs)&&!name.startsWith('on')&&name!=='open')node.removeAttribute(name);
          for(const [name,value] of Object.entries(attrs)){
            if(name.startsWith('on')||name==='open')continue;
            if(name==='class'){if(node.namespaceURI==='http://www.w3.org/2000/svg')node.setAttribute('class',value);else if(node.className!==value)node.className=value;}
            else if(node.namespaceURI==='http://www.w3.org/2000/svg'){if(node.getAttribute(name)!==String(value))node.setAttribute(name,String(value));}
            else if(name==='disabled')node.disabled=Boolean(value);
            else if(name in node && !name.startsWith('aria-')&&!name.startsWith('data-')&&name!=='role'){if(node[name]!==fresh[name])node[name]=fresh[name];}
            else if(value!==false&&value!==undefined&&value!==null){if(node.getAttribute(name)!==String(value))node.setAttribute(name,String(value));}
          }
          node._bdAttrs=attrs;node._bdEvents=fresh._bdEvents;
          // The strict fixture represents text as a leaf element; real DOM uses
          // Text nodes and follows the branch above.
          if(node.tagName==='TEXT' && node.textContent!==fresh.textContent)node.textContent=fresh.textContent;
          else patchBranchView(node,Array.from(fresh.childNodes));
        }
      }
    }
    const at=parent.childNodes[index];
    if(at!==node){if(at)parent.insertBefore(node,at);else parent.append(node);}
  });
  for(const node of old)if(!used.has(node)&&node.parentElement===parent&&!freshChildren.includes(node))node.remove();
}

// The mission view consumes the same frozen geometry exported by the modeler.
// No second artifact solid or alternate face identity is defined in this module.
let missionGeometry=null,geometryLoad=null,geometryLoadError='';
const geometryListeners=new Set();
export function setMissionGeometry(geometry) {
  if(geometry?.profile!=='truncated-octahedron-14'||geometry.vertices?.length!==24||geometry.faces?.length!==14||
      !geometry.vertices.every(v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite))||
      !geometry.faces.every(face=>typeof face.face_id==='string'&&Array.isArray(face.vertices)&&[4,6].includes(face.vertices.length)&&face.vertices.every(i=>Number.isInteger(i)&&i>=0&&i<24)))throw Error('MISSION_MODELER_GEOMETRY_REQUIRED');
  missionGeometry=geometry;geometryLoadError='';for(const listener of geometryListeners)listener();return geometry;
}
function loadMissionGeometry() {
  if(missionGeometry||geometryLoad||typeof window==='undefined'||!window.document)return;
  geometryLoad=import('./renderer.js').then(module=>setMissionGeometry(module.GEOMETRY)).catch(()=>{
    geometryLoadError='Geometria modelera nie jest dostępna. Odczytaj szczegóły połączenia aplikacji.';
    for(const listener of geometryListeners)listener();
  });
}
export function fleetSceneModel(mission) {
  const live=!terminal(mission)&&!uncertain(mission),nodes=[],edges=[];
  const pins=mission.source_pins||[],artifacts=(pins.length?pins:(mission.branch?.nodes||[])).slice(0,16);
  const rows=Math.max(1,Math.ceil(artifacts.length/6)),droneY=115+rows*45,workerY=droneY+87;
  const artifactId=p=>'artifact:'+encodeURIComponent(p.path||p.id||p.name||'selected');
  const aliases=new Map();
  artifacts.forEach((p,i)=>{const id=artifactId(p);for(const alias of [p.path,p.id,p.name])if(alias)aliases.set(alias,id);
    nodes.push({id,kind:'ARTIFACT',name:p.path||p.name||p.id,x:74+(i%6)*122,y:59+Math.floor(i/6)*45,z:0,state:p.sha256?'PINNED':'SELECTED',active:false,data:p});});
  for(const item of mission.branch?.nodes||[])if(item.id&&item.path&&aliases.has(item.path))aliases.set(item.id,aliases.get(item.path));
  for(const relation of mission.branch?.relations||[]){const endpoint=value=>typeof value==='object'?value?.artifact_id||value?.node_id||value?.id:value;
    const from=aliases.get(endpoint(relation.source||relation.source_id)),to=aliases.get(endpoint(relation.target||relation.target_id));
    if(from&&to)edges.push({id:'relation:'+relation.id,from,to,active:false,kind:relation.kind||'RELATION',data:relation});}
  const fleet=mission.logical_fleet||[];
  fleet.forEach((d,i)=>{const state=outlineRoleState(mission,d);
    nodes.push({id:d.id,kind:'DRONE',name:d.name,x:65+i*(630/Math.max(1,fleet.length-1)),y:droneY,z:12,
      state,active:live&&(['AWAITING_SAAS','INFERENCE'].includes(state)||(d.id==='drone:analyst'&&mission.state==='LOCAL_OUTLINE_RUNNING')),data:d});});
  const contextRole=mission.outline_policy&&!mission.task_outline?.proposal?'drone:analyst':'drone:architect';
  const reader=nodes.find(n=>n.id===contextRole);
  if(reader)artifacts.forEach(p=>edges.push({id:'context:'+artifactId(p)+':'+reader.id,from:artifactId(p),to:reader.id,active:reader.active,kind:'CONTEXT',data:{source:p.path||p.id,recipient:reader.id}}));
  if(mission.state==='LOCAL_OUTLINE_RUNNING'||(['OUTLINE_OUTCOME_UNKNOWN','OUTLINE_REPAIR_READY','OUTLINE_BLOCKED'].includes(mission.state)&&(mission.outline_control||mission.outline_attempt))||(mission.task_outline?.proposal&&['OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN','PREPARED'].includes(mission.state))){
    const active=live&&mission.state==='LOCAL_OUTLINE_RUNNING',state=mission.state==='OUTLINE_OUTCOME_UNKNOWN'?'OUTCOME_UNKNOWN':mission.state==='OUTLINE_BLOCKED'?'REJECTED':mission.state==='OUTLINE_REPAIR_READY'?'REPAIR_READY':active?'RUNNING':'PROPOSED';
    nodes.push({id:'worker:outline',kind:'WORKER',name:'Zarys LOCAL',x:130,y:workerY,z:6,state,active,data:{task_outline:mission.task_outline,outline_control:mission.outline_control,outline_attempt:mission.outline_attempt}});
    if(nodes.some(n=>n.id==='drone:analyst'))edges.push({id:'outline-invocation',from:'drone:analyst',to:'worker:outline',active,kind:'INVOCATION',data:{stage:'LOCAL_OUTLINE'}});
  }
  Object.entries(mission.tasks||{}).forEach(([id,t],i)=>{
    const active=live&&['RUNNING','INFERENCE'].includes(t.state),n={id:'worker:'+id,kind:'WORKER',name:id+' · '+(t.state||'UNKNOWN'),x:68+i*89,y:workerY,z:6,state:t.state,active,data:t};nodes.push(n);
    if(t.spec?.drone_id)edges.push({id:'invocation:'+id,from:t.spec.drone_id,to:n.id,active,kind:'INVOCATION',data:{task:id,drone:t.spec.drone_id}});
    const reviewer=nodes.find(n=>n.id==='drone:reviewer');
    if(reviewer&&t.state==='PROPOSED')edges.push({id:'review:'+id,from:n.id,to:reviewer.id,active:reviewer.active,kind:'REVIEW',data:{task:id,reviewer:reviewer.id}});
    for(const path of t.spec?.order?.source_refs||[]){const target=aliases.get(path);if(target)edges.push({id:'source:'+id+':'+path,from:n.id,to:target,active,kind:'SOURCE',data:{task:id,path}});}
    for(const previous of t.spec?.depends_on||[])edges.push({id:'dependency:'+previous+':'+id,from:'worker:'+previous,to:n.id,active:false,kind:'DEPENDENCY',data:{before:previous,after:id}});
  });
  return {nodes,edges:edges.filter(e=>nodes.some(n=>n.id===e.from)&&nodes.some(n=>n.id===e.to)),height:workerY+57};
}
function outlineRoleState(mission,drone) {
  if(drone.id!=='drone:analyst')return drone.state;
  return {OUTLINE_OUTCOME_UNKNOWN:'OUTCOME_UNKNOWN',OUTLINE_BLOCKED:'REJECTED',OUTLINE_REPAIR_READY:'REPAIR_READY'}[mission.state]||(mission.task_outline?.proposal&&mission.state!=='LOCAL_OUTLINE_RUNNING'?'PROPOSED':drone.state);
}
export function outlineControlView(mission={}) {
  mission ||= {};
  const value=mission.outline_control||{},readback=value.readback||{};
  const failure=mission.outline_attempt?.outcome?.failure||mission.outline_failure||{};
  const diagnostic=value.diagnostic&&typeof value.diagnostic==='object'?value.diagnostic:{
    reason:failure.reason,validation_reason:failure.validation_reason,validation_issues:failure.validation_issues,attempt_id:mission.outline_attempt?.id,
    attempt_ordinal:mission.outline_attempt?.ordinal,response_sha256:failure.response_sha256};
  return {...value,diagnostic,attempt_diagnostics:Array.isArray(value.attempt_diagnostics)?value.attempt_diagnostics:[],readbackAllowed:readback.allowed===true&&typeof readback.invocation_id==='string'&&Boolean(readback.invocation_id)&&typeof readback.invocation_context_digest==='string'&&Boolean(readback.invocation_context_digest),
    repairAllowed:mission.state==='OUTLINE_REPAIR_READY'&&value.repair?.allowed===true,
    successorAllowed:['OUTLINE_BLOCKED','NEEDS_DECISION','NEEDS_CAPABILITY'].includes(mission.state)&&value.successor?.allowed===true};
}
export function verificationControlView(mission={}) {
  const value=mission?.verification_control;
  if(value?.policy!=='SAVED_CANDIDATE_VERIFICATION_V1')return null;
  const prepare=value.prepare||{},child=typeof value.parent_id==='string'&&Boolean(value.parent_id);
  const exactPrepare=typeof prepare.parent_id==='string'&&prepare.parent_id===mission.id&&prepare.expected_candidate_digest===value.candidate_digest&&Number.isInteger(prepare.expected_parent_revision)&&
    ['expected_parent_digest','expected_candidate_digest'].every(key=>typeof prepare[key]==='string'&&Boolean(prepare[key]));
  const renewal=value.renewal||{},renew=renewal.prepare||{},exactRenewal=child&&renew.parent_id===value.parent_id&&
    renew.expected_candidate_digest===value.candidate_digest&&renewal.candidate_digest===value.candidate_digest&&
    Number.isInteger(renew.expected_parent_revision)&&renew.expected_parent_revision>0&&
    ['expected_parent_digest','expected_candidate_digest'].every(key=>typeof renew[key]==='string'&&Boolean(renew[key]))&&
    renewal.maximum_local_invocations===0&&renewal.automatic_start===false&&renewal.reason==='EXPIRED_BEFORE_ANY_REVIEW_REQUEST';
  const evidence=value.checks||{},status=check=>typeof check==='string'?check:typeof check?.status==='string'?check.status:'NOT_RUN';
  return {...value,child,canPrepare:value.can_prepare===true&&exactPrepare,canStart:child&&value.can_start===true,
    canRenew:renewal.can_prepare===true&&exactRenewal,
    canReconcile:child&&value.can_reconcile===true,
    missing:list(value.missing),unverified:list(value.unverified),check_evidence:evidence,
    checks:{...evidence,syntax:status(evidence.syntax),behavioral_tests:status(evidence.behavioral_tests)},
    scopeLocked:child||(value.no_source_reselection===true&&(mission.state==='NEEDS_VERIFICATION'||value.continuation_kind==='SAVED_CANDIDATE_UNSENT_REVIEW_V1'))};
}
export function workerControlView(mission={}) {
  const value=mission?.worker_control;
  if(value?.policy!=='SAVED_WORKER_CONTINUATION_V1')return null;
  const prepare=value.prepare||{},readback=value.readback||{},child=typeof value.parent_id==='string'&&Boolean(value.parent_id);
  const exactPrepare=prepare.parent_id===mission.id&&Number.isInteger(prepare.expected_parent_revision)&&
    ['expected_parent_digest','expected_tasks_digest'].every(key=>typeof prepare[key]==='string'&&Boolean(prepare[key]));
  const exactRead=readback.id===mission.id&&Number.isInteger(readback.expected_revision)&&typeof readback.expected_tasks_digest==='string'&&Boolean(readback.expected_tasks_digest);
  const state=mission.state||mission.status,phase=mission.worker_stage||'',tasks=list(value.tasks);
  const observed=tasks.some(task=>task.invocation_id||task.attempt_count>0||task.frames_complete>0||
    task.outcome&&!['NOT_OBSERVED','NOT_ESTABLISHED'].includes(task.outcome));
  const previousTasks=list(mission.candidate_history).flatMap(round=>Object.values(round.tasks||{}));
  const historicalAttempts=Object.hasOwn(value,'prior_attempt_count')?value.prior_attempt_count:
    previousTasks.every(task=>Array.isArray(task.worker_output?.attempts))?previousTasks.reduce((count,task)=>count+task.worker_output.attempts.length,0):null;
  const currentAttempts=Object.hasOwn(value,'current_attempt_count')?value.current_attempt_count:tasks.every(task=>Number.isInteger(task.attempt_count)&&task.attempt_count>=0)?tasks.reduce((total,task)=>total+task.attempt_count,0):null;
  // Child identity and pinned scope survive later phases. They do not mean
  // that a worker is running, that its output is unknown, or that it may retry.
  const lifecycleTerminal=['CANCELLED','COMPLETED','CHANGES_APPLIED','EXPIRED','TIMED_OUT'].includes(state);
  const inferredStage=lifecycleTerminal?'TERMINAL':
    ['NEEDS_SOURCE','NEEDS_DECISION','DEFERRED','OUTLINE_READY','LOCAL_OUTLINE_RUNNING','OUTLINE_REPAIR_READY','OUTLINE_OUTCOME_UNKNOWN','OUTLINE_BLOCKED'].includes(state)||state==='PREPARED'&&!child?'NONE':
    state==='NEEDS_VERIFICATION'?'VERIFY':/APPLY|RECONCILE|WRITE/.test(phase)?'WRITE':
    /REVIEW/.test(phase)||state==='REVIEW_PENDING'?'REVIEW':/VERIFY|CHECK/.test(phase)?'VERIFY':
    child||['WORKER_QUEUED','WORKER_RUNNING'].includes(state)||observed?'WORKER':'NONE';
  const stage=lifecycleTerminal||state==='NEEDS_VERIFICATION'?inferredStage:
    ['WORKER','VERIFY','REVIEW','WRITE','TERMINAL','NONE'].includes(value.stage)?value.stage:inferredStage;
  const applicable=value.applicable!==false&&stage==='WORKER';
  const canPrepare=applicable&&value.can_prepare===true&&exactPrepare;
  const canReadback=applicable&&value.can_readback===true&&exactRead;
  const scopeLocked=child||(value.no_source_reselection===true&&applicable&&(observed||canPrepare||canReadback));
  return {...value,child,stage,applicable,observed,canPrepare,canStart:child&&value.can_start===true&&stage!=='TERMINAL',
    canReadback,canReconcile:child&&value.can_reconcile===true,
    tasks,scopeLocked,candidateRound:value.candidate_round||mission.candidate_round||1,currentAttempts,historicalAttempts,
    nextStep:(value.hint_applicable===true||value.hint_applicable===undefined&&applicable)&&stage!=='TERMINAL'?value.next_step||'':'',showPanel:child||observed||historicalAttempts>0||applicable};
}
export function missionStageModel(mission={}) {
  const state=mission.state||mission.status||'DRAFT',tasks=Object.values(mission.tasks||{}),outline=Boolean(mission.outline_policy);
  const worker=workerControlView(mission);
  if(worker?.child){
    const checks=mission.review_package?.checks||{},status=value=>typeof value==='object'?value?.status:value;
    const done={worker:Boolean(mission.local_worker)||(tasks.length>0&&tasks.every(t=>['PROPOSED','APPROVED','COMPLETED'].includes(t.state))),
      verify:status(checks.syntax)==='PASS'&&['PASS','NOT_REQUIRED'].includes(status(checks.behavioral_tests)),
      review:mission.saas_review?.verdict==='APPROVE',write:state==='CHANGES_APPLIED'};
    const active={VERIFY:'verify',REVIEW:'review',WRITE:'write'}[worker.stage]||'worker';
    return [['worker','LOCAL','Kontynuacja workerów'],['verify','Aplikacja','Sprawdzenie kandydata'],['review','SaaS','Ocena wyniku'],['write','Źródła','Zapis i odczyt']].map(([id,provider,label])=>({id,provider,label,
      state:done[id]?'DONE':id!==active?'WAITING':uncertain(mission)?'UNKNOWN':terminal(mission)?'STOPPED':worker.canStart?'READY':worker.status==='RUNNING'?'RUNNING':'WAITING'}));
  }
  const verification=verificationControlView(mission);
  if(verification?.child){
    const checked=verification.checks.syntax==='PASS'&&['PASS','NOT_REQUIRED'].includes(verification.checks.behavioral_tests);
    const done={verify:checked,review:verification.review_verdict==='APPROVE',write:state==='CHANGES_APPLIED'};
    const phase=mission.worker_stage||'',active=/APPLY|RECONCILE|WRITE/.test(phase)?'write':/REVIEW/.test(phase)?'review':checked?'review':'verify';
    return [['verify','Aplikacja','Sprawdzenie kandydata'],['review','SaaS','Ocena dowodów'],['write','Źródła','Zapis i odczyt']].map(([id,provider,label])=>({id,provider,label,
      state:done[id]?'DONE':id!==active?'WAITING':uncertain(mission)?'UNKNOWN':terminal(mission)?'STOPPED':verification.canStart?'READY':verification.status==='RUNNING'?'RUNNING':'WAITING'}));
  }
  const done={outline:Boolean(mission.task_outline?.proposal),plan:Boolean(mission.result||mission.plan||mission.development_plan),
    worker:Boolean(mission.local_worker)||(tasks.length>0&&tasks.every(t=>['PROPOSED','APPROVED','COMPLETED'].includes(t.state))),
    review:mission.saas_review?.verdict==='APPROVE',write:state==='CHANGES_APPLIED'};
  let active=outline&&!done.outline?'outline':'plan';
  if(['OUTLINE_READY'].includes(state))active='plan';
  if(['WORKER_QUEUED','WORKER_RUNNING'].includes(state))active='worker';
  if(state==='REVIEW_PENDING')active='review';
  if(['APPLY_QUEUED','APPLY_RUNNING','CHANGES_APPLIED','OUTCOME_UNKNOWN'].includes(state)&&done.plan)active='write';
  const definitions=[...(outline||state==='DRAFT'?[['outline','LOCAL','Zarys zadania']]:[]),['plan','SaaS','Plan implementacji'],['worker','LOCAL','Praca workerów'],['review','SaaS','Ocena wyniku'],['write','Źródła','Zapis i odczyt']];
  return definitions.map(([id,provider,label])=>({id,provider,label,state:done[id]?'DONE':id===active?(uncertain(mission)?'UNKNOWN':terminal(mission)?'STOPPED':['DRAFT','PREPARED','OUTLINE_READY','OUTLINE_REPAIR_READY'].includes(state)?'READY':'RUNNING'):'WAITING'}));
}
export function canonicalBranchReference(context) {
  const ref = copy(context?.subject?.ref), metadata = context?.record?.metadata;
  if (ref?.kind === 'ARTIFACT' && metadata?.navigation_role === 'context_boundary' && metadata.navigation_target_id) ref.id = metadata.navigation_target_id;
  return ref;
}

export function createBranchClient(api) {
  return Object.freeze({
    workspaceContract(){return api('/api/ui/contracts');},
    analysisProfiles(){return api('/api/development/analysis/profiles');},
    resolveProduct(goal,requested='AUTO',goal_input){return api('/api/development/analysis/intent',{goal,requested,...(goal_input?{goal_input}:{})});},
    captureAnalysis(args){return api('/api/development/analysis/capture',copy(args));},
    analysisEvidence(id){return api('/api/development/analysis/evidence?id='+encodeURIComponent(id));},
    analysisReport(id){return api('/api/development/analysis/report?id='+encodeURIComponent(id));},
    analysisHistory(identity){return api('/api/development/analysis/history?identity_ref='+encodeURIComponent(identity));},
    resolveSelection(ref,context={},origin='CONFIGURATION'){return api('/api/development/selection/resolve',{ref:copy(ref),context:copy(context),origin}).then(value=>value.selection);},
    history(ref,offset=0,q=''){return api('/api/development/history?offset='+offset+'&q='+encodeURIComponent(q)+(ref?'&ref='+encodeURIComponent(JSON.stringify(ref)):''));},
    historyTimeline(id,before){return api('/api/development/history/timeline?id='+encodeURIComponent(id)+(before?'&before_revision='+before:''));},
    historySnapshot(id,revision){return api('/api/development/history/snapshot?id='+encodeURIComponent(id)+'&revision='+revision);},
    historyDetail(id){return api('/api/development/history/detail?id='+encodeURIComponent(id));},
    historyArchitecture(id){return api('/api/development/history/architecture?artifact_id='+encodeURIComponent(id));},
    remoteHistoryPR(id,expected_revision){return api('/api/development/history/remote-pr',{id,expected_revision});},
    rollbackHistory(id,expected_revision){return api('/api/development/history/rollback',{id,expected_revision});},
    prepareProblem(args) {return api('/api/development/problem/prepare',copy(args)).then(unwrap);},
    problemLogics() {return api('/api/development/problem/logics');},
    problemControl(id) {return api('/api/development/problem/control?id='+encodeURIComponent(id));},
    resumeProblem(run,control) {return api('/api/development/problem/resume',{id:run.id,expected_revision:control.revision,control_token:control.control_token}).then(unwrap);},
    prepareProblemContinuation(run,control,correction,budget) {return api('/api/development/problem/continuation/prepare',{id:run.id,expected_revision:control.revision,control_token:control.control_token,correction,...(budget?{budget:copy(budget)}:{})}).then(unwrap);},
    startProblem(run) {return api('/api/development/problem/start',{id:run.id,expected_digest:run.digest}).then(unwrap);},
    problemLog(id){return api('/api/development/problem/log?id='+encodeURIComponent(id));},
    getProblem(id) {return api('/api/development/problem/run?id='+encodeURIComponent(id)).then(unwrap);},
    listProblems(reference) {return api('/api/development/problem/runs'+(reference?'?ref='+encodeURIComponent(JSON.stringify(reference)):''));},
    readProblem(id) {return api('/api/development/problem/readback',{id}).then(unwrap);},
    resumeProblemPublication(run) {return api('/api/development/problem/resume-publication',{id:run.id,expected_digest:run.digest}).then(unwrap);},
    resumeProblemTransport(run) {const wait=run.execution_status?.wait;return api('/api/development/problem/resume-transport',{id:run.id,call_id:run.active_call,wait_token:wait?.token}).then(unwrap);},
    cancelProblem(run) {return api('/api/development/problem/cancel',{id:run.id,expected_revision:run.revision,close_waiting:true}).then(unwrap);},
    prepare({id, description, context, execution_mode, budget, source_selection, predecessor_id, planning_strategy}) {
      if (!context?.subject?.ref) throw Error('Brak jednoznacznej tożsamości gałęzi. Odczytaj zaznaczenie ponownie.');
      return api('/api/development/prepare', {id, description, ref: copy(context.subject.ref), context: copy(context.subject.context || {}), ...(execution_mode ? {execution_mode} : {}), ...(budget ? {budget:copy(budget)} : {}), ...(source_selection ? {source_selection:copy(source_selection)} : {}), ...(predecessor_id ? {predecessor_id} : {}), ...(planning_strategy ? {planning_strategy} : {})}).then(unwrap);
    },
    start(run) {return api('/api/development/start', {id: run.id, expected_digest: run.digest}).then(unwrap);},
    get(id) {return api('/api/development/run?id=' + encodeURIComponent(id)).then(unwrap);},
    observe(id) {return api('/api/development/observe', {id}).then(unwrap);},
    prepareVerification(args) {return api('/api/development/verification/prepare',copy(args)).then(unwrap);},
    prepareCapability(args) {return api('/api/development/capability/prepare',copy(args)).then(unwrap);},
    prepareWorkerContinuation(args) {return api('/api/development/worker/continuation/prepare',copy(args)).then(unwrap);},
    readWorkerOutput(args) {return api('/api/development/worker/readback',copy(args));},
    readOutline(run) {const readback=run.outline_control?.readback||{};return api('/api/development/outline-readback', {id:run.id,expected_revision:run.revision,invocation_id:readback.invocation_id,invocation_context_digest:readback.invocation_context_digest}).then(unwrap);},
    connectionStatus() {return api('/api/canonical/status');},
    recovery() {return api('/api/development/recovery');},
    readWaiting(item) {return api('/api/development/read-waiting', {id:item.run_id,expected_revision:item.revision,expected_canonical_request_id:item.canonical_request_id});},
    closeWaiting(item) {return api('/api/development/close-waiting', {id:item.run_id,expected_revision:item.revision,expected_canonical_request_id:item.canonical_request_id});},
    list(context) {const ref=canonicalBranchReference(context);if(!ref)return Promise.resolve({items:[],has_more:false});return api('/api/development/runs?ref=' + encodeURIComponent(JSON.stringify(ref)) + '&limit=50').then(response => ({items: list(response.items).filter(run => sameReference(run.subject_ref, response.reference ?? ref)), has_more: Boolean(response.has_more)}));},
    cancel(run) {return api('/api/development/cancel', {id: run.id, expected_revision: run.revision}).then(unwrap);},
    discoverSources(args) {return api('/api/development/sources/discover', args.id ? {id:args.id} : {description:args.description,ref:copy(args.context.subject.ref),context:copy(args.context.subject.context||{})});},
    prepareChanges(run) {return api('/api/development/changes/prepare', {id: run.id, expected_plan_digest: run.result_digest});},
    reconcileWorker(run) {return api('/api/development/worker/reconcile', {id:run.id, expected_revision:run.revision});},
    getBundle(id) {return api('/api/functional-spaces/changes.get', {id});},
    bundleAction(operation, bundle) {return api('/api/functional-spaces/changes.' + operation, {id: bundle.id, expected_revision: bundle.revision});},
  });
}

export function branchContextKey(context) {
  if (!context) return '';
  return JSON.stringify([context.project_id, context.project_revision,
    context.artifact_id || context.object_id, context.revision, context.digest,
    context.snapshot_id, context.snapshot_digest, context.subject?.ref, context.subject?.context?.ui_element]);
}

export function visibleBranch(context) {
  if (!context || context.selection_type === 'relation') return {nodes: [], relations: [], truncated: false};
  const project = context.project || {}, index = new Map(list(project.artifacts).map(item => [item.id, item]));
  if (!index.has(context.object_id) && context.record) index.set(context.object_id, context.record);
  const children = new Map();
  for (const item of index.values()) {const rows = children.get(item.parent_id) || []; rows.push(item.id); children.set(item.parent_id, rows);}
  const seen = new Set(), pending = [context.object_id], nodes = [];
  while (pending.length && nodes.length < 120) {
    const id = pending.shift(); if (seen.has(id)) continue; seen.add(id);
    const item = index.get(id); if (!item) continue; nodes.push(copy(item));
    pending.push(...(children.get(id) || []));
  }
  const endpoint = value => value && typeof value === 'object' ? value.artifact_id || value.node_id || value.id : value;
  const relations = list(project.relations).filter(edge => seen.has(endpoint(edge.source || edge.source_id)) && seen.has(endpoint(edge.target || edge.target_id)));
  return {nodes, relations: copy(relations), truncated: pending.length > 0};
}

export function safeSaaSURL(value) {
  try {if (typeof value !== 'string' || !value.startsWith('https://chatgpt.com/')) return null; const url = new URL(value); return url.protocol === 'https:' && url.host === 'chatgpt.com' && !url.username && !url.password && !url.search && !url.hash && /^\/(?:g\/g-p-[A-Za-z0-9-]+\/)?c\/[A-Za-z0-9-]{1,160}\/?$/.test(url.pathname) ? url.href : null;}
  catch (_) {return null;}
}

export function canonicalConnectionState(response) {
  const value = response?.result || response || {}, state = value.status || value.state || 'UNKNOWN';
  const session = value.session?.session_observed || value.session?.status;
  const reason = value.error || value.reason || value.diagnostic || value.diagnostics?.error || value.diagnostics;
  const detail = typeof reason === 'string' ? reason : reason ? pretty(reason) : '';
  if (state === 'SESSION_ALREADY_OBSERVED') return {state,error:false,message:'Sesja SaaS jest już widoczna dla brokera. Logowanie i otwarcie okna nie są potrzebne.'};
  if (state === 'READY') return {state, error: false, message: 'Broker Node.js odpowiada.' + (session ? ' Stan sesji SaaS: ' + session + '.' : '') + ' Gotowość transportu nie potwierdza jeszcze odpowiedzi modelu.'};
  if (['STARTING', 'PREPARING', 'OPEN_REQUESTED'].includes(state)) return {state, error: false, message: 'Uruchamianie połączenia przez broker Node.js. Wybierz „Stan połączenia”, aby odczytać postęp.'};
  return {state, error: true, message: 'Połączenie z brokerem Node.js wymaga sprawdzenia: ' + (detail || state) + '. Odczytaj szczegóły przez „Stan połączenia”.'};
}

export function canonicalTransportIdentity(mission) {
  const transport = mission?.transport || {}, canonical = transport.canonical || {};
  const fields = ['conversation_id', 'request_id', 'request_message_id', 'binding_epoch', 'lane_id', 'correlation_id', 'causation_id', 'context_digest', 'shared_context_digest', 'projection_digest'];
  return {
    application: {mission_id: mission?.program?.mission_id || mission?.id, session_id: transport.session_id,
      conversation_id: transport.conversation_id, binding_epoch: transport.binding_epoch},
    canonical: Object.fromEntries(fields.map(key => [key, transport['canonical_' + key] ?? canonical[key]]).filter(([,value]) => value !== undefined && value !== null)),
    transport: transport.response_transport || transport.protocol || transport.proof?.response_transport || 'UNKNOWN',
    native_url: safeSaaSURL(transport.native_url), proof: transport.proof || null,
  };
}

const captions = {
  LOCAL_OUTLINE_RUNNING:'Model lokalny rozpisuje zadanie', OUTLINE_READY:'Zarys lokalny gotowy', OUTLINE_REPAIR_READY:'Korekta zarysu gotowa do wznowienia', OUTLINE_BLOCKED:'Rozpisanie lokalne wymaga sprawdzenia', OUTLINE_OUTCOME_UNKNOWN:'Wynik rozpisania lokalnego wymaga odczytu',
  NEEDS_SOURCE:'Plan potrzebuje źródeł funkcjonalności', NEEDS_CAPABILITY:'Brak wykonawcy wymaganej operacji', NEEDS_VERIFICATION:'Potrzebny dowód sprawdzenia', NEEDS_DECISION:'Potrzebne rozstrzygnięcie celu', DEFERRED:'Zatrzymano powtarzanie bez postępu', PREPARED: 'Misja przygotowana', ADMITTED: 'Misja dopuszczona', QUEUED: 'W kolejce do SaaS', RUNNING: 'Misja pracuje w tle',
  SUBMITTED: 'Żądanie zapisane w brokerze', CLAIMED: 'Przygotowanie żądania SaaS', SUBMIT_INTENT: 'Wysyłanie zapytania',
  WAITING: 'Oczekiwanie na odpowiedź SaaS', WAITING_FOR_RESPONSE: 'Oczekiwanie na odpowiedź SaaS',
  WORKER_QUEUED: 'Zadanie przekazane do workera lokalnego', WORKER_RUNNING: 'Worker lokalny przygotowuje zmianę',
  REVIEW_PENDING: 'SaaS ocenia zmianę workera', APPLY_QUEUED: 'Ocena SaaS przyjęta · oczekiwanie na zapis', APPLY_RUNNING: 'Zapis i odczyt źródeł',
  CHANGES_APPLIED: 'Zmiana zapisana i odczytana', WORKER_FAILED: 'Worker lokalny wymaga sprawdzenia',
  COMPLETED: 'Plan rozwoju jest gotowy', PLAN_READY: 'Plan rozwoju jest gotowy', CHANGES_PREPARED: 'Plan zmian plików jest gotowy', BLOCKED: 'Misja wymaga uzupełnienia', TIMED_OUT: 'Przekroczono czas oczekiwania', OUTCOME_UNKNOWN: 'Wynik wysyłki jest niepewny',
  FAILED: 'Misja wymaga sprawdzenia', REJECTED: 'Odpowiedź wymaga poprawy', OUTPUT_INVALID: 'Odpowiedź wymaga poprawy',
  SEND_UNKNOWN: 'Wynik wysyłki jest niepewny', RECOVERY_REQUIRED: 'Wymagany odczyt istniejącego wątku',
  WAITING_LOGIN: 'Wymagane logowanie do SaaS', DRAFT_PRESENT: 'W SaaS jest niewysłany szkic', CANCELLED: 'Misja zatrzymana', EXPIRED: 'Przekroczono czas oczekiwania',
};
const completed = mission => ['COMPLETED', 'PLAN_READY', 'CHANGES_PREPARED', 'CHANGES_APPLIED'].includes(mission?.state || mission?.status);
const terminal = mission => ['COMPLETED', 'PLAN_READY', 'CHANGES_PREPARED', 'CHANGES_APPLIED', 'WORKER_FAILED', 'OUTLINE_BLOCKED', 'FAILED', 'REJECTED', 'NEEDS_SOURCE', 'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION', 'NEEDS_DECISION', 'DEFERRED', 'OUTPUT_INVALID', 'CANCELLED', 'EXPIRED', 'BLOCKED', 'TIMED_OUT'].includes(mission?.state || mission?.status);
const uncertain = mission => ['SEND_UNKNOWN', 'RECOVERY_REQUIRED', 'OUTCOME_UNKNOWN', 'OUTLINE_OUTCOME_UNKNOWN'].includes(mission?.state || mission?.status);

const needCaptions = {INPUT_FILE:'Plik wejściowy', READ_RANGE:'Zakres odczytu', CAPABILITY:'Możliwość wykonania', VERIFICATION:'Dowód sprawdzenia', OUTPUT_ARTIFACT:'Planowany rezultat', INTENT_AMBIGUITY:'Decyzja o celu', UNCLASSIFIED:'Brak do sklasyfikowania'};
const outlineNeedCaptions = {INPUT_FILE:'Źródło',READ_RANGE:'Zakres źródła',CAPABILITY:'Zdolność',VERIFICATION:'Sprawdzenie',OUTPUT_ARTIFACT:'Rezultat',INTENT_AMBIGUITY:'Pytanie o cel',UNCLASSIFIED:'Wskazanie do wyjaśnienia'};
export function outlineHypothesesView(mission={}) {
  const outline=mission.task_outline||{},raw=outline.proposal?.needs;
  const needs=Array.isArray(raw)?raw:list(outline.normalized_needs),findings=list(outline.semantic_findings);
  return needs.map((need,index)=>{
    const issues=findings.filter(row=>row?.index===index||row?.path==='needs/'+index);
    const mismatch=need.kind==='CAPABILITY'&&issues.some(row=>row.code==='COORDINATION_OUTPUT_DESTINATION_KIND');
    return {index,need,authority:'NONE',status:issues.length?'ADVISORY_INVALID':'ADVISORY',findings:issues,
      caption:'Hipoteza LOCAL · '+(outlineNeedCaptions[need.kind]||need.kind||'Wskazanie'),
      target:need.path||need.capability||need.destination||need.reason||'',
      explanation:mismatch?'Pole destination nie pasuje do CAPABILITY. To błędnie opisane wskazanie LOCAL; nie potwierdza zdolności ani rezultatu.':issues.length?'Wskazanie LOCAL wymaga oceny; nie jest wymaganiem przyjętego planu.':''};
  });
}
export function saasPlanProposalView(mission={}) {
  const accepted=Boolean(mission.result||mission.plan||mission.development_plan);
  if(!mission.plan_proposal||accepted)return null;
  const rejected=['REJECTED','OUTPUT_INVALID'].includes(mission.state||mission.status);
  return {status:rejected?'REJECTED':'UNACCEPTED',proposal:mission.plan_proposal,
    effectiveProposal:mission.plan_effective_proposal,format:mission.plan_format,
    diagnostic:mission.plan_validation_failure||mission.plan_decode_failure,
    title:rejected?'Plan SaaS nie został przyjęty':'Propozycja planu SaaS · oczekuje na przyjęcie',
    reason:mission.reason||mission.error||'',authority:'NONE'};
}
const coordinationStates = new Set(['NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION','NEEDS_DECISION','DEFERRED','OUTLINE_BLOCKED']);
export function successorSourceSelection(mission, discovery, selected) {
  const candidates=new Map(list(discovery?.candidates).map(row=>[row.path,row]));
  const paths=selected===undefined ? list(discovery?.recommended) : list(selected).map(row=>typeof row==='string'?row:row.path);
  const pins=new Map(list(mission?.source_pins).map(row=>[row.path,{path:row.path,sha256:candidates.get(row.path)?.sha256||row.sha256}]));
  for(const path of paths){const row=candidates.get(path)||list(selected).find(item=>item.path===path);if(row?.path&&row.sha256)pins.set(path,{path,sha256:row.sha256});}
  return [...pins.values()];
}
export function coordinationView(mission) {
  const coordination=mission?.coordination||{},needs=list(coordination.needs).length?list(coordination.needs):list(mission?.needs||mission?.result?.needs);
  const defer=coordination.defer||mission?.defer||{};
  const state=mission?.state||mission?.status;
  const fallback={OUTLINE_BLOCKED:'Sprawdź wynik modelu lokalnego i wskazane braki przed przygotowaniem nowej misji.',NEEDS_SOURCE:'Odczytaj wskazane pliki lub zakresy i przygotuj następną misję.',NEEDS_CAPABILITY:'Zapewnij wskazanego wykonawcę albo zmień zakres operacji.',NEEDS_VERIFICATION:'Dostarcz wymagany wynik sprawdzenia przez właściwego wykonawcę.',NEEDS_DECISION:'Doprecyzuj cel na podstawie wskazanych pytań.',DEFERRED:'Zmień wskazane wejście lub rozstrzygnij brak przed następną próbą.'};
  const worker=workerControlView(mission),verification=verificationControlView(mission);
  const verificationApplies=verification&&(verification.child||verification.canPrepare||state==='NEEDS_VERIFICATION');
  const lifecycle={CANCELLED:'Misja została zatrzymana. Jej wyniki pozostają w historii.',CHANGES_APPLIED:'Zmiana została zapisana i potwierdzona odczytem. Sprawdź dowody ukończenia.',COMPLETED:'Misja zakończona. Sprawdź zachowane wyniki.',EXPIRED:'Upłynął budżet misji. Odczytaj zachowane wyniki.',TIMED_OUT:'Upłynął budżet działania. Odczytaj zachowane wyniki.'};
  const stageHint=worker?.child?{VERIFY:'Aplikacja sprawdza zachowanego kandydata i wymagane dowody.',REVIEW:'Trwa ocena SaaS. Odczytuj postęp recenzji.',WRITE:'Właściciel źródeł wykonuje zapis i odczyt. Odczytuj jego potwierdzenia.'}[worker.stage]:'';
  const nextStep=lifecycle[state]|| (verificationApplies?verification.next_step:'')||worker?.nextStep||stageHint||defer.next_step||coordination.next_step||fallback[state]||'';
  return {coordination,needs,defer,nextStep,stopped:coordinationStates.has(state)};
}

export function mountBranchDevelopment({host, context, client, onStatus, onReveal, onConfigure, onLogin, additionalTools, modeTabsHost} = {}) {
  if (!host || !client) throw Error('Brak przestrzeni lub klienta misji rozwoju.');
  const key = branchContextKey(context), frozen = copy(context);
  let state = stores.get(key);
  if (!state) {state = {goal: '', mode: 'IMPLEMENT', intentId: null, pendingPreparations: [], preview: null, mission: null, history: [], bundle: null, compatibility: null, selectedNode: null, lastError: ''}; stores.set(key, state);}
  state.pendingWorkerPreparations ||= [];state.pendingVerificationPreparations ||= [];state.pendingPreparations ||= [];state.sourceSelection ||= null;state.sourceDiscovery ||= null;state.predecessorId ||= null;state.planningStrategy ||= state.mission?.planning_strategy||state.mission?.coordination?.planning_strategy||'DEFAULT';state.recoveryError ||= '';state.recoveryLoaded ||= false;
  state.mode ||= state.mission?.execution_mode || 'IMPLEMENT';
  state.budget ||= {max_seconds:3600,max_tasks:4,max_parallel:2,planning_seconds:600,worker_seconds:300,review_seconds:600};
  let destroyed = false, busy = false, poll = null, reading = false, epoch = 0;
  const redrawGeometry=()=>{if(!destroyed)renderWorkArea();};geometryListeners.add(redrawGeometry);loadMissionGeometry();
  const doc = host.ownerDocument || document;
  const el = (tag, attrs = {}, ...children) => {
    const node = doc.createElement(tag);
    node._bdAttrs=attrs;node._bdEvents={};
    for (const [name, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (name.startsWith('on')) {const type=name.slice(2);node._bdEvents[type]=value;node.addEventListener(type,event=>node._bdEvents?.[type]?.(event));}
      else if (name === 'class') node.className = value;
      else if (name.startsWith('aria-') || name.startsWith('data-') || name === 'role') node.setAttribute(name, String(value));
      else if (name in node) node[name] = value;
      else node.setAttribute(name, String(value));
    }
    for (const child of children.flat(Infinity)) if (child !== null && child !== undefined && child !== false) node.append(typeof child === 'object' ? child : doc.createTextNode(String(child)));
    return node;
  };
  const note = value => el('p', {class: 'bd-note'}, value);
  const button = (label, fn, attrs = {}) => el('button', {type: 'button', onclick: () => action(fn), ...attrs}, label);
  const detail = (label, value) => el('details', {class: 'bd-details','data-view-key':'details:'+label}, el('summary', {}, label), el('pre', {}, typeof value === 'string' ? value : pretty(value)));
  const current = stamp => !destroyed && host.isConnected && stamp === epoch;
  const say = (value, error = false) => {state.lastError = error ? value : ''; status.textContent = value; status.classList.toggle('bd-error', error); onStatus?.(value, error);};
  const root = el('section', {id: 'bd-workspace', class: 'bd-workspace', 'aria-labelledby': 'bd-title'});
  const heading = el('div', {class: 'bd-heading'}, el('div', {}, el('span', {class: 'bd-eyebrow'}, 'FUNKCJA ŚRODOWISKA'),
    el('h2', {id: 'bd-title'}, 'Misja rozwoju'), note('LOCAL rozpisuje zadanie · SaaS planuje i ocenia · aplikacja zapisuje i odczytuje wynik.')));
  const identity = el('div', {id: 'bd-context', class: 'bd-context'}, el('strong', {}, frozen?.label || 'Wybierz artefakt na scenie'),
    note(frozen ? `${frozen.artifact_id || frozen.object_id} · r${frozen.revision || '?'}${frozen.snapshot_id ? ' · przypięta migawka' : frozen.dirty ? ' · szkic projektu' : ''}` : 'Funkcja potrzebuje jednoznacznego korzenia gałęzi.'));
  const goal = el('textarea', {id: 'bd-goal', rows: 2, value: state.goal, maxLength: 6000,
    placeholder: 'Co ma umieć ta gałąź po zmianie?', 'aria-label': 'Krótki opis rozwoju gałęzi',
    oninput: event => {state.goal = event.target.value; state.preview = null; state.intentId = null; state.predecessorId=null;state.planningStrategy='DEFAULT'; if(terminal(state.mission)){state.mission=null;state.bundle=null;renderMission();} preview.replaceChildren(); syncControls();}});
  const mode = el('select', {id: 'bd-mode', 'aria-label': 'Tryb misji', value: state.mode,
    onchange: event => {state.mode = event.target.value; state.preview = null; state.intentId = null; preview.replaceChildren(); syncControls();}},
    el('option', {value: 'IMPLEMENT', selected: state.mode === 'IMPLEMENT'}, 'Realizacja: LOCAL → SaaS → workery → ocena → zapis'),
    el('option', {value: 'PLAN', selected: state.mode === 'PLAN'}, 'Tylko plan rozwoju'));
  const modeNote = note('SaaS planuje zadania floty i ocenia ich wspólny wynik. Aplikacja kontroluje przypięte pliki Python, JSON lub JavaScript, składnię, SHA i odczyt po zapisie. Kontekst i jawnie oznaczone fragmenty większych plików są przekazywane w numerowanych pakietach w ramach budżetu misji. Testy zachowania mają osobny stan; składnia ich nie zastępuje.');
  const budgetFields = [];
  const budgetSelect = (key, label, choices) => {
    const select = el('select', {id:'bd-budget-'+key, 'aria-label':label, onchange:event=>{
      state.budget[key]=Number(event.target.value);state.preview=null;state.intentId=null;renderPreview();
    }}, ...choices.map(([value,text])=>el('option',{value,selected:state.budget[key]===value},text)));
    budgetFields.push(select);return el('label',{},el('span',{},label),select);
  };
  const budgets = el('details',{id:'bd-budgets',class:'bd-details bd-budget-controls'},el('summary',{},'Budżet i wielkość floty'),
    el('div',{class:'bd-budget-grid'},
      budgetSelect('max_seconds','Cała misja',[[1800,'30 min'],[3600,'60 min'],[7200,'120 min']]),
      budgetSelect('max_tasks','Zadania / konstruktorzy',Array.from({length:8},(_,i)=>[i+1,String(i+1)])),
      budgetSelect('max_parallel','Równoległe wywołania',[[1,'1'],[2,'2'],[3,'3'],[4,'4']]),
      budgetSelect('planning_seconds','Jedna tura planowania',[[120,'2 min'],[300,'5 min'],[600,'10 min']]),
      budgetSelect('worker_seconds','Zadanie LOCAL',[[120,'2 min'],[300,'5 min'],[600,'10 min']]),
      budgetSelect('review_seconds','Jedna tura oceny SaaS',[[120,'2 min'],[300,'5 min'],[600,'10 min']])));
  const previewButton = button('Podgląd promptu', () => {previewShell.open=true;if((state.mission||state.preview)?.context?.capability_origin||verificationControlView(state.mission||state.preview)?.scopeLocked||workerControlView(state.mission||state.preview)?.scopeLocked)return renderPreview(true);return prepare();}, {id: 'bd-preview'});
  const startButton = button('Zaplanuj w tle', primaryAction, {id: 'bd-start', class: 'primary'});
  const refreshButton = button('Odczytaj stan', () => refresh({recoverPending: true}), {id: 'bd-refresh'});
  const configureButton = button('Połączenie SaaS', async () => {
    const response = await onConfigure?.(); if (destroyed) return;
    const outcome = canonicalConnectionState(response); say(outcome.message, outcome.error);
    if(unresolvedConnection(response))await refreshRecovery({blocking:true});
    return response;
  }, {id: 'bd-configure'});
  const loginButton = button('Zaloguj do SaaS', async () => {
    const response = await onLogin?.(); if (destroyed) return;
    const value = response?.result || response || {}, stateName = value.status || value.state || 'UNKNOWN';
    if (['READY', 'STARTING', 'PREPARING', 'OPEN_REQUESTED'].includes(stateName)) say('Zażądano okna logowania do SaaS. Po zalogowaniu wybierz „Stan połączenia”.');
    else {const outcome = canonicalConnectionState(response); say(outcome.message, outcome.error);}
    return response;
  }, {id: 'bd-login', disabled: !onLogin});
  const connectionButton = button('Stan połączenia', async () => {
    const stamp = epoch, response = await client.connectionStatus(); if (!current(stamp)) return;
    const outcome = canonicalConnectionState(response); say(outcome.message, outcome.error);
    if(unresolvedConnection(response))await refreshRecovery({blocking:true});
    else preview.replaceChildren(detail('Broker Node.js · stan połączenia', response));
    return response;
  }, {id: 'bd-connection-status', disabled: !client.connectionStatus});
  const sourceButton=button('Źródła funkcjonalności',discoverSources,{id:'bd-discover-sources',disabled:!client.discoverSources});
  const sourcePanel=el('section',{id:'bd-functional-sources',class:'bd-functional-sources','aria-label':'Dobór źródeł funkcjonalności'});
  const tools=el('details',{id:'bd-tools',class:'bd-details bd-tools'},el('summary',{},'Narzędzia i ustawienia'),
    el('div',{class:'bd-tool-actions'},previewButton,sourceButton,configureButton,connectionButton,loginButton),
    el('label',{htmlFor:'bd-mode'},'Tryb'),mode,budgets,modeNote);
  const controls=el('div',{class:'bd-actions bd-primary-actions'},startButton,refreshButton,tools);
  const recoveryPanel=el('section',{id:'bd-recovery',class:'bd-recovery','aria-label':'Oczekiwanie na poprzednie odpowiedzi'});
  const recoveryShell=el('details',{id:'bd-recovery-shell',class:'bd-details bd-recovery-shell',hidden:true},el('summary',{},'Poprzednie oczekiwania'),recoveryPanel);
  const recoveryCallout=el('aside',{id:'bd-recovery-callout',class:'bd-recovery-callout',hidden:true,'aria-label':'Odczyt poprzedniej wysyłki'});
  const preview = el('div', {id: 'bd-preview-result', class: 'bd-preview-result'});
  const previewShell=el('details',{id:'bd-preview-shell',class:'bd-details bd-preview-shell'},el('summary',{},'Prompt, źródła i budżet wejścia'),preview);
  const sceneHost=el('section',{id:'bd-scene-host',class:'bd-scene-host','aria-label':'Przestrzeń operacyjna misji'});
  const stageRail=el('aside',{id:'bd-stage-rail',class:'bd-stage-rail','aria-label':'Etapy i następne działanie'});
  const outlineHost=el('section',{id:'bd-outline',class:'bd-outline','aria-label':'Zarys zadania przez model lokalny'});
  const missionBoard=el('div',{id:'bd-mission-board',class:'bd-mission-board'},el('div',{class:'bd-operating-area'},sceneHost,outlineHost),stageRail);
  const progress = el('section', {id: 'bd-progress', class: 'bd-progress', 'aria-label': 'Postęp misji rozwoju'});
  const result = el('section', {id: 'bd-result', class: 'bd-result', 'aria-label': 'Wynik misji rozwoju'});
  const resultShell=el('details',{id:'bd-result-shell',class:'bd-details bd-result-shell'},el('summary',{},'Plan SaaS, zadania i wyniki'),result);
  const history = el('details', {id: 'bd-history', class: 'bd-details'}, el('summary', {}, 'Zapisane misje tej gałęzi'), el('div', {class: 'bd-history-items'}));
  const scope = el('details', {class: 'bd-details bd-scope'}, el('summary', {}, 'Gałąź i kontekst zapytania'), el('div', {id: 'bd-scope-map', class: 'bd-scope-map'}), el('div', {id: 'bd-node-detail'}));
  const status = el('p', {id: 'bd-status', class: 'bd-status', role: 'status', 'aria-live': 'polite'});
  tools.append(scope);
  root.append(heading,el('div',{class:'bd-request'},identity,el('div',{class:'bd-goal'},el('label',{class:'bd-goal-label',htmlFor:'bd-goal'},'Co ma się zmienić?'),goal)),controls,status,recoveryCallout,missionBoard,recoveryShell,sourcePanel,progress,resultShell,previewShell,history);
  host.replaceChildren(root);
  let problemController=null,historyController=null,ownedModeTabs=null,adaptiveView=false;
  // The new problem view is another projection in the same application tab.
  // Existing missions retain their original renderer, programs and history.
  if (typeof window!=='undefined' && window.document && client.prepareProblem) {
    adaptiveView=true;
    const tabs=el('nav',{class:'ps-tabs','aria-label':'Sposób pracy',role:'tablist'});
    ownedModeTabs=tabs;
    const problemHost=el('section',{class:'ps-host',id:'ps-generation-workspace',role:'tabpanel','aria-labelledby':'ps-generation-tab'});
    const historyHost=el('section',{class:'dh-host',id:'ps-history-workspace',role:'tabpanel','aria-labelledby':'ps-history-tab'});
    root.setAttribute('role','tabpanel');root.setAttribute('aria-label','Starsza misja');
    const setMode=mode=>{state.uiMode=mode;for(const tab of tabs.children){const selected=tab.dataset.mode===mode;
      tab.setAttribute('aria-selected',String(selected));tab.tabIndex=selected?0:-1;}};
    const selectProblem=()=>{problemHost.hidden=false;historyHost.hidden=true;root.hidden=true;setMode('GENERATION');if(additionalTools)problemController?.attachTools(additionalTools);problemController?.focus();};
    const selectLegacy=()=>{problemHost.hidden=true;historyHost.hidden=true;root.hidden=false;setMode('LEGACY');if(additionalTools)root.append(additionalTools);};
    const selectHistory=()=>{problemHost.hidden=true;root.hidden=true;historyHost.hidden=false;setMode('HISTORY');historyController?.refresh();};
    tabs.append(button('Generacja',selectProblem,{id:'ps-generation-tab',role:'tab','data-mode':'GENERATION','aria-controls':'ps-generation-workspace'}),
      button('Historia',selectHistory,{id:'ps-history-tab',role:'tab','data-mode':'HISTORY','aria-controls':'ps-history-workspace'}));
    tabs.addEventListener('keydown',event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
      event.preventDefault();const selected=event.key==='Home'?tabs.firstChild:event.key==='End'?tabs.lastChild:event.target===tabs.firstChild?tabs.lastChild:tabs.firstChild;selected.click();selected.focus();});
    host.prepend(problemHost,historyHost);
    if(modeTabsHost)modeTabsHost.append(tabs);else host.prepend(tabs);
    import('./development-history.js').then(module=>{if(destroyed)return;
      historyController=module.mountDevelopmentHistory({host:historyHost,context:frozen,client,
        onGoal:value=>{if(problemController?.setGoal(value)!==false)selectProblem();},onLegacy:state.mission?selectLegacy:null});
      if(state.uiMode==='HISTORY')historyController.refresh();
    }).catch(error=>{historyHost.textContent='Nie można odczytać historii: '+String(error.message||error);});
    import('./problem-solving.js').then(module=>{
      if(destroyed)return;
      problemController=module.mountProblemSolving({host:problemHost,context:frozen,client,
        initialGoal:state.goal,predecessorId:state.mission?.id,onStatus,additionalTools});
      if(state.uiMode==='HISTORY'||state.uiMode==='LEGACY'||!state.uiMode&&state.mission)selectHistory();else selectProblem();
    }).catch(error=>{problemHost.textContent='Nie można otworzyć Generacji: '+String(error.message||error);});
  }

  function syncControls() {
    const valid = Boolean(frozen && frozen.selection_type !== 'relation' && state.goal.trim());
    const active = state.mission && (state.mission.state || state.mission.status) !== 'PREPARED' && !terminal(state.mission);
    const displayed=state.mission||state.preview,verification=verificationControlView(displayed),worker=workerControlView(displayed);
    const sourceCorrection=displayed?.state==='NEEDS_SOURCE'&&!worker?.canPrepare&&!worker?.canReadback;
    sourceButton.disabled=busy||Boolean(active&&state.mission?.state!=='OUTLINE_READY')||!sourceCorrection&&(verification?.scopeLocked||worker?.scopeLocked)||!client.discoverSources;
    goal.readOnly = busy || Boolean(active) || verification?.scopeLocked===true || worker?.scopeLocked===true;
    mode.disabled = busy || Boolean(state.mission);
    for(const field of budgetFields)field.disabled=busy||Boolean(state.mission);
    const stateName = state.mission?.state || state.mission?.status || state.preview?.state || state.preview?.status;
    const outline=outlineControlView(state.mission||state.preview),outlineUnknown=stateName==='OUTLINE_OUTCOME_UNKNOWN';
    startButton.disabled = busy || !valid || Boolean((state.mission||state.preview) && !['PREPARED', 'BLOCKED', 'OUTLINE_READY'].includes(stateName)&&!outline.repairAllowed&&!outline.successorAllowed&&!(outlineUnknown&&outline.readbackAllowed&&client.readOutline));
    const dispatch = state.mission?.fleet_active_transport || state.mission?.transport;
    const outlineAware=Boolean(displayed?.outline_policy);
    startButton.textContent=outlineUnknown?(outline.readbackAllowed?'Odczytaj wywołanie LOCAL':'Wynik do odczytu'):outline.successorAllowed?(outline.successor?.capability_upgrade?(outline.successor.capability_upgrade.measurements_digest?'Przygotuj wykonalny program':'Przygotuj program według zdolności'):outline.successor?.interpretation_upgrade?'Przygotuj ponowną interpretację':'Przygotuj nowy zarys'):stateName==='OUTLINE_REPAIR_READY'?'Dokończ korektę LOCAL':stateName==='OUTLINE_BLOCKED'?'Zarys zatrzymany':stateName==='OUTLINE_READY'?'Uruchom flotę':stateName==='LOCAL_OUTLINE_RUNNING'?'Rozpisywanie lokalne…':stateName==='BLOCKED'&&dispatch?.canonical_can_dispatch!==false?'Wznów tę misję':state.mode==='IMPLEMENT'?(!displayed||outlineAware?'Rozpisz lokalnie':'Wykonaj w tle'):'Zaplanuj w tle';
    if(verification?.canRenew&&client.prepareVerification){startButton.disabled=busy||!valid;startButton.textContent='Przygotuj nowy program recenzji';}
    else if(verification?.canPrepare&&client.prepareVerification){startButton.disabled=busy||!valid;startButton.textContent=verification.continuation_kind==='SAVED_CANDIDATE_UNSENT_REVIEW_V1'?'Dokończ recenzję kandydata':'Sprawdź zachowanego kandydata';}
    if(verification?.scopeLocked&&!verification.child&&!verification.canPrepare){startButton.disabled=true;startButton.textContent='Oczekiwanie na dowód';}
    if(verification?.child&&!verification.canPrepare&&!verification.canRenew){startButton.disabled=busy||!valid||!verification.canStart;startButton.textContent=verification.canStart?'Uruchom weryfikację':verification.status==='RUNNING'?'Weryfikacja pracuje…':verification.status==='COMPLETE'?'Weryfikacja zakończona':'Weryfikacja wymaga sprawdzenia';}
    const verificationOwnsAction=verification&&(verification.child||verification.canPrepare||displayed?.state==='NEEDS_VERIFICATION');
    if(!verificationOwnsAction){
      if(worker?.canPrepare&&client.prepareWorkerContinuation){startButton.disabled=busy||!valid;startButton.textContent='Przygotuj kontynuację workera';}
      else if(worker?.canReadback&&client.readWorkerOutput){startButton.disabled=busy||!valid;startButton.textContent='Odczytaj wynik workera';}
      else if(worker?.child){startButton.disabled=busy||!valid||!worker.canStart;startButton.textContent=worker.canStart?(worker.stage==='REVIEW'?'Wznów ocenę SaaS':'Uruchom kontynuację workera'):
        ({VERIFY:'Sprawdzanie kandydata…',REVIEW:'Ocena SaaS…',WRITE:'Zapis i odczyt…',TERMINAL:displayed.state==='CHANGES_APPLIED'?'Kontynuacja zakończona':'Misja zatrzymana'})[worker.stage]|| (worker.status==='RUNNING'?'Worker pracuje…':'Kontynuacja wymaga sprawdzenia');}
      else if(worker?.scopeLocked&&worker.applicable){startButton.disabled=true;startButton.textContent='Wynik workera wymaga sprawdzenia';}
    }
    if(sourceCorrection){
      const ranges=coordinationView(displayed).needs.some(need=>need.kind==='READ_RANGE')&&list(displayed.source_pins).length;
      startButton.disabled=busy||!valid||!(ranges&&client.prepare||client.discoverSources);
      startButton.textContent=client.discoverSources?'Odczytaj i uzupełnij źródła':ranges&&client.prepare?'Przygotuj wymagane zakresy':'Dobierz źródła zadania';
    }
    if (stateName === 'BLOCKED' && dispatch?.canonical_can_dispatch === false && !verification?.canPrepare) startButton.disabled = true;
    previewButton.disabled = busy || !valid || Boolean(state.mission && (state.mission.state || state.mission.status) !== 'PREPARED');
    if(worker?.child)previewButton.disabled=busy||!valid;
    refreshButton.textContent = state.pendingPreparations.length ? 'Sprawdź przygotowanie' : 'Odczytaj stan';
    refreshButton.hidden=outlineUnknown&&outline.readbackAllowed;
    refreshButton.disabled = busy || outlineUnknown || !(state.mission?.id || state.preview?.id || state.pendingPreparations.length);
    configureButton.disabled = busy;
    loginButton.disabled = busy || !onLogin;
    connectionButton.disabled = busy || !client.connectionStatus;
    root.setAttribute('aria-busy', String(busy));
    renderRecoveryCallout();
  }
  async function action(fn) {
    if (busy || destroyed) return false;
    busy = true; syncControls();
    try {return await fn();}
    catch (error) {if (!destroyed) {if(unresolvedConnection(error))await refreshRecovery({blocking:true});say(error.message || String(error), true);} return false;}
    finally {busy = false; if (!destroyed) syncControls();}
  }
  function unresolvedConnection(value) {
    const body=value?.result||value||{},reason=typeof value==='string'?value:[body.code,body.reason,body.message,body.error].filter(v=>typeof v==='string').join(' ');
    return /CANONICAL_CONNECTION_BLOCKED|EXACT_UNRESOLVED_SEND_REQUIRES_READBACK/.test(reason);
  }
  function recoveryAssessment() {
    const value=state.recovery||{},items=list(value.items),count=typeof value.blocker_count==='number'?value.blocker_count:null;
    const unavailable=value.status==='UNAVAILABLE',incomplete=unavailable||value.unmatched_blocker_count>0||value.scan_truncated===true||value.blockers_truncated===true||value.historical_read_failures>0;
    const clear=value.status==='OBSERVED'&&count===0&&!incomplete&&items.length===0;
    const message=unavailable?'Nie udało się odczytać stanu poprzednich wysyłek. Nie potwierdzono, że oczekiwania są zakończone.':
      items.length?`Znaleziono ${items.length} wcześniejszych wysyłek. Odczytaj wynik wskazanej misji lub jawnie zakończ jej oczekiwanie.`:
      value.unmatched_blocker_count>0?'Transport nadal zgłasza wcześniejszą wysyłkę, ale nie powiązano jej z zakończoną misją tego projektu. Nie można jej tutaj zakończyć.':
      incomplete?'Odczyt historii jest niepełny. Nie potwierdzono braku wcześniejszych oczekiwań.':
      clear?'Transport nie zgłasza otwartych oczekiwań. Bieżące zadanie można uruchomić osobnym przyciskiem.':
      !state.recoveryLoaded?'Przed uruchomieniem floty sprawdź wcześniejszą wysyłkę. Odczyt nie wysyła nowego zapytania.':
      'Nie znaleziono powiązanej zakończonej misji. Sam pusty wynik nie potwierdza, że transport jest wolny.';
    return {items,count,unavailable,incomplete,clear,message};
  }
  function acceptRecovery(value) {
    if(!value||typeof value!=='object')return;
    const previous=list(state.recovery?.items);
    state.recovery=copy(value);
    // A failed observation must not silently erase the identity the reader was
    // inspecting. Its old close admission is no longer presented as fresh.
    if(value.status==='UNAVAILABLE'&&previous.length)state.recovery.items=previous.map(item=>({...copy(item),observation_stale:true,can_close_waiting:false}));
    state.recoveryLoaded=true;
    // The owner's exact-identity historical annotation survives a page reload.
    // It never replaces a result read during this mount or grants close rights.
    if(value.status==='OBSERVED'&&(!state.recoveryReadResult||state.recoveryReadResult.stored===true)){
      const candidate=list(value.items).filter(item=>[item.run_id,item.exchange_id,item.canonical_request_id].every(id=>typeof id==='string'&&id)&&item.last_readback?.qualification==='LAST_STORED_OBSERVATION;NOT_FRESH_OWNER_EVIDENCE'&&typeof item.last_readback.state==='string')
        .sort((a,b)=>String(b.last_readback.observed_at||'').localeCompare(String(a.last_readback.observed_at||'')))[0];
      if(candidate){const last=candidate.last_readback;
        if(!state.recoveryReadResult||String(last.observed_at||'')>=String(state.recoveryReadResult.readback.observed_at||''))state.recoveryReadResult=copy({description:candidate.description,stored:true,
          readback:{state:last.state,answer_observed:last.answer_observed===true,closed:last.closed===true,reason:last.reason,observed_at:last.observed_at,qualification:last.qualification,
            run_id:candidate.run_id,exchange_id:candidate.exchange_id,canonical_request_id:candidate.canonical_request_id}});
      }
    }
    if(recoveryAssessment().clear){state.recoveryBlocked=false;state.recoveryClear=true;}
  }
  function renderRecoveryCallout() {
    const view=recoveryAssessment(),currentBlock=unresolvedConnection(state.mission?.reason||state.mission?.saas_blocker)&&!state.recoveryClear,
      visible=currentBlock||state.recoveryBlocked||state.recoveryError||view.items.length||view.incomplete||state.recoveryResult;
    recoveryCallout.hidden=!visible;
    if(!visible){recoveryCallout.replaceChildren();return;}
    const readback=state.recoveryReadResult?.readback,closeItem=pendingCloseItem(readback);
    patchBranchView(recoveryCallout,[el('div',{'data-view-key':'recovery-callout-text'},
      el('strong',{},view.clear?'Poprzednie oczekiwanie zakończone':closeItem?'Zakończ oczekiwanie poprzedniej misji':'Poprzednia wysyłka wymaga sprawdzenia'),
      note(view.clear?'Bieżące zadanie zachowano. Wybierz „'+startButton.textContent+'”, aby przejść dalej.':closeItem?displayedReadbackMessage(readback):view.message),
      closeItem?el('small',{class:'bd-waiting-identity'},'Misja '+closeItem.run_id+' · wysyłka '+closeItem.canonical_request_id):null),
      el('div',{class:'bd-waiting-actions'},...[
        closeItem?button('Zakończ oczekiwanie',()=>closeWaiting(closeItem),{id:'bd-close-previous-waiting',disabled:!client.closeWaiting}):null,
        button('Odczytaj poprzednią wysyłkę',()=>refreshRecovery({reveal:true}),{id:'bd-open-recovery',disabled:!client.recovery})].filter(Boolean))]);
  }
  async function refreshRecovery({blocking=false,reveal=false}={}) {
    if(!client.recovery)return false;
    if(blocking){state.recoveryBlocked=true;state.recoveryClear=false;}
    if(reveal)recoveryShell.open=true;
    const stamp=epoch;
    try {
      const response=await client.recovery();if(!current(stamp))return false;
      acceptRecovery(response);state.recoveryError='';renderRecovery();return response;
    } catch(error) {
      if(current(stamp)){state.recoveryError=error.message||String(error);renderRecovery();}
      return false;
    }
  }
  function readbackMessage(readback) {
    if(readback?.answer_observed===true)return 'Odczytano potwierdzenie odpowiedzi na poprzednią wysyłkę. Bieżące zadanie pozostaje bez zmian.';
    if(pendingCloseItem(readback))return 'Poprzednia misja zakończyła się, ale nie otrzymano odpowiedzi. Zakończ jej oczekiwanie, aby zwolnić transport.';
    return {WAITING_TURN_COMPLETION:'Poprzednia wysyłka nadal czeka na zakończenie odpowiedzi SaaS. Nie otrzymano odpowiedzi.',
      WAITING_OWNER_DELIVERY:'Wynik poprzedniej wysyłki czeka na przekazanie przez transport. Nie potwierdzono odpowiedzi w aplikacji.',
      TERMINAL_NO_RESPONSE:'Poprzednia wysyłka zakończyła się bez odpowiedzi. Jeśli poniżej jest dostępne „Zakończ oczekiwanie”, możesz zamknąć dokładnie to oczekiwanie.',
      READBACK_UNAVAILABLE:'Nie udało się odczytać poprzedniej wysyłki. Jej wynik pozostaje niepotwierdzony.',
      READBACK_UNKNOWN:'Stan poprzedniej wysyłki pozostaje nieznany. Nie potwierdzono odpowiedzi.'}[readback?.state]||'Odczyt nie potwierdził odpowiedzi poprzedniej wysyłki. Sprawdź szczegóły wyniku.';
  }
  function displayedReadbackMessage(readback) {
    return (state.recoveryReadResult?.stored===true?'Ostatni zapisany odczyt: ':'')+readbackMessage(readback);
  }
  function pendingCloseItem(readback) {
    if(!readback||!['WAITING_TURN_COMPLETION','WAITING_OWNER_DELIVERY','TERMINAL_NO_RESPONSE'].includes(readback.state)||readback.answer_observed===true)return null;
    return list(state.recovery?.items).find(item=>item.run_id===readback.run_id&&item.exchange_id===readback.exchange_id&&item.canonical_request_id===readback.canonical_request_id&&item.can_close_waiting===true&&item.observation_stale!==true)||null;
  }
  async function readWaiting(item) {
    const stamp=epoch;
    try {
      const response=await client.readWaiting(copy(item));if(!current(stamp))return false;
      const readback=response?.readback;
      if(!readback||readback.run_id!==item.run_id||readback.exchange_id!==item.exchange_id||readback.canonical_request_id!==item.canonical_request_id)throw Error('DEVELOPMENT_READ_WAIT_IDENTITY_MISMATCH');
      if(response.recovery)acceptRecovery(response.recovery);
      state.recoveryLoaded=true;state.recoveryError='';state.recoveryReadResult=copy({description:item.description,readback,stored:false});renderRecovery();renderWorkArea();
      say(readbackMessage(readback),readback.answer_observed!==true&&!['WAITING_TURN_COMPLETION','WAITING_OWNER_DELIVERY','TERMINAL_NO_RESPONSE'].includes(readback.state));
      return response;
    } catch(error) {
      if(current(stamp)){state.recoveryError=error.message||String(error);renderRecovery();}
      throw error;
    }
  }
  async function closeWaiting(item) {
    const stamp=epoch;
    try {
      const response=await client.closeWaiting(copy(item));if(!current(stamp))return false;
      if(response.recovery&&(response.closed===true||list(response.recovery.items).some(row=>row.run_id===item.run_id)))acceptRecovery(response.recovery);
      state.recoveryLoaded=true;state.recoveryError='';state.recoveryResult=copy({closed:response.closed,retirement:response.retirement,reason:response.reason});renderRecovery();renderWorkArea();
      say(response.closed===true?'Zakończono wskazane oczekiwanie. Bieżące zadanie i podgląd zachowano; uruchom je przyciskiem „'+startButton.textContent+'”. Nie wysłano nowego żądania.':response.reason||'Oczekiwanie pozostaje otwarte. Odczytaj jego aktualny stan.',response.closed!==true);
      return response;
    } catch(error) {
      if(current(stamp)){state.recoveryError=error.message||String(error);renderRecovery();}
      throw error;
    }
  }
  function renderRecovery() {
    renderRecoveryCallout();
    recoveryShell.hidden=!state.recoveryLoaded&&!state.recoveryError;
    if(recoveryShell.hidden){recoveryPanel.replaceChildren();return;}
    const view=recoveryAssessment(),items=view.items,rows=[el('h3',{},items.length?'Poprzednia wysyłka czeka na odczyt':'Poprzednie oczekiwania'),
      note('Bieżące zadanie i podgląd zachowano. Odczytaj wcześniejszy wynik lub zakończ czekanie. Wcześniejsza wiadomość SaaS pozostaje wysłana; zakończenie czekania nie potwierdza otrzymania odpowiedzi.'),
      note(view.message),
      button('Odśwież listę wysyłek',()=>refreshRecovery(),{'data-window-control':'refresh',id:'bd-read-previous-response',disabled:!client.recovery})];
    for(const item of items)rows.push(el('article',{'data-view-key':'waiting:'+item.run_id,class:'bd-waiting-item'},
      el('strong',{},item.description||item.run_id),note((item.observation_stale?'Niepotwierdzony bieżący stan · ':'')+(item.reason||item.state||'Oczekiwanie na odczyt')),
      el('small',{class:'bd-waiting-identity'},'Misja '+item.run_id+' · wysyłka '+item.canonical_request_id),
      el('div',{class:'bd-waiting-actions'},
        button('Odczytaj wynik',()=>readWaiting(item),{'data-read-waiting':item.run_id,disabled:item.can_read_waiting===false||!client.readWaiting}),
        button('Zakończ oczekiwanie',()=>closeWaiting(item),{'data-close-waiting':item.run_id,disabled:item.can_close_waiting!==true||item.observation_stale===true||!client.closeWaiting})),
      detail('Tożsamość poprzedniej wysyłki · '+item.run_id,item)));
    if(state.recoveryReadResult){const readback=state.recoveryReadResult.readback;
      rows.push(el('section',{'data-view-key':'recovery-read-result',class:'bd-waiting-result'},...[
        el('strong',{},(state.recoveryReadResult.stored?'Ostatni zapisany odczyt · ':'Wynik odczytu · ')+(state.recoveryReadResult.description||readback.run_id)),note(displayedReadbackMessage(readback)),
        state.recoveryReadResult.stored?note('To zapis historyczny. Bieżąca możliwość zakończenia oczekiwania wynika z aktualnej listy transportu, nie z tego zapisu.'):null,
        note('Misja '+readback.run_id+' · wysyłka '+readback.canonical_request_id),
        typeof readback.response==='string'?detail('Odpowiedź poprzedniej wysyłki',readback.response):null,
        detail('Szczegóły odczytu poprzedniej wysyłki',readback)].filter(Boolean)));}
    if(state.recoveryError)rows.push(el('p',{'data-view-key':'recovery-error',class:'bd-error'},state.recoveryError));
    if(state.recoveryResult)rows.push(detail('Wynik zakończenia oczekiwania',state.recoveryResult));
    recoveryShell.querySelector('summary').textContent='Poprzednie oczekiwania · '+items.length+(state.recoveryError?' · wymaga odczytu':'');
    patchBranchView(recoveryPanel,rows);
  }
  function intent() {return state.intentId ||= 'development-' + crypto.randomUUID();}
  function input() {return {id: intent(), description: state.goal.trim(), context: copy(frozen), execution_mode: state.mode, ...(state.predecessorId?{predecessor_id:state.predecessorId}:{}), ...(state.mode==='IMPLEMENT'?{budget:copy(state.budget),...(state.planningStrategy!=='DEFAULT'?{planning_strategy:state.planningStrategy}:{}),...(state.sourceSelection?{source_selection:copy(state.sourceSelection)}:{})}:{})};}
  async function prepareInput(args) {
    const stamp = epoch;
    let pending = state.pendingPreparations.find(item => item.args.id === args.id);
    if (!pending) {pending = {args: copy(args), error: ''}; state.pendingPreparations.push(pending);}
    let response;
    try {response = await client.prepare(copy(pending.args));}
    catch (error) {pending.error = error.message || String(error); throw error;}
    if (!current(stamp)) return false;
    const prepared = unwrap(response);
    if (!prepared?.id || prepared.id !== args.id) throw Error('Przygotowanie nie potwierdziło tożsamości żądania. Sprawdź przygotowanie ponownie.');
    state.pendingPreparations = state.pendingPreparations.filter(item => item.args.id !== args.id);
    if (state.goal.trim() !== args.description || state.intentId !== args.id) {
      state.history = [copy(prepared), ...state.history.filter(item => item.id !== prepared.id)]; renderHistory();
      say('Potwierdzono wcześniejsze przygotowanie w historii. Zachowano bieżący szkic; żadne zapytanie nie zostało uruchomione.'); return false;
    }
    if (terminal(prepared)) {state.mission=copy(prepared);state.preview=null;renderMission();say(coordinationView(prepared).nextStep||prepared.reason||'Przygotowanie wymaga nowego wejścia. Zapytanie nie zostało wysłane.',true);return prepared;}
    state.preview = copy(prepared); renderPreview(true); renderScope(); syncControls();say('Przygotowano prompt i kontekst. Zapytanie nie zostało jeszcze wysłane.'); return prepared;
  }
  async function discoverSources() {
    if(!client.discoverSources)return;
    const stamp=epoch,response=await client.discoverSources(state.mission?.id?{id:state.mission.id}:input());if(!current(stamp))return;
    state.sourceDiscovery=copy(response);renderSources();say(response.resolution?.status==='READY'?'Odczytano dokładnie wskazane źródła. Możesz przygotować nowy program z zachowaniem celu.':response.resolution?'Nie udało się rozwiązać wszystkich wskazanych potrzeb. Szczegóły są w wynikach odczytu.':'Przejrzyj źródła funkcjonalności i przygotuj nowy, przypięty zakres. Analiza nie wysyła pytania do SaaS.',response.resolution?.status==='BLOCKED');
  }
  async function resolveRequiredSources() {
    const prior=state.mission||state.preview;
    if(client.discoverSources){
      const stamp=epoch,response=await client.discoverSources(prior?.id?{id:prior.id}:input());if(!current(stamp))return false;
      state.sourceDiscovery=copy(response);renderSources();
      if(response.resolution){
        if(response.resolution.status!=='READY'||!Array.isArray(response.resolution.selection)){
          say('Odczyt źródeł wykazał brak pliku, zmianę pina albo nierozwiązany zakres. Sprawdź wyniki odczytu.',true);return false;
        }
        return prepareSuccessor(copy(response.resolution.selection));
      }
    }
    if(coordinationView(prior).needs.some(need=>need.kind==='READ_RANGE')&&list(prior?.source_pins).length&&client.prepare)
      return prepareSuccessor(successorSourceSelection(prior,null,prior.source_pins));
    say('Wybierz źródła na podstawie wyników analizy.');return false;
  }
  function renderSources() {
    sourcePanel.replaceChildren();const discovery=state.sourceDiscovery;if(!discovery)return;
    const predecessor=state.mission||state.preview,mandatory=new Set(list(predecessor?.source_pins).map(row=>row.path));
    for(const row of discovery.resolution?.requirements||[])if(['AVAILABLE_PINNED','FOUND_NEW_SOURCE'].includes(row.status))mandatory.add(row.path);
    const selected=new Map(successorSourceSelection(predecessor,discovery,state.sourceSelection||undefined).map(r=>[r.path,r.sha256]));
    if(predecessor?.state==='OUTLINE_READY')sourcePanel.append(note('Przygotowanie nowego zakresu zatrzyma tę lokalną generację. Zarys pozostanie w historii.'));
    sourcePanel.append(el('h3',{},'Źródła funkcjonalności'),note(discovery.resolution?'Odczytano dokładne ścieżki i zakresy żądane przez plan. Wyniki sprawdzono względem pinów. Przygotowanie nowego programu zachowuje cel i historię; jego start jest osobnym krokiem.':'Sugestie wynikają z importów, symboli i opisu celu. To ograniczona analiza zależności. Dotychczasowe pliki pozostają przypięte; nowe sugestie rozszerzają zakres. Nowa misja wymaga osobnego uruchomienia.'));
    if(discovery.resolution){
      const resolution=discovery.resolution;
      sourcePanel.append(note(`Dokładny odczyt: ${resolution.requirements.filter(row=>['AVAILABLE_PINNED','FOUND_NEW_SOURCE'].includes(row.status)).length}/${resolution.requirements.length} potrzeb · ${resolution.files_read} plików · ${resolution.baseline_bytes} B.`),
        ...resolution.requirements.map(row=>el('p',{class:['AVAILABLE_PINNED','FOUND_NEW_SOURCE'].includes(row.status)?'bd-note':'bd-error'},`${row.path}: ${row.status}`)),
        detail('Wynik rozwiązania potrzeb źródłowych',resolution));
    }
    const items=el('div',{class:'bd-source-candidates'}),count=el('small',{},'');
    const update=()=>{count.textContent=selected.size+'/16 plików';};
    for(const row of discovery.candidates){
      const box=el('input',{type:'checkbox',checked:selected.has(row.path),disabled:mandatory.has(row.path),'data-source-path':row.path,onchange:event=>{if(event.target.checked)selected.set(row.path,row.sha256);else selected.delete(row.path);update();}});
      items.append(el('article',{},el('label',{},box,el('strong',{},row.path)),el('small',{},`${row.bytes} B · ${mandatory.has(row.path)?'zachowany zakres · ':''}${row.reason} · ${(row.matches||[]).slice(0,5).join(', ')}`),
        detail('Fragment i symbole · '+row.path,{lines:[row.excerpt.start_line,row.excerpt.end_line],complete:row.excerpt.complete,symbols:row.symbols,content:row.excerpt.content})));
    }
    sourcePanel.append(count,items,button('Automatyczny dobór źródeł',async()=>{
      if(discovery.resolution?.status==='BLOCKED')throw Error('Najpierw rozwiąż wskazane braki źródeł.');
      if(discovery.resolution?.selection)return prepareSuccessor(copy(discovery.resolution.selection));
      await prepareSuccessor(successorSourceSelection(state.mission||state.preview,discovery));
    },{id:'bd-auto-functional-sources',disabled:discovery.resolution?.status==='BLOCKED'}),button('Przygotuj misję z wybranymi źródłami',async()=>{
      if(!selected.size||selected.size>16)throw Error('Wybierz od 1 do 16 plików.');
      await prepareSuccessor(successorSourceSelection(state.mission||state.preview,discovery,Array.from(selected,([path,sha256])=>({path,sha256}))));
    },{id:'bd-use-functional-sources',class:'primary',disabled:discovery.resolution?.status==='BLOCKED'}),detail('Pokrycie analizy źródeł',discovery.coverage));update();
  }
  async function prepareSuccessor(selection,{planningStrategy}={}) {
    let prior=state.mission||state.preview;
    if(!selection?.length||selection.length>16)throw Error('Zachowany i nowy zakres musi obejmować od 1 do 16 plików.');
    if(prior?.state==='OUTLINE_READY'){
      if(!client.cancel)throw Error('Zmiana zakresu wymaga zatrzymania bieżącego zarysu.');
      const stamp=epoch,cancelled=unwrap(await client.cancel(copy(prior)));if(!current(stamp))return false;
      if(cancelled?.id!==prior.id||cancelled.state!=='CANCELLED')throw Error('Nie potwierdzono zatrzymania poprzedniej generacji. Odczytaj jej stan.');
      prior=copy(cancelled);state.mission=copy(cancelled);state.preview=null;
      state.history=[copy(cancelled),...state.history.filter(row=>row.id!==cancelled.id)];renderHistory();
    }
    if(prior&&!terminal(prior)&&prior.state!=='PREPARED')throw Error('Zatrzymaj bieżącą misję przed zmianą zakresu.');
    // Only a stopped mission supplies a lineage predecessor. A preview has
    // never been admitted; adjusting it remains a fresh preparation.
    state.predecessorId=prior&&terminal(prior)?prior.id:state.predecessorId;
    state.planningStrategy=planningStrategy||prior?.planning_strategy||prior?.coordination?.planning_strategy||state.planningStrategy||'DEFAULT';
    state.goal=prior?.description||state.goal.trim();goal.value=state.goal;
    state.sourceSelection=copy(selection);state.mission=null;state.preview=null;state.bundle=null;state.intentId=null;epoch++;
    renderMission();const prepared=await prepare();
    if(prepared&&!terminal(prepared))say('Zachowano cel, poprzednie źródła i wskazane braki. Przejrzyj nowy zakres, a następnie uruchom nową misję.');
    return prepared;
  }
  async function prepare() {return prepareInput(input());}
  function outlineStateMessage(mission) {
    const control=outlineControlView(mission),count=Number.isInteger(control.attempt_count)&&Number.isInteger(control.max_attempts)?` Próba ${control.attempt_count}/${control.max_attempts}.`:'';
    if(mission.state==='OUTLINE_OUTCOME_UNKNOWN')return 'Nie potwierdzono zakończenia wywołania LOCAL.'+(control.readbackAllowed?' Odczytaj zapis dokładnie tego wywołania; model nie zostanie ponownie uruchomiony.':' Brak dostępnego, jednoznacznego odczytu. Wywołanie nie będzie ponawiane.');
    if(mission.state==='OUTLINE_REPAIR_READY')return 'Pierwszy wynik LOCAL odrzucono. Dokończ dopuszczoną korektę w ramach tego samego budżetu.'+count;
    if(mission.state==='OUTLINE_BLOCKED'&&control.classification==='KNOWN_REJECTED')return 'Wywołanie LOCAL zakończyło się, ale wynik nie spełnia kontraktu.'+(typeof control.diagnostic?.validation_reason==='string'&&control.diagnostic.validation_reason?' Walidacja: '+control.diagnostic.validation_reason+'.':'')+(control.successorAllowed?' Przygotuj nowy zarys z zachowaniem celu i źródeł.':' Dopuszczony program nie przewiduje kolejnej próby.')+count;
    if(mission.state==='OUTLINE_BLOCKED')return 'Zarys LOCAL został zatrzymany. Sprawdź wskazaną przyczynę i dostępny następny krok.'+count;
    if(mission.state==='LOCAL_OUTLINE_RUNNING')return (control.attempt_count>1?'Model lokalny przygotowuje zwartą korektę zarysu.':'Model lokalny analizuje zadanie i wybrany zakres.')+count;
    return control.progress||captions[mission.state]||'Odczytaj zapis misji.';
  }
  async function primaryAction() {
    const mission=state.mission||state.preview,control=outlineControlView(mission),verification=verificationControlView(mission),worker=workerControlView(mission);
    if(verification?.canRenew&&client.prepareVerification)return prepareVerification(true);
    if(verification?.canPrepare&&client.prepareVerification)return prepareVerification();
    if(worker?.canPrepare&&client.prepareWorkerContinuation)return prepareWorkerContinuation();
    if(worker?.canReadback&&client.readWorkerOutput)return readWorkerOutput();
    if(mission?.state==='NEEDS_SOURCE'){
      return resolveRequiredSources();
    }
    if(mission?.state==='OUTLINE_OUTCOME_UNKNOWN')return readOutline();
    if(control.successorAllowed)return prepareSuccessor(successorSourceSelection(mission,null,mission.source_pins),control.successor?.capability_upgrade?{planningStrategy:'DECOMPOSE_REQUIRED_CONTEXT'}:{});
    return start();
  }
  async function prepareVerification(renew=false,checkerSelection=null) {
    const parent=state.mission||state.preview,control=verificationControlView(parent);
    if(!(checkerSelection?control?.checker_preparation:renew?control?.canRenew:control?.canPrepare)||!client.prepareVerification)throw Error('Brak dopuszczonego przygotowania weryfikacji tego kandydata.');
    const preparation=checkerSelection?control.checker_preparation.prepare:renew?control.renewal.prepare:control.prepare,parentId=preparation.parent_id;
    const selection=checkerSelection?{checker_selection:copy(checkerSelection)}:{};
    let pending=state.pendingVerificationPreparations.find(item=>item.args.parent_id===parentId);
    if(pending&&pending.args.expected_candidate_digest!==preparation.expected_candidate_digest)throw Error('VERIFICATION_PREPARATION_INPUT_CHANGED');
    if(pending&&JSON.stringify(pending.args.checker_selection||null)!==JSON.stringify(selection.checker_selection||null))throw Error('VERIFICATION_CHECKER_SELECTION_CHANGED_PENDING_READBACK');
    if(!pending){pending={args:{id:'verification-'+crypto.randomUUID(),...copy(preparation),...selection},error:''};state.pendingVerificationPreparations.push(pending);}
    const stamp=epoch;
    let response;
    try{response=await client.prepareVerification(copy(pending.args));}
    catch(error){pending.error=error.message||String(error);throw error;}
    if(!current(stamp))return false;
    const child=unwrap(response);
    if(child?.id!==pending.args.id||verificationControlView(child)?.parent_id!==parentId)throw Error('VERIFICATION_PREPARATION_IDENTITY_MISMATCH');
    state.pendingVerificationPreparations=state.pendingVerificationPreparations.filter(item=>item!==pending);
    state.history=[copy(child),copy(parent),...state.history.filter(item=>item.id!==child.id&&item.id!==parent.id)];
    state.mission=copy(child);state.preview=child.state==='PREPARED'?copy(child):null;state.intentId=child.id;state.bundle=null;
    state.goal=child.description||parent.description||state.goal;goal.value=state.goal;state.mode=child.execution_mode||'IMPLEMENT';mode.value=state.mode;
    state.sourceSelection=null;state.sourceDiscovery=null;sourcePanel.replaceChildren();preview.replaceChildren();epoch++;
    previewShell.open=true;renderMission();renderPreview(true);renderHistory();
    say(child.state==='PREPARED'?'Przygotowano osobny program weryfikacji. Przejrzyj kandydata, program i budżet; wybierz „Uruchom weryfikację”.':control.next_step||child.reason||'Odczytaj stan przygotowanej weryfikacji.',child.state!=='PREPARED');
    return child;
  }
  async function prepareWorkerContinuation() {
    const parent=state.mission||state.preview,control=workerControlView(parent);
    if(!control?.canPrepare||!client.prepareWorkerContinuation)throw Error('Brak dopuszczonej kontynuacji zachowanego zadania workera.');
    let pending=state.pendingWorkerPreparations.find(item=>item.args.parent_id===parent.id);
    if(pending&&pending.args.expected_tasks_digest!==control.prepare.expected_tasks_digest)throw Error('WORKER_CONTINUATION_PREPARATION_INPUT_CHANGED');
    if(!pending){pending={args:{id:'worker-continuation-'+crypto.randomUUID(),...copy(control.prepare)},error:''};state.pendingWorkerPreparations.push(pending);}
    const stamp=epoch;let response;
    try{response=await client.prepareWorkerContinuation(copy(pending.args));}
    catch(error){pending.error=error.message||String(error);throw error;}
    if(!current(stamp))return false;
    const child=unwrap(response);
    if(child?.id!==pending.args.id||workerControlView(child)?.parent_id!==parent.id)throw Error('WORKER_CONTINUATION_PREPARATION_IDENTITY_MISMATCH');
    state.pendingWorkerPreparations=state.pendingWorkerPreparations.filter(item=>item!==pending);
    state.history=[copy(child),copy(parent),...state.history.filter(item=>item.id!==child.id&&item.id!==parent.id)];
    state.mission=copy(child);state.preview=child.state==='PREPARED'?copy(child):null;state.intentId=child.id;state.bundle=null;state.workerReadback=null;
    state.goal=child.description||parent.description||state.goal;goal.value=state.goal;state.mode=child.execution_mode||'IMPLEMENT';mode.value=state.mode;
    state.sourceSelection=null;state.sourceDiscovery=null;sourcePanel.replaceChildren();preview.replaceChildren();epoch++;
    previewShell.open=true;renderMission();renderPreview(true);renderHistory();
    say(child.state==='PREPARED'?'Przygotowano kontynuację z zachowanym planem i wynikami. Przejrzyj budżet i wybierz „Uruchom kontynuację workera”.':workerControlView(child)?.next_step||child.reason||'Odczytaj stan kontynuacji.',child.state!=='PREPARED');
    return child;
  }
  async function prepareCapability(row) {
    const parent=state.mission||state.preview,args=row.prepare_construction;
    if(!args||!client.prepareCapability)throw Error('Brak zakresu budowy adaptera dowodu.');
    const stamp=epoch,child=unwrap(await client.prepareCapability(copy(args)));
    if(!current(stamp))return false;
    const origin=child?.context?.capability_origin;
    if(origin?.parent_id!==parent.id||origin?.requirement_digest!==row.requirement_digest)throw Error('CAPABILITY_CONSTRUCTION_IDENTITY_MISMATCH');
    state.history=[copy(child),copy(parent),...state.history.filter(item=>item.id!==child.id&&item.id!==parent.id)];
    state.mission=copy(child);state.preview=child.state==='PREPARED'?copy(child):null;state.intentId=child.id;state.bundle=null;
    state.goal=child.description;goal.value=state.goal;state.mode=child.execution_mode||'IMPLEMENT';mode.value=state.mode;
    state.sourceSelection=list(child.source_pins).map(({path,sha256})=>({path,sha256}));state.sourceDiscovery=null;
    state.predecessorId=null;state.planningStrategy=child.planning_strategy||'DEFAULT';sourcePanel.replaceChildren();preview.replaceChildren();epoch++;
    previewShell.open=true;renderMission();renderPreview(true);renderHistory();
    say('Przygotowano osobne zadanie budowy adaptera. Sprawdź zakres i uruchom je jawnie; pierwotna misja pozostaje zachowana.');
    return child;
  }
  async function readWorkerOutput() {
    const mission=state.mission||state.preview,control=workerControlView(mission);
    if(!control?.canReadback||!client.readWorkerOutput)throw Error('Brak dopuszczonego odczytu dokładnego wywołania workera.');
    const stamp=epoch,id=mission.id,response=await client.readWorkerOutput(copy(control.readback));
    if(!current(stamp)||(state.mission||state.preview)?.id!==id)return false;
    const observed=unwrap(response);
    if(observed?.id!==id||workerControlView(observed)?.parent_id!==control.parent_id)throw Error('WORKER_OUTPUT_READBACK_IDENTITY_MISMATCH');
    state.mission=copy(observed);state.preview=observed.state==='PREPARED'?copy(observed):null;state.workerReadback=copy(response.readback||null);
    state.history=[copy(observed),...state.history.filter(item=>item.id!==id)];renderMission();renderHistory();
    say(workerControlView(observed)?.next_step||observed.reason||'Odczytano dokładny wynik workera. Nie uruchomiono modelu.');
    return response;
  }
  async function reconcileWorkerContinuation() {
    const mission=state.mission,control=workerControlView(mission);
    if(!control?.canReconcile||!client.reconcileWorker)throw Error('Brak dopuszczonego odczytu zapisu kontynuacji workera.');
    const stamp=epoch,id=mission.id,response=await client.reconcileWorker(copy(mission));
    if(!current(stamp)||state.mission?.id!==id)return false;
    const observed=unwrap(response);
    if(observed?.id!==id||workerControlView(observed)?.parent_id!==control.parent_id)throw Error('WORKER_CONTINUATION_RECONCILE_IDENTITY_MISMATCH');
    state.mission=copy(observed);state.preview=null;state.bundle=copy(observed.change_bundle||null);renderMission();
    say(workerControlView(observed)?.next_step||observed.reason||'Odczytano potwierdzenia zapisu.',observed.state!=='CHANGES_APPLIED');
    return response;
  }
  async function readOutline() {
    const mission=state.mission,control=outlineControlView(mission);
    if(!mission||!control.readbackAllowed||!client.readOutline)throw Error('Nie ma dopuszczonego odczytu dokładnego wywołania LOCAL.');
    const stamp=epoch,id=mission.id,response=await client.readOutline(copy(mission));if(!current(stamp)||state.mission?.id!==id)return false;
    const observed=unwrap(response);if(observed?.id!==id)throw Error('LOCAL_OUTLINE_READBACK_IDENTITY_MISMATCH');
    state.mission=copy(observed);state.preview=null;renderMission();
    say(observed.state==='OUTLINE_READY'?outlineReadyMessage(observed):outlineStateMessage(observed),['OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'].includes(observed.state));
    return response;
  }
  async function reconcileVerification() {
    const mission=state.mission,control=verificationControlView(mission);
    if(!control?.canReconcile||!client.reconcileWorker)throw Error('Brak dopuszczonego odczytu zapisu zachowanego kandydata.');
    const stamp=epoch,id=mission.id,response=await client.reconcileWorker(copy(mission));
    if(!current(stamp)||state.mission?.id!==id)return false;
    const observed=unwrap(response);
    if(observed?.id!==id||verificationControlView(observed)?.parent_id!==control.parent_id)throw Error('VERIFICATION_READBACK_IDENTITY_MISMATCH');
    state.mission=copy(observed);state.preview=null;
    if(observed.change_bundle){
      const value=client.getBundle?await client.getBundle(observed.change_bundle.id):{bundle:observed.change_bundle};
      if(!current(stamp)||state.mission?.id!==id)return false;state.bundle=copy(value.bundle);
    }
    if(observed.state==='CHANGES_APPLIED'&&state.notifiedApplied!==id){state.notifiedApplied=id;for(const step of list(state.bundle?.steps))window.dispatchEvent(new CustomEvent('lion:sourcechanged',{detail:{path:step.path,bundle_id:state.bundle.id,status:state.bundle.status}}));}
    state.history=[copy(observed),...state.history.filter(item=>item.id!==id)];renderMission();renderHistory();
    say(observed.state==='CHANGES_APPLIED'?'Odczyt potwierdził zapis zachowanego kandydata.':verificationControlView(observed)?.next_step||observed.reason||'Zapis nadal wymaga uzgodnienia.',observed.state!=='CHANGES_APPLIED');
    return response;
  }
  function outlineReadyMessage(mission) {
    if(unresolvedConnection(mission.reason||mission.saas_blocker)){
      if(state.recoveryClear)return 'Zarys gotowy. Poprzednie oczekiwanie zakończono; wybierz „Uruchom flotę”.';
      if(pendingCloseItem(state.recoveryReadResult?.readback))return 'Zarys gotowy. Zakończ oczekiwanie poprzedniej misji, aby zwolnić transport.';
      return 'Zarys gotowy; poprzednia wysyłka wymaga odczytu.';
    }
    return mission.reason?'Zarys gotowy; połączenie SaaS wymaga sprawdzenia.':'Zarys lokalny jest gotowy. Przejrzyj go i wybierz „Uruchom flotę”.';
  }
  async function start() {
    const displayed=state.mission||state.preview,savedVerification=verificationControlView(displayed),savedWorker=workerControlView(displayed);
    const prepared = savedVerification?.child||savedWorker?.child ? displayed : state.preview || (['PREPARED', 'BLOCKED', 'OUTLINE_READY','OUTLINE_REPAIR_READY'].includes(state.mission?.state || state.mission?.status) ? state.mission : null) || await prepare(); if (!prepared || destroyed) return false;
    const verification=verificationControlView(prepared),worker=workerControlView(prepared);
    if(verification?.child&&!verification.canStart)throw Error('Weryfikacja nie ma dopuszczonego uruchomienia. Odczytaj jej stan.');
    if(worker?.child&&!worker.canStart)throw Error('Kontynuacja workera nie ma dopuszczonego uruchomienia. Odczytaj jej stan.');
    if (!verification?.child&&!worker?.child&&!['PREPARED','BLOCKED','OUTLINE_READY'].includes(prepared.state||prepared.status)&&!outlineControlView(prepared).repairAllowed) {say(coordinationView(prepared).nextStep||prepared.reason||'Ten stan nie dopuszcza wysyłki.',true);return false;}
    say(worker?.child?'Uruchamiam przygotowaną kontynuację workera z zachowanym planem.':verification?.child?'Uruchamiam przygotowaną weryfikację zachowanego kandydata.':prepared.state==='OUTLINE_REPAIR_READY'?'Kontynuuję dopuszczoną korektę LOCAL w tym samym budżecie.':prepared.outline_policy&&prepared.state==='PREPARED'?'Model lokalny analizuje oryginalne zadanie i wybrany zakres.':'Przekazuję zarys do planowania SaaS w tle.');
    const stamp = epoch, response = await client.start(prepared);
    if (!current(stamp)) return false;
    const observed=unwrap(response);
    if(verification?.child&&(observed?.id!==prepared.id||verificationControlView(observed)?.parent_id!==verification.parent_id))throw Error('VERIFICATION_START_IDENTITY_MISMATCH');
    if(worker?.child&&(observed?.id!==prepared.id||workerControlView(observed)?.parent_id!==worker.parent_id))throw Error('WORKER_CONTINUATION_START_IDENTITY_MISMATCH');
    state.mission = copy(observed); state.preview = null; preview.replaceChildren();
    renderMission();
    if (['REJECTED', 'WORKER_FAILED'].includes(state.mission.state)) say('Misja została zatrzymana. Przyczyna i ostatnie działania są poniżej.', true);
    else if(['LOCAL_OUTLINE_RUNNING','OUTLINE_REPAIR_READY','OUTLINE_OUTCOME_UNKNOWN','OUTLINE_BLOCKED'].includes(state.mission.state))say(outlineStateMessage(state.mission),['OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'].includes(state.mission.state));
    else if (coordinationView(state.mission).stopped) say(coordinationView(state.mission).nextStep,true);
    else if(state.mission.state==='OUTLINE_READY'){const blocked=unresolvedConnection(state.mission.reason||state.mission.saas_blocker);say(outlineReadyMessage(state.mission),Boolean(state.mission.reason));if(blocked)await refreshRecovery({blocking:true});}
    else if (state.mission.state === 'BLOCKED') say('Misja czeka na połączenie SaaS. Usuń wskazaną przyczynę i wznów tę samą misję.', true);
    else if(verification?.child&&state.mission.state==='ADMITTED'&&String(state.mission.reason||'').startsWith('VERIFICATION_CONTINUATION_PROVIDER_BLOCKED:'))say('Recenzja nie została wysłana. Ostatnia próba przygotowania połączenia: '+state.mission.reason,true);
    else if (uncertain(state.mission)) say('Wynik dopuszczenia wymaga odczytu. Wysyłka nie będzie ponowiona automatycznie.', true);
    else say('Misja została uruchomiona. Możesz wrócić do pracy na scenie; zapytanie działa w tle.');
    await loadHistory(); return response;
  }
  async function refresh({recoverPending = false} = {}) {
    const pending = state.pendingPreparations.find(item => item.args.id === state.intentId) || state.pendingPreparations[0];
    if (recoverPending && pending) return prepareInput(pending.args);
    const requested = state.mission?.id || state.preview?.id;
    if (reading || !requested || destroyed) return false;
    reading = true; const stamp = epoch, id = requested;
    try {const response = client.observe ? await client.observe(id) : await client.get(id); if (!current(stamp) || (state.mission?.id || state.preview?.id) !== id) return false;
      state.mission = copy(unwrap(response)); if((state.mission.state || state.mission.status)==='PREPARED')state.preview=copy(state.mission);else if(verificationControlView(state.mission)?.child||workerControlView(state.mission)?.child)state.preview=null;
      if(state.mission.change_bundle){
        const value=client.getBundle ? await client.getBundle(state.mission.change_bundle.id) : {bundle:state.mission.change_bundle};
        if(!current(stamp)||(state.mission?.id || state.preview?.id)!==id)return false; state.bundle=copy(value.bundle);
      }
      if (['REJECTED','WORKER_FAILED'].includes(state.mission.state)) say('Nie wykonano zadania. Przyczyna i ostatnie działania są poniżej.', true);
      if (coordinationView(state.mission).stopped) say(coordinationView(state.mission).nextStep,state.mission.state!=='NEEDS_SOURCE');
      if(['LOCAL_OUTLINE_RUNNING','OUTLINE_REPAIR_READY','OUTLINE_OUTCOME_UNKNOWN','OUTLINE_BLOCKED'].includes(state.mission.state))say(outlineStateMessage(state.mission),['OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'].includes(state.mission.state));
      if(state.mission.state==='OUTLINE_READY')say(outlineReadyMessage(state.mission),Boolean(state.mission.reason)&&!state.recoveryClear);
      if (state.mission.state === 'BLOCKED') say(state.mission.reason || 'Przekazanie do SaaS jest zablokowane.', true);
      if (state.mission.state === 'CHANGES_APPLIED' && !state.notifiedApplied) {state.notifiedApplied = state.mission.id; for(const step of list(state.bundle?.steps)) window.dispatchEvent(new CustomEvent('lion:sourcechanged', {detail:{path:step.path,bundle_id:state.bundle.id,status:state.bundle.status}})); say('Zmiana zapisana przez właściciela źródeł i potwierdzona odczytem pliku.');}
      renderMission(); return response;}
    finally {reading = false;}
  }
  async function loadHistory() {
    if (!client.list) return;
    const stamp = epoch, response = await client.list(copy(frozen)); if (!current(stamp)) return;
    state.history = copy(response.items || response.missions || []);
    if (!state.mission && state.intentId && !state.pendingPreparations.some(item => item.args.id === state.intentId)) {const resumed = state.history.find(run => run.id === state.intentId); if (resumed) {state.mission = copy(resumed); state.mode = resumed.execution_mode || 'PLAN'; mode.value = state.mode; if((resumed.state || resumed.status)==='PREPARED')state.preview=copy(resumed); renderMission();}}
    renderHistory();
  }
  function renderPreview(force=false) {
    const prepared = state.preview||(workerControlView(state.mission)?.child?state.mission:null); if (!prepared) return;renderWorkArea();
    const worker=workerControlView(prepared);
    if(worker?.child){
      previewShell.querySelector('summary').textContent='Program kontynuacji workera i budżet';
      patchBranchView(preview,[el('section',{'data-view-key':'worker-continuation-preview',class:'bd-functional-context'},
        el('strong',{},'Kontynuacja zachowanego zadania workera'),note('Misja źródłowa: '+worker.parent_id),
        note('Budżet: '+duration(prepared.budget?.max_seconds)+' · worker: '+duration(prepared.budget?.worker_seconds)+' · ocena SaaS: '+duration(prepared.budget?.review_seconds)),
        note('Zachowany plan i poprawne wyniki pozostają podstawą kontynuacji. Przygotowanie nie uruchamia modelu; wykonanie wymaga osobnego działania.'),
        detail('Program kontynuacji przed uruchomieniem',{program:prepared.program,budget:prepared.budget,
          source_pins:prepared.source_pins,worker_output_contract:prepared.worker_output_contract,worker_control:prepared.worker_control}))]);
      return;
    }
    const verification=verificationControlView(prepared);
    if(verification?.child){
      previewShell.querySelector('summary').textContent='Program weryfikacji i budżet przed uruchomieniem';
      patchBranchView(preview,[el('section',{'data-view-key':'verification-preview',class:'bd-functional-context'},
        el('strong',{},'Weryfikacja zachowanego kandydata'),note('Misja źródłowa: '+verification.parent_id),
        note('Kandydat: '+verification.candidate_digest),
        note('Budżet: '+duration(prepared.budget?.max_seconds)+' · ocena SaaS: '+duration(prepared.budget?.review_seconds)),
        note('Przygotowanie nie uruchamia sprawdzeń ani wysyłki. Uruchomienie programu wymaga osobnego działania.'),
        detail('Program weryfikacji przed uruchomieniem',{program:prepared.program,prompt:prepared.prompt_preview||prepared.prompt||prepared.prompt_text,
          budget:prepared.budget,source_pins:prepared.source_pins,verification_control:prepared.verification_control}))]);
      return;
    }
    previewShell.querySelector('summary').textContent='Prompt, źródła i budżet wejścia';
    const selected=preview.querySelector('details');
    if(!force&&selected&&selected.getAttribute('data-view-key')!=='details:Prompt i przypięty kontekst przed wysłaniem')return;
    const scope=prepared.coverage?.functional_source_selection,pins=list(prepared.source_pins),modelContext=scope?.basis==='MODEL_INTERPRETATION_SOURCE_CONTEXT_V1';
    const summary=scope?el('div',{class:'bd-functional-context','data-view-key':'functional-context'},
      el('strong',{},modelContext?'Kontekst do analizy zadania':scope.basis==='AUTOMATIC_FUNCTIONAL_CONTEXT_V1'?'Automatycznie dobrany kontekst funkcjonalności':scope.basis==='EXPLICIT_PINNED_SOURCE_SET'?'Wybrane źródła funkcjonalności':'Kontekst wybranego artefaktu'),
      modelContext?note('Model otrzyma wybrany artefakt i oryginalne zadanie.'):null,
      note(`${pins.length} plików${scope.bytes!=null?' · '+Math.ceil(scope.bytes/1024)+' KiB':''}. Zakres przypięty przed pierwszym pytaniem do SaaS. Wybór można skorygować przyciskiem „Źródła funkcjonalności”.`),
      el('ul',{},...pins.map(pin=>el('li',{},pin.path))),
      scope.excluded?.length?note(`Pominięto ${scope.excluded.length} sugestii z powodu budżetu kontekstu.`):null,
      detail('Podstawa doboru kontekstu',scope)):null;
    patchBranchView(preview,[summary,prepared.planning_transport?renderPlanningTransport(prepared):null,prepared.coordination?renderCoordination(prepared):null,detail('Prompt i przypięty kontekst przed wysłaniem', prepared.prompt_preview || prepared.prompt || prepared.prompt_text || prepared)].filter(Boolean));
  }
  let scopeSignature=null;
  function renderScope() {
    const pinned = (state.preview || state.mission)?.branch, branch = pinned ? {nodes: list(pinned.nodes), relations: list(pinned.relations), truncated: false} : visibleBranch(frozen), map = root.querySelector('#bd-scope-map'), pane = root.querySelector('#bd-node-detail');
    const signature=pretty(branch);if(signature===scopeSignature)return;scopeSignature=signature;
    map.replaceChildren(note(`${pinned ? pinned.complete_subtree ? 'Przypięte poddrzewo' : 'Przypięty zakres' : 'Widoczny wycinek'}: ${branch.nodes.length} artefaktów · ${branch.relations.length} relacji. Zakres wysyłany do SaaS określa przypięty podgląd promptu.`));
    const nodes = el('div', {class: 'bd-branch-nodes'});
    for (const record of branch.nodes.slice(0, 16)) {
      const node = el('button', {type: 'button', class: 'bd-branch-node' + (record.id === frozen.object_id ? ' bd-branch-root' : ''),
        'data-artifact-id': record.id, onclick: () => {
          state.selectedNode = record.id;
          for (const control of nodes.children) control.setAttribute('aria-pressed', String(control.dataset.artifactId === record.id));
          pane.replaceChildren(el('strong', {}, record.name || record.id), note(record.description || record.kind || 'Artefakt'),
            onReveal ? button('Pokaż na scenie', () => onReveal(record.id), {id: 'bd-reveal-node'}) : null,
            detail('Tożsamość artefaktu', {id: record.id, revision: record.revision, parent_id: record.parent_id, sources: record.sources || [], metadata: record.metadata || {}}));
        }}, el('span', {}, record.name || record.id), el('small', {}, record.kind || 'artefakt'));
      node.setAttribute('aria-pressed', String(record.id === state.selectedNode)); nodes.append(node);
    }
    map.append(nodes);
    if (branch.nodes.length > 16 || branch.truncated) map.append(note('Na diagramie pokazano do 16 artefaktów z odczytanego wycinka. Pełny zakres jest w podglądzie misji.'));
  }
  function renderMission() {
    renderWorkArea();
    const mission = state.mission; if (!mission) {progress.replaceChildren(note('Najpierw rozpisz zadanie lokalnie. Zarys pozostanie widoczny przed uruchomieniem SaaS.')); result.replaceChildren(); syncControls(); return;}
    const stateName = mission.state || mission.status || 'UNKNOWN', url = safeSaaSURL(mission.transport?.native_url || mission.native_url || mission.thread_url || mission.invocation?.native_url), plan = mission.result || mission.plan || mission.development_plan;
    const verification=verificationControlView(mission),worker=workerControlView(mission);
    const steps = worker?.child ? [
      ['context','Zachowany plan i wyniki',Boolean(plan)],['worker','Pozostała praca LOCAL',Boolean(mission.local_worker)],
      ['checks','Sprawdzenia kandydata',mission.review_package?.checks?.syntax==='PASS'],
      ['review','Ocena wyniku SaaS',mission.saas_review?.verdict==='APPROVE'],['write','Zapis i odczyt',stateName==='CHANGES_APPLIED']
    ] : verification?.child ? [
      ['context','Zachowany kandydat',Boolean(verification.candidate_digest)],
      ['checks','Sprawdzenia · składnia '+(verification.checks.syntax||'NOT_RUN')+' · zachowanie '+(verification.checks.behavioral_tests||'NOT_RUN'),verification.checks.syntax==='PASS'&&['PASS','NOT_REQUIRED'].includes(verification.checks.behavioral_tests)],
      ['review','Ocena dowodów SaaS',verification.review_verdict==='APPROVE'],['write','Zapis i odczyt',stateName==='CHANGES_APPLIED']
    ] : [
      ['context', 'Kontekst gałęzi', true], ['thread', 'Wątek SaaS', Boolean(url)],
      ['response', 'Odpowiedź', Boolean(mission.raw_response || mission.response || mission.response_observation?.response || mission.transport?.raw_response || plan)], ['plan', mission.logical_fleet ? 'Plan floty' : mission.execution_mode === 'IMPLEMENT' ? 'Zlecenie workera' : 'Plan rozwoju', Boolean(plan)],
      ...(mission.execution_mode === 'IMPLEMENT' ? [['worker','Worker LOCAL',Boolean(mission.local_worker)],
        ...(mission.verification_contract ? [['checks','Kontrole aplikacji · składnia '+(mission.review_package?.checks?.syntax||'NOT_RUN')+' · zachowanie '+(mission.review_package?.checks?.behavioral_tests||'NOT_RUN'),mission.review_package?.checks?.syntax==='PASS'&&['PASS','NOT_REQUIRED'].includes(mission.review_package?.checks?.behavioral_tests)],['review','Ocena SaaS',mission.saas_review?.verdict === 'APPROVE']] : []),
        ['write','Zapis i odczyt',stateName === 'CHANGES_APPLIED']] : []),
    ];
    const diagram = el('div', {class: 'bd-process'+(mission.logical_fleet?' bd-process-compact':''), 'aria-label': captions[stateName] || stateName});
    for (const [id, title, done] of steps) diagram.append(el('button', {type: 'button', class: 'bd-process-step' + (done ? ' bd-done' : ''),
      'data-step': id, 'aria-label': title + (done ? ' — odczytano' : ' — oczekuje'), onclick: () => {
        preview.replaceChildren(detail(title + ' · stan misji', {mission_id: mission.id, state: stateName, context: mission.context || mission.target,
          native_url: url, invocation: mission.invocation || mission.invocation_id, identities: canonicalTransportIdentity(mission), evidence: mission.evidence, progress: mission.progress, worker_stage: mission.worker_stage, local_worker: mission.local_worker, change_bundle: mission.change_bundle,
          work_roles: mission.work_roles, checks: mission.review_package?.checks, review: mission.saas_review, review_transport: mission.review_transport, response_observation: mission.response_observation}));
      }}, el('span', {}, done ? '✓' : '○'), el('strong', {}, title)));
    const sameMission=progress.getAttribute('data-mission')===mission.id;
    if(!sameMission){progress.replaceChildren();result.replaceChildren();state.fleetSelection=null;progress.setAttribute('data-mission',mission.id);}
    const stagedResult=el('div');
    patchBranchView(progress,[el('div', {class: 'bd-mission-heading'}, el('h3', {}, captions[stateName] || stateName), el('small', {}, mission.id)), el('details',{'data-view-key':'phase-evidence',class:'bd-details bd-phase-evidence'},el('summary',{},'Dowody etapów i tożsamości'),diagram),
      renderSaaSPlanProposal(mission,true),
      renderWorkerControl(mission),renderVerificationControl(mission),
      mission.timeout_diagnosis ? renderTimeoutDiagnosis(mission) : null,
      mission.coordination ? el('details',{'data-view-key':'coordination-shell',class:'bd-details bd-coordination-shell'},el('summary',{},'Potrzeby i pokrycie źródeł · '+coordinationView(mission).needs.length),renderCoordination(mission)) : null,
      mission.logical_fleet ? el('details',{'data-view-key':'fleet-shell',class:'bd-details bd-fleet-shell'},el('summary',{},'Flota · budżet i potwierdzenia'),renderFleet(mission)) : null,
      mission.observations ? renderActivity(mission) : null,
      url ? el('a', {href: url, target: '_blank', rel: 'noopener noreferrer'}, 'Otwórz zapisany wątek SaaS ↗') : note('Adres wątku pojawi się po potwierdzeniu jego utworzenia.'),
      detail('Rozmowa aplikacji i kanoniczna rozmowa ai_platform', canonicalTransportIdentity(mission)),
      mission.last_context_response ? detail('Potwierdzenie kontekstu · odpowiedź i kontrola metadanych',mission.last_context_response) : null,
      uncertain(mission) ? note(mission.state==='OUTLINE_OUTCOME_UNKNOWN'?'Odczyt dotyczy tego samego wywołania lokalnego. Jego wynik wymaga uzgodnienia.':'Wysyłka nie jest ponawiana automatycznie. Odczytaj stan istniejącej misji i wątku.') : null,
      (mission.reason || mission.error) ? (mission.state==='OUTLINE_READY'?detail('Połączenie SaaS · przyczyna',mission.saas_blocker||mission.reason||mission.error):el('p', {class: ['NEEDS_SOURCE','NEEDS_VERIFICATION'].includes(mission.state)?'bd-note':'bd-error'}, typeof (mission.reason || mission.error) === 'string' ? mission.reason || mission.error : pretty(mission.reason || mission.error))) : null].filter(Boolean));
    const unacceptedProposal=renderSaaSPlanProposal(mission);
    if(unacceptedProposal)stagedResult.append(unacceptedProposal);
    if (plan && (completed(mission) || mission.execution_mode === 'IMPLEMENT')) {
      if(typeof plan.summary==='string'&&plan.summary.trim())stagedResult.append(el('section',{'data-view-key':'task-interpretation',class:'bd-task-interpretation','aria-label':'Interpretacja zadania przez SaaS'},
        el('span',{class:'bd-eyebrow'},'Interpretacja zadania'),el('h3',{},plan.title||'Plan rozwoju gałęzi'),note(plan.summary),detail('Oryginalne zadanie przekazane modelowi',mission.description||state.goal)));
      else stagedResult.append(el('h3', {}, plan.title || 'Plan rozwoju gałęzi'), note(plan.objective || mission.description || state.goal));
      const steps = list(plan.steps || plan.tasks);
      if (steps.length) {
        const items = el('div', {class: 'bd-plan-steps'});
        for (let index = 0; index < steps.length; index++) {const step = steps[index];items.append(el('article', {class: 'bd-plan-step'}, el('span', {class: 'bd-step-index'}, index + 1),
          el('div', {}, el('h4', {}, typeof step === 'string' ? step : step.title || step.name || step.id || 'Krok ' + (index + 1)),
            typeof step === 'object' ? note(step.description || step.change || step.action || '') : null,
            typeof step === 'object' && (step.source_refs || step.files || step.paths) ? note(list(step.source_refs || step.files || step.paths).join(' · ')) : null,
            typeof step === 'object' ? detail('Zakres, zależności i sprawdzenie', {target_refs: step.target_refs || [], depends_on: step.depends_on || [], verification: step.verification || []}) : null)));}
        stagedResult.append(items);
      }
      stagedResult.append(detail('Pełny plan i pochodzenie', plan), note(mission.execution_mode === 'IMPLEMENT' ? (mission.verification_contract ? 'SaaS zleca i ocenia pracę. Worker LOCAL proponuje kod. Aplikacja kontroluje zakres i składnię, zapisuje zatwierdzoną zmianę i odczytuje pliki. Kontrola składni nie potwierdza testów zachowania.' : 'Historyczny kontrakt: SaaS zleca, worker proponuje kod, aplikacja kontroluje składnię i zapis. Ta misja nie zawiera oceny wyniku przez SaaS.') : 'Plan modelu jest propozycją rozwoju. Zmiany plików wymagają wykonania przez właściwy kontrakt środowiska.'));
      if (mission.local_worker) stagedResult.append(detail('Worker LOCAL · wynik i potwierdzenie modelu', mission.local_worker));
      if (mission.tasks) stagedResult.append(detail('Plan zadań, zależności i wyniki workerów', mission.tasks));
      if (mission.plan_format?.changes?.length) stagedResult.append(detail('Uzgodnienie formatu odpowiedzi · oryginał zachowany', mission.plan_format));
      if (mission.review_package) stagedResult.append(detail('Kontrole aplikacji · wyniki i ograniczenia', mission.review_package.checks));
      if (mission.behavior_verification) stagedResult.append(detail('Sprawdzenia zachowania · przypadki i zakres',mission.behavior_verification));
      if (mission.terminal_detail) stagedResult.append(detail('Przyczyna zatrzymania · pozostałe błędy i warunek stopu',mission.terminal_detail));
      if (mission.repair_feedback) stagedResult.append(detail('Uwagi przekazane do korekty',mission.repair_feedback));
      if (mission.candidate_history?.length) stagedResult.append(detail('Archiwum odrzuconych propozycji',mission.candidate_history));
      if (mission.saas_review) stagedResult.append(detail('SaaS · ocena pracy workera', mission.saas_review));
      if (list(plan.unknowns).length) stagedResult.append(detail('Otwarte pytania i brakujące dane', plan.unknowns));
      if (!verification?.child && !worker?.scopeLocked && list(plan.changes).length && client.prepareChanges) stagedResult.append(button('Przygotuj zmiany plików', async () => {
        const stamp = epoch, response = await client.prepareChanges(copy(mission)); if (!current(stamp)) return;
        state.mission = copy(unwrap(response)); state.bundle = copy(response.bundle); state.compatibility = null; renderMission(); say('Przygotowano istniejące plany zapisu. Przejrzyj różnice przed wykonaniem.');
      }, {id: 'bd-prepare-changes', disabled: mission.source_writable === false, title: mission.source_writable === false ? 'To źródło nie jest dostępne do bieżących zmian plików.' : 'Przygotuj istniejące plany zapisu z kontrolą źródłowych SHA'}));
    } else if (mission.raw_response || mission.response) stagedResult.append(detail('Odebrana odpowiedź SaaS', mission.raw_response || mission.response));
    if (mission.response_observation?.response) stagedResult.append(detail('Odpowiedź zachowana po wygaśnięciu misji', mission.response_observation.response), note('Odpowiedź odebrana. Limit tej misji minął; odczyt nie uruchamia workera ani zapisu. Nowa misja wymaga osobnego uruchomienia.'));
    if (mission.state==='NEEDS_SOURCE') {
      stagedResult.append(note('Odpowiedź, zakres i braki zostały zachowane. Nowa misja otrzyma wymagane odczyty; jej uruchomienie pozostaje osobnym krokiem.'),button('Dobierz źródła funkcjonalności',discoverSources,{id:'bd-resolve-source-gap',class:'primary',disabled:!client.discoverSources}));
      if(list(mission.coordination?.needs).some(need=>need.kind==='READ_RANGE')&&list(mission.source_pins).length)stagedResult.append(button('Odczytaj i uzupełnij źródła',resolveRequiredSources,{id:'bd-resolve-source-ranges'}));
    }
    const capabilityControl=mission.capability_control;
    if(capabilityControl&&(list(capabilityControl.requirements).length||list(capabilityControl.worker_envelopes).length)){
      const pane=el('section',{'data-view-key':'capability-phases',class:'bd-functional-context','aria-label':'Zdolności według etapu'},
        el('h3',{},'Zdolności i etapy wykonania'),note('Worker przygotowuje kandydat. Dowody odbioru są wymagane przed zapisem.'));
      for(const row of list(capabilityControl.requirements))pane.append(el('article',{'data-view-key':'capability:'+row.requirement_digest,class:'bd-obligation'},
        el('strong',{},(row.phase==='BEFORE_APPLY'?'Przed zapisem':'Przed workerem')+' · '+(row.requirement.capability||'Dowód zachowania')),
        note(row.status+' · '+(row.requirement.predicate||row.requirement.reason)),
        row.construction_proposal?detail('Plan uzupełnienia zdolności',row.construction_proposal):null,
        row.prepare_construction?button('Przygotuj zadanie budowy adaptera',()=>prepareCapability(row),{'data-capability-prepare':row.requirement_digest,disabled:!client.prepareCapability}):null));
      if(list(capabilityControl.worker_envelopes).length)pane.append(detail('Pełne pliki a pojemność wejścia workera',capabilityControl.worker_envelopes));
      stagedResult.append(pane);
    }
    const budgetNeeds=coordinationView(mission).needs;
    const budgetBlocked=budgetNeeds.some(need=>need.kind==='CAPABILITY'&&need.capability==='LOCAL_INPUT_BUDGET_OR_TASK_DECOMPOSITION')||Object.values(mission.worker_input_preflight||{}).some(value=>value.reason==='FLEET_WORKER_INPUT_BUDGET');
    if(mission.state==='NEEDS_CAPABILITY'&&budgetBlocked&&list(mission.source_pins).length&&(mission.planning_strategy||mission.coordination?.planning_strategy||'DEFAULT')==='DEFAULT'){
      stagedResult.append(note('Wymagane zakresy nie mieszczą się razem w wejściu workera. Przygotuj nowy plan mniejszych zadań, zachowując cel i źródła.'),
        button('Przeplanuj mniejsze zadania',()=>prepareSuccessor(successorSourceSelection(mission,null,mission.source_pins),{planningStrategy:'DECOMPOSE_REQUIRED_CONTEXT'}),{id:'bd-replan-context-budget',class:'primary'}));
    }
    if (state.bundle) renderBundle(stagedResult);
    if (!verification?.child && !worker?.scopeLocked && mission.execution_mode === 'IMPLEMENT' && uncertain(mission) && client.reconcileWorker) stagedResult.append(button('Uzgodnij wynik workera', async () => {const stamp=epoch,response=await client.reconcileWorker(copy(mission));if(!current(stamp))return;state.mission=copy(unwrap(response));state.bundle=copy(state.mission.change_bundle||null);renderMission();say(state.mission.reason||'Potwierdzono zapis istniejącej zmiany.',state.mission.state!=='CHANGES_APPLIED');}, {id:'bd-reconcile-worker'}));
    if (!terminal(mission) && !uncertain(mission) && client.cancel) stagedResult.append(button('Zatrzymaj misję', async () => {
      const stamp = epoch, response = await client.cancel(copy(mission)); if (!current(stamp)) return; state.mission = copy(unwrap(response)); renderMission();
    }, {id: 'bd-cancel'}));
    if (terminal(mission)) stagedResult.append(button('Nowy opis rozwoju', () => {state.mission = null; state.preview = null; state.intentId = null; state.bundle = null; state.notifiedApplied = null; state.predecessorId=null;state.planningStrategy='DEFAULT';state.sourceSelection=null;state.sourceDiscovery=null;sourcePanel.replaceChildren();epoch++; renderMission(); goal.readOnly = false; goal.focus();}, {id: 'bd-new-description'}));
    patchBranchView(result,Array.from(stagedResult.childNodes));
    renderPreview(); renderScope(); syncControls();
  }
  function draftMission() {
    const branch=visibleBranch(frozen);
    if(!branch.nodes.length&&frozen?.record?.id)branch.nodes=[copy(frozen.record)];
    return {id:'draft',state:'DRAFT',description:state.goal,branch,source_pins:[],logical_fleet:[],tasks:{}};
  }
  function renderWorkArea() {
    const mission=state.mission||state.preview||draftMission(),stages=missionStageModel(mission),scene=fleetSceneModel(mission);
    const selected=scene.nodes.find(node=>node.id===state.fleetSelection)||scene.edges.find(edge=>edge.id===state.fleetSelection);
    const inspector=el('div',{'data-view-key':'scene-inspector',class:'bd-scene-inspector'},selected?detail(selected.name||'Relacja · '+selected.kind,selected.data||selected):note('Wybierz bryłę lub relację, aby odczytać jej rolę i aktualny stan.'));
    patchBranchView(sceneHost,[el('div',{'data-view-key':'scene-heading',class:'bd-scene-heading'},el('strong',{},'Przestrzeń operacyjna'),el('span',{},`${scene.nodes.filter(n=>n.kind==='ARTIFACT').length} artefaktów · ${scene.nodes.filter(n=>n.kind==='DRONE').length} ról · ${scene.nodes.filter(n=>n.kind==='WORKER').length} wywołań`)),renderFleet3D(mission),inspector]);
    const verification=verificationControlView(mission),worker=workerControlView(mission);
    const coordinated=coordinationView(mission).nextStep,verificationApplies=verification&&(verification.child||verification.canPrepare||mission.state==='NEEDS_VERIFICATION');
    const outlineStage=!worker?.child&&!verification?.child&&['LOCAL_OUTLINE_RUNNING','OUTLINE_REPAIR_READY','OUTLINE_OUTCOME_UNKNOWN','OUTLINE_BLOCKED'].includes(mission.state);
    const next=outlineStage?outlineStateMessage(mission):terminal(mission)||coordinationStates.has(mission.state)?coordinated||captions[mission.state]||'Odczytaj wynik.':
      verificationApplies?coordinated||'Odczytaj dowody weryfikacji.':worker?.nextStep?worker.nextStep:
      mission.state==='OUTLINE_READY'?outlineReadyMessage(mission):['LOCAL_OUTLINE_RUNNING','OUTLINE_REPAIR_READY','OUTLINE_OUTCOME_UNKNOWN','OUTLINE_BLOCKED'].includes(mission.state)?outlineStateMessage(mission):
      worker?.child?coordinated||'Odczytuj postęp bieżącego etapu kontynuacji.':uncertain(mission)?'Odczytaj wynik tego samego żądania.':
      mission.state==='PREPARED'||mission.state==='DRAFT'?'Rozpisz zadanie lokalnie.':'Działanie trwa w tle. Odczytuj postęp.';
    const controls=stages.map((stage,index)=>el('button',{type:'button','data-view-key':'rail:'+stage.id,'data-stage':stage.id,class:'bd-stage bd-stage-'+stage.state.toLowerCase(),'aria-current':stage.state==='RUNNING'||stage.state==='READY'?'step':undefined,onclick:()=>{
      state.stageSelection=stage.id;if(stage.id==='outline'){outlineHost.querySelector('details')?.setAttribute('open','');outlineHost.scrollIntoView?.({block:'nearest'});}
      else if(stage.id==='verify'||stage.id==='plan'||stage.id==='worker'||stage.id==='review'||stage.id==='write'){resultShell.open=true;resultShell.scrollIntoView?.({block:'nearest'});}
    }},el('span',{class:'bd-stage-index'},stage.state==='DONE'?'✓':index+1),el('span',{},el('strong',{},stage.label),el('small',{},stage.provider+' · '+({DONE:'odczytano',RUNNING:'w toku',READY:'następny krok',UNKNOWN:'wynik niepewny',STOPPED:'zatrzymano',WAITING:'oczekuje'}[stage.state]||stage.state)))));
    patchBranchView(stageRail,[el('div',{'data-view-key':'next-action',class:'bd-next-action'},el('span',{class:'bd-eyebrow'},'Następny krok'),el('strong',{},next)),el('nav',{'data-view-key':'stage-list','aria-label':'Przebieg misji'},...controls)]);
    if(worker?.child){
      patchBranchView(outlineHost,[el('div',{'data-view-key':'worker-continuation-heading',class:'bd-outline-heading'},
        el('span',{class:'bd-eyebrow'},'ZACHOWANY PLAN I WYNIKI'),el('h3',{},'Kontynuacja workera')),
        note('Program wykonuje pozostałą pracę LOCAL, sprawdzenia, ocenę SaaS oraz zapis i odczyt.'),
        note('Misja źródłowa: '+worker.parent_id),note('Nowy zarys i ponowne planowanie SaaS nie są częścią tej kontynuacji.')]);
      return;
    }
    if(verification?.child){
      patchBranchView(outlineHost,[el('div',{'data-view-key':'verification-heading',class:'bd-outline-heading'},
        el('span',{class:'bd-eyebrow'},'ZACHOWANY KANDYDAT'),el('h3',{},'Program weryfikacji')),
        note('Sprawdzenie, ocena dowodów, zapis i odczyt dotyczą dokładnie zachowanej propozycji.'),
        note('Misja źródłowa: '+verification.parent_id),note('Kandydat: '+verification.candidate_digest),
        note('Składnia: '+(verification.checks.syntax||'NOT_RUN')+' · zachowanie: '+(verification.checks.behavioral_tests||'NOT_RUN'))]);
      return;
    }
    const outline=mission.task_outline?.proposal;
    if(outline){
      const hypotheses=outlineHypothesesView(mission);
      const sourceNeeds=list(mission.task_outline.normalized_needs||outline.needs);
      const items=el('ol',{class:'bd-outline-steps'},...list(outline.steps).map(step=>el('li',{'data-view-key':'outline-step:'+step.id},el('strong',{},step.description||step.title||step.id),list(step.source_refs).length?el('small',{},step.source_refs.join(' · ')):null)));
      patchBranchView(outlineHost,[el('div',{'data-view-key':'outline-heading',class:'bd-outline-heading'},el('span',{class:'bd-eyebrow'},'LOCAL · zarys zadania'),el('h3',{},outline.title||'Rozpisane zadanie')),
        mission.subject_profile?el('p',{'data-view-key':'outline-subject',class:'bd-note'},'Obiekt: '+String(mission.subject_profile.name||mission.subject_profile.reference?.id||'')+' · '+String(mission.subject_profile.kind||'')):null,
        el('p',{'data-view-key':'outline-advisory-scope',class:'bd-note'},'Zarys LOCAL zawiera hipotezy. Wymagania wykonania określa przyjęty plan SaaS.'),note(outline.summary||''),items,
        mission.interpretation_contract&&list(outline.unknowns).length?el('section',{'data-view-key':'outline-design-notes'},
          el('strong',{},'Założenia i kwestie do oceny SaaS'),...outline.unknowns.map(text=>note(String(text)))):null,
        list(mission.task_outline?.interpretation_evidence?.annotations).length?detail('Dodatkowe uwagi modelu',mission.task_outline.interpretation_evidence.annotations):null,
        renderOutlineFindings(mission),
        hypotheses.length?el('ul',{'data-view-key':'outline-hypotheses',class:'bd-outline-needs'},...hypotheses.slice(0,4).map(row=>el('li',{'data-view-key':'outline-hypothesis:'+row.index,'data-hypothesis-status':row.status},
          el('strong',{},row.caption+' · '+row.target),row.explanation?note(row.explanation):null))):null,
        renderOutlineControl(mission),sourceNeeds.some(need=>['INPUT_FILE','READ_RANGE'].includes(need.kind))&&mission.state==='OUTLINE_READY'?button('Przejrzyj potrzebne źródła',discoverSources,{id:'bd-outline-sources',disabled:!client.discoverSources}):null,
        detail('Zarys, potrzeby i pochodzenie',mission.task_outline)].filter(Boolean));
    }else {
      const failed=mission.state==='OUTLINE_BLOCKED',unknown=mission.state==='OUTLINE_OUTCOME_UNKNOWN';
      const needs=coordinationView(mission).needs;
      patchBranchView(outlineHost,[el('div',{'data-view-key':'outline-heading',class:'bd-outline-heading'},el('span',{class:'bd-eyebrow'},'LOCAL · zarys zadania'),
        el('strong',{},failed?'Zarys nie został przyjęty':unknown?'Zakończenie wywołania nie jest potwierdzone':mission.state==='OUTLINE_REPAIR_READY'?'Korekta zarysu czeka na kontynuację':mission.state==='LOCAL_OUTLINE_RUNNING'?'Model analizuje oryginalne zadanie…':'Najpierw rozpisanie zadania')),
        note(['LOCAL_OUTLINE_RUNNING','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN','OUTLINE_REPAIR_READY'].includes(mission.state)?outlineStateMessage(mission):'Zarys lokalny pozostanie tutaj. Flotę SaaS uruchomisz osobno po jego odczycie.'),
        renderOutlineControl(mission),
        needs.length?el('ul',{class:'bd-outline-needs'},...needs.slice(0,4).map(need=>el('li',{},(needCaptions[need.kind]||need.kind)+' · '+(need.path||need.capability||need.reason||'')))):null,
        failed||unknown?detail('Lokalny zarys · przyczyna i potwierdzenia',{reason:mission.reason,needs,outline_failure:mission.outline_failure,outline_attempt:mission.outline_attempt}):null].filter(Boolean));
    }
  }
  function renderWorkerControl(mission) {
    const control=workerControlView(mission);
    if(!control?.showPanel)return null;
    const names={READY:'Program przygotowany',RUNNING:'Worker pracuje',WAITING_READBACK:'Potrzebny dokładny odczyt',KNOWN_REJECTED:'Propozycja odrzucona',OUTPUT_LIMIT:'Osiągnięto limit wyjścia',BLOCKED:'Wymaga sprawdzenia',COMPLETE:'Zakończono'};
    const count=value=>typeof value==='number'&&Number.isFinite(value)&&value>=0?String(value):'brak pomiaru';
    const contract=control.output_contract||control.contract||mission.worker_output_contract||mission.local_inference_contract||{};
    const tokens=contract.max_output_tokens??contract.max_tokens??mission.local_inference_contract?.max_output_tokens;
    const effort=contract.reasoning_effort||mission.local_inference_contract?.reasoning_effort;
    return el('section',{'data-view-key':'worker-output-control',class:'bd-coordination bd-worker-output-control','aria-label':'Wyjście i kontynuacja workera'},
      el('div',{class:'bd-coordination-heading'},el('strong',{},'Wyjście workera LOCAL'),el('span',{},names[control.status]||control.status||'Odczyt wyniku')),
      control.child?button('Misja źródłowa · '+control.parent_id,()=>openMission(control.parent_id),{'data-view-key':'worker-parent',id:'bd-worker-parent'}):null,
      note('Runda kandydata: '+count(control.candidateRound)+' · próby LOCAL w tej rundzie: '+count(control.currentAttempts)+
        ' · potwierdzone próby z wcześniejszych rund: '+count(control.historicalAttempts)),
      tokens!==undefined||effort?note('Kontrakt wywołania: do '+count(tokens)+' tokenów odpowiedzi'+(effort?' · effort '+effort:'')):null,
      contract.max_frames!==undefined?note('Budżet zadania: do '+count(contract.max_frames)+' jednostek · do '+count(contract.max_attempts_per_frame)+' prób jednostki. Czas całego zadania pozostaje ograniczony.'):null,
      ...control.tasks.map((task,index)=>{
        const capacity=task.local_capacity||{},usage=task.usage||{},outcome=task.outcome||'NOT_OBSERVED';
        const classification=outcome==='TRUNCATED'?'Znany wynik · ucięta odpowiedź':outcome==='COMPLETED'?'Inferencja zakończona':
          ['OUTCOME_UNKNOWN','UNKNOWN','IN_PROGRESS','NOT_FOUND'].includes(outcome)?'Wynik niepotwierdzony':outcome;
        return el('article',{'data-view-key':'worker-output-task:'+(task.id||index),class:'bd-obligation'},
          el('strong',{},(task.id||'Zadanie '+(index+1))+' · '+(task.state||'UNKNOWN')+' · '+classification),
          note('Jednostki przyjęte: '+count(task.frames_complete)+' / '+count(task.frame_limit)+' · próby: '+count(task.attempt_count)+' · limit prób jednostki: '+count(task.attempt_limit)),
          task.finish_reason?note('Zakończenie providera: '+task.finish_reason):null,
          task.local_capacity?note('Kontekst: '+count(capacity.context_tokens)+' · wejście: '+count(capacity.input_tokens)+' · rezerwa: '+count(capacity.reserve_tokens)+' tokenów'):null,
          task.local_capacity?note('Odpowiedź żądana / dopuszczona: '+count(capacity.requested_output_tokens)+' / '+count(capacity.effective_output_tokens)+' tokenów'):null,
          task.usage?note('Zużycie providera: '+count(usage.completion_tokens)+' tokenów wygenerowanych · łącznie '+count(usage.total_tokens)):null,
          task.final_text_characters!==undefined&&task.final_text_characters!==null?note('Tekst końcowy: '+count(task.final_text_characters)+' znaków'):null,
          task.invocation_id?note('Wywołanie: '+task.invocation_id):null,
          task.reason?note(task.reason):null);
      }),
      control.nextStep?note(control.nextStep):null,control.reason?note('Przyczyna: '+control.reason):null,
      note('Przyjęta jednostka jest propozycją kodu. Sprawdzenia, ocena SaaS i zapis są osobnymi etapami.'),
      control.canPrepare?note('„Przygotuj kontynuację workera” zachowa plan i wyniki. Nowy program uruchomisz osobno.'):null,
      control.canReadback&&client.readWorkerOutput?button('Odczytaj wynik workera',readWorkerOutput,{id:'bd-worker-output-readback'}):null,
      control.canReconcile&&client.reconcileWorker?button('Odczytaj potwierdzenia zapisu',reconcileWorkerContinuation,{id:'bd-worker-write-readback'}):null,
      detail('Wyjście workera · tożsamości i pomiary',control));
  }
  function renderVerificationControl(mission) {
    const control=verificationControlView(mission);
    if(!control||(!control.child&&!control.canPrepare&&mission.state!=='NEEDS_VERIFICATION'&&!list(mission.candidate_changes).length))return null;
    const statusNames={WAITING_EVIDENCE:'Potrzebny dowód',READY:'Program przygotowany',RUNNING:'Sprawdzenie w toku',BLOCKED:'Wymaga sprawdzenia',COMPLETE:'Zakończono',EXPIRED:'Budżet programu upłynął',PARENT_CHANGED:'Zmienił się materiał źródłowy'};
    return el('section',{'data-view-key':'verification-control',class:'bd-coordination bd-verification-control','aria-label':'Weryfikacja zachowanego kandydata'},
      el('div',{class:'bd-coordination-heading'},el('strong',{},'Weryfikacja zachowanego kandydata'),el('span',{},statusNames[control.status]||control.status||'Odczyt dowodów')),
      note('Kandydat: '+(control.candidate_digest||'brak tożsamości')+' · pakiet: '+(control.bundle_digest||'brak tożsamości')),
      control.child?button('Misja źródłowa · '+control.parent_id,()=>openMission(control.parent_id),{'data-view-key':'verification-parent',id:'bd-verification-parent'}):null,
      control.parent_observation?.lifecycle_changed?note('Misja źródłowa wygasła; kandydat i zakres są niezmienione. Recenzja zachowuje rewizję '+control.parent_observation.saved_revision+'.'):null,
      control.canRenew?button('Przygotuj nowy program recenzji',()=>prepareVerification(true),{id:'bd-verification-renew'}):null,
      control.checker_preparation?renderCheckerPreparation(mission,control.checker_preparation):null,
      control.repair_preparation?.can_prepare?button('Przygotuj poprawkę na podstawie testów',()=>prepareSuccessor(successorSourceSelection(mission,null,mission.source_pins),{planningStrategy:'DECOMPOSE_REQUIRED_CONTEXT'}),{id:'bd-prepare-cad-repair'}):null,
      control.last_provider_failure?note('Ostatnia próba przygotowania połączenia'+(control.last_provider_failure.observed_at?' · '+control.last_provider_failure.observed_at:'')+': '+control.last_provider_failure.reason):null,
      el('p',{'data-view-key':'verification-observed-checks'},el('strong',{},'Wykonane sprawdzenia: '),
        'składnia '+(control.checks.syntax||'NOT_RUN')+' · zachowanie '+(control.checks.behavioral_tests||'NOT_RUN')+' · recenzja '+(control.review_verdict||'NOT_RUN')),
      list(control.behavior_cases).length?el('details',{'data-view-key':'verification-browser-cases'},
        el('summary',{},'Przypadki testowe · '+control.behavior_cases.filter(c=>c.status==='PASS').length+' / '+control.behavior_cases.length+' poprawnych'),
        ...control.behavior_cases.map(row=>el('p',{'data-view-key':'verification-case:'+row.case},
          el('strong',{},row.status+' · '+row.case),row.reason?' · '+row.reason:'',row.observed?detail('Pomiar · '+row.case,row.observed):null))):null,
      ...['syntax','behavioral_tests'].filter(name=>control.check_evidence[name]&&typeof control.check_evidence[name]==='object').map(name=>{
        const check=control.check_evidence[name],provider=typeof check.provider==='string'?check.provider:check.provider?.id||check.provider?.policy;
        return note((name==='syntax'?'Składnia':'Zachowanie')+': '+(check.status||'NOT_RUN')+(provider?' · wykonawca: '+provider:'')+(check.qualification?' · '+check.qualification:''));
      }),
      control.missing.length?el('div',{'data-view-key':'verification-requirements',class:'bd-obligations'},...control.missing.map((row,index)=>{
        const provider=typeof row.provider==='string'?row.provider:row.provider?.policy||row.provider?.id;
        return el('article',{'data-view-key':'verification-need:'+(row.need_id||index),class:'bd-obligation'},
          el('strong',{},row.capability||row.need_id||'Wymagany dowód'),note(row.predicate||'Odczytaj pełne wymaganie w dowodach misji.'),
          note('Stan: '+(row.status||'UNAVAILABLE')+' · wykonawca: '+(provider||'brak wskazanego wykonawcy')+(row.binding_status?' · powiązanie: '+row.binding_status:'')),
          row.qualification?note(row.qualification):null);
      })):note('Nie wskazano otwartych wymagań w odczytanej projekcji.'),
      control.unverified.length?el('div',{'data-view-key':'verification-review-gaps'},el('strong',{},'Wskazania recenzenta'),
        el('ul',{},...control.unverified.map((value,index)=>el('li',{'data-view-key':'verification-review-gap:'+index},typeof value==='string'?value:pretty(value))))):null,
      control.next_step?note(control.next_step):null,
      control.reason?note('Przyczyna: '+control.reason):null,
      control.canPrepare?note(control.continuation_kind==='SAVED_CANDIDATE_UNSENT_REVIEW_V1'?'„Dokończ recenzję kandydata” przygotuje osobny program z zachowanym kodem. Planowanie i LOCAL nie będą powtarzane. Braki dowodów pozostają widoczne i blokują zapis.':'„Sprawdź zachowanego kandydata” przygotuje osobny program z podglądem i budżetem. Uruchomisz go osobno.'):null,
      control.child&&control.canStart?note('Przejrzyj program i budżet, następnie wybierz „Uruchom weryfikację”.'):null,
      control.canReconcile&&client.reconcileWorker?button('Odczytaj potwierdzenia zapisu',reconcileVerification,{id:'bd-verification-readback'}):null,
      detail('Tożsamość kandydata i kontrola weryfikacji',control));
  }
  function renderCheckerPreparation(mission,offer) {
    state.checkerSelections ||= {};
    const key=mission.id+':'+offer.provider_digest;
    const saved=state.checkerSelections[key] ||= {need_ids:offer.obligations.map(n=>n.need_id),width_ratio:''};
    const ratio=el('input',{type:'number',min:'.25',max:'8',step:'any',value:saved.width_ratio,id:'bd-checker-width-ratio','data-view-key':'checker-width-ratio'});
    ratio.addEventListener('input',()=>saved.width_ratio=ratio.value);
    const choices=offer.obligations.map(need=>{
      const input=el('input',{type:'checkbox',checked:saved.need_ids.includes(need.need_id),'data-view-key':'checker-need:'+need.need_id});
      input.addEventListener('change',()=>{saved.need_ids=saved.need_ids.filter(id=>id!==need.need_id);if(input.checked)saved.need_ids.push(need.need_id);});
      return el('label',{'data-view-key':'checker-choice:'+need.need_id},input,need.predicate||need.capability||need.reason);
    });
    return el('fieldset',{'data-view-key':'checker-preparation'},el('legend',{},'Test układu CAD · ukryty renderer'),
      note('Mierzy CSS i testuje trzy przypięte pliki manipulatora w izolowanym rendererze na kontrolowanym modelu. Historia undo jest testowa. Pełny backend i dowolne testy generowane pozostają poza zakresem; recenzent oceni zgodność z wybranymi wymaganiami.'),
      el('label',{htmlFor:'bd-checker-width-ratio'},'Oczekiwana proporcja szerokości (np. 2; puste = sam pomiar)'),ratio,
      el('div',{},...choices),
      button('Przygotuj program testów CAD',()=>{
        const value=saved.width_ratio.trim(),width_ratio=value===''?null:Number(value);
        if(!saved.need_ids.length||width_ratio!==null&&(!Number.isFinite(width_ratio)||width_ratio<.25||width_ratio>8))throw Error('Wybierz wymaganie i prawidłową proporcję od 0,25 do 8.');
        return prepareVerification(false,{provider_digest:offer.provider_digest,need_ids:[...saved.need_ids].sort(),specification:{provider:offer.provider.id,width_ratio}});
      },{id:'bd-prepare-cad-checker'}),note('Przygotowanie zachowa kandydata. Testy uruchomisz osobno przyciskiem „Uruchom weryfikację”.'));
  }
  function renderOutlineFindings(mission) {
    const findings=list(mission.task_outline?.semantic_findings).filter(row=>row&&typeof row==='object');
    if(!findings.length)return null;
    return el('section',{'data-view-key':'outline-semantic-findings',class:'bd-outline-findings','aria-label':'Uwagi zarysu LOCAL do oceny'},
      el('strong',{},'Uwagi zarysu LOCAL · do oceny SaaS'),
      note('Wskazania modelu pozostają propozycją; nie potwierdzają dostępności zdolności ani uprawnień.'),
      el('ul',{},...findings.slice(0,8).map((row,index)=>el('li',{'data-view-key':'outline-finding:'+(row.path||row.index||index)+':'+(row.code||'')},
        el('strong',{},row.path||row.code||'Wskazanie '+(index+1)),
        typeof row.message==='string'?el('span',{},' · '+row.message):null))),
      detail('Uwagi semantyczne zarysu · pochodzenie',findings));
  }
  function renderSaaSPlanProposal(mission,compact=false) {
    const value=saasPlanProposalView(mission);
    if(!value)return null;
    const proposal=value.effectiveProposal||value.proposal;
    return el('section',{'data-view-key':compact?'saas-plan-proposal-status':'saas-plan-proposal',class:'bd-task-interpretation','aria-label':'Stan propozycji planu SaaS'},
      el('strong',{},value.title),note('Propozycja nie uruchamia workerów ani zapisu. Zarys LOCAL pozostaje odrębną hipotezą.'),
      value.reason?el('p',{class:'bd-error'},typeof value.reason==='string'?value.reason:pretty(value.reason)):null,
      !compact&&proposal.title?el('h3',{},proposal.title):null,
      !compact&&proposal.summary?note(proposal.summary):null,
      !compact?detail('Oryginalna propozycja SaaS · nieprzyjęta',value.proposal):null,
      value.diagnostic?note('Walidacja: '+value.diagnostic.field_path+(value.diagnostic.unexpected_fields?.length?' · niedozwolone pola: '+value.diagnostic.unexpected_fields.join(', '):'')):null,
      value.diagnostic?detail('Szczegóły kontraktu',value.diagnostic):null,
      !compact&&value.effectiveProposal?detail('Projekcja propozycji SaaS · przed przyjęciem',value.effectiveProposal):null,
      !compact&&value.format?detail('Uzgodnienie formatu · bez dopuszczenia wykonania',value.format):null);
  }
  function renderOutlineControl(mission) {
    if(!mission.outline_control)return null;
    const control=outlineControlView(mission),readback=control.readback||{},count=Number.isInteger(control.attempt_count)?control.attempt_count:'—',maximum=Number.isInteger(control.max_attempts)?control.max_attempts:'—';
    const diagnostic=control.diagnostic||{},attempts=control.attempt_diagnostics.filter(row=>row&&typeof row==='object');
    const deadlineUnix=mission.outline_deadline_unix??mission.deadline_unix,deadline=Number.isFinite(deadlineUnix)?new Date(deadlineUnix*1000).toLocaleTimeString('pl-PL'):null;
    const invocation=readback.invocation_id||mission.outline_attempt?.id;
    return el('section',{'data-view-key':'outline-control',class:'bd-outline-control','aria-label':'Próby, budżet i odczyt zarysu LOCAL'},
      el('strong',{},`Próba ${count}/${maximum}${Number.isInteger(control.remaining)?' · pozostało '+control.remaining:''}`),
      note([mission.budget?.max_seconds?'Budżet misji '+duration(mission.budget.max_seconds):'',deadline?'Wspólny termin '+deadline:''].filter(Boolean).join(' · ')),
      Number.isInteger(control.maximum_total_output_tokens)?note('Budżet wyjścia LOCAL '+control.maximum_total_output_tokens+' tokenów'+(list(control.token_schedule).length?' · próby '+control.token_schedule.join(' + '):'')):null,
      typeof control.progress==='string'?note(control.progress):null,
      typeof control.reason==='string'&&control.reason?el('p',{'data-view-key':'outline-reason',class:'bd-outline-cause'},control.reason):null,
      typeof diagnostic.validation_reason==='string'&&diagnostic.validation_reason?el('div',{'data-view-key':'outline-validation-diagnostic',class:'bd-outline-diagnostic','aria-label':'Dokładna przyczyna odrzucenia zarysu'},
        el('strong',{},'Dokładna przyczyna odrzucenia'),el('p',{},diagnostic.validation_reason),
        list(diagnostic.validation_issues).length?el('ul',{'data-view-key':'outline-port-issues'},
          ...diagnostic.validation_issues.map((issue,index)=>el('li',{'data-view-key':'outline-port-issue:'+index},
            String(issue.field_path||'outline')+' · '+String(issue.code||'PORT_INVALID')+
            (issue.expected_type?' · wymagane '+issue.expected_type:'')+(issue.received_type?' · otrzymano '+issue.received_type:'')))):null,
        diagnostic.attempt_id?el('small',{},'Próba '+(diagnostic.attempt_ordinal??count)+' · '+diagnostic.attempt_id):null):null,
      invocation?el('small',{class:'bd-outline-invocation'},'Wywołanie '+invocation):null,
      attempts.length?el('ol',{'data-view-key':'outline-attempt-diagnostics',class:'bd-outline-attempts','aria-label':'Wyniki poszczególnych prób LOCAL'},
        ...attempts.map((row,index)=>el('li',{'data-view-key':'outline-attempt:'+(row.attempt_id||row.attempt_ordinal||index)},
          el('strong',{},'Próba '+(row.attempt_ordinal??index+1)),
          typeof row.reason==='string'&&row.reason?el('span',{},' · '+row.reason):null,
          typeof row.validation_reason==='string'&&row.validation_reason?el('p',{},row.validation_reason):null,
          row.attempt_id?el('small',{},row.attempt_id):null))):null,
      detail('Zarys LOCAL · próby, budżet i tożsamość',control));
  }
  function renderCoordination(mission) {
    const {coordination:c,needs,defer,nextStep,stopped}=coordinationView(mission);
    const panel=el('section',{'data-view-key':'coordination',class:'bd-coordination'+(stopped?' bd-coordination-stopped':''),'aria-label':'Koordynacja celu, źródeł i wykonania'});
    const generation=c.generation??1,rootId=c.lineage_root||mission.id;
    panel.append(el('div',{class:'bd-coordination-heading'},el('strong',{},'Koordynacja zadania'),
      el('small',{},`Generacja ${generation}${c.predecessor_id?' · kontynuacja':''} · ${needs.length} otwartych potrzeb`)));
    const counts=new Map();for(const need of needs)counts.set(need.kind,(counts.get(need.kind)||0)+1);
    if(counts.size)panel.append(el('div',{class:'bd-need-kinds'},...Array.from(counts,([kind,count])=>el('span',{'data-need-kind':kind},`${needCaptions[kind]||kind}: ${count}`))));
    if(needs.length){
      const rows=el('div',{class:'bd-obligations'});
      needs.forEach((need,index)=>{
        const range=need.start_line?`wiersze ${need.start_line}${need.end_line?'–'+need.end_line:''}`:'';
        const location=[need.path,need.symbol,range].filter(Boolean).join(' · ');
        rows.append(el('details',{class:'bd-obligation','data-view-key':'obligation:'+(need.id||[need.kind,need.path,need.symbol,need.start_line,need.end_line,index].join(':'))},
          el('summary',{},el('span',{class:'bd-need-mark'},need.kind==='READ_RANGE'?'↔':need.kind==='INPUT_FILE'?'+':'◇'),el('span',{},el('strong',{},needCaptions[need.kind]||need.kind),location?el('small',{},location):null)),
          note(need.reason||need.description||'Odczytaj szczegóły potrzeby.'),
          need.next_step?note(typeof need.next_step==='string'?need.next_step:pretty(need.next_step)):null,
          el('pre',{},pretty(need))));
      });panel.append(rows);
    }
    const coverage=list(c.read_coverage);
    if(coverage.length){
      const rangeList=el('div',{class:'bd-coverage-list'});
      for(const row of coverage)rangeList.append(el('p',{'data-view-key':'coverage:'+row.path},el('strong',{},row.path),
        el('span',{},list(row.ranges).map(range=>range[0]===range[1]?'L'+range[0]:'L'+range[0]+'–'+range[1]).join(' · ')||'brak zakresów')));
      panel.append(el('details',{'data-view-key':'read-coverage',class:'bd-details bd-read-coverage'},el('summary',{},'Udostępnione zakresy · '+coverage.length+' plików'),rangeList));
    }
    if(nextStep)panel.append(el('p',{class:'bd-coordination-next'},el('strong',{},'Następny krok: '),typeof nextStep==='string'?nextStep:pretty(nextStep)));
    const preflights=Object.entries(mission.worker_input_preflight||{});
    if(preflights.length)panel.append(el('div',{class:'bd-input-preflight'},...preflights.map(([id,value])=>{
      const characters=value.characters??value.prompt_characters??value.rendered_characters??value.metrics?.characters;
      const limit=value.limit??value.max_characters??value.max_prompt_characters??value.metrics?.limit_characters??value.metrics?.max_characters;
      return el('details',{'data-view-key':'input:'+id,class:'bd-input-task'},el('summary',{},el('strong',{},id+' · '+(value.status||'Odczyt budżetu')),
        characters!=null?el('small',{},`${characters}${limit!=null?' / '+limit:''} znaków pełnego promptu`):null),el('pre',{},pretty(value)));
    })));
    if(mission.completion_evidence){
      const proof=mission.completion_evidence;
      panel.append(el('div',{class:'bd-completion-evidence'},
        el('span',{},'Zapis i odczyt: '+(proof.source_change||'NOT_RUN')),
        el('span',{},'Testy zachowania: '+(proof.behavioral_tests||'NOT_RUN')),
        el('span',{},'Cel: '+(proof.goal_verified===true?'zweryfikowano':'brak pełnego dowodu')),
        detail('Dowody i zakres ukończenia',proof)));
    }
    panel.append(detail('Pamięć celu i pokrycie źródeł',{lineage_root:rootId,predecessor_id:c.predecessor_id,generation:c.generation,
      fingerprint:c.fingerprint,planning_strategy:mission.planning_strategy||c.planning_strategy,read_coverage:c.read_coverage,source_requirements:c.source_requirements,needs,
      local_input_contract:mission.planning_data?.local_input_contract,defer:Object.keys(defer).length?defer:undefined,
      completion_qualification:mission.completion_qualification}));
    panel.append(el('small',{class:'bd-coordination-qualification'},'Pokrycie oznacza udostępnione zakresy przypiętych plików. Odpowiedź modelu nie potwierdza testu ani wykonania; nowa generacja wymaga nowego uruchomienia.'));
    return panel;
  }
  function renderPlanningTransport(mission) {
    const forecast=mission.planning_transport;
    if(!forecast||typeof forecast!=='object')return null;
    const count=value=>Number.isInteger(value)&&value>=0?value:'—';
    const calls=count(forecast.total_calls),packets=count(forecast.context_packet_count);
    const turnWord=calls===1?'tura':calls%10>=2&&calls%10<=4&&(calls%100<12||calls%100>14)?'tury':'tur';
    const turns=`${calls} ${turnWord}`;
    return el('div',{'data-view-key':'planning-transport',class:'bd-planning-transport','aria-label':'Prognoza tur planowania przed wysłaniem'},
      el('strong',{},`Prognoza planowania: ${turns} · pakiety kontekstu: ${packets}`),
      el('small',{},`Pliki: ${count(forecast.source_file_count)} · źródła: ${count(forecast.source_bytes)} B · dane: ${count(forecast.data_characters)} znaków`),
      el('small',{class:'bd-planning-qualification'},'Liczba wywołań obliczona przed wysłaniem. Wykonanie i czas są mierzone osobno.'),
      detail('Planowanie · wyliczenie liczby tur',forecast));
  }
  function renderTimeoutDiagnosis(mission) {
    const diagnosis=mission.timeout_diagnosis;
    if(!diagnosis||typeof diagnosis!=='object')return null;
    return el('section',{'data-view-key':'timeout-diagnosis',class:'bd-timeout-diagnosis','aria-label':'Wyjaśnienie przekroczenia czasu'},
      el('strong',{},'Przyczyna zatrzymania w czasie'),
      typeof diagnosis.message==='string'?el('p',{},diagnosis.message):null,
      detail('Przekroczenie czasu · diagnoza',diagnosis));
  }
  function renderFleet(mission) {
    const b=mission.budget_observation||{}, remaining=Math.max(0,Number(b.remaining_seconds||0));
    const stopped=terminal(mission), reason=mission.terminal_detail?.code||mission.reason;
    const transport=stopped ? `Stan: ${captions[mission.state||mission.status]||mission.state||mission.status}${reason?' · przyczyna: '+reason:''}` : b.response_relay?.turn_status==='COMPLETED'?'Odpowiedź SaaS gotowa · odbiór przez broker: '+b.response_relay.status+(b.response_relay.last_failure?.code?' · przyczyna: '+b.response_relay.last_failure.code:''):b.response_relay?.status==='RECONCILIATION_BLOCKED'?'Odbiór odpowiedzi zablokowany: '+(b.response_relay.error||'sprawdź diagnostykę'):b.transport_phase==='WAITING_TRANSPORT'?'Transport: oczekiwanie na wysłanie':b.transport_phase==='WAITING_RESPONSE'?'SaaS: oczekiwanie na odpowiedź':'Etap: '+(b.stage||'—');
    const panel=el('section',{'data-view-key':'fleet',class:'bd-fleet','aria-label':'Flota logiczna i budżet misji'});
    panel.append(el('div',{class:'bd-fleet-top'},el('strong',{},'Flota logiczna'),
      el('span',{},`Runda ${b.candidate_round||1}/${b.round_limit||1} · testy ${b.behavioral_tests||'NOT_RUN'} · ${b.tasks_proposed||0}/${Object.keys(mission.tasks||{}).length||b.task_limit||0} zadań · ${stopped?(completed(mission)?'zakończono':'zatrzymano'):'budżet '+Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0')}`)),
      el('div',{class:'bd-fleet-budget'},`${transport}${stopped?'':` · pakiet ${b.packet_index||0}/${b.packet_count||0}`} · wywołania ${b.calls_admitted||0}${stopped?'':` · równolegle ≤ ${b.worker_parallel_limit||1}`}`));
    if(mission.planning_transport)panel.append(renderPlanningTransport(mission));
    const graph=el('div',{class:'bd-fleet-grid'}), inspector=el('div',{class:'bd-fleet-inspector'});
    for(const original of mission.logical_fleet){
      const drone={...original,state:outlineRoleState(mission,original)},active=['AWAITING_SAAS','INFERENCE'].includes(drone.state)&&!terminal(mission)&&!uncertain(mission);
      const tasks=Object.values(mission.tasks||{}).filter(task=>task.spec?.drone_id===drone.id);
      const node=el('button',{type:'button',class:'bd-drone'+(active?' bd-drone-active':''),'data-drone':drone.id,
        'aria-label':`${drone.name} · ${drone.state}`,onclick:()=>{state.fleetSelection=drone.id;renderMission();}},
        el('span',{class:'bd-drone-signal'},active?'●':drone.state==='PROPOSED'||drone.state==='APPROVED'?'✓':'◇'),
        el('span',{},el('strong',{},drone.name),el('small',{},`${drone.provider} · ${drone.state}`)));
      graph.append(node);
    }

    const roster=el('details',{'data-view-key':'fleet-roster',class:'bd-details bd-roster'},el('summary',{},'Role i zadania · szczegóły'),graph);
    const tasks=Object.entries(mission.tasks||{});
    if(tasks.length)roster.append(el('div',{class:'bd-task-links'},...tasks.map(([id,task])=>el('button',{type:'button',onclick:()=>{state.fleetSelection='worker:'+id;renderMission();}},
      `${task.spec?.depends_on?.length?task.spec.depends_on.join(',')+' → ':''}${id} · ${task.state}`))));
    const selected=fleetSceneModel(mission).nodes.find(n=>n.id===state.fleetSelection);
    if(selected)inspector.append(detail(selected.name,selected.data));
    panel.append(roster,inspector,el('small',{class:'bd-fleet-qualification'},'Drony są rolami poznawczymi. Workery to wywołania zadań, nie osobne maszyny. Ruch oznacza oczekiwanie lub inferencję; ukończenie wynika ze stanu misji.'));
    return panel;
  }
  function renderFleet3D(mission) {
    const scene=fleetSceneModel(mission),byId=new Map(scene.nodes.map(n=>[n.id,n]));
    const svg=(tag,attrs={},...children)=>{
      const node=doc.createElementNS?doc.createElementNS('http://www.w3.org/2000/svg',tag):doc.createElement(tag);node._bdAttrs=attrs;node._bdEvents={};
      for(const [key,value]of Object.entries(attrs)){if(key.startsWith('on')){const type=key.slice(2);node._bdEvents[type]=value;node.addEventListener(type,event=>node._bdEvents?.[type]?.(event));}else node.setAttribute(key,String(value));}
      for(const child of children.flat())if(child!==undefined&&child!==null)node.append(typeof child==='object'?child:doc.createTextNode(String(child)));return node;
    };
    const view=svg('svg',{viewBox:'0 0 760 '+scene.height,class:'bd-scene-svg','data-view-key':'fleet-3d-svg',role:'group','aria-label':'Przestrzeń brył artefaktów, ról i wywołań workerów'});
    const choose=id=>{state.fleetSelection=id;renderMission();};
    const keyboard=(e,id)=>{if(['Enter',' '].includes(e.key)){e.preventDefault();choose(id);}};
    for(const edge of scene.edges){const a=byId.get(edge.from),b=byId.get(edge.to),selected=state.fleetSelection===edge.id;
      view.append(svg('g',{'data-view-key':'edge:'+edge.id,'data-scene-edge':edge.id,'data-edge-kind':edge.kind,class:'bd-relation'+(selected?' bd-edge-selected':''),role:'button',tabindex:'0','aria-label':'Relacja '+edge.kind+' · '+a.name+' → '+b.name,'aria-pressed':String(selected),onclick:()=>choose(edge.id),onkeydown:e=>keyboard(e,edge.id)},
        svg('title',{},edge.kind+' · '+a.name+' → '+b.name),svg('path',{d:`M${a.x} ${a.y} L${b.x} ${b.y}`,class:'bd-edge-hit'}),svg('path',{d:`M${a.x} ${a.y} L${b.x} ${b.y}`,class:'bd-scene-edge'+(edge.active?' bd-scene-flow':'')})));
    }
    const yaw=-.58,pitch=.48,c=Math.cos(yaw),ss=Math.sin(yaw),p=Math.sin(pitch),q=Math.cos(pitch),right=[c,0,-ss],up=[-ss*p,q,-c*p],toward=[ss*q,p,c*q];
    const dot=(a,b)=>a.reduce((sum,v,i)=>sum+v*b[i],0),shade=(hex,factor)=>{const n=parseInt(hex.slice(1),16);return 'rgb('+[n>>16,(n>>8)&255,n&255].map(v=>Math.round(v*factor)).join(',')+')';};
    for(const n of scene.nodes){
      const group=svg('g',{'data-view-key':'solid:'+n.id,'data-scene-node':n.id,'data-kind':n.kind,'data-state':n.state,'data-geometry-profile':missionGeometry?.profile||'PENDING_MODELER_GEOMETRY',
        'data-geometry-faces':missionGeometry?.faces.length||0,class:'bd-scene-node bd-solid-'+n.kind.toLowerCase()+(n.active?' bd-scene-working':'')+(state.fleetSelection===n.id?' bd-scene-selected':''),role:'button',tabindex:'0','aria-label':n.name+' · '+n.kind+' · '+n.state,'aria-pressed':String(state.fleetSelection===n.id),onclick:()=>choose(n.id),onkeydown:e=>keyboard(e,n.id)},svg('title',{},n.name+' · '+n.state));
      const scale=n.kind==='ARTIFACT'?11:n.kind==='DRONE'?9:8.5,stretch=n.kind==='WORKER'?[1.2,.85,1]:[1,1,1];
      const project=v=>{const w=v.map((x,i)=>x*stretch[i]);return [n.x+dot(w,right)*scale,n.y-dot(w,up)*scale].join(',');};
      const color=n.kind==='ARTIFACT'?({application:'#5fd4ed',composition:'#6aa9ed',repository:'#6ba4db',role:'#a58ae8',component:'#5fbdb0',broker:'#e8b46d',document:'#94a6c4',code:'#6bbabf'}[n.data?.kind]||'#d4ad71'):n.kind==='DRONE'?'#70d8d1':'#af94e4';
      if(missionGeometry){
        const visible=missionGeometry.faces.filter(face=>dot(face.normal,toward)>.001).sort((a,b)=>dot(a.centroid,toward)-dot(b.centroid,toward));
        for(const face of visible){const light=.5+.38*Math.max(0,dot(face.normal,[.2,.7,.65])/Math.hypot(...face.normal));
          group.append(svg('polygon',{'data-view-key':'face:'+face.face_id,'data-face-id':face.face_id,'data-face-shape':face.shape,points:face.vertices.map(i=>project(missionGeometry.vertices[i])).join(' '),class:'bd-face',fill:shade(color,light)}));}
      }else group.append(svg('circle',{cx:n.x,cy:n.y,r:15,class:'bd-geometry-pending'}));
      if(n.kind==='DRONE')group.append(svg('path',{d:`M${n.x-15} ${n.y-24} Q${n.x} ${n.y-38} ${n.x+15} ${n.y-24}`,class:'bd-role-antenna'}));
      if(n.kind==='WORKER')group.append(svg('path',{d:`M${n.x-21} ${n.y+14} L${n.x-17} ${n.y+20} L${n.x+17} ${n.y+20} L${n.x+21} ${n.y+14}`,class:'bd-role-base'}));
      if(n.active)group.append(svg('circle',{cx:n.x+27,cy:n.y-19,r:3,class:'bd-scene-pulse'}));
      const name=String(n.name||n.id).split(/[\\/]/).pop();group.append(svg('text',{x:n.x,y:n.y+37,'text-anchor':'middle',class:'bd-scene-name'},name.length>21?name.slice(0,19)+'…':name),svg('text',{x:n.x,y:n.y+49,'text-anchor':'middle',class:'bd-scene-state'},({PINNED:'przypięty',SELECTED:'wybrany',DECLARED:'rola',BOUND:'powiązany',RUNNING:'w toku',INFERENCE:'pracuje',OUTCOME_UNKNOWN:'wynik niepewny',REPAIR_READY:'korekta gotowa',REJECTED:'wynik odrzucony',AWAITING_SAAS:'czeka na SaaS',PROPOSED:'propozycja',APPROVED:'oceniono',QUEUED:'w kolejce',COMPLETED:'zakończono'}[n.state]||n.state)));view.append(group);
    }
    if(!scene.nodes.length)view.append(svg('text',{x:380,y:70,'text-anchor':'middle',class:'bd-scene-empty'},'Wybierz artefakt w modelerze'));
    return el('div',{'data-view-key':'fleet-3d',class:'bd-scene'},el('div',{class:'bd-scene-legend'},el('span',{},'Artefakty · 14 ścian'),el('span',{},'Drony · role'),el('span',{},'Workery · wywołania'),el('small',{},'Wybierz bryłę lub relację')),view,
      !missionGeometry?note(geometryLoadError||'Odczyt geometrii modelera…'):null);
  }
  let activityRun=null,activityFollow=true,activityScroll=0;
  function renderActivity(mission) {
    const observations=mission.observations,events=observations.events||[];
    if(activityRun!==mission.id){activityRun=mission.id;activityFollow=true;activityScroll=0;}
    const activityLog=el('ol',{class:'bd-activity-log',id:'bd-activity-log',role:'log','aria-label':'Ostatnie działania misji','aria-live':'polite','aria-relevant':'additions',tabIndex:0,
      onscroll:event=>{const log=event.target;activityScroll=log.scrollTop;activityFollow=log.scrollHeight-log.clientHeight-log.scrollTop<20;}});
    for(const event of events.slice(-40))activityLog.append(el('li',{'data-event':event.seq,class:'bd-log-'+event.level.toLowerCase()},
      el('time',{dateTime:event.at},new Date(event.at).toLocaleTimeString('pl-PL')),
      el('span',{},event.message),event.data?.duration_seconds!==undefined&&event.data.duration_seconds!==null?el('small',{},duration(event.data.duration_seconds)):null,
      event.data?.error_code?el('small',{},event.data.error_code):null));
    const counts=observations.counts||{},panel=el('section',{'data-view-key':'activity',class:'bd-activity','aria-label':'Dziennik i czas wykonania'},
      el('div',{class:'bd-activity-heading'},el('strong',{},'Ostatnie działania'),
        el('small',{},`${counts.delivered||0} odpowiedzi · ${counts.proposed||0} propozycji LOCAL · ${counts.errors||0} błędów w dzienniku · ${observations.event_count||0} zdarzeń`)),activityLog);
    for(const item of observations.active||[]){
      if(item.status!=='RUNNING'||mission.state==='OUTLINE_OUTCOME_UNKNOWN')continue;
      panel.append(el('p',{class:'bd-waiting-reference'},`${item.stage}: trwa ${duration(item.elapsed_seconds)} · średnia ${duration(item.mean_seconds)} (n=${item.sample_count}) · `+
        (item.past_observed_range?'dłużej niż dotychczasowe pomiary':item.estimated_remaining_seconds!==null?'szacunkowo jeszcze '+duration(item.estimated_remaining_seconds):'brak podstaw do prognozy')));
    }
    const references=(observations.references||[]).filter(item=>item.closed_count);
    panel.append(el('details',{class:'bd-timing-details'},el('summary',{},'Czasy i statystyki · średnie historyczne'),
      ...(references.length?references.map(item=>el('p',{},`${item.label}: średnia ${duration(item.mean_seconds)} · mediana ${duration(item.median_seconds)} · p90 ${duration(item.p90_seconds)} · n=${item.sample_count} · wykluczone ${item.excluded_count}`)):[note('Brak zakończonych pomiarów dla tego binda. Statystyki pojawią się po rzeczywistych odpowiedziach.')]),
      note('Ostatnie 128 zakończonych prób danego etapu i binda. Timeouty, anulowania i nieudane wywołania są wykluczone ze średniej. Średnia SaaS mierzy dostarczenie odpowiedzi, osobno od poprawności planu. Prognoza nie przedłuża budżetu.')));
    panel.append(button(activityFollow?'Przewijanie: na żywo':'Pokaż najnowsze',()=>{activityFollow=true;const log=progress.querySelector('#bd-activity-log');if(log)log.scrollTop=log.scrollHeight;}, {class:'bd-log-follow'}));
    // Keep the same log node and reader position across status refreshes.
    Promise.resolve().then(()=>{const log=progress.querySelector('#bd-activity-log');if(log)log.scrollTop=activityFollow?log.scrollHeight:activityScroll;});
    return panel;
  }
  function renderBundle(target=result) {
    const bundle = state.bundle;
    const verification=verificationControlView(state.mission||state.preview),worker=workerControlView(state.mission||state.preview),readOnly=verification?.scopeLocked===true||worker?.scopeLocked===true;
    const pane = el('div', {class: 'bd-bundle'}, el('h3', {}, 'Zmiany plików · ' + (bundle.status || 'UNKNOWN')),
      note(`${bundle.title || bundle.id} · r${bundle.revision} · ${bundle.atomicity || 'kolejne plany właściciela źródeł'}`));
    for (const step of list(bundle.steps)) pane.append(detail(step.path || step.artifact_id, step.preview?.diff || step.preview || step));
    const operation = async name => {
      const stamp = epoch, response = await client.bundleAction(name, copy(bundle)); if (!current(stamp)) return;
      state.bundle = copy(response.bundle); state.compatibility = copy(response.compatibility || null);
      if (response.runtime_effect && response.runtime_effect !== 'NONE') for (const step of list(state.bundle.steps)) window.dispatchEvent(new CustomEvent('lion:sourcechanged', {detail: {path: step.path, bundle_id: state.bundle.id, status: state.bundle.status}}));
      renderMission(); say('Stan pakietu: ' + state.bundle.status + '. Potwierdzenia są widoczne przy zmianach.');
    };
    if(!readOnly)pane.append(el('div', {class: 'bd-actions'},
      button('Wykonaj dokładnie ten pakiet', () => operation('execute'), {id: 'bd-execute-changes', class: 'primary', disabled: !['PLANNED', 'PARTIAL'].includes(bundle.status)}),
      button('Przywróć zmienione pliki', () => operation('restore'), {id: 'bd-restore-changes', disabled: !['APPLIED', 'PARTIAL', 'RESTORE_PARTIAL'].includes(bundle.status) || !list(bundle.receipts).length}),
      button('Uzgodnij stan pakietu', () => operation('reconcile'), {id: 'bd-reconcile-changes'})));
    if(readOnly)pane.append(note('Zapis i odczyt tego pakietu wymagają przejścia dopuszczonego programu, sprawdzeń i oceny SaaS.'));
    pane.append(detail('Potwierdzenia wykonania i przywracania', {receipts: bundle.receipts || [], restore_receipts: bundle.restore_receipts || [], errors: bundle.errors || []}));
    if (state.compatibility) pane.append(detail('Zgodność po zmianie', state.compatibility));
    target.append(pane);
  }
  async function openMission(identifier) {
      const pending = state.pendingPreparations.find(item => item.args.id === identifier);
      if (pending) {await prepareInput(pending.args); return;}
      const stamp = ++epoch, response = await client.get(identifier); if (!current(stamp)) return;
      state.mission = copy(unwrap(response)); state.goal = state.mission.description || state.goal; goal.value = state.goal; state.preview = (state.mission.state || state.mission.status)==='PREPARED' ? copy(state.mission) : null; state.intentId=state.mission.id;state.predecessorId=state.mission.coordination?.predecessor_id||null;state.planningStrategy=state.mission.planning_strategy||state.mission.coordination?.planning_strategy||'DEFAULT';state.sourceSelection=null;state.sourceDiscovery=null;sourcePanel.replaceChildren();state.mode=state.mission.execution_mode || 'PLAN'; mode.value=state.mode; state.bundle = null;
      if (state.mission.change_bundle) {const value=client.getBundle ? await client.getBundle(state.mission.change_bundle.id) : {bundle:state.mission.change_bundle}; if(!current(stamp))return;state.bundle=copy(value.bundle);}
      renderMission();
  }
  function renderHistory() {
    const pane = history.querySelector('.bd-history-items');
    pane.replaceChildren(...state.history.slice(0, 30).map(mission => button((workerControlView(mission)?.child?'Kontynuacja workera · ':verificationControlView(mission)?.child?'Weryfikacja kandydata · ':'')+(mission.description || mission.title || mission.id) + ' · ' + (captions[mission.state || mission.status] || mission.state || mission.status || ''), () => openMission(mission.id), {'data-mission-id': mission.id})));
    if (!state.history.length) pane.append(note('Nie ma jeszcze zapisanej misji dla tej gałęzi.'));
  }
  renderScope(); renderPreview(); renderMission(); renderHistory();renderRecovery();
  const pendingError = state.pendingPreparations.find(item => item.args.id === state.intentId)?.error;
  if (pendingError) say(pendingError, true);
  // Legacy history has its own view; a stale old execution contract must
  // not poison a newly opened adaptive Generation with a background error.
  if(!adaptiveView||state.uiMode==='LEGACY')loadHistory().catch(error => {if (!destroyed) say(error.message || String(error), true);});
  poll = setInterval(() => {if (!busy && !destroyed && host.isConnected && !host.closest?.('[hidden]') && host.closest?.('dialog')?.open !== false && state.mission?.id && !terminal(state.mission)&&state.mission.state!=='OUTLINE_OUTCOME_UNKNOWN'&&state.mission.state!=='OUTLINE_REPAIR_READY') refresh().catch(error => {if (!destroyed) say(error.message || String(error), true);});}, 2500);
  return Object.freeze({focus() {goal.focus();}, refresh: () => action(() => refresh({recoverPending: true})),
    getState: () => copy({problem: problemController?.getState?.()||null, goal: state.goal, mission: state.mission, intentId: state.intentId, pendingPreparations: state.pendingPreparations,pendingWorkerPreparations:state.pendingWorkerPreparations, pendingVerificationPreparations:state.pendingVerificationPreparations, predecessorId:state.predecessorId,planningStrategy:state.planningStrategy, busy, context: frozen}),
    destroy() {destroyed = true;ownedModeTabs?.remove();problemController?.destroy();historyController?.destroy();geometryListeners.delete(redrawGeometry); epoch++; clearInterval(poll);}});
}

if (typeof window !== 'undefined') {
  window.LionBranchDevelopment = Object.freeze({mount: mountBranchDevelopment, createClient: createBranchClient, connectionState: canonicalConnectionState});
  window.dispatchEvent(new Event('lion:branch-development-ready'));
}
