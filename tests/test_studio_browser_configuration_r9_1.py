import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('browser_configuration_r91_tests', ROOT / 'tools' / 'configure_browser_bridge.py')
CONFIGURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CONFIGURE)


class BrowserConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        # Match the canonical token path stored by the configuration helper.
        root = Path(self.temp.name).resolve()
        self.workspace = root / 'workspace'
        self.workspace.mkdir()
        self.token = root / 'existing-token'
        self.token.write_text('private-test-value-do-not-read')
        self.receipt = {'profile_digest': CONFIGURE.EXPECTED_PROFILE,
                        'main_sha256': CONFIGURE.EXPECTED_MAIN,
                        'automatic_queue_dispatch': False, 'status': 'ALREADY_PREPARED'}
        self.patchers = [mock.patch.object(CONFIGURE.preparation, 'owner_guard'),
                         mock.patch.object(CONFIGURE.preparation, 'EXPECTED_WORKSPACE', self.workspace),
                         mock.patch.object(CONFIGURE.preparation, 'prepare', return_value=self.receipt),
                         mock.patch.object(CONFIGURE, 'TOKEN_FILE', self.token)]
        self.owner, _, self.prepare, _ = [patcher.start() for patcher in self.patchers]

    def tearDown(self):
        for patcher in reversed(self.patchers):
            patcher.stop()
        self.temp.cleanup()

    @property
    def path(self):
        return self.workspace / 'browser_bridge.json'

    def expected(self):
        return {'schema': CONFIGURE.CONFIG_SCHEMA, 'url': CONFIGURE.ORIGIN,
                'token_file': str(self.token), 'profile_sha256': CONFIGURE.EXPECTED_MAIN}

    def write_expected(self):
        self.path.write_text(json.dumps(self.expected()))

    def test_missing_plan_is_readonly_and_pins_r9_main_not_profile_as_source(self):
        before = set(self.workspace.iterdir())
        result = CONFIGURE.configure(self.workspace)
        self.assertEqual(result['status'], 'PLANNED')
        self.assertEqual(result['mode'], 'PLAN')
        self.assertTrue(result['preparation_ready'])
        self.assertEqual(result['profile_sha256'], CONFIGURE.EXPECTED_MAIN)
        self.assertEqual(result['profile_digest'], CONFIGURE.EXPECTED_PROFILE)
        self.assertNotEqual(result['profile_sha256'], result['profile_digest'])
        self.assertEqual(set(self.workspace.iterdir()), before)
        self.prepare.assert_called_once_with(self.workspace, apply=False)
        self.owner.assert_called_once_with()

    def test_missing_configuration_is_atomically_created_then_repeat_noop(self):
        first = CONFIGURE.configure(self.workspace, apply=True)
        self.assertEqual(first['status'], 'CONFIGURED')
        self.assertEqual(json.loads(self.path.read_text()), self.expected())
        original = self.path.read_bytes(), self.path.stat().st_mtime_ns
        with mock.patch.object(CONFIGURE.tempfile, 'mkstemp', side_effect=AssertionError('not a no-op')):
            repeat = CONFIGURE.configure(self.workspace, apply=True)
        self.assertEqual(repeat['status'], 'ALREADY_CONFIGURED')
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), original)
        self.assertEqual(list(self.workspace.iterdir()), [self.path])

    def test_matching_configuration_plan_is_noop(self):
        self.write_expected()
        before = self.path.read_bytes()
        self.assertEqual(CONFIGURE.configure(self.workspace)['status'], 'ALREADY_CONFIGURED')
        self.assertEqual(self.path.read_bytes(), before)

    def test_custom_configuration_is_never_overwritten(self):
        custom = {**self.expected(), 'url': 'http://127.0.0.1:9999'}
        self.path.write_text(json.dumps(custom))
        before = self.path.read_bytes()
        for apply in (False, True):
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                CONFIGURE.configure(self.workspace, apply=apply)
            self.assertEqual(self.path.read_bytes(), before)

    def test_extra_fields_and_duplicate_keys_are_conflicts(self):
        for content in (json.dumps({**self.expected(), 'custom': True}),
                        '{"schema":"wrong","schema":"lion.studio-browser-bridge/v1"}'):
            self.path.write_text(content)
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                CONFIGURE.configure(self.workspace)
            self.assertEqual(self.path.read_text(), content)

    def test_malformed_configuration_is_preserved(self):
        self.path.write_text('private malformed configuration')
        with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
            CONFIGURE.configure(self.workspace, apply=True)
        self.assertEqual(self.path.read_text(), 'private malformed configuration')

    def test_directory_configuration_is_conflict(self):
        self.path.mkdir()
        with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
            CONFIGURE.configure(self.workspace)
        self.assertTrue(self.path.is_dir())

    def test_symlink_configuration_is_rejected_without_touching_target(self):
        target = self.workspace.parent / 'foreign.json'
        target.write_text('foreign')
        self.path.symlink_to(target)
        with self.assertRaisesRegex(ValueError, 'LINKED_PATH'):
            CONFIGURE.configure(self.workspace, apply=True)
        self.assertEqual(target.read_text(), 'foreign')

    def test_token_is_checked_by_metadata_only(self):
        original_open = Path.open

        def reject_token_read(path, *args, **kwargs):
            if path == self.token:
                raise AssertionError('credential contents were accessed')
            return original_open(path, *args, **kwargs)

        with mock.patch.object(Path, 'open', reject_token_read):
            result = CONFIGURE.configure(self.workspace, apply=True)
        self.assertFalse(result['credentials_read'])
        self.assertNotIn('private-test-value', json.dumps(result))
        self.assertNotIn(str(self.token), json.dumps(result))

    def test_missing_empty_or_oversized_token_blocks_without_configuration(self):
        for size in (None, 0, 8193):
            self.token.unlink(missing_ok=True)
            if size is not None:
                self.token.write_bytes(b'x' * size)
            with self.assertRaisesRegex(ValueError, 'EXISTING_TOKEN_FILE_REQUIRED'):
                CONFIGURE.configure(self.workspace, apply=True)
            self.assertFalse(self.path.exists())

    def test_token_symlink_is_rejected(self):
        foreign = self.workspace.parent / 'foreign-token'
        foreign.write_text('private')
        self.token.unlink()
        self.token.symlink_to(foreign)
        with self.assertRaisesRegex(ValueError, 'LINKED_PATH'):
            CONFIGURE.configure(self.workspace, apply=True)
        self.assertFalse(self.path.exists())

    def test_owner_guard_precedes_source_or_token_access(self):
        self.owner.side_effect = ValueError('BROWSER_OWNER_OR_HOST_MISMATCH')
        with self.assertRaisesRegex(ValueError, 'OWNER_OR_HOST_MISMATCH'):
            CONFIGURE.configure(self.workspace, apply=True)
        self.prepare.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_arbitrary_workspace_is_not_adopted(self):
        foreign = self.workspace.parent / 'foreign'
        with self.assertRaisesRegex(ValueError, 'BOUND_0N_PROJECT'):
            CONFIGURE.configure(foreign, apply=True)
        self.prepare.assert_not_called()
        self.assertFalse(foreign.exists())

    def test_plan_can_precede_known_browser_preparation_without_creating_workspace(self):
        self.workspace.rmdir()
        self.receipt['status'] = 'PLANNED'
        result = CONFIGURE.configure(self.workspace)
        self.assertEqual(result['status'], 'PLANNED')
        self.assertFalse(result['preparation_ready'])
        self.assertFalse(self.workspace.exists())

    def test_recognized_r8_2_upgrade_can_be_planned_but_not_applied_early(self):
        self.receipt['status'] = 'UPDATE_PREPARED_FROM_R8_2'
        self.assertEqual(CONFIGURE.configure(self.workspace)['status'], 'PLANNED')
        with self.assertRaisesRegex(ValueError, 'PREPARATION_REQUIRED'):
            CONFIGURE.configure(self.workspace, apply=True)
        self.assertFalse(self.path.exists())

    def test_unprepared_copy_cannot_receive_configuration(self):
        self.receipt['status'] = 'PLANNED'
        with self.assertRaisesRegex(ValueError, 'PREPARATION_REQUIRED'):
            CONFIGURE.configure(self.workspace, apply=True)
        self.assertFalse(self.path.exists())

    def test_invalid_preparation_propagates_without_configuration(self):
        self.prepare.side_effect = ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
        with self.assertRaisesRegex(ValueError, 'PREPARED_POINTER_CONFLICT'):
            CONFIGURE.configure(self.workspace, apply=True)
        self.assertFalse(self.path.exists())

    def test_unrecognized_profile_or_automatic_consumer_is_rejected(self):
        for key, invalid in (('profile_digest', 'f' * 64), ('main_sha256', 'e' * 64),
                             ('automatic_queue_dispatch', True), ('status', 'UNKNOWN')):
            original = self.receipt[key]
            self.receipt[key] = invalid
            with self.assertRaisesRegex(ValueError, 'PREPARATION_NOT_RECOGNIZED'):
                CONFIGURE.configure(self.workspace, apply=True)
            self.assertFalse(self.path.exists())
            self.receipt[key] = original

    def test_concurrent_matching_creation_is_noop_and_staged_file_is_removed(self):
        def create_matching(source, destination, **kwargs):
            self.write_expected()
            raise FileExistsError()

        with mock.patch.object(CONFIGURE.os, 'link', side_effect=create_matching):
            self.assertEqual(CONFIGURE.configure(self.workspace, apply=True)['status'], 'ALREADY_CONFIGURED')
        self.assertEqual(list(self.workspace.iterdir()), [self.path])

    def test_concurrent_custom_creation_survives(self):
        def create_custom(source, destination, **kwargs):
            self.path.write_text('concurrent custom configuration')
            raise FileExistsError()

        with mock.patch.object(CONFIGURE.os, 'link', side_effect=create_custom):
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                CONFIGURE.configure(self.workspace, apply=True)
        self.assertEqual(self.path.read_text(), 'concurrent custom configuration')
        self.assertEqual(list(self.workspace.iterdir()), [self.path])

    def test_publish_error_leaves_no_partial_configuration_or_temporary_file(self):
        with mock.patch.object(CONFIGURE.os, 'link', side_effect=OSError('publish failed')):
            with self.assertRaises(OSError):
                CONFIGURE.configure(self.workspace, apply=True)
        self.assertEqual(list(self.workspace.iterdir()), [])

    def test_cli_emits_one_json_and_does_not_expose_custom_content(self):
        self.path.write_text('private malformed configuration')
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = CONFIGURE.main(['--workspace', str(self.workspace), '--apply'])
        self.assertEqual(code, 2)
        result = json.loads(output.getvalue())
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertEqual(result['error'], 'BROWSER_CONFIGURATION_CONFLICT')
        self.assertNotIn('private', output.getvalue())


if __name__ == '__main__':
    unittest.main()
