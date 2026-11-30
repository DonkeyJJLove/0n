/* Read-only schematic lens. A drawing, animation or proposal is never proof
 * that a mission succeeded. Coordinates and camera belong only to this lens. */
const clone=value=>structuredClone(value);
const finite=(value,fallback=0)=>Number.isFinite(value)?value:fallback;
const clamp=(value,min,max)=>Math.max(min,Math.min(max,value));
let graphInstance=0;
const captions={OUTCOME_UNKNOWN:'Wynik nieustalony · wymagany odczyt tej samej wysyłki',IN_PROGRESS:'Czekam na odpowiedź',ADMISSION_PENDING:'Czekam na dopuszczenie',
  COMPLETED:'Odpowiedź odebrana',ACCEPTED_FOR_EXECUTION:'Propozycja dopuszczona',REJECTED_PROPOSAL:'Propozycja odrzucona',
  PROPOSED:'Szkic zachowany',OPERATING:'Wykonuję działanie',FAILED:'Błąd wykonania',REJECTED:'Odmowa wykonania',
  UNKNOWN:'Stan nieoznaczony',TRUNCATED:'Odpowiedź ucięta',PASS:'Dowód potwierdzony',FAIL:'Sprawdzenie nieudane',
  CANCELLED:'Anulowano',TIMED_OUT:'Przekroczono czas',READY:'Przedmiot rozpoznany'};

export function graphNodePresentation(node={},basis={}){
  const declaredState=node.state||node.data?.proposal_status||node.data?.status;
  const state=declaredState||(node.kind==='ARTIFACT'?'READY':'UNKNOWN');
  const historical=Boolean(basis.historical),explicitWait=typeof node.waiting==='boolean'?node.waiting:null;
  const waiting=!historical&&Boolean(node.active)&&(explicitWait===null?state==='IN_PROGRESS':explicitWait&&state==='IN_PROGRESS');
  const kind=node.primary?'PRZEDMIOT PRACY':node.related?'ZALEŻNOŚĆ':node.kind==='DRONE'?'ROLA MODELU':
    node.kind==='WORKER'?'WYKONAWCA':node.id?.startsWith('source:')?'ŹRÓDŁO':node.id?.startsWith('artifact:')?'ARTEFAKT PROCESU':node.kind||'ARTEFAKT';
  // Retained IN_PROGRESS on an old call must not look like a currently running
  // operation. The original state is preserved in the inspectable node data.
  const retainedWait=state==='IN_PROGRESS'&&!node.active&&!historical;
  let status=waiting?'Czekam na odpowiedź':retainedWait?'Zapis oczekiwania · brak aktywnego wywołania':
    node.statusLabel||(!declaredState&&node.kind==='ARTIFACT'?(node.primary?'Przypięta wersja artefaktu':node.related?'Odrębny obiekt zależny':'Dane zachowane'):captions[state])||(node.primary?'Przypięta wersja artefaktu':node.related?'Odrębny obiekt zależny':state==='UNKNOWN'&&node.kind==='ARTIFACT'?'Dane zachowane':state);
  if(historical&&state==='IN_PROGRESS')status='Wtedy: czekano na odpowiedź';
  else if(historical&&node.active)status='Wtedy: '+status;
  return {state,kind,status,waiting,active:!historical&&Boolean(node.active),historical};
}

const laneFor=node=>node.kind==='DRONE'||node.kind==='WORKER'?1:node.id?.startsWith('artifact:')&&!node.primary&&!node.related?2:0;
const laneNames=['Przedmiot i źródła','Role i działania','Szkice i rezultaty'];
const lines=(text,width)=>Math.max(1,Math.ceil(String(text||'').length/Math.max(12,Math.floor(width/6.4))));
export function layoutProcessGraph(graph={},availableWidth=900){
  const width=Math.max(240,finite(availableWidth,900)),gap=10,margin=10,minCard=176;
  const lanes=[[],[],[]];for(const node of graph.nodes||[])lanes[laneFor(node)].push(node);
  const populated=lanes.map((nodes,id)=>({nodes,id})).filter(lane=>lane.nodes.length);
  const columns=Math.max(1,Math.floor((width-margin*2+gap)/(minCard+gap)));
  const positions=new Map(),headings=[];
  const heightFor=()=>108; // Status text never changes node geometry.
  function grid(lane,x,y,span,cardWidth){
    headings.push({id:lane.id,label:laneNames[lane.id],x,y:y+13});y+=25;
    let rowHeight=0,column=0;
    for(const node of lane.nodes){
      const left=x+column*(cardWidth+gap),height=heightFor(node,cardWidth),labelWidth=cardWidth-43;
      positions.set(node.id,{x:left,y,width:cardWidth,height,cx:left+18,cy:y+height/2,labelX:left+36,labelWidth});
      rowHeight=Math.max(rowHeight,height);column++;
      if(column===span){y+=rowHeight+gap;rowHeight=0;column=0;}
    }
    return y+rowHeight+margin;
  }
  let height=margin;
  if(columns===3&&populated.length===3&&lanes[0].length>Math.max(3,lanes[1].length+lanes[2].length)){
    // A crowded source lane gets two columns even when only three fit.
    // The small role/result groups share a labelled right-hand rail.
    const cardWidth=(width-margin*2-gap*2)/3;
    height=grid(populated[0],margin,margin,2,cardWidth);
    let y=margin;for(const lane of populated.slice(1))y=grid(lane,margin+2*(cardWidth+gap),y,1,cardWidth)+8;
    height=Math.max(height,y);
  }else if(columns>=populated.length&&populated.length){
    // Allocate the spare columns to the crowded semantic lane. Sources can
    // occupy several columns while roles and results keep their own heading.
    const spans=populated.map(()=>1);
    for(let free=columns-populated.length;free>0;free--){
      let best=-1,pressure=1;
      populated.forEach((lane,i)=>{const need=lane.nodes.length/spans[i];if(need>pressure){best=i;pressure=need;}});
      if(best<0)break;spans[best]++;
    }
    const used=spans.reduce((a,b)=>a+b,0),cardWidth=(width-margin*2-gap*(used-1))/used;
    let x=margin;
    populated.forEach((lane,i)=>{height=Math.max(height,grid(lane,x,margin,spans[i],cardWidth));x+=spans[i]*(cardWidth+gap);});
  }else{
    // Narrow scenes retain all semantic groups as row-major grids.
    const cardWidth=(width-margin*2-gap*(columns-1))/columns;
    for(const lane of populated)height=grid(lane,margin,height,columns,cardWidth)+8;
  }
  return {width,height:Math.max(180,height),positions,headings};
}

export function projectedSchematic(geometry,center=[0,0],radius=12){
  if(!geometry?.vertices||!geometry?.faces)return [];
  const projected=geometry.vertices.map(([x,y,z])=>[center[0]+(x*.82+z*.4)*radius,center[1]+(y*.77-z*.28)*radius]);
  return geometry.faces.filter(face=>face.normal[0]*.4+face.normal[1]*-.28+face.normal[2]*.82>0)
    .sort((a,b)=>(a.centroid[0]*.4-a.centroid[1]*.28+a.centroid[2]*.82)-(b.centroid[0]*.4-b.centroid[1]*.28+b.centroid[2]*.82))
    .map(face=>({id:face.face_id,points:face.vertices.map(index=>projected[index].slice())}));
}

export function mountProcessGraph({host,geometry,onSelect,viewState={},toolbarHost=null,compactControls=false}={}){
  const doc=host.ownerDocument||document;
  const el=(tag,text='',attrs={})=>{const node=doc.createElement(tag);node.textContent=text;for(const[k,v]of Object.entries(attrs))node.setAttribute(k,String(v));return node;};
  const svgEl=(tag,attrs={})=>{const node=doc.createElementNS('http://www.w3.org/2000/svg',tag);for(const[k,v]of Object.entries(attrs))node.setAttribute(k,String(v));return node;};
  let graph={nodes:[],edges:[]},basis={},selection=null,disposed=false,layout=null,drag=null,restoring=false,resizeFrame=null,lastRenderedWidth=null;
  const measuredWidth=()=>surface.clientWidth||host.clientWidth||900;
  const itemNodes=new Map(),edgeNodes=new Map(),headerNodes=new Map(),arrowId='pg-arrow-'+(++graphInstance);
  viewState.zoom=clamp(finite(viewState.zoom,1),.5,2.5);
  const toolbar=el('div','',{class:'pg-toolbar','aria-label':'Nawigacja grafu 2D'}),surface=el('div','',{class:'pg-surface',tabindex:'0','aria-label':'Graf 2D. Przeciągnij tło, aby przesunąć. Plus i minus powiększają, Home dopasowuje.'}),
    svg=svgEl('svg',{class:'pg-svg',role:'group','aria-label':'Schemat artefaktów, ról i działań tej samej misji'}),edgeLayer=svgEl('g',{class:'pg-edges'}),nodeLayer=svgEl('g',{class:'pg-nodes'}),headingLayer=svgEl('g'),
    zoomReadout=el('output','100%',{class:'pg-zoom-value','aria-label':'Skala grafu 2D'}),info=el('output','',{'aria-live':'polite',class:'pg-inspection'}),search=el('input','',{type:'search',placeholder:'Znajdź w grafie…','aria-label':'Znajdź artefakt lub rolę w grafie'});
  const btn=(text,fn,label)=>{const button=el('button',text,{type:'button','aria-label':label||text});button.addEventListener('click',fn);toolbar.append(button);return button;};
  if(!compactControls){btn('−',()=>zoom(1/1.2),'Oddal graf 2D');btn('+',()=>zoom(1.2),'Przybliż graf 2D');btn('Dopasuj graf',fit);}
  const zoomReset=btn('',fit,'Przywróć skalę grafu 2D do 100%');zoomReset.classList.add('pg-zoom-reset');
  const zoomIcon=svgEl('svg',{viewBox:'0 0 20 20',width:'14',height:'14','aria-hidden':'true',focusable:'false'});
  zoomIcon.append(svgEl('circle',{cx:'8',cy:'8',r:'5',fill:'none',stroke:'currentColor','stroke-width':'1.4'}),
    svgEl('path',{d:'M 12 12 L 17 17 M 5.5 8 H 10.5',fill:'none',stroke:'currentColor','stroke-width':'1.4','stroke-linecap':'round'}));
  zoomReset.append(zoomIcon,zoomReadout);toolbar.append(search);btn(compactControls?'⌕':'Znajdź',find,'Znajdź w grafie');
  const defs=svgEl('defs'),arrow=svgEl('marker',{id:arrowId,viewBox:'0 0 10 10',refX:'9',refY:'5',markerWidth:'6',markerHeight:'6',orient:'auto-start-reverse'});arrow.append(svgEl('path',{d:'M 0 0 L 10 5 L 0 10 Z',fill:'#608e9e'}));defs.append(arrow);
  svg.append(defs,edgeLayer,nodeLayer,headingLayer);surface.append(svg);host.replaceChildren(...(toolbarHost?[surface,info]:[toolbar,surface,info]));if(toolbarHost)toolbarHost.append(toolbar);
  search.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();find();}});
  surface.addEventListener('scroll',()=>{if(!restoring){viewState.left=surface.scrollLeft;viewState.top=surface.scrollTop;}});
  surface.addEventListener('pointerdown',event=>{if(event.button!==0||event.target.closest('[data-node-id],[data-relation-id]'))return;drag={id:event.pointerId,x:event.clientX,y:event.clientY,left:surface.scrollLeft,top:surface.scrollTop};surface.setPointerCapture(event.pointerId);surface.classList.add('pg-panning');event.preventDefault();});
  surface.addEventListener('pointermove',event=>{if(drag?.id!==event.pointerId)return;surface.scrollLeft=drag.left+drag.x-event.clientX;surface.scrollTop=drag.top+drag.y-event.clientY;});
  const release=event=>{if(drag?.id!==event.pointerId)return;drag=null;surface.classList.remove('pg-panning');if(surface.hasPointerCapture(event.pointerId))surface.releasePointerCapture(event.pointerId);};
  surface.addEventListener('pointerup',release);surface.addEventListener('pointercancel',release);surface.addEventListener('lostpointercapture',release);
  surface.addEventListener('wheel',event=>{if(!event.ctrlKey)return;event.preventDefault();zoom(event.deltaY<0?1.12:1/1.12);},{passive:false});
  surface.addEventListener('keydown',event=>{if(event.target!==surface)return;
    const key=event.key;if(['+','=','-','Home','ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(key))event.preventDefault();
    if(key==='+'||key==='=')zoom(1.2);else if(key==='-')zoom(1/1.2);else if(key==='Home')fit();
    else if(key==='ArrowLeft')surface.scrollLeft-=80;else if(key==='ArrowRight')surface.scrollLeft+=80;
    else if(key==='ArrowUp')surface.scrollTop-=80;else if(key==='ArrowDown')surface.scrollTop+=80;
  });
  function choose(node,type='artifact'){selection={id:node.id,type};render();onSelect?.(clone(selection));focusSelection();}
  function find(){const q=search.value.trim().toLocaleLowerCase();if(!q)return;const node=graph.nodes.find(node=>[node.label,node.id,node.description].some(value=>String(value||'').toLocaleLowerCase().includes(q)));
    if(node){choose(node);itemNodes.get(node.id)?.group.focus({preventScroll:true});}else info.textContent='Brak pasującego artefaktu lub roli w tym zapisie.';}
  function zoom(factor){const before=viewState.zoom,after=clamp(before*factor,.5,2.5);if(after===before)return;
    const cx=(surface.scrollLeft+surface.clientWidth/2)/before,cy=(surface.scrollTop+surface.clientHeight/2)/before;viewState.zoom=after;render();surface.scrollLeft=cx*after-surface.clientWidth/2;surface.scrollTop=cy*after-surface.clientHeight/2;}
  function fit(){if(disposed)return;viewState.zoom=1;viewState.left=0;viewState.top=0;render();surface.scrollLeft=0;surface.scrollTop=0;}
  function focusSelection(){if(!selection||!layout)return;const p=layout.positions.get(selection.id);if(p){surface.scrollLeft=Math.max(0,(p.x+p.width/2)*viewState.zoom-surface.clientWidth/2);surface.scrollTop=Math.max(0,(p.y+p.height/2)*viewState.zoom-surface.clientHeight/2);}}
  function activateWithKeyboard(group,action){group.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();event.stopPropagation();action();}});}
  function render(){
    if(disposed)return;const availableWidth=measuredWidth();lastRenderedWidth=availableWidth;layout=layoutProcessGraph(graph,availableWidth);
    svg.setAttribute('viewBox','0 0 '+layout.width+' '+layout.height);svg.setAttribute('width',String(layout.width*viewState.zoom));svg.setAttribute('height',String(layout.height*viewState.zoom));svg.style.width=layout.width*viewState.zoom+'px';svg.style.height=layout.height*viewState.zoom+'px';zoomReadout.textContent=Math.round(viewState.zoom*100)+'%';
    zoomReset.title='Graf 2D · '+zoomReadout.textContent+' · przywróć 100%';
    host.dataset.historical=String(Boolean(basis.historical));const retained=new Set(),retainedEdges=new Set(),retainedHeaders=new Set();
    for(const heading of layout.headings){retainedHeaders.add(heading.id);let text=headerNodes.get(heading.id);if(!text){text=svgEl('text',{class:'pg-lane-title'});headingLayer.append(text);headerNodes.set(heading.id,text);}text.setAttribute('x',heading.x);text.setAttribute('y',heading.y);text.textContent=heading.label;}
    for(const[id,node]of headerNodes)if(!retainedHeaders.has(id)){node.remove();headerNodes.delete(id);}
    for(const edge of graph.edges||[]){const a=layout.positions.get(edge.from),b=layout.positions.get(edge.to);if(!a||!b||basis.relations===false)continue;
      const id=edge.id||edge.from+'→'+edge.to;retainedEdges.add(id);let item=edgeNodes.get(id);
      if(!item){const group=svgEl('g',{'data-relation-id':id,class:'pg-edge-group',role:'button',tabindex:'0'}),line=svgEl('path',{fill:'none'}),hit=svgEl('path',{class:'pg-edge-hit',fill:'none',stroke:'transparent','stroke-width':'14'}),title=svgEl('title');group.append(line,hit,title);edgeLayer.append(group);item={group,line,hit,title,edge};edgeNodes.set(id,item);const activate=()=>choose({...item.edge,id},'relation');group.addEventListener('click',activate);activateWithKeyboard(group,activate);}
      item.edge=edge;const sx=a.x+a.width,sy=a.cy,tx=b.x,ty=b.cy,sameColumn=Math.abs(a.x-b.x)<10,
        d=sameColumn?'M '+a.x+' '+a.cy+' C '+(a.x-18)+' '+a.cy+', '+(b.x-18)+' '+b.cy+', '+b.x+' '+b.cy:
        'M '+sx+' '+sy+' C '+(sx+30)+' '+sy+', '+(tx-30)+' '+ty+', '+tx+' '+ty;
      const active=!basis.historical&&Boolean(edge.active);item.line.setAttribute('d',d);item.line.setAttribute('marker-end','url(#'+arrowId+')');item.hit.setAttribute('d',d);item.line.setAttribute('class','pg-edge'+(active?' pg-edge-active':'')+(selection?.type==='relation'&&selection.id===id?' pg-edge-selected':''));
      item.title.textContent=(edge.label||edge.kind||'Powiązanie')+' · '+edge.from+' → '+edge.to;item.group.setAttribute('aria-label',item.title.textContent);item.group.setAttribute('aria-pressed',String(selection?.type==='relation'&&selection.id===id));
    }
    for(const[id,item]of edgeNodes)if(!retainedEdges.has(id)){item.group.remove();edgeNodes.delete(id);}
    for(const node of graph.nodes||[]){retained.add(node.id);const p=layout.positions.get(node.id),presentation=graphNodePresentation(node,basis);let item=itemNodes.get(node.id);
      if(!item){const group=svgEl('g',{'data-node-id':node.id,role:'button',tabindex:'0'}),back=svgEl('rect',{rx:'10'}),solid=svgEl('g',{class:'pg-solid'}),orbit=svgEl('circle',{class:'pg-orbit',fill:'none'}),leader=svgEl('path',{class:'pg-leader',fill:'none'}),
        label=svgEl('foreignObject',{class:'pg-label'}),body=el('div','',{class:'pg-callout'}),kind=el('small','',{class:'pg-kind'}),name=el('strong','',{class:'pg-name'}),description=el('span','',{class:'pg-description'}),status=el('span','',{class:'pg-status'}),version=el('small','',{class:'pg-version'}),title=svgEl('title');
        body.append(kind,name,description,status,version);label.append(body);group.append(back,leader,orbit,solid,label,title);nodeLayer.append(group);item={group,back,solid,orbit,leader,label,kind,name,description,status,version,title,node};itemNodes.set(node.id,item);const action=()=>choose(item.node);group.addEventListener('click',action);activateWithKeyboard(group,action);}
      item.node=node;const selected=selection?.type==='artifact'&&selection.id===node.id;
      item.group.setAttribute('class','pg-node'+(node.primary?' pg-primary':'')+(node.related?' pg-related':'')+(selected?' pg-selected':'')+(presentation.active?' pg-active':'')+(presentation.waiting?' pg-waiting':''));
      item.group.setAttribute('data-node-kind',node.kind||'ARTIFACT');item.group.setAttribute('data-status',presentation.state);item.group.setAttribute('data-waiting',String(presentation.waiting));
      if(node.kind==='ARTIFACT')item.group.setAttribute('data-artifact-id',node.id);else item.group.removeAttribute('data-artifact-id');
      item.group.setAttribute('aria-pressed',String(selected));item.group.setAttribute('aria-label',[node.label,presentation.kind,presentation.status,node.revision===undefined?'':'rewizja '+node.revision].filter(Boolean).join(' · '));
      for(const[key,value]of Object.entries({x:p.x,y:p.y,width:p.width,height:p.height}))item.back.setAttribute(key,String(value));
      for(const[key,value]of Object.entries({x:p.labelX,y:p.y+5,width:p.labelWidth-5,height:p.height-10}))item.label.setAttribute(key,String(value));
      item.orbit.setAttribute('cx',p.cx);item.orbit.setAttribute('cy',p.cy);item.orbit.setAttribute('r','17');item.orbit.style.transformOrigin=p.cx+'px '+p.cy+'px';
      item.leader.setAttribute('d','M '+(p.cx+14)+' '+p.cy+' H '+(p.labelX-8));
      item.kind.textContent=presentation.kind;item.name.textContent=node.label||node.id;item.description.textContent=String(node.description||'').length>145?String(node.description).slice(0,144)+'… (wybierz szczegóły)':node.description||'';item.status.textContent=presentation.status;
      item.version.textContent=[node.revision===undefined?'':'r'+node.revision,node.artifactKind||node.artifact?.kind||node.data?.kind,node.data?.sha256?'sha256 '+String(node.data.sha256).slice(0,12):'',node.data?.provider,node.data?.id&&node.kind!=='ARTIFACT'?node.data.id:''].filter(Boolean).join(' · ');
      item.title.textContent=[node.label,node.id,node.description,presentation.status,node.data?.id].filter(Boolean).join('\n');
      const shapeKey=JSON.stringify([p.cx,p.cy,node.primary]);if(item.shapeKey!==shapeKey){item.shapeKey=shapeKey;item.solid.replaceChildren();for(const face of projectedSchematic(geometry,[p.cx,p.cy],node.primary?7:6))item.solid.append(svgEl('polygon',{points:face.points.map(point=>point.join(',')).join(' '),'data-face-id':face.id}));}
    }
    for(const[id,item]of itemNodes)if(!retained.has(id)){item.group.remove();itemNodes.delete(id);}
    if(!graph.nodes?.length){info.textContent='Brak zmaterializowanego artefaktu i danych procesu.';}
    else if(selection){const node=graph.nodes.find(node=>node.id===selection.id),edge=(graph.edges||[]).find(edge=>edge.id===selection.id);info.textContent=node?[node.label,node.id,node.description,graphNodePresentation(node,basis).status].filter(Boolean).join(' · '):edge?(edge.label||edge.kind||'Relacja')+' · '+edge.from+' → '+edge.to:'Wybierz symbol, aby zobaczyć jego dane.';}
    else info.textContent='Symbole pokazują zachowane dane. Wybór w grafie nie zmienia celu misji.';
  }
  // SVG height can change the scroller's scrollbar and therefore its width.
  // Never write layout inside ResizeObserver delivery, and ignore height-only
  // notifications because graph layout depends on available width alone.
  const observer=typeof ResizeObserver==='function'?new ResizeObserver(()=>{
    if(disposed||measuredWidth()===lastRenderedWidth||resizeFrame!==null)return;
    resizeFrame=requestAnimationFrame(()=>{resizeFrame=null;if(!disposed&&measuredWidth()!==lastRenderedWidth)render();});
  }):null;observer?.observe(surface);
  return Object.freeze({setData(value,context={},selected=null){graph=value||{nodes:[],edges:[]};basis=context;selection=selected;render();restoring=true;surface.scrollLeft=finite(viewState.left);surface.scrollTop=finite(viewState.top);restoring=false;},
    refresh(){render();},select(chosen,{focus=false}={}){selection=chosen;render();if(focus)focusSelection();},fit,zoom,
    getView(){return {zoom:viewState.zoom,left:surface.scrollLeft,top:surface.scrollTop};},
    destroy(){disposed=true;if(resizeFrame!==null)cancelAnimationFrame(resizeFrame);resizeFrame=null;observer?.disconnect();toolbar.remove();host.replaceChildren();}});
}
