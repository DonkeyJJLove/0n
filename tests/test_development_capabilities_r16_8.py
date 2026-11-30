import unittest
from unittest.mock import patch

from lion_studio.development_capabilities import capability_registry, completion_evidence, static_check_evidence


class CapabilityTests(unittest.TestCase):
    def test_empty_file_does_not_advertise_an_impossible_anchor_patch(self):
        caps = capability_registry([{'path': 'empty.py', 'sha256': 'a'*64}], baseline={'empty.py': ''})
        self.assertFalse(caps['files'][0]['replace_existing'])
        self.assertEqual(caps['files'][0]['limitation'], 'EMPTY_FILE_HAS_NO_PATCH_ANCHOR')

    def test_js_capability_tracks_checker(self):
        pins = [{'path': 'ui.js', 'sha256': 'a'*64}]
        with patch('lion_studio.development_capabilities.shutil.which', return_value=None):
            no = capability_registry(pins)
        with patch('lion_studio.development_capabilities.shutil.which', return_value='/usr/bin/node'):
            yes = capability_registry(pins)
        self.assertFalse(no['files'][0]['replace_existing'])
        self.assertTrue(yes['files'][0]['replace_existing'])
        self.assertNotEqual(no['digest'], yes['digest'])

    def test_existing_text_is_not_behavior_or_syntax_proof(self):
        caps = capability_registry([{'path': 'docs/task.md', 'sha256': 'b'*64}])
        self.assertTrue(caps['files'][0]['replace_existing'])
        self.assertFalse(caps['create_file'])
        self.assertFalse(caps['run_generated_tests'])
        checks = static_check_evidence([{'path': 'docs/task.md'}])
        self.assertEqual(checks['syntax'], 'NOT_EVALUATED')
        self.assertEqual(checks['source_format_and_anchors'], 'PASS')

    def test_applied_source_does_not_prove_arbitrary_goal(self):
        evidence = completion_evidence({'state': 'CHANGES_APPLIED', 'source_effect': 'SOURCE_CHANGED',
            'behavior_verification': {'status': 'PASS', 'qualification': 'NINE_LAUNCHER_CASES'},
            'change_bundle': {'id': 'bundle', 'artifact_digest': 'a'*64}})
        self.assertEqual(evidence['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(evidence['behavioral_tests'], 'PASS')
        self.assertFalse(evidence['goal_verified'])


if __name__ == '__main__': unittest.main()
