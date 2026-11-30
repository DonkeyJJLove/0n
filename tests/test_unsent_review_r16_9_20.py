"""A new finite review over saved bytes; no old admission, model or worker replay."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lion_studio.development_verification_continuation import UNSENT_REVIEW,control,current,prepare
from lion_studio.store import ConflictError,digest
import test_verification_continuation_r16_9_7 as harness

FIXTURE=json.loads((Path(__file__).parent/'fixtures/saas_readiness_incident_r16_9_20.json').read_text(encoding='utf-8'))

def stopped_exchange(identifier='stopped-review',identity='9'*64):
    pins=FIXTURE['node_ledger']['exact'];result=FIXTURE['node_ledger']['result']
    return {'id':identifier,'identity_digest':identity,'state':'FAILED','send_count':0,
        'canonical_adapter':'lion.canonical-saas-projection/v1','canonical_status':'NO_SEND','canonical_can_dispatch':False,
        'canonical_request_id':pins['request_id'],'canonical_conversation_id':pins['conversation_id'],
        'canonical_request_message_id':pins['request_message_id'],
        'canonical_leg':{'status':'NO_SEND','transport_attempt_admitted':False,'dispatch_pins':deepcopy(pins),'transport':deepcopy(result)}}

class CapturedUnsentReviewControlTests(unittest.TestCase):
    def setUp(self):
        self.run=deepcopy(FIXTURE['projection_input']);self.ex=stopped_exchange()
        active=self.run['sequence']['active'];self.ex['id']=active['request_id'];self.ex['identity_digest']=active['identity_digest']
        self.fleet=SimpleNamespace(o=SimpleNamespace(devices=SimpleNamespace(broker=SimpleNamespace(get=lambda _:deepcopy(self.ex))),
            _load=lambda rid:{'id':rid,'revision':747,'digest':'a'*64}))

    def test_exact_css_incident_offers_review_even_when_ui_evidence_is_missing(self):
        result=control(self.fleet,self.run)
        self.assertTrue(result['can_prepare'],result.get('reason'));self.assertEqual(result['continuation_kind'],UNSENT_REVIEW)
        self.assertTrue(result['missing_obligations']);self.assertTrue(result['no_source_reselection'])
        self.assertEqual(result['unsent_review']['candidate_digest'],FIXTURE['candidate_digest'])
        self.assertEqual(result['prepare']['expected_parent_revision'],747)
        self.assertEqual(self.run,FIXTURE['projection_input'])

    def test_local_zero_send_and_error_string_without_pinned_result_do_not_authorize_child(self):
        for field in ['canonical_adapter','canonical_leg','canonical_request_message_id','canonical_request_id']:
            with self.subTest(field=field):
                old=deepcopy(self.ex);self.ex.pop(field)
                self.assertFalse(control(self.fleet,self.run)['can_prepare']);self.ex=old
        self.ex['canonical_leg']['transport']={'error':'BROWSER_WAIT_TIMEOUT','external_send_count':0}
        self.assertFalse(control(self.fleet,self.run)['can_prepare'])

    def test_unknown_clicked_delivered_or_dispatchable_exchange_requires_its_owner(self):
        for changed in [{'send_count':1},{'send_count':False},{'state':'SEND_UNKNOWN'},
                {'canonical_status':'DISPATCH_UNCONFIRMED'},{'canonical_can_dispatch':True}]:
            old=deepcopy(self.ex);self.ex.update(changed)
            self.assertFalse(control(self.fleet,self.run)['can_prepare']);self.ex=old
        for key in FIXTURE['node_ledger']['exact']:
            old=deepcopy(self.ex);self.ex['canonical_leg']['transport'][key]='foreign'
            self.assertFalse(control(self.fleet,self.run)['can_prepare']);self.ex=old

    def test_a_completed_review_or_other_sequence_does_not_offer_another_review(self):
        self.run['saas_review']={'verdict':'REJECT'};self.assertFalse(control(self.fleet,self.run)['can_prepare'])
        self.run.pop('saas_review');self.run['sequence']['kind']='plan'
        self.assertFalse(control(self.fleet,self.run)['can_prepare'])

class UnsentReviewFlowTests(unittest.TestCase):
    for _name in ['setUp','base_setup','invoke','local','provider','wait_for','finish_jobs','worker_plan',
        'route_invocations','read_until','parent','body','child','explicit_start','assert_parent_unchanged']:
        locals()[_name]=getattr(harness.SavedCandidateContinuationTests,_name)
    del _name

    def stopped_parent(self):
        parent=self.parent();record=self.service._load(parent['id']);run=deepcopy(record['payload'])
        ex=stopped_exchange();active={'request_id':ex['id'],'identity_digest':ex['identity_digest'],'sequence_index':0,
            'state':'FAILED','send_count':0,'canonical_status':'NO_SEND','canonical_can_dispatch':False}
        run.pop('saas_review');run.update(state='BLOCKED',reason='BROWSER_WAIT_TIMEOUT',worker_stage='SAAS_REVIEW',
            sequence={'kind':'review','phase':'SAAS_REVIEW','index':0,'active':deepcopy(active)},fleet_active_transport=deepcopy(active))
        self.service.fleet.save(run);self.parent_record=deepcopy(self.service._load(run['id']))
        self.old_exchange=ex;real_get=self.broker.get
        self.broker.get=lambda rid:deepcopy(self.old_exchange) if rid==ex['id'] else real_get(rid)
        return self.service.get(run['id'])['run']

    def test_review_child_preserves_candidate_starts_separately_and_completes_real_source_owners(self):
        parent=self.stopped_parent();child=self.child(parent,'complete-unsent-review')
        self.assertEqual(child['verification_continuation_kind'],UNSENT_REVIEW)
        self.assertEqual(child['candidate_changes'],self.fixture['candidate_changes'])
        self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0);self.assertFalse(child['progress']['activated'])
        self.explicit_start(child);result=self.read_until(child['id'],{'CHANGES_APPLIED','NEEDS_VERIFICATION','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'));self.assertEqual(self.http_model_calls,[])
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['candidate_changes'][0]['content'])
        self.assertFalse(result['tasks']);self.assert_parent_unchanged()
        sent=self.owner.count('runtime.conversations.chat');self.explicit_start(result);self.service.observe(result['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),sent)

    def test_late_old_request_state_change_stops_new_activation(self):
        parent=self.stopped_parent();child=self.child(parent,'late-transport-change')
        self.old_exchange.update(state='SEND_UNKNOWN',send_count=1)
        with self.assertRaisesRegex(ConflictError,'UNSENT_REVIEW_CHANGED'):self.explicit_start(child)
        self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertFalse(self.service.fleet.mission_for(child).snapshot(child['id'])['activated'])

    def test_source_drift_never_reuses_saved_candidate_on_different_bytes(self):
        parent=self.stopped_parent();child=self.child(parent,'source-drift')
        (self.root/'run_studio.py').write_text('# external source edit\n')
        with self.assertRaisesRegex(ConflictError,'SOURCE_CHANGED|SUBJECT_CHANGED'):self.explicit_start(child)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0);self.assertEqual(self.http_model_calls,[])

    def test_missing_checks_are_reviewed_but_even_approve_cannot_bypass_write_gate(self):
        parent=self.stopped_parent();run=deepcopy(self.parent_record['payload'])
        run['result']['needs'][0]['capability']='NO_REGISTERED_CHECKER'
        self.service.fleet.save(run);self.parent_record=deepcopy(self.service._load(run['id']))
        child=self.child(self.service.get(run['id'])['run'],'review-with-missing-proof')
        self.assertTrue(child['verification_bindings']['bindings'])
        self.explicit_start(child);result=self.read_until(child['id'],{'NEEDS_VERIFICATION','CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'NEEDS_VERIFICATION',result.get('reason'))
        self.assertTrue(result.get('saas_review'));self.assertEqual(result['saas_review']['verdict'],'APPROVE')
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['source_baseline']['run_studio.py'])
        self.assertFalse(result['verification_control']['can_prepare']);self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()

    def test_rejection_is_archived_without_worker_repair_or_replanning(self):
        parent=self.stopped_parent();child=self.child(parent,'rejected-unsent-review')
        self.owner.review_factory=lambda data,pin:{'schema':'lion.source-worker-review/v1','request_id':data['request_id'],
            'review_digest':pin,'verdict':'REJECT','summary':'Controlled rejection.','findings':['Wrong proposed behavior.'],'unverified':[]}
        self.explicit_start(child);result=self.read_until(child['id'],{'CHANGES_APPLIED','NEEDS_VERIFICATION','REJECTED','WORKER_FAILED'})
        self.assertEqual(result['state'],'REJECTED',result.get('reason'));self.assertEqual(self.http_model_calls,[])
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['source_baseline']['run_studio.py'])
        self.assert_parent_unchanged()

if __name__=='__main__':unittest.main()
