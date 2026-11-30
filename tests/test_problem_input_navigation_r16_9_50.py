"""I53 actual input navigation loop, retained as evidence rather than replayed."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from lion_studio import problem_agenda as agenda, problem_generation as gen
from lion_studio import problem_input_view as inputs, problem_kernel as kernel
from lion_studio import problem_reconnaissance as recon, problem_worker as worker
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import validate
from lion_studio.problem_semantics import build
from lion_studio.problem_solving import ProblemSolving, model_projection, capability_registration
from lion_studio.problem_tools import action_response_schema


class InputNavigationTests(unittest.TestCase):
    def fixture(self):
        import test_problem_loop_r16_9_24 as f
        witness=(Path(__file__).parent/'fixtures/problem_input_navigation_i53.json').read_bytes()
        self.assertEqual(sha256(witness).hexdigest(),
            'e0ac58eadf41c6da13937b31aba57fe5747624e530156e1bcde9024080b9ff20')
        actual=json.loads(witness);old=actual['state']
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        subject=deepcopy(old['context']['subject']);subject['sources']=deepcopy(old['context']['source_index'])
        h.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:deepcopy(subject))
        originals=json.loads(actual['qualification_summary_raw'])['independent_oracle']['postimages']
        for name,text in originals.items():(h.root/name).write_bytes(text.encode())
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'i53-input-navigation-private','description':old['goal'],
            'ref':old['context']['selection'],'context':old['context']['operator_context'],
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        for key in ('goal_agenda','model_plan_reviews','source_pins','knowledge_ledger','source_workflow'):
            state[key]=deepcopy(old[key])
        # Exact prefix after the actual worker reported its missing peer and
        # before the five subsequent navigation calls. No live call is reused.
        state['observations']=deepcopy(old['observations'][:9])
        state['calls']=deepcopy(old['calls'][:9]);state['semantic_cloud']=build(state)
        self.assertEqual(state['observations'][-1]['result']['status'],'NO_CHANGES_PROPOSED')
        self.assertEqual(state['observations'][-1]['result']['needs'],['consumer.py'])
        return h,service,models,state,actual

    def grammar(self,packet):
        return recon.constrain_read_grammar(action_response_schema(worker_code=True,strict_carrier=True,
            focus_ids=packet['focus_ids'],allowed_ids=packet['allowed_action_ids']),packet)

    def ports(self,schema):
        return {row['properties']['capability']['enum'][0]:row['properties']['arguments']
            for row in schema['properties']['operation']['oneOf']}

    def test_actual_wrong_reads_and_rediscovery_are_excluded_while_revision_remains_available(self):
        _,service,models,state,actual=self.fixture();before=deepcopy(state)
        call=service._new_call(deepcopy(state),purpose='REASON',provider='LOCAL',role='Koordynator wejścia',
            instruction='',data=model_projection(state))
        packet=prompt_data(call['prompt']);ports=self.ports(self.grammar(packet))
        self.assertEqual(packet['input_focus']['obligation']['target'],'consumer.py')
        self.assertEqual(packet['goal'],before['goal']);self.assertEqual(packet['frozen_criteria'],before['criteria'])
        self.assertEqual(packet['input_context']['operator_context'],before['context']['operator_context'])
        self.assertEqual(set(ports),set(packet['allowed_action_ids']))
        self.assertEqual(set(ports),set(call['role_contract']['allowed_capabilities']))
        self.assertNotIn('capability.discover',ports)
        self.assertIn('goal.revise',ports);self.assertIn('context.read',ports);self.assertIn('problem.defer',ports)
        seen=0
        for attempt in actual['attempts']:
            if attempt['provider']!='LOCAL' or attempt['role']!='Koordynator wejścia':continue
            operation=json.loads(attempt['answer'])['operation'];seen+=1
            if operation['capability']=='capability.discover':
                self.assertNotIn(operation['capability'],ports)
            else:
                self.assertEqual(operation['arguments']['path'],'api.py')
                with self.assertRaises(ValueError):validate(operation['arguments'],ports['source.read'])
        self.assertEqual(seen,5)
        for name,args in [('source.read',{'path':'consumer.py','limit':4000}),
                ('source.search',{'path':'consumer.py','needle':'scale'})]:
            validate(args,ports[name])
            with self.assertRaises(ValueError):validate({**args,'artifact_id':'implementation'},ports[name])
        self.assertEqual(state,before);self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_real_local_measurement_and_generation_use_the_same_selected_path_grammar(self):
        import test_local_model_invocations_r16_9_2 as inv
        _,service,models,state,_=self.fixture()
        call=service._new_call(state,purpose='REASON',provider='LOCAL',role='Koordynator wejścia',
            instruction='',data=model_projection(state))
        h=inv.LocalModelInvocationTests();h.setUp();self.addCleanup(h.doCleanups);h.context_tokens=8192
        decision={'focus':'root','reason':'Read the selected missing peer.','operation':{
            'capability':'source.read','role':'reader','arguments':{'path':'consumer.py','limit':4000}}}
        h.response['choices']=[{'message':{'content':json.dumps(decision)},'finish_reason':'stop'}]
        result=h.bridge.invoke_model({**h.arguments('i53-input-navigation-carrier'),'message':call['prompt'],
            'instruction_profile':'TIGER_NEXT_ACTION_V5'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=h.generations()[0][2];measured=next(data for _,path,data in h.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        ports=self.ports(sent['response_format']['json_schema']['schema'])
        validate(decision['operation']['arguments'],ports['source.read'])
        with self.assertRaises(ValueError):validate({'path':'api.py','limit':4000},ports['source.read'])
        self.assertNotIn('capability.discover',ports);self.assertEqual(models.calls,[])

    def test_selected_read_releases_peer_delivery_without_expanding_worker_write_scope_or_claiming_completion(self):
        h,service,models,state,_=self.fixture()
        files={p.name:p.read_bytes() for p in h.root.iterdir() if p.is_file()}
        chosen=inputs.focus(state);self.assertEqual(chosen['obligation']['target'],'consumer.py')
        operation=deepcopy(state['observations'][-1]['operation'])
        work=operation['arguments']['obligation_id']
        read={'capability':'source.read','arguments':{'path':'consumer.py','limit':4000}}
        result=service.tools.run(state,read);kernel.observe(state,read,result,observer='deterministic:source.read')
        self.assertEqual(result['status'],'OBSERVED');self.assertIsNone(inputs.focus(state))
        self.assertIsNotNone(gen.focus(state))
        self.assertIsNone(worker.input_need(state,work),'The owner acquired a new material input')
        self.assertIsNotNone(worker.recipient_input_need(state,work),'The worker has not received it yet')
        options=worker.delivery_context_options(state,work)
        self.assertEqual([r['path'] for r in options],['consumer.py'])
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
            worker.capture(state,operation,service.tools.source)
        packet=gen.packet(state,model_projection(state),'LOCAL',gen.focus(state))
        binding=next(row for row in packet['source_work_bindings'] if row['obligation_id']==work)
        self.assertEqual(binding['paths'],['api.py'])
        self.assertEqual(binding['required_context_refs'],[options[0]['context_ref']])
        operation['arguments']['context_refs']=[options[0]['context_ref']]
        captured=worker.capture(state,operation,service.tools.source)
        self.assertEqual([r['path'] for r in captured['files']],['api.py'])
        self.assertEqual([r['path'] for r in captured['context_input_windows']],['consumer.py'])
        self.assertTrue(captured['context_input_windows'][0]['read_only'])
        self.assertEqual(state['artifacts'],{});self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(models.calls,[])
        self.assertEqual({p.name:p.read_bytes() for p in h.root.iterdir() if p.is_file()},files)

    def test_capability_input_discovers_only_its_selected_identity_without_claiming_availability(self):
        import test_problem_input_focus_r16_9_50 as f
        h=f.InputFocusTests();self.addCleanup(h.doCleanups)
        _,service,models,state,_=h.state(False)
        agenda.plan(state,{'obligations':[
            {'id':'input','kind':'CAPABILITY','target':'requested.plugin.tool','description':'Identify the missing port'},
            {'id':'work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['new.py'],
                'description':'Construct the requested content','depends_on':['input']}]})
        service.tools.run(state,{'capability':'goal.inspect','arguments':{
            'plan_digest':state['goal_agenda']['plan_digest'],'verdict':'ACCEPT','assessment':'Controlled future-plan opinion'}})
        _,packet=inputs.packet(state,{},inputs.focus(state),'LOCAL',capability_registration(state)['current_role_allowed_ids'])
        ports=self.ports(self.grammar(packet))
        self.assertNotIn('source.read',ports);self.assertNotIn('source.search',ports)
        validate({'id':'requested.plugin.tool'},ports['capability.discover'])
        for args in ({},{'id':'source.read'},{'id':''}):
            with self.assertRaises(ValueError):validate(args,ports['capability.discover'])
        op={'capability':'capability.discover','arguments':{'id':'requested.plugin.tool'}}
        kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:capability.discover')
        self.assertIsNotNone(inputs.focus(state));self.assertIsNone(gen.focus(state))
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(models.calls,[])

    def test_new_source_requires_an_existing_candidate_identity_and_cannot_fall_back_to_absent_original(self):
        import test_problem_required_input_basis_r16_9_50 as f
        h=f.RequiredInputBasisTests();self.addCleanup(h.doCleanups)
        _,service,state,_=h.private()
        changed=deepcopy(inputs.focus(state)['obligation']);changed['target']='nested/new_module.py'
        agenda.revise(state,{'reason':'Controlled missing-original input','obligations':[changed]})
        plan=state['goal_agenda']['plan_digest'];state['model_plan_reviews'][plan]={
            'plan_digest':plan,'epistemic_class':'INFER','authority_effect':'NONE','execution_effect':'NONE','verdict':'ACCEPT'}
        target=changed['target'];state['source_pins'][target]=None
        state['candidate_source_bases']['implementation'][target]=None
        state['artifacts']['implementation']['value']['changes'].append({'path':target,'content':'VALUE = 1\n'})
        _,packet=inputs.packet(state,{},inputs.focus(state),'LOCAL',capability_registration(state)['current_role_allowed_ids'])
        ports=self.ports(self.grammar(packet))
        args={'path':target,'artifact_id':'implementation','limit':4000}
        validate(args,ports['source.read'])
        for bad in ({'path':target,'limit':4000},{**args,'artifact_id':'imagined'},
                {**args,'path':'consumer.py'}):
            with self.assertRaises(ValueError):validate(bad,ports['source.read'])
        self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
