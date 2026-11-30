/* R65: finite, deterministic screen-space annotation placement.
 * Coordinates and leaders belong to the view, never to project.relations.
 * Hard constraints protect glyphs, controls and other names. Infeasibility is
 * explicit; neither an empty layout nor a hidden name counts as coverage. */
const cmp=(a,b)=>String(a)<String(b)?-1:String(a)>String(b)?1:0;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
export const overlaps=(a,b,p=0)=>a.x<b.x+b.w+p&&a.x+a.w+p>b.x&&a.y<b.y+b.h+p&&a.y+a.h+p>b.y;
const center=r=>({x:r.x+r.w/2,y:r.y+r.h/2});
const valid=r=>r&&[r.x,r.y,r.w,r.h].every(Number.isFinite)&&r.w>=0&&r.h>=0;
class SpaceIndex{
 constructor(width,height){this.width=width;this.height=height;this.cells=new Map();}
 keys(r,p=0){const out=[];const x0=Math.floor(clamp(r.x-p,-64,this.width+64)/64),x1=Math.floor(clamp(r.x+r.w+p,-64,this.width+64)/64),y0=Math.floor(clamp(r.y-p,-64,this.height+64)/64),y1=Math.floor(clamp(r.y+r.h+p,-64,this.height+64)/64);
  for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++)out.push(x+':'+y);return out;}
 add(r){for(const key of this.keys(r)){if(!this.cells.has(key))this.cells.set(key,[]);this.cells.get(key).push(r);}}
 near(r,p=0){return new Set(this.keys(r,p).flatMap(k=>this.cells.get(k)||[]));}
 collides(r,p=3){for(const other of this.near(r,p))if(overlaps(r,other,p))return true;return false;}
}
function segmentHits(a,b,r){
 // Liang–Barsky against the open interior: touching the owning outline is OK.
 let lo=0,hi=1;const dx=b.x-a.x,dy=b.y-a.y,eps=.1;
 for(const [p,q]of [[-dx,a.x-r.x-eps],[dx,r.x+r.w-a.x-eps],[-dy,a.y-r.y-eps],[dy,r.y+r.h-a.y-eps]]){
  if(Math.abs(p)<1e-9){if(q<0)return false;}else{const t=q/p;if(p<0)lo=Math.max(lo,t);else hi=Math.min(hi,t);if(lo>hi)return false;}
 }return hi>lo&&hi>0&&lo<1;
}
function crosses(a,b,c,d){const f=(p,q,r)=>(q.x-p.x)*(r.y-p.y)-(q.y-p.y)*(r.x-p.x);return f(a,b,c)*f(a,b,d)<0&&f(c,d,a)*f(c,d,b)<0;}
function boundary(rect,toward){
 const c=center(rect),dx=toward.x-c.x,dy=toward.y-c.y;
 const k=Math.min(dx?rect.w/2/Math.abs(dx):Infinity,dy?rect.h/2/Math.abs(dy):Infinity);
 return Number.isFinite(k)?{x:c.x+dx*k,y:c.y+dy*k}:c;
}
function leader(item,rect,index,others=[]){
 const end=boundary(rect,item.anchor),body=valid(item.solidBounds)?item.solidBounds:{x:item.anchor.x-2,y:item.anchor.y-2,w:4,h:4},start=boundary(body,end);
 const routes=[[start,end],[start,{x:start.x,y:end.y},end],[start,{x:end.x,y:start.y},end]];
 let best=null;
 for(const points of routes){let blocked=0,length=0,crossings=0;const touched=new Set();
  for(let i=1;i<points.length;i++){
   const a=points[i-1],b=points[i],box={x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),w:Math.abs(a.x-b.x),h:Math.abs(a.y-b.y)};
   length+=Math.hypot(b.x-a.x,b.y-a.y);
   for(const obstacle of index.near(box))if(obstacle.owner!==item.id&&!touched.has(obstacle)&&segmentHits(a,b,obstacle)){touched.add(obstacle);blocked++;}
   for(const prior of others)for(let j=1;j<prior.length;j++)if(crosses(a,b,prior[j-1],prior[j]))crossings++;
  }
  const cost=blocked*10000+crossings*40+length;
  if(!best||cost<best.cost)best={points,blocked,crossings,length,cost};
 }return best;
}
function candidates(item,w,h,geometry,previous){
 const {width,height,pad}=geometry,body=valid(item.solidBounds)?item.solidBounds:{x:item.anchor.x-2,y:item.anchor.y-2,w:4,h:4},rows=[],seen=new Set();
 const add=(x,y,retained=false)=>{if(x<pad||y<pad||x+w>width-pad||y+h>height-pad)return;
  const key=Math.round(x*2)+':'+Math.round(y*2);if(seen.has(key))return;seen.add(key);
  const distance=Math.hypot(x+w/2-item.anchor.x,y+h/2-item.anchor.y),change=previous?Math.hypot(x-item.anchor.x-previous.dx,y-item.anchor.y-previous.dy):0;
  rows.push({x,y,w,h,retained,cost:distance+change*.32-(retained?45:0)});};
 if(previous)add(item.anchor.x+previous.dx,item.anchor.y+previous.dy,true);
 const halfW=body.w/2+w/2+7,halfH=body.h/2+h/2+7;
 for(const extra of [0,24,56,100,166,250])for(let i=0;i<16;i++){
  const a=i*Math.PI/8,c=Math.cos(a),s=Math.sin(a);
  add(item.anchor.x+c*(halfW+extra)-w/2,item.anchor.y+s*(halfH+extra)-h/2);
 }
 rows.sort((a,b)=>a.cost-b.cost||a.y-b.y||a.x-b.x);return {rows,add};
}
export function floatingGeometry(width,height){return {width:Math.max(0,width),height:Math.max(0,height),pad:10,insets:{left:20,right:20,bottom:76},strategy:'FREE_SCREEN_SPACE;NO_RAILS'};}
export function placeFloatingLabels(items,geometry,{obstacles=[],previous=[],mode='AUTO'}={}){
 const {width,height,pad}=geometry,index=new SpaceIndex(width,height),lineIndex=new SpaceIndex(width,height),prior=new Map(previous.map(r=>[r.id,r])),cards=[],omissions=[],globalCache=new Map();
 const all=items.filter(i=>i&&Number.isFinite(i.anchor?.x)&&Number.isFinite(i.anchor?.y));
 const hard=obstacles.filter(valid).map(r=>({...r,kind:'control'}));
 for(const i of all)if(valid(i.solidBounds))hard.push({...i.solidBounds,owner:i.id,kind:'glyph'});
 for(const r of hard)if(overlaps(r,{x:0,y:0,w:width,h:height})){index.add(r);lineIndex.add(r);}
 const inside=i=>valid(i.solidBounds)?overlaps(i.solidBounds,{x:0,y:0,w:width,h:height}):i.anchor.x>=0&&i.anchor.x<=width&&i.anchor.y>=0&&i.anchor.y<=height;
 const eligible=all.filter(i=>inside(i)||i.selected).filter(i=>mode!=='HIDDEN'&&(mode!=='SELECTED'||i.selected||i.endpointRole));
 eligible.sort((a,b)=>Number(!!b.selected)-Number(!!a.selected)||Number(!!b.pin)-Number(!!a.pin)||Number(!!b.hovered)-Number(!!a.hovered)||Number(!!b.endpointRole)-Number(!!a.endpointRole)||Number(!!prior.get(b.id))-Number(!!prior.get(a.id))||cmp(a.id,b.id));
 let tested=0;
 for(const item of eligible){
  const expanded=mode==='AUTO'&&!!(item.selected||item.hoveredFace||item.heldExpanded||item.focused||item.endpointRole),measure=expanded?item.detailSize:item.nameSize;
  const w=Math.min(Math.max(44,measure?.w||150),Math.max(0,width-pad*2)),h=measure?.h||(expanded?70:26);
  if(w<44||h>height-pad*2){omissions.push({id:item.id,reason:'INSUFFICIENT_VIEWPORT'});continue;}
  const old=prior.get(item.id),{rows,add}=candidates(item,w,h,geometry,old);let chosen=null;
  if(item.pin){const pinned=rows.find(r=>r.retained);if(pinned&&!index.collides(pinned))chosen=pinned;}
  if(!chosen)for(const r of rows){tested++;if(!index.collides(r)){chosen=r;break;}}
  // A finite full-frame fallback uses the remaining whitespace, not a sidebar.
  // It is only evaluated when no local orbital candidate is feasible.
  if(!chosen){
   rows.length=0;const key=w+':'+h;
   if(!globalCache.has(key)){
    const pool=[],columns=Math.min(16,Math.max(1,Math.floor((width-pad*2-w)/Math.max(20,w*.5)))),rows=Math.min(16,Math.max(1,Math.floor((height-pad*2-h)/Math.max(12,h+5))));
    for(let iy=0;iy<=rows;iy++)for(let ix=0;ix<=columns;ix++){
     const r={x:pad+(width-pad*2-w)*ix/columns,y:pad+(height-pad*2-h)*iy/rows,w,h};if(!index.collides(r))pool.push(r);
    }globalCache.set(key,pool);
   }
   for(const r of globalCache.get(key))add(r.x,r.y);
   rows.sort((a,b)=>a.cost-b.cost||a.y-b.y||a.x-b.x);
   for(const r of rows){tested++;if(!index.collides(r)){chosen=r;break;}}
  }
  if(!chosen&&expanded){
   // Keep identity visible even if a multi-line description cannot fit.
   const compact={...item,selected:false,hovered:false,focused:false,endpointRole:null};
   const size=item.nameSize||{w:150,h:26},tries=candidates(compact,Math.min(size.w,width-pad*2),size.h,geometry,old).rows;
   for(const r of tries){tested++;if(!index.collides(r)){chosen=r;break;}}
  }
  if(!chosen){omissions.push({id:item.id,reason:'NO_NON_OCCLUDING_CANDIDATE'});continue;}
  const card={...chosen,id:item.id,item,expanded:expanded&&chosen.h===(item.detailSize?.h||70),offscreen:!inside(item),points:[],blocked_leader_segments:0,reference_kind:'VIEW_ANNOTATION_REFERENCE'};
  cards.push(card);index.add({...chosen,owner:item.id,kind:'label'});lineIndex.add({...chosen,owner:item.id,kind:'label'});
 }
 // Route against the final label set, including labels placed after this one.
 const routed=[];for(const c of cards){const route=leader(c.item,c,lineIndex,routed);c.points=route.points;c.blocked_leader_segments=route.blocked;routed.push(c.points);}
 let labelOverlaps=0,obstacleOverlaps=0,offscreen=0,crossings=0;
 for(let i=0;i<cards.length;i++){
  const a=cards[i];if(a.x<0||a.y<0||a.x+a.w>width||a.y+a.h>height)offscreen++;
  if(hard.some(r=>overlaps(a,r)))obstacleOverlaps++;
  for(let j=i+1;j<cards.length;j++){const b=cards[j];if(overlaps(a,b))labelOverlaps++;
   for(let u=1;u<a.points.length;u++)for(let v=1;v<b.points.length;v++)if(crosses(a.points[u-1],a.points[u],b.points[v-1],b.points[v]))crossings++;}
 }
 return {schema:'lion.scene-annotations/v2',strategy:geometry.strategy,cards,total:all.length,eligible:eligible.length,offscreen_anchors:all.filter(i=>!inside(i)).length,
  omitted:omissions.length,omissions,capacity:cards.length,pages:1,page:0,candidates_tested:tested,
  metrics:{label_overlaps:labelOverlaps,obstacle_overlaps:obstacleOverlaps,offscreen_labels:offscreen,leader_crossings:crossings,leaders_crossing_protected_regions:cards.filter(c=>c.blocked_leader_segments>0).length},
  qualification:'FINITE_HEURISTIC;EXPLICIT_INFEASIBILITY;UPRIGHT_VIEW_REFERENCES;NOT_SEMANTIC_RELATIONS_OR_GLOBAL_OPTIMUM'};
}
