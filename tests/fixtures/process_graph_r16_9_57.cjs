/* Production graph layout, exact geometry and interactions with a DOM double.
 * Actual Electron input/paint is qualified separately, not claimed by this test. */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),web=path.join(root,'src/lion_studio/web');
const url=text=>'data:text/javascript;base64,'+Buffer.from(text).toString('base64');
class Element{
 constructor(tag,document){this.tagName=tag;this.ownerDocument=document;this.children=[];this.attrs={};this.style={};this.dataset={};this.listeners={};this.parentElement=null;this._text='';this.scrollLeft=0;this.scrollTop=0;this.clientWidth=960;this.clientHeight=520;this.classList={add:(...names)=>{this.attrs.class=[...new Set((this.attrs.class||'').split(' ').filter(Boolean).concat(names))].join(' ');},remove:name=>{this.attrs.class=(this.attrs.class||'').split(' ').filter(x=>x!==name).join(' ');}};}
 set textContent(text){this._text=String(text);this.children=[];}get textContent(){return this._text+this.children.map(x=>x.textContent).join('');}
 setAttribute(name,value){this.attrs[name]=String(value);if(name.startsWith('data-'))this.dataset[name.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]=String(value);}
 removeAttribute(name){delete this.attrs[name];}
 append(...nodes){for(const node of nodes){node.parentElement=this;this.children.push(node);}}
 replaceChildren(...nodes){for(const old of this.children)old.parentElement=null;this.children=[];this._text='';this.append(...nodes);}
 remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(node=>node!==this);this.parentElement=null;}
 addEventListener(name,fn){(this.listeners[name]||=[]).push(fn);}
 dispatch(name,values={}){const event={type:name,target:this,button:0,pointerId:1,preventDefault(){this.prevented=true;},stopPropagation(){this.stopped=true;},...values};for(const fn of this.listeners[name]||[])fn(event);return event;}
 focus(){this.ownerDocument.activeElement=this;}
 closest(selector){if(selector.split(',').some(part=>part==='[data-node-id]'&&this.attrs['data-node-id']!==undefined||part==='[data-relation-id]'&&this.attrs['data-relation-id']!==undefined))return this;return this.parentElement?.closest(selector)||null;}
 setPointerCapture(id){this.capture=id;}hasPointerCapture(id){return this.capture===id;}releasePointerCapture(){this.capture=null;}
 all(){return [this,...this.children.flatMap(node=>node.all())];}
}
const document={activeElement:null,createElement(tag){return new Element(tag,this);},createElementNS(ns,tag){const node=new Element(tag,this);node.namespaceURI=ns;return node;}};
(async()=>{
 const graphModule=await import(url(fs.readFileSync(path.join(web,'process-graph-view.js'),'utf8'))),renderer=await import(url(fs.readFileSync(path.join(web,'renderer.js'),'utf8')));
 const waiting={id:'drone:SAAS:review',kind:'DRONE',label:'Recenzent planu · SAAS',description:'Ocena związana z dokładnym wywołaniem.',state:'IN_PROGRESS',active:true,waiting:true,data:{id:'call-A',status:'IN_PROGRESS',provider:'SAAS'}};
 assert.equal(graphModule.graphNodePresentation(waiting).waiting,true);
 assert.equal(graphModule.graphNodePresentation({...waiting,active:false}).waiting,false);
 assert.equal(graphModule.graphNodePresentation({...waiting,state:'COMPLETED'}).waiting,false);
 assert.equal(graphModule.graphNodePresentation({...waiting,waiting:false}).waiting,false);
 const historical=graphModule.graphNodePresentation(waiting,{historical:true});assert.equal(historical.waiting,false);assert.equal(historical.active,false);assert.equal(historical.status,'Wtedy: czekano na odpowiedź');
 assert(graphModule.graphNodePresentation({...waiting,active:false}).status.includes('brak aktywnego wywołania'));
 const graph={primaryId:'A',nodes:[{id:'A',kind:'ARTIFACT',primary:true,label:'Artefakt główny A',revision:7,artifactKind:'component',data:{ref:{id:'ref:A'},selection_digest:'exact:A:7'}},
   {id:'dependency:B',kind:'ARTIFACT',related:true,label:'Zależność B',revision:3},
   {id:'source:a.py',kind:'ARTIFACT',label:'src/application/a_source_with_a_long_but_fully_preserved_identity.py',description:'Przypięty kod źródłowy.'},
   waiting,{id:'worker:operation-A',kind:'WORKER',label:'source.check',state:'OPERATING',active:true},
   {id:'artifact:implementation',kind:'ARTIFACT',label:'implementation',state:'PROPOSED'}],
   edges:[{id:'edge:A:review',from:'A',to:waiting.id,label:'Wejście recenzenta',active:true}]};
 const homogeneous=graphModule.layoutProcessGraph({nodes:[{id:'only-a',kind:'ARTIFACT',label:'A'},{id:'only-b',kind:'ARTIFACT',label:'B'},{id:'only-c',kind:'ARTIFACT',label:'C'}],edges:[]},1000);
 assert(homogeneous.positions.get('only-a').x!==homogeneous.positions.get('only-b').x,'one semantic lane must use a grid rather than reserve empty role columns');
 assert.equal(homogeneous.positions.size,3);assert.equal(homogeneous.headings.length,1);
 const before=JSON.stringify(graph),wide=graphModule.layoutProcessGraph(graph,1280),narrow=graphModule.layoutProcessGraph(graph,480);
 assert.equal(wide.positions.size,graph.nodes.length);assert.equal(narrow.positions.size,graph.nodes.length);
 assert.equal(wide.headings.length,3);assert.equal(narrow.headings.length,3);
 assert(wide.positions.get('A').x<wide.positions.get(waiting.id).x);assert(wide.positions.get(waiting.id).x<wide.positions.get('artifact:implementation').x);
 assert(narrow.positions.get(waiting.id).y>narrow.positions.get('source:a.py').y);
 for(const layout of [wide,narrow]){const positions=[...layout.positions.values()];for(let a=0;a<positions.length;a++)for(let b=a+1;b<positions.length;b++){const p=positions[a],q=positions[b];assert(p.x+p.width<=q.x||q.x+q.width<=p.x||p.y+p.height<=q.y||q.y+q.height<=p.y,'node cards overlap');}}
 const crowded={nodes:[...Array.from({length:12},(_,i)=>({id:'source:'+i,kind:'ARTIFACT',label:'Source '+i})),waiting,{id:'artifact:result',kind:'ARTIFACT',label:'Result'}]};
 for(const width of [640,805,1040]){const view=graphModule.layoutProcessGraph(crowded,width);assert(view.positions.get('source:0').x!==view.positions.get('source:1').x,'crowded source lane must wrap before scrolling');assert(view.height<900);}
 const stable=graphModule.layoutProcessGraph({...crowded,nodes:crowded.nodes.map(n=>n.id===waiting.id?{...n,label:'Very long transient role name '.repeat(5)}:n)},805);
 assert.equal(stable.positions.get(waiting.id).height,graphModule.layoutProcessGraph(crowded,805).positions.get(waiting.id).height);
 const faces=graphModule.projectedSchematic(renderer.GEOMETRY,[34,64],10);assert(faces.length>3);assert(faces.length<renderer.GEOMETRY.faces.length);
 assert(faces.every(face=>renderer.GEOMETRY.faces.some(source=>source.face_id===face.id)&&face.points.every(point=>point.every(Number.isFinite))));
 let resizeNotify=null,resizeDisconnected=false,frameId=0;const frames=new Map();
 global.ResizeObserver=class{constructor(callback){resizeNotify=callback;}observe(){}disconnect(){resizeDisconnected=true;}};
 global.requestAnimationFrame=callback=>{frames.set(++frameId,callback);return frameId;};global.cancelAnimationFrame=id=>frames.delete(id);
 const flushFrames=()=>{for(const[id,callback]of [...frames]){frames.delete(id);callback();}};
 const host=document.createElement('div'),chosen=[],view={};global.document=document;
 const mounted=graphModule.mountProcessGraph({host,geometry:renderer.GEOMETRY,onSelect:selection=>chosen.push(selection),viewState:view});mounted.setData(graph,{}, {type:'artifact',id:'A'});
 const all=()=>host.all(),byID=id=>all().find(node=>node.attrs['data-node-id']===id),byClass=cls=>all().filter(node=>(node.attrs.class||'').split(' ').includes(cls));
 const primary=byID('A');assert.equal(primary.attrs['aria-pressed'],'true');assert.equal(primary.attrs['data-artifact-id'],'A');assert(byClass('pg-solid').every(solid=>solid.children.length===faces.length));
 assert.equal(byID(waiting.id).attrs['data-waiting'],'true');assert.equal(byClass('pg-waiting').length,1);
 primary.focus();mounted.setData(graph,{}, {type:'artifact',id:'A'});assert.equal(byID('A'),primary);assert.equal(document.activeElement,primary,'polling must preserve focused SVG node');
 const key=byID(waiting.id).dispatch('keydown',{key:'Enter'});assert.equal(key.prevented,true);assert.equal(chosen.at(-1).id,waiting.id);assert.equal(byID(waiting.id).attrs['aria-pressed'],'true');
 const relation=all().find(node=>node.attrs['data-relation-id']==='edge:A:review');relation.dispatch('keydown',{key:' '});assert.deepEqual(chosen.at(-1),{type:'relation',id:'edge:A:review'});
 const zoomButton=all().find(node=>node.attrs['aria-label']==='Przybliż graf 2D'),surface=byClass('pg-surface')[0],svg=byClass('pg-svg')[0],originalWidth=Number(svg.attrs.width);
 zoomButton.dispatch('click');assert.equal(mounted.getView().zoom,1.2);assert(Number(svg.attrs.width)>originalWidth);
 const zoomReset=all().find(node=>node.attrs['aria-label']==='Przywróć skalę grafu 2D do 100%');
 assert(zoomReset);assert.equal(zoomReset.tagName,'button');assert(zoomReset.textContent.includes('120%'));
 assert(zoomReset.children.some(node=>node.attrs.class==='pg-zoom-value'),'scale must belong to its own reset control');
 zoomReset.dispatch('click');assert.equal(mounted.getView().zoom,1);assert(zoomReset.textContent.includes('100%'));
 zoomButton.dispatch('click');assert.equal(mounted.getView().zoom,1.2);
 surface.dispatch('keydown',{key:'Home'});assert.equal(mounted.getView().zoom,1);assert.equal(surface.scrollLeft,0);
 surface.dispatch('pointerdown',{clientX:120,clientY:100});surface.dispatch('pointermove',{clientX:80,clientY:75});surface.dispatch('pointerup');assert.equal(surface.scrollLeft,40);assert.equal(surface.scrollTop,25);
 const search=all().find(node=>node.attrs.type==='search');search.value='a_source_with_a_long';search.dispatch('keydown',{key:'Enter'});assert.equal(chosen.at(-1).id,'source:a.py');assert.equal(byID('source:a.py').attrs['aria-pressed'],'true');assert.equal(document.activeElement,byID('source:a.py'));
 mounted.setData(graph,{historical:true},{type:'artifact',id:waiting.id});assert.equal(byClass('pg-waiting').length,0);assert.equal(byClass('pg-edge-active').length,0);assert(byID(waiting.id).textContent.includes('Wtedy: czekano na odpowiedź'));
 mounted.setData({...graph,nodes:graph.nodes.filter(node=>node.id!==waiting.id),edges:[]});assert.equal(byID(waiting.id),undefined);assert.equal(all().some(node=>node.attrs['data-relation-id']),false);
 assert.equal(JSON.stringify(graph),before,'display must not mutate canonical graph/identity');
 const oldWidth=svg.attrs.width;resizeNotify();assert.equal(frames.size,0,'height-only / identical-width delivery must not mutate layout');
 surface.clientWidth+=80;resizeNotify();resizeNotify();assert.equal(frames.size,1,'resize writes must coalesce outside observer delivery');assert.equal(svg.attrs.width,oldWidth,'observer callback must not write SVG layout synchronously');
 flushFrames();assert.notEqual(svg.attrs.width,oldWidth);resizeNotify();assert.equal(frames.size,0,'settled geometry must not reschedule itself');
 surface.clientWidth+=20;resizeNotify();assert.equal(frames.size,1);mounted.destroy();assert.equal(frames.size,0);assert.equal(resizeDisconnected,true);resizeNotify();assert.equal(frames.size,0);assert.equal(host.children.length,0);
 console.log(JSON.stringify({status:'PASS',checks_count:13,qualification:'PRODUCTION_GRAPH_AND_GEOMETRY_WITH_DOM_DOUBLE;NATIVE_TRUSTED_INPUT_SEPARATE;NO_MODEL_OR_MISSION_REPLAY'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
