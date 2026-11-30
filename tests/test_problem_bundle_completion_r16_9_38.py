"""A declared result bundle closes through real checks and separate critique.

Controlled reviews test lifecycle gates; no live model success is inferred.
"""
from copy import deepcopy
import unittest
import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio.problem_solving import ProblemSolving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest


class BundleCompletionTests(unittest.TestCase):
    def ready(self, *, second=True, reviews=None):
        fixture=fixtures.ProblemLoopTests('runTest');fixture.setUp();self.addCleanup(fixture.doCleanups)
        models=fixtures.Models([],reviews=reviews)
        service=ProblemSolving(fixture.owner,models=models,background=False)
        run=service.prepare({'id':'bundle-test','description':'Retain two separate requested data results and verify both.',
            'context':{'instance_ref':'current-ui','project_id':'current-project'},'criteria':[],
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordinator':'LOCAL','review_provider':'LOCAL'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        agenda.plan(run,{'obligations':[
            {'id':'first-work','kind':'IMPLEMENTATION','artifact_id':'first','description':'Retain the first requested value'},
            {'id':'first-proof','kind':'EVIDENCE','artifact_id':'first','description':'Observe the first declared value',
             'check':{'path':'/first/value/value','predicate':{'op':'equals','value':7}}},
            {'id':'second-work','kind':'IMPLEMENTATION','artifact_id':'second','description':'Retain the second requested value'},
            {'id':'second-proof','kind':'EVIDENCE','artifact_id':'second','description':'Observe the second declared value',
             'check':{'path':'/second/value/value','predicate':{'op':'equals','value':9}}}]})
        pin=run['goal_agenda']['plan_digest']
        run['model_plan_reviews']={pin:{'plan_digest':pin,'verdict':'ACCEPT','epistemic_class':'INFER',
            'authority_effect':'NONE','execution_effect':'NONE'}}
        for key,value in [('first',7),*([('second',9)] if second else [])]:
            op={'capability':'artifact.propose','arguments':{'id':key,'kind':'DATA_RESULT','value':{'value':value}}}
            kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:controlled_candidate')
            op={'capability':'evidence.check','arguments':{'checks':[
                {'path':'/'+key+'/value/value','predicate':{'op':'equals','value':value}}]}}
            kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:evidence.check')
        service._save(run)
        return fixture,service,models,run

    def test_all_results_enter_one_existing_whole_goal_review_then_keep_both_refs(self):
        _,service,models,run=self.ready();before=deepcopy(run['artifacts'])
        service._submit_ready_results(run)
        self.assertEqual(run['pending']['capability'],'problem.finish')
        self.assertEqual(run['pending']['origin'],'BOUND_RESULT_PROTOCOL')
        self.assertEqual(run['state'],'OPERATING');self.assertNotEqual(run['state'],'RESULT_READY')
        self.assertEqual(models.calls,[]);service._save(run)
        for _ in range(8):
            run=service.advance(run['id'])['run']
            if run['state'] in kernel.TERMINAL:break
        self.assertEqual(run['state'],'RESULT_READY')
        self.assertEqual([call['purpose'] for call in models.calls],['REVIEW'])
        reviewed=prompt_data(models.calls[0]['prompt'])
        self.assertEqual(set(reviewed['candidates']),{'first','second'})
        self.assertEqual(run['artifacts'],before)
        self.assertEqual(run['result']['output_artifacts'],[
            {'artifact_id':key,'kind':before[key]['kind'],'artifact_digest':digest(before[key])}
            for key in ('first','second')])
        self.assertTrue(run['declared_outcome_verified']);self.assertEqual(run['source_effect'],'NONE')

    def test_a_missing_sibling_prevents_bundle_submission(self):
        _,service,models,run=self.ready(second=False)
        self.assertIsNone(service._submit_ready_results(run))
        self.assertIsNone(run['pending']);self.assertEqual(models.calls,[])
        self.assertFalse(agenda.closure(run)['ready'])

    def test_negative_observation_on_another_sibling_is_not_ignored(self):
        _,service,models,run=self.ready()
        op={'capability':'evidence.check','arguments':{'checks':[
            {'path':'/second/value/value','predicate':{'op':'equals','value':999}}]}}
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:counterexample')
        self.assertTrue(kernel.blocking_evidence(run,'second'))
        self.assertIsNone(service._submit_ready_results(run));self.assertIsNone(run['pending'])
        self.assertEqual(models.calls,[])

    def test_negative_review_retains_values_without_repeating_same_bundle(self):
        review={'verdict':'NEEDS_EVIDENCE','summary':'A required aspect remains unobserved.',
            'findings':[],'blocking_issues':[],'unverified':['An additional required observation is absent.']}
        _,service,models,run=self.ready(reviews=[review]);before=deepcopy(run['artifacts'])
        service._submit_ready_results(run);service._save(run)
        for _ in range(4):
            run=service.advance(run['id'])['run']
            if run.get('last_review'):break
        self.assertEqual(run['last_review']['value']['verdict'],'NEEDS_EVIDENCE')
        self.assertNotEqual(run['state'],'RESULT_READY');self.assertEqual(run['artifacts'],before)
        self.assertIsNone(service._submit_ready_results(run))
        self.assertEqual(len(models.calls),1)


if __name__=='__main__':unittest.main()
