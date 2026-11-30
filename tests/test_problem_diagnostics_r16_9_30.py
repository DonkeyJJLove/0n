"""Live failure diagnostics through the production UI with a strict DOM double."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class ProblemDiagnosticsR30Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is required for production UI tests')
    def test_owner_failure_is_visible_as_text_without_replacing_live_views(self):
        root = Path(__file__).resolve().parents[1]
        script = r'''
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(process.cwd(),'tests/fixtures/r13_self_model_ui.cjs'),'utf8');
const test=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(namespace,tag)=>{const n=new Element(tag);n.namespaceURI=namespace;return n;};
 const timers=new Map();let serial=0,run;
 const ctx=vm.createContext({document,structuredClone,URL,crypto:{randomUUID:()=>String(++serial)},console,
  setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/problem-solving.js'),'utf8').replace(/^export /gm,''),ctx);
 const client={
  async prepareProblem(args){run={id:args.id,goal:args.description,state:'PREPARED',revision:1,
   step:0,model_calls:0,budget:{max_steps:24,max_model_calls:48},nodes:{root:{kind:'GOAL',goal:args.description}},
   acceptance_policy:args.acceptance_policy,artifacts:{},calls:[],events:[],digest:'prepared',
   goal_agenda_view:{enabled:true,planning_required:true,obligations:[]}};return structuredClone(run);},
  async startProblem(){run={...run,state:'REASONING',revision:2};return structuredClone(run);},
  async getProblem(){return structuredClone(run);},async listProblems(){return {items:[]};}
 };
 const host=e('div','diagnostics-host',body),controller=ctx.mountProblemSolving({host,client,initialGoal:'Change the selected control'});
 await settle();await host.querySelector('#ps-prepare').click();await settle();
 await host.querySelector('#ps-start').click();await settle();
 const details=host.querySelector('#ps-details'),json=host.querySelector('#ps-json'),feed=host.querySelector('#ps-feed');
 details.open=true;json.textContent='Operator reading preserved JSON';
 Object.assign(feed,{scrollHeight:1000,scrollTop:100,clientHeight:100});
 const reason='PROBLEM_EVIDENCE_ARTIFACT_NOT_PLANNED: <img src=x onerror=alert(1)> name a combined IMPLEMENTATION artifact_id';
 run={...run,revision:3,events:[{seq:1,at:'2026-10-23T20:42:12Z',kind:'OPERATION',message:'MODEL · goal.plan',status:'FAILED',reason}]};
 for(const tick of timers.values())await tick();await settle();
 const first=host.querySelector('[data-event-seq="1"]');
 assert(first);assert(first.classList.contains('ps-error'));
 assert(first.textContent.includes('MODEL · goal.plan · Nie wykonano · '+reason));
 assert.equal(first.querySelector('img'),null,'Owner diagnostics must be rendered as text');
 assert.equal(feed.scrollTop,100,'A reader who scrolled up must not be moved');
 assert.strictEqual(host.querySelector('#ps-details'),details);assert(details.open);
 assert.equal(json.textContent,'Operator reading preserved JSON');
 run={...run,revision:4,events:[...run.events,{seq:2,at:'2026-10-23T20:42:14Z',kind:'OPERATION',message:'MODEL · goal.plan',status:'FAILED',reason:'SECOND_ERROR'}]};
 for(const tick of timers.values())await tick();await settle();
 assert.strictEqual(host.querySelector('[data-event-seq="1"]'),first,'Polling must append, not replace prior log rows');
 assert.equal(feed.querySelectorAll('[data-event-seq]').length,2);
 for(const tick of timers.values())await tick();await settle();
 assert.equal(feed.querySelectorAll('[data-event-seq]').length,2,'An unchanged revision must not duplicate diagnostics');
 assert.equal(feed.scrollTop,100);assert(details.open);assert.equal(json.textContent,'Operator reading preserved JSON');
 assert.equal(ctx.problemEventText({message:'Known failure',status:'FAILED'}),'Known failure · Nie wykonano');
 assert.equal(ctx.problemEventText({message:'Known failure',status:'FAILED',error_type:'ValueError'}),'Known failure · Nie wykonano · ValueError');
 assert.equal(ctx.problemEventText({message:'Retained result',status:'PASS',reason:'not an error'}),'Retained result');
 assert.equal(ctx.problemEventText({message:'Stopped',state:'DEFERRED',reason:'Concrete blocker'}),'Stopped · Concrete blocker');
 const bounded=ctx.problemEventText({message:'Failed',status:'FAILED',reason:'PREFIX\n'+('x'.repeat(1000))});
 assert(bounded.endsWith('…'));assert(!bounded.includes('\n'));assert(bounded.length<450);
 controller.destroy();assert.equal(timers.size,0);
 console.log(JSON.stringify({status:'PASS',qualification:'PRODUCTION_UI_WITH_DOM_DOUBLE;NO_NATIVE_BROWSER_CLAIM'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+test)(require,path.join(process.cwd(),'tests/fixtures'));
'''
        result = subprocess.run([shutil.which('node'), '-e', script], cwd=root,
                                capture_output=True, text=True, encoding='utf-8', timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout.strip().splitlines()[-1])['status'], 'PASS')


if __name__ == '__main__':
    unittest.main()
