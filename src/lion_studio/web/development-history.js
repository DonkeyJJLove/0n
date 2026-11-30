/* History projects exact saved revisions. Playback never advances a mission. */
import {mountArtifactBrowser} from './artifact-browser.js';
import {mountProcessScene} from './process-scene.js';
const el=(tag,text='',attrs={})=>{const node=document.createElement(tag);node.textContent=text;for(const[k,v]of Object.entries(attrs))node.setAttribute(k,v);return node;};
const button=(text,fn,attrs={})=>{const node=el('button',text,{type:'button',...attrs});node.addEventListener('click',fn);return node;};
const pretty=value=>JSON.stringify(value,null,2);
export function mountDevelopmentHistory({host,context,client,onGoal,onLegacy}){
  let destroyed=false,token=0,stageToken=0,offset=0,scope='artifact',selection=null,scene=null,stages=[],cursor=0,playing=null,loadingStage=false,earlierCursor=null,graphFor=null,selectedRun=null;
  const status=el('p','',{role:'status'}),list=el('div','',{class:'dh-list'}),detail=el('section','',{class:'dh-detail','aria-label':'Szczegóły historii'}),
    graph=el('div','',{class:'dh-graph'}),architecture=el('section','',{class:'dh-architecture'}),browserHost=el('section'),stageStatus=el('p','',{class:'dh-stage-status'});
  const search=el('input','',{type:'search',placeholder:'Szukaj misji, celu lub gałęzi…','aria-label':'Szukaj w historii'});
  const controls=el('div','',{class:'ui-compact-toolbar'}),scopeButtons=[];
  for(const[value,label]of [['artifact','Artefakt'],['project','Projekt']]){const node=button(label,()=>{scope=value;offset=0;scopeButtons.forEach(b=>b.setAttribute('aria-pressed',String(b===node)));refresh();},{'aria-pressed':String(value===scope),'data-history-scope':value});scopeButtons.push(node);controls.append(node);}
  const next=button('Dalsze wpisy',()=>{offset+=50;refresh();}),previous=button('Poprzednie wpisy',()=>{offset=Math.max(0,offset-50);refresh();});
  controls.append(search,button('Odśwież',()=>refresh(),{'data-window-control':'refresh'}),previous,next);
  const slider=el('input','',{type:'range',min:'0',max:'0',value:'0','aria-label':'Etap historycznej misji'}),stageSelect=el('select','',{'aria-label':'Zapisany etap misji'}),timeline=el('nav','',{class:'dh-timeline','aria-label':'Odtwarzanie zapisanych scen'});
  const play=button('Odtwórz',()=>{if(playing){stop();return;}play.textContent='Pauza';playing=setInterval(()=>{if(loadingStage)return;if(cursor>=stages.length-1){stop();return;}chooseStage(cursor+1);},1100);});
  const older=button('Wcześniejsze etapy',()=>act(async()=>{const missionId=selection?.item.id,active=token;if(!missionId)return;const value=await client.historyTimeline(missionId,earlierCursor);if(destroyed||active!==token||selection?.item.id!==missionId)return;earlierCursor=value.next_before_revision;cursor+=value.items.length;stages=[...value.items,...stages];fillTimeline();slider.value=String(cursor);stageSelect.value=String(cursor);older.hidden=!value.has_more;}));
  timeline.append(button('←',()=>chooseStage(Math.max(0,cursor-1)),{'aria-label':'Poprzedni etap'}),play,button('→',()=>chooseStage(Math.min(stages.length-1,cursor+1)),{'aria-label':'Następny etap'}),slider,stageSelect,older);timeline.hidden=true;
  slider.addEventListener('input',()=>{stop();chooseStage(Number(slider.value));});stageSelect.addEventListener('change',()=>{stop();chooseStage(Number(stageSelect.value));});
  const identity=el('div','',{class:'ps-bound-identity',id:'dh-bound-identity','aria-live':'polite'});
  const workspace=el('section','',{class:'dh-workspace','aria-label':'Historyczny artefakt i scena'});workspace.append(identity,stageStatus,timeline,graph);
  const inspector=el('aside','',{class:'dh-inspector','aria-label':'Misje, źródła i dowody wybranego etapu'});inspector.append(el('h3','Wykonania'),controls,status,list,browserHost,detail,architecture);
  const layout=el('div','',{class:'dh-layout'});layout.append(workspace,inspector);
  const heading=el('div','',{class:'dh-heading'});heading.append(el('h2','Historia rozwoju'),el('p','Odtwarzanie odczytuje zapisane etapy. Wersja artefaktu pozostaje wspólna dla grafu, 3D i źródeł.'));
  host.replaceChildren(heading,layout);
  if(onLegacy)controls.append(button('Starszy widok aktywnej misji',onLegacy));
  const browser=mountArtifactBrowser({host:browserHost,onSelect:item=>{scene?.select(item.id);}});
  search.addEventListener('input',()=>{offset=0;refresh();});
  const ready=Promise.all([import('./problem-solving.js'),mountProcessScene({host:graph,id:'history',onSelect:node=>browser.select(node.id)})]).then(([module,controller])=>{if(destroyed){controller.destroy();return;}graphFor=module.problemScene;scene=controller;if(selectedRun)showScene(selectedRun.run,selectedRun.basis);else showScene({},{});}).catch(error=>{if(!destroyed)status.textContent='Scena niedostępna: '+(error.message||String(error));});
  function stop(){clearInterval(playing);playing=null;play.textContent='Odtwórz';}
  async function act(fn){try{await fn();}catch(error){stop();if(!destroyed)status.textContent=error.message||String(error);}}
  function showScene(run,basis){
    basis={...basis,historical:true,bound_subject:run.bound_subject};selectedRun={run,basis};browser.setData(run,basis);
    const subject=run.bound_subject,record=subject?.artifact;identity.dataset.primaryArtifactId=record?.id||'';identity.dataset.subjectRevision=String(record?.revision??'');identity.dataset.selectionDigest=subject?.selection_digest||'';identity.dataset.selectionStatus=subject?.status||'UNAVAILABLE';
    if(record)identity.replaceChildren(el('strong',record.name||record.id),el('span',record.id+' · r'+record.revision+' · '+(record.digest||subject.selection_digest||'').slice(0,12)),el('small','Zapis misji '+run.id+' · historyczna wersja artefaktu · pierwotny wybór: '+subject.origin));
    else identity.replaceChildren(el('strong',run.id?'Historyczny zapis bez pełnej materializacji artefaktu':'Wybierz misję i etap'),el('span',run.id?'Ten starszy zapis nie zawiera przypiętego obiektu głównego. Źródła i kandydaci poniżej pochodzą wyłącznie z tego zapisu.':'Scena nie podstawia bieżącego zaznaczenia.'));
    if(scene&&graphFor)scene.setData(graphFor(run),basis);
  }
  function fillTimeline(){stageSelect.replaceChildren(...stages.map((stage,index)=>el('option',(stage.step??0)+' · '+(stage.message||stage.state||'Zapis'),{value:index})));slider.max=String(Math.max(0,stages.length-1));}
  async function chooseStage(index){if(!selection||!stages[index]||destroyed)return;loadingStage=true;const current=++stageToken,missionToken=token,missionId=selection.item.id,stage=stages[index];cursor=index;slider.value=String(index);stageSelect.value=String(index);
    await act(async()=>{const value=await client.historySnapshot(missionId,stage.revision);if(destroyed||current!==stageToken||missionToken!==token||selection?.item.id!==missionId)return;showScene(value.run,value.basis);
      stageStatus.textContent='Etap '+(index+1)+' / '+stages.length+' · krok '+(value.run.step??0)+' · wersja '+value.revision+' · '+(value.run.state||'UNKNOWN')+' · zapis '+stage.created_at;
      detail.replaceChildren(el('h3',selection.item.goal||selection.item.id),el('p','Misja: '+value.run.id+' · stan: '+value.run.state+' · źródła: '+(value.run.source_effect||'NONE')+' · wynik zadeklarowany: '+Boolean(value.run.declared_outcome_verified)+' · cel potwierdzony: '+Boolean(value.run.goal_verified)));
      const raw=el('details');raw.append(el('summary','Stan i dowody tej wersji'),el('pre',pretty(value)));detail.append(raw);status.textContent='Historyczna scena odczytana. Odtwarzanie nie wykonuje działań.';
    });if(current===stageToken)loadingStage=false;}
  async function show(item){stop();const current=++token;stageToken++;loadingStage=false;selection=null;stages=[];timeline.hidden=true;detail.replaceChildren();stageStatus.textContent='Odczytuję zapis misji '+item.id;showScene({},{});await ready;if(destroyed||current!==token)return;status.textContent='Odczytuję historię…';await act(async()=>{
    const value=await client.historyDetail(item.id);if(destroyed||current!==token)return;selection={item,value};timeline.hidden=true;detail.replaceChildren(el('h3',item.goal||item.id));
    if(value.review){const r=value.review;const artifacts={base:{kind:'GIT_COMMIT',value:{commit:r.base}},proposal:{kind:'GIT_COMMIT',value:{commit:r.head}}};if(r.integration_commit&&r.integration_commit!==r.head)artifacts.integration={kind:'GIT_COMMIT',value:{commit:r.integration_commit}};
      showScene({id:r.id,artifacts,source_pins:{},calls:[]},{historical:true,revision:value.revision,qualification:'EXACT_GIT_OBJECT_LINEAGE'});stageStatus.textContent='Gałąź · '+r.state+' · '+r.branch;
      detail.append(el('p',r.source_scope));for(const change of value.comparison.items)detail.append(el('h4',change.path),el('pre',change.diff));
      if(r.remote_pr?.url)detail.append(el('a','Otwórz PR GitHub',{href:r.remote_pr.url,target:'_blank',rel:'noopener noreferrer'}));
      else if(r.repository_head&&['APPROVED','MERGED','FAST_FORWARDED'].includes(r.state))detail.append(button('Utwórz szkic PR na GitHub',()=>act(async()=>{if(!window.confirm('Opublikować gałąź w skonfigurowanym origin i utworzyć szkic PR?'))return;await client.remoteHistoryPR(r.id,value.revision);show(item);})));
      if(['MERGED','FAST_FORWARDED'].includes(r.state))detail.append(button('Wycofaj integrację',()=>act(async()=>{if(!window.confirm('Utworzyć commit wycofujący tę integrację po sprawdzeniu bieżących źródeł?'))return;await client.rollbackHistory(r.id,value.revision);await refresh();show(item);})));
      const raw=el('details');raw.append(el('summary','Przegląd, sprawdzenia i pochodzenie'),el('pre',pretty(value)));detail.append(raw);
    }else{const history=await client.historyTimeline(item.id);if(destroyed||current!==token)return;stages=history.items;earlierCursor=history.next_before_revision;older.hidden=!history.has_more;fillTimeline();timeline.hidden=!stages.length;
      if(stages.length)await chooseStage(stages.length-1);else{showScene(value.run,{historical:true,revision:value.revision});detail.append(el('pre',pretty(value)));}
    }
  });}
  architecture.append(el('p','Bieżący opis zewnętrznego kontekstu panelu jest osobnym odczytem i nie stanowi stanu historycznego etapu.'),button('Odczytaj bieżący opis kontekstu panelu',loadArchitecture));
  async function loadArchitecture(){await act(async()=>{const canonical=await window.LionFunctionalSpaces?.resolveContext(context),id=typeof canonical==='string'?canonical:canonical?.artifact_id;if(!id)return;
    const value=await client.historyArchitecture(id);if(destroyed)return;const model=value.model;architecture.replaceChildren();const content=el('details');content.append(el('summary','Bieżący opis kontekstu panelu · generacja '+model.generation.number),el('h4','Stan opisany'),el('p',model.present||'Brak opisu.'),el('h4','Planowana przyszłość'),el('p',model.future||'Brak planu.'),el('h4','Cel następnej generacji'),el('p',model.generation.goal||'Brak celu.'));
    const links=el('div','',{class:'ui-compact-toolbar'});links.append(button('Edytuj opis i plan',()=>act(()=>window.LionFunctionalSpaces.open({artifact_id:id,tab:'future'}))));if(model.generation.goal)links.append(button('Przenieś cel do Generacji',()=>onGoal?.(model.generation.goal)));content.append(links,el('p','Bieżący opis autora spoza historycznej wersji · '+model.currentness+' · nie potwierdza stanu wybranego etapu.'));architecture.append(content);
  });}
  let refreshToken=0;
  async function refresh(){const current=++refreshToken;if(scope==='artifact'&&!context?.subject?.ref){list.replaceChildren(el('p','Wybierz artefakt, aby odczytać jego historię, albo jawnie przełącz zakres na Projekt.'));status.textContent='Brak wskazanego artefaktu.';previous.disabled=true;next.disabled=true;return;}await act(async()=>{status.textContent='Odczytuję historię…';const value=await client.history(scope==='project'?null:context?.subject?.ref,offset,search.value.trim());if(destroyed||current!==refreshToken)return;
    list.replaceChildren();for(const item of value.items){const entry=button((item.kind==='STUDIO_GIT_REVIEW'?'Git · ':'Misja · ')+item.state+' · '+(item.goal||item.id),()=>show(item));entry.className='dh-entry';list.append(entry);}previous.disabled=offset===0;next.disabled=!value.has_more;status.textContent=value.total+' wpisów'+(value.coverage.truncated?' · ograniczony zakres listy':'');if(!value.items.length)list.append(el('p','Brak zapisanych wykonań w tym zakresie.'));
  });}
  return Object.freeze({refresh(){refresh();scene?.refreshLayout?.();},destroy(){destroyed=true;token++;stageToken++;refreshToken++;stop();scene?.destroy();browser.destroy();},getState(){return {selected:selection?.item?.id,offset,revision:stages[cursor]?.revision,view:scene?.getView()};}});
}
