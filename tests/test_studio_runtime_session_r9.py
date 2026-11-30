import io
import json
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from lion_studio import runtime_bridge as module
from lion_studio.runtime_bridge import RuntimeBridge, RuntimeBridgeError


class SessionBoundaryR9Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.token = 'test-backend-only-' + 'x' * 40
        (self.workspace / 'token').write_text(self.token)
        self.posts = []
        self.dispatch_error = 'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'
        self.error_flags = {'authority_effect': 'NONE', 'automatic_queue_dispatch': False}
        self.session = {'schema': 'lion.browser-session-observation/v1', 'transport_ready': True,
            'session_observed': 'COMPOSER_OBSERVED', 'session_attestation': 'NOT_ASSERTED',
            'canonical_binding': 'NOT_ASSERTED', 'observation_source': 'UI_HEURISTIC',
            'automatic_queue_dispatch': False, 'authority_effect': 'NONE'}
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def respond(self, code, value):
                raw = json.dumps(value).encode()
                self.send_response(code); self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def do_GET(self):
                if self.headers.get('X-LION-Token') != owner.token:
                    return self.respond(401, {})
                if self.path == '/v1/canonical/status':
                    return self.respond(200, {'schema': 'lion.canonical-saas-dispatch-status/v1',
                        'protocol': module.DISPATCH_SCHEMA, 'turn_lookup_revision': module.TURN_LOOKUP_REVISION, 'consumer_enabled': False,
                        'automatic_queue_dispatch': False, 'send_budget': 1, 'unresolved_count': 0,
                        'source_sha256': 'a'*64, 'authority_effect': 'NONE'})
                self.respond(200, owner.session)
            def do_POST(self):
                if self.headers.get('X-LION-Token') != owner.token:
                    return self.respond(401, {})
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                owner.posts.append((self.path, body))
                if self.path == '/v1/session/open':
                    return self.respond(202, {**owner.session, 'status': 'OPEN_REQUESTED'})
                self.respond(409, {'error': owner.dispatch_error, **owner.error_flags})
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.addCleanup(self.stop_server)
        origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.origin_patch = patch.object(module, 'BROWSER_ORIGIN', origin)
        self.origin_patch.start(); self.addCleanup(self.origin_patch.stop)
        (self.workspace / 'browser_bridge.json').write_text(json.dumps({'schema': 'lion.studio-browser-bridge/v1',
            'url': origin, 'token_file': str(self.workspace / 'token'), 'profile_sha256': 'a'*64}))
        self.bridge = RuntimeBridge(self.workspace)
        self.pins = {'request_id': 'saas-r9-test', 'conversation_id': 'conv-r9', 'request_message_id': 'msg-r9',
            'binding_epoch': 1, 'lane_id': 'lane-saas-r9', 'context_digest': 'b'*64,
            'shared_context_digest': 'c'*64, 'projection_digest': 'd'*64}

    def stop_server(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(3)

    def dispatch(self):
        body = {'schema': module.DISPATCH_SCHEMA, **self.pins,
                'expires_at': (datetime.now(timezone.utc) + timedelta(seconds=90)).isoformat()}
        with patch.object(self.bridge, '_request', return_value={'candidates': [self.pins]}):
            return self.bridge.conversation_browser('dispatch', body)

    def test_session_observation_and_owned_open_have_no_conversation_send(self):
        result = self.bridge.browser_session('status', {})
        self.assertEqual(result['session_observed'], 'COMPOSER_OBSERVED')
        self.assertEqual(result['session_attestation'], 'NOT_ASSERTED')
        self.assertEqual(result['canonical_binding'], 'NOT_ASSERTED')
        self.assertEqual(self.posts, [])
        opened = self.bridge.browser_session('open', {'target': 'login'})
        self.assertEqual(opened['status'], 'OPEN_REQUESTED')
        self.assertEqual(self.posts, [('/v1/session/open', {'target': 'login'})])
        self.assertNotIn(self.token, json.dumps(opened))
        for body in ({'target': 'https://elsewhere.invalid'}, {'target': 'login', 'url': 'https://elsewhere.invalid'}):
            with self.assertRaises(ValueError):
                self.bridge.browser_session('open', body)
        self.assertEqual(len(self.posts), 1)

    def test_healthy_transport_cannot_assert_authenticated_session(self):
        self.session['session_attestation'] = 'AUTHENTICATED'
        result = self.bridge.browser_session('status', {})
        self.assertEqual(result['status'], 'UNAVAILABLE')
        self.assertFalse(result['transport_ready'])
        self.assertEqual(result['session_attestation'], 'NOT_ASSERTED')
        self.assertEqual(self.posts, [])

    def test_only_pinned_pre_admission_busy_codes_allow_explicit_recheck(self):
        for error in ('EXACT_UNRESOLVED_SEND_REQUIRES_READBACK', 'EXACT_UNRESOLVED_ADMISSION_REQUIRES_READBACK',
                      'EXACT_REQUIRES_PAUSED_EXCLUSIVE_CONSUMER', 'EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED'):
            with self.subTest(error=error):
                self.dispatch_error = error
                result = self.dispatch()
                expected = 'WAITING_TURN_READY' if error.endswith('NO_ATTEMPT_ADMITTED') else 'WAITING_TRANSPORT_SLOT'
                self.assertEqual(result['status'], expected)
                self.assertIs(result['attempt_admitted'], False)
                self.assertEqual(result['external_send_count'], 0)
        self.assertEqual(len(self.posts), 4)

    def test_unknown_409_or_wrong_proof_remains_uncertain_and_is_never_resent(self):
        for error, flags in [('ARBITRARY_NO_SEND_CLAIM', self.error_flags),
                             ('EXACT_UNRESOLVED_SEND_REQUIRES_READBACK', {'authority_effect': 'NONE', 'automatic_queue_dispatch': True})]:
            with self.subTest(error=error, flags=flags):
                self.pins['request_id'] += '-x'
                self.dispatch_error, self.error_flags = error, flags
                first = self.dispatch(); count = len(self.posts)
                second = self.dispatch()
                self.assertEqual(first['status'], 'DISPATCH_UNCONFIRMED')
                self.assertTrue(second['idempotent'])
                self.assertEqual(len(self.posts), count)

    def test_runtime_configuration_change_between_plan_and_request_cannot_redirect(self):
        pin = self.bridge.binding()['binding_digest']
        with self.bridge.bound_configuration(pin):
            self.bridge.configure({'gateway_url': 'http://127.0.0.1:18999'})
            with patch.object(module, 'build_opener') as opener:
                with self.assertRaisesRegex(RuntimeBridgeError, 'BINDING_CHANGED_NO_RESEND'):
                    self.bridge._request('gateway', '/api/conversations')
                opener.assert_not_called()
        self.assertNotEqual(pin, self.bridge.binding()['binding_digest'])
        with self.assertRaisesRegex(RuntimeBridgeError, 'BINDING_CHANGED_NO_RESEND'):
            with self.bridge.bound_configuration(pin):
                pass

    def test_per_thread_binding_does_not_serialize_unrelated_healthy_reads(self):
        pin = self.bridge.binding()['binding_digest']
        entered = threading.Event(); release = threading.Event(); result = []
        def read():
            with self.bridge.bound_configuration(pin):
                entered.set(); release.wait(2)
                try:
                    self.bridge._configuration_snapshot()
                except RuntimeBridgeError as error:
                    result.append(str(error))
        thread = threading.Thread(target=read); thread.start()
        self.assertTrue(entered.wait(2))
        self.bridge.configure({'gateway_url': 'http://127.0.0.1:18999'})
        release.set(); thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, ['RUNTIME_BINDING_CHANGED_NO_RESEND'])
        self.assertEqual(self.bridge._configuration_snapshot()['gateway_url'], 'http://127.0.0.1:18999')


if __name__ == '__main__':
    unittest.main()
