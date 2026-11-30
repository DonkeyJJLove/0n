from legacy_native_fixture import use_legacy_native
"""Production native worker orchestration with real broker HTTP and fake renderer.

This proves local transport wiring, not a live SaaS session or inference.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

from lion_studio.server import StudioHTTPServer


@unittest.skipUnless(shutil.which('node'), 'Node is required for the native worker source')
class NativeSaaSWorkerR16Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        source = base / 'source'
        source.mkdir()
        # A tiny real source tree keeps this a transport test rather than a
        # repeated census of the full historical documentation corpus.
        scripts = source / 'tools/holomosaic_browser'
        scripts.mkdir(parents=True)
        original = Path(__file__).resolve().parents[1] / 'tools/holomosaic_browser'
        for name in ('main.cjs', 'ui-readback.cjs'):
            shutil.copyfile(original / name, scripts / name)
        self.server = StudioHTTPServer(('127.0.0.1', 0), base / 'workspace', source_root=source)
        use_legacy_native(self.server)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)
        self.url = 'http://127.0.0.1:' + str(self.server.server_port) + '/'

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)

    def check_mode(self, mode):
        broker = self.server.holomosaic
        conversation = broker.conversation('Native worker fixture')
        plan = broker.plan({'request_id': 'worker-' + mode, 'conversation_id': conversation['id'],
                            'message': 'Zaplanuj rozwój tej gałęzi. Żółć 😀'})
        broker.execute(plan['id'], plan['identity_digest'])
        job = broker.claim(broker.instance)
        if mode == 'recovery':
            broker.event({'instance': broker.instance, 'request_id': plan['id'], 'state': 'SUBMIT_INTENT'})
            broker.event({'instance': broker.instance, 'request_id': plan['id'], 'state': 'SEND_UNKNOWN'})
            broker.recover(plan['id'], 'https://chatgpt.com/c/native-worker-fixture')
            job = broker.claim(broker.instance)
        config = {'studio_url': self.url, 'worker_token': broker.worker_token, 'instance': broker.instance,
                  'project_url': plan['project_url'], 'user_data': 'controlled-fixture-profile',
                  'partition': 'persist:controlled-fixture', 'show': False}
        env = {**os.environ, 'LION_NATIVE_WORKER_FIXTURE_CONFIG': json.dumps(config),
               'LION_NATIVE_WORKER_FIXTURE_JOB': json.dumps(job)}
        fixture = Path(__file__).parent / 'fixtures/native_saas_worker_r16.cjs'
        result = subprocess.run([shutil.which('node'), str(fixture), mode], capture_output=True,
                                text=True, env=env, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['external_saas_sends'], 0)
        return report

    def test_actual_worker_creates_and_reopens_native_thread_before_result(self):
        self.assertGreaterEqual(self.check_mode('success')['checks'], 7)

    def test_recovery_reads_saved_native_thread_without_clicking_send(self):
        self.assertEqual(self.check_mode('recovery')['clicks'], 0)

    def test_failed_click_is_unknown_and_cannot_claim_new_send(self):
        self.check_mode('click-failed')

    def test_payload_mismatch_cannot_become_model_result(self):
        self.check_mode('payload-mismatch')

    def test_operator_draft_is_preserved_and_login_is_reported_before_send(self):
        # Independent workspaces are needed because a draft/login blocker
        # remains durable until an explicit same-request resume.
        self.check_mode('draft-present')

    def test_missing_login_never_clicks_or_consumes_send_count(self):
        self.check_mode('login-required')

    def test_lost_intent_acknowledgement_never_clicks_or_leaves_claimed_hanging(self):
        self.assertEqual(self.check_mode('intent-ack-lost')['clicks'], 0)

    def test_hung_navigation_is_bounded_before_any_send(self):
        self.assertEqual(self.check_mode('navigation-hung')['clicks'], 0)

    def test_hung_renderer_after_intent_becomes_unknown_without_click_or_replay(self):
        self.assertEqual(self.check_mode('renderer-hung-after-intent')['clicks'], 0)

    def test_intent_request_not_recorded_fails_before_click_with_no_consumed_send(self):
        self.assertEqual(self.check_mode('intent-not-recorded')['clicks'], 0)


if __name__ == '__main__':
    unittest.main()
