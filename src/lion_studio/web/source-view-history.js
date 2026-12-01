/* Reversible source exploration; editable catalog drafts remain separate. */
export class SourceViewHistory {
  constructor(){this.stack=[];this.cache=new Map();}
  key(project){
    const meta=project?.metadata||{},source=meta.source_model||{},space=meta.functional_space||meta.operational_spaces||{},self=meta.self_model||{};
    // Subject identity is stable across file edits. A cached *view* also needs
    // its pinned content/context; otherwise reanalysis can resurrect old bytes.
    const pins={catalog:meta.catalog_view?.catalog_id||null,generation:meta.live_generation??null,source:source.sha256?{root:source.source_root,path:source.path,sha256:source.sha256,symbol:source.symbol}:null,
      space:space.snapshot_id||space.snapshot_digest?space:null,
      snapshot:meta.snapshot_id||meta.snapshot_digest||meta.operational_snapshot||null,
      context:meta.context_digest||self.context_digest||null,
      projection:meta.projection_digest||self.projection_digest||null};
    const canonical=value=>Array.isArray(value)?value.map(canonical):value&&typeof value==='object'?
      Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
    const prefix=`${project?.project_id||''}@${meta.catalog_view?.revision??''}`;
    return Object.values(pins).some(Boolean)?prefix+'|'+JSON.stringify(canonical(pins)):prefix;
  }
  enter(snapshot,targetProject){
    const target=this.key(targetProject);
    this.stack.push({snapshot:structuredClone(snapshot),target});
    const cached=this.cache.get(target);
    return cached?structuredClone(cached):null;
  }
  canReturnFrom(project){return Boolean(project && this.stack.length && this.stack.at(-1).target===this.key(project));}
  back(snapshot){
    if(!this.canReturnFrom(snapshot.project))return null;
    this.cache.set(this.key(snapshot.project),structuredClone(snapshot));
    return this.stack.pop().snapshot;
  }
  get depth(){return this.stack.length;}
  get hasDirty(){return this.stack.some(frame=>frame.snapshot.dirty)||[...this.cache.values()].some(snapshot=>snapshot.dirty);}
  hasDirtyOutside(project){const current=this.key(project);return this.stack.some(frame=>frame.snapshot.dirty)||[...this.cache].some(([key,snapshot])=>key!==current&&snapshot.dirty);}
}
