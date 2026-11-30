"""Only exact old browser bindings may migrate; concurrent edits survive."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('browser_configuration_r93_tests', ROOT / 'tools/configure_browser_bridge.py')
CONFIGURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CONFIGURE)


class BrowserConfigurationMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        # Windows may spell TEMP differently from its canonical filesystem name;
        # binding JSON deliberately stores the canonical token path.
        root = Path(self.temp.name).resolve()
        self.workspace = root / 'workspace'
        self.workspace.mkdir()
        self.token = root / 'existing-token'
        self.token.write_text('never-read-this-private-token')
        self.receipt = {'profile_digest': CONFIGURE.EXPECTED_PROFILE,
                        'main_sha256': CONFIGURE.EXPECTED_MAIN,
                        'automatic_queue_dispatch': False, 'status': 'ALREADY_PREPARED'}
        self.patchers = [mock.patch.object(CONFIGURE.preparation, 'owner_guard'),
                         mock.patch.object(CONFIGURE.preparation, 'EXPECTED_WORKSPACE', self.workspace),
                         mock.patch.object(CONFIGURE.preparation, 'prepare', return_value=self.receipt),
                         mock.patch.object(CONFIGURE, 'TOKEN_FILE', self.token)]
        for patcher in self.patchers:
            patcher.start()
        self.old = json.dumps(self.expected(old=True), indent=3).replace('\n', '\r\n').encode() + b'\r\n'
        self.path.write_bytes(self.old)

    def tearDown(self):
        for patcher in reversed(self.patchers):
            patcher.stop()
        self.temp.cleanup()

    @property
    def path(self):
        return self.workspace / 'browser_bridge.json'

    def expected(self, old=False):
        return {'schema': CONFIGURE.CONFIG_SCHEMA, 'url': CONFIGURE.ORIGIN,
                'token_file': str(self.token),
                'profile_sha256': CONFIGURE.PREVIOUS_MAIN if old else CONFIGURE.EXPECTED_MAIN}

    def configure(self, apply=False):
        return CONFIGURE.configure(self.workspace, apply=apply, upgrade_known=True)

    def assert_no_staged_files(self):
        self.assertFalse(list(self.workspace.glob('.browser-bridge-*')))

    def test_known_binding_requires_explicit_migration_flag(self):
        for apply in (False, True):
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                CONFIGURE.configure(self.workspace, apply=apply)
            self.assertEqual(self.path.read_bytes(), self.old)
        self.assertEqual(list(self.workspace.iterdir()), [self.path])

    def test_plan_is_readonly_and_names_exact_backup(self):
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        result = self.configure()
        self.assertEqual(result['status'], 'UPGRADE_KNOWN_PLANNED')
        self.assertEqual(result['previous_profile_sha256'], CONFIGURE.PREVIOUS_MAIN)
        self.assertEqual(result['previous_configuration_sha256'], hashlib.sha256(self.old).hexdigest())
        self.assertFalse(Path(result['backup_path']).exists())
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)
        self.assertEqual(list(self.workspace.iterdir()), [self.path])

    def test_apply_preserves_exact_old_bytes_and_repeat_is_noop(self):
        result = self.configure(apply=True)
        self.assertEqual(result['status'], 'UPGRADED_KNOWN_PROFILE')
        self.assertEqual(Path(result['backup_path']).read_bytes(), self.old)
        self.assertEqual(json.loads(self.path.read_text()), self.expected())
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.workspace.iterdir()}
        with mock.patch.object(CONFIGURE.tempfile, 'mkstemp', side_effect=AssertionError('not idempotent')):
            self.assertEqual(self.configure(apply=True)['status'], 'ALREADY_CONFIGURED')
        self.assertEqual({p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.workspace.iterdir()}, before)
        self.assert_no_staged_files()

    def test_old_extra_fields_wrong_origin_token_and_unknown_hash_are_conflicts(self):
        cases = ({**self.expected(old=True), 'extra': True},
                 {**self.expected(old=True), 'schema': 'other'},
                 {**self.expected(old=True), 'url': 'http://127.0.0.1:9999'},
                 {**self.expected(old=True), 'token_file': 'another-token'},
                 {**self.expected(old=True), 'profile_sha256': 'f' * 64})
        for value in cases:
            raw = json.dumps(value).encode()
            self.path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                self.configure(apply=True)
            self.assertEqual(self.path.read_bytes(), raw)
            self.assertEqual(list(self.workspace.iterdir()), [self.path])

    def test_previous_browser_copy_can_be_planned_but_not_applied(self):
        self.receipt['status'] = 'UPDATE_PREPARED_FROM_R9'
        self.assertEqual(self.configure()['status'], 'UPGRADE_KNOWN_PLANNED')
        with self.assertRaisesRegex(ValueError, 'PREPARATION_REQUIRED'):
            self.configure(apply=True)
        self.assertEqual(self.path.read_bytes(), self.old)

    def test_backup_conflict_is_detected_during_readonly_plan(self):
        backup = self.workspace / ('browser_bridge.pre-r9_3.' + hashlib.sha256(self.old).hexdigest() + '.json')
        backup.write_bytes(b'custom backup contents')
        for apply in (False, True):
            with self.assertRaisesRegex(ValueError, 'BACKUP_CONFLICT'):
                self.configure(apply=apply)
            self.assertEqual(backup.read_bytes(), b'custom backup contents')
            self.assertEqual(self.path.read_bytes(), self.old)
        self.assert_no_staged_files()

    def test_custom_edit_in_capture_gap_is_restored(self):
        replace = os.replace
        custom = b'concurrent custom malformed configuration'
        def edit_before_capture(source, destination):
            self.path.write_bytes(custom)
            return replace(source, destination)
        with mock.patch.object(CONFIGURE.os, 'replace', side_effect=edit_before_capture):
            with self.assertRaisesRegex(ValueError, 'CONCURRENT_CHANGE'):
                self.configure(apply=True)
        self.assertEqual(self.path.read_bytes(), custom)
        self.assert_no_staged_files()
        backups = list(self.workspace.glob('browser_bridge.pre-r9_3.*.json'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), self.old)

    def test_custom_creation_after_capture_is_never_overwritten(self):
        link = os.link
        custom = b'custom edit between capture and publication'
        def publish(source, destination, **kwargs):
            if destination == self.path:
                self.path.write_bytes(custom)
                raise FileExistsError()
            return link(source, destination, **kwargs)
        with mock.patch.object(CONFIGURE.os, 'link', side_effect=publish):
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                self.configure(apply=True)
        self.assertEqual(self.path.read_bytes(), custom)
        self.assert_no_staged_files()

    def test_same_upgrade_published_concurrently_is_accepted(self):
        link = os.link
        def publish(source, destination, **kwargs):
            if destination == self.path:
                self.path.write_text(json.dumps(self.expected()))
                raise FileExistsError()
            return link(source, destination, **kwargs)
        with mock.patch.object(CONFIGURE.os, 'link', side_effect=publish):
            self.assertEqual(self.configure(apply=True)['status'], 'UPGRADED_KNOWN_PROFILE')
        self.assertEqual(json.loads(self.path.read_text()), self.expected())
        self.assert_no_staged_files()

    def test_failed_publication_restores_original_without_overwrite(self):
        link = os.link
        attempts = 0
        def fail_once(source, destination, **kwargs):
            nonlocal attempts
            if destination == self.path:
                attempts += 1
                if attempts == 1:
                    raise OSError('injected publish failure')
            return link(source, destination, **kwargs)
        with mock.patch.object(CONFIGURE.os, 'link', side_effect=fail_once):
            with self.assertRaises(OSError):
                self.configure(apply=True)
        self.assertEqual(self.path.read_bytes(), self.old)
        self.assert_no_staged_files()

    def test_postpublish_concurrent_edit_survives_pointer_verification(self):
        link = os.link
        custom = b'concurrent custom edit after publish'
        def publish_then_edit(source, destination, **kwargs):
            answer = link(source, destination, **kwargs)
            if destination == self.path:
                self.path.write_bytes(custom)
            return answer
        with mock.patch.object(CONFIGURE.os, 'link', side_effect=publish_then_edit):
            with self.assertRaisesRegex(ValueError, 'CONFIGURATION_CONFLICT'):
                self.configure(apply=True)
        self.assertEqual(self.path.read_bytes(), custom)
        self.assert_no_staged_files()

    def test_cli_upgrade_flag_emits_one_json_without_reading_credentials(self):
        original = Path.open
        def block_token(path, *args, **kwargs):
            if path == self.token:
                raise AssertionError('credential contents read')
            return original(path, *args, **kwargs)
        output = io.StringIO()
        with mock.patch.object(Path, 'open', block_token), contextlib.redirect_stdout(output):
            code = CONFIGURE.main(['--workspace', str(self.workspace), '--upgrade-known', '--apply'])
        self.assertEqual(code, 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result['status'], 'UPGRADED_KNOWN_PROFILE')
        self.assertFalse(result['credentials_read'])
        self.assertNotIn('never-read-this-private-token', output.getvalue())


if __name__ == '__main__':
    unittest.main()
