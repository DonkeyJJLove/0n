"""Readings survive broker restarts; previews never acquire effect authority."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from lion_studio.artifact_core import observe_value
from lion_studio.artifact_service import ReadingStore
from lion_studio.routing_broker import RoutingBroker, RemoteRoutingBroker, create_broker_server
from lion_studio.server import StudioHTTPServer


class ReadingLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ReadingStore(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_content_deduplication_preserves_each_read_and_restart_head(self):
        observation = observe_value({'v': 0, 'enabled': False}, 'object:test')
        first = self.store.append(observation)
        second = self.store.append(observation.to_dict())
        restarted = ReadingStore(self.temp.name)
        self.assertEqual(first['status'], 'ACCEPTED')
        self.assertEqual(second['status'], 'UNCHANGED')
        self.assertTrue(second['deduplicated'])
        self.assertEqual(restarted.get(identity_ref='object:test')['observation'], observation.to_dict())
        self.assertEqual(len(restarted.history('object:test')['items']), 2)
        with restarted.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM readings').fetchone()[0], 1)

    def test_stale_predecessor_never_overwrites_a_newer_head(self):
        first = observe_value(1, 'object:test')
        self.store.append(first)
        second = observe_value(2, 'object:test', context={'expected_previous_reading_id': first.reading_id})
        self.store.append(second)
        stale = observe_value(999, 'object:test', context={'expected_previous_reading_id': first.reading_id})
        receipt = self.store.append(stale)
        self.assertEqual(receipt['status'], 'STALE')
        self.assertEqual(receipt['current_reading_id'], second.reading_id)
        self.assertEqual(self.store.get(identity_ref='object:test')['observation'], second.to_dict())
        self.assertEqual(self.store.get(reading_id=stale.reading_id)['observation'], stale.to_dict())

    def test_compare_and_swap_serializes_competing_readers(self):
        first = observe_value(0, 'object:test')
        self.store.append(first)
        candidates = [observe_value(value, 'object:test', context={'expected_previous_reading_id': first.reading_id}) for value in (1, 2)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(self.store.append, candidates))
        self.assertEqual(sorted(r['status'] for r in receipts), ['ACCEPTED', 'STALE'])
        accepted = next(r for r in receipts if r['status'] == 'ACCEPTED')
        self.assertEqual(self.store.get(identity_ref='object:test')['observation']['reading_id'], accepted['reading_id'])

    def test_forged_and_unsupported_readings_do_not_enter_head(self):
        value = observe_value({'v': 2}, 'object:test').to_dict()
        value['payload']['v'] = 3
        with self.assertRaises(ValueError):
            self.store.append(value)
        unsupported = observe_value({}, 'object:test', kind='unregistered')
        with self.assertRaises(ValueError):
            self.store.append(unsupported)
        self.assertEqual(self.store.list()['items'], [])


class ArtifactServiceHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.broker = RoutingBroker(Path(self.temp.name) / 'broker')
        self.server = StudioHTTPServer(('127.0.0.1', 0), Path(self.temp.name) / 'studio', self.broker)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.temp.cleanup()

    def request(self, path, body=None, *, token=True):
        request = Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                          headers={'Content-Type': 'application/json', **({'X-Lion-Token': self.server.token} if token else {})})
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def test_observe_project_history_reconcile_and_process_share_broker(self):
        body = {'value': {'number': 0, 'enabled': False}, 'identity_ref': 'manual:żółć'}
        code, first = self.request('/api/artifacts/observe', body)
        self.assertEqual(code, 200, first)
        self.assertEqual(first['routing_receipt']['broker_id'], self.broker.broker_id)
        self.assertEqual(first['routing_receipt']['effects'], 'NONE')
        self.assertEqual(len(first['artifact']['tiles']), 14)
        body['value']['number'] = 3
        second = self.request('/api/artifacts/observe', body)[1]
        self.assertEqual(first['artifact']['id'], second['artifact']['id'])
        self.assertNotEqual(first['observation']['reading_id'], second['observation']['reading_id'])
        identity = quote(body['identity_ref'], safe='')
        head = self.request('/api/artifacts/reading?identity_ref=' + identity)[1]
        self.assertEqual(head['observation'], second['observation'])
        self.assertEqual(len(self.request('/api/artifacts/history?identity_ref=' + identity)[1]['items']), 2)
        self.assertEqual(len(self.request('/api/artifacts/readings')[1]['items']), 1)
        code, delta = self.request('/api/artifacts/reconcile', {'previous': [first['observation']], 'current': [second['observation']]})
        self.assertEqual(code, 200, delta)
        self.assertEqual(delta['counts']['changed'], 1)
        code, projected = self.request('/api/artifacts/project', {'readings': [second['observation']]})
        self.assertEqual(code, 200, projected)
        code, plan = self.request('/api/artifacts/process/compile', {'project': projected['project']})
        self.assertEqual(code, 200, plan)
        self.assertEqual(plan['status'], 'NO_EXECUTABLE_RELATIONS')
        self.assertEqual(plan['runtime_effect'], 'NONE')

    def test_reading_provider_works_via_generated_geometric_port(self):
        observed = self.request('/api/artifacts/observe', {'value': {}, 'identity_ref': 'port:test'})[1]
        project = deepcopy(observed['project'])
        project['artifacts'][0]['parameters']['request'] = {'type': 'object', 'value': {'value': 2, 'identity_ref': 'port:read'}, 'unit': ''}
        tile = next(t for t in project['artifacts'][0]['tiles'] if t['face'] == 'input')
        tile['ports'] = [{'id': 'read', 'direction': 'in', 'type': 'object', 'parameter': 'request', 'unit': '', 'schema_ref': 'lion.artifact-factory/v1',
                          'metadata': {'core_api': {'provider_ref': 'artifact.observe', 'contract_ref': 'lion.artifact-factory/v1', 'input_argument': 'request'}}}]
        registry = self.broker.capabilities(project)['registry']
        command = next(c for c in registry['commands'] if c.get('provider_ref') == 'artifact.observe')
        result = self.broker.dispatch({'operation': command['id'], 'project': project,
                                      'registry_digest': registry['digest'], 'revision': command['revision'],
                                      'arguments': {'request': {'identity_ref': 'port:read', 'value': 2}}})
        self.assertEqual(result['status'], 'COMPLETED', result)
        self.assertEqual(result['result']['observation']['payload'], 2)
        self.assertEqual(result['receipt']['effects'], 'NONE')

    def test_unsupported_and_stale_are_preserved_without_success_or_head_promotion(self):
        code, result = self.request('/api/artifacts/observe', {'value': {}, 'identity_ref': 'test', 'kind': 'unregistered'})
        self.assertEqual(code, 200, result)
        self.assertEqual(result['status'], 'UNSUPPORTED')
        self.assertIsNone(result['project'])
        self.assertEqual(result['routing_receipt']['status'], 'FAILED')
        self.assertEqual(self.request('/api/artifacts/readings')[1]['items'], [])
        code, stale = self.request('/api/artifacts/observe', {'value': 4, 'identity_ref': 'pin:test', 'context': {'expected_content_digest': '0' * 64}})
        self.assertEqual(code, 200, stale)
        self.assertEqual(stale['status'], 'STALE')
        self.assertIsNone(stale['artifact'])
        self.assertIsNone(stale['project'])
        self.assertEqual(self.request('/api/artifacts/readings')[1]['items'], [])
        self.assertEqual(self.request('/api/artifacts/observe', {}, token=False)[0], 403)
        self.assertEqual(self.request('/api/artifacts/observe', {})[0], 400)

    def test_remote_service_owns_reading_database_and_can_read_a_source_fixture(self):
        remote_root = Path(self.temp.name) / 'independent'
        standalone = create_broker_server(remote_root, port=0)
        thread = threading.Thread(target=standalone.serve_forever, daemon=True); thread.start()
        try:
            remote = RemoteRoutingBroker('http://127.0.0.1:' + str(standalone.server_port), standalone.token_file)
            self.server._routing = remote
            # ControlPlane may already have cached the original broker in other
            # requests, so this first HTTP request is the selected remote owner.
            code, result = self.request('/api/artifacts/observe', {'identity_ref': 'remote:test', 'value': False})
            self.assertEqual(code, 200, result)
            self.assertEqual(result['routing_receipt']['broker_id'], standalone.broker.broker_id)
            self.assertTrue((remote_root / 'studio.sqlite3').is_file())
            self.assertFalse((remote_root / 'readings.sqlite3').exists())
            self.assertFalse((Path(self.temp.name) / 'studio/readings.sqlite3').exists())
            with standalone.broker._connect() as db:
                self.assertEqual(db.execute("SELECT reading_id FROM reading_heads WHERE identity_ref='remote:test'").fetchone()[0],
                                 result['observation']['reading_id'])
            with self.server.store.connect() as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reading_heads'").fetchone():
                    self.assertIsNone(db.execute("SELECT reading_id FROM reading_heads WHERE identity_ref='remote:test'").fetchone())
            source = Path(self.temp.name) / 'source'; source.mkdir()
            (source / 'run_studio.py').write_text('from module import f\nf()\n', encoding='utf-8')
            (source / 'module.py').write_text('def f():\n    return 42\n', encoding='utf-8')
            descriptor = {'schema': 'lion.self-model-descriptor/v1', 'system_id': 'test:self', 'name': 'Fixture',
                          'source_paths': [], 'entrypoints': [{'path': 'run_studio.py'}], 'layers': [], 'adapters': []}
            code, model = self.request('/api/artifacts/self/read', {'root': str(source), 'descriptor': descriptor})
            self.assertEqual(code, 200, model)
            self.assertTrue(model['project']['artifacts'])
            self.assertEqual(model['routing_receipt']['provider_ref'], 'studio.self.read')
            self.assertEqual((source / 'module.py').read_text(), 'def f():\n    return 42\n')
        finally:
            standalone.shutdown(); standalone.server_close(); thread.join()


if __name__ == '__main__':
    unittest.main()
