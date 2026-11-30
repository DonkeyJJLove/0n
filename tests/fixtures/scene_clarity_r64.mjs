import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {performance} from 'node:perf_hooks';
const load=async file=>import('data:text/javascript;base64,'+Buffer.from(await readFile('src/lion_studio/web/'+file,'utf8')).toString('base64'));
const {displayLayout,legendGeometry,packLegends,intersects}=await load('scene-clarity-geometry.js');
const group=process.argv[2],checks=[],observations={};
function edge(id,a,b){return {id,source:{artifact_id:a},target:{artifact_id:b}};}
if(group==='layouts'){
 const artifacts=[{id:'a',position:[0,1,2],size:1},{id:'b',parent_id:'a',position:[4,5,6],size:1},{id:'c',parent_id:'b',position:[7,8,9],size:1},{id:'orphan',parent_id:'missing',position:[9,8,7]}],relations=[edge('ab','a','b'),edge('bc','b','c')],before=JSON.stringify({artifacts,relations});
 for(const profile of ['SPATIAL','STRUCTURE','RELATIONS','BOARD']){
  const a=displayLayout(artifacts,relations,profile,'a'),b=displayLayout([...artifacts].reverse(),[...relations].reverse(),profile,'a');
  assert.deepEqual([...a.positions],[...b.positions]);assert.equal(a.positions.size,profile==='SPATIAL'?0:4);
  assert.equal(JSON.stringify({artifacts,relations}),before);
 }checks.push('four_deterministic_projections_preserve_every_model_byte_and_identity');
 const tree=displayLayout(artifacts,relations,'STRUCTURE');assert(tree.positions.get('a')[0]<tree.positions.get('b')[0]);assert(tree.positions.get('b')[0]<tree.positions.get('c')[0]);assert.equal(tree.groups.get('orphan').parent_id,'missing');checks.push('only_declared_parent_ids_form_the_structure');
 const network=displayLayout(artifacts,relations,'RELATIONS','a');assert.equal(network.groups.get('c').hops,2);assert.equal(network.groups.get('orphan').hops,null);assert(network.groups.get('orphan').disconnected);checks.push('graph_hops_are_explicitly_distinct_from_semantic_distance');
 const cyclic=displayLayout([{id:'a',parent_id:'b'},{id:'b',parent_id:'a'}],[],'STRUCTURE');assert.equal(cyclic.positions.size,2);assert([...cyclic.positions.values()].flat().every(Number.isFinite));checks.push('cyclic_or_incomplete_imports_remain_finite');
 const many=Array.from({length:800},(_,i)=>({id:'a'+String(i).padStart(4,'0'),size:1})),links=many.slice(1).map((a,i)=>edge('r'+i,many[i].id,a.id));
 const samples=[];for(let n=0;n<12;n++){const start=performance.now();for(const p of ['STRUCTURE','RELATIONS','BOARD'])assert.equal(displayLayout(many,links,p,'a0000').positions.size,800);samples.push(performance.now()-start);}
 samples.sort((a,b)=>a-b);observations.layout_800_nodes_three_profiles_ms={median:samples[6],max:samples.at(-1)};assert(samples.at(-1)<2500);checks.push('bounded_layout_cost_on_800_declared_objects');
}
if(group==='legends'){
 const items=Array.from({length:38},(_,i)=>({id:'symbol-'+String(i).padStart(2,'0'),name:'Cel · broker.operation_'+i,brief:'Rola i źródłowy opis obiektu '+i,anchor:{x:500+(i%3)*20,y:180+i*10},selected:i===37}));
 const geometry=legendGeometry(1100,800),obstacles=[{x:20,y:15,w:160,h:300},{x:210,y:16,w:600,h:110},{x:200,y:170,w:570,h:540}];
 const before=JSON.stringify(items),first=packLegends(items,geometry,{obstacles});
 assert.deepEqual(first.metrics.label_overlaps,0);assert.equal(first.metrics.obstacle_overlaps,0);assert.equal(first.metrics.offscreen_labels,0);assert(first.cards.some(c=>c.id==='symbol-37'));assert.equal(JSON.stringify(items),before);checks.push('selected_name_is_visible_without_label_or_protected_region_overlap');
 assert.deepEqual(first,packLegends(items,geometry,{obstacles}));checks.push('static_scene_has_no_random_label_jitter');
 const aligned=items.slice(0,8).map((a,i)=>({...a,anchor:{x:500,y:260+i*10}})),ordered=packLegends(aligned,geometry);
 assert.equal(ordered.cards.length,8);assert.equal(ordered.metrics.leader_crossings,0);assert(ordered.cards.every((c,i,all)=>i===0||c.item.anchor.y>=all[i-1].item.anchor.y));checks.push('ordered_anchors_keep_ordered_names_without_greedy_slot_inversions');
 const reached=new Set();for(let page=0;page<first.pages;page++){const p=packLegends(items,geometry,{obstacles,page});for(const c of p.cards){reached.add(c.id);assert.equal(c.reference_kind,'VIEW_ANNOTATION_REFERENCE');}assert(p.cards.some(c=>c.id==='symbol-37'));}
 assert.equal(reached.size,38);assert(first.omitted>0);checks.push('capacity_is_explicit_and_every_object_is_reachable_by_pages');
 const selected=packLegends(items,geometry,{obstacles,mode:'SELECTED'});assert.deepEqual(selected.cards.map(c=>c.id),['symbol-37']);assert.equal(packLegends(items,geometry,{mode:'HIDDEN'}).cards.length,0);checks.push('operator_controls_names_without_changing_selection');
 for(const [width,height]of [[320,300],[578,480],[960,600],[1100,800],[1840,1100],[2560,1440]]){
  const geo=legendGeometry(width,height,{compact:width<700});const p=packLegends(items,geo,{obstacles:[]});assert.equal(p.metrics.label_overlaps,0);assert.equal(p.metrics.offscreen_labels,0);assert(p.cards.every(c=>c.x>=0&&c.x+c.w<=width));
 }checks.push('small_windows_degrade_by_capacity_without_offscreen_descriptions');
 const blocked=packLegends(items,geometry,{obstacles:[{x:0,y:0,w:1100,h:800}]});assert.equal(blocked.cards.length,0);assert.equal(blocked.omitted,38);checks.push('no_space_is_reported_without_overpainting_controls');
 observations.legend_38_names={visible:first.cards.length,pages:first.pages,metrics:first.metrics};
 const samples=[];for(let i=0;i<30;i++){const start=performance.now();packLegends(items,geometry,{obstacles});samples.push(performance.now()-start);}samples.sort((a,b)=>a-b);observations.label_layout_ms={median:samples[15],max:samples.at(-1)};assert(samples.at(-1)<500);
}
if(group==='renderer'){
 const {CanvasScene}=await load('renderer.js');globalThis.window={devicePixelRatio:1,addEventListener(){},removeEventListener(){}};globalThis.requestAnimationFrame=()=>1;globalThis.cancelAnimationFrame=()=>{};globalThis.CustomEvent=class{constructor(type,options={}){this.type=type;Object.assign(this,options);}};
 const context=new Proxy({measureText:t=>({width:String(t).length*6})},{get:(o,k)=>o[k]||(()=>{})}),events=[],commits=[],selected=[];
 const canvas={style:{},tabIndex:0,width:900,height:700,parentElement:{querySelector:()=>null},getContext:()=>context,getBoundingClientRect:()=>({left:0,top:0,width:900,height:700}),setAttribute(){},addEventListener(){},removeEventListener(){},focus(){},setPointerCapture(){},hasPointerCapture(){return false;},releasePointerCapture(){},dispatchEvent(e){events.push(e);}};
 const scene=new CanvasScene(canvas,{onSelect:s=>selected.push(s),onTransform:(id,p)=>commits.push({id,...p}),onMove:(id,position)=>commits.push({id,position})});
 const project={project_id:'stable-project',revision:7,artifacts:[{id:'a',revision:3,name:'A',position:[-8,0,0],size:1},{id:'b',revision:4,name:'B',position:[8,0,0],parent_id:'a',size:1}],relations:[edge('ab','a','b')]},before=JSON.stringify(project);
 scene.setData(project,null,{type:'artifact',id:'a'});scene.fit();scene.draw();assert(scene.labelHits.some(h=>h.selection.id==='a'));checks.push('standalone_and_process_renderers_keep_the_existing_inline_protocol');
 let packet;scene.setAnnotationPresenter(value=>packet=value,{left:150,right:220});scene.draw();assert.equal(scene.labelHits.filter(h=>h.selection.type==='artifact').length,0);assert.equal(packet.labels.length,1);assert.equal(packet.labels[0].node.artifact.revision,3);checks.push('external_annotation_plane_carries_exact_visible_artifact_revision');
 const layout=displayLayout(project.artifacts,project.relations,'BOARD');scene.setPresentationLayout('BOARD',layout.positions);scene.setMode('move');scene.commitTransform('a',{position:[0,0,0]});assert.equal(commits.length,0);assert.equal(scene.mode,'pan');assert.equal(JSON.stringify(project),before);checks.push('diagram_layout_and_gestures_never_write_model_coordinates');
 assert(scene.selectFromAnnotation('a'));assert.equal(selected.at(-1).id,'a');assert.equal(scene.selectFromAnnotation('missing'),false);checks.push('annotation_activation_selects_the_real_id_without_fallback');
 scene.setPresentationLayout('SPATIAL');assert.deepEqual(scene.nodePosition(scene.nodes.get('a')),[-8,0,0]);assert.equal(JSON.stringify(project),before);checks.push('return_to_space_restores_stored_positions_and_project_identity');
 scene.dispose();assert.equal(scene.annotationPresenter,null);checks.push('renderer_disposal_releases_the_view_presenter');
}
assert(checks.length>=4,'Unknown test group');console.log(JSON.stringify({status:'PASS',group,checks,observations,authority_effect:'NONE',qualification:'CONTROLLED_PRODUCTION_CODE;NOT_HUMAN_PERCEPTION_STUDY'}));
