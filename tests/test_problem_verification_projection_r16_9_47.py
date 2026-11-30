"""Lossless role factoring; no seeded behavioral verdict or code changes."""
from copy import deepcopy
import unittest
from lion_studio.problem_prompt_view import verification_packet
from lion_studio.problem_tools import action_response_schema


class VerificationProjectionTests(unittest.TestCase):
    def input(self,worker=False):
        ids=['plan:actual:evidence:0','plan:actual:evidence:1']
        paths=['a.py','b.py'];allowed=['source.check','source.read','context.read','goal.revise','problem.defer']
        if worker:allowed.append('source.worker')
        return {'goal':'The complete, unabridged requested behavior.',
            'frozen_criteria':[{'id':'fixed','description':'Preserve operator criterion'}],
            'input_context':{'operator_context':{'literal':'The whole operator context.'}},
            'allowed_action_ids':allowed,'focus_ids':['root'],'finish_artifact_ids':[],
            'verification_focus':{'artifact_ids':['implementation'],'obligation_ids':ids,
                'source_paths':paths,'baseline_paths':paths,'providers':['BOUNDED_PYTHON_FUNCTION_BEHAVIOR_V1']},
            'operation_subjects':{'source_artifact_ids':['implementation'],'implementation_ids':['implementation'],
                'criterion_ids':['fixed'],'snapshot_paths':paths,'behavior_observation_ids':['old-unneeded-read'],
                'data_artifact_ids':[],'data_kinds':['REPORT'],'artifact_value_types':{'implementation':'object'}},
            'interfaces':{'source.check':{'obligation_ids*':{'items':ids},'path*':paths}},
            'bound_source_assets':[{'path':'a.py','content':'long automatic preview '*100,'complete':False,
                'characters':9000,'read':{'capability':'source.read','arguments':{'path':'a.py','artifact_id':'implementation'}}},
                {'path':'b.py','content':'def result(): return 1\n','complete':True}],
            'latest_tool_result':{'observation_ref':'observation:literal','result':{'content':'Exact selected page\n'*100}},
            'latest_observation':{'read':'/observations/observation:literal/result','result':{'content':'A duplicate preview'}},
            'worker_source_inventory':[{'path':'a.py'}],'worker_batch_limit':4,'worker_input_needs':{},
            'source_work_bindings':[],'source_destination_paths':paths,
            'capability_registration':{'phase':'EXECUTION','current_role_allowed_ids':allowed,'other':'Redundant registration summary'}}

    def grammar(self,data):
        return action_response_schema(worker_code=True,workspace=data.get('source_workspace') or {},
            allowed_ids=data['allowed_action_ids'],focus_ids=data['focus_ids'],finish_ids=data['finish_artifact_ids'],
            source_paths=['a.py','b.py'],strict_carrier=True,operation_subjects=data['operation_subjects'],
            verification_focus=data['verification_focus'])

    def test_exact_generation_schema_and_allowed_actions_are_unchanged(self):
        before=self.input();after=verification_packet({},before)
        self.assertEqual(self.grammar(before),self.grammar(after))
        self.assertEqual(before['allowed_action_ids'],after['allowed_action_ids'])
        self.assertEqual(before['verification_focus'],after['verification_focus'])

    def test_literal_selected_input_goal_and_criteria_survive_while_large_automatic_preview_is_indexed(self):
        before=self.input();original=deepcopy(before);after=verification_packet({},before)
        for key in ('goal','frozen_criteria','input_context','latest_tool_result'):
            self.assertEqual(before[key],after[key])
        self.assertEqual(before,original)
        indexed=after['bound_source_assets'][0]
        self.assertNotIn('content',indexed);self.assertIn('INDEX_ONLY',indexed['delivery'])
        self.assertEqual(indexed['read'],before['bound_source_assets'][0]['read'])
        self.assertEqual(after['bound_source_assets'][1],before['bound_source_assets'][1])
        self.assertNotIn('result',after['latest_observation'])

    def test_full_selected_source_is_never_shortened_even_when_it_is_large(self):
        before=self.input();before['latest_tool_result']['result']['content']='Complete selected bytes. '*400
        after=verification_packet({},before)
        self.assertEqual(after['latest_tool_result'],before['latest_tool_result'])

    def test_worker_binding_is_kept_when_this_role_can_repair_construction(self):
        before=self.input(worker=True);after=verification_packet({},before)
        for key in ('worker_source_inventory','worker_batch_limit','worker_input_needs','source_work_bindings','source_destination_paths'):
            self.assertEqual(before[key],after[key])
        self.assertEqual(self.grammar(before),self.grammar(after))

    def test_unrelated_last_observation_is_retained_and_factoring_is_idempotent(self):
        before=self.input();before['latest_observation']['read']='/observations/another/result'
        after=verification_packet({},before)
        self.assertEqual(after['latest_observation'],before['latest_observation'])
        self.assertEqual(verification_packet({},after),after)

    def test_previous_source_page_is_indexed_after_construction_instead_of_forwarded_as_fresh_input(self):
        from lion_studio.problem_reconnaissance import latest_delivery
        row={'id':'source-original','operation':{'capability':'source.read'},'result':{'content':'Original bytes'}}
        state={'observations':[row]};selected=latest_delivery(state)
        self.assertEqual(selected['result']['content'],'Original bytes')
        state['observations'].append({'id':'worker','operation':{'capability':'source.worker'},'result':{'status':'PROPOSED'}})
        self.assertIsNone(latest_delivery(state))
        self.assertEqual(state['observations'][0],row)

    def test_representation_refusal_keeps_exact_selected_page_for_the_new_invocation(self):
        from lion_studio.problem_reconnaissance import latest_delivery
        row={'id':'selected','operation':{'capability':'source.read'},'result':{'content':'Full requested bytes'*300}}
        state={'observations':[row]}
        for capability in ('decision_contract','reasoning_result','cognitive_input_admission'):
            state['observations'].append({'id':capability,'operation':{'capability':capability},'result':{'status':'REJECTED'}})
        self.assertEqual(latest_delivery(state)['result'],row['result'])

    def test_new_explicit_read_reestablishes_literal_delivery_after_a_phase_change(self):
        from lion_studio.problem_reconnaissance import latest_delivery
        rows=[{'id':'old','operation':{'capability':'source.read'},'result':{'content':'Old bytes'}},
            {'id':'plan','operation':{'capability':'goal.plan'},'result':{'status':'PLAN_RETAINED'}},
            {'id':'current','operation':{'capability':'source.read'},'result':{'content':'Explicitly selected current bytes'}}]
        self.assertEqual(latest_delivery({'observations':rows})['result'],rows[-1]['result'])


if __name__=='__main__':unittest.main()
