"""Fresh startup evidence through the production canonical broker and communication hub."""
from copy import deepcopy
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import tempfile
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lion_studio.canonical_saas import CanonicalSaaSBroker
from lion_studio.communication_hub import CommunicationHub
from lion_studio.supervision import CURRENT_RUN_ID, reported_model_name
from lion_studio.supervision_probes import SaaSProbe, _delivered, build_probes
from test_communication_hub import Owner


class EchoTransport(Owner):
    def __init__(self):
        super().__init__()
        self.sent = None

    def __call__(self, operation, args):
        value = super().__call__(operation, args)
        if operation == 'runtime.conversations.dispatch':
            self.sent = deepcopy(args)
            self.answer = re.search(r'LION-[0-9a-f]{16}', self.chat_body['message']).group()
        elif operation == 'runtime.conversations.messages' and self.sent:
            value['messages'][0]['metadata']['dispatch_evidence'] = {
                **self.sent, 'bridge_id': 'fixture-browser', 'external_thread_ref': 'fixture-test-thread',
                'authority_effect': 'NONE', 'dispatch_state': 'BOUND_SENT'}
        return value


class ProbeTests(unittest.TestCase):
    def test_isolated_challenge_matches_canonical_owner_and_detects_substitution(self):
        with tempfile.TemporaryDirectory() as work:
            owner = EchoTransport()
            hub = CommunicationHub(work, owner)
            def invoke(op, args):
                if op == 'communication.plan':
                    return hub.plan(args)
                if op == 'communication.execute':
                    return hub.execute(args['request_id'], args['plan_digest'])
                if op == 'communication.transport':
                    return hub.transport(args['request_id'], args['plan_digest'], args['leg_id'])
                if op == 'communication.status':
                    return hub.status(args['request_id'], refresh=args.get('refresh', False))
                raise AssertionError(op)
            broker = CanonicalSaaSBroker(Path(work), Path(work), invoke, poll_interval=.02)
            try:
                app = SimpleNamespace(holomosaic=broker, _closing=Event(), canonical_status=lambda: {
                    'status':'READY', 'transport':'CHATGPT_SENTINELX_MCP'})
                probes = build_probes(app)
                self.assertEqual(len(probes), 10)
                probe = probes['saas_e2e']
                self.assertEqual(probe()['status'], 'UNKNOWN')
                self.assertEqual(owner.count('runtime.conversations.chat'), 0)
                token = CURRENT_RUN_ID.set('this-boot')
                try:
                    probe.authorize('this-boot')
                    verdict = probe()
                finally:
                    CURRENT_RUN_ID.reset(token)
                self.assertEqual(verdict['status'], 'PASS', verdict)
                row = broker.get(verdict['evidence']['request_id'])
                self.assertIsNone(row.get('canonical_mission_id'))
                self.assertFalse(_delivered(row, row, 'different-marker'))
                changed = deepcopy(row)
                changed['proof']['dispatch_pins']['request_message_id'] = 'another-request'
                self.assertFalse(_delivered(changed, row, owner.answer))
                self.assertEqual(owner.count('runtime.conversations.dispatch'), 1)
            finally:
                broker.close()

    def test_ingress_identity_and_live_counters(self):
        data = {'ok': True, 'service': 'lion-turn-ingress-node', 'seq': 12, 'turns': 5}
        class Ingress(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Ingress)
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        control = Mock()
        control.dispatch.return_value = {'configured': True, 'services': [
            {'id': 'ingress', 'connected': True, 'status': 'READY',
             'health_url': f'http://127.0.0.1:{server.server_port}/health'}]}
        probe = build_probes(SimpleNamespace(control=control))['ingress']
        self.assertEqual(probe()['evidence']['turns'], 5)
        data['service'] = 'another-service'
        self.assertEqual(probe()['status'], 'FAIL')
        self.assertEqual(reported_model_name(r'C:\Models\fixture.gguf'), 'fixture.gguf')

    def test_expired_or_foreign_proof_cannot_release_gate(self):
        probe = SaaSProbe(None)
        probe.authorize('older-run')
        token = CURRENT_RUN_ID.set('new-run')
        try:
            self.assertEqual(probe()['evidence']['reason'], 'OPERATOR_DIAGNOSTIC_SEND_REQUIRED')
            probe.pending = ({'id':'old'}, 'marker', 1, 'old')
            with patch('lion_studio.supervision_probes.monotonic', return_value=650):
                self.assertEqual(probe()['evidence']['reason'], 'CHALLENGE_EXPIRED')
        finally:
            CURRENT_RUN_ID.reset(token)
