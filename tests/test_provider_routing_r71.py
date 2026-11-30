"""Closed structural absence, never classification from an error string alone."""
from copy import deepcopy
import unittest

from lion_studio.problem_provider_availability import (
    saas_preparation_absence, saas_pre_submission_absence)


def preparation_refusal(call):
    return {'status':'REJECTED',
        'reason':'CANONICAL_CONNECTION_BLOCKED: CANONICAL_COMPONENTS_UNAVAILABLE',
        'inference_count':0,
        'qualification':'THIS_REQUEST_PREPARATION_FAILED_BEFORE_EXECUTE;NO_TRANSPORT_REPLAY',
        'receipt':{'request_id':call['id'],'state':'FAILED','send_count':0,
            'canonical_status':'PREPARATION_BLOCKED','canonical_request_id':None,
            'preparation_refusal':{'schema':'lion.problem-saas-preparation-refusal/v1',
                'request_id':call['id'],'invocation_context_digest':call['context_digest'],
                'broker_state':'NOT_FOUND','execute_called':False,'external_send_count':0,
                'authority_effect':'NONE'}}}


class PreparationRoutingTests(unittest.TestCase):
    def call(self):
        return {'id':'tiger-owned-r71','provider':'SAAS','context_digest':'c'*64}

    def test_exact_structural_absence_is_routable_without_mutating_its_proof(self):
        call=self.call();value=preparation_refusal(call);before=deepcopy((call,value))
        result=saas_preparation_absence(call,value)
        self.assertEqual(result['state'],'TRANSPORT_UNAVAILABLE')
        self.assertEqual(result['call_id'],call['id']);self.assertEqual(result['external_send_count'],0)
        self.assertEqual(result['receipt'],value['receipt'])
        self.assertEqual(saas_pre_submission_absence(call,value),result)
        self.assertEqual((call,value),before)
        result['receipt']['preparation_refusal']['broker_state']='changed returned copy'
        self.assertEqual(value['receipt']['preparation_refusal']['broker_state'],'NOT_FOUND')

    def test_actual_historical_error_without_new_owner_proof_is_not_reinterpreted(self):
        # Exact outcome shape from the five failed SaaS calls. The absence
        # of a receipt must remain absence of evidence, not a new attestation.
        value={key:value for key,value in preparation_refusal(self.call()).items() if key!='receipt'}
        self.assertIsNone(saas_preparation_absence(self.call(),value))
        self.assertIsNone(saas_pre_submission_absence(self.call(),value))

    def test_root_status_qualification_and_typed_zero_inference_are_required(self):
        call=self.call();value=preparation_refusal(call)
        for key,wrong in [('status','OUTCOME_UNKNOWN'),('status','COMPLETED'),
            ('qualification','HTTP_ERROR_ONLY'),('inference_count',False),
            ('inference_count',1),('inference_count','0'),('receipt',None)]:
            with self.subTest(key=key,wrong=wrong):
                self.assertIsNone(saas_pre_submission_absence(call,{**value,key:wrong}))
        missing=deepcopy(value);missing.pop('inference_count')
        self.assertIsNone(saas_pre_submission_absence(call,missing))

    def test_error_text_cannot_broaden_the_structural_availability_scope(self):
        call=self.call();value=preparation_refusal(call)
        for wrong in ['CANONICAL_CONNECTION_TIMEOUT: waiting',
            'CANONICAL_CONNECTION_CANCELLED: closed', 'CANONICAL_SCOPED_SAAS_TRANSPORT_UNAVAILABLE',
            'CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK',
            {'code':'CANONICAL_COMPONENTS_UNAVAILABLE','type':'ValueError'},
            'HTTP_500: CANONICAL_COMPONENTS_UNAVAILABLE',
            value['reason']+' extra untrusted message']:
            with self.subTest(reason=wrong):
                self.assertIsNone(saas_pre_submission_absence(call,{**value,'reason':wrong}))

    def test_receipt_identity_and_zero_send_are_exact_not_truthy(self):
        call=self.call();value=preparation_refusal(call)
        for key,wrong in [('request_id','other-call'),('state','SEND_UNKNOWN'),
            ('send_count',1),('send_count',False),('send_count','0'),
            ('canonical_status','SUBMISSION_UNCONFIRMED'),('canonical_request_id','saas-existing'),
            ('preparation_refusal',None)]:
            changed=deepcopy(value);changed['receipt'][key]=wrong
            with self.subTest(key=key,wrong=wrong):
                self.assertIsNone(saas_pre_submission_absence(call,changed))
        for key in value['receipt']:
            changed=deepcopy(value);changed['receipt'].pop(key)
            with self.subTest(missing=key):
                self.assertIsNone(saas_pre_submission_absence(call,changed))

    def test_readback_absence_proof_preserves_call_context_and_authority_boundaries(self):
        call=self.call();value=preparation_refusal(call)
        for key,wrong in [('schema','http-readiness'),('request_id','other-call'),
            ('invocation_context_digest','d'*64),('broker_state','SEND_UNKNOWN'),
            ('broker_state','PLANNED'),('execute_called',True),('execute_called',0),
            ('external_send_count',False),('external_send_count',1),('external_send_count','0'),
            ('authority_effect','EXTERNAL_SEND')]:
            changed=deepcopy(value);changed['receipt']['preparation_refusal'][key]=wrong
            with self.subTest(key=key,wrong=wrong):
                self.assertIsNone(saas_pre_submission_absence(call,changed))
        for key in value['receipt']['preparation_refusal']:
            changed=deepcopy(value);changed['receipt']['preparation_refusal'].pop(key)
            with self.subTest(missing=key):
                self.assertIsNone(saas_pre_submission_absence(call,changed))

    def test_foreign_provider_or_unbound_call_cannot_use_the_absence(self):
        call=self.call();value=preparation_refusal(call)
        for key,wrong in [('provider','LOCAL'),('id','other'),('id',None),
            ('context_digest',None),('context_digest',''),('context_digest','changed')]:
            with self.subTest(key=key,wrong=wrong):
                self.assertIsNone(saas_pre_submission_absence({**call,key:wrong},value))

    def test_existing_scoped_absence_contract_still_works(self):
        call=self.call()
        value={'status':'REJECTED',
            'reason':{'code':'CANONICAL_SCOPED_SAAS_TRANSPORT_UNAVAILABLE','type':'ValueError'},
            'receipt':{'request_id':call['id'],'state':'FAILED','send_count':0,
                'canonical_status':'REJECTED_BEFORE_SUBMISSION','canonical_request_id':None}}
        self.assertIsNone(saas_preparation_absence(call,value))
        self.assertEqual(saas_pre_submission_absence(call,value)['external_send_count'],0)


if __name__=='__main__':unittest.main()
