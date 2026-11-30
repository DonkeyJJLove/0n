/* Production projection and CanvasScene viewport methods; no live-model claim. */
const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const root=path.resolve(__dirname,'../..'),web=path.join(root,'src/lion_studio/web');
const url=text=>'data:text/javascript;base64,'+Buffer.from(text).toString('base64');
(async()=>{
 const graphURL=url(fs.readFileSync(path.join(web,'process-graph.js'),'utf8')),
   graph=await import(graphURL),browser=await import(url(fs.readFileSync(path.join(web,'artifact-browser.js'),'utf8'))),
   scene=await import(url(fs.readFileSync(path.join(web,'process-scene.js'),'utf8').replaceAll("'./process-graph.js'",JSON.stringify(graphURL)))),
   renderer=await import(url(fs.readFileSync(path.join(web,'renderer.js'),'utf8')));
 const packet=(id,revision=1)=>({status:'READY',ref:{kind:'ARTIFACT',id:'reference:'+id,revision},identity_ref:'reference:'+id,origin:'SCENE',
   artifact:{id,name:'Artefakt '+id,kind:'component',revision,digest:'digest:'+id+':'+revision,metadata:{owner:'real-source'},axes:{evidence:'OBSERVED'}},
   dependencies:[{id:'dependency:'+id,name:'Dependency '+id,kind:'repository',revision:4}],
   relations:[{id:'relation:'+id,kind:'depends_on',source:{artifact_id:'reference:'+id,face_id:'output'},target:{artifact_id:'dependency:'+id,face_id:'input'}}],
   selection_digest:'selection:'+id+':'+revision,context_digest:'context:'+id+':'+revision});
 const a=packet('A',3),before=JSON.stringify(a),legacy={nodes:[{id:'artifact:selection',label:'selection',kind:'ARTIFACT',data:{kind:'SELECTION'}}],edges:[]};
 const ga=graph.bindSubjectGraph(legacy,a);assert.equal(ga.primaryId,'A');assert.equal(ga.nodes[0].id,'A');assert.equal(ga.nodes[0].label,'Artefakt A');
 assert.equal(ga.nodes.some(node=>node.id==='artifact:selection'),false);assert.equal(ga.edges[0].from,'A');assert.equal(ga.edges[0].to,'dependency:A');
 const incomplete=structuredClone(a);delete incomplete.identity_ref;incomplete.relations.push({id:'missing-source',target:{artifact_id:'dependency:A'}});assert.equal(graph.graphFromSubject(incomplete).edges.length,1);
 const projection=scene.projectFromGraph(ga,'mission-A'),primary=projection.artifacts.find(node=>node.id==='A');
 assert.equal(primary.kind,'component');assert.equal(primary.revision,3);assert.equal(primary.digest,'digest:A:3');assert.equal(primary.metadata.owner,'real-source');
 assert.equal(primary.metadata.process_view.primary,true);assert.equal(primary.axes.evidence,'DECLARED');assert.equal(JSON.stringify(a),before);
 assert.equal(projection.relations[0].id,'relation:A');assert.equal(projection.relations[0].source.artifact_id,'A');
 const b=packet('B',7),gb=graph.bindSubjectGraph(ga,b);assert.equal(gb.primaryId,'B');assert.equal(gb.nodes.some(node=>node.id==='A'||node.id==='dependency:A'),false);
 assert.equal(gb.nodes.find(node=>node.id==='B').revision,7);
 const absent=graph.bindSubjectGraph(ga,null);assert.equal(absent.primaryId,null);assert.equal(absent.nodes.length,0);
 assert.equal(graph.graphFromSubject({status:'STALE',artifact:{id:'fake'}}).nodes.length,0);
 const ui=packet('ui-definition:actual',9);ui.ref={kind:'UI_COMPONENT',id:'ui:backend'};ui.origin='CONFIGURATION';
 assert.equal(graph.graphFromSubject(ui).primaryId,'ui-definition:actual');assert.equal(graph.graphFromSubject(ui).nodes[0].data.ref.id,'ui:backend');
 const rows=browser.artifactItems({bound_subject:a,artifacts:{selection:{kind:'SELECTION'},candidate:{kind:'SOURCE_CHANGES',value:{changes:[]}}},source_pins:{'a.py':'a'.repeat(64)}});
 assert.equal(rows[0].id,'A');assert.equal(rows[0].value.ref.id,'reference:A');assert.equal(rows[0].primary,true);assert.equal(rows.some(row=>row.id==='artifact:selection'),false);
 assert(rows.some(row=>row.id==='relation:A'));assert(rows.some(row=>row.id==='source:a.py'));assert(rows.some(row=>row.id==='artifact:candidate'));
 const vp={callbacks:{viewportProfile:'process'},width:1200,height:700};renderer.CanvasScene.prototype.updateViewport.call(vp);
 assert(vp.viewport.width/vp.width>.95);assert(vp.viewport.height/vp.height>.9);assert.equal(vp.viewport.cx,600);
 const legacyVP={callbacks:{},width:1200,height:700,canvas:{getBoundingClientRect:()=>({top:0,left:0}),parentElement:{querySelector:()=>null}}};
 renderer.CanvasScene.prototype.updateViewport.call(legacyVP);assert(legacyVP.viewport.top>vp.viewport.top);assert(legacyVP.viewport.width<vp.viewport.width);
 console.log(JSON.stringify({status:'PASS',checks_count:12,qualification:'PRODUCTION_PURE_IDENTITY_PROJECTIONS_AND_VIEWPORT;NO_NATIVE_OR_LIVE_MODEL_CLAIM'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
