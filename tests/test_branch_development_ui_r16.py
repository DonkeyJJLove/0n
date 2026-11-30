"""Qualify production R16 controls and integration, with explicit test limits."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from urllib.request import urlopen

from lion_studio.server import StudioHTTPServer


class BranchDevelopmentUIR16Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_production_client_and_async_mission_controls(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/branch_development_ui_r16.cjs')], cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'CONTROLLED_ASYNC_DOM_SURROGATE_NOT_BROWSER_OR_LIVE_SAAS')
        self.assertEqual(report['checks_count'], 25)
        self.assertIn('single_flight_and_blocked_retry_keep_same_intent_and_show_actual_reason', report['checks'])
        self.assertIn('late_read_and_late_prepare_cannot_replace_new_description_or_new_branch', report['checks'])
        self.assertIn('uncertain_send_has_no_retry_or_new_intent_control', report['checks'])

    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_existing_backend_tab_mount_keeps_frozen_artifact_context(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/branch_development_mount_r16.cjs')], cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'INTEGRATION_BOUNDARY_WITH_STRICT_DOM_NOT_BROWSER_OR_LIVE_SAAS')
        self.assertEqual(report['checks'], 5)

    def test_served_assets_and_semantic_sections_are_available(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source'
            source.mkdir()
            server = StudioHTTPServer(('127.0.0.1', 0), Path(directory) / 'workspace', source_root=source)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = 'http://127.0.0.1:' + str(server.server_port)
                with urlopen(url + '/', timeout=10) as response:
                    index = response.read()
                self.assertIn(b'/branch-development.js', index)
                self.assertIn(b'/branch-development.css', index)
                for asset, marker in [('branch-development.js', b'mountBranchDevelopment'), ('branch-development.css', b'.bd-workspace')]:
                    with urlopen(url + '/' + asset, timeout=10) as response:
                        data = response.read()
                        self.assertEqual(response.status, 200)
                        self.assertIn(marker, data)
                        self.assertNotIn(b'<!doctype html', data.lower())
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=10)
        catalog = json.loads((root / 'src/lion_studio/data/ui_components.json').read_text(encoding='utf-8'))
        by_id = {item['component_id']: item for item in catalog['items']}
        for component, selector in [('ui:backend.development', '#bd-workspace'), ('ui:backend.development.progress', '#bd-progress'), ('ui:backend.development.result', '#bd-result')]:
            self.assertIn(selector, by_id[component]['selectors'])
            self.assertEqual(by_id[component]['navigation'], {'kind': 'backend', 'tab': 'FUNCTION'})
            self.assertEqual(by_id[component]['claims_basis'], 'SOURCE_DECLARATION_NOT_EXECUTION')


if __name__ == '__main__':
    unittest.main()
