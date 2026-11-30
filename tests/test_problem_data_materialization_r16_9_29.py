"""Tool facts become proposed data through a bounded cognitive role.

Controlled model choices exercise real owners/reducer/checks, not live AI.
"""
from copy import deepcopy
import unittest
import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda,problem_kernel as kernel
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_semantics import build
from lion_studio.problem_tools import PURE,action_response_schema
from lion_studio.cognitive_prompt import prompt_data


class DataMaterializationTests(unittest.TestCase):
    def prepare(self,proposals=()):
        fixture=fixtures.ProblemLoopTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        models=fixtures.Models(list(proposals));service=ProblemSolving(fixture.owner,models=models,background=False)
        criterion={'id':'mean','description':'Observed mean is ten','check':{'path':'/answer/value/mean','predicate':{'op':'equals','value':10}}}
        run=service.prepare({'id':'data-materialization','description':'Compute the mean of the operator numbers and retain answer.value.mean',
            'context':{'numbers':[5,9,16],'artifact_id':'answer'},'criteria':[criterion]})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        return fixture,service,models,run

    def rows(self):
        return [{'id':'build','kind':'IMPLEMENTATION','description':'Return the numeric result','artifact_id':'answer'},
            {'id':'proof','kind':'EVIDENCE','description':'Observe the exact requested mean','artifact_id':'answer','criterion_ids':['mean']}]

    def observed(self,service,run,*,epistemic='OBS',observer='deterministic:data.aggregate'):
        operation={'capability':'data.aggregate','arguments':{'values':[5,9,16],'operation':'mean'}}
        return kernel.observe(run,operation,service.tools.run(run,operation),observer=observer,epistemic_class=epistemic)

    def ready(self):
        fixture,service,models,run=self.prepare();agenda.plan(run,{'obligations':self.rows()})
        observed=self.observed(service,run);run['semantic_cloud']=build(run);service._save(run)
        return fixture,service,models,run,observed

    def test_materializer_receives_literal_observed_value_and_cannot_recompute_or_verify(self):
        _,service,models,run,observed=self.ready();before=deepcopy(run['artifacts'])
        call=service._artifact_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(call['role'],'Budowniczy wyniku');self.assertEqual(call['purpose'],'REASON')
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['frozen_criteria'],run['criteria'])
        self.assertEqual(data['expected_artifact_ids'],['answer'])
        self.assertEqual(data['retained_tool_results'][0]['result']['value'],10)
        self.assertEqual(data['tool_result_index'][0]['read'],'/observations/'+observed['id']+'/result')
        self.assertFalse(PURE&set(data['allowed_action_ids']))
        self.assertNotIn('evidence.check',data['allowed_action_ids']);self.assertNotIn('problem.finish',data['allowed_action_ids'])
        self.assertEqual(run['artifacts'],before);self.assertFalse(agenda.closure(run)['ready'])
        self.assertEqual(models.calls,[],'Preparing a role does not execute inference or a tool')

    def test_model_assertions_and_source_requirements_do_not_trigger_materializer(self):
        _,service,_,run=self.prepare();agenda.plan(run,{'obligations':self.rows()})
        self.observed(service,run,epistemic='INFER',observer='model:LOCAL')
        self.assertIsNone(service._artifact_call(run))
        self.observed(service,run)
        run['goal_agenda']['obligations'][0]['paths']=['new.md']
        self.assertIsNone(service._artifact_call(run),'A source IMPLEMENTATION belongs to the source worker')

    def test_existing_artifact_and_pending_operation_are_not_overwritten_by_role(self):
        _,service,_,run,_=self.ready()
        run['pending']={'capability':'cognition.delegate'}
        self.assertIsNone(service._artifact_call(run));run['pending']=None
        run['artifacts']['answer']={'id':'answer','kind':'REPORT','value':{}}
        self.assertIsNone(service._artifact_call(run))

    def execute(self,proposals):
        fixture,service,models,run=self.prepare(proposals)
        for _ in range(160):
            run=service.advance(run['id'])['run']
            if run['state'] in kernel.TERMINAL|{'OUTCOME_UNKNOWN'}:return service,models,run
        self.fail('Finite controlled workflow did not settle')

    def test_tool_to_artifact_role_returns_through_normal_owner_checks_and_finish(self):
        proposals=[fixtures.brief('goal.plan',{'obligations':self.rows()}),
            fixtures.brief('data.aggregate',{'values':[5,9,16],'operation':'mean'}),
            fixtures.brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'mean':10}}),
            fixtures.brief('problem.finish',{'artifact_id':'answer','summary':'The retained mean was checked'})]
        _,models,run=self.execute(proposals)
        self.assertEqual(run['state'],'RESULT_READY');self.assertTrue(run['goal_verified'])
        self.assertTrue(run['declared_outcome_verified']);self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual([c['role'] for c in models.calls].count('Budowniczy wyniku'),1)
        self.assertEqual(run['artifacts']['answer']['value'],{'mean':10})
        self.assertTrue(any(o['operation']['capability']=='evidence.check' and o['result']['status']=='PASS' for o in run['observations']))

    def test_three_role_calls_for_same_input_then_normal_coordinator_without_extra_budget(self):
        proposals=[fixtures.brief('goal.plan',{'obligations':self.rows()}),
            fixtures.brief('data.aggregate',{'values':[5,9,16],'operation':'mean'})]
        proposals.extend(fixtures.brief('context.read',{'pointer':'/operator_context/numbers','offset':n,'limit':1}) for n in range(3))
        proposals.extend([fixtures.brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'mean':10}}),
            fixtures.brief('problem.finish',{'artifact_id':'answer','summary':'Materialized and checked'})])
        _,models,run=self.execute(proposals)
        self.assertEqual(run['state'],'RESULT_READY')
        self.assertEqual([c['role'] for c in models.calls].count('Budowniczy wyniku'),3)
        self.assertEqual(list(run['artifact_materialization_attempts'].values()),[3])
        self.assertEqual(run['model_calls'],len(models.calls));self.assertLessEqual(run['step'],run['budget']['max_steps'])


if __name__=='__main__':unittest.main()
