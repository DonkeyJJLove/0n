// Production renderer, orthographic geometry and pointer state; no native layout claim.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('../src/lion_studio/web/renderer.js',import.meta.url),'utf8');
const {CanvasScene,projectedAxisDelta,projectedRotationAngle}=await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
globalThis.window={devicePixelRatio:1,addEventListener(){},removeEventListener(){}};
globalThis.requestAnimationFrame=()=>1;globalThis.cancelAnimationFrame=()=>{};
globalThis.CustomEvent=class{constructor(type,options={}){this.type=type;Object.assign(this,options);}};
const checks=[],near=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,`${a} != ${b}`);
const event=(x,y,id=1)=>({button:0,pointerId:id,clientX:x,clientY:y,preventDefault(){}});
function fixture(){
 const strokes=[],ctx=new Proxy({measureText:text=>({width:String(text).length*6}),stroke(){strokes.push([this.strokeStyle,this.lineWidth]);}},{get:(o,k)=>o[k]||(()=>{})});
 const events=[],canvas={style:{},tabIndex:0,width:900,height:700,parentElement:{querySelector:()=>null},getContext:()=>ctx,getBoundingClientRect:()=>({left:0,top:0,width:900,height:700}),setAttribute(){},addEventListener(){},removeEventListener(){},focus(){},setPointerCapture(){this.capture=true;},hasPointerCapture(){return !!this.capture;},releasePointerCapture(){this.capture=false;},dispatchEvent(e){events.push(e);}};
 const selections=[],commits=[],scene=new CanvasScene(canvas,{onSelect:s=>selections.push(s),onMove:(id,position)=>commits.push({id,position}),onTransform:(id,patch)=>commits.push({id,...patch})});
 const project={project_id:'scene-r15',artifacts:[{id:'canonical:a',name:'A',position:[-8,0,0],size:1,metadata:{}},{id:'canonical:b',name:'B',position:[8,0,0],size:1,metadata:{}}],relations:[{id:'aggregate:ab',name:'document_link × 2',source:{artifact_id:'canonical:a'},target:{artifact_id:'canonical:b'},metadata:{navigation_aggregate:true,source_relation_count:2,source_relation_ids:['real:1','real:2']}}]};
 scene.setData(project);return {scene,canvas,events,commits,selections,strokes,project};
}
{
 const {scene,project,strokes}=fixture(),before=JSON.stringify(project);
 scene.setData(project,null,{type:'relation',id:'aggregate:ab'},{relationMode:'none'});scene.draw();
 assert.deepEqual(scene.visibleRelations().map(r=>r.id),['aggregate:ab']);
 assert.equal(scene.endpointRole('canonical:a'),'OD');assert.equal(scene.endpointRole('canonical:b'),'DO');
 assert(strokes.some(([color,width])=>color==='#0b1220'&&width===6.5));
 assert(strokes.some(([color,width])=>color==='#67e8f9'&&width===2.8));
 assert.deepEqual(scene.labelHits.filter(h=>h.selection.type==='artifact').map(h=>h.selection.id).sort(),['canonical:a','canonical:b']);
 assert.equal(JSON.stringify(project),before);assert(!scene.hits.some(h=>['real:1','real:2'].includes(h.id)));
 checks.push('selected_aggregate_overlay_endpoints_keep_canonical_ids_and_filter');
}
{
 const {scene}=fixture();scene.gizmoHits=[];scene.labelHits=[];
 scene.hits=[{type:'relation',id:'nearest',a:{x:0,y:10},b:{x:100,y:10}},{type:'relation',id:'painted_later',a:{x:0,y:14},b:{x:100,y:14}}];
 assert.equal(scene.pick(50,10.1).id,'nearest');
 const face={type:'face',id:'solid',face:'identity',points:[{x:0,y:0},{x:100,y:0},{x:100,y:100},{x:0,y:100}]};
 scene.hits.push(face);assert.equal(scene.pick(50,10.1).id,'solid');
 scene.hits.push({type:'relation',id:'selection_overlay',a:{x:0,y:10},b:{x:100,y:10}});assert.equal(scene.pick(50,10.1).id,'selection_overlay');
 scene.labelHits=[{x:40,y:0,w:30,h:30,selection:{type:'relation',id:'label'}}];assert.equal(scene.pick(50,10.1).id,'label');
 checks.push('nearest_relation_segment_respects_solid_occlusion_and_label_priority');
}
{
 const {scene,project}=fixture();scene.setData(project,null,{type:'relation',id:'aggregate:ab'});scene.fit();scene.draw();
 const segments=scene.hits.filter(h=>h.type==='relation');assert(segments.length>=28);
 const actual=segments.find(h=>!scene.labelHits.some(b=>{const x=(h.a.x+h.b.x)/2,y=(h.a.y+h.b.y)/2;return x>=b.x&&x<=b.x+b.w&&y>=b.y&&y<=b.y+b.h;}));assert(actual);
 const point={x:(actual.a.x+actual.b.x)/2,y:(actual.a.y+actual.b.y)/2};assert.deepEqual(scene.pick(point.x,point.y),{type:'relation',id:'aggregate:ab'});
 checks.push('actual_projected_curve_is_pickable_by_its_real_id');
}
{
 const {scene}=fixture();scene.preset('front');const basis=scene.basis();
 near(projectedAxisDelta(84,0,'x',basis,42),2);near(projectedAxisDelta(0,-84,'y',basis,42),2);assert.equal(projectedAxisDelta(100,100,'z',basis,42),null);
 near(projectedRotationAngle(0,-50,'z',basis),Math.PI/2);assert.equal(projectedRotationAngle(30,40,'x',basis),null);
 scene.preset('iso');const b=scene.basis();
 for(const [i,axis] of ['x','y','z'].entries()){const delta=3.75;near(projectedAxisDelta(delta*b.right[i]*42,-delta*b.up[i]*42,axis,b,42),delta);}
 checks.push('axis_and_rotation_math_invert_orthographic_projection_without_depth_guess');
}
{
 const {scene,events,commits}=fixture();scene.preset('front');scene.setMode('move');scene.setTransformOptions({axis:'z'});scene.pick=()=>({type:'artifact',id:'canonical:a'});
 scene.pointerDown(event(100,100));assert.equal(scene.pointer,null);assert.match(events.at(-1).detail.message,/prostopadła/);assert.equal(commits.length,0);
 checks.push('camera_aligned_axis_blocks_ambiguous_move_with_actionable_feedback');
}
{
 const {scene,project,commits,selections}=fixture();scene.setData(project,null,{type:'artifact',id:'canonical:a'});scene.preset('front');scene.setMode('move');scene.drawManipulator();
 assert(scene.gizmoHits.some(h=>h.axis==='screen'));assert(!scene.gizmoHits.some(h=>h.axis==='z'));
 scene.setMode('rotate');scene.drawManipulator();assert.equal(scene.gizmoHits.length,1);const ring=scene.gizmoHits[0];assert.equal(ring.axis,'z');assert.equal(ring.points.length,65);
 const start=ring.points[0],end=ring.points[16];scene.pointerDown(event(start.x,start.y));assert.equal(scene.transformOptions.axis,'z');scene.pointerMove(event(end.x,end.y));scene.pointerUp(event(end.x,end.y));near(commits[0].rotation[2],90);
 scene.setMode('scale');scene.drawManipulator();assert.equal(scene.gizmoHits.length,1);assert.equal(scene.gizmoHits[0].axis,'screen');assert.equal(scene.gizmoHits[0].points,undefined);
 scene.setMode('move');scene.setTransformOptions({axis:'x'});scene.pick=()=>({type:'artifact',id:'canonical:b'});scene.pointerDown(event(100,100));assert.equal(selections.at(-1).id,'canonical:b');scene.pointerCancel({pointerId:1});
 checks.push('distinct_move_rotate_scale_handles_and_ring_drag_commit_correct_axis');
}
{
 const {scene,commits}=fixture();scene.setMode('move');scene.setTransformOptions({axis:'x'});scene.pick=()=>({type:'artifact',id:'canonical:a'});scene.pointerDown(event(100,100));
 const scale=scene.scale;scene.wheel({deltaY:100,preventDefault(){}});assert.equal(scene.scale,scale);scene.pointerMove(event(180,100));scene.pointerCancel({pointerId:1});assert.equal(scene.preview,null);assert.equal(commits.length,0);
 checks.push('active_drag_camera_stays_stable_and_cancel_keeps_owner_unchanged');
}
{
 const {scene,events}=fixture();scene.callbacks.onTransform=()=>Promise.reject(new Error('owner refused asynchronous edit'));scene.commitTransform('canonical:a',{size:2});await new Promise(resolve=>setTimeout(resolve,0));assert.equal(events.at(-1).type,'lion:sceneerror');assert.match(events.at(-1).detail.message,/asynchronous/);
 scene.callbacks.onMove=()=>false;scene.commitTransform('canonical:a',{position:[1,2,3]});assert.match(events.at(-1).detail.message,/tylko do odczytu/);
 checks.push('asynchronous_owner_rejection_and_readonly_result_are_observable');
}
console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_RENDERER_GEOMETRY_AND_POINTER_WITH_CANVAS_STUB',checks}));
