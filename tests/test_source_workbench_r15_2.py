"""Actual editor module flows, including loopback source-owner integration.

The JavaScript harness is a strict DOM surrogate, not a native browser. It
models textarea value/caret behavior but cannot qualify pixel alignment.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from urllib.request import urlopen

from lion_studio.compatibility_tasks import CompatibilityTasks
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.server import StudioHTTPServer


@unittest.skipUnless(shutil.which("node"), "Node is required for actual browser-module flows")
class SourceWorkbenchR15_2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source, self.workspace = self.base / "source", self.base / "workspace"
        self.source.mkdir()
        lines = ['"""Żółć 😀: editor integration fixture."""', '',
                 'def alpha(value=1):', '    return value + 1', '']
        lines.extend('# context line ' + str(index) for index in range(6, 750))
        lines.extend(['def omega(value=2):', '    return alpha(value)', ''])
        self.original = ('\ufeff' + '\r\n'.join(lines)).encode('utf-8')
        self.path = self.source / 'model.py'
        self.path.write_bytes(self.original)
        (self.source / 'caller.py').write_bytes(b'from model import alpha\n')
        for index in range(83):
            (self.source / f'entry_{index:03}.txt').write_text('isolated chooser fixture\n', encoding='utf-8')
        self.server = StudioHTTPServer(('127.0.0.1', 0), self.workspace, source_root=self.source)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)

    def test_editor_flow_uses_real_source_plans_receipts_and_compatibility(self):
        spaces = OperationalSpaces(self.workspace, self.source)
        member = spaces.index_sources(['model.py'])['items'][0]
        function = spaces.save({'kind': 'FUNCTIONALITY', 'name': 'Editor contract'})['definition']
        scope = spaces.save({'kind': 'SCOPE', 'name': 'Editor sources',
            'functionality_id': function['id'], 'seeds': [member['id']]})['definition']
        spaces.capture(scope['id'], snapshot_role='BASELINE')
        CompatibilityTasks(self.workspace, self.source).save_rule({
            'name': 'Editor save must review callers', 'paths': ['model.py'],
            'events': ['SOURCE_CHANGED'], 'tasks': [
                {'key': 'review-callers', 'title': 'Review alpha callers', 'kind': 'REVIEW'}]})
        root = Path(__file__).resolve().parents[1]
        env = {**os.environ, 'LION_EDITOR_TEST_URL': self.url,
               'LION_EDITOR_TEST_TOKEN': self.server.token}
        result = subprocess.run([shutil.which('node'),
            str(root / 'tests/fixtures/source_workbench_r15_2.cjs')],
            capture_output=True, text=True, env=env, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'ACTUAL_HTTP_WITH_STRICT_DOM_SURROGATE')
        self.assertGreaterEqual(report['checks'], 15)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual((self.source / 'caller.py').read_bytes(), b'from model import alpha\n')
        receipts = self.server.control.routing._source_owner.receipts()
        self.assertEqual(receipts['total'], 2)

    def test_served_editor_imports_and_styles_resolve_to_actual_assets(self):
        # A missing module can otherwise look like a vanished editor: require
        # real JS/CSS responses for the complete local import chain.
        with urlopen(self.url + '/', timeout=20) as response:
            index = response.read()
        with urlopen(self.url + '/source-explorer.css', timeout=20) as response:
            workbench_css = response.read()
        self.assertIn(b'source-editor-button', index)
        self.assertIn(b'source-explorer.js', index)
        self.assertIn(b'source-editor.css', index + workbench_css)
        for relative, expected in [
            ('source-explorer.js', b'mountSourceEditor'),
            ('source-editor.js', b'mountSourceEditor'),
            ('source-editor.css', b'sec-editor'),
            ('source-structure-view.js', b'mountSourceStructure'),
            ('source-explorer.css', b'se-workbench'),
        ]:
            with self.subTest(asset=relative), urlopen(self.url + '/' + relative, timeout=20) as response:
                data = response.read()
                self.assertEqual(response.status, 200)
                self.assertIn(expected, data)
                self.assertNotIn(b'<!doctype html', data.lower())
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_delayed_plan_and_effect_never_discard_a_newer_draft(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'),
            str(root / 'tests/fixtures/source_editor_async_r15_2.cjs')],
            capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'CONTROLLED_ASYNC_DOM_SURROGATE_NOT_BROWSER')
        self.assertGreaterEqual(report['checks'], 15)


if __name__ == '__main__':
    unittest.main()
