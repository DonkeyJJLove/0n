"""Background owner startup and explicit login, through actual server routes."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener

from lion_studio.server import StudioHTTPServer


class BackgroundLoginTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='background-login-r162-')
        self.addCleanup(temp.cleanup)
        source = Path(temp.name) / 'source'; source.mkdir()
        (source / 'run_studio.py').write_text('# fixture\n', encoding='utf-8')
        self.server = StudioHTTPServer(('127.0.0.1', 0), Path(temp.name) / 'workspace', source_root=source)
        self.addCleanup(self.server.server_close)
        self.calls = []
        calls = self.calls
        class Control:
            routing = None
            def dispatch(self, operation, arguments):
                calls.append((operation, deepcopy(arguments)))
                return {'result': {'schema': 'lion.browser-session-open/v1', 'status': 'OPEN_REQUESTED',
                    'target': 'login', 'operator_login_required': True,
                    'automatic_queue_dispatch': False, 'external_send_count': 0, 'authority_effect': 'NONE'}}
        self.server._control = Control()
        from lion_studio.canonical_runtime import BACKGROUND_REVISION
        profile = patch('lion_studio.canonical_runtime._template', return_value={
            'services':[{'id':'browser_bridge','health_equals':{'source_sha256':'a'*64}}]})
        profile.start(); self.addCleanup(profile.stop)
        self.ready = {'status': 'READY', 'transport': 'CHATGPT_SENTINELX_MCP',
            'browser': {'status': 'SCOPED_DISPATCH_READY', 'source_sha256':'a'*64,
                        'background_revision':BACKGROUND_REVISION}}

    def pending_startup(self):
        release = threading.Event()
        thread = threading.Thread(target=release.wait, daemon=True)
        thread.start(); self.server._canonical_start_thread = thread
        self.addCleanup(release.set)
        return release, thread

    def test_login_during_startup_waits_then_opens_only_login_once(self):
        release, startup = self.pending_startup()
        with patch.object(self.server, 'start_canonical_connection', return_value={'status': 'STARTING'}) as start, \
                patch.object(self.server, 'canonical_status', return_value=self.ready):
            first = self.server.open_canonical_login()
            second = self.server.open_canonical_login()
            self.assertEqual(first['status'], 'STARTING')
            self.assertEqual(second['status'], 'STARTING')
            self.assertEqual(self.calls, [])
            start.assert_called_once_with(show=False)
            release.set(); startup.join(1); self.server._canonical_login_thread.join(2)
        self.assertEqual(self.calls, [('runtime.browser.session.open', {'target': 'login'})])
        self.assertEqual(self.server._canonical_login_state['status'], 'OPEN_REQUESTED')
        self.assertEqual(self.server._canonical_login_state['external_send_count'], 0)

    def test_login_without_ready_node_is_blocked_without_navigation_or_send(self):
        with patch.object(self.server, 'canonical_status', return_value={'status': 'BLOCKED', 'browser':{
                **self.ready['browser'], 'status':'UNAVAILABLE'}}):
            self.server._open_canonical_login()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.server._canonical_login_state['reason'], 'CANONICAL_LOGIN_NODE_NOT_READY')

    def test_authenticated_cold_session_does_not_reopen_login_or_panel(self):
        ready={**self.ready,'session':{'session_observed':'COMPOSER_OBSERVED'}}
        with patch.object(self.server,'canonical_status',return_value=ready):
            self.server._open_canonical_login()
        self.assertEqual(self.calls,[])
        self.assertEqual(self.server._canonical_login_state['status'],'SESSION_ALREADY_OBSERVED')

    def test_close_cancels_login_wait_instead_of_opening_later(self):
        release, startup = self.pending_startup()
        with patch.object(self.server, 'start_canonical_connection', return_value={'status': 'STARTING'}):
            self.server.open_canonical_login()
            self.server.server_close()
            release.set(); startup.join(1); self.server._canonical_login_thread.join(2)
        self.assertFalse(self.server._canonical_login_thread.is_alive())
        self.assertEqual(self.calls, [])

    def test_closed_server_rejects_new_login(self):
        self.server.server_close()
        with self.assertRaisesRegex(ValueError, 'STUDIO_CLOSED'):
            self.server.open_canonical_login()
        self.assertEqual(self.calls, [])

    def serve(self):
        thread = threading.Thread(target=self.server.serve_forever, daemon=True); thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), thread.join(2)))
        return 'http://127.0.0.1:' + str(self.server.server_port)

    def post(self, origin, path, body, token=True):
        headers = {'Content-Type': 'application/json'}
        if token: headers['X-Lion-Token'] = self.server.token
        req = Request(origin + path, data=json.dumps(body).encode(), headers=headers)
        try: response = build_opener(ProxyHandler({})).open(req, timeout=5)
        except HTTPError as error: response = error
        with response: return response.status, json.load(response)

    def test_legacy_connect_http_show_true_still_starts_in_background(self):
        origin = self.serve()
        with patch.object(self.server, 'start_canonical_connection', return_value={'status': 'STARTING'}) as start:
            code, value = self.post(origin, '/api/holomosaic/browser/start', {'show': True})
        self.assertEqual(code, 200); self.assertEqual(value['status'], 'STARTING')
        start.assert_called_once_with(show=False)
        self.assertEqual(self.calls, [])

    def test_login_http_is_explicit_authenticated_and_fixed_target(self):
        origin = self.serve()
        with patch.object(self.server, 'open_canonical_login', return_value={'status': 'STARTING'}) as login:
            self.assertEqual(self.post(origin, '/api/canonical/login', {}, token=False)[0], 403)
            self.assertEqual(self.post(origin, '/api/canonical/login', {'target': 'project'})[0], 400)
            login.assert_not_called()
            code, value = self.post(origin, '/api/canonical/login', {})
        self.assertEqual(code, 200); self.assertEqual(value['status'], 'STARTING')
        login.assert_called_once_with()

    def test_status_read_does_not_trigger_pending_login_or_start(self):
        self.server._canonical_login_state = {'status': 'STARTING', 'target': 'login'}
        with patch('lion_studio.canonical_runtime.observe_existing_stack', return_value=deepcopy(self.ready)), \
                patch.object(self.server, 'start_canonical_connection') as start, \
                patch.object(self.server, 'open_canonical_login') as login:
            value = self.server.canonical_status()
        self.assertEqual(value['login']['status'], 'STARTING')
        start.assert_not_called(); login.assert_not_called()
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
