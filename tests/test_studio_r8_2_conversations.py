"""Canonical runtime and paused browser contracts over real fixture HTTP only."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lion_studio.control_plane import ControlPlane
from lion_studio.routing_broker import RoutingBroker
from lion_studio.runtime_bridge import DISPATCH_PINS, DISPATCH_SCHEMA, RuntimeBridge, RuntimeBridgeError
from lion_studio.server import StudioHTTPServer
from lion_studio.workspace_db import connect_workspace


class CanonicalRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / 'workspace'; self.workspace.mkdir()
        self.calls = []; self.messages = []; self.events = []; self.epoch = 1
        self.chat_override = None; self.drop_chat = False; self.accept_before_drop = False
        self.reasoning_only = False; self.browser_enabled = False; self.browser_wrong_id = False
        self.browser_drop = False; self.browser_turn_ready = True; self.candidates = [self.pins()]
        self.transport_marker = True
        self.turn_lookup_revision = "EXACT_REQUEST_TURN_RESOLUTION_V2"
        self.chat_schema_error = False
        self.browser_preparation_refusal = None
        self.chat_gate = None; self.chat_started = threading.Event(); self.null_final = False
        self.truncated_chat = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def out(self, value, code=200):
                raw = json.dumps(value).encode(); self.send_response(code)
                self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(raw)))
                self.end_headers(); self.wfile.write(raw)
            def do_GET(self):
                owner.calls.append(('GET', self.path, None, dict(self.headers)))
                path = urlsplit(self.path).path
                if path == '/health': return self.out({'status': 'ok'})
                if path == '/v1/models': return self.out({'data': [{'id': 'fixture-model'}]})
                if path == '/api/studio/transport':
                    return self.out({'schema': 'lion.studio-canonical-transport/v1', 'status': 'ok', 'transport': 'CHATGPT_SENTINELX_MCP', 'request_field': None, 'request_header': 'X-LION-Studio-SaaS-Transport', 'adapter_revision': 'CANONICAL_HTTP_HEADER_V2', 'http_body_contract': 'UPSTREAM_UNCHANGED', 'selection_scope': 'EXPLICIT_CANONICAL_CHAT_REQUEST', 'global_mediator_heartbeat': False, 'automatic_queue_dispatch': False, 'session_attestation': 'NOT_ASSERTED', 'authority_effect': 'NONE'} if owner.transport_marker else {'status': 'ok'})
                if path == '/api/conversations': return self.out({'conversations': [{'conversation_id': 'cv-A', 'title': 'A'}]})
                if path == '/api/conversations/saas/pending': return self.out({'candidates': owner.candidates})
                if path == '/api/conversations/cv-A': return self.out({'conversation_id': 'cv-A', 'current_binding': {'binding_epoch': owner.epoch}})
                if path.endswith('/messages'): return self.out({'conversation_id': 'cv-A', 'messages': owner.messages})
                if path.endswith('/events'):
                    after = int(parse_qs(urlsplit(self.path).query).get('after', ['0'])[0])
                    return self.out({'conversation_id': 'cv-A', 'binding_epoch': owner.epoch, 'events': owner.events, 'next_cursor': max([after] + [r.get('sequence', 0) for r in owner.events])})
                if path == '/v1/canonical/status':
                    return self.out({'schema': 'lion.canonical-saas-dispatch-status/v1', 'turn_lookup_revision': owner.turn_lookup_revision, 'consumer_enabled': owner.browser_enabled, 'source_sha256': 'a' * 64, 'unresolved_count': 0, 'protocol': DISPATCH_SCHEMA, 'authority_effect': 'NONE', 'send_budget': 1, 'automatic_queue_dispatch': False})
                return self.out({'error': 'fixture missing'}, 404)
            def do_POST(self):
                value = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))))
                owner.calls.append(('POST', self.path, value, dict(self.headers)))
                if self.path == '/api/conversations': return self.out({'conversation_id': 'cv-A', 'title': value['title']})
                if self.path.endswith('/cursor'): return self.out({'conversation_id': 'cv-A', **value})
                if self.path.endswith('/chat'):
                    if owner.chat_schema_error or not isinstance(value, dict) or set(value) - {'message', 'route', 'client_request_id', 'output_language', 'synchronization_checkpoint_digest', 'attachments'}:
                        return self.out({'error': 'model chat schema'}, 400)
                    owner.chat_started.set()
                    if owner.chat_gate is not None: owner.chat_gate.wait(timeout=3)
                    if owner.truncated_chat:
                        self.send_response(200); self.send_header('Content-Length', '200'); self.end_headers(); self.wfile.write(b'{"private":"incomplete'); self.wfile.flush(); self.connection.shutdown(socket.SHUT_RDWR); self.connection.close(); return
                    if owner.drop_chat:
                        if owner.accept_before_drop:
                            owner.messages.append({'message_id': 'msg-user', 'conversation_id': 'cv-A', 'role': 'USER', 'content': value['message'].strip(), 'correlation_id': 'corr-A', 'metadata': {'client_request_id': value['client_request_id'], 'request_route': value['route'], 'canonical_context': True}})
                        self.connection.shutdown(socket.SHUT_RDWR); self.connection.close(); return
                    return self.out(owner.chat_override or {'conversation_id': 'cv-A', 'binding_epoch': owner.epoch, 'route': value['route'], 'state': {'LOCAL': 'LOCAL_COMPLETE', 'SAAS': 'SAAS_QUEUED', 'DUAL': 'DUAL_WAITING'}[value['route']], 'correlation_id': 'corr-A', 'responses': [], 'saas_handoff': {'request_id': 'saas-001'} if value['route'] != 'LOCAL' else None})
                if self.path == '/v1/chat/completions':
                    return self.out({'id': 'completion-a', 'model': 'fixture-model', 'choices': [{'finish_reason': 'length' if owner.reasoning_only else 'stop', 'message': {'content': None if owner.null_final else '' if owner.reasoning_only else 'Tak.', 'reasoning_content': 'PRIVATE REASONING NOT AN ANSWER'}}], 'usage': {'completion_tokens': 32}})
                if self.path == '/v1/canonical/dispatch':
                    if owner.browser_preparation_refusal is not None:
                        return self.out(owner.browser_preparation_refusal, 409)
                    if not owner.browser_turn_ready:
                        return self.out({'error': 'EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED', 'authority_effect': 'NONE', 'automatic_queue_dispatch': False}, 409)
                    if owner.browser_drop:
                        self.connection.shutdown(socket.SHUT_RDWR); self.connection.close(); return
                    result = {key: value[key] for key in DISPATCH_PINS}
                    if 'synchronization_checkpoint_digest' in value: result['synchronization_checkpoint_digest'] = value['synchronization_checkpoint_digest']
                    if owner.browser_wrong_id: result['request_id'] = 'saas-WRONG'
                    return self.out({**result, 'schema': 'lion.canonical-saas-dispatch-once-result/v1', 'consumer_enabled': False, 'automatic_queue_dispatch': False, 'send_budget': 1, 'authority_effect': 'NONE', 'state': 'SEND_ATTEMPTED', 'external_send_count': 1, 'reply_effect': 'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT', 'dispatch_digest': 'd' * 64})
                return self.out({'error': 'fixture missing'}, 404)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=.01), daemon=True); self.thread.start()
        self.addCleanup(self.stop)
        self.origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.bridge = RuntimeBridge(self.workspace)
        self.bridge.configure({s + '_url': self.origin for s in ('gateway', 'mission_control', 'local_model')})
        self.browser_patch = patch('lion_studio.runtime_bridge.BROWSER_ORIGIN', self.origin); self.browser_patch.start(); self.addCleanup(self.browser_patch.stop)
        self.gateway_patch = patch('lion_studio.runtime_bridge.BROWSER_GATEWAY_ORIGIN', self.origin, create=True); self.gateway_patch.start(); self.addCleanup(self.gateway_patch.stop)

    def stop(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=2)

    @staticmethod
    def pins():
        return {'request_id': 'saas-001', 'conversation_id': 'cv-A', 'request_message_id': 'msg-A', 'binding_epoch': 1, 'lane_id': 'lane-SAAS', 'context_digest': '1' * 64, 'shared_context_digest': '2' * 64, 'projection_digest': '3' * 64}

    def request(self, route='SAAS', key='client-A'):
        return {'conversation_id': 'cv-A', 'message': 'Analiza', 'route': route, 'client_request_id': key, 'output_language': 'pl'}

    def chat_posts(self): return [r for r in self.calls if r[0] == 'POST' and r[1].endswith('/chat')]
    def browser_posts(self): return [r for r in self.calls if r[0] == 'POST' and r[1] == '/v1/canonical/dispatch']

    def configure_browser(self):
        secret = Path(self.temp.name) / 'browser-token'; secret.write_text('fixture-secret-do-not-expose')
        (self.workspace / 'browser_bridge.json').write_text(json.dumps({'schema': 'lion.studio-browser-bridge/v1', 'url': self.origin, 'token_file': str(secret), 'profile_sha256': 'a' * 64}))

    def dispatch_request(self):
        return {'schema': DISPATCH_SCHEMA, **self.pins(), 'expires_at': (datetime.now(timezone.utc) + timedelta(seconds=90)).isoformat()}

    def preparation_refusal(self, state='WAITING_TURN_READY'):
        return {'schema': 'lion.canonical-saas-pre-dispatch-refusal/v1',
                'turn_lookup_revision': 'EXACT_REQUEST_TURN_RESOLUTION_V2', **self.pins(),
                'stage': 'EXACT_TURN_PREPARATION', 'state': state,
                'error': 'EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE',
                'attempt_admitted': False, 'external_send_count': 0,
                'authority_effect': 'NONE', 'automatic_queue_dispatch': False,
                'reply_effect': 'NO_SEND_ATTEMPT_ADMITTED',
                'retry_policy': 'EXPLICIT_RECHECK_SAME_REQUEST_ONLY'}

    def test_r9_3_typed_preparation_refusal_preserves_request_and_can_recheck_without_reposting_question(self):
        self.configure_browser()
        self.browser_preparation_refusal = self.preparation_refusal()
        result = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(result['status'], 'WAITING_TURN_READY')
        self.assertFalse(result['attempt_admitted'])
        self.assertEqual(result['turn_preparation']['stage'], 'EXACT_TURN_PREPARATION')
        self.assertEqual(result['turn_preparation']['request_id'], self.pins()['request_id'])
        self.browser_preparation_refusal = None
        delivered = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(delivered['external_send_count'], 1)
        cached = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertTrue(cached['idempotent'])
        self.assertEqual(len(self.browser_posts()), 2)
        self.assertEqual(self.chat_posts(), [])

    def test_r9_3_foreign_preparation_proof_remains_uncertain_and_never_reposts(self):
        self.configure_browser()
        self.browser_preparation_refusal = {**self.preparation_refusal(), 'conversation_id': 'foreign'}
        first = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(first['status'], 'DISPATCH_UNCONFIRMED')
        self.assertNotIn('turn_preparation', first)
        again = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertTrue(again['idempotent'])
        self.assertEqual(len(self.browser_posts()), 1)

    def test_r9_3_typed_identity_block_is_exposed_without_claiming_send(self):
        self.configure_browser()
        self.browser_preparation_refusal = {**self.preparation_refusal('PRE_DISPATCH_BLOCKED'),
            'error': 'EXACT_RELAY_BROKER_SCOPE_MISMATCH'}
        result = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(result['status'], 'PRE_DISPATCH_BLOCKED')
        self.assertFalse(result['attempt_admitted'])
        self.assertEqual(result['external_send_count'], 0)

    def test_r9_3_old_browser_revision_cannot_accept_dispatch(self):
        self.configure_browser()
        self.turn_lookup_revision = None
        observation = self.bridge.conversation_browser('browser-status', {})
        self.assertEqual(observation['status'], 'UNAVAILABLE')
        self.assertEqual(observation['error'], 'BROWSER_BRIDGE_TURN_RESOLUTION_REVISION_MISMATCH')
        with self.assertRaisesRegex(RuntimeBridgeError, 'BROWSER_DISPATCH_NOT_READY'):
            self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(self.browser_posts(), [])

    def test_canonical_list_create_and_scoped_transcript_use_actual_routes(self):
        self.assertEqual(self.bridge.conversations('list', {})['conversations'][0]['conversation_id'], 'cv-A')
        self.assertEqual(self.bridge.conversations('create', {'title': 'Żółć', 'idempotency_key': 'create-A'})['conversation_id'], 'cv-A')
        record = self.bridge.conversations('get', {'conversation_id': 'cv-A'})
        self.assertEqual(record['current_binding']['binding_epoch'], 1)
        self.assertEqual(self.bridge.conversations('messages', {'conversation_id': 'cv-A'})['messages'], [])
        self.assertFalse(any('/activate' in call[1] for call in self.calls))

    def test_queued_is_not_answer_and_exact_accepted_retry_never_reposts(self):
        first = self.bridge.conversations('chat', self.request())
        again = RuntimeBridge(self.workspace).conversations('chat', self.request())
        self.assertEqual(first['status'], 'SAAS_QUEUED'); self.assertTrue(first['pending']); self.assertNotIn('answer', first)
        self.assertTrue(again['submission_replayed']); self.assertEqual(len(self.chat_posts()), 1)
        self.assertEqual(self.bridge.conversations('pending', {'conversation_id': 'cv-A'})['items'][0]['status'], 'SAAS_QUEUED')
        self.assertNotIn('studio_saas_transport', self.chat_posts()[0][2])
        self.assertEqual({key.lower(): val for key, val in self.chat_posts()[0][3].items()}['x-lion-studio-saas-transport'], 'CHATGPT_SENTINELX_MCP')

    def test_r9_2_exact_schema_rejection_has_typed_pre_question_observation(self):
        self.chat_schema_error = True
        with self.assertRaisesRegex(RuntimeBridgeError, '^CANONICAL_CHAT_SCHEMA_REJECTED_NO_ADMISSION$'):
            self.bridge.conversations('chat', self.request())
        rows = self.bridge.conversations('pending', {'client_request_id': 'client-A'})['items']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'REJECTED_BEFORE_SUBMISSION')
        proof = rows[0]['submission_observation']
        self.assertEqual(proof['stage'], 'CANONICAL_HTTP_VALIDATION')
        self.assertFalse(proof['question_submitted'])
        self.assertFalse(proof['legacy_body_marker'])
        self.assertEqual(len(self.chat_posts()), 1)

    def test_r9_2_header_is_scoped_to_canonical_saas_or_dual_post(self):
        for route, path, provider in [('LOCAL', '/api/conversations/cv-A/chat', 'gateway'),
                                       ('SAAS', '/api/chat', 'gateway'),
                                       ('SAAS', '/api/conversations/cv-A/chat', 'local_model')]:
            with self.subTest(route=route, path=path), self.assertRaisesRegex(RuntimeBridgeError, 'HEADER_SCOPE_INVALID'):
                self.bridge._request(provider, path, {'route': route}, saas_transport='CHATGPT_SENTINELX_MCP')
        self.assertFalse(self.calls)

    def test_missing_scoped_transport_marker_never_posts_or_claims_queue(self):
        self.transport_marker = False
        with self.assertRaisesRegex(RuntimeBridgeError, 'SCOPED_SAAS_TRANSPORT_UNAVAILABLE'):
            self.bridge.conversations('chat', self.request())
        self.assertFalse(self.chat_posts()); self.assertEqual(self.bridge.conversations('pending', {})['items'], [])
        with self.assertRaisesRegex(ValueError, 'OPERATION_FIELDS'):
            self.bridge.conversations('chat', {**self.request(), 'studio_saas_transport': 'arbitrary'})

    def test_same_client_id_cannot_be_rebound_to_other_content_or_route(self):
        self.bridge.conversations('chat', self.request())
        for changed in ({'message': 'changed'}, {'route': 'LOCAL'}, {'conversation_id': 'cv-B'}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, 'CLIENT_REQUEST_ID_REUSED'):
                self.bridge.conversations('chat', {**self.request(), **changed})
        self.assertEqual(len(self.chat_posts()), 1)

    def test_uncertain_accepted_post_reconciles_exact_user_without_resending(self):
        self.drop_chat = True; self.accept_before_drop = True
        with self.assertRaises(RuntimeBridgeError): self.bridge.conversations('chat', self.request())
        value = RuntimeBridge(self.workspace).conversations('chat', self.request())
        self.assertEqual(value['state'], 'CANONICAL_REQUEST_OBSERVED'); self.assertTrue(value['pending']); self.assertFalse(value['resubmitted'])
        self.assertEqual(len(self.chat_posts()), 1)

    def test_uncertain_absent_post_is_not_blindly_retried(self):
        self.drop_chat = True
        with self.assertRaises(RuntimeBridgeError): self.bridge.conversations('chat', self.request())
        value = self.bridge.conversations('chat', self.request())
        self.assertEqual(value['state'], 'SUBMISSION_UNCONFIRMED'); self.assertFalse(value['resubmitted']); self.assertEqual(len(self.chat_posts()), 1)

    def test_incomplete_http_response_becomes_uncertain_sanitized_and_not_repeated(self):
        self.truncated_chat = True
        with self.assertRaisesRegex(RuntimeBridgeError, '^RUNTIME_(?:UNAVAILABLE|RESPONSE_INVALID):gateway$'):
            self.bridge.conversations('chat', self.request())
        record = self.bridge.conversations('pending', {})['items'][0]
        self.assertEqual(record['status'], 'SUBMISSION_UNCONFIRMED'); self.assertNotIn('incomplete', json.dumps(record))
        self.assertEqual(self.bridge.conversations('chat', self.request())['state'], 'SUBMISSION_UNCONFIRMED'); self.assertEqual(len(self.chat_posts()), 1)

    def test_concurrent_same_request_is_admitted_once_without_holding_db_during_network(self):
        self.chat_gate = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.bridge.conversations, 'chat', self.request())
            self.assertTrue(self.chat_started.wait(timeout=2))
            try:
                second = RuntimeBridge(self.workspace).conversations('chat', self.request())
                self.assertEqual(second['state'], 'SUBMISSION_IN_PROGRESS'); self.assertEqual(len(self.chat_posts()), 1)
            finally: self.chat_gate.set()
            self.assertEqual(first.result(timeout=3)['state'], 'SAAS_QUEUED')

    def test_wrong_identity_or_route_or_client_readback_is_uncertain(self):
        for index, change in enumerate(({'conversation_id': 'cv-B'}, {'route': 'LOCAL'}, {'client_request_id': 'wrong'})):
            self.chat_override = {'conversation_id': 'cv-A', 'route': 'SAAS', 'state': 'SAAS_QUEUED', 'correlation_id': 'corr-A', **change}
            with self.subTest(change=change), self.assertRaises(RuntimeBridgeError): self.bridge.conversations('chat', self.request(key='client-' + str(index)))
        self.assertTrue(all(r['status'] == 'SUBMISSION_UNCONFIRMED' for r in self.bridge.conversations('pending', {})['items']))

    def test_dual_single_leg_event_is_literal_and_does_not_mark_joined(self):
        self.bridge.conversations('chat', self.request('DUAL'))
        self.events = [{'conversation_id': 'cv-A', 'binding_epoch': 1, 'correlation_id': 'corr-A', 'sequence': 1, 'state': 'DELIVERED', 'lane_id': 'LOCAL', 'response_message': {'role': 'ASSISTANT', 'content': 'Local leg'}}]
        result = self.bridge.conversations('events', {'conversation_id': 'cv-A', 'consumer_id': 'studio-A', 'after': 0})
        record = self.bridge.conversations('pending', {})['items'][0]
        self.assertEqual(result['events'][0]['state'], 'DELIVERED'); self.assertEqual(record['status'], 'DUAL_WAITING')
        self.assertEqual(record['last_observed_event']['lane_id'], 'LOCAL'); self.assertNotIn('answer', record)

    def test_journal_event_update_and_pending_are_gateway_origin_scoped(self):
        self.bridge.conversations('chat', self.request(key='old-client'))
        with connect_workspace(self.workspace) as db:
            row = db.execute("SELECT document FROM runtime_conversation_requests WHERE client_request_id='old-client'").fetchone()
            old = json.loads(row[0]); old['gateway_origin'] = 'http://127.0.0.1:1'
            db.execute("UPDATE runtime_conversation_requests SET document=? WHERE client_request_id='old-client'", (json.dumps(old),))
        self.bridge.conversations('chat', self.request(key='new-client'))
        self.events = [{'conversation_id': 'cv-A', 'sequence': 1, 'correlation_id': 'corr-A', 'state': 'DELIVERED'}]
        self.bridge.conversations('events', {'conversation_id': 'cv-A', 'consumer_id': 'studio-A'})
        self.assertEqual([r['client_request_id'] for r in self.bridge.conversations('pending', {})['items']], ['new-client'])
        with connect_workspace(self.workspace) as db:
            old = json.loads(db.execute("SELECT document FROM runtime_conversation_requests WHERE client_request_id='old-client'").fetchone()[0])
        self.assertNotIn('last_observed_event', old)

    def test_wrong_scope_event_and_cursor_inputs_are_refused(self):
        self.events = [{'conversation_id': 'cv-B', 'sequence': 1, 'state': 'DELIVERED'}]
        with self.assertRaisesRegex(RuntimeBridgeError, 'EVENT_IDENTITY'): self.bridge.conversations('events', {'conversation_id': 'cv-A', 'consumer_id': 'studio-A'})
        for cursor in (-1, True, '2'):
            with self.subTest(cursor=cursor), self.assertRaises(ValueError): self.bridge.conversations('cursor', {'conversation_id': 'cv-A', 'consumer_id': 'studio-A', 'last_sequence': cursor})
        self.assertFalse(any(call[1].endswith('/cursor') for call in self.calls))

    def test_reasoning_only_at_length_is_truncated_failed_provider_outcome(self):
        self.reasoning_only = True
        broker = RoutingBroker(self.workspace); broker._runtime_owner = self.bridge
        result = broker.dispatch({'operation': 'runtime.model.invoke', 'arguments': {'message': 'One word', 'provider': 'local_model', 'model': 'fixture-model', 'max_tokens': 32}})
        self.assertEqual(result['status'], 'FAILED'); self.assertEqual(result['result']['status'], 'TRUNCATED')
        self.assertEqual(result['result']['finish_reason'], 'length')
        self.assertEqual(result['result']['reason'], 'RUNTIME_MODEL_OUTPUT_TRUNCATED')
        self.assertEqual(result['result']['answer'], ''); self.assertNotIn('PRIVATE REASONING', json.dumps(result))

    def test_direct_local_provider_returns_actual_content_without_gateway_chat(self):
        result = self.bridge.invoke_model({'message': 'One word', 'provider': 'local_model', 'model': 'fixture-model', 'max_tokens': 32})
        self.assertEqual(result['answer'], 'Tak.'); self.assertEqual(result['provider'], 'local_model')
        self.assertFalse(self.chat_posts()); self.assertTrue(any(call[1] == '/v1/chat/completions' for call in self.calls))

    def test_null_final_content_with_reasoning_is_no_final_text(self):
        self.null_final = True
        result = self.bridge.invoke_model({'message': 'One word', 'provider': 'local_model', 'model': 'fixture-model', 'max_tokens': 32})
        self.assertEqual(result['status'], 'NO_FINAL_TEXT'); self.assertNotIn('PRIVATE REASONING', json.dumps(result))

    def test_control_plane_exposes_real_canonical_contracts(self):
        broker = RoutingBroker(self.workspace); broker._runtime_owner = self.bridge
        plane = ControlPlane(self.workspace, broker)
        created = plane.post('/api/runtime/conversations/create', {'title': 'A', 'idempotency_key': 'create-A'})
        self.assertEqual(created['conversation_id'], 'cv-A'); self.assertIn('routing_receipt', created)
        queued = plane.post('/api/runtime/conversations/chat', self.request())
        self.assertEqual(queued['state'], 'SAAS_QUEUED')
        self.assertEqual(plane.get('/api/runtime/conversations/messages', {'conversation_id': ['cv-A']}, None)['messages'], [])

    def test_studio_http_prefix_routes_canonical_requests_and_requires_private_token(self):
        broker = RoutingBroker(self.workspace); broker._runtime_owner = self.bridge
        server = StudioHTTPServer(('127.0.0.1', 0), self.workspace, broker)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True); thread.start()
        origin = 'http://127.0.0.1:' + str(server.server_port)
        try:
            with urlopen(origin + '/api/runtime/conversations?limit=20', timeout=3) as response:
                self.assertEqual(json.load(response)['conversations'][0]['conversation_id'], 'cv-A')
            body = json.dumps(self.request()).encode()
            with self.assertRaises(HTTPError) as rejected:
                urlopen(Request(origin + '/api/runtime/conversations/chat', data=body, headers={'Content-Type': 'application/json'}), timeout=3)
            self.assertEqual(rejected.exception.code, 403); self.assertFalse(self.chat_posts())
            with urlopen(Request(origin + '/api/runtime/conversations/chat', data=body, headers={'Content-Type': 'application/json', 'X-Lion-Token': server.token}), timeout=3) as response:
                result = json.load(response)
            self.assertEqual(result['status'], 'SAAS_QUEUED'); self.assertNotIn('answer', result)
            with urlopen(origin + '/api/runtime/conversations/browser-status', timeout=3) as response:
                self.assertEqual(json.load(response)['status'], 'MISSING_CONFIG')
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)

    def test_browser_missing_or_incorrect_contract_never_dispatches(self):
        self.assertEqual(self.bridge.conversation_browser('browser-status', {})['status'], 'MISSING_CONFIG')
        self.configure_browser(); self.browser_enabled = True
        self.assertEqual(self.bridge.conversation_browser('browser-status', {})['status'], 'UNAVAILABLE')
        with self.assertRaisesRegex(RuntimeBridgeError, 'NOT_READY'): self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertFalse(self.browser_posts())

    def test_browser_exact_paused_dispatch_uses_backend_token_once_and_is_not_answer(self):
        self.configure_browser()
        status = self.bridge.conversation_browser('browser-status', {})
        self.assertEqual(status['status'], 'SCOPED_DISPATCH_READY'); self.assertEqual(status['saas_readiness'], 'NOT_ATTESTED_BY_BROWSER_ADAPTER')
        result = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        again = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(result['state'], 'SEND_ATTEMPTED'); self.assertNotIn('answer', result); self.assertTrue(again['idempotent'])
        self.assertEqual(len(self.browser_posts()), 1)
        self.assertEqual(self.browser_posts()[0][3]['X-Lion-Token'], 'fixture-secret-do-not-expose')
        self.assertNotIn('fixture-secret', json.dumps(result)); self.assertNotIn('token_file', json.dumps(status))

    def test_browser_exact_candidate_mismatch_or_extra_effect_fields_never_dispatches(self):
        self.configure_browser()
        for change in ({'request_id': 'saas-OTHER'}, {'projection_digest': '4' * 64}, {'binding_epoch': 2}, {'conversation_id': 'cv-B'}):
            with self.subTest(change=change), self.assertRaises(RuntimeBridgeError): self.bridge.conversation_browser('dispatch', {**self.dispatch_request(), **change})
        for change in ({'url': 'http://example.com'}, {'command': 'anything'}, {'prompt': 'text'}, {'expires_at': '2000-01-01T00:00:00Z'}):
            with self.subTest(change=change), self.assertRaises(ValueError): self.bridge.conversation_browser('dispatch', {**self.dispatch_request(), **change})
        self.assertFalse(self.browser_posts())

    def test_browser_duplicate_or_overbounded_candidate_page_never_dispatches(self):
        self.configure_browser()
        for count in (2, 129):
            self.candidates = [self.pins()] * count
            with self.subTest(count=count), self.assertRaises(RuntimeBridgeError):
                self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertFalse(self.browser_posts())

    def test_browser_wrong_readback_is_uncertain_and_never_reposted(self):
        self.configure_browser(); self.browser_wrong_id = True
        result = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(result['state'], 'DISPATCH_UNCONFIRMED'); self.assertEqual(result['external_send_count'], 'UNKNOWN')
        again = RuntimeBridge(self.workspace).conversation_browser('dispatch', self.dispatch_request())
        self.assertTrue(again['idempotent']); self.assertFalse(again['resubmitted']); self.assertEqual(len(self.browser_posts()), 1)

    def test_browser_cached_receipt_survives_candidate_leaving_queue_and_gateway_change_is_refused(self):
        self.configure_browser(); self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.candidates = []
        self.assertTrue(self.bridge.conversation_browser('dispatch', self.dispatch_request())['idempotent'])
        self.bridge.configure({'gateway_url': 'http://127.0.0.1:1'})
        with self.assertRaisesRegex(RuntimeBridgeError, 'GATEWAY_ORIGIN_MISMATCH'):
            self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(len(self.browser_posts()), 1)

    def test_browser_disconnected_attempt_is_uncertain_no_second_send(self):
        self.configure_browser(); self.browser_drop = True
        result = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(result['state'], 'DISPATCH_UNCONFIRMED')
        self.bridge.conversation_browser('dispatch', self.dispatch_request()); self.assertEqual(len(self.browser_posts()), 1)

    def test_browser_proven_no_attempt_turn_preflight_can_be_explicitly_rechecked(self):
        self.configure_browser(); self.browser_turn_ready = False
        waiting = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(waiting['state'], 'WAITING_TURN_READY'); self.assertFalse(waiting['attempt_admitted']); self.assertEqual(waiting['external_send_count'], 0)
        self.browser_turn_ready = True
        result = self.bridge.conversation_browser('dispatch', self.dispatch_request())
        self.assertEqual(result['state'], 'SEND_ATTEMPTED'); self.assertEqual(len(self.browser_posts()), 2)
        self.assertRegex(self.browser_posts()[0][2]['expires_at'], r'\.\d{3}Z$')


if __name__ == '__main__': unittest.main()
