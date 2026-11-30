import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {performance} from 'node:perf_hooks';
const load=async file=>import('data:text/javascript;base64,'+Buffer.from(await readFile('src/lion_studio/web/'+file,'utf8')).toString('base64'));
const {floatingGeometry,placeFloatingLabels,overlaps}=await load('scene-floating-labels.js');
const group=process.argv[2],checks=[],observations={};
const make=(id,x,y,selected=false)=>({id,name:'Artefakt '+id,revision:3,anchor:{x,y},solidBounds:{x:x-8,y:y-8,w:16,h:16},nameSize:{w:130,h:27},detailSize:{w:228,h:82},selected});
const prior=p=>p.cards.map(c=>({id:c.id,w:c.w,h:c.h,dx:c.x-c.item.anchor.x,dy:c.y-c.item.anchor.y}));
function safe(p){for(const k of ['label_overlaps','obstacle_overlaps','offscreen_labels'])assert.equal(p.metrics[k],0,JSON.stringify(p.metrics));for(const c of p.cards)assert.equal(c.reference_kind,'VIEW_ANNOTATION_REFERENCE');}
if(group==='placement'){
 const items=Array.from({length:38},(_,i)=>make('id-'+String(i).padStart(2,'0'),500+(i%2)*22,150+i*11,i===20)),geometry=floatingGeometry(1101,688),obstacles=[{x:12,y:14,w:154,h:340},{x:840,y:14,w:248,h:450},{x:190,y:20,w:600,h:95},{x:12,y:630,w:300,h:40},{x:800,y:630,w:280,h:42}],before=JSON.stringify(items);
 const p=placeFloatingLabels(items,geometry,{obstacles});safe(p);assert.equal(p.total,38);assert(p.cards.some(c=>c.id===items[20].id));assert(p.cards.length>=34,JSON.stringify({visible:p.cards.length,omissions:p.omissions}));assert(p.cards.some(c=>c.x>200&&c.x+c.w<830),'No use of central whitespace');assert.equal(JSON.stringify(items),before);checks.push('names_use_free_interior_space_with_both_manipulators_present');
 const again=placeFloatingLabels(items,geometry,{obstacles});assert.deepEqual(p,again);assert.deepEqual(p,placeFloatingLabels([...items].reverse(),geometry,{obstacles}));checks.push('static_order_is_deterministic_and_has_no_random_jitter');
 const full=placeFloatingLabels(items,floatingGeometry(1800,1000),{obstacles:[]});safe(full);assert.equal(full.cards.length,38);assert.equal(full.omitted,0);checks.push('all_38_names_fit_without_an_arbitrary_page_or_three_name_cap');
 const board=Array.from({length:38},(_,i)=>({...make('b'+String(i).padStart(2,'0'),240+(i%8)*84,180+Math.floor(i/8)*84,i===0),nameSize:{w:130,h:23},solidBounds:{x:216+(i%8)*84,y:156+Math.floor(i/8)*84,w:48,h:48}})),boardPlan=placeFloatingLabels(board,geometry,{obstacles});safe(boardPlan);assert.equal(boardPlan.cards.length,38);checks.push('compact_names_fit_between_board_rows_without_covering_glyphs');
 for(const c of p.cards){assert(!overlaps(c,c.item.solidBounds));assert(c.points.length>=2);assert(c.points[0].x!==c.item.anchor.x||c.points[0].y!==c.item.anchor.y);}checks.push('technical_leaders_attach_to_glyph_outlines_not_model_edges');
 observations.dense_38={visible:p.cards.length,total:p.total,omitted:p.omitted,metrics:p.metrics};
}
if(group==='motion'){
 const items=Array.from({length:16},(_,i)=>make('a'+i,800+(i%4)*180,500+Math.floor(i/4)*120,i===0)),g=floatingGeometry(2400,1800),first=placeFloatingLabels(items,g),old=prior(first);
 const moved=items.map(a=>({...a,anchor:{x:a.anchor.x+13,y:a.anchor.y+9},solidBounds:{...a.solidBounds,x:a.solidBounds.x+13,y:a.solidBounds.y+9}})),p=placeFloatingLabels(moved,g,{previous:old});safe(p);for(const c of p.cards){const before=old.find(a=>a.id===c.id);assert(Math.abs(c.x-c.item.anchor.x-before.dx)<1e-8);assert(Math.abs(c.y-c.item.anchor.y-before.dy)<1e-8);}checks.push('upright_labels_follow_anchor_translation_with_identical_offsets');
 const hover=items.map((a,i)=>({...a,pin:i===4,hovered:i===4})),held=placeFloatingLabels(hover,g,{previous:old}),a=first.cards.find(c=>c.id===items[4].id),b=held.cards.find(c=>c.id===items[4].id);assert.deepEqual([a.x,a.y,a.w,a.h],[b.x,b.y,b.w,b.h]);checks.push('hovering_a_name_preserves_the_click_target_rectangle');
 const control={x:a.x-1,y:a.y-1,w:a.w+2,h:a.h+2},reflow=placeFloatingLabels(items,g,{previous:old,obstacles:[control]});safe(reflow);assert(reflow.cards.some(c=>c.id===a.id));assert(!overlaps(reflow.cards.find(c=>c.id===a.id),control));checks.push('moving_a_manipulator_reflows_names_without_moving_the_model');
 let previous=[];for(let n=0;n<20;n++){const angle=n*.07,rotated=items.map((a,i)=>{const x=1000+Math.cos(i*.39+angle)*360,y=700+Math.sin(i*.39+angle)*280;return {...a,anchor:{x,y},solidBounds:{x:x-12,y:y-12,w:24,h:24}};});const frame=placeFloatingLabels(rotated,g,{previous});safe(frame);assert.equal(frame.cards.length,16);previous=prior(frame);}checks.push('camera_rotation_keeps_names_upright_and_clear_of_projected_solids');
}
if(group==='limits'){
 const items=Array.from({length:38},(_,i)=>make('a'+i,200+(i%4)*35,150+Math.floor(i/4)*10,i===0));
 for(const [w,h]of [[320,300],[578,480],[960,600],[1840,1100]]){const p=placeFloatingLabels(items,floatingGeometry(w,h));safe(p);assert.equal(p.cards.length+p.omitted,p.eligible);assert(p.cards.some(c=>c.id==='a0'));}
 checks.push('small_viewports_report_infeasibility_without_overpainting');
 const blocked=placeFloatingLabels(items,floatingGeometry(1100,800),{obstacles:[{x:0,y:0,w:1100,h:800}]});assert.equal(blocked.cards.length,0);assert.equal(blocked.omitted,38);assert.equal(blocked.eligible,38);assert(blocked.omissions.every(o=>o.reason==='NO_NON_OCCLUDING_CANDIDATE'));checks.push('fully_blocked_space_is_not_misreported_as_name_coverage');
 assert.equal(placeFloatingLabels(items,floatingGeometry(1100,800),{mode:'HIDDEN'}).eligible,0);assert.deepEqual(placeFloatingLabels(items,floatingGeometry(1100,800),{mode:'SELECTED'}).cards.map(c=>c.id),['a0']);checks.push('explicit_visibility_modes_preserve_the_selected_identity');
 const many=Array.from({length:800},(_,i)=>make('m'+String(i).padStart(4,'0'),50+(i%32)*76,60+Math.floor(i/32)*51,i===0)),samples=[];let last;
 for(let n=0;n<3;n++){const start=performance.now();last=placeFloatingLabels(many,floatingGeometry(2560,1440));samples.push(performance.now()-start);safe(last);}assert(Math.max(...samples)<10000);observations.layout_800={samples_ms:samples,visible:last.cards.length,omitted:last.omitted,candidates:last.candidates_tested};checks.push('finite_cost_and_explicit_capacity_on_800_projected_objects');
}
if(group==='renderer'){
 const {CanvasScene}=await load('renderer.js');globalThis.window={devicePixelRatio:1,addEventListener(){},removeEventListener(){}};globalThis.requestAnimationFrame=()=>1;globalThis.cancelAnimationFrame=()=>{};globalThis.CustomEvent=class{constructor(type,options={}){this.type=type;Object.assign(this,options);}};
 const texts=[],context=new Proxy({measureText:t=>({width:String(t).length*7}),fillText:(...a)=>texts.push(a[0])},{get:(o,k)=>o[k]||(()=>{})}),commits=[];
 const canvas={style:{},tabIndex:0,width:1100,height:800,parentElement:{querySelector:()=>null},getContext:()=>context,getBoundingClientRect:()=>({left:0,top:0,width:1100,height:800}),setAttribute(){},addEventListener(){},removeEventListener(){},focus(){},setPointerCapture(){},hasPointerCapture(){return false;},releasePointerCapture(){},dispatchEvent(){}};
 const scene=new CanvasScene(canvas,{onTransform:(id,p)=>commits.push({id,...p})}),project={project_id:'p',revision:7,artifacts:[{id:'a',revision:3,name:'Obiekt A',position:[-8,0,0],size:1},{id:'b',revision:4,name:'Obiekt B',position:[8,0,0],size:1}],relations:[]},before=JSON.stringify(project);
 scene.setData(project,null,{type:'artifact',id:'a'});scene.fit();scene.setMode('rotate');let packet;scene.setAnnotationPresenter(p=>packet=p);scene.hover={type:'face',id:'a',face:'boundary'};scene.draw();
 assert(packet.reserved.length>0);assert(packet.reserved.every(r=>Number.isFinite(r.x)&&r.w>0));checks.push('live_transform_gizmos_reserve_real_screen_space_before_annotation_placement');
 assert.equal(scene.referenceCaption(scene.hover),'Obiekt A / Granica');assert(!texts.some(t=>String(t).includes('Obiekt A / Granica')));checks.push('main_scene_hover_caption_leaves_canvas_for_its_separate_context_strip');
 assert(packet.labels.some(l=>l.node.artifact.id==='a'&&l.node.artifact.revision===3));assert.equal(JSON.stringify(project),before);checks.push('same_id_revision_and_project_bytes_reach_the_annotation_presenter');
 scene.setAnnotationPresenter(null);scene.draw();assert(texts.some(t=>String(t).includes('Obiekt A / Granica')));checks.push('standalone_process_renderers_keep_their_existing_hud_protocol');scene.dispose();
}
assert(checks.length>=3,'Unknown group');console.log(JSON.stringify({status:'PASS',group,checks,observations,qualification:'CONTROLLED_PRODUCTION_CODE;NO_GLOBAL_OPTIMUM_OR_HUMAN_READING_SPEED_CLAIM'}));
