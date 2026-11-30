"""A positive model review cannot override an observed component regression."""
from copy import deepcopy
import json
from unittest.mock import patch
import unittest
from lion_studio import problem_verifiers as v, problem_kernel as k
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as fixtures


class RegisteredRegressionTests(unittest.TestCase):
    def fixture(self, baseline='PASS', candidate='PASS'):
        f=fixtures.ProblemLoopTests();f.setUp();self.addCleanup(f.doCleanups)
        (f.root/'logic.py').write_bytes(b'value = 1\n');(f.root/'support.txt').write_bytes(b'dependency\n')
        calls=[]
        def verify(run,config):
            changed=bool(run['candidate_changes']);status=candidate if changed else baseline;calls.append(changed)
            return {'status':status,'cases':[{'case':'existing_interaction','status':status,
                'reason':'Observed fixed fixture result'}],'findings':[]}
        entry={'description':{'policy':'fixed.component','paths':['logic.py','support.txt']},
            'automatic_regression_paths':['logic.py','support.txt'],
            'configuration_schema':{'type':'object','additionalProperties':False},
            'supports':lambda run:True,'verify':verify}
        cm=patch.object(v,'providers',return_value={'fixed.component':entry});cm.start();self.addCleanup(cm.stop)
        service=f.service([]);run=service.prepare({'id':'fixed-check','description':'Improve the component preserving its behavior'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        for name in ('logic.py','support.txt'):
            op={'capability':'source.read','arguments':{'path':name}}
            k.observe(run,op,service.tools.run(run,op),observer='deterministic:source.read')
        service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'logic.py','old_text':'value = 1','new_text':'value = 2'}})
        k.reserve(run,fixtures.brief('problem.finish',{'artifact_id':'code','summary':'Complete candidate'}));service._save(run)
        return f,service,run,calls

    def test_observed_regression_stops_before_review_or_source_write(self):
        f,s,run,calls=self.fixture(candidate='FAIL')
        result=s._prepare_review(run,run['pending'])['run']
        self.assertEqual(calls,[False,True]);self.assertFalse(f.models.calls)
        self.assertFalse(result['calls']);self.assertEqual(result['source_effect'],'NONE')
        self.assertEqual(result['observations'][-1]['result']['reason'],'REGISTERED_REGRESSION_FAILED')
        self.assertTrue(k.blocking_evidence(result,'code'))
        self.assertEqual((f.root/'logic.py').read_bytes(),b'value = 1\n')

    def test_actual_pass_is_in_review_input_without_becoming_full_goal_proof(self):
        f,s,run,calls=self.fixture();result=s._prepare_review(run,run['pending'])['run']
        data=prompt_data(result['calls'][-1]['prompt'])
        proof=next(r for r in data['behavior'] if r.get('provider')=='fixed.component')
        self.assertEqual(proof['status'],'PASS');self.assertEqual(proof['candidate_status'],'PASS')
        self.assertIn('NOT_FULL_GOAL_PROOF',proof['qualification']);self.assertFalse(result['goal_verified'])
        self.assertFalse(f.models.calls);self.assertEqual(result['source_effect'],'NONE')

    def test_existing_baseline_failure_stays_visible_and_is_not_a_new_regression(self):
        _,s,run,_=self.fixture(baseline='FAIL',candidate='FAIL')
        checked=s.tools.run(run,{'capability':'source.check','arguments':{'artifact_id':'code'}})
        result=v.regression(run,s.o.source,checked['changes'],'fixed.component')
        self.assertEqual(result['status'],'PASS');self.assertEqual(result['regressions'],[])
        self.assertEqual(result['baseline']['status'],'FAIL');self.assertEqual(result['candidate']['status'],'FAIL')
        self.assertIn('NOT_FULL_GOAL_PROOF',result['qualification'])

    def test_missing_observation_is_not_promoted_to_a_passing_regression_check(self):
        _,s,run,_=self.fixture(baseline='UNAVAILABLE')
        checked=s.tools.run(run,{'capability':'source.check','arguments':{'artifact_id':'code'}})
        result=v.regression(run,s.o.source,checked['changes'],'fixed.component')
        self.assertEqual(result['status'],'UNAVAILABLE');self.assertIn('NOT_OBSERVED',result['qualification'])

    def test_exact_receipts_are_reused_but_changed_dependency_cannot_reuse_them(self):
        f,s,run,calls=self.fixture();checked=s.tools.run(run,{'capability':'source.check','arguments':{'artifact_id':'code'}})
        first=v.regression(run,s.o.source,checked['changes'],'fixed.component')
        self.assertEqual(first,v.regression(run,s.o.source,checked['changes'],'fixed.component'));self.assertEqual(len(calls),2)
        (f.root/'support.txt').write_bytes(b'changed dependency\n')
        with self.assertRaisesRegex(ValueError,'SOURCE_PIN_CHANGED'):
            v.regression(run,s.o.source,checked['changes'],'fixed.component')

    def test_dependency_drift_invalidates_a_later_positive_model_review(self):
        f,s,run,_=self.fixture();run=s._prepare_review(run,run['pending'])['run'];call=run['calls'][-1]
        run['active_call']=None;(f.root/'support.txt').write_bytes(b'changed dependency\n')
        review={'verdict':'APPROVE','summary':'Positive model opinion','findings':[],'blocking_issues':[],'unverified':[]}
        s._accept_review(run,{'answer':json.dumps(review)},call)
        self.assertEqual(run['observations'][-1]['result']['status'],'STALE_CANDIDATE')
        self.assertEqual(run['source_effect'],'NONE');self.assertEqual((f.root/'logic.py').read_bytes(),b'value = 1\n')

    def test_incomplete_component_scope_does_not_launch_unrelated_checkers(self):
        _,_,run,_=self.fixture();run['source_pins'].pop('support.txt')
        self.assertEqual(v.automatic_candidates(run),[])

    def test_owner_global_failure_without_case_rows_is_still_a_regression(self):
        _,s,run,_=self.fixture();checked=s.tools.run(run,{'capability':'source.check','arguments':{'artifact_id':'code'}})
        with patch.object(v,'verify',side_effect=[{'status':'PASS','cases':[]},
                {'status':'FAIL','cases':[],'findings':['Renderer failed to start']} ]):
            result=v.regression(run,s.o.source,checked['changes'],'fixed.component')
        self.assertEqual(result['status'],'FAIL');self.assertEqual(result['regressions'][0]['case'],'candidate_owner_check')


if __name__=='__main__':unittest.main()
