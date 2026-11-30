"""Real rejected correction: verifier inputs are never implementation values."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_behavior import CONTRACT,verify_behavior
from lion_studio.development_fleet import FleetWorkflow,Overlay
from lion_studio.development_revision import feedback,worker_feedback
from lion_studio.development_worker import worker_prompt
from lion_studio.store import canonical

FIXTURES=Path(__file__).parent/'fixtures'
INCIDENT=json.loads((FIXTURES/'launcher_rejected_r16_7_9.json').read_text(encoding='utf-8'))
HALLUCINATION=json.loads((FIXTURES/'launcher_fixture_hallucination_r16_7_9.json').read_text(encoding='utf-8'))


class FixtureFeedbackTests(unittest.TestCase):
    def run_for(self,content):
        return {'id':'fixture-feedback','description':INCIDENT['description'],'repair_policy':'FINITE_REVIEW_REPAIR_V2',
            'candidate_round':2,'source_baseline':{'run_studio.py':INCIDENT['before']},
            'candidate_changes':[{'path':'run_studio.py','content':content,'expected_sha256':INCIDENT['sha256']['before']}],
            'budget':{'worker_seconds':180},'program':{'mission_id':'fixture-feedback-mission'},
            'local_runtime_binding':{'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'},
            'prompt_language':'LPCL/1.2','context_policy':'PINNED_SOURCE_WINDOWS_V1',
            'planning_data':{'trusted_behavior_contract':CONTRACT}}

    def project(self,run,review=None):
        evidence=verify_behavior(run)
        full=feedback(review or INCIDENT['first_review'],evidence,'f'*64,policy=run['repair_policy'],candidate_changes=run['candidate_changes'])
        frozen=deepcopy(full);projected=worker_feedback(full)
        self.assertEqual(full,frozen)
        return evidence,full,projected

    def test_real_hallucinated_exceptions_still_fail_and_bare_reraises_pass_all_nine(self):
        bad=HALLUCINATION['candidate']
        self.assertEqual(sha256(bad.encode()).hexdigest(),HALLUCINATION['candidate_sha256'])
        evidence,full,projected=self.project(self.run_for(bad))
        self.assertEqual(evidence['status'],'FAIL')
        self.assertEqual([c['case'] for c in evidence['cases'] if c['status']=='FAIL'],HALLUCINATION['failed_cases'])
        self.assertEqual(len(projected['regression_contract']),9)
        self.assertEqual({c['case']:c['previous_status'] for c in projected['regression_contract']},
            {c['case']:c['status'] for c in evidence['cases']})
        self.assertTrue(all(c['expected']['exception']['same_instance'] for c in projected['counterexamples']))
        self.assertTrue(all(not c['observed']['exception']['same_instance'] for c in projected['counterexamples']))
        self.assertIn('CONTROLLED_EXIT_ERROR',canonical(full['behavior']))
        self.assertIn('CONTROLLED_LAUNCHER_ERROR',canonical(full['behavior']))
        self.assertNotIn('CONTROLLED_EXIT_ERROR',canonical(projected))
        self.assertNotIn('CONTROLLED_LAUNCHER_ERROR',canonical(projected))
        self.assertEqual(projected['omissions']['test_only_exception_payloads']['projection'],'SYMBOLIC_TYPE_IDENTITY_EXIT_CLASS')
        good=bad.replace('raise SystemExit("CONTROLLED_EXIT_ERROR")','raise').replace('raise RuntimeError("CONTROLLED_LAUNCHER_ERROR")','raise')
        result=verify_behavior(self.run_for(good))
        self.assertEqual(result['status'],'PASS',result['findings'])
        self.assertEqual(len(result['cases']),9)

    def test_projection_is_not_tied_to_controlled_literal_spellings(self):
        run=self.run_for(INCIDENT['second']);evidence=verify_behavior(run)
        replacements={'CONTROLLED_EXIT_ERROR':'ARBITRARY_STUB_EXIT_42','CONTROLLED_LAUNCHER_ERROR':'ARBITRARY_STUB_EXCEPTION_73'}
        def replace(value):
            if isinstance(value,dict):return {k:replace(v) for k,v in value.items()}
            if isinstance(value,list):return [replace(v) for v in value]
            if isinstance(value,str):
                for old,new in replacements.items():value=value.replace(old,new)
            return value
        evidence=replace(evidence)
        review=deepcopy(INCIDENT['first_review']);review['findings']+=list(replacements.values())
        full=feedback(review,evidence,'f'*64,policy=run['repair_policy'],candidate_changes=run['candidate_changes'])
        projected=worker_feedback(full)
        for literal in replacements.values():
            self.assertNotIn(literal,canonical(projected));self.assertIn(literal,canonical(full))
        case=next(c for c in projected['regression_contract'] if c['case']=='SystemExit(message)')
        self.assertEqual(case['expected']['exception'],{'type':'SystemExit','same_instance':True,'exit_code_class':'OTHER'})
        normal=next(c for c in projected['counterexamples'] if c['case']=='normal return')
        self.assertEqual(normal['observed']['exception']['type'],'NameError')
        self.assertIn('outcome',normal['observed']['exception']['message'])

    def test_lpcl_keeps_exact_rejected_source_and_labels_fixture_data_as_test_only(self):
        run=self.run_for(INCIDENT['second']);_,full,_=self.project(run)
        run['repair_feedback']=full
        spec={'id':'t1','drone_id':'drone:builder-01','order':INCIDENT['order']}
        child,order=FleetWorkflow.child_order(run,spec,{'run_studio.py':INCIDENT['second']})
        prompt=worker_prompt(Overlay({'run_studio.py':INCIDENT['second']}),child,order)
        data=prompt_data(prompt)
        self.assertEqual(data['files'][0]['content'],INCIDENT['second'])
        self.assertEqual(len(data['review_feedback']['regression_contract']),9)
        self.assertNotIn('CONTROLLED_',canonical(data['review_feedback']))
        self.assertIn('samo raise',prompt)
        self.assertIn('nie twórz nowych wyjątków',prompt)
        self.assertIn('minimalnie pozostałe naruszenia',prompt)

    def test_legacy_feedback_remains_unchanged(self):
        legacy={'policy':'FINITE_REVIEW_REPAIR_V1','findings':['CONTROLLED_EXIT_ERROR']}
        self.assertEqual(worker_feedback(legacy),legacy)


if __name__=='__main__':unittest.main()
