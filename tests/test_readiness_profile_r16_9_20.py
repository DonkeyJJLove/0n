"""The new adapter is distinguishable and only exact known profiles migrate."""
from pathlib import Path
import hashlib,importlib.util,json,tempfile,unittest
from unittest.mock import patch
from lion_studio import canonical_runtime,runtime_bootstrap

ROOT=Path(__file__).resolve().parents[1];TOOLS=ROOT/'tools/browser_bridge'
sha=lambda v:hashlib.sha256(v).hexdigest()
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

class ReadinessProfileTests(unittest.TestCase):
    def test_exact_deployed_predecessor_and_all_49_profile_files_are_bound(self):
        b=module('readiness_pin_builder',TOOLS/'build_scoped_browser_r16_5_1.py')
        current=json.loads((TOOLS/'scoped_profile_r16_5_1.json').read_bytes())
        prior=json.loads((TOOLS/'scoped_profile_r16_5_1.pre-r16_9_20.json').read_bytes())
        self.assertEqual(prior['profile_digest'],'4a19a6f255d573b42248209a5a38ab1c91c995003bca07f4c89422ddfdba3dca')
        self.assertEqual(len(current['files']),49);self.assertNotEqual(current['main_sha256'],prior['main_sha256'])
        self.assertNotEqual(current['profile_digest'],prior['profile_digest'])
        for name,source in [('send-once.cjs','send-once.cjs'),('scoped-dispatch.cjs','scoped-dispatch.cjs'),('session-control.cjs','session-control-r16_5.cjs')]:
            self.assertEqual(current['files']['src/'+name],sha((TOOLS/source).read_bytes()))
        with tempfile.TemporaryDirectory() as folder:
            workspace=Path(folder);target=workspace/'runtime/browser_bridge'/prior['profile_digest'][:24]/'browser_broker'
            value={**prior,'schema':b.SCHEMA,'source_root':str(b.no_links(b.EXPECTED_SOURCE.absolute())),
                'copy_root':str(target),'automatic_queue_dispatch':False}
            pointer=workspace/'prepared.json';pointer.write_text(json.dumps(value))
            with patch.object(b,'verify_copy') as verify:
                self.assertEqual(b.predecessor(pointer,{},workspace),value)
                verify.assert_called_once_with(target,prior['files'])
            value['files']['src/browser.cjs']='0'*64;pointer.write_text(json.dumps(value))
            with patch.object(b,'verify_copy') as verify,self.assertRaisesRegex(ValueError,'POINTER_CONFLICT'):
                b.predecessor(pointer,{},workspace)
            verify.assert_not_called()

    def test_runtime_and_browser_binding_migrate_only_the_captured_predecessor(self):
        helper=module('readiness_configuration',ROOT/'tools/configure_browser_bridge_r16_5_1.py')
        prior=json.loads((TOOLS/'scoped_profile_r16_5_1.pre-r16_9_20.json').read_bytes())
        self.assertEqual(helper.KNOWN_PREVIOUS[prior['main_sha256']],prior['profile_digest'])
        relative,pin=runtime_bootstrap.KNOWN_R16_9_20_PREDECESSOR
        raw=(ROOT/relative).read_bytes();self.assertEqual(sha(raw),pin)
        old=json.loads(raw);new=canonical_runtime._template(ROOT)
        self.assertNotEqual(old['services'][-1]['health_equals']['source_sha256'],new['services'][-1]['health_equals']['source_sha256'])
        self.assertEqual(new['services'][-1]['health_equals']['readiness_revision'],'EXACT_CONVERSATION_READINESS_V1')
        with patch.object(runtime_bootstrap,'_captured_profile',side_effect=lambda value,*_:value):
            self.assertTrue(runtime_bootstrap._known_predecessor_matches(old,Path('/controlled'),ROOT,new))
            custom=json.loads(raw);custom['autostart']['enabled']=not custom['autostart']['enabled']
            self.assertFalse(runtime_bootstrap._known_predecessor_matches(custom,Path('/controlled'),ROOT,new))

    def test_configuration_preflight_recognizes_exact_r19_preparation_status(self):
        helper=module('r19_preparation_configuration',ROOT/'tools/configure_browser_bridge_r16_5_1.py')
        with tempfile.TemporaryDirectory() as folder:
            workspace=Path(folder);token=workspace/'existing-key';token.write_text('existing-key-not-read')
            old=json.loads((TOOLS/'scoped_profile_r16_5_1.pre-r16_9_20.json').read_bytes())
            expected={'schema':helper.CONFIG_SCHEMA,'url':helper.ORIGIN,'token_file':str(token),'profile_sha256':old['main_sha256']}
            (workspace/'browser_bridge.json').write_text(json.dumps(expected));before=(workspace/'browser_bridge.json').read_bytes()
            receipt={'status':'UPDATE_PREPARED_FROM_R16_9_19','profile_digest':helper.EXPECTED_PROFILE,
                'main_sha256':helper.EXPECTED_MAIN,'automatic_queue_dispatch':False}
            with patch.object(helper.preparation,'owner_guard'),patch.object(helper.preparation,'workspace_path',return_value=workspace), \
                 patch.object(helper.preparation,'prepare',return_value=receipt),patch.object(helper,'TOKEN_FILE',token):
                result=helper.configure(workspace,apply=False,upgrade_known=True)
            self.assertEqual(result['status'],'UPGRADE_KNOWN_PLANNED');self.assertFalse(result['preparation_ready'])
            self.assertEqual((workspace/'browser_bridge.json').read_bytes(),before)
            self.assertFalse(result['credentials_read']);self.assertFalse(result['launch_performed'])

    def test_owner_start_manifest_includes_each_changed_runtime_helper(self):
        template=canonical_runtime._template(ROOT);browser=template['services'][-1]
        self.assertEqual(browser['id'],'browser_bridge');manifest={row['path']:row['sha256'] for row in browser['start']['source_manifest']}
        for name in ['send-once.cjs','scoped-dispatch.cjs','session-control-r16_5.cjs','scoped-http-r16_5.cjs',
                     'build_scoped_browser_r16_5_1.py','scoped_profile_r16_5_1.json']:
            path='tools/browser_bridge/'+name
            self.assertEqual(manifest[path],sha((ROOT/path).read_bytes()))
        prior=json.loads((ROOT/'configs/runtime-services.moon-r16_7_8.pre-r16_9_20.json').read_bytes())
        self.assertEqual(template['autostart'],prior['autostart'])

if __name__=='__main__':unittest.main()
