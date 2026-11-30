from pathlib import Path
import importlib.util
import json
import os
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

class ExactPreparationTests(unittest.TestCase):
    def test_profile_main_metadata_matches_its_exact_file_map(self):
        profile=json.loads((ROOT/'tools/browser_bridge/scoped_profile_r16_5_1.json').read_text())
        self.assertEqual(profile['main_sha256'],profile['files']['src/main.cjs'])
        self.assertEqual(profile['file_count'],len(profile['files']))

    def test_real_desired_and_prepare_with_all_38_pinned_upstream_files(self):
        builder=load('exact_profile_builder',ROOT/'tools/browser_bridge/build_scoped_browser_r16_5_1.py')
        source=Path(os.environ.get('LION_BROWSER_TEST_UPSTREAM',str(builder.EXPECTED_SOURCE)))
        if not source.is_dir():self.skipTest('Exact external 38-file source fixture unavailable')
        old=load('published_bad_profile_builder',ROOT/'tools/browser_bridge/build_scoped_browser_r16_5.py')
        pins=json.loads((ROOT/'tools/browser_bridge/installed_source_pins.json').read_text())
        self.assertEqual(len(pins['files']),38)
        before={r['path']:builder.sha((source/r['path']).read_bytes()) for r in pins['files']}
        self.assertEqual(before,{r['path']:r['sha256'] for r in pins['files']})
        with tempfile.TemporaryDirectory() as temp:
            workspace=Path(temp)/'workspace';workspace.mkdir()
            with patch.object(old,'EXPECTED_SOURCE',source):
                with self.assertRaisesRegex(ValueError,'BROWSER_PROFILE_OUTPUT_DRIFT'):old.desired(workspace)
            with patch.object(builder,'EXPECTED_SOURCE',source),patch.object(builder,'EXPECTED_WORKSPACE',workspace), \
                 patch.object(builder,'owner_guard'),patch.object(builder,'control_port_open',return_value=False):
                target,files,receipt=builder.desired(workspace)
                self.assertEqual(len(files),45);self.assertEqual(receipt['main_sha256'],builder.sha(files['src/main.cjs']))
                plan=builder.prepare(workspace,apply=False)
                self.assertFalse((workspace/'runtime').exists())
                result=builder.prepare(workspace,apply=True)
                self.assertEqual(result['status'],'PREPARED');builder.verify_copy(target,receipt['files'])
                self.assertEqual(builder.prepare(workspace,apply=True)['status'],'ALREADY_PREPARED')
                self.assertFalse(result['launch_performed']);self.assertFalse(result['credentials_read'])
        self.assertEqual(before,{r['path']:builder.sha((source/r['path']).read_bytes()) for r in pins['files']})
