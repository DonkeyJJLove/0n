"""R80: one alternate decision cannot silently replace the admitted coordinator.

Controlled model returns exercise the actual owner reducer. No live service,
transport, source publication or externally supplied answer is involved.
"""
from copy import deepcopy
import json
import time
import unittest
from unittest.mock import Mock

import test_problem_decision_carrier_r16_9_33 as fixtures
import test_problem_loop_r16_9_24 as loops
from lion_studio import problem_generation as generation
from lion_studio.problem_declared_work import MANUAL
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import digest


class BoundedPerspectiveTests(unittest.TestCase):
    def state(self):
        return {'state':'DEFERRED','defer':{'reason':'NO_ADMISSIBLE_PROGRESS'},
            'coordinator':'SAAS','reasoning_provider':'SAAS',
            'coordination_policy':generation.POLICY,'work_dispatch_policy':MANUAL,
            'active_call':None,'pending':None,'calls':[], 'observations':[],
            'artifacts':{},'source_pins':{},'step':7,'model_calls':9,'stalls':3,
            'budget':{'max_steps':256,'max_model_calls':512},
            'deadline_unix':time.time()+300,'source_effect':'NONE','goal_verified':False}

    def owner(self):
        owner=object.__new__(ProblemSolving);owner._event=Mock();return owner

    def alternate(self,owner,state):
        owner._known_stall_handoff(state)
        self.assertEqual(state['reasoning_provider'],'LOCAL')
        call={'id':'exact-alternate-call','purpose':'REASON','provider':'LOCAL','status':'ADMISSION_PENDING'}
        owner._bind_stall_perspective(state,call)
        return call

    def test_known_alternate_outcome_returns_without_changing_operation_budgets_or_evidence(self):
        owner=self.owner();state=self.state();call=self.alternate(owner,state)
        operation={'capability':'source.worker','arguments':{'provider':'LOCAL','task':'One selected edit.'}}
        state['pending']=deepcopy(operation);state['stalls']=2;before=deepcopy(state)
        call['status']='COMPLETED';owner._return_stall_perspective(state,call)
        self.assertEqual(state['reasoning_provider'],'SAAS');self.assertNotIn('bounded_stall_perspective',state)
        self.assertEqual(state['pending'],operation,'Worker provider remains the model-selected operation data')
        for key in ('budget','deadline_unix','step','model_calls','stalls','observations','artifacts','source_effect','goal_verified','coordinator','cognitive_handoffs'):
            self.assertEqual(state[key],before[key],key)

    def test_known_refusal_or_truncation_returns_but_does_not_resolve_failure(self):
        for status in ('REJECTED','TRUNCATED','NO_FINAL_TEXT','FAILED'):
            with self.subTest(status=status):
                owner=self.owner();state=self.state();call=self.alternate(owner,state)
                state['stalls']=2;call['status']=status
                owner._return_stall_perspective(state,call)
                self.assertEqual(state['reasoning_provider'],'SAAS');self.assertEqual(state['stalls'],2)
                self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')

    def test_unknown_and_inflight_outcomes_keep_exact_binding_and_never_rotate(self):
        for status in ('ADMISSION_PENDING','IN_PROGRESS','NOT_FOUND','OUTCOME_UNKNOWN'):
            with self.subTest(status=status):
                owner=self.owner();state=self.state();call=self.alternate(owner,state)
                state['active_call']=call['id'];call['status']=status;before=deepcopy(state)
                owner._return_stall_perspective(state,call);owner._known_stall_handoff(state)
                self.assertEqual(state,before)

    def test_other_call_or_other_role_cannot_consume_the_one_reason_perspective(self):
        owner=self.owner();state=self.state();owner._known_stall_handoff(state)
        before=deepcopy(state)
        for purpose in ('PLAN_REVIEW','PLAN_REPAIR','SOURCE_WORKER','REVIEW'):
            call={'id':'other','purpose':purpose,'provider':'LOCAL','status':'COMPLETED'}
            owner._bind_stall_perspective(state,call);owner._return_stall_perspective(state,call)
            self.assertEqual(state,before);self.assertNotIn('bounded_stall_perspective',call)
        call={'id':'chosen','purpose':'REASON','provider':'LOCAL','status':'COMPLETED'}
        owner._bind_stall_perspective(state,call);wrong=deepcopy(call);wrong['id']='another'
        before=deepcopy(state);owner._return_stall_perspective(state,wrong);self.assertEqual(state,before)

    def test_return_does_not_buy_another_handoff_on_identical_material(self):
        owner=self.owner();state=self.state();call=self.alternate(owner,state)
        call['status']='COMPLETED';owner._return_stall_perspective(state,call)
        state.update(state='DEFERRED',stalls=3,defer={'reason':'NO_ADMISSIBLE_PROGRESS'})
        before=deepcopy(state);owner._known_stall_handoff(state);self.assertEqual(state,before)
        self.assertEqual(len(state['cognitive_handoffs']),1)

    def test_legacy_program_keeps_its_prior_handoff_policy(self):
        owner=self.owner();state=self.state();state.pop('work_dispatch_policy')
        owner._known_stall_handoff(state)
        self.assertEqual(state['reasoning_provider'],'LOCAL');self.assertNotIn('bounded_stall_perspective',state)

    def start(self,proposals):
        helper=fixtures.DecisionCarrierTests('runTest');self.addCleanup(helper.doCleanups)
        fixture,service,models,state=helper.start();helper.plan(state,reviewed=True)
        state.update(coordination_policy=generation.POLICY,work_dispatch_policy=MANUAL)
        # The inherited UI fixture has synthetic subject pins. This test
        # isolates reducer routing and never executes the selected operation.
        service._current=Mock()
        state.update(state='DEFERRED',stalls=3,defer={'reason':'NO_ADMISSIBLE_PROGRESS'})
        service._known_stall_handoff(state);models.proposals=list(proposals);service._save(state)
        return service,models,state

    def test_actual_advance_restores_saas_after_local_decision_and_retains_selected_read(self):
        service,models,state=self.start([loops.brief('source.read',{'path':'component.js','limit':100})])
        run=service.advance(state['id'])['run'];raw=service._load(state['id'])['payload']
        self.assertEqual([call['provider']for call in models.calls],['LOCAL'])
        self.assertEqual(raw['reasoning_provider'],'SAAS');self.assertEqual(raw['coordinator'],'SAAS')
        self.assertEqual(raw['pending']['capability'],'source.read')
        self.assertEqual(raw['pending']['arguments'],{'path':'component.js','limit':100})
        self.assertNotIn('bounded_stall_perspective',raw);self.assertEqual(raw['source_effect'],'NONE')
        self.assertEqual(raw['model_calls'],state['model_calls']+1);self.assertFalse(raw['goal_verified'])

    def test_actual_unknown_result_is_read_back_once_before_coordinator_return(self):
        service,models,state=self.start([{'status':'OUTCOME_UNKNOWN','reason':'Controlled lost acknowledgement'}])
        service.advance(state['id']);waiting=deepcopy(service._load(state['id'])['payload'])
        self.assertEqual(waiting['state'],'OUTCOME_UNKNOWN');self.assertEqual(waiting['reasoning_provider'],'LOCAL')
        call_id=waiting['active_call'];self.assertEqual(waiting['bounded_stall_perspective']['call_id'],call_id)
        models.results[call_id]={'status':'COMPLETED','answer':json.dumps(loops.brief('source.read',{'path':'component.js','limit':100}))}
        service.advance(state['id'],readback_only=True);finished=service._load(state['id'])['payload']
        self.assertEqual(len(models.calls),1);self.assertEqual(models.reads,[call_id])
        self.assertEqual(finished['reasoning_provider'],'SAAS');self.assertIsNone(finished['active_call'])
        self.assertEqual(finished['pending']['capability'],'source.read')
        self.assertEqual(finished['source_effect'],'NONE');self.assertFalse(finished['goal_verified'])


if __name__=='__main__':unittest.main()
