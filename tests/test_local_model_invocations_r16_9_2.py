"""Exact local generation receipts through real loopback HTTP and broker owners.

The provider is a bounded inert fixture. No real model, SaaS, mission, or user
project is contacted. Provider reasoning and private raw bytes never reach UI.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from lion_studio.control_plane import ControlPlane
from lion_studio.local_model_invocations import LocalModelInvocations
from lion_studio.routing_broker import RoutingBroker
from lion_studio.runtime_bridge import RuntimeBridge, RuntimeBridgeError
from lion_studio.workspace_db import connect_workspace


class SimulatedProcessExit(BaseException):
    pass


class LocalModelInvocationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / 'workspace'
        self.requests = []; self.context_tokens = 2048; self.input_tokens = 1000
        self.response = {'id': 'fixture-response-exact', 'model': 'fixture-model',
            'choices': [{'message': {'content': '{"title":"partial', 'reasoning_content': 'PRIVATE_REASONING'}, 'finish_reason': 'length'}],
            'usage': {'prompt_tokens': 1000, 'completion_tokens': 984, 'total_tokens': 1984}}
        self.http_status = 200; self.disconnect = False; self.hold = None; self.entered = threading.Event()
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def reply(self, value, code=200):
                raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode('utf-8')
                self.send_response(code); self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def do_GET(self):
                owner.requests.append(('GET', self.path, None))
                if self.path == '/v1/models':
                    return self.reply({'data': [{'id': 'fixture-model', 'owned_by': 'llamacpp', 'meta': {'n_ctx': owner.context_tokens}}]})
                return self.reply({'status': 'ok'})
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                owner.requests.append(('POST', self.path, body))
                if self.path == '/apply-template': return self.reply({'prompt': 'exact-template'})
                if self.path == '/tokenize': return self.reply({'tokens': [1] * owner.input_tokens})
                if self.path != '/v1/chat/completions': return self.reply({'error': 'no route'}, 404)
                owner.entered.set()
                if owner.hold is not None: owner.hold.wait(timeout=5)
                if owner.disconnect:
                    self.close_connection = True
                    return
                return self.reply(owner.response, owner.http_status)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.addCleanup(self.stop)
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)
        self.bridge = RuntimeBridge(self.workspace)
        self.bridge.configure({'local_model_url': self.url})
        self.binding = self.bridge.binding()['binding_digest']

    def stop(self):
        if self.hold is not None: self.hold.set()
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=5)

    def arguments(self, identifier='outline-fixture-1'):
        return {'provider': 'local_model', 'message': 'LPCL/1.2 exact original objective and source evidence',
            'output_language': 'pl', 'max_tokens': 2048, 'timeout_seconds': 20,
            'reasoning_effort': 'low', 'response_format': 'json_object', 'instruction_profile': 'LOCAL_TASK_OUTLINE_V1',
            '_local_invocation_id': identifier, '_local_invocation_context_digest': 'c' * 64}

    def selected(self, identifier='outline-fixture-1'):
        return {'invocation_id': identifier, 'invocation_context_digest': 'c' * 64, 'runtime_binding_digest': self.binding}

    def generations(self): return [r for r in self.requests if r[1] == '/v1/chat/completions']

    def test_truncated_response_is_durable_exact_known_result_with_measured_clamp_and_no_reasoning(self):
        result = self.bridge.invoke_model(self.arguments())
        self.assertEqual(result['status'], 'TRUNCATED'); self.assertEqual(result['answer'], '{"title":"partial')
        self.assertTrue(result['model_inference_observed']); self.assertEqual(result['local_invocation']['inference_attempt_count'], 1)
        receipt = result['runtime_model_receipt']
        self.assertEqual((receipt['requested_output_tokens'], receipt['effective_output_tokens']), (2048, 984))
        self.assertEqual(receipt['local_capacity']['input_tokens'], 1000)
        self.assertEqual(receipt['finish_reason'], 'length'); self.assertEqual(receipt['usage']['completion_tokens'], 984)
        self.assertNotIn('PRIVATE_REASONING', json.dumps(result)); self.assertNotIn('reasoning_content', json.dumps(result))
        with connect_workspace(self.workspace) as db:
            raw = db.execute('SELECT response_bytes FROM runtime_local_model_invocations').fetchone()[0]
        self.assertEqual(raw, json.dumps(self.response, ensure_ascii=False).encode('utf-8'))
        self.assertEqual(result['local_invocation']['response_bytes_sha256'], sha256(raw).hexdigest())
        count = len(self.requests)
        self.assertEqual(self.bridge.invoke_model(self.arguments()), result)
        self.assertEqual(self.bridge.model_readback(self.selected()), result)
        restored = RuntimeBridge(self.workspace); restored.configure({'enabled': False, 'local_model_url': 'http://127.0.0.1:1'})
        self.assertEqual(restored.model_readback(self.selected()), result)
        self.assertEqual(len(self.requests), count); self.assertEqual(len(self.generations()), 1)

    def test_raw_commit_before_parse_process_exit_recovers_same_response_without_provider_or_credentials(self):
        token = 'true'
        credential = Path(self.temp.name) / 'credential.txt'; credential.write_text(token)
        self.bridge.configure({'local_model_token_file': str(credential)})
        self.binding = self.bridge.binding()['binding_digest']
        self.response['choices'][0]['message']['content'] = 'exact true final string'
        self.response['flag'] = True
        original = LocalModelInvocations.observe
        def interrupted(journal, *args, **kwargs):
            original(journal, *args, **kwargs)
            if not kwargs.get('parsed') and not kwargs.get('parse_error'):
                raise SimulatedProcessExit('after durable raw commit before JSON parse')
        with patch.object(LocalModelInvocations, 'observe', interrupted), self.assertRaises(SimulatedProcessExit):
            self.bridge.invoke_model(self.arguments())
        with connect_workspace(self.workspace) as db:
            doc = json.loads(db.execute('SELECT document FROM runtime_local_model_invocations').fetchone()[0])
        self.assertIsNone(doc['result']); self.assertNotIn('response_parse_state', doc)
        count = len(self.requests); credential.unlink()
        recovered = RuntimeBridge(self.workspace).model_readback(self.selected())
        self.assertEqual(recovered['status'], 'TRUNCATED'); self.assertEqual(recovered['answer'], 'exact [REDACTED] final string')
        self.assertEqual(recovered['runtime_model_receipt']['effective_output_tokens'], 984)
        self.assertNotIn('PRIVATE_REASONING', json.dumps(recovered)); self.assertEqual(len(self.requests), count)
        self.assertEqual(len(self.generations()), 1)

    def test_exact_identity_and_request_reuse_refuse_without_new_discovery_or_generation(self):
        self.bridge.invoke_model(self.arguments()); count = len(self.requests)
        for body in [{**self.arguments(), 'message': 'different objective'}, {**self.arguments(), 'max_tokens': 4096},
                     {**self.arguments(), '_local_invocation_context_digest': 'd' * 64}]:
            with self.assertRaisesRegex(ValueError, 'INVOCATION_.*(REUSED|MISMATCH)'):
                self.bridge.invoke_model(body)
        for key in ('invocation_id', 'invocation_context_digest', 'runtime_binding_digest'):
            selected = self.selected(); selected[key] = 'different-id' if key == 'invocation_id' else 'd' * 64
            if key == 'invocation_id': self.assertEqual(self.bridge.model_readback(selected)['status'], 'NOT_FOUND')
            else:
                with self.assertRaisesRegex(ValueError, 'IDENTITY_MISMATCH'): self.bridge.model_readback(selected)
        self.assertEqual(len(self.requests), count)

    def test_known_invalid_empty_and_refused_responses_remain_typed_with_one_generation_each(self):
        cases = [(b'{"choices":', 'INVALID_FINAL'), ({'choices': []}, 'INVALID_FINAL'),
            (b'{"choices":[{"message":{"content":"\\ud800"},"finish_reason":"stop"}]}', 'INVALID_FINAL'),
            (b'{"choices":[{"message":{"content":"{}"},"finish_reason":"length","finish_reason":"stop"}]}', 'INVALID_FINAL'),
            (b'{"choices":[{"message":{"content":"{}"},"finish_reason":"stop"}],"usage":{"completion_tokens":NaN}}', 'INVALID_FINAL'),
            ({'choices': [{'message': {'content': ''}, 'finish_reason': 'length'}]}, 'TRUNCATED'),
            ({'choices': [{'message': {'content': None}, 'finish_reason': 'stop'}]}, 'NO_FINAL_TEXT'),
            ({'choices': [{'message': {'content': ''}, 'finish_reason': 'content_filter'}]}, 'REJECTED')]
        for i, (response, status) in enumerate(cases):
            with self.subTest(status=status, i=i):
                self.response = response; identifier = 'known-response-' + str(i)
                result = self.bridge.invoke_model(self.arguments(identifier))
                self.assertEqual(result['status'], status); self.assertTrue(result['local_invocation']['provider_response_observed'])
                self.assertEqual(self.bridge.model_readback(self.selected(identifier)), result)
        self.assertEqual(len(self.generations()), len(cases))

    def test_transport_unknown_is_never_repeated_or_relabelled_as_known_rejection(self):
        self.disconnect = True
        result = self.bridge.invoke_model(self.arguments())
        self.assertEqual(result['status'], 'OUTCOME_UNKNOWN')
        self.assertFalse(result['local_invocation']['provider_response_observed']); self.assertFalse(result['model_inference_observed'])
        count = len(self.requests)
        self.assertEqual(self.bridge.invoke_model(self.arguments()), result)
        self.assertEqual(RuntimeBridge(self.workspace).model_readback(self.selected()), result)
        self.assertEqual(len(self.requests), count); self.assertEqual(len(self.generations()), 1)

    def test_explicit_contract_requires_normal_stop_even_for_syntactically_valid_json(self):
        for i, finish in enumerate((None, 'error', 'cancelled', 'unexpected', 'length', 'stop')):
            with self.subTest(finish=finish):
                self.response = {'model': 'fixture-model', 'choices': [
                    {'message': {'content': '{"schema":"valid-json-is-not-completion-evidence"}'}, 'finish_reason': finish}]}
                result = self.bridge.invoke_model(self.arguments('finish-' + str(i)))
                expected = 'COMPLETED' if finish == 'stop' else 'TRUNCATED' if finish == 'length' else 'INVALID_FINAL'
                self.assertEqual(result['status'], expected)
                self.assertEqual(result['runtime_model_receipt']['finish_reason'], finish)
        self.assertEqual(len(self.generations()), 6)

    def test_http_rejection_and_oversized_transport_body_are_not_successful_final_answers(self):
        self.http_status = 422; self.response = {'error': 'fixture rejection'}
        rejected = self.bridge.invoke_model(self.arguments('http-reject'))
        self.assertEqual(rejected['status'], 'REJECTED'); self.assertFalse(rejected['model_inference_observed'])
        self.assertTrue(rejected['local_invocation']['provider_response_observed'])
        self.http_status = 200; self.response = b'x' * (8 * 1024 * 1024 + 2)
        bounded = self.bridge.invoke_model(self.arguments('oversized-response'))
        self.assertEqual(bounded['status'], 'OUTCOME_UNKNOWN'); self.assertEqual(bounded['answer'], '')
        self.assertFalse(bounded['local_invocation']['response_complete'])
        self.assertEqual(bounded['local_invocation']['response_bytes_count'], 8 * 1024 * 1024 + 1)
        self.assertEqual(len(self.generations()), 2)

    def test_concurrent_same_attempt_has_one_generation_and_late_different_finish_cannot_overwrite(self):
        self.hold = threading.Event()
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.bridge.invoke_model, self.arguments())
            self.assertTrue(self.entered.wait(timeout=3))
            second = RuntimeBridge(self.workspace).invoke_model(self.arguments())
            self.assertEqual(second['status'], 'IN_PROGRESS'); self.assertEqual(len(self.generations()), 1)
            self.hold.set(); result = first.result(timeout=3)
        journal = LocalModelInvocations(self.workspace)
        current = journal.read(self.selected())
        later = journal.finish(self.selected(), {**result, 'status': 'COMPLETED', 'answer': 'late replacement'})
        self.assertEqual(later['result'], current['result'])
        self.assertEqual(self.bridge.model_readback(self.selected()), result)
        with self.assertRaisesRegex(ValueError, 'RESPONSE_CHANGED'):
            journal.observe(self.selected(), b'{"answer":"late different response"}', 200)

    def test_inflight_restart_readback_has_bounded_wait_then_unknown_without_reinvocation(self):
        journal = LocalModelInvocations(self.workspace)
        _, doc = journal.admit(self.selected(), self.arguments(), {'timeout_seconds': 1})
        self.assertEqual(self.bridge.model_readback(self.selected())['status'], 'IN_PROGRESS')
        with connect_workspace(self.workspace) as db:
            doc['started_epoch'] -= 10
            db.execute('UPDATE runtime_local_model_invocations SET document=?', (json.dumps(doc),))
        self.assertEqual(RuntimeBridge(self.workspace).model_readback(self.selected())['status'], 'OUTCOME_UNKNOWN')
        self.assertEqual(self.requests, [])

    def test_preflight_capacity_rejection_and_invalid_identity_do_not_admit_generation(self):
        self.input_tokens = 2000
        with self.assertRaisesRegex(ValueError, 'CONTEXT_EXHAUSTED'): self.bridge.invoke_model(self.arguments())
        self.assertEqual(self.bridge.model_readback(self.selected())['status'], 'NOT_FOUND')
        self.assertEqual(self.generations(), [])
        before = len(self.requests)
        with self.assertRaisesRegex(ValueError, 'INVOCATION_IDENTITY'):
            self.bridge.invoke_model({**self.arguments(), '_local_invocation_context_digest': None})
        self.assertEqual(len(self.requests), before)

    def test_actual_control_plane_preserves_failed_routing_result_and_exact_readback_without_effect(self):
        router = RoutingBroker(self.workspace); router._runtime_owner = self.bridge
        control = ControlPlane(self.workspace, routing=router)
        routed = control.dispatch('runtime.model.invoke', {**self.arguments(), '_expected_runtime_binding_digest': self.binding})
        self.assertEqual(routed['status'], 'FAILED'); self.assertEqual(routed['provider_outcome'], 'TRUNCATED')
        self.assertEqual(routed['receipt']['routing_status'], 'DELIVERED')
        self.assertEqual(routed['result']['status'], 'TRUNCATED'); self.assertEqual(router.get_run(routed['id']), routed)
        count = len(self.requests)
        restored = ControlPlane(self.workspace)
        readback = restored.dispatch('runtime.model.readback', self.selected())
        self.assertEqual(readback['status'], 'FAILED'); self.assertEqual(readback['result'], routed['result'])
        self.assertEqual(readback['receipt']['effects'], 'NONE'); self.assertEqual(len(self.requests), count)

    def test_legacy_local_consumer_retains_typed_truncation_receipt_without_changing_each_call_semantics(self):
        arguments = self.arguments(); arguments.pop('_local_invocation_id'); arguments.pop('_local_invocation_context_digest')
        result = self.bridge.invoke_model(arguments)
        self.assertEqual(result['status'], 'TRUNCATED')
        self.assertTrue(result['runtime_model_receipt']['model_inference_observed'])
        second = self.bridge.invoke_model(arguments)
        self.assertEqual(second['status'], 'TRUNCATED')
        self.assertNotEqual(result['local_invocation']['invocation_id'], second['local_invocation']['invocation_id'])
        self.assertEqual(len(self.generations()), 2)
        self.assertEqual(self.bridge.model_readback(self.selected())['status'], 'NOT_FOUND')


if __name__ == '__main__': unittest.main()
