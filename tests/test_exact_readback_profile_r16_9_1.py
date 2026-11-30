"""Exact profile migration and live capability checks without launching services."""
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
PREVIOUS_PROFILE = 'ea1207aadff42f12a12c700c4c8f879de76a7d974c6cd05c8c1beaa3d7c0d8c1'
PREVIOUS_MAIN = '7f8f25c7fbc2a7c1cbe5723d4d54e5bec06c595a6c94f831c0589a507c4e641c'
READBACK_REVISION = 'EXACT_ADMITTED_RESPONSE_READBACK_V1'


def sha(raw): return hashlib.sha256(raw).hexdigest()


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class ExactReadbackProfileTests(unittest.TestCase):
    def setUp(self):
        self.builder = module('exact_readback_profile_r1691', TOOLS / 'build_scoped_browser_r16_5_1.py')

    def test_profile_pins_both_targeted_node_modules_and_declares_live_capability(self):
        raw = (TOOLS / 'scoped_profile_r16_5_1.json').read_bytes()
        current = json.loads(raw)
        self.assertEqual(sha(raw), self.builder.PROFILE_PIN_SHA)
        self.assertNotEqual(current['profile_digest'], PREVIOUS_PROFILE)
        self.assertEqual(current['readback_revision'], READBACK_REVISION)
        self.assertEqual(self.builder.READBACK_REVISION, READBACK_REVISION)
        self.assertEqual(current['file_count'], 49)
        self.assertEqual(current['files']['src/scoped-dispatch.cjs'], sha((TOOLS / 'scoped-dispatch.cjs').read_bytes()))
        self.assertEqual(current['files']['src/http.cjs'], sha((TOOLS / 'scoped-http-r16_5.cjs').read_bytes()))
        self.assertIn(READBACK_REVISION, (TOOLS / 'scoped-dispatch.cjs').read_text())
        self.assertIn("READ_REVISION}=require('./scoped-dispatch.cjs')", (TOOLS / 'scoped-http-r16_5.cjs').read_text())
        self.assertIn('readback_revision:READ_REVISION', (TOOLS / 'scoped-http-r16_5.cjs').read_text())

    def test_exact_published_predecessor_plan_preserves_old_pointer_and_copy(self):
        old = json.loads((TOOLS / 'scoped_profile_r16_5_1.pre-r16_9_1.json').read_text())
        self.assertEqual(old['profile_digest'], PREVIOUS_PROFILE)
        self.assertEqual(old['main_sha256'], PREVIOUS_MAIN)
        current = json.loads((TOOLS / 'scoped_profile_r16_5_1.json').read_text())
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            old_target = workspace / 'runtime/browser_bridge' / PREVIOUS_PROFILE[:24] / 'browser_broker'
            value = {**old, 'schema': self.builder.SCHEMA,
                'source_root': str(self.builder.no_links(self.builder.EXPECTED_SOURCE.absolute())),
                'copy_root': str(old_target), 'automatic_queue_dispatch': False}
            pointer = workspace / 'runtime/browser_bridge/prepared.json'
            pointer.parent.mkdir(parents=True)
            pointer.write_text(json.dumps(value))
            original = pointer.read_bytes()
            new_target = workspace / 'runtime/browser_bridge' / current['profile_digest'][:24] / 'browser_broker'
            receipt = {**value, **current, 'schema': self.builder.SCHEMA, 'copy_root': str(new_target)}
            with patch.object(self.builder, 'owner_guard'), patch.object(self.builder, 'workspace_path', return_value=workspace), \
                    patch.object(self.builder, 'desired', return_value=(new_target, {}, receipt)), \
                    patch.object(self.builder, 'control_port_open', return_value=False), \
                    patch.object(self.builder, 'verify_copy') as verify:
                result = self.builder.prepare(workspace, apply=False)
            verify.assert_called_once_with(old_target, old['files'])
            self.assertEqual(result['status'], 'UPDATE_PREPARED_FROM_R16_9')
            self.assertTrue(result['previous_copy_preserved'])
            self.assertEqual(pointer.read_bytes(), original)
            self.assertFalse(new_target.exists())

    def test_unknown_prepared_pointer_is_not_adopted(self):
        old = json.loads((TOOLS / 'scoped_profile_r16_5_1.pre-r16_9_1.json').read_text())
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            pointer = workspace / 'prepared.json'
            pointer.write_text(json.dumps({**old, 'profile_digest': 'a' * 64}))
            before = pointer.read_bytes()
            with patch.object(self.builder, 'verify_copy') as verify, self.assertRaisesRegex(ValueError, 'POINTER_CONFLICT'):
                self.builder.predecessor(pointer, {}, workspace)
            verify.assert_not_called()
            self.assertEqual(pointer.read_bytes(), before)

    def test_runtime_template_pins_new_capability_and_only_exact_old_template(self):
        current = runtime._template(ROOT)
        self.assertEqual(current['profile_id'], 'moon-pr456-r16_9_1')
        self.assertEqual(current['attestation']['studio_release'], 'R16.9.1')
        bridge = next(service for service in current['services'] if service['id'] == 'browser_bridge')
        self.assertEqual(bridge['health_equals']['readback_revision'], READBACK_REVISION)
        for service in current['services']:
            start = service.get('start') or {}
            for item in start.get('source_manifest', []):
                self.assertEqual(item['sha256'], sha((ROOT / item['path']).read_bytes()), item['path'])
        relative, expected = bootstrap.KNOWN_R16_9_1_PREDECESSOR
        raw = (ROOT / relative).read_bytes()
        self.assertEqual(sha(raw), expected)
        previous = json.loads(raw)
        self.assertEqual(previous['profile_id'], 'moon-pr456-r16_8_2')
        with patch.object(bootstrap, '_captured_profile', side_effect=lambda value, *_: value):
            self.assertTrue(bootstrap._known_predecessor_matches(previous, Path('/controlled/workspace'), ROOT, current))
            custom = deepcopy(previous)
            custom['autostart']['enabled'] = False
            self.assertFalse(bootstrap._known_predecessor_matches(custom, Path('/controlled/workspace'), ROOT, current))

    def test_unchanged_main_binding_is_preserved_but_custom_binding_is_rejected(self):
        helper = module('exact_readback_binding_r1691', ROOT / 'tools/configure_browser_bridge_r16_5_1.py')
        current = json.loads((TOOLS / 'scoped_profile_r16_5_1.json').read_text())
        self.assertEqual(helper.EXPECTED_PROFILE, current['profile_digest'])
        # Several exact profiles used this unchanged main. The current map
        # names their latest profile; the binding stores only the main hash.
        # Exercise recognition of the old bound main through the owner port.
        self.assertIn(PREVIOUS_MAIN, helper.KNOWN_PREVIOUS)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'browser_bridge.json'
            expected = {'schema': helper.CONFIG_SCHEMA, 'profile_sha256': helper.EXPECTED_MAIN, 'url': helper.ORIGIN}
            path.write_text(json.dumps(expected))
            before = path.read_bytes()
            self.assertEqual(helper._configuration_state(path, expected, True), 'MATCHING')
            self.assertEqual(path.read_bytes(), before)
            path.write_text(json.dumps({**expected,'profile_sha256':PREVIOUS_MAIN}))
            self.assertEqual(helper._configuration_state(path, expected, True),'KNOWN_PREVIOUS')
            path.write_text(json.dumps({**expected, 'custom': True}))
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                helper._configuration_state(path, expected, True)

    def test_live_old_bridge_cannot_attest_new_profile_even_with_same_main(self):
        def observe(browser):
            def invoke(operation, _):
                return browser if operation == 'runtime.conversations.browser-status' else {'session_observed': 'COMPOSER_OBSERVED'}
            with tempfile.TemporaryDirectory() as folder, patch.object(runtime, '_listening', return_value=True):
                return runtime.observe_existing_stack(Path(folder), invoke=invoke)
        browser = {'status': 'SCOPED_DISPATCH_READY', 'background_revision': runtime.BACKGROUND_REVISION,
            'blocker_count': 0, 'source_sha256': PREVIOUS_MAIN}
        old = observe(browser)
        self.assertEqual(old['status'], 'BLOCKED')
        self.assertEqual(old['reason'], 'CANONICAL_EXACT_READBACK_PROFILE_REQUIRED')
        new = observe({**browser, 'readback_revision': READBACK_REVISION})
        self.assertEqual(new['status'], 'READY')
        self.assertEqual(new['browser']['readback_revision'], READBACK_REVISION)


if __name__ == '__main__': unittest.main()
