import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / 'tools/browser_bridge'
sys.path.insert(0, str(TOOLS))
import build_scoped_browser as builder
import launch_scoped_browser as launcher


class BrowserPreflightTests(unittest.TestCase):
    def test_native_http_dispatch_and_layer7_session_contracts(self):
        result = subprocess.run(['node', '--test', str(TOOLS / 'test_scoped_dispatch.cjs'), str(TOOLS / 'test_session_control.cjs')],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_launcher_preflight_clears_gui_mode_and_accepts_only_typed_readonly_success(self):
        report = {'schema': 'lion.browser-startup-preflight/v1', 'status': 'READY', 'sqlite': 'PASS',
                  'external_dependencies_required': [], 'profile_opened': False}
        completed = subprocess.CompletedProcess([], 0, json.dumps(report) + '\n', '')
        with mock.patch.object(launcher.subprocess, 'run', return_value=completed) as run:
            self.assertEqual(launcher.preflight(Path('/electron'), Path('/copy'), {'VALUE': 'kept'}), report)
        arguments = run.call_args
        self.assertEqual(arguments.kwargs['env']['ELECTRON_RUN_AS_NODE'], '1')
        self.assertEqual(arguments.kwargs['env']['VALUE'], 'kept')
        self.assertEqual(arguments.kwargs['stdin'], subprocess.DEVNULL)
        self.assertTrue(arguments.kwargs['capture_output'])
        self.assertEqual(arguments.kwargs['timeout'], 25)
        self.assertEqual(arguments.args[0], ['/electron', '/copy/src/startup-preflight.cjs'])
        for change in ({'status': 'UNKNOWN'}, {'sqlite': 'UNKNOWN'}, {'external_dependencies_required': ['express']}, {'profile_opened': True}):
            bad = subprocess.CompletedProcess([], 0, json.dumps({**report, **change}), '')
            with mock.patch.object(launcher.subprocess, 'run', return_value=bad), self.assertRaisesRegex(ValueError, 'NO_GUI_STARTED'):
                launcher.preflight(Path('/electron'), Path('/copy'), {})

    def test_timeout_or_unparseable_runtime_is_not_a_success(self):
        with mock.patch.object(launcher.subprocess, 'run', side_effect=subprocess.TimeoutExpired([], 25)), self.assertRaisesRegex(ValueError, 'TIMEOUT_NO_GUI'):
            launcher.preflight(Path('/electron'), Path('/copy'), {})
        with mock.patch.object(launcher.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, 'private module stack', 'private content')), self.assertRaisesRegex(ValueError, 'PREFLIGHT_RUNTIME_NOT_AVAILABLE'):
            launcher.preflight(Path('/electron'), Path('/copy'), {})

    def test_actual_node_preflight_catches_missing_external_before_any_app(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            script = directory / 'startup-preflight.cjs'
            script.write_bytes((TOOLS / script.name).read_bytes())
            (directory / 'bad.cjs').write_text("require('express');", encoding='utf-8')
            result = subprocess.run(['node', str(script)], capture_output=True, text=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)['error'], 'PREFLIGHT_EXTERNAL_DEPENDENCY_REJECTED')
            self.assertFalse(json.loads(result.stdout)['profile_opened'])

    def test_actual_node_preflight_loads_sqlite_without_node_path_or_node_modules(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            script = directory / 'startup-preflight.cjs'
            script.write_bytes((TOOLS / script.name).read_bytes())
            (directory / 'data.cjs').write_text("module.exports=require('node:crypto').createHash;", encoding='utf-8')
            result = subprocess.run(['node', str(script)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['sqlite'], 'PASS')
            self.assertEqual(report['external_dependencies_required'], [])
            self.assertEqual(report['loaded_modules'], ['data.cjs'])


class PreparedMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name) / 'workspace'
        self.source = Path(self.temp.name) / 'source'
        self.source.mkdir()
        self.files = {f'fixture/{i}.txt': str(i).encode() for i in range(38)}
        self.files['src/main.cjs'] = b'old immutable main'
        hashes = {name: builder.sha(data) for name, data in self.files.items()}
        self.pin = builder.PIN_SHA
        self.digest = builder.sha(builder.canonical({'schema': builder.SCHEMA, 'source_pin_sha256': self.pin, 'files': hashes, 'electron_sha256': builder.ELECTRON_SHA}).encode())
        self.target = self.workspace / 'runtime/browser_bridge' / self.digest[:24] / 'browser_broker'
        for name, data in self.files.items():
            destination = self.target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        self.receipt = {'schema': builder.SCHEMA, 'profile_digest': self.digest, 'main_sha256': hashes['src/main.cjs'],
                        'source_pin_sha256': self.pin, 'source_root': str(self.source.resolve()), 'electron_sha256': builder.ELECTRON_SHA,
                        'copy_root': str(self.target), 'file_count': 39, 'files': hashes, 'automatic_queue_dispatch': False}
        self.pointer = self.workspace / 'runtime/browser_bridge/prepared.json'
        self.pointer.write_text(json.dumps(self.receipt), encoding='utf-8')
        self.patchers = [mock.patch.object(builder, 'EXPECTED_SOURCE', self.source), mock.patch.object(builder, 'PREDECESSOR_PROFILE', self.digest),
                         mock.patch.object(builder, 'PREDECESSOR_MAIN', hashes['src/main.cjs']), mock.patch.object(builder, 'owner_guard'),
                         mock.patch.object(builder, 'EXPECTED_WORKSPACE', self.workspace), mock.patch.object(builder, 'control_port_open', return_value=False)]
        for patcher in self.patchers: patcher.start()
        self.new_files = {'src/main.cjs': b'new main'}
        self.new_target = self.workspace / 'runtime/browser_bridge/new/browser_broker'
        self.new_receipt = {'files': {'src/main.cjs': builder.sha(b'new main')}, 'copy_root': str(self.new_target), 'profile_digest': 'new-profile'}

    def tearDown(self):
        for patcher in reversed(self.patchers): patcher.stop()
        self.temp.cleanup()

    def test_known_predecessor_plan_readonly_then_atomic_migration_keeps_old_copy(self):
        before = self.pointer.read_bytes()
        with mock.patch.object(builder, 'desired', return_value=(self.new_target, self.new_files, self.new_receipt)):
            plan = builder.prepare(self.workspace)
            self.assertEqual(plan['status'], 'UPDATE_PREPARED_FROM_R8_2')
            self.assertEqual(self.pointer.read_bytes(), before)
            self.assertFalse(self.new_target.exists())
            result = builder.prepare(self.workspace, True)
            self.assertEqual(result['status'], 'UPDATED_PREPARED_FROM_R8_2')
            self.assertEqual(json.loads(self.pointer.read_text()), self.new_receipt)
            builder.verify_copy(self.target, self.receipt['files'])
            self.assertEqual(builder.prepare(self.workspace, True)['status'], 'ALREADY_PREPARED')

    def test_known_predecessor_byte_drift_or_unknown_pointer_blocks(self):
        (self.target / 'src/main.cjs').write_bytes(b'local modifications')
        with self.assertRaisesRegex(ValueError, 'COPY_DRIFT'):
            builder.predecessor(self.pointer, self.new_receipt, self.workspace)
        (self.target / 'src/main.cjs').write_bytes(self.files['src/main.cjs'])
        self.receipt['profile_digest'] = 'unknown'
        self.pointer.write_text(json.dumps(self.receipt))
        with self.assertRaisesRegex(ValueError, 'POINTER_CONFLICT'):
            builder.predecessor(self.pointer, self.new_receipt, self.workspace)

    def test_live_previous_listener_blocks_before_pointer_or_new_copy_write(self):
        before = self.pointer.read_bytes()
        with mock.patch.object(builder, 'desired', return_value=(self.new_target, self.new_files, self.new_receipt)), mock.patch.object(builder, 'control_port_open', return_value=True):
            with self.assertRaisesRegex(ValueError, 'PREVIOUS_BRIDGE_STILL_RUNNING_CLOSE_OWN_WINDOW'):
                builder.prepare(self.workspace, True)
        self.assertEqual(self.pointer.read_bytes(), before)
        self.assertFalse(self.new_target.exists())

    def test_mid_apply_pointer_change_is_not_overwritten(self):
        real_verify = builder.verify_copy
        def verify(target, files):
            real_verify(target, files)
            if target.name == 'browser_broker' and target.parent.name.startswith('.prepare-'):
                self.pointer.write_text('{"foreign":"operator change"}', encoding='utf-8')
        with mock.patch.object(builder, 'desired', return_value=(self.new_target, self.new_files, self.new_receipt)), mock.patch.object(builder, 'verify_copy', side_effect=verify):
            with self.assertRaisesRegex(ValueError, 'POINTER_CONFLICT'):
                builder.prepare(self.workspace, True)
        self.assertEqual(json.loads(self.pointer.read_text()), {'foreign': 'operator change'})
        builder.verify_copy(self.target, self.receipt['files'])


if __name__ == '__main__':
    unittest.main()
