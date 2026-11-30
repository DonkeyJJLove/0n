"""Synthetic owner profile and source closure; no browser or external endpoints."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import browser_source_capsule as capsule
from lion_studio import canonical_runtime, runtime_bootstrap
from lion_studio import studio_runtime_owner as owner_runtime
from lion_studio.studio_runtime_owner import StudioServiceSupervisor as ServiceSupervisor


def sha(data):
    return hashlib.sha256(data).hexdigest()


class BrowserSourceCapsuleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name).resolve()
        self.workspace = self.source / 'workspace'
        self.root = self.workspace / capsule.RELATIVE_ROOT
        self.files = {
            capsule.BUILDER: b'import json\nVALUE="SIBLING_IMPORT_OK"\nif __name__=="__main__": print(json.dumps({"status":VALUE}))\n',
            capsule.LAUNCHER: b'from build_scoped_browser_r16_5_1 import VALUE\nimport sys\nfrom pathlib import Path\nPath(sys.argv[1]).write_text(VALUE)\n',
            **{f'tools/browser_bridge/resource-{i}.cjs': b'fixture' for i in range(14)},
        }
        self.manifest = [{'path': path, 'sha256': sha(body)} for path, body in sorted(self.files.items())]
        self.files[capsule.CONFIGURE] = b'import json\nprint(json.dumps({"status":"ALREADY_CONFIGURED","preparation_ready":True}))\n'
        for path, data in self.files.items():
            dest = self.root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        data = json.dumps(self.manifest, sort_keys=True, separators=(',', ':')).encode('ascii')
        self.enterContext(patch.object(capsule, 'MANIFEST_SHA256', sha(data)))
        self.enterContext(patch.object(capsule, 'CONFIGURE_SHA256', sha(self.files[capsule.CONFIGURE])))
        exe = Path(sys.executable).resolve()
        self.signal = self.workspace / 'launcher-readback'
        self.profile = {'schema': runtime_bootstrap.SCHEMA, 'profile_id': 'moon-pr456-r16_9_1',
                        'owner_identity': runtime_bootstrap.current_identity(), 'enabled': True,
                        'autostart': {'enabled': True, 'service_ids': ['browser_bridge']},
                        'services': [{'id': 'browser_bridge', 'health_url': 'http://127.0.0.1:1/health',
                                      'start': {'kind': 'external_python', 'allowed_root': '${source_root}',
                                                'script': '${source_root}/' + capsule.LAUNCHER,
                                                'script_sha256': sha(self.files[capsule.LAUNCHER]),
                                                'interpreter': str(exe), 'interpreter_sha256': sha(exe.read_bytes()),
                                                'cwd': '${source_root}', 'arguments': [str(self.signal)],
                                                'source_manifest': list(reversed(self.manifest))}}]}
        self.enterContext(patch.object(canonical_runtime, '_template', return_value=deepcopy(self.profile)))

    def start(self, value=None):
        return owner_runtime.validate_profile(value or self.profile, self.workspace, self.source)['services'][0]['start']

    def test_release_profile_plan_and_real_launcher(self):
        original = (json.dumps(self.profile) + '\n').encode()
        profile_path = self.workspace / runtime_bootstrap.PROFILE_NAME
        profile_path.write_bytes(original)
        self.assertTrue(canonical_runtime.canonical_autostart_requested(self.workspace, self.source))
        with patch.object(canonical_runtime, '_browser_configuration', side_effect=AssertionError('direct helper chosen')):
            plan = canonical_runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(plan['status'], 'ALREADY_PREPARED', plan)
        self.assertEqual(profile_path.read_bytes(), original)
        owner = ServiceSupervisor(self.workspace, self.source)
        self.addCleanup(owner.close_owned_leases)
        start = self.start()
        self.assertEqual(owner_runtime.verify_start(start)['capsule_files'], 17)
        with patch.dict(os.environ, {'PYTHONPATH': str(self.workspace)}):
            (self.workspace / 'build_scoped_browser_r16_5_1.py').write_text('raise ValueError("UNEXPECTED_IMPORT")')
            # The guardian itself must ignore inherited Python startup hooks as well.
            guard_signal = self.workspace / 'guardian-import'
            (self.workspace / 'sitecustomize.py').write_text(
                'from pathlib import Path\nPath(' + repr(str(guard_signal)) + ').touch()')
            process = owner._launch(start)
            # The guardian closes its entire process group after its child exits.
            # The fixture's own readback is the portable evidence of success.
            process.wait(timeout=12)
            self.assertEqual(self.signal.read_text(), 'SIBLING_IMPORT_OK')
            self.assertFalse(guard_signal.exists())
        self.assertFalse(any(self.root.rglob('*.pyc')))

    def test_new_file_and_cached_bytecode_block_before_launch(self):
        start = self.start()
        owner = ServiceSupervisor(self.workspace, self.source)
        for extra in ('tools/pathlib.py', 'tools/browser_bridge/__pycache__'):
            path = self.root / extra
            if path.suffix:
                path.write_bytes(b'')
            else:
                path.mkdir()
            try:
                with patch('lion_studio.service_supervisor.subprocess.Popen') as popen:
                    with self.assertRaisesRegex(ValueError, 'UNEXPECTED_ENTRY'):
                        owner._launch(start)
                    popen.assert_not_called()
            finally:
                path.unlink() if path.is_file() else path.rmdir()

    def test_every_file_including_configuration_is_rechecked(self):
        for name in self.files:
            with self.subTest(name=name):
                start = self.start()
                path = self.root / name
                path.write_bytes(b'changed')
                try:
                    with self.assertRaisesRegex(ValueError, 'FILE_(?:PIN_)?CHANGED'):
                        owner_runtime.verify_start(start)
                    with patch.object(capsule.subprocess, 'run') as run:
                        with self.assertRaisesRegex(ValueError, 'CAPSULE_FILE_CHANGED'):
                            capsule.run_helper(self.root, self.manifest, capsule.CONFIGURE, self.workspace)
                        run.assert_not_called()
                finally:
                    path.write_bytes(self.files[name])

    def test_symlinked_dependency_and_changed_manifest_are_rejected(self):
        path = self.root / 'tools/browser_bridge/resource-0.cjs'
        target = self.source / 'relinked.cjs'
        path.rename(target)
        try:
            path.symlink_to(target)
        except OSError:
            self.skipTest('host does not permit a symlink')
        with self.assertRaisesRegex(ValueError, 'LINKED_PATH'):
            self.start()
        manifest = deepcopy(self.manifest)
        manifest[-1]['path'] = '../outside-root'
        with self.assertRaisesRegex(ValueError, 'CAPSULE_MANIFEST_CHANGED'):
            capsule.verify(self.root, manifest)

    def test_absent_capsule_and_custom_profile_use_original_root(self):
        for path, data in self.files.items():
            dest = self.source / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        custom = deepcopy(self.profile)
        custom['autostart']['enabled'] = False
        self.assertNotIn('browser_source_capsule', self.start(custom))
        self.root.rename(self.root.with_name('inactive'))
        self.assertNotIn('browser_source_capsule', self.start())
        (self.source / capsule.LAUNCHER).write_bytes(b'publicly normalized fixture')
        with self.assertRaisesRegex(ValueError, 'RUNTIME_FILE_PIN_CHANGED'):
            self.start()

    def test_cold_start_import_owners_match_existing_worker_manifests(self):
        # These released worker sources are themselves inputs to gateway and
        # local model manifests. Studio controller changes must stay outside.
        package = Path(runtime_bootstrap.__file__).parent
        for filename, digest in {
            'runtime_bootstrap.py': 'bbcdc5e81125c6691bbe8c0e291a38d8ce8460be513a847d11e2a34baa0be61c',
            'service_supervisor.py': 'afa6f73f982f95612d5dc7b775f54ef767a74af8677fe53248a3fc5f1d550d55',
        }.items():
            with self.subTest(filename=filename):
                self.assertEqual(sha((package / filename).read_bytes()), digest)

    def test_composed_router_and_bootstrap_share_all_three_verified_starts(self):
        from lion_studio.local_model_service import EXTENSION
        from lion_studio.routing_broker import RoutingBroker

        def service(name, port):
            script = self.source / (name + '.py')
            script.write_bytes(b'# synthetic service; never launched')
            record = deepcopy(self.profile['services'][0])
            record.update(id=name, health_url=f'http://127.0.0.1:{port}/health')
            record['start'].update(script=str(script), script_sha256=sha(script.read_bytes()), arguments=[],
                                   source_manifest=[{'path': script.name, 'sha256': sha(script.read_bytes())}])
            return record

        gateway, model = service('gateway', 2), service('local_model', 3)
        extension = deepcopy(self.profile)
        extension.update(profile_id='fixture-local-model', autostart={'enabled': False, 'service_ids': []},
                         services=[model])
        extension_file = self.source / EXTENSION
        extension_file.parent.mkdir(parents=True)
        extension_file.write_text(json.dumps(extension), encoding='utf-8')
        self.profile['services'].extend([gateway, {'id': model['id'], 'health_url': model['health_url']}])
        self.profile['autostart']['service_ids'] = ['gateway', 'browser_bridge']
        profile_path = self.workspace / runtime_bootstrap.PROFILE_NAME
        profile_path.write_text(json.dumps(self.profile), encoding='utf-8')
        with patch.object(canonical_runtime, '_template', return_value=deepcopy(self.profile)):
            plan = canonical_runtime.prepare_existing_stack(self.workspace, self.source, apply=False)
            self.assertEqual(plan['status'], 'PLANNED', plan)
            broker = RoutingBroker(self.workspace)
            broker.source_root = self.source
            with patch.object(ServiceSupervisor, '_health', return_value={'connected': False}):
                broker._services('status', {})
            owner = broker._supervisor_owner
            self.assertIsInstance(owner, ServiceSupervisor)
            services = {row['id']: row['start'] for row in owner._config()['services']}
            for name, row in services.items():
                with self.subTest(service=name):
                    result = owner_runtime.verify_start(row)
                    self.assertEqual(result['status'], 'VERIFIED')
                    self.assertEqual(result.get('capsule_files'), 17 if name == 'browser_bridge' else None)
            self.assertEqual(set(services), {'gateway', 'browser_bridge', 'local_model'})
            self.assertTrue(owner_runtime.local_autostart_requested(self.workspace, self.source))
            routed = []
            def dispatch(operation, arguments):
                routed.append((operation, arguments))
                return {'result': {'status': 'READY'}}
            readback = owner_runtime.run_bootstrap(self.workspace, self.source, dispatch)
            self.assertEqual(readback['status'], 'READY', readback)
            self.assertEqual(routed, [('services.ensure', {'service_ids': ['gateway', 'browser_bridge']})])
            expected_digest = sha(runtime_bootstrap._json(self.profile).encode())
            self.assertEqual(readback['profile_digest'], expected_digest)
            (self.source / 'gateway.py').write_bytes(b'# wrong')
            with self.assertRaisesRegex(ValueError, 'RUNTIME_FILE_PIN_CHANGED'):
                owner_runtime.verify_start(services['gateway'])
