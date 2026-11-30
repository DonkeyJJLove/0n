from pathlib import Path
import json,shutil,subprocess,unittest


class MonitorLayoutTests(unittest.TestCase):
    def test_callouts_are_separate_linked_and_unabridged_across_panel_widths(self):
        root=Path(__file__).resolve().parents[1]
        script=r"""
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const ctx=vm.createContext({});
vm.runInContext(fs.readFileSync('src/lion_studio/web/problem-solving.js','utf8').replace(/^export /gm,''),ctx);
const calls=Array.from({length:7},(_,i)=>({id:'c'+i,provider:i%2?'SAAS':'LOCAL',purpose:i===6?'PLAN_REPAIR':'REASON',
role:'Pełna nazwa roli modelu numer '+i+' z dodatkowym opisem',status:'COMPLETED'}));
const state={calls,active_call:'c6',state:'REASONING',artifacts:{candidate:{kind:'SOURCE_CHANGES'}},
source_pins:{'src/long/path/important-file.py':'a'.repeat(64)},pending:{id:'work',capability:'source.worker',arguments:{task:'Wykonaj opisany zakres'}}};
for(const width of [320,400,640,1000]){
 const model=ctx.problemScene(state,width);assert.equal(model.nodes.length,10);
 for(const node of model.nodes){assert(node.card.x-node.x>=36);assert(node.card.x+node.card.width<=model.width);
  assert(node.card.y+node.card.height<=model.height);assert(node.description);assert(!node.label.includes('…'));}
 for(let i=0;i<model.nodes.length;i++)for(let j=i+1;j<model.nodes.length;j++){
  const a=model.nodes[i].card,b=model.nodes[j].card;
  assert(!(a.x<b.x+b.width&&b.x<a.x+a.width&&a.y<b.y+b.height&&b.y<a.y+a.height),'overlap');}
 assert(model.nodes.find(n=>n.data.id==='c6').active);
 assert.equal(model.nodes.find(n=>n.data.id==='c6').label,calls[6].role+' · LOCAL');
}
console.log(JSON.stringify({status:'PASS',widths:4,qualification:'LAYOUT_GEOMETRY_ONLY;NATIVE_TEXT_RENDERING_TESTED_SEPARATELY'}));
"""
        result=subprocess.run([shutil.which('node'),'-e',script],cwd=root,capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'],'PASS')


if __name__=='__main__':unittest.main()
