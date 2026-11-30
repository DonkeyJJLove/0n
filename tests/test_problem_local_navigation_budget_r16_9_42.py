"""Large retained working copies are readable indexes, not clipped input."""
from copy import deepcopy
import unittest
import test_problem_decision_carrier_r16_9_33 as fixtures
from lion_studio.problem_prompt_view import bounded_local_packet


class LocalNavigationBudgetTests(unittest.TestCase):
    def test_selected_literal_input_and_exact_control_scope_survive_navigation(self):
        helper=fixtures.DecisionCarrierTests('runTest');self.addCleanup(helper.doCleanups)
        fixture,service,models,run=helper.start({'literal':'Full indispensable operator input. '*30})
        helper.plan(run,reviewed=True);read=helper.read(fixture,service,run)
        selected={'capability':'source.read','result':deepcopy(read['result']),'read':'/observations/'+read['id']+'/result'}
        supplied={'goal':run['goal'],'focus_ids':['root'],'reference_frame':{'criteria':deepcopy(run['criteria'])},
            'latest_tool_result':selected,'source_work_bindings':[{'obligation_id':'exact-owner-id','paths':['component.js']}],
            'operation_subjects':{'worker_artifact_ids':['implementation'],'data_artifact_ids':[]},
            'repair_frame':{'pinned_ranges':[{'selection':{'path':'component.js','start_line':1,'end_line':1}}]},
            'allowed_action_ids':['source.worker','source.read','context.read'],
            'source_workspace':{'current_files':[{'content':'Unselected retained history. '*1600}]}}
        before=deepcopy(run);value=bounded_local_packet(run,supplied)
        self.assertEqual(value['goal'],run['goal'])
        self.assertEqual(value['input_context']['operator_context'],run['context']['operator_context'])
        self.assertEqual(value['reference_frame']['criteria'],run['criteria'])
        self.assertEqual(value['latest_tool_result'],selected)
        self.assertEqual(value['operation_subjects'],supplied['operation_subjects'])
        self.assertEqual(value['source_work_bindings'],supplied['source_work_bindings'])
        self.assertEqual(value['repair_frame']['pinned_ranges'],supplied['repair_frame']['pinned_ranges'])
        self.assertIn('INDEX_ONLY',value['goal_agenda']['qualification'])
        self.assertEqual(run,before);self.assertEqual(models.calls,[])

    def test_large_operator_input_is_never_hidden_as_history(self):
        helper=fixtures.DecisionCarrierTests('runTest');self.addCleanup(helper.doCleanups)
        literal='Indispensable literal. '*1600
        _,_,_,run=helper.start({'literal':literal})
        value=bounded_local_packet(run,{'goal':run['goal'],'focus_ids':['root']})
        self.assertEqual(value['input_context']['operator_context']['literal'],literal)
        self.assertEqual(value['goal'],run['goal'])


if __name__=='__main__':unittest.main()
