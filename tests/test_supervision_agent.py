"""Diagnostic triage through the actual LOCAL journal and a loopback model fixture."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lion_studio.runtime_bridge import RuntimeBridge
from lion_studio.supervision_agent import analyze_local


class LocalTriageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = SimpleNamespace(store=SimpleNamespace(workspace=Path(folder.name)))
        self.requests = []
        self.answer = {'findings': [{'component': 'saas_e2e', 'inspect_first': 'gateway'}]}
        case = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, body):
                raw = json.dumps(body).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self.reply({'data': [{'id': 'fixture-model', 'owned_by': 'llamacpp',
                                      'meta': {'n_ctx': 8192}}]})

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if self.path == '/apply-template':
                    self.reply({'prompt': 'fixture-template'})
                elif self.path == '/tokenize':
                    self.reply({'tokens': [1] * 200})
                elif self.path == '/v1/chat/completions':
                    case.requests.append(request)
                    self.reply({'model': 'fixture-model', 'id': 'fixture-response',
                                'choices': [{'finish_reason': 'stop', 'message':
                                             {'content': json.dumps(case.answer),
                                              'reasoning_content': 'PRIVATE_REASONING'}}]})
                else:
                    self.send_error(404)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        RuntimeBridge(self.app.store.workspace).configure(
            {'local_model_url': 'http://127.0.0.1:' + str(server.server_port)})
        self.snapshot = {'run_id': 'boot-test', 'components': [
            {'id': 'local', 'status': 'PASS'}, {'id': 'gateway', 'status': 'FAIL'},
            {'id': 'saas_e2e', 'status': 'UNKNOWN', 'summary': 'unsafe private content',
             'evidence': {'action': 'private-action', 'token': 'SECRET'}}]}

    def test_local_hypothesis_bound_to_checks_and_journal_no_second_inference(self):
        first = analyze_local(self.app, self.snapshot)
        self.assertEqual('PASS', first['status'])
        self.assertTrue(first['evidence']['inference_observed'])
        self.assertEqual('fixture-model', first['evidence']['reported_model'])
        self.assertEqual('gateway', first['evidence']['findings'][0]['inspect_first'])
        self.assertEqual(first, analyze_local(self.app, self.snapshot))
        self.assertEqual(1, len(self.requests))
        self.assertNotIn('tools', self.requests[0])
        public = json.dumps([self.requests, first])
        for private in ('unsafe private content', 'private-action', 'SECRET', 'PRIVATE_REASONING'):
            self.assertNotIn(private, public)

    def test_adjudicator_rejects_healthy_or_fabricated_dependencies(self):
        for index, value in enumerate(('local', 'shell')):
            self.snapshot['run_id'] = 'attempt-' + str(index)
            self.answer = {'findings': [{'component': 'saas_e2e', 'inspect_first': value}]}
            analysis = analyze_local(self.app, self.snapshot)
            self.assertEqual('UNKNOWN', analysis['status'])
            self.assertTrue(analysis['evidence']['inference_observed'])
            self.assertNotIn('findings', analysis['evidence'])

    def test_incident_can_be_examined_after_a_successful_probe(self):
        for row in self.snapshot['components']:
            row['status'] = 'PASS'
        self.answer = {'findings': [{'component': 'gateway', 'inspect_first': 'gateway'}]}
        case = [{'component': 'gateway', 'event': 'EXCEPTION', 'code': 'TIMEOUT'}]
        with patch('lion_studio.supervision_agent._session_incidents', return_value=case):
            value = analyze_local(self.app, self.snapshot)
        self.assertEqual(value['status'], 'PASS')
        self.assertEqual(value['evidence']['unresolved'], [])
        self.assertEqual(value['evidence']['findings'][0]['inspect_first'], 'gateway')
        self.assertEqual(self.snapshot['components'][1]['status'], 'PASS')

    def test_healthy_run_requires_empty_model_findings(self):
        for row in self.snapshot['components']:
            row['status'] = 'PASS'
        self.answer = {'findings': []}
        value = analyze_local(self.app, self.snapshot)
        self.assertEqual(value['status'], 'PASS')
        self.assertEqual(value['evidence']['findings'], [])

    def test_unavailable_local_prevents_inference_and_saas_fallback(self):
        self.snapshot['components'][0]['status'] = 'UNKNOWN'
        with patch.object(RuntimeBridge, 'invoke_model') as invoke:
            self.assertEqual('UNKNOWN', analyze_local(self.app, self.snapshot)['status'])
            invoke.assert_not_called()

    def test_project_triage_uses_published_evidence_only_and_checks_generation_after_reply(self):
        private_scope = '/private/project/name'
        first = {'status': 'PARTIAL', 'generation': 7, 'scope': private_scope,
                 'coverage': {'complete': False, 'files_indexed': 5, 'excluded': 2,
                              'diagnostics': ['SECRET_PATH', 'STAT_FAILED:PRIVATE_FILENAME']},
                 'change_counts': {'ADDED': 1, 'UNCERTAIN': 2, 'SECRET_PATH': 9},
                 'changes': [{'kind': 'ADDED', 'path': 'PRIVATE_FILENAME'}]}
        self.app.self_workspace = SimpleNamespace(info=lambda: {'available_self_project': 'self-test'})
        peek = Mock(return_value=first)
        self.app.live_workspace = SimpleNamespace(peek=peek)
        self.answer = {'findings': [{'component': 'project_sources', 'inspect_first': 'project_sources'}]}
        result = analyze_local(self.app, self.snapshot)
        self.assertEqual('PASS', result['status'])
        evidence = result['evidence']
        self.assertTrue(evidence['project_readback']['matched'])
        self.assertIn('project_sources', evidence['unresolved'])
        self.assertEqual(['STAT_FAILED'], evidence['project_observation']['scan_codes'])
        self.assertEqual({'ADDED': 1, 'UNCERTAIN': 2}, evidence['project_observation']['changes'])
        self.assertEqual('NONE', evidence['authority_effect'])
        self.assertEqual([(('self-test',), {}), (('self-test',), {})], peek.call_args_list)
        public = json.dumps([self.requests, result])
        for secret in (private_scope, 'SECRET_PATH', 'PRIVATE_FILENAME'):
            self.assertNotIn(secret, public)
        peek.side_effect = [first, {**first, 'generation': 8}]
        stale = analyze_local(self.app, self.snapshot)
        self.assertEqual('UNKNOWN', stale['status'])
        self.assertTrue(stale['evidence']['inference_observed'])
        self.assertFalse(stale['evidence']['project_readback']['matched'])
        self.assertNotIn('findings', stale['evidence'])
        self.assertEqual(1, len(self.requests))

    def test_healthy_source_change_is_an_observation_and_local_offline_preserves_it(self):
        for row in self.snapshot['components']:
            row['status'] = 'PASS'
        self.app.self_workspace = SimpleNamespace(info=lambda: {'available_self_project': 'self'})
        self.app.live_workspace = SimpleNamespace(peek=lambda _: {
            'status': 'READY', 'generation': 1, 'scope': 'self',
            'coverage': {'complete': True}, 'change_counts': {'MODIFIED': 1}})
        self.answer = {'findings': []}
        result = analyze_local(self.app, self.snapshot)
        self.assertEqual(('PASS', []), (result['status'], result['evidence']['unresolved']))
        self.snapshot['components'][0]['status'] = 'UNKNOWN'
        result = analyze_local(self.app, self.snapshot)
        self.assertEqual('UNKNOWN', result['status'])
        self.assertFalse(result['evidence']['inference_observed'])
        self.assertEqual(1, result['evidence']['project_observation']['generation'])
        self.assertEqual(1, len(self.requests))

    def test_published_project_reaches_actual_loopback_triage(self):
        from lion_studio.live_workspace import LiveWorkspace
        from lion_studio.self_workspace import SelfWorkspace
        from lion_studio.store import Store

        tree = tempfile.TemporaryDirectory()
        self.addCleanup(tree.cleanup)
        source = Path(tree.name)
        (source / 'run_studio.py').write_text('value = 1\n', encoding='utf-8')
        self.app.store = Store(self.app.store.workspace)
        self.app.self_workspace = SelfWorkspace(self.app.store, source)
        pid = self.app.self_workspace.ensure()['available_self_project']
        live = self.app.live_workspace = LiveWorkspace(self.app.self_workspace, include_symbols=False)
        self.addCleanup(live.close)
        live.status(pid)
        deadline = time.monotonic() + 10
        row = live.peek(pid)
        while row['status'] == 'CHECKING' and time.monotonic() < deadline:
            time.sleep(.025)
            row = live.peek(pid)
        self.assertEqual('READY', row['status'], row.get('reason'))
        for component in self.snapshot['components']:
            component['status'] = 'PASS'
        self.answer = {'findings': []}
        result = analyze_local(self.app, self.snapshot)
        evidence = result['evidence']
        self.assertEqual('PASS', result['status'], result)
        self.assertTrue(evidence['inference_observed'])
        self.assertEqual(row['generation'], evidence['project_observation']['generation'])
        self.assertTrue(evidence['project_readback']['matched'])
        self.assertNotIn(str(source), json.dumps([self.requests, result]))

    def test_unbound_answer_cannot_supply_diagnostic_model_confirmation(self):
        with patch.object(RuntimeBridge, 'invoke_model', return_value={
                'provider': 'local_model', 'status': 'COMPLETED', 'answer': '{"findings":[]}'}):
            value = analyze_local(self.app, self.snapshot)
        self.assertFalse(value['evidence']['inference_observed'])
        self.assertEqual(value['status'], 'UNKNOWN')
