"""A healthy foreign gateway is not the Studio transport owner.

Private HTTP fixtures reproduce the observed /health=200, transport=404
surface. These probes do not start a gateway, claim a database or send to SaaS.
"""
from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
import unittest

from lion_studio.canonical_runtime import _template
from lion_studio.service_supervisor import ServiceSupervisor


class GatewayIdentityHealthTests(unittest.TestCase):
    def configuration(self):
        return deepcopy(next(row for row in _template(Path(__file__).resolve().parents[1])['services']
                             if row['id'] == 'gateway'))

    @contextmanager
    def endpoint(self, capability=None):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                if self.path == '/health':
                    value, code = {'status': 'ok', 'authority_effect': 'NONE'}, 200
                elif self.path == '/api/studio/transport' and capability is not None:
                    value, code = capability, 200
                else:
                    value, code = {'error': 'NOT_FOUND'}, 404
                raw = json.dumps(value).encode()
                self.send_response(code)
                self.send_header('Content-Length', str(len(raw)))
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(raw)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield 'http://127.0.0.1:' + str(server.server_port)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_foreign_legacy_health_does_not_replace_missing_transport_contract(self):
        supervisor = object.__new__(ServiceSupervisor)
        configured = self.configuration()
        with self.endpoint() as origin:
            legacy = {'health_url': origin + '/health'}
            self.assertTrue(supervisor._health(legacy)['connected'])
            configured['health_url'] = origin + '/api/studio/transport'
            observed = supervisor._health(configured)
            self.assertFalse(observed['connected'])
            self.assertEqual(observed['status'], 'HEALTH_ROUTE_NOT_FOUND')
            self.assertEqual(observed['http_status'], 404)

    def test_transport_endpoint_requires_the_exact_release_identity(self):
        supervisor = object.__new__(ServiceSupervisor)
        configured = self.configuration()
        wrong = {**configured['health_equals'], 'upstream_head': 'another-release'}
        with self.endpoint(wrong) as origin:
            configured['health_url'] = origin + '/api/studio/transport'
            observed = supervisor._health(configured)
            self.assertFalse(observed['connected'])
            self.assertEqual(observed['status'], 'HEALTH_NOT_READY')

    def test_exact_transport_contract_can_be_ready_without_any_send_or_login(self):
        supervisor = object.__new__(ServiceSupervisor)
        configured = self.configuration()
        payload = {**configured['health_equals'], 'status': 'ok', 'authority_effect': 'NONE'}
        with self.endpoint(payload) as origin:
            configured['health_url'] = origin + '/api/studio/transport'
            observed = supervisor._health(configured)
            self.assertTrue(observed['connected'])
            self.assertEqual(observed['status'], 'READY')


if __name__ == '__main__':
    unittest.main()
