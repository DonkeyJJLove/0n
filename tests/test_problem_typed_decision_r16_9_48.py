"""Typed decisions retain ordinary kernel and phase gates; no real provider."""
from copy import deepcopy
import json
import unittest

from lion_studio import problem_decision as decisions, problem_kernel as kernel, problem_tools as tools
from lion_studio import problem_reconnaissance as recon
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as fixture_module
import test_problem_reconnaissance_r16_9_31 as recon_tests


class TypedDecisionTests(unittest.TestCase):
    def state(self):
        return kernel.create('typed','Compute the requested result',{},tools.catalog())

    def answer(self,cap='data.aggregate',args=None):
        return {'focus':'root','reason':'Compute using the registered exact arithmetic tool',
            'operation':{'capability':cap,'arguments':args or {'operation':'sum','values':[2,3]},'role':'MODEL'}}

    def test_reserves_normal_cursor_and_retains_reason_without_invented_reasoning(self):
        state=self.state();value=self.answer();op=kernel.reserve(state,value,decoder=decisions.decode)
        self.assertEqual(state['step'],1);self.assertEqual(state['state'],'OPERATING')
        self.assertEqual(state['briefs'][0]['value'],value)
        self.assertNotIn('core',state['briefs'][0]['value'])
        self.assertNotIn('hypothesis',state['briefs'][0]['value'])
        self.assertEqual(state['briefs'][0]['epistemic_class'],'INFER')
        self.assertEqual(state['observations'],[]);self.assertEqual(op['arguments']['values'],[2,3])

    def test_owner_argument_types_unknown_tools_and_unknown_focus_still_rejected(self):
        for value in [self.answer('unregistered.action'),self.answer(args={'operation':'sum','values':'not-array'}),
                {**self.answer(),'focus':'missing'}]:
            state=self.state();op=kernel.reserve(state,value,decoder=decisions.decode)
            self.assertIsNone(op);self.assertIsNone(state['pending']);self.assertEqual(state['step'],1)
            self.assertEqual(state['observations'][-1]['result']['status'],'REJECTED_PROPOSAL')

    def test_duplicate_nonfinite_extra_fields_and_nonliteral_reason_are_invalid(self):
        for value in ['{"reason":"a","reason":"b","operation":{}}','{"reason":NaN}',
                {**self.answer(),'authority':'ALLOW'},{**self.answer(),'reason':{}},
                {**self.answer(),'reason':' '}]:
            with self.subTest(value=value),self.assertRaises(ValueError):decisions.decode(value,default_focus='root')

    def test_repeated_action_and_exhausted_budget_do_not_gain_a_new_admission(self):
        state=self.state();value=self.answer();op=kernel.reserve(state,value,decoder=decisions.decode)
        state['pending']=None;state['state']='REASONING'
        self.assertIsNone(kernel.reserve(state,value,decoder=decisions.decode))
        self.assertIn('REPEATED_ACTION',state['observations'][-1]['result']['reason'])
        state['step']=state['budget']['max_steps'];state['state']='REASONING'
        self.assertIsNone(kernel.reserve(state,value,decoder=decisions.decode))
        self.assertEqual(state['defer']['reason'],'STEP_BUDGET_EXHAUSTED')

    def test_generation_changes_only_outer_carrier_and_retains_exact_operation_constraints(self):
        old=tools.action_response_schema(allowed_ids=['source.read','source.discover'],focus_ids=['root'],strict_carrier=True)
        before=deepcopy(old);new=decisions.schema(old)
        self.assertEqual(old,before)
        self.assertEqual(new['properties']['operation'],old['properties']['operation'])
        self.assertEqual(new['properties']['focus'],old['properties']['focus'])
        self.assertEqual(new['required'],['focus','reason','operation'])
        self.assertNotIn('core',new['properties'])

    def test_runtime_measures_and_generates_same_trusted_typed_operation_schema(self):
        import test_local_model_invocations_r16_9_2 as inv
        f=inv.LocalModelInvocationTests();f.setUp();self.addCleanup(f.doCleanups)
        data={'focus_ids':['root'],'allowed_action_ids':['data.aggregate'],'decision_protocol':decisions.POLICY}
        prompt,_=cognitive_prompt(decisions.INSTRUCTION,data,mission_id='mission',call_id='typed',provider='LOCAL')
        f.response['choices']=[{'message':{'content':json.dumps(self.answer())},'finish_reason':'stop'}]
        result=f.bridge.invoke_model({**f.arguments('typed'),'message':prompt,'instruction_profile':'TIGER_NEXT_ACTION_V5','reasoning_effort':'low'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=f.generations()[0][2];measured=next(body for _,path,body in f.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        schema=sent['response_format']['json_schema']['schema']
        self.assertNotIn('core',schema['properties'])
        self.assertEqual([row['properties']['capability']['enum'][0] for row in schema['properties']['operation']['oneOf']],['data.aggregate'])

    def test_initial_plan_compiles_through_same_owner_and_role_scope_blocks_worker(self):
        helper=recon_tests.ReconnaissanceTests('runTest');self.addCleanup(helper.doCleanups)
        _,service,run=helper.start()
        call=service._prepare_call(run)
        self.assertEqual(call['decision_protocol'],decisions.POLICY)
        self.assertEqual(call['reasoning_effort'],'low')
        value=self.answer('source.worker',{'provider':'LOCAL','artifact_id':'code','task':'Premature work','sources':[{'path':'x.py','selection':'CURRENT_FILE'}]})
        self.assertIsNone(service._reserve_reasoning(run,call,json.dumps(value)))
        self.assertIn('PROBLEM_ROLE_OPERATION_BLOCKED',run['observations'][-1]['result']['reason'])
        run['stalls']=0
        proposal=self.answer('goal.plan',{'source':{'work':[{'description':'Construct the requested code','paths':['new.py']}],
            'evidence':[{'description':'Observe its requested result'}]},'data':[]})
        op=service._reserve_reasoning(run,call,json.dumps(proposal))
        self.assertIsNotNone(op);self.assertIn('obligations',op['arguments'])
        self.assertEqual(run['source_effect'],'NONE');self.assertEqual(run['artifacts'],{})
        result=service._operate(run)['run']
        from lion_studio.problem_solving import model_projection
        view=model_projection(result)
        self.assertEqual(view['last_brief']['reason'],proposal['reason'])
        self.assertNotIn('hypothesis',view['last_brief'])

    def test_legacy_carrier_still_uses_its_full_validator(self):
        old=fixture_module.brief('data.aggregate',{'operation':'sum','values':[1,2]})
        self.assertEqual(decisions.decode(old),kernel.decode(old))
        broken={**old,'core':'a paragraph'}
        with self.assertRaises(ValueError):decisions.decode(broken)

    def test_typed_synthesis_rearms_cadence_without_fabricating_core(self):
        state=self.state();state['acceptance_policy']='GOAL_OBLIGATIONS_V1'
        for n in range(3):
            kernel.observe(state,{'capability':'source.discover','arguments':{'path':str(n)}},
                {'status':'OBSERVED','items':[]},observer='deterministic:test')
        state['calls']=[{'id':'typed-call','status':'COMPLETED','reconnaissance_contract':{'owner_step':0,'read_count':3}}]
        kernel.reserve(state,self.answer(),decoder=decisions.decode)
        view=recon.view(state)
        self.assertFalse(view['review_due'])
        self.assertEqual(view['previous_synthesis']['brief']['reason'],self.answer()['reason'])
        self.assertNotIn('core',view['previous_synthesis']['brief'])

    def test_rejection_feedback_is_not_reused_after_a_new_real_operation(self):
        state=self.state()
        kernel.reserve(state,self.answer('missing.tool'),decoder=decisions.decode)
        before=deepcopy(state)
        feedback=decisions.feedback(state)
        self.assertIn('PROBLEM_CAPABILITY_UNBOUND',feedback['diagnostic']['reason'])
        self.assertEqual(state,before)
        self.assertEqual(feedback['proposal_read'],'/problem/briefs/0')
        kernel.observe(state,{'capability':'source.read','arguments':{'path':'a.py'}},
            {'status':'OBSERVED','content':'VALUE=1'},observer='deterministic:test')
        self.assertIsNone(decisions.feedback(state))


if __name__=='__main__':unittest.main()
