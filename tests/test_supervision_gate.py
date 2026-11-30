"""Production entry, authenticated repair exceptions, and the startup work boundary."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
from threading import Event, Thread
import time
import unittest
from unittest.mock import Mock, patch

from lion_studio.server import SupervisedStudioServer, main


def result(passed=True):
    return {'status': 'PASS' if passed else 'FAIL', 'summary': 'probe', 'evidence': {}}


class GateTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        self.workspace = base / 'workspace'
        root = base / 'source'
        root.mkdir()
        self.block_probe = Event()
        self.enter_probe = Event()
        self.calls = []
        self.ready = True

        def local():
            self.enter_probe.set()
            self.block_probe.wait(6)
            return result(self.ready)

        self.challenge = Mock(return_value=result())
        self.challenge.authorize = self.calls.append
        build = patch('lion_studio.supervision_probes.build_probes',
                      return_value={'local': local, 'saas_e2e': self.challenge})
        analysis = patch('lion_studio.supervision_agent.analyze_local', return_value=result())
        build.start()
        analysis.start()
        self.addCleanup(build.stop)
        self.addCleanup(analysis.stop)
        self.server = SupervisedStudioServer(('127.0.0.1', 0), self.workspace, source_root=root)
        self.addCleanup(self.server.server_close)
        self.thread = None

    def serve(self):
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': .02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.block_probe.set)

    def request(self, path, body=None, token=True):
        headers = {'X-Lion-Token': self.server.token} if token else {}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        with closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as http:
            http.request('GET' if body is None else 'POST', path,
                         body=None if body is None else json.dumps(body), headers=headers)
            response = http.getresponse()
            return response.status, json.loads(response.read())

    def wait_state(self, state):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            value = self.request('/api/supervision')[1]
            if value['state'] == state:
                return value
            time.sleep(.015)
        self.fail(f'Expected {state}, last status {value}')

    def test_denies_all_work_including_fallback_get_until_logged_pass(self):
        self.serve()
        self.assertTrue(self.enter_probe.wait(3))
        self.assertEqual(self.request('/api/supervision/session', token=False)[1]['token'], self.server.token)
        self.assertEqual(self.request('/api/supervision', token=False)[0], 403)
        self.assertEqual(self.request('/api/supervision')[1]['state'], 'TESTING')
        self.assertEqual(self.request('/api/supervision/history', token=False)[0], 403)
        self.assertEqual(self.request('/api/health')[0], 200)
        for path, body in [('/api/new', {'name': 'work'}), ('/api/registry/sync', {}),
                           ('/api/development/problem/start', {}), ('/api/broker/execute', {}),
                           ('/api/services/ensure', {'service_ids': ['local_model'], 'extra': True}),
                           ('/api/registry/summary', None), ('/api/holomosaic/worker/claim', {})]:
            with self.subTest(path=path):
                status, error = self.request(path, body)
                self.assertEqual((status, error['error']), (503, 'STUDIO_SUPERVISION_FROZEN'))
        with closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as http:
            http.request('GET', '/api/self-model/catalog')
            response = http.getresponse()
            self.assertEqual('frozen', response.getheader('X-Lion-Admission'))
            self.assertEqual('STUDIO_SUPERVISION_FROZEN', json.loads(response.read())['error'])
            trace_id = response.getheader('X-Lion-Trace')
        events = self.server.diagnostics.events(trace_id=trace_id)['items']
        self.assertTrue(any(row['event'] == 'REJECTED' and row['level'] == 'WARN' for row in events))
        self.assertFalse(any(row['level'] == 'ERROR' for row in events))
        self.assertEqual(self.request('/api/supervision/activity')[1]['incidents'], [])
        self.assertIsNone(self.server._development)
        self.assertIsNone(self.server._holomosaic)
        self.assertEqual(self.request('/api/supervision/saas-retest', {})[0], 409)
        self.assertEqual(self.calls, [])
        self.ready = False
        self.block_probe.set()
        first = self.wait_state('BLOCKED')
        self.assertEqual(self.request('/api/new', {})[0], 503)
        self.assertEqual(self.request('/api/supervision/events?run_id='+first['run_id'])[0], 200)
        self.assertEqual(self.request('/api/supervision/activity')[0], 200)
        self.assertFalse(self.request('/api/supervision/preferences')[1]['auto_saas'])
        self.assertEqual(self.request('/api/supervision/preferences', {'auto_saas': 1})[0], 400)
        self.assertEqual(self.request('/api/supervision/preferences', {'auto_saas': True}, False)[0], 403)
        self.assertTrue(self.request('/api/supervision/preferences', {'auto_saas': True})[1]['auto_saas'])
        self.ready = True
        started = self.request('/api/supervision/saas-retest', {})[1]
        complete = self.wait_state('READY')
        self.assertEqual(self.calls, [complete['run_id']])
        self.assertEqual(complete['run_id'], started['run_id'])
        self.assertEqual(self.request('/api/new', {'name': 'admitted'})[0], 200)
        with self.server.admission.operation():
            self.assertEqual(self.request('/api/supervision/retest', {})[0], 409)
        self.block_probe.clear()
        self.assertEqual(self.request('/api/supervision/retest', {})[0], 200)
        self.assertEqual(self.request('/api/new', {})[0], 503)
        self.assertEqual(self.calls, [complete['run_id']])

    def test_runtime_cold_start_and_readback_recovery_are_held(self):
        from lion_studio.supervision_preferences import write_auto_saas
        write_auto_saas(self.workspace, True)
        runtime_done = Event()
        runtime = Thread(target=runtime_done.wait, args=(5,), daemon=True)
        runtime.start()
        self.addCleanup(runtime_done.set)
        self.server.runtime_bootstrap_thread = runtime
        self.server._development = Mock()
        self.server._development._problem_service = None
        self.server._development._worker_jobs = set()
        self.server._holomosaic = Mock()
        self.server._recovery_pending = True
        self.serve()
        self.assertEqual(self.request('/api/supervision')[1]['error_code'], 'SUPERVISION_WAITING_FOR_RUNTIME')
        self.server.advance_development()
        self.server._development.advance_pending.assert_not_called()
        self.assertEqual(self.calls, [])
        runtime_done.set()
        self.assertTrue(self.enter_probe.wait(3))
        self.server._holomosaic.restore_pending_observations.assert_not_called()
        self.block_probe.set()
        report = self.wait_state('READY')
        self.assertEqual(self.calls, [report['run_id']])
        deadline = time.monotonic() + 2
        while not self.server._development.advance_pending.called and time.monotonic() < deadline:
            time.sleep(.02)
        self.server._holomosaic.restore_pending_observations.assert_called_once()
        self.server._development.advance_pending.assert_called_once()

    def test_default_command_constructs_supervised_composition(self):
        with patch.object(SupervisedStudioServer, 'serve_forever', autospec=True) as serve:
            main(['--port', '0', '--no-browser', '--no-runtime', '--workspace', str(self.workspace)])
        instance = serve.call_args.args[0]
        self.assertIsInstance(instance, SupervisedStudioServer)
        self.assertIsNotNone(instance.admission)
