"""Prevent automatic history duplication and retain measured sizing feedback."""
from copy import deepcopy
import json
import unittest
from unittest.mock import Mock,patch

from lion_studio import problem_worker as worker,problem_generation as gen
from lion_studio.store import canonical
from lion_studio.problem_semantics import build as semantic_projection
import test_problem_reconnaissance_r16_9_31 as recon_tests
import test_problem_loop_r16_9_24 as loop_tests


class WorkerBudgetTests(unittest.TestCase):
    def test_literal_source_and_explicit_reference_survive_while_automatic_delta_is_indexed(self):
        text='body { color: blue; }\n'
        prior=[{'path':'ui/style.css','edits':[{'old_text':'old','new_text':'new'*2000}]}]
        supplied={'goal':'Full unchanged operator goal.','criteria':[{'expected':'EXACT'}],
            'artifact_id':'code','files':[],
            'refs':{'/problem/source_workspace/original_delta':deepcopy(prior)},
            'source_workspace':{'original_delta':deepcopy(prior)},'goal_obligations':None}
        files=[{'path':'ui/style.css','source_index':0,'content':text,'new_file':False,
            'start_offset':0,'end_offset':len(text)}]
        before=deepcopy(supplied);packet=worker.literal_packet(supplied,files)
        self.assertEqual(packet['files'],files)
        self.assertEqual(packet['refs'],before['refs'])
        self.assertEqual(packet['goal'],before['goal']);self.assertEqual(packet['criteria'],before['criteria'])
        self.assertIn('UNREAD',packet['source_workspace']['original_delta']['delivery'])
        self.assertLess(len(canonical(packet)),len(canonical(before)))
        self.assertEqual(supplied,before)

    def test_size_feedback_names_actual_large_inputs_without_shortening_them(self):
        supplied={'goal':'Literal goal','files':[{'source_index':0,'path':'a.css','content':'x'*1600}],
            'refs':{'/observations/check/result':{'large_receipt':'y'*6000}},'criteria':[]}
        before=deepcopy(supplied);report=worker.input_budget_report(supplied)
        self.assertEqual(report['data_characters'],len(canonical(supplied)))
        self.assertEqual(report['largest_selected_inputs'][0]['pointer'],'/observations/check/result')
        self.assertEqual(report['largest_selected_inputs'][0]['characters'],len(canonical(supplied['refs']['/observations/check/result'])))
        self.assertEqual(report['largest_selected_inputs'][1]['path'],'a.css')
        self.assertEqual(supplied,before)
        self.assertNotIn('PASS',canonical(report))

    def planning(self,provider='SAAS',refused=False):
        owner=loop_tests.ProblemLoopTests('runTest');owner.setUp();self.addCleanup(owner.doCleanups)
        service=owner.service([])
        state=service.prepare({'id':'bounded-planning-route','description':'Modify the selected component.',
            'acceptance_policy':'GOAL_OBLIGATIONS_V1','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':gen.POLICY,'criteria':[]})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        state['reasoning_provider']=provider
        if refused:state['known_provider_refusals']={'SAAS':{'status':'UNAVAILABLE'}}
        reader=recon_tests.ReconnaissanceTests('runTest')
        for index in range(3):reader.read(state,index,content='const value=1;\n')
        state['semantic_cloud']=semantic_projection(state)
        service.models.synthesis_provider=Mock(return_value=('LOCAL',{'status':'OBSERVED'}))
        return service,state

    def test_selected_saas_planning_route_is_not_forced_back_to_local_at_synthesis(self):
        service,state=self.planning();before=deepcopy(state['budget'])
        with patch.object(service,'_new_call',side_effect=lambda *a,**kw:kw):
            call=service._prepare_call(state)
        self.assertEqual(call['role'],'Synteza rozpoznania');self.assertEqual(call['provider'],'SAAS')
        service.models.synthesis_provider.assert_not_called()
        self.assertEqual(state['budget'],before);self.assertIsNone(state['pending'])
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(state['artifacts'],{})

    def test_observed_refusal_still_allows_existing_provider_selection(self):
        service,state=self.planning(refused=True)
        with patch.object(service,'_new_call',side_effect=lambda *a,**kw:kw):
            call=service._prepare_call(state)
        service.models.synthesis_provider.assert_called_once_with('SAAS')
        self.assertEqual(call['provider'],'LOCAL')
        self.assertEqual(state['source_effect'],'NONE')

if __name__=='__main__':unittest.main()
