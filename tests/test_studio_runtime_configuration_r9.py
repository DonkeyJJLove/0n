from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import runtime_bootstrap as bootstrap


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RuntimeConfigurationR9Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        self.workspace = self.root / 'not-created-workspace'
        script = self.source / 'service.py'
        script.write_text('print("test service only")\n', encoding='utf-8')
        interpreter = Path(sys.executable).resolve()
        self.profile = {'schema': bootstrap.SCHEMA, 'profile_id': 'r9-fixture',
            'owner_identity': bootstrap.current_identity(), 'host_name': socket.gethostname(),
            'enabled': True, 'autostart': {'enabled': False, 'service_ids': ['gateway']},
            'services': [{'id': 'gateway', 'health_url': 'http://127.0.0.1:1/health',
                'start': {'kind': 'external_python', 'allowed_root': '${source_root}',
                    'script': '${source_root}/service.py', 'script_sha256': sha(script),
                    'interpreter': str(interpreter), 'interpreter_sha256': sha(interpreter),
                    'source_manifest': [{'path': 'service.py', 'sha256': sha(script)}]}}]}

    def install_predecessor(self):
        previous = deepcopy(self.profile)
        previous['profile_id'] = 'r8-2-fixture'
        file = self.source / 'configs/runtime-services.moon-r8_2.json'
        file.parent.mkdir()
        file.write_text(json.dumps(previous), encoding='utf-8')
        bootstrap.configure_runtime(previous, self.workspace, self.source)
        pin = patch.object(bootstrap, 'KNOWN_PREDECESSOR', (file.relative_to(self.source).as_posix(), sha(file)))
        pin.start()
        self.addCleanup(pin.stop)
        return previous

    def test_readonly_plan_creates_nothing_and_still_checks_source_bytes(self):
        result = bootstrap.configure_runtime(self.profile, self.workspace, self.source, plan_only=True)
        self.assertEqual(result['status'], 'PLANNED')
        self.assertEqual(result['runtime_effect'], 'NONE')
        self.assertFalse(self.workspace.exists())
        (self.source / 'service.py').write_text('changed\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'FILE_PIN_CHANGED'):
            bootstrap.configure_runtime(self.profile, self.workspace, self.source, plan_only=True)
        self.assertFalse(self.workspace.exists())

    def test_verified_predecessor_plan_and_upgrade_keep_exact_backup_and_repeat_zero(self):
        self.install_predecessor()
        destination = self.workspace / bootstrap.PROFILE_NAME
        before = destination.read_bytes()
        files = {p.relative_to(self.workspace).as_posix(): p.read_bytes() for p in self.workspace.rglob('*') if p.is_file()}
        plan = bootstrap.configure_runtime(self.profile, self.workspace, self.source, plan_only=True, upgrade_known=True)
        self.assertEqual(plan['status'], 'UPGRADE_KNOWN_PLANNED')
        self.assertEqual(files, {p.relative_to(self.workspace).as_posix(): p.read_bytes() for p in self.workspace.rglob('*') if p.is_file()})
        result = bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True)
        self.assertEqual(result['status'], 'UPGRADED_KNOWN_PROFILE')
        self.assertEqual(Path(result['backup']).read_bytes(), before)
        self.assertEqual(json.loads(destination.read_text())['profile_id'], 'r9-fixture')
        self.assertEqual(bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True)['status'], 'ALREADY_CONFIGURED')
        self.assertEqual(len(list(self.workspace.glob('runtime-services.pre-r9.*.json'))), 1)

    def test_custom_setting_is_a_conflict_even_with_known_upgrade(self):
        previous = self.install_predecessor()
        previous['autostart']['enabled'] = True
        destination = self.workspace / bootstrap.PROFILE_NAME
        destination.write_text(json.dumps(previous))
        before = destination.read_bytes()
        with self.assertRaisesRegex(ValueError, 'ALREADY_EXISTS'):
            bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True, plan_only=True)
        self.assertEqual(destination.read_bytes(), before)
        self.assertFalse(list(self.workspace.glob('runtime-services.pre-r9.*.json')))

    def test_old_template_tampering_is_not_recognized(self):
        self.install_predecessor()
        file = self.source / 'configs/runtime-services.moon-r8_2.json'
        file.write_text(file.read_text() + '\n')
        with self.assertRaisesRegex(ValueError, 'ALREADY_EXISTS'):
            bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True)

    def test_owner_refusal_precedes_planned_external_source_reads(self):
        profile = deepcopy(self.profile)
        profile['owner_identity'] = {'kind': 'WINDOWS_SID', 'id': 'S-1-5-18'}
        with patch.object(bootstrap, '_path', side_effect=AssertionError('external reads prohibited')):
            with self.assertRaises(bootstrap.RuntimeOwnerMismatch):
                bootstrap.configure_runtime(profile, self.workspace, self.source, plan_only=True, upgrade_known=True)
        self.assertFalse(self.workspace.exists())


if __name__ == '__main__':
    unittest.main()
