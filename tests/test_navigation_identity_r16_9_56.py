"""Delayed real app.js producers must not replace a newer scene selection."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest


class NavigationIdentityTests(unittest.TestCase):
    def test_delayed_boot_and_navigation_responses_cannot_retarget_explicit_project_or_projection(self):
        source=(Path(__file__).resolve().parents[1]/'src/lion_studio/web/app.js').read_text('utf-8')
        def line(prefix):
            return next(row for row in source.splitlines() if row.startswith(prefix))
        def block(start,end):
            return source[source.index(start):source.index(end,source.index(start))]
        # These are the production consumers, not a second implementation of
        # their epoch guard. Only HTTP delivery, rendering and DOM are controlled.
        functions='\n'.join([line('let navigationEpoch='),line('const invalidateNavigation='),
            line('const artifact='),line('const architectureView='),line('const navigation='),
            line('function initProject('),line('function selectItem('),line('async function hydrateNavigation('),
            block('async function navigateArchitecture(', '\nasync function enter('),
            line('async function loadProject('),line('async function boot('),
            block('function applyRuntimeProjection(', '\n// A self-model projection'),
            block('function showSelfProjection(', '\n// Normal model commands'),
            block('function focusSceneArtifact(', '\nwindow.LionStudio=')])
        preamble=r"""
const assert=require('assert/strict'),copy=structuredClone;
let selfProjection=null,api;
const state={project:null,selection:null,scope:null,dirty:false,imported:false,tab:'object',busy:false};
const elements=new Map();
function node(){return {childNodes:[],textContent:'',hidden:false,classList:{add(){},remove(){}},
  replaceChildren(...values){this.childNodes=values;},append(...values){this.childNodes.push(...values);},
  insertBefore(){},setAttribute(){},addEventListener(){},remove(){}};}
const $=id=>{if(!elements.has(id))elements.set(id,node());return elements.get(id);};
const document={createElement:node},window={innerWidth:1200,dispatchEvent(){}};
class CustomEvent{constructor(name,options){this.type=name;this.detail=options?.detail;}}
const scene={yaw:0,pitch:0,scale:1,target:[0,0,0],viewMode:'model',isolatedRelationId:null,
  fit(){},setData(project){this.project=project;},focusSelection(){},requestDraw(){}};
const render=()=>{},renderHeader=()=>{},resetAnalyses=()=>{},clearObjectFilters=()=>{},toast=()=>{},
  discardAllowed=()=>true,pinnedFunctionalView=()=>false,enterLocal=()=>true;
async function busy(fn){state.busy=true;try{return await fn();}finally{state.busy=false;}}
const project=(id,architecture=false)=>({project_id:id,name:id,revision:1,frame:{},
  artifacts:[{id:'A',name:'A'},{id:'B',name:'B'}],relations:[],
  metadata:{...(architecture?{catalog_view:{catalog_id:'catalog',revision:1}}:{}),initial_selection:'A'}});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
"""
        checks=r"""
;(async()=>{
 let releaseNavigation;
 api=async path=>path==='/api/state'?{token:'token',project:project('boot',true),projects:[]}:
  path==='/api/architecture/navigate'?new Promise(resolve=>releaseNavigation=resolve):{project:project('chosen'),events:[]};
 const booting=boot();while(!releaseNavigation)await tick();
 assert.equal(await loadProject('chosen'),true);
 assert.equal(focusSceneArtifact('B'),true);
 releaseNavigation({project:{...project('boot'),metadata:{catalog_view:{catalog_id:'catalog'},initial_scope:'A',navigation:{}}}});
 assert.equal(await booting,false);assert.equal(state.project.project_id,'chosen');assert.equal(state.selection.id,'B');

 let first,second;api=path=>new Promise(resolve=>{if(path.includes('first'))first=resolve;else second=resolve;});
 const p1=loadProject('first'),p2=loadProject('second');second({project:project('second')});
 assert.equal(await p2,true);first({project:project('first')});assert.equal(await p1,false);
 assert.equal(state.project.project_id,'second');

 let releaseState;api=async path=>path==='/api/state'?new Promise(resolve=>releaseState=resolve):{project:project('explicit')};
 const earlyBoot=boot();assert.equal(await loadProject('explicit'),true);
 releaseState({token:'global-token',source_root:'source',projects:[],project:project('stale-bootstrap')});
 assert.equal(await earlyBoot,false);assert.equal(state.project.project_id,'explicit');assert.equal(state.token,'global-token');

 initProject(project('source',true));let releaseProjection;
 api=()=>new Promise(resolve=>releaseProjection=resolve);
 const navigating=navigateArchitecture('A');
 showSelfProjection({project:project('ui-projection'),focus_id:'B'});
 releaseProjection({project:{...project('stale-navigation'),metadata:{catalog_view:{},navigation:{},initial_scope:'A'}}});
 assert.equal(await navigating,false);assert.equal(selfProjection.project.project_id,'ui-projection');
 assert.equal(state.project.project_id,'source');assert.equal(scene.project.project_id,'ui-projection');
 returnSelfProjection();assert.equal(scene.project.project_id,'source');
 console.log(JSON.stringify({status:'PASS',scenarios:4}));
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        result=subprocess.run([shutil.which('node'),'-'],input=preamble+functions+checks,
            text=True,encoding='utf-8',capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(json.loads(result.stdout.strip().splitlines()[-1])['scenarios'],4)
