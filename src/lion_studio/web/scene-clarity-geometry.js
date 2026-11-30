/* Deterministic view geometry. No model mutation, invented relation or inference. */
const finite=(n,d=0)=>Number.isFinite(n)?n:d;
const compare=(a,b)=>String(a)<String(b)?-1:String(a)>String(b)?1:0;
export const intersects=(a,b,pad=0)=>a.x<b.x+b.w+pad&&a.x+a.w+pad>b.x&&a.y<b.y+b.h+pad&&a.y+a.h+pad>b.y;
const key=a=>String(a.id);

export function displayLayout(artifacts,relations,profile='SPATIAL',anchorId=null){
 const rows=[...artifacts].filter(a=>a&&typeof a.id==='string').sort((a,b)=>compare(key(a),key(b)));
 const byId=new Map(rows.map(a=>[a.id,a])),positions=new Map(),groups=new Map();
 if(profile==='SPATIAL')return {profile,positions,basis:'STORED_MODEL_POSITION',anchor_id:null};
 const gap=Math.max(7,...rows.map(a=>Math.min(100,Math.max(.1,finite(a.size,1)))*5.3));
 if(profile==='BOARD'){
  const columns=Math.max(1,Math.ceil(Math.sqrt(rows.length*1.4))),height=Math.ceil(rows.length/columns);
  rows.forEach((a,i)=>positions.set(a.id,[(i%columns-(columns-1)/2)*gap,((height-1)/2-Math.floor(i/columns))*gap,0]));
  return {profile,positions,groups,basis:'ID_SORTED_DISPLAY_GRID;NOT_MODEL_COORDINATES',anchor_id:null};
 }
 if(profile==='STRUCTURE'){
  // A forest of declared parent_id edges; absent parents remain explicit roots.
  const children=new Map(rows.map(a=>[a.id,[]]));
  for(const a of rows)if(byId.has(a.parent_id)&&a.parent_id!==a.id)children.get(a.parent_id).push(a);
  const seen=new Set();let cursor=0;
  function visit(a,depth){if(seen.has(a.id))return;seen.add(a.id);
   const start=cursor;for(const child of children.get(a.id)||[])visit(child,depth+1);
   if(cursor===start)cursor++;
   positions.set(a.id,[depth*gap*1.3,-(start+cursor-1)*gap/2,0]);groups.set(a.id,{depth,parent_id:a.parent_id??null});
  }
  for(const a of rows.filter(a=>!byId.has(a.parent_id)||a.parent_id===a.id))visit(a,0);
  for(const a of rows)if(!seen.has(a.id))visit(a,0); // malformed cyclic imports stay finite
  return {profile,positions,groups,basis:'DECLARED_PARENT_ID;DISPLAY_ONLY',anchor_id:null};
 }
 if(profile!=='RELATIONS')throw Error('SCENE_REPRESENTATION_UNKNOWN');
 const adjacency=new Map(rows.map(a=>[a.id,new Set()]));
 for(const r of relations||[]){const a=r?.source?.artifact_id,b=r?.target?.artifact_id;
  if(adjacency.has(a)&&adjacency.has(b)&&a!==b){adjacency.get(a).add(b);adjacency.get(b).add(a);}}
 const root=byId.has(anchorId)?anchorId:[...rows].sort((a,b)=>adjacency.get(b.id).size-adjacency.get(a.id).size||compare(a.id,b.id))[0]?.id;
 const distances=new Map(),queue=root?[root]:[];if(root)distances.set(root,0);
 for(let i=0;i<queue.length;i++)for(const next of [...adjacency.get(queue[i])].sort(compare))if(!distances.has(next)){distances.set(next,distances.get(queue[i])+1);queue.push(next);}
 const max=Math.max(0,...distances.values()),rings=new Map();
 for(const a of rows){const distance=distances.has(a.id)?distances.get(a.id):max+1;
  if(!rings.has(distance))rings.set(distance,[]);rings.get(distance).push(a);
  groups.set(a.id,{hops:distances.has(a.id)?distance:null,disconnected:!distances.has(a.id)});}
 let radius=0;
 for(const [level,members]of [...rings].sort((a,b)=>a[0]-b[0])){
  if(level===0&&members.length===1){positions.set(members[0].id,[0,0,0]);continue;}
  radius=Math.max(radius+gap*1.35,members.length*gap/(2*Math.PI));
  members.forEach((a,i)=>{const angle=-Math.PI/2+i*2*Math.PI/members.length;positions.set(a.id,[radius*Math.cos(angle),radius*Math.sin(angle),0]);});
 }
 return {profile,positions,groups,basis:'UNWEIGHTED_UNDIRECTED_HOPS;NOT_SEMANTIC_DISTANCE',anchor_id:root??null};
}

export function legendGeometry(width,height,{compact=false,advanced=false}={}){
 width=Math.max(0,finite(width));height=Math.max(0,finite(height));
 const cardWidth=Math.max(144,Math.min(252,Math.round(width*.24))),cardHeight=66,pad=12;
 const rails=width>=1240&&!advanced?['left','right']:advanced?['left']:['right'];
 const insets={left:rails.includes('left')?cardWidth+28:compact?64:170,right:advanced?270:rails.includes('right')?cardWidth+28:24};
 return {width,height,cardWidth,cardHeight,pad,rails,insets};
}
function segmentCross(a,b,c,d){
 const cross=(p,q,r)=>(q.x-p.x)*(r.y-p.y)-(q.y-p.y)*(r.x-p.x);
 return cross(a,b,c)*cross(a,b,d)<0&&cross(c,d,a)*cross(c,d,b)<0;
}
// Order-preserving minimum-cost matching to an ordered subset of one rail.
// Greedy nearest-slot matching can strand the final name above all earlier ones.
function matchRail(items,slots){
 const ordered=[...items].sort((a,b)=>a.anchor.y-b.anchor.y||compare(a.id,b.id));
 const rail=[...slots].sort((a,b)=>a.y-b.y),n=ordered.length,m=rail.length;
 if(!n)return [];
 const cost=(item,slot)=>Math.abs(slot.y+slot.h/2-item.anchor.y)+Math.abs((slot.side==='left'?slot.x+slot.w:slot.x)-item.anchor.x)*.14;
 const dp=Array.from({length:n+1},()=>Array(m+1).fill(Infinity)),take=Array.from({length:n+1},()=>Array(m+1).fill(false));
 dp[0].fill(0);
 for(let i=1;i<=n;i++)for(let j=i;j<=m;j++){
  const matched=dp[i-1][j-1]+cost(ordered[i-1],rail[j-1]),skipped=dp[i][j-1];
  take[i][j]=matched<skipped;dp[i][j]=take[i][j]?matched:skipped;
 }
 const pairs=[];let i=n,j=m;
 while(i&&j){if(take[i][j]){pairs.push({item:ordered[--i],slot:rail[--j]});}else j--;}
 return pairs.reverse();
}
export function packLegends(items,geometry,{obstacles=[],page=0,query='',mode='AUTO'}={}){
 const {width,height,cardWidth:w,cardHeight:h,pad,rails}=geometry;
 const slots=[];
 for(const side of rails)for(let y=pad;y+h<=height-62;y+=h+8){
  const slot={x:side==='left'?pad:width-w-pad,y,w,h,side};
  if(slot.x>=pad&&slot.x+w<=width-pad&&!obstacles.some(o=>intersects(slot,o,5)))slots.push(slot);
 }
 const filter=String(query).trim().toLocaleLowerCase(),all=items.filter(i=>Number.isFinite(i.anchor?.x)&&Number.isFinite(i.anchor?.y));
 let eligible=all.filter(i=>!filter||(i.name+' '+i.id+' '+i.brief).toLocaleLowerCase().includes(filter)||i.selected);
 if(mode==='SELECTED')eligible=eligible.filter(i=>i.selected||i.endpointRole);
 if(mode==='HIDDEN')eligible=[];
 const priority=(a,b)=>Number(!!b.selected)-Number(!!a.selected)||Number(!!b.hovered)-Number(!!a.hovered)||Number(!!b.endpointRole)-Number(!!a.endpointRole)||compare(a.id,b.id);
 eligible.sort(priority);
 const capacity=Math.min(slots.length,width<700?3:24),mandatory=eligible.filter(i=>i.selected||i.hovered||i.endpointRole).slice(0,capacity);
 const rest=eligible.filter(i=>!mandatory.includes(i)),remaining=Math.max(0,capacity-mandatory.length);
 const pages=remaining?Math.max(1,Math.ceil(rest.length/remaining)):1,current=Math.max(0,Math.min(pages-1,Math.trunc(finite(page))));
 const selected=[...mandatory,...rest.slice(current*remaining,current*remaining+remaining)];
 // Prefer the nearer rail, balance its finite capacity, then preserve vertical
 // order on each side. This reduces crossings without a force simulation.
 const railSlots=new Map(rails.map(side=>[side,slots.filter(s=>s.side===side)])),members=new Map(rails.map(side=>[side,[]]));
 const horizontal=(item,side)=>{const s=railSlots.get(side)[0];return s?Math.abs((side==='left'?s.x+w:s.x)-item.anchor.x):Infinity;};
 for(const item of selected){const preferred=[...rails].sort((a,b)=>horizontal(item,a)-horizontal(item,b)||compare(a,b))[0];members.get(preferred).push(item);}
 if(rails.length===2)for(const side of rails){
  const other=rails.find(r=>r!==side),group=members.get(side),capacity=railSlots.get(side).length;
  group.sort((a,b)=>(horizontal(a,other)-horizontal(a,side))-(horizontal(b,other)-horizontal(b,side))||compare(a.id,b.id));
  if(group.length>capacity)members.get(other).push(...group.splice(0,group.length-capacity));
 }
 const assignments=rails.flatMap(side=>matchRail(members.get(side),railSlots.get(side)));
 const cards=assignments.map(({item,slot})=>{
  const end={x:slot.side==='left'?slot.x+w:slot.x,y:slot.y+h/2};
  const elbow={x:end.x+(slot.side==='left'?12:-12),y:end.y};
  return {...slot,id:item.id,item,points:[item.anchor,elbow,end],reference_kind:'VIEW_ANNOTATION_REFERENCE'};
 });
 let overlaps=0,obstacleOverlaps=0,offscreen=0,crossings=0;
 for(let i=0;i<cards.length;i++){
  const a=cards[i];if(a.x<0||a.y<0||a.x+a.w>width||a.y+a.h>height)offscreen++;
  if(obstacles.some(o=>intersects(a,o)))obstacleOverlaps++;
  for(let j=i+1;j<cards.length;j++){const b=cards[j];if(intersects(a,b))overlaps++;
   if(segmentCross(a.points[0],a.points[1],b.points[0],b.points[1]))crossings++;}
 }
 return {schema:'lion.scene-annotations/v1',cards,page:current,pages,capacity,total:all.length,eligible:eligible.length,
  omitted:Math.max(0,eligible.length-cards.length),metrics:{label_overlaps:overlaps,obstacle_overlaps:obstacleOverlaps,offscreen_labels:offscreen,leader_crossings:crossings},
  qualification:'DISPLAY_REFERENCES;NOT_ARTIFACT_RELATIONS;NO_READING_SPEED_CLAIM'};
}
