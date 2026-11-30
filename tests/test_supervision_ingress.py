"""Authenticated Ingress contract through the production broker and runtime owner."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest

from lion_studio import runtime_bootstrap
from lion_studio.control_plane import ControlPlane
from lion_studio.supervision_probes import build_probes


class IngressQualification(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name)
        self.paths = []
        self.data = {'service': 'lion-turn-ingress-node', 'ok': True, 'seq': 32, 'turns': 5,
                     'version': 'fixture', 'internal': 'provider-private-metadata'}
        self.redirect = False
        suite = self

        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                suite.paths.append(self.path)
                if self.headers.get('X-LION-Token') != 'fixture-credential':
                    self.send_error(401)
                elif suite.redirect:
                    self.send_response(302)
                    self.send_header('Location', '/elsewhere')
                    self.end_headers()
                else:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps(suite.data).encode())

        endpoint = ThreadingHTTPServer(('127.0.0.1', 0), Endpoint)
        worker = Thread(target=endpoint.serve_forever)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(endpoint.server_close)
        self.addCleanup(endpoint.shutdown)
        self.credential = self.workspace / 'token.txt'
        self.credential.write_text('fixture-credential', encoding='utf-8')
        runtime_bootstrap.configure_runtime({
            'schema': runtime_bootstrap.SCHEMA, 'profile_id': 'qualification',
            'owner_identity': runtime_bootstrap.current_identity(), 'enabled': True,
            'autostart': {'enabled': False, 'service_ids': []},
            'services': [{'id': 'ingress', 'health_url': f'http://127.0.0.1:{endpoint.server_port}/health',
                          'health_equals': {'version': 'fixture'}, 'token_file': str(self.credential),
                          'token_header': 'X-LION-Token'}]}, self.workspace, self.workspace)
        self.app = SimpleNamespace(control=ControlPlane(self.workspace))
        self.probe = build_probes(self.app)['ingress']

    def test_single_authorized_observation_passes_and_projects_only_evidence(self):
        result = self.probe()
        self.assertEqual(result['status'], 'PASS', result)
        self.assertEqual(result['evidence'], {'http_status': 200, 'sequence': 32, 'turns': 5})
        self.assertEqual(self.paths, ['/health'])
        snapshot = self.app.control.dispatch('services.status', {})['result']
        self.assertNotIn('fixture-credential', json.dumps(snapshot))
        self.assertNotIn('provider-private-metadata', json.dumps(snapshot))

    def test_refused_or_redirected_requests_never_pass_or_forward(self):
        self.redirect = True
        self.assertEqual(self.probe()['evidence']['http_status'], 302)
        self.assertEqual(self.paths, ['/health'])
        self.redirect = False
        self.credential.write_text('expired-credential', encoding='utf-8')
        result = self.probe()
        self.assertEqual(result['status'], 'FAIL')
        self.assertEqual(result['evidence'], {'reason': 'AUTH_REQUIRED', 'http_status': 401})

    def test_identity_types_and_profile_pins_are_all_required(self):
        for key, wrong in [('service', 'another-service'), ('seq', True), ('turns', -1), ('version', 'different')]:
            with self.subTest(key=key):
                previous = self.data[key]
                self.data[key] = wrong
                self.assertEqual(self.probe()['status'], 'FAIL')
                self.data[key] = previous
