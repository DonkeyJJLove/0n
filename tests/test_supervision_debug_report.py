from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lion_studio.debug_report import collect


class DebugQualificationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.server = SimpleNamespace(
            admission=Mock(), self_workspace=SimpleNamespace(root=root), store=SimpleNamespace(workspace=root),
            diagnostics=Mock(), canonical_status=Mock(return_value={}),
            _canonical_start_state={}, _canonical_login_state={})
        self.run = {'run_id': 'boot', 'state': 'BLOCKED', 'error_code': 'SUPERVISION_REQUIRED_COMPONENTS',
                    'components': [{'id': 'local', 'status': 'FAIL'}, {'id': 'saas_e2e', 'status': 'PASS',
                                    'evidence': {'request_id': 'startup-saas-24', 'challenge_matched': True,
                                                 'transport_state': 'DELIVERED', 'answer': 'private'}}],
                    'analysis': {'status': 'UNKNOWN'}}
        self.server.admission.snapshot.return_value = self.run
        self.server.diagnostics.status.return_value = {}
        self.server.diagnostics.events.return_value = {'items': []}

    def report(self):
        with patch('lion_studio.canonical_runtime._template', side_effect=ValueError()):
            return collect(self.server, 'test')

    def test_scoped_delivery_independent_of_global_gate_and_report_acquisition(self):
        report = self.report()
        self.assertEqual('BLOCKED', report['supervision']['state'])
        self.assertTrue(report['supervision']['saas_e2e']['challenge_verified'])
        self.assertEqual('SCOPED_DELIVERY_VERIFIED', report['live_saas_roundtrip'])
        self.assertFalse(report['external_send_performed'])
        self.assertEqual(report['external_send_scope'], 'THIS_REPORT_COLLECTION')
        self.assertNotIn('private', repr(report))

    def test_missing_current_receipt_does_not_elevate_ready_or_old_observation(self):
        self.run['components'][-1]['evidence'].pop('challenge_matched')
        self.run['state'] = 'READY'
        self.assertEqual(self.report()['live_saas_roundtrip'], 'NOT_VERIFIED')
        self.run['components'][-1]['evidence']['challenge_matched'] = True
        self.run['run_id'] = None
        self.assertEqual(self.report()['live_saas_roundtrip'], 'NOT_VERIFIED')

    def test_legacy_embedded_server_works_without_supervision(self):
        self.server.admission = None
        report = self.report()
        self.assertIsNone(report['supervision'])
        self.assertEqual(report['live_saas_roundtrip'], 'NOT_VERIFIED')
