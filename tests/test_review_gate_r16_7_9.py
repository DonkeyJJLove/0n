"""Review stop causes and first-approval carry remain separate from writes."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock,patch
import time
import unittest

from lion_studio.development_fleet import FleetWorkflow
from lion_studio.development_behavior import verify_behavior,CONTRACT,supports_baseline
from lion_studio.store import digest


class ReviewGateTests(unittest.TestCase):
    def review(self,run):
        return {'schema':'lion.source-worker-review/v1','request_id':run['id'],'review_digest':run['review_package']['digest'],
            'verdict':'APPROVE','summary':'Kontrola kodu','findings':[],'unverified':[]}
    def passed(self,value,**evidence):return {'state':'PASS','result':value,'evidence':{'complete':True,**evidence}}
    def test_required_unavailable_is_primary_reason_even_when_saas_approves(self):
        baseline='if __name__ == "__main__":\n    main(["--port", "18765", *sys.argv[1:]])\n'
        run={'id':'unavailable-review','repair_policy':'FINITE_REVIEW_REPAIR_V2','candidate_round':2,'round_limit':2,
            'description':'Statystyki wykonania programu','source_baseline':{'run_studio.py':baseline},
            'candidate_changes':[{'path':'run_studio.py','content':baseline+'    import os\n'}],
            'logical_fleet':[{'id':'drone:reviewer','state':'AWAITING_SAAS'}],
            'planning_data':{'trusted_behavior_contract':CONTRACT},'deadline_unix':time.time()+100}
        behavior=verify_behavior(run);self.assertEqual(behavior['status'],'UNAVAILABLE')
        data={'behavior_evidence':behavior};run['review_package']={'data':data,'digest':digest(data)}
        review=self.review(run);run['saas_review']=review
        workflow=FleetWorkflow.__new__(FleetWorkflow);workflow.o=SimpleNamespace(_passed=self.passed)
        workflow.mission_for=Mock(return_value=Mock());workflow.fleet_artifacts=Mock();workflow.save=Mock();workflow.start_worker=Mock()
        workflow.accept_review(run,review,{'response_digest':digest(review)},True)
        self.assertEqual(run['state'],'REJECTED')
        self.assertEqual(run['terminal_detail']['code'],'FLEET_BEHAVIOR_CHECK_UNAVAILABLE')
        self.assertTrue(run['reason'].startswith('FLEET_BEHAVIOR_CHECK_UNAVAILABLE:'))
        self.assertEqual(run['terminal_detail']['stop_condition'],'FLEET_REPAIR_BUDGET_EXHAUSTED')
        workflow.start_worker.assert_not_called()
    def test_v1_first_approved_candidate_carries_all_revision_phases_before_apply(self):
        changes=[{'path':'core.py','expected_sha256':'a'*64,'content':'# test\nVALUE=1\n'}]
        run={'id':'v1-approved','repair_policy':'FINITE_REVIEW_REPAIR_V1','candidate_round':1,
            'description':'Dodaj komentarz: test','candidate_changes':changes,'source_baseline':{'core.py':'VALUE=1\n'},
            'deadline_unix':time.time()+100,'change_bundle':{'id':'bundle-v1'},'reviewed_bundle_digest':'b'*64,
            'source_root_binding':'c'*64}
        behavior=verify_behavior(run);data={'behavior_evidence':behavior}
        run['review_package']={'data':data,'digest':digest(data)};run['saas_review']=self.review(run)
        bundle={'id':'bundle-v1','artifact_digest':'b'*64,'status':'PLANNED'}
        applied={**bundle,'status':'APPLIED'};phases=[]
        def run_phase(identifier,phase,callback,epoch):
            if phase=='APPLY_CHANGES':self.assertEqual(phases,['LOCAL_REVISION','VERIFY_REVISION','SAAS_REVISION_REVIEW'])
            phases.append(phase);return {'result':callback()['result']}
        mission=SimpleNamespace(run_phase=run_phase)
        owner=SimpleNamespace(get=lambda identifier:{'bundle':deepcopy(bundle)})
        o=SimpleNamespace(workspace='unused-test-workspace',root='unused-test-source',_passed=self.passed,
            _current=Mock(),observations=SimpleNamespace(begin=Mock(),finish=Mock()),
            _apply_worker_bundle=lambda owner,value:self.passed({'bundle':deepcopy(applied)}),
            _reconcile_worker_bundle=lambda owner,value:self.passed({'bundle':deepcopy(applied)}))
        workflow=FleetWorkflow.__new__(FleetWorkflow);workflow.o=o;workflow.mission_for=lambda value:mission;workflow.save=Mock()
        with patch('lion_studio.functional_changes.FunctionalChanges',return_value=owner):workflow.apply(run)
        self.assertEqual(phases,['LOCAL_REVISION','VERIFY_REVISION','SAAS_REVISION_REVIEW','APPLY_CHANGES','RECONCILE_CHANGES'])
        self.assertEqual(run['state'],'CHANGES_APPLIED')
    def test_import_only_facade_is_not_a_supported_process_entrypoint(self):
        self.assertFalse(supports_baseline('from execution_stats import summarize_stats\n'))
        self.assertTrue(supports_baseline('if __name__ == "__main__":\n    main([])\n'))

if __name__=='__main__':unittest.main()
