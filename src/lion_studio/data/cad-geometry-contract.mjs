/* Differential regression of the shared renderer contract, not a glyph goal. */
export function signature(geometry){
 if(!geometry||typeof geometry.profile!=='string'||!geometry.profile||
    !Array.isArray(geometry.vertices)||geometry.vertices.length<4||geometry.vertices.length>512||
    !Array.isArray(geometry.faces)||geometry.faces.length<4||geometry.faces.length>512)
  return {valid:false,reason:'Missing or unbounded shared geometry'};
 if(geometry.vertices.some(v=>!Array.isArray(v)||v.length!==3||!v.every(Number.isFinite)))
  return {valid:false,reason:'Invalid shared vertices'};
 const edges=new Set(),sizes={},ids=[];
 for(const face of geometry.faces){
  const vertices=face?.vertices;
  if(!Array.isArray(vertices)||vertices.length<3||vertices.length>512||
     new Set(vertices).size!==vertices.length||
     vertices.some(v=>!Number.isInteger(v)||v<0||v>=geometry.vertices.length))
   return {valid:false,reason:'Invalid shared face topology'};
  sizes[vertices.length]=(sizes[vertices.length]||0)+1;
  ids.push([typeof face.face_id,String(face.face_id)]);
  for(let i=0;i<vertices.length;i++){
   const a=vertices[i],b=vertices[(i+1)%vertices.length];
   edges.add(a<b?`${a}:${b}`:`${b}:${a}`);
  }
 }
 return {valid:true,profile:geometry.profile,vertices:geometry.vertices.length,
  faces:geometry.faces.length,edges:edges.size,face_sizes:sizes,
  vertex_coordinates:geometry.vertices.map(v=>[...v]),
  face_topology:geometry.faces.map(f=>[f.face_id,[...f.vertices]]),
  face_ids:ids.sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b)))};
}

export function assess(before,after){
 const same=before?.valid===true&&after?.valid===true&&JSON.stringify(before)===JSON.stringify(after);
 return {case:'renderer_geometry_preserved',status:same?'PASS':'FAIL',observed:{before,after},
  ...(same?{}:{reason:'Shared renderer geometry changed or is invalid. CAD control work must preserve the baseline artifact geometry; a Navigator glyph is a separate object.'})};
}
