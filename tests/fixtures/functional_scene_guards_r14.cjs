/* Exercise actual application effect guards independently of render stubs. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('src/lion_studio/web/app.js','utf8');
const start=source.indexOf('const pinnedFunctionalView='),end=source.indexOf('function initProject(',start);
assert(start>0&&end>start);const save=source.match(/^async function saveProject\(reason\).*$/m)?.[0];assert(save);
const snapshot={project_id:'functional:snapshot',metadata:{functional_space:{readonly_snapshot:true,snapshot_id:'snapshot:1'}},artifacts:[{id:'canonical:source',revision:4,name:'Broker',position:[0,0,0],size:1,metadata:{}}]};
const original=structuredClone(snapshot),state={project:structuredClone(snapshot),saved:structuredClone(snapshot),busy:false,undo:[],redo:[],dirty:false};let effects=0;
const ctx=vm.createContext({state,structuredClone,console,copy:structuredClone,artifact:id=>state.project.artifacts.find(a=>a.id===id),navigationContext:()=>false,toast(){},localEvent(){},render(){},api:()=>{effects++;throw Error('Unexpected write');}});
vm.runInContext(source.slice(start,end)+'\n'+save,ctx);
assert.throws(()=>vm.runInContext("mutate('rewrite',()=>{state.project.artifacts[0].name='CHANGED';})",ctx),/przypięta migawka/);
assert.equal(state.undo.length,0);assert.deepEqual(state.project,original);
assert.throws(()=>vm.runInContext("editArtifact('canonical:source','semantic',a=>{a.name='CHANGED';})",ctx),/przypięta migawka/);
vm.runInContext("editArtifact('canonical:source','geometry',a=>{a.position=[2,3,4];},false)",ctx);
assert.deepEqual(Array.from(state.project.artifacts[0].position),[2,3,4]);assert.equal(state.project.artifacts[0].revision,4);assert.equal(state.dirty,false);assert.deepEqual(snapshot,original);
(async()=>{await assert.rejects(vm.runInContext('saveProject()',ctx),/Migawka pozostaje niezmienna/);assert.equal(effects,0);state.project.metadata={};vm.runInContext("editArtifact('canonical:source','normal edit',a=>{a.name='New responsibility';})",ctx);assert.equal(state.project.artifacts[0].revision,5);assert(state.dirty);console.log(JSON.stringify({status:'PASS',qualification:'APPLICATION_GUARD_FUNCTIONS_WITH_RENDER_STUBS',checks:['pinned_semantic_mutation_blocks_before_undo_or_state_change','pinned_geometry_changes_only_local_view_without_revision_or_dirty','pinned_save_cannot_invoke_backend','ordinary_project_semantic_edit_retains_revision_and_dirty_behaviour']}));})().catch(error=>{console.error(error);process.exitCode=1;});
