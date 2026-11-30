/* Shared 2D/3D views of one bound artifact and its retained process. */
import {bindSubjectGraph} from './process-graph.js';
export {graphFromSubject,bindSubjectGraph} from './process-graph.js';
const el=(tag,text='',attrs={})=>{const node=document.createElement(tag);node.textContent=text;for(const[k,v]of Object.entries(attrs))node.setAttribute(k,v);return node;};
export function projectFromGraph(graph,id='process'){
  const groups={ARTIFACT:0,DRONE:1,WORKER:2},counts={};
  return {project_id:'process-view:'+id,artifacts:(graph.nodes||[]).map(node=>{const group=groups[node.kind]??1,index=counts[group]||0;counts[group]=index+1;
    const artifact=node.artifact||{};
    return {...artifact,id:node.id,name:node.label,kind:artifact.kind||node.artifactKind||(node.kind==='DRONE'?'role':node.kind==='WORKER'?'broker':node.id.startsWith('source:')?'code':'candidate'),
      description:node.description||artifact.description||'',parent_id:null,position:node.position||[(index%4-1.5)*8,(1-group)*8,Math.floor(index/4)*8],size:node.primary?1.1:.72,
      axes:{...(artifact.axes||{}),evidence:'DECLARED'},metadata:{...(artifact.metadata||{}),process_view:{state:node.state,active:node.active,source:node.data,primary:Boolean(node.primary),coordinate_basis:'READ_ONLY_VIEW_LAYOUT'},view_only:true}};}),
    relations:(graph.edges||[]).map((edge,index)=>({...edge.data,id:edge.id||'trace:'+index+':'+edge.from+':'+edge.to,kind:edge.kind||'supports',
      source:{artifact_id:edge.from,face_id:edge.data?.source?.face_id||'output'},target:{artifact_id:edge.to,face_id:edge.data?.target?.face_id||'input'},metadata:{...(edge.data?.metadata||{}),view_only:true,subject_relation:Boolean(edge.subjectRelation)}})),
    metadata:{qualification:'BOUND_ARTIFACT_AND_PROCESS_VIEW;NO_AUTHORITY_OR_PROJECT_MUTATION'}};
}
export async function mountProcessScene({host,id='process',onSelect,viewState={}}={}){
  const [{CanvasScene,GEOMETRY},{mountProcessGraph}]=await Promise.all([import('./renderer.js'),import('./process-graph-view.js')]);let graph={nodes:[],edges:[]},selection=null,basis={},disposed=false,layoutFrame=null,pendingFocus=false;
  const toolbar=el('div','',{class:'ui-scene-toolbar','aria-label':'Manipulacja widokiem'}),canvas=el('canvas','',{tabindex:'0','data-process-canvas':'true'}),readout=el('output','',{'aria-live':'polite'}),
    identity=el('p','Nie wskazano przedmiotu pracy.',{class:'ui-process-identity','data-process-identity':'true'}),viewport=el('div','',{class:'ui-scene-viewport'}),
    graphHost=el('div','',{class:'ui-process-graph','aria-label':'Graf tożsamości, relacji i wykonania'}),views=el('div','',{class:'ui-process-views'});
  viewport.append(canvas);views.append(viewport,graphHost);host.classList.add('ui-process-scene');host.replaceChildren(toolbar,identity,views,readout);
  canvas.addEventListener('keydown',event=>{event.stopPropagation();if(['g','r','s','x','y','z'].includes(event.key.toLowerCase())){event.preventDefault();event.stopImmediatePropagation();}},true);
  const scene=new CanvasScene(canvas,{viewportProfile:'process',onSelect:chosen=>choose(chosen,false),onMove:()=>false,onTransform:()=>false});
  const schematic=mountProcessGraph({host:graphHost,geometry:GEOMETRY,onSelect:chosen=>choose(chosen,true),viewState:viewState.graph||={},toolbarHost:toolbar,compactControls:true});
  canvas.setAttribute('aria-label','Widok 3D wskazanego artefaktu i jego procesu. Orbita, przesuwanie i powiększenie; bez edycji źródeł.');
  const button=(label,fn,attrs={})=>{const node=el('button',label,{type:'button',...attrs});node.addEventListener('click',fn);toolbar.append(node);return node;};
  const viewButtons=[];
  for(const[value,label]of [['3d','3D'],['graph','Graf 2D'],['split','Oba']])viewButtons.push(button(label,()=>present(value),{'data-process-view':value}));
  const preset=el('select','',{'aria-label':'Perspektywa sceny'});for(const[value,label]of [['iso','Izometria'],['front','Przód'],['back','Tył'],['left','Lewo'],['right','Prawo'],['top','Góra'],['bottom','Dół']])preset.append(el('option',label,{value}));
  preset.classList.add('ui-camera-only');toolbar.append(preset);preset.addEventListener('change',()=>scene.preset(preset.value));
  const orbit=button('Orbita',()=>{scene.setMode('orbit');orbit.setAttribute('aria-pressed','true');pan.setAttribute('aria-pressed','false');},{'aria-pressed':'true'}),pan=button('Przesuwanie',()=>{scene.setMode('pan');pan.setAttribute('aria-pressed','true');orbit.setAttribute('aria-pressed','false');},{'aria-pressed':'false'});
  orbit.classList.add('ui-camera-only');pan.classList.add('ui-camera-only');
  button('−',()=>viewport.hidden?schematic.zoom(1/1.2):scene.zoom(1/1.2),{'aria-label':'Oddal scenę'});button('+',()=>viewport.hidden?schematic.zoom(1.2):scene.zoom(1.2),{'aria-label':'Przybliż scenę'});
  button('Dopasuj',()=>{if(viewport.hidden)schematic.fit();else refreshLayout({fit:true});});
  const primaryButton=button('Artefakt główny',()=>{if(graph.primaryId)choose({type:'artifact',id:graph.primaryId},true);});
  button('Przywróć widok',()=>{preset.value='iso';scene.preset('iso');scene.setMode('orbit');orbit.setAttribute('aria-pressed','true');pan.setAttribute('aria-pressed','false');refreshLayout({fit:true});});
  const options=el('details','',{class:'ui-scene-options'});options.append(el('summary','Grafika'));toolbar.append(options);
  for(const[name,label,property]of [['grid','Siatka','showGrid'],['labels','Etykiety','showLabels'],['relations','Relacje',null]]){
    const input=el('input','',{type:'checkbox','data-scene-option':name});input.checked=viewState[name]!==false;const field=el('label',label);field.prepend(input);options.append(field);
    input.addEventListener('change',()=>{viewState[name]=input.checked;if(property)scene[property]=input.checked;update();});if(property)scene[property]=input.checked;
  }
  toolbar.append(toolbar.querySelector('.pg-toolbar'));
  const remember=()=>{Object.assign(viewState,{yaw:scene.yaw,pitch:scene.pitch,scale:scene.scale,target:scene.target.slice()});readout.textContent='Kamera · '+Math.round(scene.yaw*180/Math.PI)+'° / '+Math.round(scene.pitch*180/Math.PI)+'° · widok bez edycji źródeł';};
  canvas.addEventListener('lion:sceneview',remember);canvas.addEventListener('pointerup',remember);canvas.addEventListener('wheel',remember);
  function choose(chosen,focus=false,notify=true){
    const node=chosen?.type==='relation'?graph.edges.find(edge=>edge.id===chosen.id):graph.nodes.find(node=>node.id===chosen?.id);
    if(!node){selection=null;update();return;}
    selection={type:chosen.type==='relation'?'relation':'artifact',id:node.id};update();if(focus){if(!graphHost.hidden)schematic.select(selection,{focus:true});if(viewport.hidden)pendingFocus=true;else scene.focusSelection();}
    if(notify)onSelect?.(node.kind?node:{...node,kind:'RELATION',label:node.label||node.id,data:node.data||node});
  }
  function renderGraph(){schematic.setData(graph,{...basis,relations:viewState.relations},selection);}
  function update(){scene.setData(projectFromGraph(graph,id),null,selection,{relationMode:viewState.relations===false?'none':'all'});canvas.dataset.selectedArtifactId=selection?.type==='artifact'?selection.id:'';host.dataset.selectedArtifactId=canvas.dataset.selectedArtifactId;renderGraph();}
  function refreshLayout({fit=false,focus=false}={}){if(disposed)return;if(layoutFrame!==null)cancelAnimationFrame(layoutFrame);layoutFrame=requestAnimationFrame(()=>{layoutFrame=null;if(disposed)return;scene.resize();if(fit)scene.fit();else if(focus)scene.focusSelection();renderGraph();remember();});}
  function present(mode){viewState.presentation=['3d','graph','split'].includes(mode)?mode:'3d';views.dataset.mode=viewState.presentation;host.dataset.presentation=viewState.presentation;viewport.hidden=viewState.presentation==='graph';graphHost.hidden=viewState.presentation==='3d';for(const button of viewButtons)button.setAttribute('aria-pressed',String(button.dataset.processView===viewState.presentation));const focus=!viewport.hidden&&pendingFocus;if(focus)pendingFocus=false;refreshLayout({focus});}
  const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(()=>refreshLayout()):null;observer?.observe(host);observer?.observe(viewport);
  let populated=false,lastSubject=null,lastTopology=null;
  if(Number.isFinite(viewState.yaw)){scene.yaw=viewState.yaw;scene.pitch=viewState.pitch;scene.scale=viewState.scale;if(Array.isArray(viewState.target))scene.target=viewState.target.slice();}
  present(viewState.presentation||'3d');
  return Object.freeze({setData(value,context={}){
    basis=context;const subject=basis.bound_subject||basis.subject_snapshot;graph=bindSubjectGraph(value,subject);graph.edges=graph.edges.map((edge,index)=>({...edge,id:edge.id||'trace:'+index+':'+edge.from+':'+edge.to}));viewState.graph||={};
    const changed=(subject?.selection_digest||null)!==lastSubject;lastSubject=subject?.selection_digest||null;
    const topology=JSON.stringify([graph.nodes.map(node=>node.id),graph.edges.map(edge=>[edge.from,edge.to])]),needsFit=!populated||changed||(topology!==lastTopology&&scene.fitted);lastTopology=topology;
    if(changed||!selection||!graph.nodes.some(node=>node.id===selection.id)&&!graph.edges.some(edge=>edge.id===selection.id))selection=graph.primaryId?{type:'artifact',id:graph.primaryId}:null;
    host.dataset.nodeCount=String(graph.nodes.length);host.dataset.historical=String(Boolean(basis.historical||subject?.historical));host.dataset.revision=String(basis.revision??'');
    host.dataset.primaryArtifactId=graph.primaryId||'';host.dataset.primaryRefId=subject?.ref?.id||'';host.dataset.selectionDigest=subject?.selection_digest||'';host.dataset.primaryRevision=String(subject?.artifact?.revision??'');
    identity.textContent=graph.primaryId?'Przedmiot: '+(subject.artifact.name||subject.artifact.id)+' · '+subject.ref.kind+': '+subject.ref.id+' · '+(Number.isInteger(subject.artifact.revision)?'r'+subject.artifact.revision:'rewizja nieustalona')+' · '+subject.origin+(basis.historical?' · zapis historyczny':''):'Nie wskazano zmaterializowanego przedmiotu. Widok procesu nie zastępuje wyboru artefaktu.';
    primaryButton.disabled=!graph.primaryId;update();if(needsFit&&graph.nodes.length){scene.fit();populated=true;refreshLayout({fit:true});}remember();
  },select(identifier){const edge=graph.edges.find(edge=>edge.id===identifier);if(!edge&&!graph.nodes.some(node=>node.id===identifier))return false;choose({type:edge?'relation':'artifact',id:identifier},true,false);return true;},refreshLayout,
    getView(){return {yaw:scene.yaw,pitch:scene.pitch,scale:scene.scale,target:scene.target.slice(),mode:scene.mode,presentation:viewState.presentation,selection:selection?{...selection}:null,graph:schematic.getView()};},
    destroy(){disposed=true;if(layoutFrame!==null)cancelAnimationFrame(layoutFrame);observer?.disconnect();remember();schematic.destroy();scene.dispose();host.replaceChildren();}});
}
