"""User flow through integrated functional scopes and pinned APIs."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class FunctionalSpacesUIR14Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_scope_editor_history_diff_compendium_and_change_bundle(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/functional_spaces_r14.cjs')],
                                cwd=root, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'STRICT_DOM_SURROGATE_NOT_BROWSER')
        self.assertGreaterEqual(len(report['checks']), 9)
        self.assertGreater(report['request_count'], 25)

    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_pinned_scene_blocks_semantic_effects_but_keeps_geometry(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/functional_scene_guards_r14.cjs')],
                                cwd=root, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(len(report['checks']), 4)

    def test_section_is_inside_main_application(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / 'src/lion_studio/web/index.html').read_text(encoding='utf-8')
        self.assertIn('id="functional-spaces-button"', html)
        self.assertIn('src="/functional-spaces.js"', html)
        self.assertIn('id="functional-space-navigation"', html)
        self.assertNotIn('href="/functional-spaces.html"', html)


if __name__ == '__main__':
    unittest.main()
