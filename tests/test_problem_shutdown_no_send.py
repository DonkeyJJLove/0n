from copy import deepcopy
import time
import unittest
from unittest.mock import Mock, patch
from lion_studio.problem_solving import ProblemModels
import test_problem_loop_r16_9_24 as fixture

REASON = 'CANONICAL_CONNECTION_CANCELLED: Studio jest zamykane; nie utworzono żądania SaaS'
REFUSAL = {'status':'REJECTED','reason':REASON,'inference_count':0,
           'qualification':'THIS_REQUEST_PREPARATION_FAILED_BEFORE_EXECUTE;NO_TRANSPORT_REPLAY'}


class ShutdownBeforeAdmissionTests(unittest.TestCase):
    def setUp(self):
        f=fixture.ProblemLoopTests('runTest'); f.setUp(); self.addCleanup(f.doCleanups)
        self.owner = f.owner
        self.service = f.service([])
        self.owner._problem_service = self.service
        prepared=self.service.prepare({'id':'close-before-admission','description':'Audit processes','coordinator':'SAAS','criteria':[]})['run']
        self.run=self.service.start({'id':prepared['id'],'expected_digest':prepared['digest']})['run']
        self.broker=Mock()
        def absent(key): raise KeyError(key)
        self.broker.get.side_effect=absent
        self.owner.devices.broker=self.broker
        self.service.models=ProblemModels(self.owner)

    def legacy(self, state='OUTCOME_UNKNOWN', expired=False):
        call=self.service._prepare_call(self.run); call['dispatch_started']=True; self.service._save(self.run)
        self.service.record_provider_preparation(self.run['id'], call['id'], 'PREPARING_CONNECTION')
        run=deepcopy(self.service._load(self.run['id'])['payload'])
        run.update(state=state,reason='PROBLEM_STUDIO_SHUTDOWN_EXACT_READBACK_REQUIRED')
        call=run['calls'][-1]; call['last_observation']=deepcopy(REFUSAL)
        if expired: run['deadline_unix']=time.time()-1
        self.service._save(run)
        return run,call

    def test_live_graceful_shutdown_confirmed_before_execute(self):
        def close():
            self.service.stop_event.set()
            raise ValueError(REASON)
        self.owner.ensure_provider=close
        run=self.service.advance(self.run['id'])['run']
        self.assertEqual(run['state'],'DEFERRED')
        self.assertEqual(run['defer']['reason'],'STUDIO_CLOSED_BEFORE_SAAS_ADMISSION')
        self.assertIsNone(run['active_call'])
        self.assertEqual(run['calls'][-1]['status'],'NOT_SUBMITTED')
        self.assertEqual(run['journal']['counts']['model_responses'],0)
        self.assertEqual(run['calls'][-1]['outcome_summary']['receipt']['external_send_count'],0)
        self.broker.plan.assert_not_called(); self.broker.execute.assert_not_called()

    def test_manual_readback_reconciles_old_record_without_replay(self):
        old,call=self.legacy()
        run=self.service.readback({'id':old['id']})['run']
        self.assertEqual(run['state'],'DEFERRED'); self.assertEqual(run['model_calls'],1)
        self.assertEqual(run['step'],0); self.assertIsNone(run['active_call'])
        self.assertEqual(run['calls'][-1]['outcome_summary']['receipt']['request_id'],call['id'])
        archive=self.owner.registry.get(run['calls'][-1]['archive_ref'])['artifact']['payload']
        self.assertEqual(archive['result']['refusal'],REFUSAL)
        again=self.service.readback({'id':old['id']})['run']; self.assertEqual(run['revision'],again['revision'])
        self.broker.get.assert_called_once_with(call['id']); self.broker.plan.assert_not_called(); self.broker.execute.assert_not_called()

    def test_multipart_context_binding_and_explicit_recovery(self):
        from lion_studio import problem_resource_input as inputs
        with patch.object(inputs.resource_transport,'HOST_ID','host_synthetic_moon'):
            old,call=self.legacy()
            package=inputs.resource_transport.prepare(self.owner.registry.workspace,old,call)
            call['cognitive_resource_input']=inputs.resource_transport.materialize(package)
            self.service._save(old)
            self.assertFalse(self.service._settle_unsent_shutdown(old,{**call,
                'cognitive_resource_input':{**call['cognitive_resource_input'],'resource_id':'0'*64}},REFUSAL))
            run=self.service.readback({'id':old['id']})['run']
            self.assertEqual(run['state'],'DEFERRED'); self.assertEqual(run['calls'][-1]['status'],'NOT_SUBMITTED')

    def test_expired_history_remains_expired_and_does_not_infer(self):
        old,_=self.legacy(expired=True)
        run=self.service.readback({'id':old['id']})['run']
        self.assertEqual(run['state'],'TIMED_OUT'); self.assertIsNone(run['active_call'])
        self.assertEqual(run['calls'][-1]['status'],'NOT_SUBMITTED')
        self.broker.plan.assert_not_called(); self.broker.execute.assert_not_called()

    def test_transient_broker_read_failure_keeps_original_proof_for_a_later_read(self):
        old,call=self.legacy()
        self.broker.get.side_effect=OSError('unavailable')
        first=self.service.readback({'id':old['id']})['run']
        self.assertEqual(first['state'],'OUTCOME_UNKNOWN')
        self.assertEqual(first['calls'][-1]['last_observation'],REFUSAL)
        self.broker.get.side_effect=KeyError(call['id'])
        later=self.service.readback({'id':old['id']})['run']
        self.assertEqual(later['calls'][-1]['status'],'NOT_SUBMITTED')

    def test_terminal_history_remains_terminal(self):
        old,_=self.legacy(state='CANCELLED')
        run=self.service.readback({'id':old['id']})['run']
        self.assertEqual(run['state'],'CANCELLED'); self.assertIsNone(run['active_call'])
        self.assertEqual(run['calls'][-1]['status'],'NOT_SUBMITTED')

    def test_ambiguous_evidence_preserves_the_call(self):
        old,call=self.legacy()
        for field,value in [('dispatch_started',False),('context_digest','1'*64),('prompt','altered'),('provider','LOCAL'),('status','IN_PROGRESS'),
                            ('provider_preparation',{**call['provider_preparation'],'phase':'READY_FOR_ADMISSION'})]:
            with self.subTest(field=field):
                self.assertFalse(self.service._settle_unsent_shutdown(old,{**call,field:value},REFUSAL))
        self.assertFalse(self.service._settle_unsent_shutdown(old,call,{**REFUSAL,'qualification':'later provider error'}))
        self.broker.get.assert_not_called()
        for reason in [KeyError('other-id'),OSError('unavailable'),None]:
            self.broker.get.side_effect=reason
            self.broker.get.return_value={'id':call['id'],'state':'PLANNED'}
            self.assertIsNot(self.service._settle_unsent_shutdown(old,call,REFUSAL),True)
        self.assertEqual(old['active_call'],call['id']); self.assertEqual(call['status'],'ADMISSION_PENDING')
        self.broker.plan.assert_not_called(); self.broker.execute.assert_not_called()
