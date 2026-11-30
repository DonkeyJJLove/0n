"""Existing authenticated backend routes serving the integrated problem tab."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from lion_studio.server import StudioHTTPServer
from test_problem_loop_r16_9_24 import Models, brief


class ProblemHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name); root = base/'project'; root.mkdir(); (root/'a.py').write_text('value = 1\n')
        self.server = StudioHTTPServer(('127.0.0.1', 0), base/'workspace', source_root=root)
        self.thread = Thread(target=self.server.serve_forever, daemon=True); self.thread.start(); self.addCleanup(self.close)
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)
        self.service = self.server.development.problems; self.service.background = False
        self.models = Models([brief('goal.plan', {'obligations':[
            {'id':'report','kind':'IMPLEMENTATION','description':'Produce the requested report','artifact_id':'report'},
            {'id':'observed','kind':'EVIDENCE','description':'Observe its retained answer','artifact_id':'report',
             'check':{'path':'/report/value/answer','predicate':{'op':'equals','value':'observed'}}}]}),
            brief('artifact.propose', {'id': 'report', 'kind': 'REPORT', 'value': {'answer': 'observed'}}),
            brief('evidence.check',{'checks':[{'path':'/report/value/answer','predicate':{'op':'equals','value':'observed'}}]}),
            brief('problem.finish', {'artifact_id': 'report', 'summary': 'Retained report'})])
        self.service.models = self.models

    def close(self):
        self.server.shutdown(); self.thread.join(timeout=5); self.server.server_close()

    def request(self, path, body=None, token=None):
        headers = {'Content-Type': 'application/json', 'X-Lion-Token': token or self.server.token} if body is not None else {}
        with urlopen(Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                             headers=headers), timeout=30) as response:
            raw = response.read()
            return json.loads(raw) if response.headers.get('Content-Type', '').startswith('application/json') else raw

    def test_prepare_start_status_and_history_use_actual_server_routes(self):
        run = self.request('/api/development/problem/prepare', {'id': 'http-problem', 'description': 'Prepare a report'})['run']
        self.request('/api/development/problem/run?id=http-problem')
        self.assertEqual(self.models.calls, [])
        self.assertIn(b'problemScene', self.request('/problem-solving.js'))
        self.request('/api/development/problem/start', {'id': run['id'], 'expected_digest': run['digest']})
        for _ in range(8): self.service.advance(run['id'])
        actual = self.request('/api/development/problem/run?id=http-problem')['run']
        self.assertEqual(actual['state'], 'RESULT_READY')
        self.assertTrue(actual['declared_outcome_verified'])
        count = len(self.models.calls)
        self.request('/api/development/problem/run?id=http-problem')
        self.assertEqual(len(self.models.calls), count)
        self.assertEqual(self.request('/api/development/problem/runs')['items'][0]['id'], run['id'])

    def test_problem_routes_keep_existing_auth_and_exact_start_binding(self):
        with self.assertRaises(HTTPError) as denied:
            self.request('/api/development/problem/prepare', {'id': 'bad-auth', 'description': 'Report'}, token='invalid')
        self.assertEqual(denied.exception.code, 403)
        run = self.request('/api/development/problem/prepare', {'id': 'bound-http', 'description': 'Report'})['run']
        with self.assertRaises(HTTPError) as stale:
            self.request('/api/development/problem/start', {'id': run['id'], 'expected_digest': '0'*64})
        self.assertEqual(stale.exception.code, 409)
        self.assertEqual(self.models.calls, [])


if __name__ == '__main__': unittest.main()
