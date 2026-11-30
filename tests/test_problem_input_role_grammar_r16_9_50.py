"""Actual LOCAL selected a forbidden snapshot because its enum was unconstrained."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from lion_studio import problem_agenda as agenda, problem_input_view as inputs, problem_generation as gen
from lion_studio import problem_kernel as kernel
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving, model_projection
from lion_studio.problem_semantics import build
from lion_studio.problem_tools import action_response_schema


class InputRoleGrammarTests(unittest.TestCase):
    def fixture(self):
        import test_problem_loop_r16_9_24 as f
        actual=json.loads((Path(__file__).parent/'fixtures/problem_snapshot_role_i41.json').read_text(encoding='utf-8'))
        originals=json.loads((Path(__file__).parent/'fixtures/problem_readonly_input_need_i40.json').read_text(encoding='utf-8'))
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        h.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:{
            **deepcopy(actual['context']['subject']),'sources':deepcopy(actual['context']['source_index'])})
        for captured in originals['captures'].values():
            for row in captured['files']:(h.root/row['path']).write_bytes(row['content'].encode('utf-8'))
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'input-role-enum','description':actual['goal'],
            'context':actual['context']['operator_context'],'ref':actual['context']['selection'],
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        agenda.plan(state,{'obligations':deepcopy(actual['goal_agenda']['obligations'])})
        service.tools.run(state,{'capability':'goal.inspect','arguments':{'plan_digest':state['goal_agenda']['plan_digest'],
            'verdict':'ACCEPT','assessment':'Controlled future-plan assessment; no completed result'}})
        op={'capability':'source.read','arguments':{'path':'api.py','limit':1000}}
        kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
        state['semantic_cloud']=build(state)
        return h,service,models,state,actual

    def choices(self,schema):
        return {r['properties']['capability']['enum'][0] for r in schema['properties']['operation']['oneOf']}

    def test_actual_counterexample_now_carries_the_same_allowed_operations_as_owner_and_interfaces(self):
        _,service,models,state,actual=self.fixture();before=deepcopy(state)
        for c in actual['last_calls']:
            old=prompt_data(c['prompt'])
            self.assertNotIn('allowed_action_ids',old)
            self.assertNotIn('source.snapshot',old['capability_registration']['current_role_allowed_ids'])
            self.assertEqual(json.loads(c['last_observation']['answer'])['operation']['capability'],'source.snapshot')
        self.assertIn('source.snapshot',self.choices(action_response_schema(worker_code=True)))
        self.assertEqual(inputs.focus(state)['obligation']['target'],'consumer.py')
        call=service._new_call(state,purpose='REASON',provider='LOCAL',role='Koordynator problemu',
            instruction='',data=model_projection(state))
        value=prompt_data(call['prompt']);allowed=set(value['allowed_action_ids'])
        self.assertEqual(allowed,set(value['capability_registration']['current_role_allowed_ids']))
        self.assertEqual(allowed,set(call['role_contract']['allowed_capabilities']))
        self.assertEqual(allowed,set(value['interfaces']))
        self.assertNotIn('source.snapshot',allowed)
        self.assertEqual(self.choices(action_response_schema(worker_code=True,allowed_ids=value['allowed_action_ids'])),allowed)
        self.assertEqual(state['goal_agenda'],before['goal_agenda']);self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')

    def test_runtime_measurement_and_invocation_share_the_restricted_prerequisite_grammar(self):
        import test_local_model_invocations_r16_9_2 as inv
        _,service,models,state,_=self.fixture()
        call=service._new_call(state,purpose='REASON',provider='LOCAL',role='Koordynator problemu',
            instruction='',data=model_projection(state))
        h=inv.LocalModelInvocationTests();h.setUp();self.addCleanup(h.doCleanups);h.context_tokens=8192
        decision={'focus':'root','reason':'Read the required consumer input.','operation':{
            'capability':'source.read','role':'reader','arguments':{'path':'consumer.py','limit':1000}}}
        h.response['choices']=[{'message':{'content':json.dumps(decision)},'finish_reason':'stop'}]
        observed=h.bridge.invoke_model({**h.arguments('input-role-carrier'),'message':call['prompt'],
            'instruction_profile':'TIGER_NEXT_ACTION_V5'})
        self.assertEqual(observed['status'],'COMPLETED')
        sent=h.generations()[0][2];measured=next(data for _,path,data in h.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(self.choices(sent['response_format']['json_schema']['schema']),
            set(prompt_data(call['prompt'])['allowed_action_ids']))
        self.assertNotIn('source.snapshot',self.choices(sent['response_format']['json_schema']['schema']))
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_normal_source_read_releases_prerequisite_without_snapshot_artifact_or_false_completion(self):
        h,service,models,state,_=self.fixture();files={p.name:p.read_bytes() for p in h.root.iterdir() if p.is_file()}
        self.assertIsNone(gen.focus(state))
        op={'capability':'source.read','arguments':{'path':'consumer.py','limit':1000}}
        result=service.tools.run(state,op);kernel.observe(state,op,result,observer='deterministic:source.read')
        self.assertEqual(result['status'],'OBSERVED');self.assertIsNone(inputs.focus(state))
        self.assertIsNotNone(gen.focus(state));self.assertEqual(state['artifacts'],{})
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual({p.name:p.read_bytes() for p in h.root.iterdir() if p.is_file()},files)
        self.assertEqual(models.calls,[])


if __name__=='__main__':unittest.main()
