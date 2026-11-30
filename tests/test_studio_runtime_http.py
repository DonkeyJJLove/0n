"""Studio and standalone broker preserve runtime routing and proposal boundaries."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lion_studio.routing_broker import RoutingBroker, RemoteRoutingBroker, create_broker_server
from lion_studio.seeds import new_project
from lion_studio.server import StudioHTTPServer


class ObservedFixture:
    """A named isolated fixture, never an assertion of a production connection."""
    def __init__(self):
        self.calls = []

    def status(self):
        self.calls.append(('status', None))
        return {'schema': 'lion.studio-runtime-status/v1', 'status': 'PARTIAL', 'services': {}}

    def snapshot(self, mission_id=None):
        self.calls.append(('snapshot', mission_id))
        return {'schema': 'lion.studio-runtime-snapshot/v1', 'status': 'PARTIAL', 'services': {},
                'missions': [], 'models': [], 'mission': None, 'focus_mission_id': mission_id,
                'source_refs': [], 'observed_at': '2026-10-16T10:00:00+00:00'}

    def configure(self, body):
        self.calls.append(('configure', body))
        return {'status': 'CONFIGURED', 'configuration': body}

    def panel_template(self):
        return {'source': 'PROJECT=LION_EVOLUSION', 'status': 'TEMPLATE_ONLY'}

    def validate_lpcl(self, body):
        self.calls.append(('validate', body))
        return {'status': 'VALIDATED', 'activation': 'NOT_REQUESTED'}

    def register_lpcl(self, body):
        self.calls.append(('register', body))
        return {'status': 'REGISTERED', 'activation': 'NOT_REQUESTED'}

    def invoke_model(self, body):
        self.calls.append(('model', body))
        return {'status': 'PROPOSAL_RECEIVED', 'answer': 'fixture proposal', 'authority_effect': 'NONE'}


class RuntimeHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.broker = RoutingBroker(Path(self.temp.name) / 'broker')
        self.owner = ObservedFixture()
        self.broker._runtime_owner = self.owner
        self.server = StudioHTTPServer(('127.0.0.1', 0), Path(self.temp.name) / 'studio', self.broker)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.temp.cleanup()

    def request(self, path, body=None, token=True):
        req = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                      headers={'Content-Type': 'application/json', **({'X-Lion-Token': self.server.token} if token else {})})
        try:
            response = urlopen(req, timeout=8)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, json.loads(response.read())

    def test_runtime_http_uses_selected_independent_broker_and_preserves_selection(self):
        for path, operation in [('/status', 'status'), ('/snapshot?mission_id=chosen:1', 'snapshot')]:
            code, result = self.request('/api/runtime' + path)
            self.assertEqual(code, 200, result)
            self.assertEqual(result['routing_receipt']['broker_id'], self.broker.broker_id)
            self.assertEqual(result['routing_receipt']['provider_ref'], 'runtime.' + operation)
        self.assertEqual(self.owner.calls[-1], ('snapshot', 'chosen:1'))
        self.assertFalse(any(c[0] == 'register' for c in self.owner.calls))

    def test_validation_registration_and_model_inference_have_distinct_receipts(self):
        source = {'source': 'exact bytes', 'source_digest': '1' * 64}
        for path, op, effect in [('/lpcl/validate', 'validate', 'NONE'), ('/lpcl/submit', 'register', 'RUNTIME_REGISTRATION'), ('/models/invoke', 'model', 'NONE')]:
            body = {'message': 'proposal only'} if op == 'model' else source
            code, result = self.request('/api/runtime' + path, body)
            self.assertEqual(code, 200, result)
            self.assertEqual(self.owner.calls[-1], (op, body))
            self.assertEqual(result['routing_receipt']['effects'], effect)
        self.assertEqual(len([c for c in self.owner.calls if c[0] == 'register']), 1)
        self.assertEqual(result['authority_effect'], 'NONE')

    def test_configuration_and_offline_artifact_do_not_require_runtime_connection(self):
        code, result = self.request('/api/runtime/configure', {'config': {'enabled': False}})
        self.assertEqual(code, 200, result)
        self.assertEqual(self.owner.calls[-1], ('configure', {'enabled': False}))
        project = new_project('blank')
        before = json.dumps(project, sort_keys=True)
        code, result = self.request('/api/runtime/artifacts', {'project': project, 'kind': 'logical_drone', 'name': 'Planner'})
        self.assertEqual(code, 200, result)
        self.assertEqual(json.dumps(project, sort_keys=True), before)
        self.assertEqual(len(result['project']['artifacts']), len(project['artifacts']) + 1)
        self.assertEqual(result['routing_receipt']['effects'], 'NONE')
        self.assertEqual(self.owner.calls, [('configure', {'enabled': False})])

    def test_runtime_routes_reject_missing_token_and_bad_input(self):
        self.assertEqual(self.request('/api/runtime/configure', {'config': {}}, token=False)[0], 403)
        self.assertEqual(self.request('/api/runtime/artifacts', {'project': new_project('blank'), 'kind': '__import__'})[0], 400)
        self.assertEqual(self.request('/api/runtime/configure', {})[0], 400)

    def test_designed_drone_port_invokes_same_model_contract_through_core_api(self):
        from lion_studio.fleet import add_runtime_artifact
        project = add_runtime_artifact(new_project('blank'), 'logical_drone', provider_ref='runtime.model.invoke')['project']
        registry = self.broker.capabilities(project)['registry']
        command = next(c for c in registry['commands'] if c.get('provider_ref') == 'runtime.model.invoke')
        self.assertTrue(command['callable'], command)
        code, result = self.request('/api/core/dispatch', {'operation': command['id'], 'project': project,
            'registry_digest': registry['digest'], 'revision': command['revision'],
            'arguments': {'request': {'message': 'one bounded proposal'}}})
        self.assertEqual(code, 200, result)
        self.assertEqual(result['status'], 'COMPLETED', result)
        self.assertEqual(self.owner.calls[-1], ('model', {'message': 'one bounded proposal'}))
        self.assertEqual(result['receipt']['provider_kind'], 'model')
        self.assertEqual(result['result']['authority_effect'], 'NONE')

    def test_standalone_service_owns_runtime_providers_for_studio_and_cli(self):
        standalone = create_broker_server(Path(self.temp.name) / 'standalone', port=0)
        standalone.broker._runtime_owner = self.owner
        thread = threading.Thread(target=standalone.serve_forever, daemon=True)
        thread.start()
        try:
            remote = RemoteRoutingBroker('http://127.0.0.1:' + str(standalone.server_port), Path(self.temp.name) / 'standalone' / 'broker.token')
            result = remote.dispatch({'operation': 'runtime.snapshot', 'arguments': {'mission_id': 'remote:1'}})
            self.assertEqual(result['status'], 'COMPLETED', result)
            self.assertEqual(self.owner.calls[-1], ('snapshot', 'remote:1'))
            self.assertEqual(result['receipt']['broker_id'], standalone.broker.broker_id)
            self.assertEqual(result['semantic9d']['schema'], 'lion.hmk9d-semantic-payload/v1')
        finally:
            standalone.shutdown(); standalone.server_close(); thread.join()


if __name__ == '__main__':
    unittest.main()
