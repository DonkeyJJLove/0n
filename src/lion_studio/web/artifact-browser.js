/* One configurable artifact browser for current and exact historical states. */
const el=(tag,text='',attrs={})=>{const node=document.createElement(tag);node.textContent=text;for(const[k,v]of Object.entries(attrs))node.setAttribute(k,v);return node;};
// Lazy branches keep the full JSON available without filling the resource
// panel with every nested record. Paths belong to this displayed snapshot.
export function artifactJsonTree(value,{expanded=new Set(),label='Dane JSON',path=''}={}){
  if(value===null||typeof value!=='object')return el('pre',JSON.stringify(value,null,2),{class:'ui-json-value'});
  const entries=Object.entries(value),box=el('details','',{class:'ui-json-branch','data-json-path':path}),
    summary=el('summary',label+' · '+(Array.isArray(value)?'['+entries.length+']':'{'+entries.length+'}'));
  box.append(summary);let loaded=false;
  const populate=()=>{if(loaded)return;loaded=true;for(const[key,item]of entries){
    const childPath=path+'/'+key.replace(/~/g,'~0').replace(/\//g,'~1');
    if(item!==null&&typeof item==='object')box.append(artifactJsonTree(item,{expanded,label:key,path:childPath}));
    else{const row=el('div','',{class:'ui-json-leaf'});row.append(el('span',key),el('pre',JSON.stringify(item,null,2),{class:'ui-json-value'}));box.append(row);}
  }};
  box.open=expanded.has(path);if(box.open)populate();
  box.addEventListener('toggle',()=>{if(box.open){expanded.add(path);populate();}else expanded.delete(path);});
  return box;
}
export function artifactItems(run={}){
  const subject=run.bound_subject,artifact=subject?.status==='READY'?subject.artifact:null,rows=[];
  if(artifact?.id)rows.push({id:artifact.id,name:artifact.name||artifact.id,kind:artifact.kind||'ARTIFACT',primary:true,
    value:{artifact,ref:subject.ref,origin:subject.origin,selection_digest:subject.selection_digest,context_digest:subject.context_digest,source_pins:subject.source_pins,coverage:subject.coverage},
    qualification:'EXACT_BOUND_SUBJECT_SNAPSHOT;NOT_RUNTIME_OR_GOAL_PROOF'});
  for(const item of subject?.dependencies||[]){const dependency=item?.artifact||item,materialized=Boolean(item?.artifact||dependency?.payload||dependency?.metadata||dependency?.axes||dependency?.position);
    if(dependency?.id&&dependency.id!==artifact?.id)rows.push({id:dependency.id,name:dependency.name||dependency.id,
      kind:materialized?(dependency.kind||'DEPENDENCY'):'DEPENDENCY_INDEX',value:{...dependency,basis:item.basis},qualification:materialized?'BOUND_SUBJECT_DEPENDENCY;SEPARATE_IDENTITY_AND_VERSION':'BOUND_DEPENDENCY_PIN;FULL_ARTIFACT_NOT_MATERIALIZED'});
  }
  for(const relation of subject?.relations||[])if(relation?.id)rows.push({id:relation.id,name:relation.name||relation.id,kind:'RELATION',value:relation,qualification:'BOUND_SUBJECT_RELATION_SNAPSHOT'});
  rows.push(...Object.entries(run.source_pins||{}).map(([path,sha256])=>({id:'source:'+path,name:path,kind:'SOURCE',value:{path,sha256,
    captured_ranges:(run.observations||[]).filter(o=>o.operation?.capability==='source.read'&&o.result?.path===path&&o.result?.sha256===sha256).map(o=>o.result)},qualification:'PINNED_SOURCE;ONLY_CAPTURED_RANGES_ARE_AVAILABLE'})),
    ...Object.entries(run.artifacts||{}).filter(([,value])=>value.kind!=='SELECTION').map(([id,value])=>({id:'artifact:'+id,name:id,kind:value.kind,value,qualification:'RETAINED_CANDIDATE;NOT_GOAL_PROOF'})));
  const seen=new Set();return rows.filter(row=>{if(seen.has(row.id))return false;seen.add(row.id);return true;});
}
export function mountArtifactBrowser({host,onSelect}={}){
  let rows=[],basis={},selected=null,subjectDigest=null,detailLiteral=null;const expandedById=new Map();
  const search=el('input','',{type:'search',placeholder:'Szukaj artefaktu lub ścieżki…','aria-label':'Szukaj artefaktów'}),
    kind=el('select','',{'aria-label':'Rodzaj artefaktu'}),list=el('div','',{class:'ui-artifact-list'}),detail=el('section','',{class:'ui-artifact-detail','aria-label':'Zwijane dane wybranego artefaktu'}),status=el('small');
  const toolbar=el('div','',{class:'ui-compact-toolbar'});toolbar.append(search,kind);host.classList.add('ui-artifact-browser');host.replaceChildren(toolbar,status,list,detail);
  function select(id,notify=true){const item=rows.find(row=>row.id===id);if(!item)return;selected=id;
    const value={basis,...item},literal=JSON.stringify(value);if(literal!==detailLiteral){
      detailLiteral=literal;if(!expandedById.has(id))expandedById.set(id,new Set());
      detail.replaceChildren(artifactJsonTree(value,{expanded:expandedById.get(id),label:'JSON · '+item.name}));
    }for(const child of list.children)child.setAttribute('aria-pressed',String(child.dataset.artifactId===id));if(notify)onSelect?.(item);}
  function render(){const query=search.value.trim().toLocaleLowerCase(),filtered=rows.filter(item=>(!kind.value||item.kind===kind.value)&&(!query||(item.name+' '+item.kind).toLocaleLowerCase().includes(query)));
    const scroll=list.scrollTop;list.replaceChildren();for(const item of filtered){const node=el('button',(item.primary?'Przedmiot · ':'')+item.name,{type:'button','aria-pressed':String(item.id===selected)});node.dataset.artifactId=item.id;node.append(el('small',item.kind));node.addEventListener('click',()=>select(item.id));list.append(node);}
    list.scrollTop=scroll;status.textContent=filtered.length+' / '+rows.length+' · '+(basis.historical?(basis.revision==null?'wybierz misję i etap historii':'wersja historyczna '+basis.revision):'bieżący zapis');}
  search.addEventListener('input',render);kind.addEventListener('change',render);
  return Object.freeze({setData(run,context={}){rows=artifactItems(run);basis=context;const changed=(run.bound_subject?.selection_digest||null)!==subjectDigest;subjectDigest=run.bound_subject?.selection_digest||null;if(changed||!selected)selected=rows.find(row=>row.primary)?.id||null;const value=kind.value;kind.replaceChildren(el('option','Wszystkie rodzaje',{value:''}),...[...new Set(rows.map(item=>item.kind))].map(name=>el('option',name,{value:name})));kind.value=value;if(selected&&!rows.some(row=>row.id===selected)){selected=null;detail.textContent='';detailLiteral=null;}render();if(selected)select(selected,false);},select(id){select(id,false);},destroy(){host.replaceChildren();}});
}
