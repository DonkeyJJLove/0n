"""Saved proof obligations and separate verification admission stay visible."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class SavedCandidateVerificationUIR1697Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_exact_candidate_proof_preview_explicit_activation_and_preserved_readers(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/saved_candidate_verification_ui_r16_9_7.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report=json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'],'PASS')
        self.assertEqual(report['checks_count'],8)
        self.assertIn('captured_missing_predicate_named_provider_and_actual_check_status_are_visible_without_false_pass_or_source_search',report['checks'])
        self.assertIn('prepare_creates_a_linked_child_preview_with_its_budget_and_requires_a_separate_start_without_local_outline_or_replanning',report['checks'])
        self.assertIn('lost_acknowledgement_and_foreign_child_keep_parent_and_reuse_one_exact_preparation_identity_without_activation',report['checks'])
        self.assertIn('admitted_and_owner_declared_review_gap_continue_the_exact_child_after_lost_ack_without_regular_preparation',report['checks'])
        self.assertIn('owner_declared_write_readback_validates_child_identity_without_generic_bundle_write_or_model_activation',report['checks'])


if __name__=='__main__':unittest.main()
