
"""Exact intent intake: private owner, HTTP and actual Chromium; no inference."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.request import urlopen
from urllib.error import HTTPError

from lion_studio import problem_kernel as kernel
from lion_studio.problem_solving import ProblemSolving, program_input_digest
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.store import ConflictError
import test_problem_loop_r16_9_24 as loop
import test_live_manual_selection as live

def full_goal():
    path=os.environ.get('LION_EXACT_GOAL_FIXTURE')
    if path:
        raw=Path(path).read_bytes()
        assert sha256(raw).hexdigest()=='2a2fd6f96e3e96333c7e481feef104fa0adf4f5631308ba4b54896ae0162f7e5'
        return raw.decode('utf-8')
    return 'Napraw aplikację. \r\n'+('  Żółć 🦁\r\nWymaganie literalne.  \n'*1100)+'\r\nKOŃCOWY WARUNEK  '

class ExactGoalOwnerTests(unittest.TestCase):
    setUp=loop.ProblemLoopTests.setUp
    def service(self):
        return ProblemSolving(self.owner,models=loop.Models([]),background=False)

    def test_exact_input_roundtrip_and_restart(self):
        service=self.service()
        for i,value in enumerate(['a'*5999,'a'*6000,'a'*6001,'ą'*12000,full_goal(),
                '\ufeff  Żółć 🦁\r\n  X\rY\n\n END  ']):
            with self.subTest(i=i,length=len(value)):
                pin=kernel.goal_input(value)
                run=service.prepare({'id':'goal-'+str(i),'description':value,'goal_input':pin,
                    'coordinator':'LOCAL','publish_sources':False,'retention_policy':'BOUNDED_ARCHIVE_V1'})['run']
                self.assertEqual(run['state'],'PREPARED')
                self.assertEqual(run['goal'],value)
                self.assertEqual(run['context']['goal_input'],pin)
                self.assertEqual(run['program']['binding']['criteria_digest'],program_input_digest(run))
                restarted=self.service()
                self.assertEqual(restarted.get(run['id'])['run']['goal'],value)
                exported=restarted.export_log(run['id'])
                self.assertEqual(exported['goal_input'],pin)
                self.assertEqual(exported['goal'].encode(),value.encode())
                # Cognitive LPCL compilation only, not a model delivery.
                wire,binding=cognitive_prompt('TEST ONLY',{'goal':value},mission_id=run['mission_id'],
                    call_id='test-goal-'+str(i),provider='SAAS',operator_goal=value)
                self.assertEqual(prompt_data(wire)['goal'],value)
                self.assertEqual(service.models.calls,[])
                print('GOAL_ROUNDTRIP',i,pin['characters'],pin['bytes'],pin['sha256'])

    def test_fresh_process_readback(self):
        service=self.service();value=full_goal();pin=kernel.goal_input(value)
        run=service.prepare({'id':'fresh-process','description':value,'goal_input':pin,'retention_policy':'BOUNDED_ARCHIVE_V1'})['run']
        code=('from lion_studio.artifact_registry import ArtifactRegistry;'
              'from lion_studio.problem_retention import hydrate;'
              'from lion_studio.problem_kernel import operator_goal;'
              'from hashlib import sha256;'
              'import json,sys;'
              'reg=ArtifactRegistry(sys.argv[1]);'
              'run=hydrate(reg,reg.get(sys.argv[2])["artifact"]["payload"]);'
              'operator_goal(run["goal"],run["context"]["goal_input"]);'
              'print(json.dumps({"sha256":sha256(run["goal"].encode()).hexdigest(),"pin":run["context"]["goal_input"]}))')
        result=subprocess.run([sys.executable,'-X','utf8','-B','-c',code,str(self.workspace),run['id']],
            capture_output=True,text=True,encoding='utf-8',timeout=15,check=True)
        recovered=json.loads(result.stdout)
        self.assertEqual(recovered,{'sha256':pin['sha256'],'pin':pin})
        self.assertEqual(service.models.calls,[])
    def test_bad_pins_and_limits_fail_without_new_record(self):
        s=self.service();value='ą🦁\r\n'*1501;pin=kernel.goal_input(value)
        cases=[(value,None),(value,{**pin,'sha256':'0'*64}),(value,{**pin,'characters':pin['characters']+1}),
            (value,{**pin,'bytes':pin['bytes']+1}),(value,{**pin,'encoding':'UTF-16'}),
            (value,{**pin,'unknown':True}),(value[:6000],pin),('a'*65537,pin),('🦁'*33000,pin),
            ('a\0b',pin),('\ud800',pin)]
        for i,(text,manifest) in enumerate(cases):
            key='bad-'+str(i);body={'id':key,'description':text}
            if manifest is not None:body['goal_input']=manifest
            with self.subTest(i=i),self.assertRaises(ValueError):s.prepare(body)
            with self.assertRaises(KeyError):self.owner.registry.get(key)
        self.assertEqual(s.models.calls,[])
    def test_legacy_short_goal_and_old_limit(self):
        s=self.service()
        for n in (5999,6000):
            run=s.prepare({'id':'legacy-'+str(n),'description':'a'*n})['run']
            self.assertNotIn('goal_input',run['context'])
        with self.assertRaises(ValueError):s.prepare({'id':'legacy-long','description':'a'*6001})
    def test_tampering_is_refused_before_save_or_start(self):
        s=self.service();value=full_goal()
        run=s.prepare({'id':'tamper-goal','description':value,'goal_input':kernel.goal_input(value)})['run']
        private=deepcopy(s._load(run['id'])['payload']);private['goal']+='changed'
        with self.assertRaises(ValueError):s._save(private)
        self.assertEqual(s.get(run['id'])['run']['goal'],value)
        self.assertEqual(s.models.calls,[])

class ExactGoalHttpTests(unittest.TestCase):
    setUp=live.LiveManualSelectionTests.setUp
    start_http=live.LiveManualSelectionTests.start_http
    observe=live.LiveManualSelectionTests.observe
    open_live=live.LiveManualSelectionTests.open_live
    request=live.LiveManualSelectionTests.request
    resolve=live.LiveManualSelectionTests.resolve
    post=live.LiveManualSelectionTests.post
    def test_http_exact_full_goal_and_reject_mismatch(self):
        scene=self.open_live(); req=self.request(scene);sel=self.resolve(req);value=full_goal()
        pin=kernel.goal_input(value)
        body={'id':'goal-http','description':value,'goal_input':pin,'ref':req['ref'],'context':req['context'],
            'coordinator':'LOCAL','selection_policy':'BOUND_ARTIFACT_V1','selection':{k:sel[k] for k in ('origin','context_digest','selection_digest')}}
        prepared=self.post('/api/development/problem/prepare',body)['run']
        self.assertEqual(prepared['goal'],value)
        self.assertEqual(prepared['context']['goal_input'],pin)
        with self.assertRaises(HTTPError) as error:self.post('/api/development/problem/prepare',{**body,'id':'goal-invalid','description':value[:-1]})
        self.assertEqual(error.exception.code,400)
        self.assertIn('PROBLEM_GOAL_INPUT_MISMATCH',error.exception.read().decode())
        self.assertEqual(self.calls,[])
    def test_real_browser_goal_paste_and_import(self):
        node=shutil.which('node')
        chrome=os.environ.get('CHROMIUM_EXECUTABLE') or shutil.which('chromium') or shutil.which('chrome')
        if not chrome and os.name=='nt':chrome=r'C:\Program Files\Google\Chrome\Application\chrome.exe'
        if not node or not chrome or not Path(chrome).is_file():self.skipTest('Chromium/Node not available')
        self.open_live();self.server._control=None
        with tempfile.TemporaryDirectory(prefix='lion-exact-goal-') as tmp:
            profile=Path(tmp)/'profile';fixture=Path(tmp)/'goal.md';fixture.write_bytes(full_goal().encode('utf-8'))
            browser=subprocess.Popen([chrome,'--headless=new','--disable-gpu','--remote-debugging-port=0',
                 '--no-first-run','--no-default-browser-check','--window-size=1600,900',f'--user-data-dir={profile}','about:blank'],
                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                portfile=profile/'DevToolsActivePort'
                for _ in range(100):
                    if portfile.exists():break
                    if browser.poll() is not None:self.fail('Chrome exited')
                    time.sleep(.1)
                port=portfile.read_text().splitlines()[0]
                with urlopen(f'http://127.0.0.1:{port}/json/list',timeout=4) as q:pages=json.load(q)
                ws=next(p['webSocketDebuggerUrl'] for p in pages if p['type']=='page')
                conf=Path(tmp)/'connection.json'
                conf.write_text(json.dumps({'ws':ws,'token':self.server.token,'url':f'http://127.0.0.1:{self.server.server_port}/',
                    'goal_file':str(fixture),'goal_pin':kernel.goal_input(full_goal())}),encoding='utf-8')
                result=subprocess.run([node,str(Path(__file__).parent/'fixtures/operator_goal_browser.mjs'),str(conf)],
                    capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=80)
                print(result.stdout)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertIn('FULL_GOAL_BROWSER_PASS',result.stdout)
                self.assertTrue(all(op=='runtime.conversations.browser-status' for op,args in self.calls),self.calls)
            finally:
                browser.terminate();browser.wait(timeout=10)

if __name__=='__main__':unittest.main()
