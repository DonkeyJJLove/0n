"""Worker output classification and owner-bound continuation preserve the reader."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class WorkerOutputUIR1698Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_exact_worker_output_readback_preview_activation_and_preserved_reader(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/worker_output_ui_r16_9_8.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report=json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'],'PASS')
        self.assertEqual(report['checks_count'],8)
        self.assertIn('known_truncation_empty_final_and_measured_capacity_are_visible_without_confusing_output_with_input_or_unknown_delivery',report['checks'])
        self.assertIn('unknown_output_uses_only_owner_declared_exact_readback_and_never_reinfers_or_auto_starts_a_successor',report['checks'])
        self.assertIn('admitted_and_proven_unsent_child_actions_reuse_the_exact_program_without_regular_prepare_fallback',report['checks'])
        self.assertIn('saved_worker_scope_hides_generic_bundle_mutation_and_exposes_only_owner_declared_write_readback',report['checks'])


if __name__=='__main__':unittest.main()
