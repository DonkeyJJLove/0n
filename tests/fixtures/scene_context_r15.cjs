/* Exercise the real app selection functions, with only rendering stubbed. */
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('src/lion_studio/web/app.js','utf8');
const start=source.indexOf('function selectSceneRelation('),end=source.indexOf('// Public, validated workbench controls;',start);
assert(start>0&&end>start);
const state={project:{project_id:'operator',artifacts:[{id:'operator:a'}],relations:[{id:'operator:r'}]},selection:null,dirty:true};
const original=JSON.stringify(state.project);let focus=0,normal=0,perspective=0;
const context=vm.createContext({state,selfProjection:null,scene:{focusSelection(){focus++;}},
  selectItem(selection){normal++;state.selection=selection;},
  selectSelfProjection(selection){perspective++;context.selfProjection.selection=selection;}});
vm.runInContext(source.slice(start,end),context);
assert.equal(vm.runInContext("selectSceneRelation('operator:r',{focus:false})",context),true);
assert.equal(normal,1);assert.equal(focus,0);assert.equal(state.selection.id,'operator:r');
assert.equal(vm.runInContext("selectSceneRelation('missing')",context),false);
assert.equal(state.selection.id,'operator:r');
context.selfProjection={project:{project_id:'help',artifacts:[{id:'help:a'}],relations:[{id:'help:r'}]},selection:null};
assert.equal(vm.runInContext("selectSceneRelation('help:r')",context),true);
assert.equal(context.selfProjection.selection.id,'help:r');assert.equal(perspective,1);assert.equal(focus,1);
assert.equal(vm.runInContext("focusSceneArtifact('help:a',{focus:false})",context),true);
assert.equal(context.selfProjection.selection.id,'help:a');assert.equal(focus,1);
assert.equal(vm.runInContext("focusSceneArtifact('operator:a')",context),false);
assert.equal(state.selection.id,'operator:r');assert.equal(state.dirty,true);assert.equal(JSON.stringify(state.project),original);
assert(source.includes('scope:selfProjection.scope??null,transient:true'));
assert(source.includes("renderInspector();window.dispatchEvent(new CustomEvent('lion:statechange'))"));
console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_SELECTION_FUNCTIONS_WITH_RENDER_STUBS',checks:[
  'navigator_selects_relation_without_moving_camera','unknown_relation_preserves_selection',
  'self_projection_selection_uses_visible_graph','artifact_focus_stays_in_visible_projection',
  'projection_selection_preserves_operator_project_and_dirty','scene_scope_and_face_change_are_observable']}));
