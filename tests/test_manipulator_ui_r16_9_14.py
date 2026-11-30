"""Production UI code under the same strict DOM surrogate as existing R13 QA."""
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import unittest

from lion_studio.server import Handler


class ManipulatorUIUpgradeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_animation_deltas_visibility_failure_and_explicit_heartbeat(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root/'tests/fixtures/r13_self_model_ui.cjs'), '--input-upgrade'],
                                cwd=root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['qualification'], 'STRICT_DOM_SURROGATE_NOT_BROWSER_OR_LIVE_SAAS')
        for name in ['unchanged_animation_mutations_do_not_repeat_instance_posts',
                     'visibility_changes_send_only_dirty_mounts',
                     'failed_delta_report_keeps_unsent_observations_dirty',
                     'explicit_refresh_and_heartbeat_still_report_live_mounts']:
            self.assertIn(name, report['checks'])

    def test_disconnected_header_or_body_is_recorded_without_second_response(self):
        for at in ['headers', 'body']:
            for error in [ConnectionAbortedError, ConnectionResetError, BrokenPipeError]:
                with self.subTest(at=at, error=error):
                    handler = Handler.__new__(Handler); responses = []; events = []; writes = []
                    handler.server = SimpleNamespace(diagnostics=SimpleNamespace(record=lambda *a, **kw: events.append((a,kw))))
                    handler.send_response = lambda status: responses.append(status)
                    handler.send_header = lambda *args: None
                    def fail(): raise error('fixture closed socket')
                    handler.end_headers = fail if at == 'headers' else lambda: None
                    def write(data):
                        writes.append(data)
                        fail()
                    handler.wfile = SimpleNamespace(write=write)
                    handler.send_json({'ok': True})
                    self.assertEqual(responses, [200])
                    self.assertEqual(len(writes), 0 if at == 'headers' else 1)
                    self.assertTrue(handler.close_connection)
                    self.assertEqual(events[-1][0], ('http', 'CLIENT_DISCONNECTED'))
                    self.assertNotIn('fixture closed socket', str(events))

    def test_serialization_errors_remain_application_errors(self):
        handler = Handler.__new__(Handler)
        with self.assertRaises(TypeError): handler.send_json({'not_json': object()})


if __name__ == '__main__': unittest.main()
