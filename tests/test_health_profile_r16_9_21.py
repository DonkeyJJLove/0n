"""Validate the complete released profile through its real configuration owners.

Only host bindings are projected to the isolated test owner, credential fixture
and owned interpreter. Service definitions, all predicates, source manifests and
dependency graph come from the exact pinned release template. No launcher,
credential access, model call or live SaaS request is involved.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import canonical_runtime, runtime_bootstrap
from lion_studio.health_predicate import MAX_HEALTH_FIELDS, valid_health_predicate
from lion_studio.service_supervisor import ServiceSupervisor

ROOT = Path(__file__).resolve().parents[1]


class FullRuntimeProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.interpreter = self.workspace / ('python.exe' if sys.platform == 'win32' else 'python3')
        self.interpreter.write_bytes(Path(sys.executable).resolve().read_bytes())
        self.interpreter.chmod(0o700)
        self.own_fixture(self.interpreter)
        self.credentials = self.workspace / 'credentials'
        self.credentials.mkdir()
        (self.credentials / 'fixture-key').write_text('fixture-not-read-by-configuration')
        self.profile = self.project(canonical_runtime._template(ROOT))

    def own_fixture(self, path):
        """SYSTEM's inherited Administrators owner is not its token SID.

        Assign only this isolated fixture to its actual process owner. The
        production owner check remains enabled and is never mocked.
        """
        self.assertTrue(path.resolve().is_relative_to(self.workspace.resolve()))
        if sys.platform != 'win32':
            return
        import ctypes
        from ctypes import wintypes
        advapi = ctypes.WinDLL('advapi32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        advapi.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
        advapi.SetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        sid = ctypes.c_void_p()
        self.assertTrue(advapi.ConvertStringSidToSidW(runtime_bootstrap.current_identity()['id'], ctypes.byref(sid)))
        try:
            self.assertEqual(advapi.SetNamedSecurityInfoW(str(path), 1, 1, sid, None, None, None), 0)
        finally:
            kernel.LocalFree(sid)

    def project(self, profile):
        value = deepcopy(profile)
        value['owner_identity'] = runtime_bootstrap.current_identity()
        value['host_name'] = socket.gethostname()
        for service in value['services']:
            if service.get('credential_root'):
                service['credential_root'] = str(self.credentials)
                service['token_file'] = str(self.credentials / 'fixture-key')
            if service.get('start', {}).get('kind') == 'external_python':
                service['start']['interpreter'] = str(self.interpreter)
        return value

    def test_complete_template_configures_loads_and_rechecks_every_start_manifest(self):
        expected = self.profile['services'][-1]['health_equals']
        self.assertEqual(len(expected), 9)
        self.assertEqual(expected['readiness_revision'], 'EXACT_CONVERSATION_READINESS_V1')
        before = sorted(p.name for p in self.workspace.iterdir())
        with patch('subprocess.Popen', side_effect=AssertionError('Configuration must not launch')):
            plan = runtime_bootstrap.configure_runtime(self.profile, self.workspace, ROOT, plan_only=True)
            self.assertEqual(plan['status'], 'PLANNED')
            self.assertEqual(sorted(p.name for p in self.workspace.iterdir()), before)
            self.assertEqual(runtime_bootstrap.configure_runtime(self.profile, self.workspace, ROOT)['status'], 'CONFIGURED')
            self.own_fixture(self.workspace / 'runtime-services.json')
            configured = runtime_bootstrap.load_runtime_profile(self.workspace, ROOT)
            self.assertEqual(configured['services'][-1]['health_equals'], expected)
            for service in configured['services']:
                runtime_bootstrap.verify_start(service.get('start', {}))
            self.assertEqual(runtime_bootstrap.configure_runtime(self.profile, self.workspace, ROOT)['status'], 'ALREADY_CONFIGURED')

    def test_actual_r19_and_r20_predecessors_migrate_without_losing_any_predicate(self):
        for relative in ['configs/runtime-services.moon-r16_7_8.pre-r16_9_20.json',
                         'configs/runtime-services.moon-r16_7_8.pre-r16_9_21.json']:
            with self.subTest(relative=relative), tempfile.TemporaryDirectory(dir=self.workspace) as folder:
                workspace = Path(folder)
                old = self.project(json.loads((ROOT / relative).read_bytes()))
                old = runtime_bootstrap._captured_profile(old, workspace, ROOT)
                original = (json.dumps(old, ensure_ascii=False) + '\n').encode()
                path = workspace / 'runtime-services.json'
                path.write_bytes(original)
                self.own_fixture(path)
                # Apply the same isolated host projection when the real owner
                # compares immutable predecessor templates. Validation stays real.
                capture = runtime_bootstrap._captured_profile
                def projected(value, ws, source):
                    return capture(self.project(value), ws, source)
                with patch.object(runtime_bootstrap, '_captured_profile', side_effect=projected):
                    plan = runtime_bootstrap.configure_runtime(self.profile, workspace, ROOT, upgrade_known=True, plan_only=True)
                    self.assertEqual(plan['status'], 'UPGRADE_KNOWN_PLANNED')
                    self.assertEqual(path.read_bytes(), original)
                    result = runtime_bootstrap.configure_runtime(self.profile, workspace, ROOT, upgrade_known=True)
                    self.assertEqual(result['status'], 'UPGRADED_KNOWN_PROFILE')
                    self.own_fixture(path)
                    self.assertEqual(Path(result['backup']).read_bytes(), original)
                    self.assertEqual(runtime_bootstrap.configure_runtime(self.profile, workspace, ROOT, upgrade_known=True)['status'], 'ALREADY_CONFIGURED')
                actual = runtime_bootstrap.load_runtime_profile(workspace, ROOT)
                self.assertEqual(actual['services'][-1]['health_equals'], self.profile['services'][-1]['health_equals'])

    def test_both_configuration_owners_enforce_same_bounded_primitive_contract(self):
        self.assertEqual(MAX_HEALTH_FIELDS, 32)
        self.assertFalse(valid_health_predicate({1: 'value'}))
        bad = [{}, [], 'ready', {'nested': {}}, {'float': 1.5}, {'none': None},
               {str(i): True for i in range(MAX_HEALTH_FIELDS + 1)}]
        good = [None, {'status': 'READY'}, {str(i): i for i in range(MAX_HEALTH_FIELDS)}]
        supervisor = ServiceSupervisor(self.workspace, ROOT)
        for predicate in good + bad:
            with self.subTest(predicate=repr(predicate)[:120]):
                value = deepcopy(self.profile)
                value['services'][-1]['health_equals'] = predicate
                legacy = {'schema': 'lion.studio-services/v1', 'services': [{
                    'id': 'browser_bridge', 'health_url': 'http://127.0.0.1:1/health', 'health_equals': predicate}]}
                (self.workspace / 'services.json').write_text(json.dumps(legacy))
                if predicate in bad:
                    with self.assertRaisesRegex(ValueError, 'RUNTIME_HEALTH_PREDICATE_INVALID'):
                        runtime_bootstrap.configure_runtime(value, self.workspace, ROOT, plan_only=True)
                    with self.assertRaisesRegex(ValueError, 'SERVICES_HEALTH_PREDICATE_INVALID'):
                        supervisor._config()
                else:
                    runtime_bootstrap.configure_runtime(value, self.workspace, ROOT, plan_only=True)
                    supervisor._config()

    def test_health_still_requires_all_nine_values_and_current_readiness_revision(self):
        expected = self.profile['services'][-1]['health_equals']
        supervisor = ServiceSupervisor(self.workspace, ROOT)
        class Response:
            def __init__(self, value): self.value = value
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, size): return json.dumps(self.value).encode()
        for key in [None, *expected]:
            observed = deepcopy(expected)
            if key is not None:
                observed.pop(key)
            with self.subTest(missing=key), patch('lion_studio.service_supervisor.build_opener') as opener:
                opener.return_value.open.return_value = Response(observed)
                actual = supervisor._health({'health_url': 'http://127.0.0.1:1/health', 'health_equals': expected})
                self.assertEqual(actual['connected'], key is None)
        observed = {**expected, 'readiness_revision': 'FOREIGN_REVISION'}
        with patch('lion_studio.service_supervisor.build_opener') as opener:
            opener.return_value.open.return_value = Response(observed)
            self.assertFalse(supervisor._health({'health_url': 'http://127.0.0.1:1/health', 'health_equals': expected})['connected'])

    def test_source_pin_drift_and_custom_profile_still_block_migration(self):
        changed = deepcopy(self.profile)
        changed['services'][-1]['start']['source_manifest'][0]['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'RUNTIME_IMPORT_MANIFEST_CHANGED'):
            runtime_bootstrap.configure_runtime(changed, self.workspace, ROOT, plan_only=True)
        runtime_bootstrap.configure_runtime(self.profile, self.workspace, ROOT)
        self.own_fixture(self.workspace / 'runtime-services.json')
        changed = deepcopy(self.profile)
        changed['services'][-1]['health_equals']['readiness_revision'] = 'CUSTOM'
        capture = runtime_bootstrap._captured_profile
        with patch.object(runtime_bootstrap, '_captured_profile',
                side_effect=lambda value, ws, root: capture(self.project(value), ws, root)), \
                self.assertRaisesRegex(ValueError, 'RUNTIME_PROFILE_ALREADY_EXISTS'):
            runtime_bootstrap.configure_runtime(changed, self.workspace, ROOT, upgrade_known=True)


class ProviderBlockedReviewTests(unittest.TestCase):
    from test_unsent_review_r16_9_20 import UnsentReviewFlowTests as _harness
    for _name in ['setUp', 'base_setup', 'invoke', 'local', 'provider', 'wait_for', 'finish_jobs',
                  'worker_plan', 'route_invocations', 'read_until', 'parent', 'body', 'child',
                  'explicit_start', 'assert_parent_unchanged', 'stopped_parent']:
        locals()[_name] = getattr(_harness, _name)
    del _name, _harness

    def test_health_profile_block_can_resume_same_program_without_worker_or_duplicate_review(self):
        parent = self.stopped_parent()
        child = self.child(parent, 'health-blocked-review')
        ready = self.service.ensure_provider
        self.service.ensure_provider = lambda: (_ for _ in ()).throw(ValueError(
            'CANONICAL_CONNECTION_BLOCKED: RUNTIME_HEALTH_PREDICATE_INVALID'))
        blocked = self.explicit_start(child)
        self.assertEqual(blocked['state'], 'ADMITTED')
        self.assertIn('VERIFICATION_CONTINUATION_PROVIDER_BLOCKED', blocked['reason'])
        saved = deepcopy(self.service._load(child['id'])['payload'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)
        self.service.ensure_provider = ready
        self.explicit_start(blocked)
        result = self.read_until(child['id'], {'CHANGES_APPLIED', 'NEEDS_VERIFICATION', 'REJECTED', 'WORKER_FAILED'})
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        final = self.service._load(child['id'])['payload']
        for field in ['id', 'program', 'operator_activation', 'deadline_unix', 'candidate_changes', 'verification_checked']:
            self.assertEqual(final[field], saved[field], field)
        self.assertEqual(self.http_model_calls, [])
        sent = self.owner.count('runtime.conversations.chat')
        self.explicit_start(result)
        self.assertEqual(self.owner.count('runtime.conversations.chat'), sent)
        self.assert_parent_unchanged()


if __name__ == '__main__':
    unittest.main()
