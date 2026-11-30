"""Coordinator windows retain exact source inputs without duplicating drafts.

These are controlled owner fixtures, not autonomous model quality tests.
"""
from copy import deepcopy
import unittest

import test_problem_mixed_outputs_r16_9_30 as mixed
from lion_studio import problem_solving as solving
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.store import canonical, digest


class IndexedCoordinatorTests(unittest.TestCase):
    def fixture(self):
        fixture = mixed.MixedOutputsTests('runTest')
        self.addCleanup(fixture.doCleanups)
        _, _, _, state = fixture.fixture()
        state['planning_review_policy'] = solving.PLAN_REVIEW_POLICY
        text = 'const literal = "retained exactly";\n' * 240
        state['artifacts']['implementation']['value']['changes'][0]['content'] = text
        state['source_workflow']['original_delta'] = [
            {'path': 'a.py', 'old_text': 'VALUE = 1\n', 'new_text': text}]
        state['source_workflow']['last_delivery'] = {
            'status': 'PROPOSED', 'details': text, 'needs': ['independent behavioral observation']}
        return state, text

    def test_current_files_delta_and_delivery_are_indexed_to_exact_retained_owner_values(self):
        state, text = self.fixture()
        before = deepcopy(state)
        view = solving.model_projection(state)
        source = view['source_workspace']
        self.assertEqual(view['goal'], state['goal'])
        self.assertEqual(view['reference_frame']['criteria'], state['criteria'])
        current = source['current_files'][0]
        self.assertNotIn('content', current)
        self.assertEqual(current['characters'], len(text))
        self.assertEqual(pointer(roots(state), current['read']), text)
        self.assertEqual(pointer(roots(state), source['original_delta']['read']), state['source_workflow']['original_delta'])
        self.assertEqual(pointer(roots(state), source['last_delivery']['read']), state['source_workflow']['last_delivery'])
        self.assertEqual(source['candidate_digest'], digest(state['artifacts']['implementation']))
        self.assertEqual(state, before)

    def test_window_size_does_not_scale_with_copied_current_draft_and_delta(self):
        state, _ = self.fixture()
        short = solving.model_projection(state)
        state['artifacts']['implementation']['value']['changes'][0]['content'] *= 8
        state['source_workflow']['original_delta'][0]['new_text'] *= 8
        state['source_workflow']['last_delivery']['details'] *= 8
        larger = solving.model_projection(state)
        # Character counts and bounded previews may change; literal copies
        # of the expanded draft must not grow the coordinator's working set.
        self.assertLess(abs(len(canonical(larger)) - len(canonical(short))), 500)
        self.assertEqual(len(larger['goal_agenda']['obligations']), 4)

    def test_default_legacy_projection_stays_literal_and_no_review_is_invented(self):
        state, _ = self.fixture()
        state.pop('planning_review_policy')
        view = solving.model_projection(state)
        self.assertIn('content', view['source_workspace']['current_files'][0])
        self.assertNotIn('model_plan_reviews', state)
        self.assertFalse(solving.model_plan_review_required(state))


if __name__ == '__main__':
    unittest.main()
