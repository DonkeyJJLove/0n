"""R8 services, contextual CoreAPI/LPCL and explicit SaaS operator bridge."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import socket
import tempfile
import unittest
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from lion_studio.server import StudioHTTPServer

from lion_studio.routing_broker import RoutingBroker
from lion_studio.runtime_bridge import RuntimeBridge
from lion_studio.seeds import new_project
from lion_studio.service_supervisor import CONFIG_SCHEMA, ServiceSupervisor


class ServiceSupervisorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'source'; self.root.mkdir()
        self.workspace = Path(self.temp.name) / 'workspace'; self.workspace.mkdir()
        self.owner = ServiceSupervisor(self.workspace, self.root)
        self.addCleanup(self.stop_children)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); self.port = sock.getsockname()[1]
        (self.root / 'fixture_service.py').write_text('''from http.server import BaseHTTPRequestHandler, HTTPServer
import sys
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  self.send_response(200); self.end_headers(); self.wfile.write(b'{"status":"ok","private":"should-not-enter-supervisor"}')
 def log_message(self,*a): pass
HTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()
''', encoding='utf-8')

    def stop_children(self):
        for process in self.owner.processes.values():
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=5)

    def row(self, sid='fixture'):
        return {'id': sid, 'health_url': f'http://127.0.0.1:{self.port}/health', 'dependencies': [], 'startup_timeout': 2,
                'start': {'script': 'fixture_service.py', 'arguments': [str(self.port)]}}

    def write(self, rows):
        (self.workspace / 'services.json').write_text(json.dumps({'schema': CONFIG_SCHEMA, 'services': rows}), encoding='utf-8')

    def test_real_start_health_duplicate_and_persisted_observation(self):
        self.write([self.row()])
        first = self.owner.dispatch('ensure', {'service_ids': ['fixture']})
        self.assertEqual(first['status'], 'READY')
        self.assertEqual(first['items'][0]['status'], 'STARTED_READY')
        second = self.owner.dispatch('start', {'service_ids': ['fixture']})
        self.assertEqual(second['items'][0]['status'], 'ALREADY_READY')
        self.assertEqual(len(self.owner.processes), 1)
        status = ServiceSupervisor(self.workspace, self.root).status()
        self.assertEqual(status['services'][0]['status'], 'READY')
        self.assertEqual(len(status['events']), 2)
        self.assertNotIn('should-not-enter-supervisor', json.dumps(status))

    def test_independent_authenticated_broker_can_boot_using_same_database(self):
        project_src = str(Path(__file__).resolve().parents[1] / 'src')
        script = "import sys\nsys.path.insert(0," + repr(project_src) + ")\nfrom lion_studio.routing_broker import create_broker_server\ncreate_broker_server(sys.argv[1],int(sys.argv[2])).serve_forever()\n"
        (self.root / 'broker_fixture.py').write_text(script, encoding='utf-8')
        row = self.row(); row['start'] = {'script': 'broker_fixture.py', 'arguments': ['${workspace}', str(self.port)]}
        row.update({'token_file': '${workspace}/broker.token', 'token_header': 'X-Lion-Broker-Token', 'health_equals': {'schema': 'lion.routing-broker-status/v1'}})
        self.write([row])
        result = self.owner.dispatch('ensure', {'service_ids': ['fixture']})
        self.assertEqual(result['status'], 'READY', result)
        token = (self.workspace / 'broker.token').read_text()
        self.assertGreaterEqual(len(token), 32)
        self.assertNotIn(token, json.dumps(self.owner.status()))

    def test_two_supervisors_no_duplicate_start(self):
        self.write([self.row()])
        other = ServiceSupervisor(self.workspace, self.root)
        # Health acquisition plus the DB lock serializes the effectful boundary.
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(self.owner.dispatch, 'ensure', {'service_ids': ['fixture']})
            b = pool.submit(other.dispatch, 'ensure', {'service_ids': ['fixture']})
            results = [a.result(), b.result()]
        for proc in other.processes.values():
            self.owner.processes['other-' + str(proc.pid)] = proc
        self.assertEqual(sorted(r['items'][0]['status'] for r in results), ['ALREADY_READY', 'STARTED_READY'])

    def test_missing_dependency_configuration_blocks_child(self):
        parent = {'id': 'dependency', 'health_url': f'http://127.0.0.1:{self.port}/health', 'dependencies': []}
        child = self.row(); child['dependencies'] = ['dependency']
        self.write([parent, child])
        result = self.owner.dispatch('ensure', {'service_ids': ['fixture']})
        self.assertEqual(result['status'], 'INCOMPLETE')
        self.assertEqual([x['status'] for x in result['items']], ['MISSING_START_CONFIGURATION', 'DEPENDENCY_NOT_READY'])
        self.assertFalse(self.owner.processes)

    def test_json_cannot_supply_command_or_root(self):
        self.write([self.row()])
        for request in ({'service_ids': ['fixture'], 'command': 'anything'}, {'source_root': '/tmp'}, {'service_ids': []}):
            with self.assertRaises(ValueError):
                self.owner.dispatch('start', request)
        self.assertFalse(self.owner.processes)

    def test_cycles_remote_urls_outside_scripts_rejected(self):
        one = self.row('one'); two = self.row('two')
        one['dependencies'] = ['two']; two['dependencies'] = ['one']
        self.write([one, two])
        with self.assertRaisesRegex(ValueError, 'CYCLE'):
            self.owner.status()
        one = self.row(); one['health_url'] = 'http://example.com:80/health'; self.write([one])
        with self.assertRaisesRegex(ValueError, 'LOOPBACK'):
            self.owner.status()
        one = self.row(); one['start']['script'] = '../outside.py'; self.write([one])
        with self.assertRaisesRegex(ValueError, 'OUTSIDE'):
            self.owner.status()

    def test_exited_process_does_not_claim_ready(self):
        (self.root / 'exit.py').write_text('raise SystemExit(17)\n', encoding='utf-8')
        row = self.row(); row['start']['script'] = 'exit.py'; self.write([row])
        result = self.owner.dispatch('start', {'service_ids': ['fixture']})
        self.assertEqual(result['status'], 'INCOMPLETE')
        self.assertEqual(result['items'][0]['status'], 'PROCESS_EXITED')
        self.assertFalse(result['items'][0]['health']['connected'])

    def test_unconfigured_reports_read_only_setup_guidance(self):
        status = self.owner.status()
        self.assertFalse(status['configured'])
        self.assertEqual(len(status['services']), 4)
        self.assertIn('services.example.json', status['example_file'])
        self.assertFalse(self.owner.processes)


class ContextualLPCLTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.broker = RoutingBroker(self.temp.name)
        self.project = new_project('demo')
        self.artifact_id = self.project['artifacts'][0]['id']

    def call(self, operation, arguments):
        result = self.broker.dispatch({'operation': operation, 'arguments': arguments})
        self.assertEqual(result['status'], 'COMPLETED', result)
        return result['result']

    def test_local_actions_compile_and_dispatch_without_runtime(self):
        original = deepcopy(self.project)
        args = {'project': self.project, 'artifact_id': self.artifact_id}
        catalog = self.call('core.object.actions', args)
        local = [a for a in catalog['items'] if a.get('connection') == 'LOCAL']
        self.assertTrue(any(a['command_id'] == 'local:model.validate' for a in local))
        plan = self.call('core.object.plan', {**args, 'command_id': 'local:model.validate', 'registry_digest': catalog['registry_digest']})
        self.assertEqual(plan['compilation']['status'], 'CANONICAL_COMPILED')
        self.assertEqual(plan['compilation']['phase_count'], 1)
        self.assertEqual(plan['runtime_effect'], 'NONE')
        receipt = self.broker.dispatch(plan['execution_request'])
        self.assertEqual(receipt['status'], 'COMPLETED')
        self.assertEqual(receipt['receipt']['provider_ref'], 'model.validate')
        self.assertEqual(self.project, original)

    def test_stale_plan_and_unbound_port_stop(self):
        args = {'project': self.project, 'artifact_id': self.artifact_id}
        catalog = self.call('core.object.actions', args)
        changed = deepcopy(self.project); changed['name'] = 'Changed'
        denied = self.broker.dispatch({'operation': 'core.object.plan', 'arguments': {**args, 'project': changed, 'command_id': 'local:model.validate', 'registry_digest': catalog['registry_digest']}})
        self.assertEqual(denied['status'], 'FAILED'); self.assertIn('STALE', denied['error']['message'])
        disabled = next((a for a in catalog['items'] if not a['callable']), None)
        if disabled:
            denied = self.broker.dispatch({'operation': 'core.object.plan', 'arguments': {**args, 'command_id': disabled['command_id'], 'registry_digest': catalog['registry_digest']}})
            self.assertEqual(denied['status'], 'FAILED')

    def test_bound_port_requires_relation_and_preserves_explicit_input(self):
        project = deepcopy(self.project)
        target = next(a for a in project['artifacts'] if a['id'] == 'demo:plan')
        tile = next(t for t in target['tiles'] if t['face'] == 'input')
        tile['ports'][0]['metadata'] = {'core_api': {'provider_ref': 'model.mock', 'contract_ref': 'lion.mock-model/v1'}}
        project['relations'][0]['contract_ref'] = 'lion.mock-model/v1'
        args = {'project': project, 'artifact_id': target['id']}
        catalog = self.call('core.object.actions', args)
        action = next(a for a in catalog['items'] if a.get('kind') == 'port' and a.get('provider_ref') == 'model.mock')
        self.assertEqual(action['incoming_relation_ids'], ['demo:scale'])
        request = {**args, 'command_id': action['command_id'], 'registry_digest': catalog['registry_digest'], 'arguments': {'input': 17}}
        denied = self.broker.dispatch({'operation': 'core.object.plan', 'arguments': request})
        self.assertEqual(denied['status'], 'FAILED'); self.assertIn('RELATION_REQUIRED', denied['error']['message'])
        plan = self.call('core.object.plan', {**request, 'relation_context_id': 'demo:scale'})
        self.assertEqual(plan['execution_request']['arguments'], {'input': 17})
        self.assertEqual(plan['execution_request']['relation_id'], 'demo:scale')
        result = self.broker.dispatch(plan['execution_request'])
        self.assertEqual(result['status'], 'COMPLETED', result)
        self.assertEqual(result['result']['proposal'], 17)

    def test_services_not_ready_is_failed_routing_outcome(self):
        result = self.broker.dispatch({'operation': 'services.start', 'arguments': {'service_ids': ['mission_control']}})
        self.assertEqual(result['status'], 'FAILED')
        self.assertEqual(result['result']['status'], 'INCOMPLETE')
        self.assertEqual(result['receipt']['effects'], 'SERVICE_START')
        self.assertEqual(result['result']['items'][0]['status'], 'MISSING_START_CONFIGURATION')


class SaaSOperatorBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.owner = RuntimeBridge(self.temp.name)

    def test_exact_context_handoff_recording_and_replay(self):
        prepared = self.owner.saas('prepare', {'message': 'Przeanalizuj interfejs', 'context': {'artifact_id': 'a', 'revision': 2}})
        self.assertEqual(prepared['status'], 'WAITING_FOR_OPERATOR_REPLY')
        self.assertFalse(prepared['external_session_observed'])
        body = {'turn_id': prepared['turn_id'], 'request_digest': prepared['request_digest'], 'response': 'Propozycja projektu'}
        result = self.owner.saas('complete', body)
        self.assertEqual(result['status'], 'OPERATOR_RESPONSE_RECORDED')
        self.assertFalse(result['provider_invocation_observed'])
        self.assertEqual(self.owner.saas('complete', body), result)
        self.assertEqual(RuntimeBridge(self.temp.name).saas('turn', {'turn_id': result['turn_id']}), result)
        listing = self.owner.saas('turns', {})
        self.assertEqual(listing['items'][0]['request_digest'], result['request_digest'])
        self.assertNotIn('response', listing['items'][0])

    def test_changed_request_digest_or_overwrite_denied(self):
        prepared = self.owner.saas('prepare', {'message': 'Zadanie'})
        body = {'turn_id': prepared['turn_id'], 'request_digest': 'wrong', 'response': 'Odpowiedź'}
        with self.assertRaisesRegex(ValueError, 'DIGEST'):
            self.owner.saas('complete', body)
        body['request_digest'] = prepared['request_digest']; self.owner.saas('complete', body)
        body['response'] = 'Inna odpowiedź'
        with self.assertRaisesRegex(ValueError, 'ALREADY_RECORDED'):
            self.owner.saas('complete', body)


class R8RuntimeHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'source'; self.root.mkdir()
        (self.root / 'run_studio.py').write_text('# isolated source model fixture\n', encoding='utf-8')
        self.server = StudioHTTPServer(('127.0.0.1', 0), Path(self.temp.name) / 'workspace', source_root=self.root)
        self.thread = Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.addCleanup(self.stop)
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)

    def stop(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()

    def request(self, path, body=None):
        request = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                          headers={'Content-Type': 'application/json', 'X-Lion-Token': self.server.token})
        try:
            result = urlopen(request, timeout=8)
        except HTTPError as error:
            result = error
        with result:
            return result.status, json.loads(result.read())

    def test_real_http_context_plan_services_and_saas_keep_distinct_receipts(self):
        project = new_project('demo'); args = {'project': project, 'artifact_id': project['artifacts'][0]['id']}
        status, catalog = self.request('/api/core/object/actions', args)
        self.assertEqual(status, 200); self.assertEqual(catalog['routing_receipt']['provider_ref'], 'core.object.actions')
        status, plan = self.request('/api/core/object/plan', {**args, 'registry_digest': catalog['registry_digest'], 'command_id': 'local:model.validate'})
        self.assertEqual(status, 200); self.assertEqual(plan['compilation']['status'], 'CANONICAL_COMPILED')
        status, receipt = self.request('/api/core/dispatch', plan['execution_request'])
        self.assertEqual(status, 200); self.assertEqual(receipt['status'], 'COMPLETED')
        status, services = self.request('/api/services/status')
        self.assertEqual(status, 200); self.assertFalse(services['configured'])
        self.assertEqual(services['routing_receipt']['effects'], 'NONE')
        status, bad = self.request('/api/services/start', {'service_ids': ['mission_control'], 'command': 'unaccepted'})
        self.assertEqual(status, 400)
        status, prepared = self.request('/api/runtime/saas/prepare', {'message': 'Sprawdź strukturę', 'context': {'artifact_id': args['artifact_id']}})
        self.assertEqual(status, 200); self.assertEqual(prepared['status'], 'WAITING_FOR_OPERATOR_REPLY')
        status, completed = self.request('/api/runtime/saas/complete', {'turn_id': prepared['turn_id'], 'request_digest': prepared['request_digest'], 'response': 'Propozycja operatora'})
        self.assertEqual(status, 200); self.assertEqual(completed['status'], 'OPERATOR_RESPONSE_RECORDED')
        self.assertEqual(completed['routing_receipt']['provider_ref'], 'runtime.saas.complete')
        status, turns = self.request('/api/runtime/saas/turns')
        self.assertEqual(status, 200); self.assertEqual(len(turns['items']), 1)
        status, detail = self.request('/api/runtime/saas/turn?turn_id=' + prepared['turn_id'])
        self.assertEqual(status, 200); self.assertEqual(detail['response'], 'Propozycja operatora')
        status, code_status = self.request('/api/core/dispatch', {'operation': 'code.status', 'arguments': {}})
        self.assertEqual(status, 200); self.assertEqual(code_status['status'], 'COMPLETED')


if __name__ == '__main__':
    unittest.main()
