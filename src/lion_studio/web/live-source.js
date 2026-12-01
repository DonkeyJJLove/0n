/* Each tab confirms the server generation independently, including after sleep. */
const labels = {READY:'sprawdzony', PARTIAL:'częściowe pokrycie', CHECKING:'trwa pomiar',
  CONFLICT:'konflikt', UNAVAILABLE:'brak potwierdzenia'};
const stamp = value => value ? new Date(value).toLocaleString('pl-PL') : 'brak pomiaru';
const q = (project_id, rest={}) => new URLSearchParams({project_id,...rest});
const el = (tag,text) => {const node=document.createElement(tag);node.textContent=text;return node;};

export function mountLiveSource({api, context, applyView, onModeChanged, downloadDraft, reloadDraft, exportDefinition, importDefinition}) {
  const button=document.querySelector('#live-status'), panel=document.querySelector('#live-panel');
  const summary=panel.querySelector('#live-summary'), details=panel.querySelector('#live-changes');
  const historical=panel.querySelector('#live-generation'), note=panel.querySelector('#live-note');
  let owner='', epoch=0, latest=null, pinnedObservation=null, applied=0, mode='LIVE', pin=null, poll=0, pending=false, queued=false;
  let channel, original=null, lastDetails='', dormant=false, changing=false, writeConflict=false;
  try {channel=new BroadcastChannel('lion-source-generations-v1');} catch (_) {}
  const same=(id,version)=>owner===id && version===epoch;
  const bound=()=>Boolean(owner && context().active && context().projectId===owner);
  const operatorPanel=panel.querySelector('#live-operator'), operatorList=operatorPanel.querySelector('ul');
  let operatorTimer=0, operatorVersion=0, operatorKey='';
  const operatorEligible=()=>panel.open && mode==='LIVE' && (bound()||dormant) && Boolean(owner);
  function resetOperator(){
    clearTimeout(operatorTimer);operatorVersion++;operatorKey='';
    operatorPanel.hidden=true;operatorList.replaceChildren();
  }
  async function operatorRequests(id){
    const value=await api('/api/meta-sbom/status?'+q(id));
    if(value.project_id!==id||!Array.isArray(value.requests))throw Error('Nie można potwierdzić wniosków projektu.');
    return value.requests;
  }
  async function openRequest(id,digest){
    const version=operatorVersion;
    const rows=await operatorRequests(id);
    if(version!==operatorVersion||id!==owner||!operatorEligible())return;
    if(!rows.some(row=>row.digest===digest)){
      note.textContent='Wniosek nie oczekuje już na decyzję.';void refreshOperator();return;
    }
    const deck=window.LionControlDeck;
    if(!deck?.openMetaRequest)throw Error('Panel operatora META-SBOM jest niedostępny.');
    await deck.openMetaRequest(digest);
    panel.close();
  }
  async function refreshOperator(){
    clearTimeout(operatorTimer);
    const id=owner, version=++operatorVersion;
    if(!operatorEligible()){resetOperator();return;}
    try{
      const rows=await operatorRequests(id);
      if(version!==operatorVersion||id!==owner||!operatorEligible())return;
      const key=JSON.stringify(rows);
      if(key!==operatorKey){
        operatorKey=key;operatorList.replaceChildren();
        for(const row of rows){
          const li=el('li',''), link=el('button','Otwórz wniosek META-SBOM · '+row.path);
          link.type='button';link.dataset.digest=row.digest;
          link.addEventListener('click',()=>act(()=>openRequest(id,row.digest)));
          li.append(link,el('small',' '+(row.goal||row.mission_id)+' · '+row.digest.slice(0,12)));
          operatorList.append(li);
        }
      }
      operatorPanel.hidden=!rows.length;
    }catch(error){
      if(version!==operatorVersion||id!==owner||!operatorEligible())return;
      operatorKey='';operatorPanel.hidden=false;
      operatorList.replaceChildren(el('li','Odczyt wniosków niedostępny. '+(error.message||error)));
    }finally{
      if(version===operatorVersion&&operatorEligible())operatorTimer=setTimeout(refreshOperator,5000);
    }
  }
  panel.addEventListener('close',resetOperator);
  const emit=()=>window.dispatchEvent(new CustomEvent('lion:sourcegeneration',{detail:binding()}));
  function binding(){
    return bound() && pin ? {project_id:owner,generation:applied,mode:applied?mode:'HISTORY',...pin,source_root:pin.source_root||latest?.source_root} : null;
  }
  function display() {
    const historicalView=mode==='HISTORY'||Boolean(owner&&!context().active);
    const observation=historicalView?(mode==='HISTORY'?pinnedObservation:null):latest;
    const status=writeConflict?'CONFLICT':observation?.status||(historicalView?'UNAVAILABLE':'CHECKING');
    const text=historicalView&&!observation?'brak pomiaru dla przypięcia':labels[status]||status;
    const generation=dormant&&mode==='LIVE'&&latest?.generation?'g'+latest.generation:
      applied?'g'+applied:'zapisany widok';
    const blocked=context().dirty && Boolean(latest?.generation) && latest.generation!==applied;
    const label=(historicalView?'Historia':'Na żywo')+' · '+(blocked&&!historicalView?'szkic · nowa baza':text)+' · '+generation;
    if(button.textContent!==label)button.textContent=label;
    button.title=label+' · '+stamp(observation?.checked_at);
    button.dataset.latestGeneration=String(latest?.generation||0);
    button.dataset.state=observation?.checking&&!writeConflict?'CHECKING':status;
    button.setAttribute('aria-label',button.title+'. Pokaż różnice.');
    button.dataset.generation=String(applied);
    button.dataset.mode=historicalView?'HISTORY':'LIVE';
    if (!panel.open) return;
    const locked=document.querySelector('#studio')?.dataset.supervision!=='READY';
    panel.querySelector('#live-draft-actions').hidden=!(writeConflict||blocked)&&!context().dirty;
    panel.querySelector('#live-reload-draft').disabled=locked;
    const comparison=observation?.fidelity;
    if(comparison){
      const host=panel.querySelector('#live-fidelity'), key=JSON.stringify(comparison);
      if(host.dataset.value!==key){host.dataset.value=key;
        const table=el('table',''),head=el('tr','');
        for(const v of ['Wskaźnik','Poprzednio','Teraz'])head.append(el('th',v));table.append(head);
        const count=value=>value==null?'brak danych':String(value);
        const ratio=value=>!value?'brak danych':!value.denominator?'nie dotyczy':
          value.numerator+'/'+value.denominator+' ('+Math.round(100*value.numerator/value.denominator)+'%)';
        const classified=relations=>{
          if(!relations?.available)return 'brak pomiaru';
          const total=relations.current+relations.stale+relations.unverified+relations.design_only;
          return relations.current+' / '+total;
        };
        const rows=[['Obecność ścieżek',v=>ratio(v.presence)],['Zgodność treści',v=>ratio(v.bytes)],
          ['Pokrycie obserwacji',v=>ratio(v.coverage)],['Tylko na dysku',v=>count(v.only_disk)],
          ['Tylko w modelu',v=>count(v.only_model)],['Różne bajty',v=>count(v.different_bytes)],
          ['Nieustalona obecność',v=>count(v.unknown_presence)],['Treść bez potwierdzenia',v=>count(v.unverified_pairs)],
          ['Wyłączone / nieczytelne',v=>count(v.excluded_entries)+' / '+count(v.unreadable)],
          ['Relacje aktualne / wszystkie sklasyfikowane',v=>classified(v.relations)],
          ['Relacje nieaktualne',v=>count(v.relations?.stale)],['Relacje niesprawdzone',v=>count(v.relations?.unverified)],
          ['Relacje projektowe',v=>count(v.relations?.design_only)]];
        for(const [name,value] of rows){
          const row=el('tr','');
          row.append(el('th',name),el('td',comparison.before?value(comparison.before):'brak pomiaru'),
            el('td',comparison.after?value(comparison.after):'brak pomiaru'));table.append(row);
        }
        host.replaceChildren(el('h3','Zgodność modelu i źródeł'),table,
          el('p','Relacje statyczne dotyczą wskazanej generacji źródeł. Potwierdzenie wykonania wymaga odrębnego śladu.'));
      }
    }else{panel.querySelector('#live-fidelity').replaceChildren();delete panel.querySelector('#live-fidelity').dataset.value;}
    panel.querySelector('#live-legacy').disabled=!bound()||!original?.catalog_id||context().dirty;
    panel.querySelector('#live-import').disabled=locked;
    if(!operatorEligible()&&!operatorPanel.hidden)resetOperator();
    const head=latest?.generation?' · teraz g'+latest.generation+' ('+(labels[latest.status]||latest.status)+')':'';
    summary.textContent=label+' · kontrola '+stamp(observation?.checked_at)+
      ' · pełny pomiar '+stamp(observation?.last_complete_at)+' · '+(observation?.source_root||latest?.source_root||owner||'projekt startowy')+
      (historicalView||latest?.generation!==applied?head:'');
    panel.querySelector('#live-proof').textContent=JSON.stringify({zakres:observation?.scope,pokrycie:observation?.coverage,zgodność:comparison,
      pomiary:observation?.metrics,konflikty:observation?.conflicts,luki:observation?.uncertain,generacja:observation?.generation,
      wyświetlana:applied,najnowsza:latest?.generation,przyczyna:observation?.reason||observation?.error},null,2);
    historical.max=String(latest?.generation||0);
    const back=panel.querySelector('#live-return');
    back.disabled=!owner||(!dormant&&!context().active)||(!historicalView&&(dormant||applied===latest?.generation));
    panel.querySelector('#live-reconcile').disabled=!owner||document.querySelector('#studio')?.dataset.supervision!=='READY';
    panel.querySelector('#live-pin').disabled=!(bound()||dormant)||!latest?.generation||Boolean(context().dirty);
    if(writeConflict)note.textContent='Baza projektu zmieniła generację przed zapisem. Szkic pozostał otwarty. Pobierz go lokalnie lub wczytaj nowszą wersję.';
    else if(blocked) note.textContent='Baza zmieniła się podczas edycji. Zapisz lub odrzuć szkic, aby uzgodnić widok.';
    const changes=Array.isArray(observation?.changes)?observation.changes:[];
    const key=JSON.stringify([mode,observation?.project_id,observation?.generation,observation?.status,changes]);
    if(key===lastDetails)return;
    lastDetails=key;details.replaceChildren();
    for(const item of changes){
      const row=el('li',''), name=item.path||item.old_path;
      row.append(el('span',[item.kind,item.old_path&&item.old_path!==item.path?item.old_path+' →':null,name,item.reason].filter(Boolean).join(' ')));
      if(name){const link=el('button',item.kind==='DELETE'||item.kind==='DELETED'?'Historyczny odpowiednik':'Pokaż plik');link.type='button';
        link.addEventListener('click',()=>act(async()=>{
          if((item.kind==='DELETE'||item.kind==='DELETED') && observation.previous_generation)await showGeneration(observation.previous_generation);
          panel.close();await window.LionSourceExplorer?.open(name);
        }));row.append(link);}
      details.append(row);
    }
    if(!changes.length)details.append(el('li',observation?.generation?'Brak zarejestrowanych różnic dla tej obserwacji.':historicalView?'Brak pomiaru różnic dla tego zapisu.':'Oczekiwanie na obserwację źródeł.'));
  }
  function act(fn){return Promise.resolve().then(fn).catch(error=>{note.textContent=String(error.message||error);});}
  function schedule(delay){
    clearTimeout(poll);
    if(!owner)return;
    // Poll promptly while a worker is reconciling; background tabs rely on
    // generation announcements and a slow independent check.
    if(delay===undefined){
      if(latest?.state==='UNSUPPORTED')delay=5000;
      else delay=latest?.checking||latest?.status==='CHECKING'?125:350;
    }
    poll=setTimeout(check,document.hidden&&delay>0?Math.max(delay,10000):delay);
  }
  async function install(generation,targetMode,version){
    const id=owner;
    if(!bound()||context().dirty||!generation)return false;
    const view=await api('/api/live/view?'+q(id,{generation}));
    if(!same(id,version)||!bound()||context().dirty||view.generation!==generation||view.project_id!==id)return false;
    const guard=()=>same(id,version)&&bound()&&!context().dirty;
    if(!await applyView(view,guard)||!guard())return false;
    applied=generation;mode=targetMode;pinnedObservation=view.observation||null;pin={catalog_id:view.catalog_id,catalog_revision:view.catalog_revision,source_root:view.source_root};
    onModeChanged();emit();display();return true;
  }
  async function check(force=false){
    if(!owner)return;
    if(pending&&!force){queued=true;return;}
    if(force){++epoch;pending=false;}
    const id=owner,version=epoch;
    pending=true;
    try{
      const data=await api(force?'/api/live/reconcile':'/api/live/status?'+q(id),force?{project_id:id}:undefined);
      if(!same(id,version))return;
      const previous=latest?.generation||0;latest=data;display();
      if(previous && data.generation>previous && context().dirty)
        window.dispatchEvent(new CustomEvent('lion:basechanged',{detail:{project_id:id,generation:data.generation}}));
      if(data.generation>previous)channel?.postMessage({id,generation:data.generation});
      if(mode==='LIVE'&&!changing&&!dormant&&data.generation&&data.generation!==applied&&bound()&&!context().dirty)
        await install(data.generation,'LIVE',version);
    }catch(error){if(same(id,version)){latest={...latest,status:'UNAVAILABLE',error:String(error.message||error)};display();}}
    finally{if(same(id,version)){pending=false;const delay=queued?0:undefined;queued=false;schedule(delay);}}
  }
  async function showGeneration(generation){
    if(!Number.isSafeInteger(generation)||generation<1||generation>Number(latest?.generation))throw Error('Wskaż istniejącą generację źródeł.');
    if(context().dirty)throw Error('Zapisz lub odrzuć szkic przed przejściem do historii.');
    if(dormant){
      const id=owner, version=epoch;
      const view=await api('/api/live/view?'+q(id,{generation}));
      if(!same(id,version)||!dormant)return;
      applied=generation;mode='HISTORY';pinnedObservation=view.observation||null;display();
      const host=panel.querySelector('#live-frozen-history'), list=el('ul','');
      for(const row of view.project.artifacts)list.append(el('li',row.name));
      host.hidden=false;host.replaceChildren(el('h3','Historia · g'+generation),el('p',view.catalog_id+' · r'+view.catalog_revision),list);
      return;
    }
    const version=++epoch;pending=false;changing=true;
    try{
      const ok=await install(generation,'HISTORY',version);
      if(!ok)throw Error('Widok zmienił się w czasie odczytu. Ponów wybór.');
      note.textContent='Widok historyczny. Bieżące generacje są dostępne przez „Wróć na żywo”.';
    }finally{if(version===epoch){changing=false;schedule();}}
  }
  function open(){
    if(!panel.open)panel.showModal();display();void refreshOperator();
    if(!owner)void act(async()=>{const data=await api('/api/live/status');if(owner)return;
      dormant=true;owner=data.project_id||'';latest=data;display();void refreshOperator();if(owner)schedule();});
  }
  button.addEventListener('click',open);
  panel.querySelector('#live-close').addEventListener('click',()=>panel.close());
  panel.querySelector('#live-reconcile').addEventListener('click',()=>{note.textContent='Uzgadnianie plików…';void check(true);});
  panel.querySelector('#live-pin').addEventListener('click',()=>act(()=>showGeneration(Number(historical.value)||applied||latest?.generation)));
  panel.querySelector('#live-return').addEventListener('click',()=>act(async()=>{
    if(context().dirty)throw Error('Zapisz lub odrzuć szkic przed powrotem na żywo.');
    if(dormant){panel.querySelector('#live-frozen-history').hidden=true;applied=0;mode='LIVE';pinnedObservation=null;display();void refreshOperator();return;}
    ++epoch;pending=false;const ok=await install(latest?.generation,'LIVE',epoch);schedule();if(ok){note.textContent='';void refreshOperator();}
  }));
  panel.querySelector('#live-legacy').addEventListener('click',()=>act(async()=>{
    if(!bound()||context().dirty||!original)return;
    const version=++epoch;pending=false;
    const guard=()=>version===epoch&&bound()&&!context().dirty;
    if(await applyView({...original,generation:0},guard)&&guard()){
      pin={catalog_id:original.catalog_id,catalog_revision:original.catalog_revision,root_node:original.root_node};
      mode='HISTORY';applied=0;pinnedObservation=null;onModeChanged();emit();display();note.textContent='Zapisana rewizja operatora · katalog r'+original.catalog_revision;
    }schedule();
  }));
  panel.querySelector('#live-download-draft').addEventListener('click',()=>act(downloadDraft));
  panel.querySelector('#live-reload-draft').addEventListener('click',()=>act(reloadDraft));
  panel.querySelector('#live-export').addEventListener('click',()=>act(exportDefinition));
  panel.querySelector('#live-import').addEventListener('change',event=>act(async()=>{const file=event.target.files?.[0];event.target.value='';if(file)await importDefinition(file);}));
  window.addEventListener('lion:sourcechanged',()=>{if(bound())schedule(0);});
  window.addEventListener('focus',()=>schedule(0));
  document.addEventListener('visibilitychange',()=>schedule(0));
  channel?.addEventListener('message',e=>{if(e.data?.id===owner && e.data.generation>(latest?.generation||0))void check();});
  return {binding,open,reportWriteConflict(){writeConflict=true;open();display();},get historical(){return mode==='HISTORY'&&bound();},
    bind(id,project){resetOperator();const meta=project?.metadata||{},catalog=meta.catalog_view||{},source=meta.self_spawn||{};
      original=catalog.catalog_id||source.catalog_id?{project:structuredClone(project),project_id:id,catalog_id:catalog.catalog_id||source.catalog_id,
        catalog_revision:catalog.revision||source.catalog_revision,root_node:project.artifacts.find(a=>!a.parent_id)?.id}:null;
      writeConflict=false;dormant=false;changing=false;panel.querySelector('#live-frozen-history').hidden=true;++epoch;owner=id;mode='LIVE';latest=null;pinnedObservation=null;
      pin=original?{catalog_id:original.catalog_id,catalog_revision:original.catalog_revision,root_node:original.root_node,source_root:source.source_root}:null;applied=0;pending=false;queued=false;note.textContent='';emit();display();if(panel.open)void refreshOperator();schedule(0);
    },onViewChanged(){emit();display();schedule(0);}};
}
