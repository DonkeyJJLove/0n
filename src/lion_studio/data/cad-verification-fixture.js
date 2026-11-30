/* Production components; the model, undo history and write owner are fixtures. */
import {CanvasScene,GEOMETRY} from './renderer.js';
import {signature} from './cad-geometry-contract.mjs';
const host=document.getElementById('canvas-wrap'),canvas=document.getElementById('scene');
const project={project_id:'cad-browser-check',artifacts:[
 {id:'a',name:'Artifact A',position:[-4,0,0],size:1,metadata:{}},
 {id:'b',name:'Artifact B',position:[4,0,0],size:1,metadata:{}}],
 relations:[{id:'ab',kind:'depends_on',source:{artifact_id:'a'},target:{artifact_id:'b'}}]};
const state={project,selection:{type:'artifact',id:'a'},undoCount:0,redoCount:0};
const commits=[],undo=[],redo=[];let readonly=false,scene;
const clone=value=>JSON.parse(JSON.stringify(value));
function refresh(){scene.setData(project,null,state.selection);window.dispatchEvent(new Event('lion:statechange'));}
function transform(id,patch){
 if(readonly)return false;
 const artifact=project.artifacts.find(a=>a.id===id);if(!artifact)return false;
 undo.push(clone(artifact));redo.length=0;
 if(patch.position)artifact.position=patch.position.slice();
 if(patch.rotation)artifact.metadata.view_rotation=patch.rotation.slice();
 if(patch.size!==undefined)artifact.size=patch.size;
 state.undoCount=undo.length;state.redoCount=0;commits.push({id,...clone(patch)});refresh();return true;
}
scene=new CanvasScene(canvas,{onSelect:value=>{state.selection=value;window.dispatchEvent(new Event('lion:statechange'));},
 onMove:(id,position)=>transform(id,{position}),onTransform:transform});
window.LionStudio={scene,state,getSceneContext:()=>({project,selection:state.selection,transient:readonly}),
 transformArtifact:transform,executeAction:action=>{
 const from=action==='undo'?undo:redo,to=action==='undo'?redo:undo;
 const value=from.pop();if(!value)return false;
 const artifact=project.artifacts.find(a=>a.id===value.id);to.push(clone(artifact));Object.assign(artifact,value);
 state.undoCount=undo.length;state.redoCount=redo.length;refresh();return true;
 },selectRelation:id=>{if(!project.relations.some(r=>r.id===id))return false;state.selection={type:'relation',id};scene.selection=state.selection;window.dispatchEvent(new Event('lion:statechange'));return true;}};
refresh();
await new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='./controls.js';script.onload=resolve;script.onerror=reject;document.body.append(script);});
const panel=window.LionSceneControls.panel,q=s=>panel.querySelector(s);
const tick=()=>new Promise(resolve=>setTimeout(resolve,35));
function assert(condition,message){if(!condition)throw Error(message);}
function change(selector,value){const element=q(selector);assert(element,'missing '+selector);element.value=String(value);element.dispatchEvent(new Event('change',{bubbles:true}));}
function click(selector){const element=q(selector);assert(element,'missing '+selector);element.click();}
function key(value){canvas.dispatchEvent(new KeyboardEvent('keydown',{key:value,bubbles:true,cancelable:true}));}
async function size(width,height){host.style.width=width+'px';host.style.height=height+'px';await tick();scene.resize();await tick();}
function inside(){const r=panel.getBoundingClientRect(),h=host.getBoundingClientRect();return {panel_width:r.width,host_width:h.width,left:r.left-h.left,right:h.right-r.right,inside:r.left>=h.left-1&&r.right<=h.right+1};}
window.cadCheck=async()=>{
 const cases=[];
 async function check(name,fn){try{const observed=await fn();cases.push({case:name,status:'PASS',observed:observed??null});}catch(error){cases.push({case:name,status:'FAIL',reason:error.message});}}
 await size(1200,700);panel.classList.remove('collapsed');await tick();
 const desktop_width=parseFloat(getComputedStyle(panel).width);
 await check('desktop_layout',()=>{assert(innerWidth===1280&&innerHeight===900,'unqualified browser viewport');assert(inside().inside,'dock outside desktop scene');return {width_px:desktop_width,viewport_width:innerWidth,viewport_height:innerHeight};});
 await check('collapsed',async()=>{click('[data-cad=collapse]');await tick();assert(panel.classList.contains('collapsed'),'collapse did not persist');assert(getComputedStyle(q('.cad-body')).display==='none','body remains visible');assert(q('[data-cad=collapse]').getAttribute('aria-expanded')==='false','aria state mismatch');const width=panel.getBoundingClientRect().width;click('[data-cad=collapse]');await tick();assert(!panel.classList.contains('collapsed'),'expand failed');return {collapsed_width:width};});
 await check('narrow_layout',async()=>{await size(340,700);const measured=inside();assert(measured.inside,'dock overflows narrow scene: '+JSON.stringify(measured));scene.updateViewport();const right=scene.viewport.left+scene.viewport.width;assert(right<=measured.left+1,'viewport is obscured by the narrow-scene dock');return {...measured,viewport_right:right};});
 await check('short_hover_focus',async()=>{await size(900,240);assert(host.classList.contains('cad-short'),'short scene was not detected');q('[data-cad=collapse]').focus();await tick();assert(getComputedStyle(q('.cad-body')).display!=='none','focus cannot reveal short controls');assert(inside().inside,'short dock outside scene');canvas.focus();return {short:true,focus_reveals_controls:true};});
 await size(1200,700);panel.classList.remove('collapsed');await tick();
 await check('control_hit_targets',()=>{for(const selector of ['[data-cad=collapse]','[data-mode=orbit]','[data-mode=pan]','[data-cad=zoom-in]','[data-cad=zoom-out]']){const button=q(selector);button.scrollIntoView({block:'nearest'});const r=button.getBoundingClientRect(),hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);assert(r.width>0&&r.height>0&&hit?.closest('button')===button,'control cannot receive a pointer: '+selector);}return {actual_dom_hit_targets:5};});
 await check('viewport_picking',async()=>{scene.updateViewport();scene.fit();scene.draw();const rect=panel.getBoundingClientRect(),cr=canvas.getBoundingClientRect(),v=scene.viewport;assert(v.left+v.width<=rect.left-cr.left+1,'scene viewport overlaps expanded dock');assert(v.width>20&&v.height>20,'viewport collapsed');const p=scene.projectPoint(scene.nodes.get('a').position),hit=scene.pick(p.x,p.y);assert(hit?.id==='a','projected artifact is not pickable');return {viewport:clone(v),hit};});
 await check('camera_controls',()=>{const yaw=scene.yaw,scale=scene.scale;click('[data-mode=pan]');assert(scene.mode==='pan','pan mode');click('[data-mode=orbit]');assert(scene.mode==='orbit','orbit mode');click('[data-cad=zoom-in]');assert(scene.scale>scale,'zoom-in');click('[data-cad=zoom-out]');assert(Math.abs(scene.scale-scale)<.01,'zoom-out inverse');click('[data-cad=focus]');assert(!q('#cad-status').classList.contains('cad-error'),'focus selection failed');click('[data-cad=home]');assert(scene.viewMode==='model'&&Number.isFinite(scene.yaw),'home failed');return {previous_yaw:yaw,current_yaw:scene.yaw};});
 await check('orientation_cube',()=>{for(const view of ['front','top','right']){click('[data-view='+view+']');assert(q('#cad-preset').value===view,'cube preset '+view);assert(Number.isFinite(scene.yaw)&&Number.isFinite(scene.pitch),'invalid camera');}change('#cad-preset','iso');});
 await check('numeric_validation',async()=>{state.selection={type:'artifact',id:'a'};refresh();q('#cad-object-tools').open=true;change('#cad-property','position');change('#cad-x','1.5');change('#cad-y','2');change('#cad-z','3');click('[data-cad=apply]');await tick();assert(project.artifacts[0].position[0]===1.5,'valid numeric patch not delivered');const count=commits.length;change('#cad-x','');click('[data-cad=apply]');await tick();assert(commits.length===count,'empty numeric value reached owner');assert(q('#cad-status').classList.contains('cad-error'),'invalid value has no feedback');change('#cad-property','size');change('#cad-x','0');click('[data-cad=apply]');await tick();assert(commits.length===count,'invalid size reached owner');return {valid_commit:true,empty_rejected:true,invalid_size_rejected:true};});
 await check('undo_redo_callbacks',async()=>{change('#cad-property','size');change('#cad-x','2');click('[data-cad=apply]');await tick();assert(project.artifacts[0].size===2,'size update failed');click('[data-cad=undo]');await tick();assert(project.artifacts[0].size===1,'undo callback failed');click('[data-cad=redo]');await tick();assert(project.artifacts[0].size===2,'redo callback failed');return {owner:'FIXTURE_UNDO_OWNER;PRODUCTION_BUTTON_HANDLERS'};});
 await check('transform_keyboard',async()=>{state.selection={type:'artifact',id:'a'};refresh();for(const [mode,shortcut,property] of [['move','g','position'],['rotate','r','rotation'],['scale','s','size']]){click('[data-mode='+mode+']');assert(scene.mode===mode,'mode '+mode);key(shortcut);assert(scene.mode===mode,'shortcut '+shortcut);key('x');const count=commits.length;key('ArrowRight');await tick();assert(commits.length===count+1&&Object.hasOwn(commits.at(-1),property),'keyboard '+property+' not delivered to owner');}key('o');assert(scene.mode==='orbit','orbit shortcut');key('p');assert(scene.mode==='pan','pan shortcut');key('Home');assert(scene.fitted,'home shortcut');});
 await check('snap',()=>{click('[data-mode=move]');change('#cad-axis','x');change('#cad-step','2');q('#cad-snap').checked=true;q('#cad-snap').dispatchEvent(new Event('change',{bubbles:true}));assert(scene.transformOptions.snap&&scene.transformOptions.translationStep===2&&scene.transformOptions.axis==='x','snap options not applied');const old=scene.transformOptions.translationStep;change('#cad-step','-1');assert(scene.transformOptions.translationStep===old,'negative step accepted');assert(q('#cad-status').classList.contains('cad-error'),'bad step missing error');});
 await check('readonly',()=>{readonly=true;window.LionSceneControls.refresh();assert(q('[data-cad=apply]').disabled&&q('[data-mode=move]').disabled,'readonly controls enabled');const count=commits.length;click('[data-cad=apply]');assert(commits.length===count,'disabled apply reached owner');readonly=false;window.LionSceneControls.refresh();});
 q('#cad-object-tools').open=false;await tick();
 return {desktop_width,cases,scene_geometry:signature(GEOMETRY),environment:{inner_width:innerWidth,inner_height:innerHeight,device_scale:devicePixelRatio}};
};
let pending;
window.cadInputSetup=async mode=>{
 await size(1200,700);readonly=false;project.artifacts[0].position=[-4,0,0];project.artifacts[0].size=1;project.artifacts[0].metadata={};
 state.selection={type:'artifact',id:'a'};refresh();scene.preset('front');scene.fit();scene.setTransformOptions({axis:'x',snap:true,translationStep:1});scene.setMode(['cancel','picking'].includes(mode)?'move':mode==='wheel'?'orbit':mode);scene.draw();
 let start={x:60,y:620},end={x:125,y:590};
 if(['move','scale','cancel'].includes(mode)){const handle=scene.gizmoHits.find(h=>h.axis==='x')||scene.gizmoHits[0];assert(handle?.p,'missing '+mode+' handle');start=handle.p;end={x:start.x+60,y:start.y-20};}
 if(mode==='rotate'){const ring=scene.gizmoHits.find(h=>h.points);assert(ring,'missing rotation ring');start=ring.points[0];end=ring.points[16];}
 if(mode==='picking'){start=scene.projectPoint(scene.nodes.get('b').position);end=start;scene.setMode('orbit');scene.draw();}
 const rect=canvas.getBoundingClientRect();pending={mode,commits:commits.length,yaw:scene.yaw,scale:scene.scale,target:clone(scene.target)};
 return {start:{x:Math.round(start.x+rect.left),y:Math.round(start.y+rect.top)},end:{x:Math.round(end.x+rect.left),y:Math.round(end.y+rect.top)}};
};
window.cadInputResult=()=>{const p=pending;let okay=false;
 if(p.mode==='orbit')okay=scene.yaw!==p.yaw;
 if(p.mode==='pan')okay=JSON.stringify(scene.target)!==JSON.stringify(p.target);
 if(['move','rotate','scale'].includes(p.mode))okay=commits.length===p.commits+1&&Object.hasOwn(commits.at(-1),{move:'position',rotate:'rotation',scale:'size'}[p.mode]);
 if(p.mode==='cancel')okay=scene.pointer===null&&scene.preview===null&&commits.length===p.commits;
 if(p.mode==='picking')okay=state.selection?.id==='b';
 if(p.mode==='wheel')okay=Number.isFinite(scene.scale)&&Math.abs(scene.scale-p.scale)>1e-7;
 return {case:'native_input_'+p.mode,status:okay?'PASS':'FAIL',observed:{selection:state.selection,owner_commit_count:commits.length-p.commits,pointer_active:Boolean(scene.pointer),...(p.mode==='wheel'?{scale_before:p.scale,scale_after:scene.scale,expected:'nonzero native wheel changes scale'}:{})},...(okay?{}:{reason:'Native input did not produce the declared production handler effect'})};
};
