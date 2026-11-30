"""Actual adapter/controller integration; model outputs and outages are fixtures."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import test_problem_loop_r16_9_24 as fixtures
from lion_studio.problem_provider_availability import saas_pre_submission_absence
from lion_studio.problem_solving import ProblemModels, ProblemSolving
from lion_studio.store import ConflictError

REASON='CANONICAL_CONNECTION_BLOCKED: CANONICAL_COMPONENTS_UNAVAILABLE'


class SaaSPreparationTests(unittest.TestCase):
    def producer(self, lookup):
        events=[]
        def unavailable():
            events.append('ensure')
            raise ValueError(REASON)
        def get(identity):
            events.append(('get',identity))
            return lookup(identity)
        broker=SimpleNamespace(get=get,plan=Mock(side_effect=AssertionError('plan must not run')),
            execute=Mock(side_effect=AssertionError('execute must not run')))
        owner=SimpleNamespace(ensure_provider=unavailable,devices=SimpleNamespace(broker=broker))
        model=ProblemModels(owner);model._admission_guard=Mock()
        call={'id':'tiger-exact-owned','provider':'SAAS','context_digest':'c'*64}
        return model,broker,call,events

    def exact_absence(self, identity):
        raise KeyError(identity)

    def test_actual_adapter_attests_only_exact_missing_intent_before_execute(self):
        model,broker,call,events=self.producer(self.exact_absence)
        value=model.submit({},call)
        self.assertEqual(value['status'],'REJECTED')
        refusal=saas_pre_submission_absence(call,value)
        self.assertIsNotNone(refusal)
        proof=refusal['receipt']['preparation_refusal']
        self.assertEqual(proof['request_id'],call['id'])
        self.assertEqual(proof['invocation_context_digest'],call['context_digest'])
        self.assertEqual(proof['broker_state'],'NOT_FOUND')
        self.assertEqual(events,['ensure',('get',call['id'])])
        self.assertEqual(model._admission_guard.call_count,2)
        broker.plan.assert_not_called();broker.execute.assert_not_called()

    def test_incidental_key_error_does_not_attest_missing_intent(self):
        def incidental(identity):
            raise KeyError('malformed-internal-field')
        model,broker,call,_=self.producer(incidental)
        value=model.submit({},call)
        self.assertEqual(value['status'],'OUTCOME_UNKNOWN')
        self.assertEqual(value['reason'],'PROBLEM_SAAS_PREPARATION_EXACT_ABSENCE_UNPROVEN')
        self.assertIsNone(saas_pre_submission_absence(call,value))
        broker.plan.assert_not_called();broker.execute.assert_not_called()

    def test_unavailable_journal_observation_stays_unknown(self):
        def failed_read(identity):
            raise OSError('controlled journal read unavailable')
        model,broker,call,_=self.producer(failed_read)
        value=model.submit({},call)
        self.assertEqual(value['status'],'OUTCOME_UNKNOWN')
        self.assertIsNone(saas_pre_submission_absence(call,value))
        broker.plan.assert_not_called();broker.execute.assert_not_called()

    def test_existing_uncertain_intent_is_read_exactly_instead_of_replayed(self):
        def existing(identity):
            return {'id':identity,'state':'SEND_UNKNOWN','send_count':1,
                    'canonical_request_id':'saas-existing-exact'}
        model,broker,call,events=self.producer(existing)
        value=model.submit({},call)
        self.assertEqual(value['status'],'OUTCOME_UNKNOWN')
        self.assertEqual(value['receipt']['request_id'],call['id'])
        self.assertEqual(value['receipt']['send_count'],1)
        self.assertIsNone(saas_pre_submission_absence(call,value))
        self.assertEqual(events,['ensure',('get',call['id']),('get',call['id'])])
        broker.plan.assert_not_called();broker.execute.assert_not_called()

    def test_existing_inert_plan_is_not_absence_even_when_send_count_is_zero(self):
        model,broker,call,events=self.producer(lambda identity:{'id':identity,'state':'PLANNED','send_count':0})
        value=model.submit({},call)
        self.assertEqual(value['status'],'IN_PROGRESS')
        self.assertIsNone(saas_pre_submission_absence(call,value))
        self.assertEqual(events,['ensure',('get',call['id']),('get',call['id'])])
        broker.plan.assert_not_called();broker.execute.assert_not_called()

    def test_retired_call_during_preparation_cannot_mint_an_absence_receipt(self):
        model,broker,call,events=self.producer(self.exact_absence)
        model._admission_guard=Mock(side_effect=[None,ConflictError('PROBLEM_CALL_RETIRED_BEFORE_ADMISSION')])
        value=model.submit({},call)
        self.assertEqual(value['status'],'OUTCOME_UNKNOWN')
        self.assertIsNone(saas_pre_submission_absence(call,value))
        self.assertEqual(events,['ensure'])
        broker.plan.assert_not_called();broker.execute.assert_not_called()

    def controller(self, *, near_call_limit=False, near_step_limit=False):
        f=fixtures.ProblemLoopTests('runTest');f.setUp();self.addCleanup(f.doCleanups)
        counts={'ensure':0,'gets':[]}
        def unavailable():
            counts['ensure']+=1
            raise ValueError(REASON)
        def absent(identity):
            counts['gets'].append(identity)
            raise KeyError(identity)
        f.owner.ensure_provider=unavailable
        f.owner.devices.broker.get=absent
        f.owner.devices.broker.plan=Mock(side_effect=AssertionError('no external plan'))
        f.owner.devices.broker.execute=Mock(side_effect=AssertionError('no external execute'))
        actual=ProblemModels(f.owner)
        class ModelOwner(fixtures.Models):
            def submit(self, state, call):
                if call['provider']=='SAAS':
                    self.calls.append(deepcopy(call))
                    value=actual.submit(state,call);self.results[call['id']]=deepcopy(value)
                    return value
                return super().submit(state,call)
        models=ModelOwner([fixtures.brief('context.read',{'pointer':'/input_context/operator_context/numbers'})])
        service=ProblemSolving(f.owner,models=models,background=False,acceptance_policy='LEGACY_PROPOSAL_V1')
        state=service.prepare({'id':'preparation-fallback','description':'Analyze the exact supplied numbers',
            'coordinator':'LOCAL','context':{'numbers':[2,4,6]},'criteria':[],
            'budget':{'max_steps':24,'max_model_calls':12,'max_stalls':2}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        # Reproduce a strategy-selected SaaS perspective; the operator's
        # original coordinator, program and global budget remain unchanged.
        state.update(reasoning_provider='SAAS',stalls=state['budget']['max_stalls']-1)
        if near_step_limit:state['step']=state['budget']['max_steps']-1
        if near_call_limit:state['model_calls']=state['budget']['max_model_calls']-1
        service._save(state)
        return f,counts,models,service,state

    def test_real_controller_switches_once_after_closed_absence_and_keeps_budget_and_goal(self):
        f,counts,models,service,original=self.controller()
        refused=service.advance(original['id'])['run']
        self.assertEqual(refused['state'],'REASONING')
        self.assertEqual(refused['coordinator'],'LOCAL')
        self.assertEqual(refused['reasoning_provider'],'LOCAL')
        self.assertEqual(refused['stalls'],0)
        self.assertNotIn('defer',refused)
        self.assertTrue(refused['availability_fallback_used'])
        self.assertEqual(refused['known_provider_refusals']['SAAS']['receipt']['preparation_refusal']['broker_state'],'NOT_FOUND')
        self.assertEqual(refused['budget'],original['budget'])
        self.assertEqual(refused['goal'],original['goal']);self.assertEqual(refused['criteria'],original['criteria'])
        self.assertEqual(refused['program'],original['program'])
        pending=service.advance(original['id'])['run']
        self.assertEqual([call['provider'] for call in models.calls],['SAAS','LOCAL'])
        self.assertNotEqual(models.calls[0]['id'],models.calls[1]['id'])
        self.assertEqual(pending['pending']['capability'],'context.read')
        observed=service.advance(original['id'])['run']
        self.assertEqual(observed['observations'][-1]['operation']['capability'],'context.read')
        self.assertEqual(observed['source_effect'],'NONE')
        self.assertEqual(observed['model_calls'],2)
        self.assertEqual(counts['ensure'],1)
        self.assertEqual(counts['gets'],[models.calls[0]['id']])
        f.owner.devices.broker.plan.assert_not_called();f.owner.devices.broker.execute.assert_not_called()

    def test_closed_absence_cannot_revive_consumed_global_step_budget(self):
        _,counts,models,service,original=self.controller(near_step_limit=True)
        stopped=service.advance(original['id'])['run']
        self.assertEqual(stopped['state'],'DEFERRED')
        self.assertEqual(stopped['defer']['reason'],'STEP_BUDGET_EXHAUSTED')
        for _ in range(3):service.advance(original['id'])
        self.assertEqual([call['provider'] for call in models.calls],['SAAS'])
        self.assertEqual(counts['ensure'],1)

    def test_closed_absence_cannot_buy_another_model_call_after_global_budget(self):
        _,counts,models,service,original=self.controller(near_call_limit=True)
        service.advance(original['id'])
        stopped=service.advance(original['id'])['run']
        self.assertEqual(stopped['state'],'DEFERRED')
        self.assertEqual(stopped['defer']['reason'],'MODEL_CALL_BUDGET_EXHAUSTED')
        for _ in range(3):service.advance(original['id'])
        self.assertEqual([call['provider'] for call in models.calls],['SAAS'])
        self.assertEqual(counts['ensure'],1)


if __name__=='__main__':unittest.main()
