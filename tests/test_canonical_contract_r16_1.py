"""Producer/consumer checks for the existing Node session control contract.

The production Node controller and Python HTTP adapter meet across real HTTP.
Native WebContents/window are controlled; these tests send no SaaS request and
do not attest to the account, current browser DOM or connector availability.
"""
import json
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import ProxyHandler, Request, build_opener

from lion_studio import runtime_bridge as module
from lion_studio.runtime_bridge import RuntimeBridge, RuntimeBridgeError


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('node'), 'Node is required for producer/consumer qualification')
class CanonicalNodeSessionContractR16_1Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lion-node-session-contract-')
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.processes = []
        self.addCleanup(self.close_processes)
        self.token = 'canonical-session-contract-token'
        self.token_path = self.workspace / 'service.token'
        self.token_path.write_text(self.token, encoding='utf-8')

    def close_processes(self):
        for process in self.processes:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait(timeout=5)
            for stream in (process.stdout, process.stderr):
                if stream:
                    stream.close()

    def start(self, mutation='none'):
        process = subprocess.Popen([shutil.which('node'), str(ROOT / 'tests/fixtures/canonical_session_contract_r16_1.cjs'), mutation],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.processes.append(process)
        lines = queue.Queue()
        reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            line = lines.get(timeout=10)
        except queue.Empty:
            self.fail('Node controller fixture did not advertise a bounded loopback port')
        self.assertTrue(line, 'Node controller fixture exited before readiness')
        origin = 'http://127.0.0.1:' + str(json.loads(line)['port'])
        (self.workspace / 'browser_bridge.json').write_text(json.dumps({
            'schema': 'lion.studio-browser-bridge/v1', 'url': origin,
            'token_file': str(self.token_path), 'profile_sha256': 'a' * 64}), encoding='utf-8')
        return RuntimeBridge(self.workspace), origin

    def observations(self, origin):
        request = Request(origin + '/fixture/observations', headers={'X-LION-Token': self.token})
        with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
            return json.load(response)

    def test_production_node_open_ack_is_accepted_without_claiming_authentication(self):
        bridge, origin = self.start()
        with patch.object(module, 'BROWSER_ORIGIN', origin):
            opened = bridge.browser_session('open', {'target': 'project'})
            observed = bridge.browser_session('status', {})
        self.assertEqual(opened['schema'], 'lion.browser-session-open/v1')
        self.assertEqual(opened['status'], 'OPEN_REQUESTED')
        self.assertEqual(opened['target'], 'project')
        self.assertTrue(opened['operator_login_required'])
        self.assertEqual(opened['external_send_count'], 0)
        self.assertIs(opened['automatic_queue_dispatch'], False)
        self.assertEqual(opened['authority_effect'], 'NONE')
        self.assertEqual(observed['session_observed'], 'COMPOSER_OBSERVED')
        self.assertEqual(observed['session_attestation'], 'NOT_ASSERTED')
        self.assertEqual(observed['canonical_binding'], 'NOT_ASSERTED')
        self.assertNotIn(self.token, json.dumps(opened))
        calls = self.observations(origin)
        self.assertEqual(calls['navigation'], ['https://chatgpt.com/g/g-p-contract-lion/project'])
        self.assertEqual((calls['selected'], calls['shown'], calls['focused']), (1, 1, 1))
        self.assertFalse(any('/dispatch' in call['path'] or '/chat' in call['path'] for call in calls['requests']))

    def test_login_navigation_uses_only_the_node_owners_fixed_target(self):
        bridge, origin = self.start()
        with patch.object(module, 'BROWSER_ORIGIN', origin):
            opened = bridge.browser_session('open', {'target': 'login'})
        self.assertEqual(opened['target'], 'login')
        self.assertEqual(self.observations(origin)['navigation'], ['https://chatgpt.com/auth/login'])

    def test_foreign_or_effect_claiming_ack_is_rejected(self):
        for mutation in ('wrong_target', 'wrong_schema', 'wrong_authority', 'queue_enabled',
                         'hidden_send', 'hidden_send_boolean', 'wrong_status', 'missing_operator'):
            with self.subTest(mutation=mutation):
                bridge, origin = self.start(mutation)
                with patch.object(module, 'BROWSER_ORIGIN', origin):
                    with self.assertRaises(RuntimeBridgeError):
                        bridge.browser_session('open', {'target': 'project'})
                calls = self.observations(origin)
                self.assertEqual(len(calls['navigation']), 1)
                self.assertEqual(sum(call['method'] == 'POST' for call in calls['requests']), 1)

    def test_invalid_operator_target_is_rejected_before_any_node_request(self):
        bridge, origin = self.start()
        for body in ({'target': 'https://elsewhere.invalid/'}, {'target': 'project', 'url': 'https://elsewhere.invalid/'}, {}):
            with self.subTest(body=body), patch.object(module, 'BROWSER_ORIGIN', origin):
                with self.assertRaises(ValueError):
                    bridge.browser_session('open', body)
        calls = self.observations(origin)
        self.assertEqual(calls['navigation'], [])
        self.assertFalse(any(call['method'] == 'POST' for call in calls['requests']))


class CanonicalProductionCompositionR16_1Tests(unittest.TestCase):
    def setUp(self):
        from lion_studio.server import StudioHTTPServer
        self.temp = tempfile.TemporaryDirectory(prefix='lion-canonical-http-contract-')
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.source = base / 'source'; self.source.mkdir()
        (self.source / 'run_studio.py').write_text('# isolated fixture source\n', encoding='utf-8')
        self.server = StudioHTTPServer(('127.0.0.1', 0), base / 'workspace', source_root=self.source)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)
        self.origin = 'http://127.0.0.1:' + str(self.server.server_port)

    def close_server(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=5)

    def request(self, path, body=None):
        request = Request(self.origin + path,
            data=json.dumps(body).encode('utf-8') if body is not None else None,
            headers={'X-Lion-Token': self.server.token, 'Content-Type': 'application/json'})
        with build_opener(ProxyHandler({})).open(request, timeout=10) as response:
            return response.status, json.load(response)

    def test_default_production_broker_is_canonical_and_does_not_launch_native_worker(self):
        from lion_studio.canonical_saas import CanonicalSaaSBroker
        with patch('lion_studio.holomosaic.subprocess.Popen') as launch:
            broker = self.server.holomosaic
        self.assertIsInstance(broker, CanonicalSaaSBroker)
        self.assertFalse(broker.runtime['native_worker_enabled'])
        self.assertEqual(broker.runtime['transport'], 'CHATGPT_SENTINELX_MCP')
        launch.assert_not_called()

    def test_http_connection_status_reads_without_starting_or_sending(self):
        value = {'schema': 'lion.studio-canonical-connection/v1', 'status': 'BLOCKED',
            'transport': 'CHATGPT_SENTINELX_MCP', 'reason': 'BROWSER_BRIDGE_UNAVAILABLE',
            'authority_effect': 'NONE', 'automatic_queue_dispatch': False}
        with patch('lion_studio.canonical_runtime.observe_existing_stack', return_value=value) as observe, \
                patch.object(self.server, 'start_canonical_connection') as start, \
                patch('lion_studio.holomosaic.subprocess.Popen') as launch:
            status, response = self.request('/api/canonical/status')
        self.assertEqual(status, 200)
        self.assertEqual(response, value)
        observe.assert_called_once()
        start.assert_not_called(); launch.assert_not_called()
        self.assertIsNone(self.server._holomosaic)

    def test_explicit_connect_route_delegates_to_canonical_start_and_preserves_starting_state(self):
        value = {'schema': 'lion.studio-canonical-connection/v1', 'status': 'STARTING',
            'transport': 'CHATGPT_SENTINELX_MCP', 'stage': 'PREPARING_EXISTING_NODE'}
        with patch.object(self.server, 'start_canonical_connection', return_value=value) as start, \
                patch('lion_studio.holomosaic.subprocess.Popen') as launch:
            status, response = self.request('/api/holomosaic/browser/start', {})
        self.assertEqual(status, 200)
        self.assertEqual(response['status'], 'STARTING')
        self.assertEqual(response['transport'], 'CHATGPT_SENTINELX_MCP')
        start.assert_called_once()
        launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
