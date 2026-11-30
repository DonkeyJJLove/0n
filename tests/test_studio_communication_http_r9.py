import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lion_studio.routing_broker import create_broker_server, RemoteRoutingBroker
from lion_studio.server import StudioHTTPServer


class CommunicationHTTPR9Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        (self.source / 'run_studio.py').write_text('# isolated source fixture\n')
        self.server = StudioHTTPServer(('127.0.0.1', 0), self.root / 'studio', source_root=self.source)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(3)
        self.temp.cleanup()

    def request(self, path, body=None, headers=None):
        request = Request(self.url + path, data=json.dumps(body).encode('utf-8') if body is not None else None,
            headers={'Content-Type': 'application/json', 'X-Lion-Token': self.server.token, **(headers or {})})
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    @staticmethod
    def spec(identifier='http-r9-plan'):
        return {'request_id': identifier, 'source': {'artifact_id': 'urn:0n:operator', 'port': 'communication'},
            'message': 'Odczytaj własny kontrakt komunikacji.', 'context': {'scope': 'HTTP_FIXTURE'},
            'legs': [{'leg_id': 'internal', 'kind': 'INTERNAL', 'capability': 'communication.inspect', 'arguments': {}}]}

    def test_exact_plan_execution_observation_and_history_share_broker_receipts(self):
        status, catalog = self.request('/api/communication/catalog')
        self.assertEqual(status, 200, catalog)
        self.assertEqual(catalog['worker_status'], 'NOT_CONFIGURED')
        self.assertIn('DRONE', catalog['kinds'])
        status, plan = self.request('/api/communication/plan', self.spec())
        self.assertEqual(status, 200, plan)
        self.assertEqual(plan['status'], 'PLANNED')
        self.assertEqual(self.request('/api/communication/run?request_id=http-r9-plan')[1]['status'], 'PLANNED')
        self.assertEqual(self.request('/api/communication/execute', {'request_id': plan['request_id'], 'plan_digest': '0'*64})[0], 400)
        status, run = self.request('/api/communication/execute', {key: plan[key] for key in ('request_id', 'plan_digest')})
        self.assertEqual(status, 200, run)
        self.assertEqual(run['status'], 'COMPLETED')
        self.assertEqual(run['legs'][0]['result']['schema'], catalog['schema'])
        observed = self.request('/api/communication/run?request_id=http-r9-plan&refresh=1')[1]
        self.assertEqual(observed['legs'], run['legs'])
        self.assertEqual(observed['routing_receipt']['provider_ref'], 'communication.status')
        history = self.request('/api/communication/runs?limit=10')[1]
        self.assertEqual(history['items'][0]['request_id'], 'http-r9-plan')
        repeated = self.request('/api/communication/execute', {key: plan[key] for key in ('request_id', 'plan_digest')})[1]
        self.assertEqual(repeated['legs'], run['legs'])

    def test_source_model_registry_is_not_a_secret_or_arbitrary_route_input(self):
        spec = self.spec()
        spec['legs'][0]['capability'] = 'runtime.lpcl.register'
        self.assertEqual(self.request('/api/communication/plan', spec)[0], 400)
        self.assertEqual(self.request('/api/runtime/browser/session/open', {'target': 'https://elsewhere.invalid'})[0], 400)
        status, session = self.request('/api/runtime/browser/session/status')
        self.assertEqual(status, 200, session)
        self.assertFalse(session['transport_ready'])
        self.assertEqual(session['session_attestation'], 'NOT_ASSERTED')
        self.assertEqual(session['canonical_binding'], 'NOT_ASSERTED')
        self.assertEqual(self.request('/api/communication/plan', self.spec('cross-origin'), {'Origin': 'https://elsewhere.invalid'})[0], 403)
        self.assertEqual(self.request('/api/communication/plan', self.spec('bad-token'), {'X-Lion-Token': 'wrong'})[0], 403)

    def test_prompt_revision_cannot_be_silently_overwritten_through_http(self):
        profile = {'id': 'drone.http-reviewer', 'revision': 1, 'title': 'Recenzent HTTP', 'purpose': 'DRONE',
            'instructions': 'Sprawdź podane źródło i zwróć kontrprzykład; niczego nie wykonuj.'}
        status, saved = self.request('/api/communication/profiles', profile)
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved['profile_ref'], 'drone.http-reviewer@1')
        self.assertEqual(self.request('/api/communication/profiles', {**profile, 'instructions': 'changed'})[0], 400)
        profiles = self.request('/api/communication/profiles')[1]['profiles']
        self.assertEqual(next(p for p in profiles if p['profile_ref'] == saved['profile_ref'])['instructions'], profile['instructions'])

    def test_independent_remote_broker_owns_the_plan_without_studio_process_state(self):
        broker_root = self.root / 'independent-broker'
        broker = create_broker_server(broker_root, 0)
        thread = threading.Thread(target=broker.serve_forever, daemon=True); thread.start()
        try:
            self.server._routing = RemoteRoutingBroker('http://127.0.0.1:' + str(broker.server_port), broker.token_file)
            status, plan = self.request('/api/communication/plan', self.spec('remote-r9'))
            self.assertEqual(status, 200, plan)
            status, run = self.request('/api/communication/execute', {key: plan[key] for key in ('request_id', 'plan_digest')})
            self.assertEqual(status, 200, run)
            self.assertEqual(run['status'], 'COMPLETED')
            self.assertEqual(run['routing_receipt']['broker_id'], broker.broker.broker_id)
            self.assertTrue((broker_root / 'studio.sqlite3').is_file())
            from lion_studio.communication_hub import CommunicationHub
            reopened = CommunicationHub(broker_root, invoke=lambda *_: self.fail('terminal read must not invoke provider'))
            self.assertEqual(reopened.status('remote-r9')['legs'], run['legs'])
        finally:
            broker.shutdown(); broker.server_close(); thread.join(3)


if __name__ == '__main__':
    unittest.main()
