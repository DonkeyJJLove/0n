// Geometry/interaction regression checks using the production renderer without
// a browser. Browser acceptance separately verifies real hit targets and layout.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('../src/lion_studio/web/renderer.js',import.meta.url),'utf8');
const {CanvasScene,rotateViewVector,VIEW_PRESETS,GEOMETRY}=await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
const checks=[];
globalThis.window={devicePixelRatio:1,addEventListener(){},removeEventListener(){}};
globalThis.requestAnimationFrame=()=>1;globalThis.cancelAnimationFrame=()=>{};
globalThis.CustomEvent=class{constructor(type,options={}){this.type=type;Object.assign(this,options);}};
const near=(a,b)=>a.forEach((x,i)=>assert.ok(Math.abs(x-b[i])<1e-7,`${a} != ${b}`));
function fixture(){
  const ctx=new Proxy({measureText:text=>({width:String(text).length*6})},{get:(o,k)=>o[k]||(()=>{})});
  const events=[],canvas={style:{},tabIndex:0,width:800,height:600,parentElement:{querySelector:()=>null},getContext:()=>ctx,getBoundingClientRect:()=>({left:0,top:0,width:800,height:600}),setAttribute(){},addEventListener(){},removeEventListener(){},focus(){},setPointerCapture(){this.capture=true;},hasPointerCapture(){return !!this.capture;},releasePointerCapture(){this.capture=false;},dispatchEvent(e){events.push(e);}};
  const commits=[],scene=new CanvasScene(canvas,{onMove:(id,position)=>commits.push({id,position}),onTransform:(id,patch)=>commits.push({id,...patch})});
  const project={project_id:'scene-test',artifacts:[{id:'a',name:'A',parent_id:null,position:[-8,0,0],size:1,metadata:{},tiles:[{id:'in',face:'identity'}]},{id:'b',name:'B',parent_id:'a',position:[8,0,0],size:1,metadata:{},tiles:[]},{id:'c',name:'C',parent_id:null,position:[0,0,10],size:1,metadata:{},tiles:[]}],relations:[{id:'ab',source:{artifact_id:'a',tile_id:'in'},target:{artifact_id:'b'}},{id:'ac',source:{artifact_id:'a'},target:{artifact_id:'c'}}]};
  scene.setData(project);return {scene,canvas,events,commits,project};
}
for(const rotation of [[90,0,0],[0,90,0],[0,0,90],[31,-147,278]]){
  const v=[1.25,-8,4];near(rotateViewVector(rotateViewVector(v,rotation),rotation,true),v);
}
near(rotateViewVector([1,0,0],[0,90,0]),[0,0,-1]);checks.push('rotation_round_trip');
{
  const {scene,project}=fixture();project.artifacts[0].metadata.view_rotation=[0,90,0];scene.setData(project);
  const node=scene.nodes.get('a'),face=GEOMETRY.faces[0];
  near(scene.endpoint(node,{tile_id:'in'},[10,0,0]),face.centroid.map((_,i)=>scene.nodePoint(node,face.centroid)[i]));
  near(scene.nodePoint(node,[2,0,0]),[-8,0,-2]);checks.push('rotated_contract_face_endpoint');
}
{
  const {scene,project}=fixture(),before=JSON.stringify(project);
  assert.equal(scene.setViewMode('relation','ab'),true);
  assert.deepEqual([...scene.nodes.keys()].sort(),['a','b']);assert.equal(scene.relations.length,1);assert.equal(scene.relations[0].id,'ab');
  scene.setData(project,null,{type:'artifact',id:'a'},{kind:'hidden-kind',relationMode:'none'});
  assert.equal(scene.visibleRelations().length,1);assert.equal(scene.nodes.size,2);assert.equal(JSON.stringify(project),before);
  scene.setViewMode('model');scene.setData(project);assert.deepEqual([...scene.nodes.keys()].sort(),['a','c']);
  const bad={...project,relations:[{id:'bad',source:{artifact_id:'a'},target:{artifact_id:'missing'}}]};scene.setData(bad);assert.equal(scene.setViewMode('relation','bad'),false);
  scene.setData(project);scene.setViewMode('relation','ab');scene.setData({...project,relations:[]});assert.equal(scene.viewMode,'model');assert.equal(scene.isolatedRelationId,null);
  checks.push('relation_isolation_cross_level_and_restore');
}
{
  const {scene,project}=fixture();project.artifacts[0].position=[1e8,3,-1e8];project.artifacts[2].position=[-1e8,-4,1e8];scene.setData(project);
  for(const preset of Object.keys(VIEW_PRESETS)){
    scene.preset(preset);const b=scene.basis();for(const axis of Object.values(b))assert.ok(Math.abs(Math.hypot(...axis)-1)<1e-8);
    for(const node of scene.nodes.values())for(const v of GEOMETRY.vertices){const p=scene.projectPoint(scene.nodePoint(node,v));assert.ok(p.x>=scene.viewport.left-1&&p.x<=800-scene.viewport.right+1);assert.ok(p.y>=scene.viewport.top-1&&p.y<=600-scene.viewport.bottom+1);}
  }
  checks.push('seven_camera_presets_fit_distant_coordinates');
}
const event=(x,y)=>({button:0,pointerId:1,clientX:x,clientY:y,preventDefault(){}});
{
  const {scene,commits,project}=fixture(),before=JSON.stringify(project);scene.setMode('move');scene.setTransformOptions({axis:'x',translationStep:2,snap:true});scene.pick=()=>({type:'artifact',id:'a'});
  scene.pointerDown(event(100,100));scene.pointerMove(event(150,120));assert.ok(scene.preview);assert.equal(commits.length,0);assert.equal(JSON.stringify(project),before);
  scene.pointerCancel({pointerId:1});assert.equal(commits.length,0);assert.equal(scene.preview,null);
  scene.pointerDown(event(100,100));scene.pointerMove(event(200,120));scene.pointerUp(event(200,120));
  assert.equal(commits.length,1);assert.equal(commits[0].position[1],0);assert.equal(commits[0].position[2],0);assert.equal(Math.abs(commits[0].position[0]%2),0);assert.equal(JSON.stringify(project),before);
  checks.push('drag_snap_preview_cancel_and_single_commit');
}
{
  const {scene,commits}=fixture();scene.pick=()=>null;scene.setMode('move');scene.pointerDown(event(20,20));scene.pointerMove(event(100,50));scene.pointerUp(event(100,50));assert.equal(commits.length,0);
  scene.pick=()=>({type:'artifact',id:'a'});scene.setMode('rotate');scene.setTransformOptions({axis:'z'});scene.pointerDown(event(100,100));scene.pointerMove(event(160,100));scene.pointerUp(event(160,100));assert.deepEqual(commits[0].rotation,[0,0,30]);
  scene.setMode('scale');scene.pointerDown(event(100,100));scene.pointerMove(event(160,100));scene.pointerUp(event(160,100));assert.ok(commits[1].size>1);assert.ok(commits[1].size<=100);
  checks.push('background_orbit_and_explicit_rotate_scale');
}
{
  const {scene,project,commits}=fixture();project.artifacts[0].metadata.navigation_context=true;scene.setData(project,null,{type:'artifact',id:'a'});scene.setMode('move');scene.pick=()=>({type:'artifact',id:'a'});scene.pointerDown(event(100,100));scene.pointerMove(event(200,100));scene.pointerUp(event(200,100));assert.equal(commits.length,0);
  scene.transformOptions.axis='x';scene.keyDown({key:'z',ctrlKey:true,preventDefault(){throw Error('Ctrl+Z must remain with host undo');}});assert.equal(scene.transformOptions.axis,'x');
  checks.push('context_is_read_only_and_host_undo_shortcut_preserved');
}
{
  const {scene,events}=fixture();scene.callbacks.onMove=()=>{throw Error('host busy');};scene.commitTransform('a',{position:[1,2,3]});assert.equal(events.at(-1).type,'lion:sceneerror');assert.equal(events.at(-1).detail.message,'host busy');
  checks.push('host_mutation_error_remains_observable');
}
console.log(JSON.stringify({status:'PASS',checks}));
