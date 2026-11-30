"""I68 transport counterexample; pure representations, no model dispatch."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio import problem_source_navigation as navigation
from lion_studio import problem_verification_view as verification
from lion_studio import development_cad_verification as cad
from lion_studio.cognitive_prompt import cognitive_prompt
from lion_studio.problem_solving import saas_preflight
from lion_studio.store import digest


class SourceTransportTests(unittest.TestCase):
    def captured(self):
        return json.loads((Path(__file__).parent/'fixtures/problem_source_transport_i68.json').read_text(encoding='utf-8'))

    def wire(self, fixture, data, instruction):
        state=fixture['wire_state']
        prompt,contract=cognitive_prompt(instruction,data,mission_id=fixture['mission_id'],
            call_id='tiger-'+'1'*40,provider='SAAS',recipient_kind='LOGICAL_DRONE',
            recipient_id='role:'+digest('Koordynator problemu')[:24],operator_goal=data['goal'])
        return saas_preflight(state,{'id':'tiger-'+'1'*40,'purpose':'REASON',
            'role':'Koordynator problemu','prompt':prompt,'context_digest':digest({'data':data,'contract':contract})})

    def test_actual_source_page_fits_the_unchanged_transport_after_metadata_indexing(self):
        fixture=self.captured();before=deepcopy(fixture['input'])
        old=self.wire(fixture,before,navigation.INSTRUCTION)
        after=navigation.transport_packet({},before)
        new=self.wire(fixture,after,navigation.TRANSPORT_INSTRUCTION)
        self.assertGreater(old['characters'],7000)
        self.assertLessEqual(new['characters'],7000)
        self.assertEqual(new['limit'],7000)
        self.assertEqual(new['api_envelope_validation'],'PASS_PURE_OWNER_INPUT_VALIDATION')
        self.assertEqual(fixture['input'],before)

    def test_full_intent_selected_source_and_scope_survive(self):
        before=self.captured()['input'];after=navigation.transport_packet({},before)
        for key in ('goal','reference_frame','input_context','latest_tool_result',
                'allowed_action_ids','budget_remaining','input_delivery','worker_input_need',
                'reference_policy','reference_binding_digest','source_selection_encoding','decision_port'):
            self.assertEqual(after[key],before[key],key)
        for key in ('description','paths'):
            self.assertEqual(after['work_focus']['work'][key],before['work_focus']['work'][key])
        self.assertEqual(after['candidate_observation']['status'],'FAIL')
        self.assertEqual(after['candidate_observation']['read'],before['candidate_observation']['read'])
        self.assertEqual(after['candidate_observation']['failed_case_count'],1)
        self.assertIn('UNREAD',after['candidate_observation']['delivery'])

    def test_explicit_receipt_and_navigation_reads_are_literal_selected_input(self):
        before=self.captured()['input']
        for body in ({'case':'observed-failure','status':'FAIL','observed':{'size':248}},
                {'items':[{'line':17,'needle':'function current'}],'complete':True}):
            before['latest_tool_result']={'capability':'context.read','read':'@delivery',
                'result':{'status':'OBSERVED','value':body}}
            after=navigation.transport_packet({},before)
            self.assertEqual(after['latest_tool_result'],before['latest_tool_result'])

    def test_an_indispensably_large_selected_source_still_fails_transport_sizing(self):
        fixture=self.captured();before=fixture['input']
        before['latest_tool_result']['result']['content']='Literal selected source. '*500
        after=navigation.transport_packet({},before)
        self.assertEqual(after['latest_tool_result'],before['latest_tool_result'])
        self.assertGreater(self.wire(fixture,after,navigation.TRANSPORT_INSTRUCTION)['characters'],7000)

    def test_nonmatching_work_identity_is_not_silently_replaced(self):
        before=self.captured()['input'];before['work_focus']['work']['id']='actual-literal-work'
        after=navigation.transport_packet({},before)
        self.assertEqual(after['work_focus']['work']['id'],'actual-literal-work')

    def test_indexing_is_idempotent_and_does_not_turn_a_failure_into_approval(self):
        before=self.captured()['input'];after=navigation.transport_packet({},before)
        self.assertEqual(navigation.transport_packet({},after),after)
        self.assertNotIn('approved_for_work_candidate',after)
        self.assertNotIn('goal_verified',after)
        self.assertNotIn('source_effect',after)


class ConfigurationMeaningTests(unittest.TestCase):
    def test_registered_optional_field_meaning_survives_multichecker_indexing(self):
        import test_problem_verification_scope_r16_9_50 as previous
        helper=previous.CheckerProjectionTests('runTest')
        _,supplied=helper.packet()
        selected=next(row for row in supplied['registered_checkers'] if row['id']==cad.POLICY)
        selected['contract']['test_data']=deepcopy(cad.CONTRACT['test_data'])
        state={'observations':[previous.checker_observation(cad.POLICY)]}
        before=deepcopy(supplied);after=verification.saas_packet(state,supplied)
        actual=next(row for row in after['registered_checkers'] if row['id']==cad.POLICY)
        self.assertEqual(actual['configuration_semantics'],cad.CONTRACT['test_data'])
        self.assertIn('configuration {}',actual['configuration_semantics']['width_ratio'])
        self.assertEqual(supplied,before)

    def test_omitting_the_optional_ratio_is_valid_and_no_exact_value_is_invented(self):
        from lion_studio.problem_verifiers import providers
        from lion_studio.communication_contracts import validate
        schema=providers()[cad.POLICY]['configuration_schema']
        self.assertEqual(validate({},schema),{})
        self.assertEqual(cad.specification({'provider':cad.POLICY,'width_ratio':None})['width_ratio'],None)


if __name__=='__main__':unittest.main()
