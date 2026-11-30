"""Availability faults must not be treated as bad cognitive proposals."""
from copy import deepcopy
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio.problem_solving import ProblemSolving, ProblemModels
from lion_studio.problem_provider_availability import local_absence, saas_journal_capacity


def refusal(run, call):
    return {'status':'REJECTED','reason':'RUNTIME_UNAVAILABLE:local_model [run=controlled-no-inference]',
        'inference_count':0,'qualification':'EXACT_LOCAL_JOURNAL_ABSENCE_AFTER_ADMISSION_REFUSAL',
        'receipt':{'status':'NOT_FOUND','invocation_id':call['id'],
            'invocation_context_digest':call['context_digest'],
            'runtime_binding_digest':run['local_runtime_binding']['binding_digest'],
            'inference_attempt_count':0,'provider_response_observed':False}}


def journal_refusal(call, code='EXACT_RELAY_LEDGER_BUDGET'):
    return {'status':'REJECTED','reason':'Recorded transport refusal',
        'receipt':{'request_id':call['id'],'state':'FAILED','send_count':0,
            'canonical_status':'PRE_DISPATCH_BLOCKED','canonical_request_id':'saas-controlled-capacity',
            'pre_dispatch_refusal':{'schema':'lion.studio-browser-dispatch-observation/v1',
                'request_id':'saas-controlled-capacity','state':'PRE_DISPATCH_BLOCKED','attempt_admitted':False,
                'external_send_count':0,'authority_effect':'NONE','reply_effect':'NO_SEND_ATTEMPT_ADMITTED','reason':code}}}


class AvailabilityTests(unittest.TestCase):
    def fixture(self):
        f=fixtures.ProblemLoopTests('runTest');f.setUp();self.addCleanup(f.doCleanups);return f

    def test_exact_missing_model_stops_once_without_saas_stagnation_or_replay(self):
        f=self.fixture()
        class Missing(fixtures.Models):
            def submit(self, run, call):
                self.calls.append(deepcopy(call));return refusal(run,call)
        models=Missing([]);service=ProblemSolving(f.owner,models=models,background=False)
        run=service.prepare({'id':'missing-local','description':'Transform the supplied input',
            'coordinator':'LOCAL','budget':{'max_steps':24,'max_model_calls':64}})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        run=service.advance(run['id'])['run']
        self.assertEqual(run['state'],'DEFERRED')
        self.assertEqual(run['defer']['reason'],'PROVIDER_UNAVAILABLE')
        self.assertEqual(run['model_calls'],1);self.assertEqual(len(models.calls),1)
        self.assertEqual(run['step'],1);self.assertEqual(run['source_effect'],'NONE')
        self.assertFalse(run.get('cognitive_handoffs'))
        self.assertEqual(run['provider_availability']['inference_count'],0)
        self.assertTrue(any(row.get('reason','').startswith('RUNTIME_UNAVAILABLE:local_model') for row in run['events']))
        for _ in range(4):service.advance(run['id'])
        self.assertEqual(len(models.calls),1)

    def test_missing_or_mismatched_journal_does_not_convert_uncertainty_to_absence(self):
        run={'local_runtime_binding':{'binding_digest':'a'*64}}
        call={'id':'exact-call','provider':'LOCAL','context_digest':'b'*64}
        value=refusal(run,call)
        self.assertIsNotNone(local_absence(run,call,value))
        changes=[('invocation_id','other'),('invocation_context_digest','c'*64),
            ('runtime_binding_digest','c'*64),('inference_attempt_count',1),
            ('inference_attempt_count',False),('provider_response_observed',True),('status','OUTCOME_UNKNOWN')]
        for field,changed in changes:
            with self.subTest(field=field,changed=changed):
                altered=deepcopy(value);altered['receipt'][field]=changed
                self.assertIsNone(local_absence(run,call,altered))
        for change in ({'status':'OUTCOME_UNKNOWN'},{'inference_count':1},{'inference_count':False},
                       {'qualification':'HTTP_ERROR_ONLY'},{'reason':'RUNTIME_HTTP_500:local_model'},
                       {'receipt':None}):
            self.assertIsNone(local_absence(run,call,{**value,**change}))

    def test_service_ensure_precedes_invoke_and_exact_absence_readback(self):
        f=self.fixture();events=[]
        f.owner.ensure_local_provider=lambda:events.append('ensure')
        original=f.owner.invoke
        def invoke(name,args):
            if name=='runtime.model.invoke':
                events.append('invoke');raise RuntimeError('RUNTIME_UNAVAILABLE:local_model')
            if name=='runtime.model.readback':
                events.append('readback')
                return {'status':'NOT_FOUND','local_invocation':{
                    'status':'NOT_FOUND','invocation_id':args['invocation_id'],
                    'invocation_context_digest':args['invocation_context_digest'],
                    'runtime_binding_digest':args['runtime_binding_digest'],
                    'inference_attempt_count':0,'provider_response_observed':False}}
            return original(name,args)
        f.owner.invoke=invoke
        service=ProblemSolving(f.owner,background=False)
        run=service.prepare({'id':'wake-local','description':'Analyze supplied data'})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        run=service.advance(run['id'])['run']
        self.assertEqual(events,['ensure','invoke','readback'])
        self.assertEqual(run['defer']['reason'],'PROVIDER_UNAVAILABLE')

    def test_saas_journal_refusal_stops_once_without_new_prompts_or_local_fallback(self):
        for code in ('EXACT_RELAY_LEDGER_BUDGET','EXACT_LEDGER_BUDGET_REQUIRES_OPERATOR'):
            f=self.fixture()
            class Full(fixtures.Models):
                def submit(self, run, call):
                    self.calls.append(deepcopy(call));return journal_refusal(call,code)
            models=Full([]);service=ProblemSolving(f.owner,models=models,background=False)
            run=service.prepare({'id':'full-journal-'+code.lower(),'description':'Transform supplied data',
                'coordinator':'SAAS','budget':{'max_steps':24,'max_model_calls':64}})['run']
            service.start({'id':run['id'],'expected_digest':run['digest']})
            run=service.advance(run['id'])['run']
            self.assertEqual(run['state'],'DEFERRED');self.assertEqual(run['defer']['reason'],'PROVIDER_CAPACITY_BLOCKED')
            self.assertEqual(run['provider_availability']['reason'],code)
            self.assertEqual(run['provider_availability']['external_send_count'],0)
            self.assertEqual(run['model_calls'],1);self.assertEqual(run['source_effect'],'NONE')
            for _ in range(4):service.advance(run['id'])
            self.assertEqual(len(models.calls),1);self.assertFalse(run.get('cognitive_handoffs'))

    def test_only_an_exact_typed_zero_send_receipt_is_capacity_proof(self):
        call={'provider':'SAAS','id':'bound-call'};value=journal_refusal(call)
        self.assertIsNotNone(saas_journal_capacity({},call,value))
        for section,key,wrong in [
            ('receipt','request_id','different-call'),('receipt','send_count',False),
            ('receipt','send_count',1),('receipt','state','SEND_UNKNOWN'),
            ('receipt','canonical_status','DISPATCH_UNCONFIRMED'),
            ('proof','request_id','saas-foreign'),('proof','state','SEND_UNKNOWN'),
            ('proof','attempt_admitted',True),('proof','external_send_count','UNKNOWN'),
            ('proof','external_send_count',False),('proof','authority_effect','EXTERNAL_SEND'),
            ('proof','reason','TIMEOUT'),('proof','schema','http-error')]:
            changed=deepcopy(value)
            target=changed['receipt'] if section=='receipt' else changed['receipt']['pre_dispatch_refusal']
            target[key]=wrong
            self.assertIsNone(saas_journal_capacity({},call,changed),(section,key,wrong))
        self.assertIsNone(saas_journal_capacity({},call,{'status':'OUTCOME_UNKNOWN',**{k:v for k,v in value.items() if k!='status'}}))
        self.assertIsNone(saas_journal_capacity({},{**call,'provider':'LOCAL'},value))

    def test_actual_model_reader_preserves_the_typed_transport_refusal(self):
        f=self.fixture();expected=journal_refusal({'id':'bound-call'})
        receipt=expected['receipt'];transport=receipt['pre_dispatch_refusal']
        f.owner.devices.broker.get=lambda identifier:{'id':identifier,'state':'FAILED','send_count':0,
            'error':'Recorded transport refusal','canonical_status':'PRE_DISPATCH_BLOCKED',
            'canonical_request_id':receipt['canonical_request_id'],'canonical_leg':{'transport':transport}}
        result=ProblemModels(f.owner).read({}, {'id':'bound-call','provider':'SAAS'})
        self.assertEqual(result,expected)


if __name__=='__main__':unittest.main()
