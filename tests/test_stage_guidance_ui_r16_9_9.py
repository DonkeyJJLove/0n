"""Stage-specific guidance cannot conceal the actual source or proof remedy."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class StageGuidanceUIR1699Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_stage_owner_actions_round_history_and_explicit_effect_boundaries(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/stage_guidance_ui_r16_9_9.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report=json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'],'PASS')
        self.assertEqual(report['checks_count'],10)
        self.assertIn('source_preflight_gap_preserves_round_history_and_exposes_source_correction_without_readback_or_inference_and_preserves_reader',report['checks'])
        self.assertIn('missing_verification_of_worker_child_enables_the_verification_owner_preparation_and_requires_its_own_explicit_start',report['checks'])
        self.assertIn('only_owner_proven_repair_gap_uses_exact_saved_worker_preparation_and_still_requires_separate_start',report['checks'])
        self.assertIn('proved_anchor_rejection_is_labelled_rejected_proposal_and_true_truncation_retains_its_output_limit_label',report['checks'])


if __name__=='__main__':unittest.main()
