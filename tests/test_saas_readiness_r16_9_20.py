"""Execute production transformed adapter, keeping real accounts untouched."""
from pathlib import Path
import importlib.util,json,os,shutil,subprocess,tempfile,unittest

ROOT=Path(__file__).resolve().parents[1]
class SaaSReadinessAdapterTests(unittest.TestCase):
    def test_production_readiness_identity_single_click_and_pre_admission_cases(self):
        spec=importlib.util.spec_from_file_location('readiness_browser_builder',ROOT/'tools/browser_bridge/build_scoped_browser_r16_5_1.py')
        builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
        fixture=ROOT/'tests/fixtures/browser_upstream_pr432'
        files={'src/'+n:(fixture/n).read_bytes() for n in ['main.cjs','browser.cjs','canonical-conversation-consumer.cjs']}
        transformed=builder.patch_sources(files)
        with tempfile.TemporaryDirectory(prefix='readiness-adapter-') as folder:
            target=Path(folder)
            for name,raw in transformed.items():
                if name.startswith('src/'):(target/name.removeprefix('src/')).write_bytes(raw)
            (target/'conversation.cjs').write_bytes((fixture/'conversation.cjs').read_bytes())
            (target/'contract.cjs').write_text("module.exports={conversation:require('./conversation.cjs').conversation};\n")
            env={**os.environ,'LION_TEST_BROWSER_ROOT':str(target),'LION_TEST_INCIDENT':str(ROOT/'tests/fixtures/saas_readiness_incident_r16_9_20.json')}
            command=[shutil.which('node'),'--test','--test-reporter=tap',str(ROOT/'tests/fixtures/saas_readiness_r16_9_20.cjs')]
            self.assertIsNotNone(command[0],'Node must be available for the production adapter regression')
            result=subprocess.run(command,env=env,capture_output=True,text=True,encoding='utf-8',timeout=40)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('# tests 14',result.stdout)
            self.assertIn('# fail 0',result.stdout)


# The HTTP boundary is real loopback; the browser response is controlled data.
import test_studio_r8_2_conversations as runtime_fixture
class ReadinessRuntimeBridgeTests(unittest.TestCase):
    for _name in ['setUp','stop','configure_browser','dispatch_request','preparation_refusal','browser_posts','chat_posts']:
        locals()[_name]=getattr(runtime_fixture.CanonicalRuntimeTests,_name)
    pins=staticmethod(runtime_fixture.CanonicalRuntimeTests.pins)
    del _name

    def test_typed_generation_wait_keeps_readiness_and_releases_only_no_attempt_journal(self):
        self.configure_browser()
        proof={**self.preparation_refusal(),'error':'EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED',
            'readiness':{'revision':'EXACT_CONVERSATION_READINESS_V1','reason':'GENERATION_IN_PROGRESS',
                'conversation_matches':True,'composer':True,'empty':True,'busy':True}}
        self.browser_preparation_refusal=proof
        result=self.bridge.conversation_browser('dispatch',self.dispatch_request())
        self.assertEqual(result['state'],'WAITING_TURN_READY');self.assertFalse(result['attempt_admitted'])
        self.assertEqual(result['turn_preparation']['readiness'],proof['readiness'])
        self.browser_preparation_refusal=None
        sent=self.bridge.conversation_browser('dispatch',self.dispatch_request())
        self.assertEqual(sent['external_send_count'],1)
        self.assertTrue(self.bridge.conversation_browser('dispatch',self.dispatch_request())['idempotent'])
        self.assertEqual(len(self.browser_posts()),2);self.assertEqual(self.chat_posts(),[])

    def test_wrong_scope_readiness_never_releases_an_unknown_admission(self):
        self.configure_browser();self.browser_preparation_refusal={**self.preparation_refusal(),
            'request_id':'foreign','error':'EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED'}
        first=self.bridge.conversation_browser('dispatch',self.dispatch_request())
        self.assertEqual(first['state'],'DISPATCH_UNCONFIRMED')
        self.browser_preparation_refusal=None
        self.assertTrue(self.bridge.conversation_browser('dispatch',self.dispatch_request())['idempotent'])
        self.assertEqual(len(self.browser_posts()),1)

if __name__=='__main__':unittest.main()
