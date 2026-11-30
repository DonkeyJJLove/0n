"""AUTO review uses another available perspective without changing authority."""
import unittest
from copy import deepcopy
from unittest.mock import Mock

from lion_studio import problem_agenda as agenda,problem_generation as gen
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build
from lion_studio.problem_solving import ProblemSolving


class AutoReviewTests(unittest.TestCase):
    def state(self,policy='AUTO',generation=True,refusal=False):
        import test_problem_loop_r16_9_24 as f
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        args={'id':'auto-review-route','description':'Calculate and verify the retained data result.',
            'review_provider':policy,'acceptance_policy':agenda.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','criteria':[]}
        if generation:args['coordination_policy']=gen.POLICY
        state=service.prepare(args)['run'];state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        agenda.plan(state,{'obligations':[
            {'id':'value','kind':'IMPLEMENTATION','artifact_id':'result','description':'Retain calculated result'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'result','description':'Check the numeric result'}]})
        if refusal:state['known_provider_refusals']={'SAAS':{'status':'UNAVAILABLE'}}
        state['semantic_cloud']=build(state)
        models.synthesis_provider=Mock(return_value=('SAAS',{'transport_ready_observed':True}))
        return service,state,models

    def test_auto_plan_review_uses_available_saas_without_consuming_an_operation_or_expanding_budget(self):
        service,state,models=self.state();before=deepcopy(state)
        call=service._plan_review_call(state)
        self.assertEqual(call['provider'],'SAAS');self.assertEqual(call['purpose'],'PLAN_REVIEW')
        models.synthesis_provider.assert_called_once_with('LOCAL')
        self.assertEqual(state['budget'],before['budget']);self.assertEqual(state['step'],before['step'])
        self.assertEqual(state['goal_agenda'],before['goal_agenda']);self.assertEqual(models.calls,[])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_explicit_location_known_refusal_and_earlier_programs_keep_their_route(self):
        for policy,generation,refusal,expected in [('LOCAL',True,False,'LOCAL'),
                ('SAAS',True,False,'SAAS'),('AUTO',True,True,'LOCAL'),('AUTO',False,False,'LOCAL')]:
            with self.subTest(policy=policy,generation=generation,refusal=refusal):
                service,state,models=self.state(policy,generation,refusal)
                call=service._plan_review_call(state)
                self.assertEqual(call['provider'],expected)
                models.synthesis_provider.assert_not_called();self.assertEqual(models.calls,[])
                self.assertEqual(state['source_effect'],'NONE')

    def test_auto_data_designer_receives_the_saas_typed_port_on_its_first_attempt(self):
        service,state,models=self.state()
        service.tools.run(state,{'capability':'artifact.propose','arguments':{
            'id':'result','kind':'DATA_RESULT','value':{'answer':10}}})
        state['semantic_cloud']=build(state);before=deepcopy(state['budget'])
        call=service._data_verification_call(state)
        self.assertEqual(call['provider'],'SAAS')
        data=prompt_data(call['prompt'])
        self.assertIn('goal.revise',data['interfaces'])
        self.assertIn('/result/value/answer',[row[0] for row in data['check_path_choices']['rows']])
        models.synthesis_provider.assert_called_once_with('LOCAL')
        self.assertEqual(list(state['data_verification_design_attempts'].values()),[1])
        self.assertEqual(state['budget'],before);self.assertEqual(models.calls,[])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
