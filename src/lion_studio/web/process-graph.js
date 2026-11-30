/* Exact artifact identity; coordinates belong only to this read-only lens. */
const copy=value=>structuredClone(value);
const endpoint=value=>typeof value==='string'?value:value?.artifact_id||value?.id;
export function graphFromSubject(subject){
  if(subject?.status!=='READY'||!subject.artifact?.id||!subject.ref?.id)return {nodes:[],edges:[],primaryId:null};
  const artifact=subject.artifact,nodes=[{id:artifact.id,label:artifact.name||artifact.id,kind:'ARTIFACT',primary:true,
    artifactKind:artifact.kind,artifact:copy(artifact),revision:artifact.revision,
    description:artifact.description||'Przedmiot wskazany przez operatora.',position:[0,4,0],
    data:{artifact:copy(artifact),ref:copy(subject.ref),selection_digest:subject.selection_digest,origin:subject.origin,qualification:subject.qualification}}],seen=new Set([artifact.id]),aliases=new Map([[subject.ref.id,artifact.id],[subject.identity_ref,artifact.id],[artifact.id,artifact.id]].filter(([key])=>typeof key==='string'&&key));
  for(const item of subject.dependencies||[]){const dependency=item?.artifact||item;if(!dependency?.id||seen.has(dependency.id))continue;
    seen.add(dependency.id);if(item.id)aliases.set(item.id,dependency.id);if(item.ref?.id)aliases.set(item.ref.id,dependency.id);const index=nodes.length-1,materialized=Boolean(item.artifact||dependency.payload||dependency.metadata||dependency.axes||dependency.position);
    nodes.push({id:dependency.id,label:dependency.name||dependency.id,kind:'ARTIFACT',related:true,artifactKind:dependency.kind,
      artifact:copy(dependency),revision:dependency.revision,dependencyMaterialized:materialized,description:materialized?'Zależność przedmiotu; odrębna tożsamość i wersja.':'Przypięty indeks zależności; pełny obiekt nie jest zmaterializowany.',
      position:[(index%2?1:-1)*(8+Math.floor(index/2)*8),4,0],data:copy(dependency)});
  }
  const edges=[];
  for(const relation of subject.relations||[]){const from=aliases.get(endpoint(relation.source)||relation.source_id)||endpoint(relation.source)||relation.source_id,
      to=aliases.get(endpoint(relation.target)||relation.target_id)||endpoint(relation.target)||relation.target_id;
    if(!seen.has(from)||!seen.has(to))continue;
    edges.push({id:relation.id,from,to,kind:relation.kind||'RELATION',label:relation.name||relation.kind||'relacja',data:copy(relation),subjectRelation:true,active:false});
  }
  return {nodes,edges,primaryId:artifact.id,subject:copy(subject),qualification:'EXACT_BOUND_SUBJECT;DISPLAY_LAYOUT_ONLY;NO_RUNTIME_OR_GOAL_PROOF'};
}
export function bindSubjectGraph(graph={nodes:[],edges:[]},subject){
  const bound=graphFromSubject(subject),nodes=[...bound.nodes],seen=new Set(nodes.map(node=>node.id));
  for(const node of graph.nodes||[]){
    // A technical selection descriptor is not the object to which it points.
    if(node.primary||node.related||node.data?.kind==='SELECTION'||seen.has(node.id))continue;nodes.push(copy(node));seen.add(node.id);
  }
  const edges=[...bound.edges,...(graph.edges||[]).filter(edge=>seen.has(edge.from)&&seen.has(edge.to)).map(copy)],edgeIds=new Set();
  return {...graph,nodes,edges:edges.filter(edge=>{const key=edge.id||JSON.stringify([edge.from,edge.to,edge.kind]);if(edgeIds.has(key))return false;edgeIds.add(key);return true;}),primaryId:bound.primaryId,subject:bound.subject||null};
}
