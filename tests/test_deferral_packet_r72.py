"""Deferral review gets a bounded role packet; model data stays unexecuted."""
from copy import deepcopy
import unittest

from lion_studio import problem_deferral_view as view, problem_decision as decision
from lion_studio import problem_recovery
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.problem_selection import perception
from lion_studio.problem_solving import capability_registration, model_projection, saas_preflight
from lion_studio.store import digest


class DeferralPacketTests(unittest.TestCase):
    def fixture(self):
        from test_problem_generation_control_r16_9_50 import DeferralReviewTests
        helper = DeferralReviewTests('runTest')
        args = {'reason': 'Need to inspect actual source before constructing a candidate.',
            'missing': {'source_path': 'component.js',
                'patch': ['const unverified = document.querySelector("#not-an-observed-selector");']}}
        owner, service, models, state = helper.fixture([helper.decision('problem.defer', args)])
        self.addCleanup(helper.doCleanups)
        state = service.advance(state['id'])['run']
        self.assertEqual(state['deferral_review']['status'], 'REQUIRES_REVIEW')
        return owner, service, models, state

    def packet(self, state, supplied=None):
        control = decision.deferral_review_control(state)
        return view.packet(state, model_projection(state) if supplied is None else supplied,
                           control, control['reviewer_provider'])

    def wire(self, state, packet):
        data = deepcopy(packet)
        subject = perception(state)
        if subject:
            data['subject_binding'] = {key: deepcopy(subject[key]) for key in
                ('selected_artifact', 'ref', 'origin', 'selection_digest', 'materialization_digest', 'read')}
        identifier = 'tiger-' + '1' * 40
        prompt, contract = cognitive_prompt(view.INSTRUCTION, data,
            mission_id=state['program']['mission_id'], call_id=identifier, provider='SAAS',
            recipient_kind='LOGICAL_DRONE', recipient_id='role:' + digest('Recenzent odroczenia')[:24],
            operator_goal=state['goal'])
        return prompt, saas_preflight(state, {'id': identifier, 'purpose': 'REASON',
            'role': 'Recenzent odroczenia', 'prompt': prompt,
            'context_digest': digest({'data': data, 'contract': contract})})

    def test_literal_intent_proposal_and_owner_basis_survive_without_state_mutation(self):
        _, _, models, state = self.fixture()
        before = deepcopy(state)
        packet = self.packet(state)
        self.assertEqual(state, before)
        self.assertEqual(packet['goal'], state['goal'])
        self.assertEqual(packet['frozen_criteria'], state['criteria'])
        self.assertEqual(packet['input_context']['operator_context'], state['context']['operator_context'])
        self.assertEqual(packet['deferral_proposal']['missing'], state['deferral_review']['proposal']['missing'])
        self.assertEqual(packet['deferral_proposal']['reason'], state['deferral_review']['proposal']['reason'])
        self.assertEqual(packet['deferral_proposal']['binding'], decision.deferral_review_control(state))
        self.assertEqual(len(models.calls), 1)
        self.assertEqual(state['artifacts'], {})
        self.assertEqual(state['source_effect'], 'NONE')

    def test_registered_ports_are_not_promoted_past_the_actual_role(self):
        _, _, _, state = self.fixture()
        packet = self.packet(state)
        allowed = capability_registration(state)['current_role_allowed_ids']
        self.assertEqual(packet['allowed_action_ids'], allowed)
        self.assertEqual(set(packet['interfaces']), set(allowed))
        self.assertNotIn('source.worker', allowed)
        for name in ('context.read', 'capability.discover', 'source.discover', 'problem.defer'):
            owner = next(row for row in state['catalog'] if row['id'] == name)
            self.assertEqual(packet['interfaces'][name],
                problem_recovery.compact_interface(name, owner['input_schema']))
        self.assertEqual(packet['interfaces']['goal.plan']['schema_lookup'],
                         {'capability': 'capability.discover', 'arguments': {'id': 'goal.plan'}})
        restricted = self.packet(state, {'allowed_action_ids': ['context.read', 'problem.defer']})
        self.assertEqual(restricted['allowed_action_ids'], ['context.read', 'problem.defer'])
        self.assertNotIn('goal.plan', restricted['interfaces'])

    def test_indexes_resolve_to_actual_owner_roots_and_source_paths_remain_exact(self):
        _, _, _, state = self.fixture()
        packet = self.packet(state)
        original = roots(state)
        self.assertEqual(pointer(original, packet['input_context']['read']), state['context'])
        self.assertEqual(pointer(original, packet['source_index_read']), state['context']['source_index'])
        for name, reference in packet['retained_inputs'].items():
            pointer(original, reference)
        self.assertEqual(packet['selected_sources'], [{'path': 'component.js'}])
        self.assertIn('INDEXES_UNREAD', packet['projection_qualification'])

    def test_wire_is_measured_with_same_literal_packet_before_any_admission(self):
        _, _, models, state = self.fixture()
        before = deepcopy(state)
        prompt, measured = self.wire(state, self.packet(state))
        self.assertLessEqual(len(prompt), 8000)
        self.assertLessEqual(measured['characters'], measured['limit'])
        decoded = prompt_data(prompt)
        self.assertEqual(decoded['deferral_proposal']['missing'], state['deferral_review']['proposal']['missing'])
        self.assertEqual(decoded['input_context']['operator_context'], state['context']['operator_context'])
        self.assertEqual(state, before)
        self.assertEqual(len(models.calls), 1)
        self.assertEqual(measured['api_envelope_validation'], 'PASS_PURE_OWNER_INPUT_VALIDATION')

    def test_large_indispensable_operator_value_is_not_silently_shortened(self):
        _, _, _, state = self.fixture()
        # Model the literal value as a new bound input, not as a changed live
        # mission. The pure packet must preserve it even when sizing refuses.
        state['context']['operator_context']['literal'] = 'Original operator bytes. ' * 400
        state['context_digest'] = digest(state['context'])
        state['deferral_review']['basis_digest'] = decision.deferral_basis(state)
        packet = self.packet(state)
        self.assertEqual(packet['input_context']['operator_context']['literal'],
                         state['context']['operator_context']['literal'])
        prompt, measured = self.wire(state, packet)
        self.assertGreater(measured['characters'], measured['limit'])
        self.assertIn(state['context']['operator_context']['literal'], prompt)

    def test_wrong_peer_and_changed_proposal_are_not_represented_as_a_valid_review(self):
        _, _, _, state = self.fixture()
        control = decision.deferral_review_control(state)
        with self.assertRaisesRegex(ValueError, 'PROVIDER_CHANGED'):
            view.packet(state, {}, control, 'LOCAL')
        wrong = deepcopy(control)
        wrong['proposal_digest'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'PROVIDER_CHANGED'):
            view.packet(state, {}, wrong, 'SAAS')
        with self.assertRaisesRegex(ValueError, 'PROVIDER_CHANGED'):
            view.packet(state, {}, None, 'SAAS')
        state['deferral_review']['proposal']['reason'] = 'A different retained proposal'
        with self.assertRaisesRegex(ValueError, 'PROPOSAL_CHANGED'):
            self.packet(state)

    def test_code_in_missing_data_is_neither_materialized_nor_reclassified(self):
        owner, _, _, state = self.fixture()
        original = (owner.root / 'component.js').read_bytes()
        packet = self.packet(state)
        patch = state['deferral_review']['proposal']['missing']['patch']
        self.assertEqual(packet['deferral_proposal']['missing']['patch'], patch)
        self.assertIn('NOT_CODE_OR_PROOF', packet['deferral_proposal']['qualification'])
        self.assertEqual((owner.root / 'component.js').read_bytes(), original)
        self.assertEqual(state['artifacts'], {})
        self.assertFalse(state['goal_verified'])
        self.assertEqual(state['source_effect'], 'NONE')


if __name__ == '__main__':
    unittest.main()
