from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio.development_coordination import classify_plan_needs, normalize_needs
from lion_studio.development_plan_requirements import POLICY, bind_verifier, verification_evidence, require_verification
from lion_studio.development_behavior import CONTRACT, verify_behavior
from lion_studio.development_capabilities import capability_registry
from lion_studio.development_fleet import plan_schema, FleetWorkflow
from lion_studio.communication_contracts import validate
from lion_studio.store import digest, ConflictError


def captured():
    return json.loads((Path(__file__).parent/'fixtures/plan_requirements_r16_9_4.json').read_text(encoding='utf-8'))


class PlanRequirementsTests(unittest.TestCase):
    def setUp(self):
        f=captured(); self.plan=f['plan']
        self.run={**{k:v for k,v in f.items() if k not in {'plan','qualification'}},
            'id':f['mission_id'],'plan_requirements_policy':POLICY,
            'planning_data':{'available_behavior_contracts':[deepcopy(CONTRACT)]},
            'repair_policy':'FINITE_REVIEW_REPAIR_V2','candidate_changes':[]}

    def test_exact_captured_plan_is_accepted_as_proposal_with_two_distinct_obligations(self):
        validate(self.plan,plan_schema('SOURCE_COORDINATION_V1'))
        self.assertEqual(classify_plan_needs(self.run,self.plan),{})
        result=self.run['plan_requirements']
        self.assertEqual(result['before_worker'],[])
        self.assertEqual(len(result['planned_outputs']),1)
        self.assertNotIn('path',result['planned_outputs'][0])
        self.assertEqual(len(result['before_apply']),1)
        self.assertEqual(result['plan_digest'],digest(self.plan))
        evidence=verification_evidence(self.run,{'status':'NOT_RUN'})
        self.assertEqual(evidence['obligations'][0]['status'],'UNAVAILABLE')

    def test_output_channel_does_not_become_file_authority(self):
        for dest in ['STDOUT','STDERR','UI','UNSPECIFIED']:
            plan=deepcopy(self.plan);plan['needs']=[{'kind':'OUTPUT_ARTIFACT','destination':dest,'reason':'Wynik'}]
            self.assertEqual(classify_plan_needs(self.run,plan),{})
            self.assertNotIn('path',self.run['plan_requirements']['planned_outputs'][0])

    def test_new_output_file_still_blocks_before_worker(self):
        self.plan['needs']=[{'kind':'OUTPUT_ARTIFACT','destination':'FILE','path':'new.md','reason':'Plik'}]
        self.assertEqual(classify_plan_needs(self.run,self.plan)['state'],'NEEDS_CAPABILITY')

    def test_missing_input_path_becomes_diagnostic_without_guessing_selected_file(self):
        self.plan['needs']=[{'kind':'INPUT_FILE','reason':'Potrzebny kod'}]
        result=classify_plan_needs(self.run,self.plan)
        self.assertEqual(result['state'],'NEEDS_DECISION')
        self.assertIn('needs/0',self.run['plan_requirement_error']['code'])
        self.assertNotIn('path',result['needs'][0])
        self.assertEqual(self.run['plan_requirement_error']['requirements'],self.plan['needs'])

    def test_conflicting_or_unsafe_output_path_is_not_silently_normalized(self):
        for need in [{'kind':'OUTPUT_ARTIFACT','destination':'FILE','reason':'r'},
                     {'kind':'OUTPUT_ARTIFACT','destination':'STDERR','path':'x.py','reason':'r'},
                     {'kind':'OUTPUT_ARTIFACT','path':'../outside','reason':'r'}]:
            with self.subTest(need=need),self.assertRaises(ValueError):normalize_needs([need])

    def test_missing_capability_still_blocks_even_with_worker(self):
        self.plan['needs']=[{'kind':'CAPABILITY','capability':'create_file','reason':'Brak'}]
        self.assertEqual(classify_plan_needs(self.run,self.plan)['state'],'NEEDS_CAPABILITY')

    def test_registered_checker_availability_is_independent_of_task_wording(self):
        a=capability_registry(self.run['source_pins'],'Dodaj komentarz',self.run['source_baseline'])
        b=capability_registry(self.run['source_pins'],self.run['description'],self.run['source_baseline'])
        self.assertEqual(a,b)
        self.assertIn(CONTRACT['policy'],a['registered_behavioral_runners'])
        self.assertEqual(verify_behavior(self.run)['status'],'NOT_RUN')

    def test_only_exact_available_contract_can_be_selected(self):
        self.plan['verification_profile']=CONTRACT['policy'];bind_verifier(self.run,self.plan)
        self.assertEqual(self.run['selected_behavior_contract'],CONTRACT)
        self.plan['verification_profile']='invented'
        with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):bind_verifier(self.run,self.plan)
        self.plan['verification_profile']=CONTRACT['policy'];self.run['planning_data']['available_behavior_contracts']=[]
        with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):bind_verifier(self.run,self.plan)

    def test_general_predicate_does_not_become_proven_by_unrelated_pass(self):
        classify_plan_needs(self.run,self.plan)
        self.run['selected_behavior_contract']=deepcopy(CONTRACT)
        actual={'policy':CONTRACT['policy'],'status':'PASS'}
        self.assertTrue(verification_evidence(self.run,actual)['unresolved'])

    def test_named_contract_failure_is_not_an_unavailable_executor(self):
        self.plan['needs'][0]['capability']=CONTRACT['policy']
        classify_plan_needs(self.run,self.plan);self.run['selected_behavior_contract']=deepcopy(CONTRACT)
        evidence=verification_evidence(self.run,{'policy':CONTRACT['policy'],'status':'FAIL'})
        self.assertEqual(evidence['obligations'][0]['status'],'FAIL')

    def test_approved_review_cannot_drop_unresolved_obligation_or_candidate_binding(self):
        classify_plan_needs(self.run,self.plan);self.run['result']=deepcopy(self.plan)
        actual={'status':'NOT_RUN'};evidence=verification_evidence(self.run,actual)
        self.run['review_package']={'data':{'plan_verification':evidence}}
        with self.assertRaisesRegex(ConflictError,'VERIFICATION_REQUIRED'):require_verification(self.run,actual)
        self.run['plan_requirements']['before_apply']=[]
        with self.assertRaisesRegex(ConflictError,'REQUIREMENTS_CHANGED'):require_verification(self.run,actual)

    def test_no_task_plan_remains_a_verification_stop(self):
        self.plan['worker_tasks']=[];self.plan['needs']=self.plan['needs'][:1]
        self.assertEqual(classify_plan_needs(self.run,self.plan)['state'],'NEEDS_VERIFICATION')


if __name__=='__main__':unittest.main()
