/* Ephemeral descriptions and navigable projections of the same artifact identity. */
import {displayLayout} from './scene-clarity-geometry.js';
import {floatingGeometry,placeFloatingLabels} from './scene-floating-labels.js';
import {setWindowControl} from './workspace-shell.js';

const $=s=>document.querySelector(s),copy=x=>structuredClone(x);
const profiles={SPATIAL:'Przestrzeń',STRUCTURE:'Struktura',RELATIONS:'Relacje',BOARD:'Plansza'};
const kinds={namespace_reference:'Odniesienie do symbolu',document:'Dokument',code:'Kod',file:'Plik',directory:'Katalog',component:'Komponent',contract:'Kontrakt'};
let scene=null,host=null,compass=null,layer=null,leaders=null,catalog=null,status=null,contextStrip=null;
let profile='SPATIAL',labelMode='AUTO',query='',collapsed=false,advanced=true,layoutStamp='',viewScope='',networkAnchor=null;
let lastPlan=null,geometry=null,spatialCamera=null,mutating=false,resizeQueued=false,catalogKey='',lastVisibility=true,packingStamp='',lastComputeMs=0;
const cards=new Map(),paths=new Map(),sizes=new Map();
function element(tag,attrs={},text){const n=document.createElement(tag);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;}
function button(text,fn,attrs={}){const b=element('button',{type:'button',...attrs},text);b.addEventListener('click',()=>Promise.resolve().then(fn).catch(e=>say(e.message,true)));return b;}
function say(text,error=false){status.textContent=text;status.dataset.error=String(error);}
const active=()=>window.LionStudio?.getSceneContext?.()||{};
const chosen=()=>{const c=active();return ['artifact','face'].includes(c.selection?.type)?c.project?.artifacts?.find(a=>a.id===c.selection.id):null;};
function short(value,max=170){const text=String(value||'').replace(/\s+/g,' ').trim();return text.length>max?text.slice(0,max-1)+'…':text;}
function signature(){return JSON.stringify([scene.project.project_id,scene.scopeId,profile,networkAnchor,[...scene.nodes.values()].map(n=>[n.artifact.id,n.artifact.parent_id,n.size]),scene.relations.map(r=>[r.id,r.source?.artifact_id,r.target?.artifact_id])]);}
function updateLayout({fit=true}={}){
 if(!scene||mutating)return;const next=signature();if(next===layoutStamp)return;layoutStamp=next;
 const result=displayLayout([...scene.nodes.values()].map(n=>n.artifact),scene.relations,profile,networkAnchor);
 if(profile==='RELATIONS'&&!networkAnchor)networkAnchor=result.anchor_id;
 mutating=true;try{scene.setPresentationLayout(profile,result.positions,{fit});}finally{mutating=false;}
 compass.dataset.layoutBasis=result.basis;
 $('#abstract-compass-projection').textContent=profiles[profile];
 $('#abstract-compass-projection').title=result.basis;
}
function chooseProfile(next){
 if(!(next in profiles)||next===profile)return;
 if(profile==='SPATIAL')spatialCamera={yaw:scene.yaw,pitch:scene.pitch,mode:scene.mode};
 profile=next;lastPlan=null;packingStamp='';layoutStamp='';networkAnchor=chosen()?.id||null;
 updateLayout();
 if(profile==='SPATIAL'&&spatialCamera){scene.yaw=spatialCamera.yaw;scene.pitch=spatialCamera.pitch;scene.setMode(spatialCamera.mode);scene.fit();}
 refresh();say(profile==='SPATIAL'?'Przestrzeń modelu.':'Układ widoku · współrzędne modelu zachowane.');
}
function setAdvanced(open){advanced=Boolean(open);host.classList.toggle('clarity-advanced',advanced);$('#abstract-compass-advanced').setAttribute('aria-expanded',String(advanced));resize();}
function toggleCompass(){collapsed=!collapsed;compass.classList.toggle('compass-folded',collapsed);const b=$('#abstract-compass-collapse');b.setAttribute('aria-expanded',String(!collapsed));b.setAttribute('aria-label',collapsed?'Rozwiń kompas':'Zwiń kompas');b.title=b.getAttribute('aria-label');setWindowControl(b,collapsed?'expand':'collapse');resize();}
function asItem(label){const a=label.node.artifact,name=String(a.name||a.id),key=JSON.stringify([name,a.description,a.kind,a.revision]);
 let measure=sizes.get(key);if(!measure){const ctx=scene.ctx;ctx.save();ctx.font='600 12px system-ui, sans-serif';const textWidth=ctx.measureText(name).width;ctx.restore();
  const w=Math.max(76,Math.min(206,Math.ceil(textWidth)+18));measure={nameSize:{w,h:textWidth>w-18?37:23},detailSize:{w:228,h:82}};sizes.set(key,measure);}
 return {id:a.id,name,revision:a.revision??null,kind:a.kind||'artefakt',...measure,
  brief:short(a.description||kinds[a.kind]||a.kind),selected:['artifact','face'].includes(scene.selection?.type)&&scene.selection.id===a.id,
  hovered:['face','artifact'].includes(scene.hover?.type)&&scene.hover.id===a.id,hoveredFace:scene.hover?.type==='face'&&scene.hover.id===a.id,
  pin:scene.hover?.type==='artifact'&&scene.hover.id===a.id,heldExpanded:scene.hover?.type==='artifact'&&scene.hover.id===a.id&&lastPlan?.cards.some(c=>c.id===a.id&&c.expanded),focused:document.activeElement?.dataset.annotationFor===a.id,
  endpointRole:label.endpointRole,anchor:{x:label.anchor.x,y:label.anchor.y},solidBounds:label.solidBounds,project_id:scene.project.project_id,context:label.node.context};}
function obstacles(){const origin=host.getBoundingClientRect(),rows=[];
 for(const selector of ['#abstract-compass','.scene-title','.legend','#modeler-focus-tools','#scene-cad-panel','#scene-legend-navigation']){
  const n=host.querySelector(selector);if(!n||n.hidden||!n.getClientRects().length)continue;const r=n.getBoundingClientRect();
  rows.push({x:r.left-origin.left,y:r.top-origin.top,w:r.width,h:r.height});
 }return rows;
}
function bindReference(button,a){button.dataset.projectId=scene.project.project_id||'';button.dataset.projectRevision=String(scene.project.revision??'UNKNOWN');button.dataset.artifactRevision=String(a.revision??'UNKNOWN');}
function activateReference(button,id,{enter=false}={}){
 const a=scene.nodes.get(id)?.artifact;
 if(!a||button.dataset.projectId!==(scene.project.project_id||'')||button.dataset.projectRevision!==String(scene.project.revision??'UNKNOWN')||button.dataset.artifactRevision!==String(a.revision??'UNKNOWN')){
  say('Opis jest nieaktualny. Wskaż ponownie bieżący obiekt.',true);scene.requestDraw();return false;
 }
 return enter?(scene.enterArtifact(id),true):scene.selectFromAnnotation(id);
}
function createCard(id){
 const b=button('',()=>activateReference(b,id),{'data-annotation-for':id,'data-reference-kind':'VIEW_ANNOTATION_REFERENCE'});b.className='scene-annotation';
 const name=element('strong'),brief=element('span',{class:'annotation-brief'}),meta=element('small');b.append(name,brief,meta);
 b.addEventListener('pointerenter',()=>{if(scene.nodes.has(id)){scene.hover={type:'artifact',id};scene.requestDraw();}});
 b.addEventListener('pointerleave',()=>{if(scene.hover?.type==='artifact'&&scene.hover.id===id){scene.hover=null;scene.requestDraw();}});
 b.addEventListener('dblclick',()=>activateReference(b,id,{enter:true}));layer.append(b);cards.set(id,b);
 const group=document.createElementNS('http://www.w3.org/2000/svg','g'),line=document.createElementNS('http://www.w3.org/2000/svg','path'),point=document.createElementNS('http://www.w3.org/2000/svg','circle');
 group.dataset.annotationFor=id;group.dataset.referenceKind='VIEW_ANNOTATION_REFERENCE';point.setAttribute('r','2.2');group.append(line,point);leaders.append(group);paths.set(id,{group,line,point});return b;
}
function updateContext(){
 const s=scene.selection,h=scene.hover,artifact=['artifact','face'].includes(s?.type)?scene.nodes.get(s.id)?.artifact:null,relation=s?.type==='relation'?scene.relations.find(r=>r.id===s.id):null;
 const subject=artifact||relation,name=subject?.name||subject?.id||'Brak zaznaczenia',detail=subject?[subject.kind,subject.revision!=null?'R'+subject.revision:null,s?.type==='face'?'ściana '+s.face:null].filter(Boolean).join(' · '):'Wybierz artefakt lub relację';
 const text=(selector,value)=>{const n=contextStrip.querySelector(selector);if(n.textContent!==value)n.textContent=value;};
 text('#scene-context-name',name);text('#scene-context-revision',detail);
 contextStrip.querySelector('#scene-context-subject').title=subject?subject.id+' · projekt '+scene.project.project_id+' · rewizja projektu '+scene.project.revision:detail;
 const hovered=['artifact','face'].includes(h?.type)?scene.nodes.get(h.id)?.artifact:h?.type==='relation'?scene.relations.find(r=>r.id===h.id):null;
 text('#scene-context-hover',hovered?'Wskazujesz: '+scene.referenceCaption(h):'');
 contextStrip.querySelector('#scene-context-focus').disabled=!subject;
 contextStrip.dataset.projectId=scene.project.project_id||'';contextStrip.dataset.artifactId=artifact?.id||'';contextStrip.dataset.revision=String(subject?.revision??'');
}
function present(frame){
 updateContext();if(!geometry)return;
 if(frame.showLabels!==lastVisibility){labelMode=frame.showLabels?(labelMode==='HIDDEN'?'AUTO':labelMode):'HIDDEN';lastVisibility=frame.showLabels;$('#scene-legend-mode').value=labelMode;}
 const items=frame.labels.map(asItem),controls=[...obstacles(),...(frame.reserved||[])];
 const stamp=JSON.stringify([viewScope,scene.project.revision,profile,labelMode,geometry.width,geometry.height,controls,items.map(i=>[i.id,i.name,i.brief,i.revision,i.selected,i.hovered,i.hoveredFace,i.pin,i.heldExpanded,i.focused,i.endpointRole,i.anchor,i.solidBounds])]);
 if(stamp===packingStamp){if(catalog.open)renderCatalog();return;}packingStamp=stamp;
 const previous=(lastPlan?.cards||[]).map(c=>({id:c.id,w:c.w,h:c.h,dx:c.x-c.item.anchor.x,dy:c.y-c.item.anchor.y}));
 const started=performance.now(),plan=placeFloatingLabels(items,geometry,{obstacles:controls,previous,mode:labelMode});lastComputeMs=performance.now()-started;lastPlan=plan;
 const shown=new Set(plan.cards.map(c=>c.id));
 for(const [id,b]of cards)if(!shown.has(id)){b.remove();cards.delete(id);paths.get(id)?.group.remove();paths.delete(id);}
 for(const c of plan.cards){const b=cards.get(c.id)||createCard(c.id),item=c.item,text=short(item.name,220),brief=item.brief;
  if(b.children[0].textContent!==text)b.children[0].textContent=text;
  if(b.children[1].textContent!==brief)b.children[1].textContent=brief;
  const meta=(kinds[item.kind]||item.kind)+(item.revision!=null?' · R'+item.revision:'')+(item.endpointRole?' · '+item.endpointRole:'');
  if(b.children[2].textContent!==meta)b.children[2].textContent=meta;
  b.style.transform=`translate(${c.x}px,${c.y}px)`;b.style.width=c.w+'px';b.style.height=c.h+'px';
  b.dataset.selected=String(!!item.selected);b.dataset.expanded=String(c.expanded);b.dataset.offscreen=String(c.offscreen);bindReference(b,{revision:item.revision});
  b.title=item.name+'\n'+item.brief+'\n'+item.id+(item.revision!=null?' · R'+item.revision:'');
  b.setAttribute('aria-label',item.name+'. '+meta+'. '+item.brief);b.setAttribute('aria-pressed',String(!!item.selected));
  const {group,line,point}=paths.get(c.id);group.dataset.selected=String(!!item.selected);
  line.setAttribute('d',c.points.map((p,i)=>(i?'L':'M')+p.x.toFixed(2)+' '+p.y.toFixed(2)).join(' '));
  point.setAttribute('cx',c.points[0].x);point.setAttribute('cy',c.points[0].y);
 }
 const count=$('#scene-legend-count'),text=`Nazwy ${plan.cards.length}/${plan.eligible}`;
 if(count.textContent!==text)count.textContent=text;
 count.title=`${plan.omitted} nazw bez wolnego miejsca; ${plan.offscreen_anchors} obiektów poza kadrem. Pełny katalog: ${plan.total} obiektów.`;
 $('#scene-label-capacity').textContent=plan.omitted?`${plan.omitted} bez miejsca`:'';
 layer.dataset.visibleCount=String(plan.cards.length);layer.dataset.totalCount=String(plan.total);layer.dataset.projectId=scene.project.project_id||'';
 layer.dataset.profile=profile;layer.dataset.labelOverlaps=String(plan.metrics.label_overlaps);layer.dataset.obstacleOverlaps=String(plan.metrics.obstacle_overlaps);
 if(catalog.open)renderCatalog();
}
function renderCatalog(){
 const key=JSON.stringify([scene.project.project_id,scene.project.revision,scene.scopeId,scene.selection,query,[...scene.nodes.values()].map(n=>[n.artifact.id,n.artifact.revision,n.artifact.name,n.artifact.description])]);
 if(key===catalogKey)return;catalogKey=key;const list=$('#scene-legend-catalog-list');list.replaceChildren();
 const needle=$('#scene-legend-query').value.trim().toLocaleLowerCase();
 const rows=[...scene.nodes.values()].map(n=>n.artifact).filter(a=>!needle||[a.id,a.name,a.description].join(' ').toLocaleLowerCase().includes(needle));
 for(const a of rows){const b=button('',()=>{if(activateReference(b,a.id))catalog.close();},{'data-catalog-artifact':a.id});bindReference(b,a);
  b.append(element('strong',{},a.name||a.id),element('span',{},short(a.description||kinds[a.kind]||a.kind,350)),element('small',{},a.id+' · R'+(a.revision??'?')));list.append(b);}
 $('#scene-legend-catalog-status').textContent=rows.length+' z '+scene.nodes.size+' obiektów bieżącego zakresu.';
}
function resize(){if(resizeQueued||!scene)return;resizeQueued=true;requestAnimationFrame(()=>{
 resizeQueued=false;const compact=host.clientWidth<700;host.classList.toggle('clarity-compact',compact);
 geometry=floatingGeometry(host.clientWidth,host.clientHeight);
 host.style.setProperty('--compass-width',compact||collapsed?'42px':'154px');
 geometry.insets.left=compact||collapsed?60:170;
 const cad=host.querySelector('#scene-cad-panel');host.style.setProperty('--scene-cad-width',(advanced&&cad?cad.getBoundingClientRect().width:0)+'px');
 const origin=host.getBoundingClientRect();geometry.insets.bottom=Math.max(80,...['.legend','#scene-legend-navigation','#modeler-focus-tools'].map(selector=>{const n=host.querySelector(selector);return n&&!n.hidden&&n.getClientRects().length?host.clientHeight-(n.getBoundingClientRect().top-origin.top)+10:0;}));
 leaders.setAttribute('viewBox',`0 0 ${geometry.width} ${geometry.height}`);packingStamp='';
 scene.setAnnotationPresenter(present,geometry.insets);scene.resize();
 });}
function refresh(){if(!scene||mutating)return;
 const scope=JSON.stringify([scene.project.project_id,scene.scopeId]);if(scope!==viewScope){viewScope=scope;networkAnchor=null;layoutStamp='';lastPlan=null;packingStamp='';sizes.clear();query='';}
 updateLayout({fit:false});
 const c=active(),a=chosen(),parent=c.project?.artifacts?.find(x=>x.id===c.scope),n=c.project?.metadata?.navigation;
 const up=$('#abstract-compass-up');up.disabled=!c.transient&&!parent?.parent_id&&!n?.parent_id&&!c.scope;
 up.title=c.transient?'Wróć do perspektywy operatora':'Przejdź do zakresu nadrzędnego';
 $('#abstract-compass-inside').disabled=!a;$('#abstract-compass-relations').disabled=!a;
 $('#abstract-compass-source').disabled=!a||!(a.metadata?.self_source?.path||a.metadata?.source_workspace?.path||a.sources?.some(s=>s.path));
 $('#abstract-compass-identity').textContent=a?short(a.name||a.id,27):'Bieżący zakres';
 $('#abstract-compass-identity').title=a?a.id+' · R'+(a.revision??'?'):'Brak wybranego artefaktu';
 for(const b of compass.querySelectorAll('[data-representation]'))b.setAttribute('aria-pressed',String(b.dataset.representation===profile));
 scene.requestDraw();
}
function mount(){
 scene=window.LionStudio?.scene;host=$('#canvas-wrap');if(!scene||!host||$('#abstract-compass'))return;
 host.classList.add('scene-clarity-active','clarity-advanced');
 contextStrip=element('section',{id:'scene-context-strip',class:'scene-context-strip','aria-label':'Kontekst zaznaczenia i wskazania'});
 const subject=element('div',{id:'scene-context-subject',role:'status','aria-live':'polite'});subject.append(element('small',{},'ZAZNACZENIE'),element('strong',{id:'scene-context-name'},'Brak zaznaczenia'),element('span',{id:'scene-context-revision'}));
 contextStrip.append(subject,element('output',{id:'scene-context-hover'}),button('◎',()=>scene.focusSelection(),{id:'scene-context-focus',title:'Przybliż zaznaczenie (F)','aria-label':'Przybliż zaznaczenie'}));host.after(contextStrip);
 compass=element('aside',{id:'abstract-compass','aria-label':'Kompas abstraktu: zakres, źródło, relacje i wnętrze'});
 const head=element('header'),caption=element('span',{},'KOMPAS'),fold=button('',toggleCompass,{id:'abstract-compass-collapse','aria-expanded':'true','aria-label':'Zwiń kompas'});setWindowControl(fold,'collapse');head.append(caption,fold);
 const rose=element('div',{class:'abstract-compass-rose'});
 rose.innerHTML='<svg viewBox="0 0 144 128" aria-hidden="true"><path d="M72 18 126 64 72 110 18 64Z M72 18v92M18 64h108"/><path class="compass-core" d="m72 44 18 10v20l-18 10-18-10V54Z M54 54l18 10 18-10M72 64v20"/></svg>';
 rose.append(button('Nadrzędny',()=>active().transient?window.LionStudio.returnSelfProjection():window.LionStudio.executeAction('up'),{id:'abstract-compass-up'}),
  button('Źródło',()=>window.LionSourceExplorer?.inspectArtifact(copy(chosen())),{id:'abstract-compass-source'}),
  button('Relacje',()=>{networkAnchor=chosen()?.id||null;layoutStamp='';if(profile==='RELATIONS'){updateLayout();refresh();}else chooseProfile('RELATIONS');},{id:'abstract-compass-relations'}),
  button('Wnętrze',()=>{const a=chosen();if(a)scene.enterArtifact(a.id);},{id:'abstract-compass-inside'}),
  button('◎',()=>scene.fit(),{'aria-label':'Dopasuj bieżący zakres','title':'Dopasuj bieżący zakres',class:'compass-center'}));
 const identity=element('p',{id:'abstract-compass-identity'}),views=element('div',{class:'abstract-compass-views',role:'group','aria-label':'Perspektywa struktury'});
 for(const [id,name]of Object.entries(profiles))views.append(button(name,()=>chooseProfile(id),{'data-representation':id,'aria-pressed':String(id===profile),title:id==='SPATIAL'?'Przestrzeń i geometria modelu':id==='STRUCTURE'?'Diagram oparty na zadeklarowanym zawieraniu':id==='RELATIONS'?'Mapa połączeń: liczba krawędzi od wybranego obiektu':'Plansza obiektów uporządkowana po identyfikatorze'}));
 const meta=element('div',{class:'abstract-compass-meta'});meta.append(element('span',{id:'abstract-compass-projection'},'Przestrzeń'),button('Nawigator 3D',()=>setAdvanced(!advanced),{id:'abstract-compass-advanced','aria-expanded':'true','aria-controls':'scene-cad-panel'}));
 status=element('p',{id:'abstract-compass-status',role:'status','aria-live':'polite'},'Jedna tożsamość · różne perspektywy');
 compass.append(head,rose,identity,views,meta,status);host.append(compass);
 leaders=document.createElementNS('http://www.w3.org/2000/svg','svg');leaders.id='scene-annotation-leaders';leaders.setAttribute('aria-hidden','true');host.append(leaders);
 layer=element('section',{id:'scene-annotations','aria-label':'Legendy artefaktów. Linie są technicznymi odnośnikami opisu.'});host.append(layer);
 const navigation=element('nav',{id:'scene-legend-navigation','aria-label':'Czytanie opisów'}),count=button('',()=>{catalogKey='';renderCatalog();catalog.showModal();},{id:'scene-legend-count','aria-haspopup':'dialog','aria-controls':'scene-legend-catalog'});
 navigation.append(count,element('span',{id:'scene-label-capacity',role:'status'}));
 const modes=element('select',{'aria-label':'Widoczność opisów',id:'scene-legend-mode'});for(const [v,t]of [['AUTO','Nazwy i opis wyboru'],['NAMES','Same nazwy'],['SELECTED','Tylko wybór'],['HIDDEN','Bez nazw']])modes.append(element('option',{value:v},t));modes.addEventListener('change',()=>{labelMode=modes.value;scene.showLabels=labelMode!=='HIDDEN';lastVisibility=scene.showLabels;const legacy=$('#cad-labels');if(legacy)legacy.checked=scene.showLabels;packingStamp='';scene.requestDraw();});navigation.append(modes);host.append(navigation);
 catalog=element('dialog',{id:'scene-legend-catalog','aria-labelledby':'scene-legend-catalog-title'});
 const ch=element('header'),title=element('div');title.append(element('small',{},'WARSTWA OPISU · BIEŻĄCY ZAKRES'),element('h2',{id:'scene-legend-catalog-title'},'Legendy artefaktów'));
 const close=button('×',()=>catalog.close(),{'aria-label':'Zamknij katalog legend','data-window-control':'close'});ch.append(title,close);
 const search=element('input',{id:'scene-legend-query',type:'search',placeholder:'Nazwa, identyfikator lub opis…','aria-label':'Szukaj w legendach'});search.addEventListener('input',()=>{catalogKey='';renderCatalog();});
 catalog.append(ch,search,element('p',{id:'scene-legend-catalog-status',role:'status'}),element('div',{id:'scene-legend-catalog-list'}));document.body.append(catalog);
 host.addEventListener('lion:sceneerror',event=>say(event.detail.message,true));
 window.addEventListener('lion:statechange',refresh);window.addEventListener('lion:selfselection',refresh);window.addEventListener('lion:modeler-layout',resize);
 const observer=new ResizeObserver(resize);for(const n of [host,compass,contextStrip,host.querySelector('#scene-cad-panel'),host.querySelector('.scene-title')])if(n)observer.observe(n);
 scene.setAnnotationPresenter(present);refresh();resize();
 window.LionSceneClarity=Object.freeze({chooseProfile,setAdvanced,refresh,get profile(){return profile;},get metrics(){return lastPlan?copy({...lastPlan,compute_ms:lastComputeMs,cards:lastPlan.cards.map(c=>({id:c.id,x:c.x,y:c.y,w:c.w,h:c.h,expanded:c.expanded,reference_kind:c.reference_kind}))}):null;},get layout(){return {profile,basis:compass.dataset.layoutBasis,scope:viewScope,anchor_id:networkAnchor};}});
}
if(typeof document!=='undefined'){if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();}
