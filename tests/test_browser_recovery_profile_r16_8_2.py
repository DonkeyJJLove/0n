"""Recovery-profile currentness and migration tests; no owner/runtime launch."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import canonical_runtime as runtime, runtime_bootstrap as bootstrap

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools/browser_bridge'
PREVIOUS_PROFILE = '7248d537bbc7e7225870c0d355cf1b53a6c8ed9a436e39c49a9a986da2fe9e47'
PREVIOUS_MAIN = 'e3d99ef02aca1c2a5a455a228d0a35cdc14f2abdd6e6db2dfa699ce871105e49'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class RecoveryProfileTests(unittest.TestCase):
    def setUp(self):
        self.builder = module('recovery_profile_builder_r1682', TOOLS / 'build_scoped_browser_r16_5_1.py')

    def test_transformed_main_carries_distinct_recovery_revision(self):
        paths = ('main.cjs', 'browser.cjs', 'canonical-conversation-consumer.cjs')
        files = {'src/' + name: (ROOT / 'tests/fixtures/browser_upstream_pr432' / name).read_bytes() for name in paths}
        files['src/http.cjs'] = b'// replaced by exact adapter\n'
        transformed = self.builder.patch_sources(files)
        main = transformed['src/main.cjs'].decode('utf-8')
        self.assertIn("background_revision:'HIDDEN_SAAS_COUPLED_LEDGER_ARCHIVE_V1'", main)
        self.assertNotIn("background_revision:'HIDDEN_SAAS_DIAGNOSTICS_V1'", main)
        current = json.loads((TOOLS / 'scoped_profile_r16_5_1.json').read_text())
        self.assertEqual(current['background_revision'], self.builder.BACKGROUND_REVISION)
        self.assertEqual(current['main_sha256'], sha(transformed['src/main.cjs']))
        self.assertNotEqual(current['profile_digest'], PREVIOUS_PROFILE)
        self.assertEqual(current['file_count'], 49)

    def test_profile_manifest_builder_and_service_source_pins_agree(self):
        raw = (TOOLS / 'scoped_profile_r16_5_1.json').read_bytes()
        profile = json.loads(raw)
        self.assertEqual(sha(raw), self.builder.PROFILE_PIN_SHA)
        expected = sha(self.builder.canonical({'schema': self.builder.SCHEMA,
            'source_pin_sha256': self.builder.PIN_SHA, 'files': profile['files'],
            'electron_sha256': self.builder.ELECTRON_SHA}).encode())
        self.assertEqual(profile['profile_digest'], expected)
        self.assertEqual(len(profile['files']), profile['file_count'])
        self.assertEqual(profile['files']['src/scoped-dispatch.cjs'], sha((TOOLS / 'scoped-dispatch.cjs').read_bytes()))
        self.assertEqual(profile['files']['src/http.cjs'], sha((TOOLS / 'scoped-http-r16_5.cjs').read_bytes()))
        template = runtime._template(ROOT)
        self.assertEqual(template['profile_id'], 'moon-pr456-r16_9_1')
        self.assertEqual(template['attestation']['studio_release'], 'R16.9.1')
        for service in template['services']:
            start = service.get('start') or {}
            if start.get('kind') != 'external_python': continue
            self.assertEqual(start['script_sha256'], sha((ROOT / start['script'].removeprefix('${source_root}/')).read_bytes()))
            for item in start['source_manifest']:
                self.assertEqual(item['sha256'], sha((ROOT / item['path']).read_bytes()), item['path'])

    def test_exact_old_preparation_is_recognized_and_unknown_pointer_is_rejected(self):
        old = json.loads((TOOLS / 'scoped_profile_r16_5_1.pre-r16_8_2.json').read_text())
        self.assertEqual(old['profile_digest'], PREVIOUS_PROFILE)
        self.assertEqual(old['main_sha256'], PREVIOUS_MAIN)
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            target = workspace / 'runtime/browser_bridge' / PREVIOUS_PROFILE[:24] / 'browser_broker'
            value = {**old, 'schema': self.builder.SCHEMA, 'source_root': str(self.builder.no_links(self.builder.EXPECTED_SOURCE.absolute())),
                'copy_root': str(target), 'automatic_queue_dispatch': False}
            pointer = workspace / 'prepared.json'
            pointer.write_text(json.dumps(value), encoding='utf-8')
            # Copy-byte verification is a separate existing owner; this test
            # verifies exact predecessor identity and delegation to that owner.
            with patch.object(self.builder, 'verify_copy') as verify:
                result = self.builder.predecessor(pointer, {'profile_digest': 'future'}, workspace)
            self.assertEqual(result, value)
            verify.assert_called_once_with(target, old['files'])
            pointer.write_text(json.dumps({**value, 'profile_digest': 'a' * 64}))
            with patch.object(self.builder, 'verify_copy') as verify, self.assertRaisesRegex(ValueError, 'POINTER_CONFLICT'):
                self.builder.predecessor(pointer, {}, workspace)
            verify.assert_not_called()

    def test_known_runtime_template_is_archived_and_custom_predecessor_is_not_adopted(self):
        relative, expected = bootstrap.KNOWN_R16_8_2_PREDECESSOR
        raw = (ROOT / relative).read_bytes()
        self.assertEqual(sha(raw), expected)
        previous = json.loads(raw)
        current = runtime._template(ROOT)
        self.assertEqual(previous['profile_id'], 'moon-pr456-r16_7_8')
        self.assertNotEqual(previous['services'][-1]['health_equals']['background_revision'],
                            current['services'][-1]['health_equals']['background_revision'])
        with patch.object(bootstrap, '_captured_profile', side_effect=lambda value, *_: value):
            self.assertTrue(bootstrap._known_predecessor_matches(previous, Path('/controlled/workspace'), ROOT, current))
            custom = deepcopy(previous)
            custom['autostart']['enabled'] = False
            self.assertFalse(bootstrap._known_predecessor_matches(custom, Path('/controlled/workspace'), ROOT, current))

    def test_browser_binding_migrates_only_exact_published_previous_main(self):
        helper = module('recovery_browser_configuration_r1682', ROOT / 'tools/configure_browser_bridge_r16_5_1.py')
        self.assertEqual(helper.KNOWN_PREVIOUS[PREVIOUS_MAIN], PREVIOUS_PROFILE)
        profile = json.loads((TOOLS / 'scoped_profile_r16_5_1.json').read_text())
        self.assertEqual(helper.EXPECTED_PROFILE, profile['profile_digest'])
        self.assertEqual(helper.EXPECTED_MAIN, profile['main_sha256'])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'binding.json'
            expected = {'schema': helper.CONFIG_SCHEMA, 'profile_sha256': helper.EXPECTED_MAIN, 'url': helper.ORIGIN}
            path.write_text(json.dumps({**expected, 'profile_sha256': PREVIOUS_MAIN}))
            self.assertEqual(helper._configuration_state(path, expected, True), 'KNOWN_PREVIOUS')
            path.write_text(json.dumps({**expected, 'profile_sha256': PREVIOUS_MAIN, 'custom': True}))
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                helper._configuration_state(path, expected, True)


class RecoveryObservationTests(unittest.TestCase):
    def observe(self, browser):
        def invoke(operation, _):
            if operation == 'runtime.conversations.browser-status': return browser
            return {'session_observed': 'COMPOSER_OBSERVED'}
        with tempfile.TemporaryDirectory() as folder, patch.object(runtime, '_listening', return_value=True):
            return runtime.observe_existing_stack(Path(folder), invoke=invoke)

    def test_old_live_main_cannot_attest_new_prepared_extensions(self):
        observed = self.observe({'status': 'SCOPED_DISPATCH_READY', 'unresolved_count': 0,
            'background_revision': 'HIDDEN_SAAS_DIAGNOSTICS_V1'})
        self.assertEqual(observed['status'], 'BLOCKED')
        self.assertEqual(observed['reason'], 'CANONICAL_BACKGROUND_PROFILE_REQUIRED')

    def test_actual_ledger_blockers_override_diagnostic_unresolved_count(self):
        observed = self.observe({'status': 'SCOPED_DISPATCH_READY', 'unresolved_count': 0,
            'blocker_count': 1, 'background_revision': runtime.BACKGROUND_REVISION, 'readback_revision': runtime.READBACK_REVISION,
            'blockers': [{'request_id': 'exact-old-turn', 'binding_epoch': 3, 'state': 'ADMITTED',
                          'recovery_eligible': True, 'prompt': 'must not escape'}]})
        self.assertEqual(observed['status'], 'BLOCKED')
        self.assertEqual(observed['reason'], 'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK')
        self.assertEqual(observed['browser']['blockers'][0]['binding_epoch'], 3)
        self.assertNotIn('prompt', observed['browser']['blockers'][0])
        self.assertEqual(self.observe({'status': 'SCOPED_DISPATCH_READY', 'unresolved_count': 1,
            'blocker_count': 0, 'background_revision': runtime.BACKGROUND_REVISION, 'readback_revision': runtime.READBACK_REVISION})['status'], 'READY')

    def test_malformed_or_boolean_blocker_count_never_becomes_ready(self):
        for value in (True, False, -1, '0', None):
            with self.subTest(value=value):
                observed = self.observe({'status': 'SCOPED_DISPATCH_READY', 'blocker_count': value,
                    'background_revision': runtime.BACKGROUND_REVISION, 'readback_revision': runtime.READBACK_REVISION})
                self.assertEqual(observed['status'], 'BLOCKED')


if __name__ == '__main__':
    unittest.main()
