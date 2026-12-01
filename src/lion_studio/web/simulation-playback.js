/* Playback presents the returned evidence in order. It never schedules a model operation. */
const statusLabels={
 APPLIED:'Zastosowano wartość', UNCHANGED:'Wartość bez zmian', BLOCKED:'Zablokowano',
 CONFLICT:'Konflikt zapisów', CONVERGED:'Osiągnięto zbieżność', CONVERGED_WITH_BLOCKS:'Zbieżność z blokadami',
 STEP_LIMIT:'Osiągnięto limit kroków', INVALID:'Model zawiera błędy', ERROR:'Błąd symulacji',
 NO_EXECUTABLE_RELATIONS:'Brak powiązań dataflow lub exposes w tym modelu'
};
const label=(code)=>statusLabels[code]||code;
const stepKinds={DECISION:'Decyzja',CALL:'Wywołanie',RETURN:'Powrót',CONTEXT:'Kontekst',RAISE:'Wyjątek',EXCEPT:'Obsługa wyjątku',LIMIT:'Granica modelu'};
const scenarioStates={MODELED:'Ukończono modelowanie',PARTIAL:'Częściowy przebieg',RAISED:'Zakończono modelowanym wyjątkiem',NO_STEPS:'Brak kroków',UNAVAILABLE:'Brak potwierdzonego odczytu'};
const assumptionNames={MODULE_ENTRY_AS_MAIN:'Wejście przez __main__',EXTERNAL_CALLS_RETURN_UNKNOWN_WITHOUT_EXCEPTION:'Wywołania zewnętrzne zwracają nieznany wynik bez wyjątku'};

const sourceReasons={
 NO_REGISTERED_FILESYSTEM_SOURCE:'Projekt nie ma przypisanego katalogu źródłowego.',
 SOURCE_SELECTION_UNSUPPORTED:'Wybrany element nie wskazuje pliku ani symbolu Python.',
 PYTHON_SOURCE_REQUIRED:'Model przebiegu jest dostępny dla źródeł Python.',
 SOURCE_SHA256_UNAVAILABLE:'Brak zapisanego skrótu SHA-256 źródła.',
 SOURCE_PINNED_BYTES_CHANGED:'Bajty pliku zmieniły się od czasu odczytu tej wersji.',
 SOURCE_CATALOG_PIN_MISMATCH:'Przypięcie katalogu nie odpowiada odczytanej wersji.',
 SOURCE_ARTIFACT_PIN_MISMATCH:'Plik wskazany przez artefakt ma inne przypięcie.',
 SOURCE_BOUNDARY_PIN_MISMATCH:'Nie potwierdzono przypięcia odnośnika do źródła.',
 SOURCE_ROOT_NOT_CONFIGURED:'Korzeń źródeł nie został potwierdzony.',
 SOURCE_SYMBOL_UNAVAILABLE:'Nie można jednoznacznie ustalić wybranego symbolu w tej wersji pliku.',
 NO_REACHABLE_CALL_OR_GUARD:'W wybranym zakresie nie znaleziono wywołań ani warunków.',
 SOURCE_PROCESS_EVIDENCE_UNAVAILABLE:'Brak potwierdzonego odczytu kodu w tej wersji.'
};

const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;};
const compact=value=>typeof value==='string'?value:JSON.stringify(value);
function timeline(result,project){
 const names=new Map(project.artifacts.map(a=>[a.id,a.name]));
 const edges=new Map(project.relations.map(r=>[r.id,r]));
 const name=id=>names.get(id)||id;
 const source=result.source_process,scenario=source?.scenario;
 const decisions=new Map((scenario?.decisions||[]).map(d=>[d.id,d]));
 // Source interiors already contain call-site nodes with exact file provenance.
 // Only bind a step to one when its line has a unique matching call site.
 const sites=new Map();
 if(scenario)for(const artifact of project.artifacts){
  const meta=artifact.metadata||{},call=meta.call_expression,ref=meta.source_workspace;
  if(artifact.kind!=='call_site'||!call||ref?.path!==source.path||ref.sha256!==source.sha256)continue;
  const key=call.line+':'+call.target;
  sites.set(key,sites.has(key)?null:artifact);
 }
 const items=(scenario?.steps||[]).map(s=>{
  const scope=s.scope||source.path, target=s.label||s.kind, condition=(s.conditions||[]).join(' · ');
  const site=sites.get(s.line+':'+s.label);
  const d=decisions.get(s.decision_id)||decisions.get(s.id);
  const choice=d?(d.value?'tak':'nie')+' ('+(d.origin==='OPERATOR'?'wybór operatora':'założenie modelu')+')':null;
  const outcome=s.kind==='CALL'?(s.modeled_local?'Wywołanie lokalne w modelu':'Wywołanie zewnętrzne · wynik nieznany'):
   s.kind==='DECISION'?(choice||'Decyzja wyprowadzona z modelu'):(stepKinds[s.kind]||s.kind);
  return {title:target,origin:scope,target:s.target_ref||target,line:s.line,
   notes:[s.target_ref&&s.target_ref!==target?s.target_ref:null,condition].filter(Boolean).join(' · '),
   outcome,artifactId:site?.id||s.artifact_id||source.artifact_id,sourceId:site?.parent_id,
   relationId:s.relation_id||null};
 });
 for(const s of result.trace||[]){
  const edge=edges.get(s.relation_id), from=s.source_artifact||edge?.source?.artifact_id, to=s.target_artifact||s.artifact_id||edge?.target?.artifact_id;
  items.push({title:[name(from),name(to)].filter(Boolean).join(' → ')||s.relation_id||s.artifact_id||'Propagacja',
   origin:name(from),target:name(to),artifactId:to,sourceId:from,relationId:s.relation_id,step:s.step,
   outcome:label(s.status),notes:[s.reason,s.gate_reason,s.target_parameter||s.parameter,Object.hasOwn(s,'value')?compact(s.value):null].filter(v=>v!=null&&v!=='').join(' · ')});
 }
 return items;
}

export function mountSimulationPlayback({canvasHost,scene,openSource,rerunScenario}){
 const host=document.createElement('section');host.id='simulation-scene';host.hidden=true;
 host.setAttribute('aria-label','Przebieg symulacji na scenie');canvasHost.append(host);
 const motion=window.matchMedia('(prefers-reduced-motion: reduce)'),pageSize=12;
 let result=null,items=[],index=-1,timer,lineButton=null,phase='empty',root=null,pager=null,log=null,heading=null,details=null;
 let page=-1,seek=null,play=null,pause=null,next=null,previous=null,replay=null,showOnScene=true;
 const stop=()=>{clearTimeout(timer);timer=undefined;};
 function hideScene(){host.hidden=true;host.replaceChildren();scene()?.setSimulationMarker?.(null);}
 function pauseTiming(){stop();if(phase==='playing')phase='paused';}
 function reset(){
  pauseTiming();result=null;items=[];index=-1;phase='empty';root=null;hideScene();
 }
 function leave(){pauseTiming();root=null;hideScene();}
 function showScene(){
  const item=items[index];if(!item||!showOnScene){hideScene();return;}
  const arrow=node('span','→','sim-path-arrow');arrow.setAttribute('aria-hidden','true');
  const line=node('div',null,'sim-path');
  line.append(node('span',item.origin||'Model'),arrow,node('strong',item.target||item.title));
  const tag=result.source_process?.scenario?.steps?.length>index?'Scenariusz źródła':'Propagacja';
  host.replaceChildren(node('small',tag+' · '+(index+1)+'/'+items.length),line);
  // Restart the cue on each actual frame, including a manual step.
  host.dataset.index=String(index);host.dataset.playing=String(phase==='playing');host.hidden=false;
  scene()?.setSimulationMarker?.({artifactId:item.artifactId,sourceId:item.sourceId,relationId:item.relationId});
 }
 function button(action,text,callback){
  const b=node('button',text);b.type='button';b.dataset.action='simulation-'+action;b.addEventListener('click',callback);return b;
 }
 function paintLog(){
  if(!root||!items.length)return;
  const targetPage=Math.floor(index/pageSize);
  if(targetPage!==page){
   page=targetPage;
   const start=page*pageSize;
   log.start=start+1;log.replaceChildren();
   for(let i=start;i<Math.min(start+pageSize,items.length);i++){
    const item=items[i],li=node('li'),choose=button('select',[item.line?'L'+item.line:item.step?'Krok '+item.step:null,item.title,item.outcome,item.notes].filter(Boolean).join(' · '),()=>select(i));
    choose.dataset.simulationIndex=String(i);li.append(choose);log.append(li);
   }
   pager.textContent=items.length>pageSize?'Wpisy '+(start+1)+'–'+Math.min(start+pageSize,items.length)+' z '+items.length:'';
  }
  for(const entry of log.querySelectorAll('[data-simulation-index]')){
   if(Number(entry.dataset.simulationIndex)===index)entry.setAttribute('aria-current','step');else entry.removeAttribute('aria-current');
  }
 }
 function paint(){
  if(!root)return;
  root.dataset.state=phase;
  if(!items.length)return;
  const item=items[index];
  const phaseLabel=phase==='finished'?'Zakończono odtwarzanie':phase==='playing'?'Odtwarzanie':'Pauza';
  heading.textContent=phaseLabel+' · '+(index+1)+'/'+items.length+' · '+(item.line?'L'+item.line+' · ':'')+item.title;
  details.textContent=[item.line?result.source_process?.path+' · wiersz '+item.line:null,item.outcome,item.notes].filter(Boolean).join(' · ');
  if(lineButton)lineButton.hidden=!item.line;
  seek.value=String(index+1);
  next.disabled=index===items.length-1;previous.disabled=index===0;
  play.hidden=phase==='playing'||phase==='finished';pause.hidden=phase!=='playing';
  replay.hidden=phase!=='finished'&&index===0;
  paintLog();showScene();
 }
 function complete(){
  pauseTiming();phase='finished';
 }
 function tick(){
  stop();
  if(phase!=='playing'||!root?.isConnected)return;
  timer=setTimeout(()=>{
   if(index<items.length-1){index++;paint();tick();}
   else {complete();paint();}
  },950);
 }
 function select(i){
  pauseTiming();index=Math.max(0,Math.min(items.length-1,i));
  if(index===items.length-1)complete();else phase='paused';
  paint();
 }
 function start(){if(!items.length)return;phase='playing';paint();tick();}
 function fill(container,data,project,{auto=false,historical=false}={}){
  if(data!==result){reset();result=data;items=timeline(data,project);index=items.length?0:-1;phase=items.length?'paused':'empty';}
  lineButton=null;showOnScene=!historical;
  const section=node('section');root=section;root.id='simulation-playback';root.dataset.state=phase;
  const source=data.source_process,scenario=source?.scenario;
  const head=node('header',null,'simulation-head'),summary=node('div');
  const subject=source&&(source.path||project.artifacts.find(a=>a.id===source.artifact_id)?.name);
  const title=source?'Symulacja źródła'+(subject?' · '+subject:''):'Symulacja przepływu parametrów';
  summary.append(node('strong',title),node('p',source?'Scenariusz modelowy · kroki: '+(scenario?.steps?.length||0)+' · bez wykonywania kodu.':'Przebieg modelu projektu.'));
  if(source?.sha256){const proof=node('small','SHA-256 '+source.sha256.slice(0,12));proof.title=source.sha256;summary.append(proof);}
  if(source?.run_id){const saved=node('small',' · Zapisano lokalny dziennik');saved.title=source.run_id;summary.append(saved);}
  if(historical)summary.append(node('p','Zapisany przebieg historyczny.'));
  head.append(summary);section.append(head);
  if(source?.reason) section.append(node('p',[sourceReasons[source.reason],source.reason].filter(Boolean).join(' · '),'sim-notice'));
  if(scenario?.status)section.append(node('p','Wynik scenariusza · '+(scenarioStates[scenario.status]||scenario.status)+(scenario.reason?' · '+scenario.reason:''),'sim-secondary'));
  if(scenario?.truncated)section.append(node('p','Osiągnięto limit scenariusza. Dziennik zawiera dostępne kroki.','sim-notice'));
  if(source?.steps?.length&&!scenario)section.append(node('p','Ten zapis zawiera wyłącznie statyczny wykaz instrukcji. Brak zapisanego scenariusza do odtworzenia.','sim-notice'));
  if(data.status&&(!source||data.status!=='NO_EXECUTABLE_RELATIONS'))section.append(node('p','Propagacja · '+label(data.status)+' · kroki: '+(data.steps??0),'sim-secondary'));
  if(items.length){
   heading=node('strong');heading.id='simulation-current';heading.setAttribute('role','status');
   details=node('p',null,'sim-secondary');const controls=node('div',null,'simulation-controls');
   previous=button('previous','← Poprzedni',()=>select(index-1));
   play=button('play','Odtwórz',start);pause=button('pause','Pauza',()=>{pauseTiming();paint();});
   next=button('next','Następny →',()=>select(index+1));replay=button('replay','Od początku',()=>{index=0;start();});
   seek=node('input');seek.type='range';seek.min='1';seek.max=String(items.length);seek.step='1';
   seek.setAttribute('aria-label','Pozycja w dzienniku symulacji');seek.addEventListener('input',()=>select(Number(seek.value)-1));
   controls.append(previous,play,pause,next,replay,seek);
   if(source?.path&&source.sha256){
    const show=button('line','Otwórz wiersz źródła',()=>{const line=items[index]?.line;
     if(!line)return;pauseTiming();paint();void openSource(source.path,source.sha256,line);});
    controls.append(show);show.hidden=!items[index]?.line;
    lineButton=show;
   }
   section.append(heading,details,controls,node('h4','Dziennik kroków'));
   log=node('ol');log.id='simulation-log';pager=node('small',null,'sim-secondary');page=-1;section.append(log,pager);
  }else{
   section.append(node('p',source?.status==='UNAVAILABLE'?'Brak potwierdzonego odczytu źródła do symulacji.':
    source?.status==='NO_STEPS'?'Plik nie zawiera rozpoznanych kroków procesu.':
    data.status==='INVALID'?'Walidacja modelu zatrzymała symulację.':
    'Model nie dostarczył kroków do odtworzenia. Wybierz plik Python z potwierdzonymi źródłami lub model z połączeniami dataflow.','sim-notice'));
   hideScene();
  }
  if(scenario?.decisions?.length||scenario?.assumptions?.length){
   const choices=node('details');choices.id='simulation-assumptions';
   choices.append(node('summary','Założenia scenariusza'));
   const fields=[];
   if(scenario.assumptions?.length)choices.append(node('p',scenario.assumptions.map(v=>assumptionNames[v]||v).join(' · ')));
   for(const d of scenario.decisions||[]){
    const row=node('label','L'+d.line+' · '+d.label+' · '+(d.origin==='OPERATOR'?'wybór operatora':'założenie modelu'));
    const select=node('select');select.dataset.simulationDecision=d.id;
    for(const [value,text] of [['true','Tak'],['false','Nie']]){const opt=node('option',text);opt.value=value;select.append(opt);}
    select.value=String(d.value);select.disabled=historical;row.append(select);choices.append(row);fields.push([d,select]);
   }
   if(!historical&&fields.length){
    const apply=button('rerun','Przelicz scenariusz',()=>{
     const changed=Object.create(null);
     for(const [d,select] of fields)if((select.value==='true')!==d.value||d.origin==='OPERATOR')changed[d.id]=select.value==='true';
     void rerunScenario(changed,source.sha256);
    });choices.append(apply);
   }
   choices.addEventListener('toggle',()=>{if(choices.open&&phase==='playing'){pauseTiming();paint();}});
   section.append(choices);
  }
  for(const diagnostic of data.diagnostics||[])section.append(node('p',[diagnostic.code,diagnostic.message].filter(Boolean).join(' · '),'sim-secondary'));
  const values=[];
  for(const [id,params] of Object.entries(data.values||{})){
   for(const [key,fact] of Object.entries(params||{})){
    const value=fact&&typeof fact==='object'?fact.value:fact;
    values.push(id+' / '+key+' · '+(value==null?'UNKNOWN':compact(value))+' '+(fact?.unit||''));
   }
  }
  if(values.length){const d=node('details');d.append(node('summary','Wartości parametrów ('+values.length+')'),node('pre',values.join('\n')));section.append(d);}
  const raw=node('details');raw.append(node('summary','Dane przebiegu'));
  raw.addEventListener('toggle',()=>{if(raw.open){if(!raw.querySelector('pre'))raw.append(node('pre',JSON.stringify(data,null,2)));if(phase==='playing'){pauseTiming();paint();}}});section.append(raw);
  const exp=node('button','Eksport wyniku');exp.type='button';exp.dataset.action='simulation-export';section.append(exp);
  container.replaceChildren(section);paint();if(auto&&items.length&&!motion.matches)start();else if(phase==='playing')tick();
 }
 motion.addEventListener('change',()=>{if(motion.matches&&phase==='playing'){pauseTiming();paint();}});
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&phase==='playing'){pauseTiming();paint();}});
 return {fill,leave,reset,get result(){return result;}};
}
