import {setWindowControl} from './workspace-shell.js';
/* Local CAD controls for CanvasScene. Camera changes never change contracts;
 * object edits pass through LionStudio's undo/revision/navigation-draft path. */
const host=document.getElementById('canvas-wrap');
if(host){
  const panel=document.createElement('section');
  panel.id='scene-cad-panel';panel.className='cad-panel';panel.setAttribute('aria-label','Manipulator sceny i artefaktów 3D');
  panel.innerHTML=`
    <div class="cad-heading"><span class="cad-drag-handle" tabindex="0" role="button" aria-label="Przesuń manipulator: przeciągnij lub użyj strzałek" title="Przeciągnij panel · strzałki przesuwają · Home przywraca pozycję">⠿ NAWIGATOR 3D</span><button type="button" id="cad-back" data-cad="back" title="Wróć do poprzedniego widoku" disabled>← Wróć</button><button type="button" data-cad="fit" title="Dopasuj zakres (Home)" aria-label="Dopasuj zakres">⊞</button><button type="button" data-cad="collapse" aria-expanded="true" aria-controls="cad-body" title="Zwiń panel" aria-label="Zwiń manipulator">−</button></div>
    <div class="cad-body" id="cad-body">
      <div class="cad-orientation" aria-label="Orientacja kamery: sześcian"><svg class="cad-polyhedron" viewBox="-48 -48 96 96" role="img" aria-label="Sześcian orientacji: 6 ścian, 8 wierzchołków, 12 krawędzi" data-geometry-profile="cube-6"></svg><div class="cad-view-presets"><button type="button" data-view="front" title="Widok z przodu">PRZÓD</button><button type="button" data-view="top" title="Widok z góry">GÓRA</button><button type="button" data-view="right" title="Widok z prawej">PRAWO</button></div><output id="cad-orientation-readout" aria-label="Obrót kamery"></output><div class="cad-axis-legend"><span>X</span><span>Y</span><span>Z</span></div></div>
      <label class="cad-sr" for="cad-preset">Widok kamery</label><select id="cad-preset"><option value="iso">Izometryczny</option><option value="front">Przód</option><option value="back">Tył</option><option value="left">Lewo</option><option value="right">Prawo</option><option value="top">Góra</option><option value="bottom">Dół</option></select>
      <div class="cad-tools" role="group" aria-label="Tryb manipulacji"><button type="button" data-mode="orbit" id="orbit-btn" aria-pressed="true" title="Orbita kamery (O)">↻ Orbita</button><button type="button" data-mode="pan" aria-pressed="false" title="Przesuwanie kamery (P / Shift + przeciąganie)">✥ Pan</button><button type="button" data-cad="focus" title="Zbliż zaznaczenie (F)">◎ Cel</button><button type="button" data-cad="home" title="Izometria i cały bieżący zakres">⌂ Home</button><button type="button" data-cad="zoom-in" title="Przybliż (+)">＋</button><button type="button" data-cad="zoom-out" title="Oddal (−)">−</button></div>
      <details id="cad-object-tools"><summary>Manipulator obiektu</summary><p id="cad-selection" class="cad-selection">Wybierz artefakt</p><div class="cad-tools" role="group" aria-label="Transformacja obiektu"><button type="button" data-mode="move" id="move-btn" aria-pressed="false" title="Przesunięcie obiektu (G)">↔ Ruch</button><button type="button" data-mode="rotate" aria-pressed="false" title="Obrót obiektu (R)">⟳ Obrót</button><button type="button" data-mode="scale" aria-pressed="false" title="Rozmiar obiektu (S)">◇ Skala</button></div><div class="cad-options"><label>Oś<select id="cad-axis"><option value="screen">Ekran</option><option value="x">X</option><option value="y">Y</option><option value="z">Z</option></select></label><label class="cad-snap"><input id="cad-snap" type="checkbox" checked>Snap</label><label>Krok<input id="cad-step" type="number" value="1" min="0.001" max="10000" step="any"></label></div><label class="cad-sr" for="cad-property">Właściwość liczbowa</label><select id="cad-property"><option value="position">Położenie X / Y / Z</option><option value="rotation">Obrót X / Y / Z (°)</option><option value="size">Rozmiar bryły</option></select><div class="cad-values"><label>X<input id="cad-x" type="number" step="any"></label><label>Y<input id="cad-y" type="number" step="any"></label><label>Z<input id="cad-z" type="number" step="any"></label></div><div class="cad-tools"><button type="button" data-cad="apply" class="cad-apply">Zastosuj</button><button type="button" data-cad="undo" title="Cofnij zmianę (Ctrl+Z)">↶</button><button type="button" data-cad="redo" title="Ponów zmianę (Ctrl+Shift+Z)">↷</button></div><p class="cad-note">Osie są globalne. Ruch: krok, obrót: 15°, skala: 0,1. Esc anuluje przeciąganie.</p></details>
      <details id="cad-view-tools"><summary>Widoczność i relacje</summary><label class="cad-sr" for="cad-view-mode">Rodzaj widoku</label><select id="cad-view-mode"><option value="model">Bryły i relacje</option><option value="relations">Sieć relacji</option><option value="relation">Tylko jedna relacja</option></select><label class="cad-field-label" for="cad-relation">Zaznacz relację na scenie</label><select id="cad-relation"><option value="">Wybierz relację…</option></select><p id="cad-relation-detail" class="cad-relation-detail" aria-live="polite" hidden></p><div class="cad-tools cad-relation-actions"><button type="button" data-cad="relation-focus" title="Przybliż oba końce wybranej relacji">◎ Oba końce</button><button type="button" data-cad="isolate" title="Pokaż wybraną relację i jej końce">Izoluj</button></div><div class="cad-toggles"><label><input id="cad-grid" type="checkbox" checked>Siatka</label><label><input id="cad-labels" type="checkbox" checked>Nazwy</label></div><button type="button" data-cad="restore">Przywróć zakres</button></details>
      <div class="cad-footer"><output id="cad-status" aria-live="polite">Kamera lokalna</output></div>
    </div>`;
  host.append(panel);
  const $=s=>panel.querySelector(s),api=()=>window.LionStudio,scene=()=>api()?.scene;
  const glyph=$('.cad-polyhedron'),faceNodes=[];
  // The camera glyph is a view control, separate from the artifact geometry.
  // Its eight shared vertices and six quads never replace CanvasScene.GEOMETRY.
  const orientationGeometry={
    vertices:[[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]],
    faces:[
      {face_id:'axis-z-minus',vertices:[0,3,2,1],normal:[0,0,-1],axis:2},
      {face_id:'axis-z-plus',vertices:[4,5,6,7],normal:[0,0,1],axis:2},
      {face_id:'axis-y-minus',vertices:[0,1,5,4],normal:[0,-1,0],axis:1},
      {face_id:'axis-y-plus',vertices:[3,7,6,2],normal:[0,1,0],axis:1},
      {face_id:'axis-x-minus',vertices:[0,4,7,3],normal:[-1,0,0],axis:0},
      {face_id:'axis-x-plus',vertices:[1,2,6,5],normal:[1,0,0],axis:0}
    ]
  };
  for(const face of orientationGeometry.faces){
    face.centroid=face.normal;
    const polygon=document.createElementNS('http://www.w3.org/2000/svg','polygon');
    polygon.dataset.face=face.face_id;polygon.dataset.shape='square';
    polygon.setAttribute('aria-label',['X','Y','Z'][face.axis]+(face.normal[face.axis]>0?' +':' −'));
    glyph.append(polygon);faceNodes.push({face,polygon});
  }
  function drawOrientation(s){
    if(!orientationGeometry)return;
    const cy=Math.cos(s.yaw),sy=Math.sin(s.yaw),cp=Math.cos(s.pitch),sp=Math.sin(s.pitch);
    const rotate=([x,y,z])=>[x*cy-z*sy,y*cp-(x*sy+z*cy)*sp,y*sp+(x*sy+z*cy)*cp];
    const points=orientationGeometry.vertices.map(rotate);
    for(const {face,polygon} of [...faceNodes].sort((a,b)=>rotate(a.face.centroid)[2]-rotate(b.face.centroid)[2])){
      const depth=rotate(face.normal)[2];polygon.style.display=depth>0?'':'none';
      polygon.setAttribute('points',face.vertices.map(i=>`${points[i][0]*24},${-points[i][1]*24}`).join(' '));
      polygon.setAttribute('fill',['#995264','#397661','#386f93'][face.axis]);glyph.append(polygon);
    }
  }
  let dockPosition=null,dockDrag=null;
  const heading=$('.cad-heading'),handle=$('.cad-drag-handle');
  function positionDock(x,y){
    const w=host.clientWidth,h=host.clientHeight;
    if(panel.dataset.floating!=='true'){
      const origin=dockOrigin();panel.dataset.dockMargin=String(Math.max(0,w-origin.x-panel.offsetWidth));
      panel.dataset.floating='true';
    }
    dockPosition={x:Math.max(4,Math.min(x,Math.max(4,w-panel.offsetWidth-4))),y:Math.max(4,Math.min(y,Math.max(4,h-panel.offsetHeight-4)))};
    panel.style.left=dockPosition.x+'px';panel.style.top=dockPosition.y+'px';panel.style.right='auto';
    const s=scene();if(s){s.updateViewport();s.requestDraw();}
  }
  function dockOrigin(){const r=panel.getBoundingClientRect(),h=host.getBoundingClientRect();return {x:r.left-h.left-host.clientLeft,y:r.top-h.top-host.clientTop};}
  heading.addEventListener('pointerdown',event=>{
    if(event.button!==0||event.target.closest('button'))return;
    const origin=dockOrigin();dockDrag={id:event.pointerId,x:event.clientX,y:event.clientY,origin};
    heading.setPointerCapture(event.pointerId);panel.classList.add('cad-dragging');event.preventDefault();event.stopPropagation();
  });
  heading.addEventListener('pointermove',event=>{if(dockDrag?.id!==event.pointerId)return;
    positionDock(dockDrag.origin.x+event.clientX-dockDrag.x,dockDrag.origin.y+event.clientY-dockDrag.y);event.stopPropagation();});
  function endDockDrag(event,cancel=false){if(dockDrag?.id!==event.pointerId)return;
    const prior=dockDrag;dockDrag=null;if(cancel)positionDock(prior.origin.x,prior.origin.y);
    panel.classList.remove('cad-dragging');if(heading.hasPointerCapture(event.pointerId))heading.releasePointerCapture(event.pointerId);event.stopPropagation();}
  heading.addEventListener('pointerup',event=>endDockDrag(event));
  heading.addEventListener('pointercancel',event=>endDockDrag(event,true));
  heading.addEventListener('lostpointercapture',event=>endDockDrag(event,true));
  handle.addEventListener('keydown',event=>{
    const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
    if(delta){const p=dockOrigin(),step=event.shiftKey?30:10;positionDock(p.x+delta[0]*step,p.y+delta[1]*step);event.preventDefault();event.stopPropagation();}
    else if(event.key==='Home'){dockPosition=null;delete panel.dataset.floating;delete panel.dataset.dockMargin;panel.style.left='';panel.style.top='';panel.style.right='';viewportChanged();event.preventDefault();event.stopPropagation();}
  });
  const context=()=>api()?.getSceneContext?.()||{project:api()?.state?.project,selection:api()?.state?.selection,transient:false};
  let relationSignature='',lastSelection='',lastProperty='',lastProject=null;
  const status=(text,error=false)=>{const el=$('#cad-status');el.textContent=text;el.classList.toggle('cad-error',error);};
  const selection=()=>{const active=context();return active.project?.artifacts?.find(a=>['artifact','face'].includes(active.selection?.type)&&a.id===active.selection.id);};
  function viewportChanged(){const s=scene();if(s){s.updateViewport();s.fitted?s.fit():s.requestDraw();}}
  function updateNumeric(force=false){
    const a=selection(),s=scene(),property=$('#cad-property').value,stamp=a?`${a.id}|${context().transient}|${JSON.stringify([a.position,a.size,a.metadata?.view_rotation])}`:'';
    if(!force&&stamp===lastSelection&&property===lastProperty)return;
    if(!force&&panel.contains(document.activeElement)&&document.activeElement.matches('.cad-values input'))return;
    lastSelection=stamp;lastProperty=property;
    const n=s?.nodes.get(a?.id),editable=!!a&&(!s?.presentationProfile||s.presentationProfile==='SPATIAL')&&!context().transient&&!n?.context&&!a.metadata?.navigation_context;
    $('#cad-selection').textContent=a?.name||a?.id||'Wybierz artefakt';
    $('#cad-selection').title=a?`${a.id}${editable?'':' · perspektywa tylko do odczytu'}`:'';
    const values=property==='position'?(n?.position||a?.position||[0,0,0]):property==='rotation'?(a?.metadata?.view_rotation||[0,0,0]):[a?.size||1,0,0];
    $('.cad-values').classList.toggle('cad-single',property==='size');
    ['x','y','z'].forEach((axis,i)=>{const input=$(`#cad-${axis}`);input.value=a?Number(values[i]||0).toFixed(3).replace(/\.?0+$/,''):'';if(input.value==='')input.value=a?'0':'';input.disabled=!editable||(property==='size'&&i>0);input.parentElement.hidden=property==='size'&&i>0;});
    $('[data-cad=apply]').disabled=!editable;
    panel.querySelectorAll('[data-mode=move],[data-mode=rotate],[data-mode=scale]').forEach(b=>b.disabled=!editable);
  }
  function refreshReturn(){
    const control=$('#cad-back'),label=api()?.sceneReturnLabel||'';
    control.disabled=!label;
    control.title=label||'Jesteś na poziomie głównym';
    control.setAttribute('aria-label',control.title);
  }
  function refreshView(){
    const s=scene();if(!s)return;
    panel.querySelectorAll('[data-mode]').forEach(b=>{const active=b.dataset.mode===s.mode;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));});
    $('#cad-view-mode').value=s.viewMode;$('#cad-axis').value=s.transformOptions.axis;
    $('#cad-axis').disabled=s.mode==='scale';
    $('#cad-orientation-readout').textContent=`${Math.round((s.yaw*180/Math.PI%360+540)%360-180)}° / ${Math.round(s.pitch*180/Math.PI)}°`;
    drawOrientation(s);
  }
  function refresh(){
    const s=scene(),state=api()?.state,active=context();if(!s||!active.project)return;
    refreshView();refreshReturn();
    $('[data-cad=undo]').disabled=!state.undoCount;$('[data-cad=redo]').disabled=!state.redoCount;
    const relations=active.project.relations||[],selected=active.selection?.type==='relation'?active.selection.id:s.isolatedRelationId;
    const signature=JSON.stringify([active.project.project_id,s.scopeId,s.viewMode,relations.map(r=>[r.id,r.name,r.kind,r.source?.artifact_id,r.target?.artifact_id]),(active.project.artifacts||[]).map(a=>[a.id,a.name]),selected]);
    if(signature!==relationSignature){
      relationSignature=signature;const select=$('#cad-relation');select.replaceChildren(new Option('Wybierz relację…',''));
      const visible=new Set(s.relations.map(r=>r.id)),ordered=[...relations.filter(r=>visible.has(r.id)),...relations.filter(r=>!visible.has(r.id))],shown=ordered.slice(0,250),chosen=relations.find(r=>r.id===selected);
      if(chosen&&!shown.includes(chosen))shown.push(chosen);
      const names=new Map((active.project.artifacts||[]).map(a=>[a.id,a.name||a.id]));
      for(const r of shown){const address=`${names.get(r.source?.artifact_id)||r.source?.artifact_id||'?'} → ${names.get(r.target?.artifact_id)||r.target?.artifact_id||'?'}`,option=new Option(`${r.name||r.kind||r.id} · ${address}`,r.id);option.title=`${r.id} · ${address}`;select.append(option);}
      select.value=selected||'';select.title=relations.length>250?'Do 250 relacji; najpierw widoczne. Wybór na scenie dodaje relację do listy.':`${relations.length} relacji w załadowanym wycinku`;
      const detail=$('#cad-relation-detail');detail.hidden=!chosen;
      if(chosen){const count=chosen.metadata?.source_relation_count??chosen.metadata?.source_relation_ids?.length,aggregate=chosen.metadata?.navigation_aggregate||chosen.metadata?.navigation_projection==='AGGREGATED_SOURCE_RELATIONS';detail.textContent=`${names.get(chosen.source?.artifact_id)||chosen.source?.artifact_id} → ${names.get(chosen.target?.artifact_id)||chosen.target?.artifact_id}${aggregate?` · ${count||1} relacji źródłowych`:''}`;detail.title=chosen.id;}
      panel.querySelectorAll('[data-cad=isolate],[data-cad=relation-focus]').forEach(b=>b.disabled=!chosen);
    }
    if(active.project.project_id!==lastProject){lastProject=active.project.project_id;status(active.transient?'Perspektywa tylko do odczytu':'Kamera lokalna');}
    updateNumeric();
  }
  function chooseRelation(id,{isolate=false}={}){
    const s=scene(),r=context().project?.relations?.find(r=>r.id===id);if(!s||!r)throw Error('Wybierz relację na scenie lub na liście.');
    const needsIsolation=isolate||![r.source?.artifact_id,r.target?.artifact_id].every(id=>s.nodes.has(id));
    if(needsIsolation&&!s.setViewMode('relation',id))throw Error('Końce tej relacji nie są załadowane. Otwórz ich zakres lub katalog relacji.');
    if(!api()?.selectRelation?.(id,{focus:false}))throw Error('Nie można zaznaczyć tej relacji w bieżącej perspektywie.');
    s.requestDraw();status(needsIsolation?'Izolacja: relacja + końce':'Zaznaczono relację i jej końce');refresh();
  }
  function isolate(){chooseRelation($('#cad-relation').value||(context().selection?.type==='relation'?context().selection.id:null),{isolate:true});}
  panel.addEventListener('click',async event=>{
    const b=event.target.closest('button');if(!b||!panel.contains(b)||b.dataset.action)return;
    try{
      const s=scene();if(!s)return;
      if(b.dataset.view){s.preset(b.dataset.view);$('#cad-preset').value=b.dataset.view;status(b.title);return;}
      if(b.dataset.mode){s.setMode(b.dataset.mode);const property={move:'position',rotate:'rotation',scale:'size'}[b.dataset.mode];if(property){$('#cad-property').value=property;updateNumeric(true);}status({orbit:'Orbita kamery',pan:'Przesuwanie kamery',move:'Ruch · strzałki osi, środek = ekran',rotate:'Obrót · chwyć pierścień wybranej osi',scale:'Skala jednolita · chwyć kwadrat'}[b.dataset.mode]);refresh();return;}
      switch(b.dataset.cad){
        case 'back':await api().goBackInScene();refreshReturn();break;
        case 'collapse':{const collapsed=panel.classList.toggle('collapsed');b.setAttribute('aria-expanded',String(!collapsed));b.title=collapsed?'Rozwiń manipulator':'Zwiń manipulator';b.setAttribute('aria-label',b.title);setWindowControl(b,collapsed?'expand':'collapse');viewportChanged();break;}
        case 'fit':s.fit();status('Dopasowano bieżący zakres');break;
        case 'focus':status(s.focusSelection()?'Zbliżono zaznaczenie':'Wybierz artefakt lub relację',!s.selection);break;
        case 'home':s.setViewMode('model');s.preset('iso');$('#cad-preset').value='iso';status('Izometria bieżącego zakresu');refresh();break;
        case 'zoom-in':s.zoom(1.2);break;case 'zoom-out':s.zoom(1/1.2);break;
        case 'undo':await api().executeAction('undo');status('Cofnięto zmianę');break;
        case 'redo':await api().executeAction('redo');status('Ponowiono zmianę');break;
        case 'apply':{const a=selection();if(!a)throw Error('Wybierz artefakt.');const property=$('#cad-property').value,values=['x','y','z'].map(axis=>{const el=$(`#cad-${axis}`);return el.value.trim()===''?NaN:Number(el.value);});if(property==='size'?!Number.isFinite(values[0])||values[0]<.1||values[0]>100:!values.every(Number.isFinite))throw Error('Podaj skończone liczby; rozmiar od 0,1 do 100.');await api().transformArtifact(a.id,{[property]:property==='size'?values[0]:values});status('Zmieniono geometrię · można cofnąć');updateNumeric(true);break;}
        case 'relation-focus':chooseRelation($('#cad-relation').value);status(s.focusSelection()?'Przybliżono oba końce relacji':'Wybierz relację',!s.selectedRelation());break;
        case 'isolate':isolate();break;case 'restore':s.setViewMode('model');status('Przywrócono bieżący zakres');refresh();break;
      }
    }catch(error){status(error.message||String(error),true);}
  });
  panel.addEventListener('change',event=>{try{const s=scene();if(!s)return;switch(event.target.id){case 'cad-preset':s.preset(event.target.value);break;case 'cad-axis':s.setTransformOptions({axis:event.target.value});break;case 'cad-snap':s.setTransformOptions({snap:event.target.checked});break;case 'cad-step':{const n=Number(event.target.value);if(!Number.isFinite(n)||n<=0||n>10000)throw Error('Krok musi być większy od zera, do 10000.');s.setTransformOptions({translationStep:n});break;}case 'cad-property':updateNumeric(true);break;case 'cad-relation':if(event.target.value)chooseRelation(event.target.value);break;case 'cad-grid':s.showGrid=event.target.checked;s.requestDraw();break;case 'cad-labels':s.showLabels=event.target.checked;s.requestDraw();break;case 'cad-view-mode':if(event.target.value==='relation')isolate();else s.setViewMode(event.target.value);break;}}catch(error){$('#cad-view-mode').value=scene()?.viewMode||'model';status(error.message,true);}});
  panel.addEventListener('keydown',event=>{if(event.key==='Enter'&&event.target.matches('.cad-values input')){event.preventDefault();$('[data-cad=apply]').click();}if(event.key==='Escape'){document.getElementById('scene').focus();event.stopPropagation();}});
  panel.addEventListener('toggle',viewportChanged,true);
  window.addEventListener('lion:selfprojection',refresh);window.addEventListener('lion:scenereturnchange',refreshReturn);
  window.addEventListener('lion:statechange',refresh);window.addEventListener('lion:selfselection',refresh);host.addEventListener('lion:sceneview',()=>{refreshView();updateNumeric(true);});host.addEventListener('lion:sceneerror',event=>status(event.detail.message,true));
  if(typeof ResizeObserver!=='undefined'){
    new ResizeObserver(entries=>{const short=entries[0]?.contentRect.height<260;host.classList.toggle('cad-short',short);if(dockPosition)positionDock(dockPosition.x,dockPosition.y);}).observe(host);
    new ResizeObserver(()=>{if(dockPosition)positionDock(dockPosition.x,dockPosition.y);}).observe(panel);
  }
  setWindowControl($('[data-cad=collapse]'),'collapse');
  refresh();viewportChanged();
  window.LionSceneControls={refresh,panel,isolate};
}
