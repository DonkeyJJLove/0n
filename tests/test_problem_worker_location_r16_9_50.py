"""I54 spent four SaaS operations locating a provider absent from its packet."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from lion_studio import problem_agenda as agenda, problem_generation as gen
from lion_studio import problem_semantics, problem_spans as spans, problem_worker as worker
from lion_studio import problem_workspace as workspace
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving, model_projection, saas_preflight
from lion_studio.store import canonical


class WorkerLocationTests(unittest.TestCase):
    def fixture(self):
        import test_problem_loop_r16_9_24 as f
        raw=(Path(__file__).parent/'fixtures/problem_worker_location_i54.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'4e33370b58b84c52ae71fc16bf1bc3cbe445c44d5f81e375c53179f216fab00a')
        witness=json.loads(raw);old=witness['state'];calls=witness['attempts']
        review=next(call for call in calls if call['purpose']=='REVIEW')
        reviewed=prompt_data(review['prompt'])
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        for row in reviewed['selected_source']:(h.root/row['path']).write_bytes(row['content'].encode())
        originals=json.loads(witness['qualification_summary_raw'])['independent_oracle']['postimages']
        # The oracle's terminal postimages are the unchanged original disk:
        # this timed-out request never published its retained candidate.
        for name,text in originals.items():
            if not (h.root/name).exists():(h.root/name).write_bytes(text.encode())
        subject=deepcopy(old['context']['subject']);subject['sources']=deepcopy(old['context']['source_index'])
        h.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:deepcopy(subject))
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'worker-location-i54-private','description':old['goal'],
            'ref':old['context']['selection'],'context':old['context']['operator_context'],
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        for key in ('goal_agenda','model_plan_reviews','knowledge_ledger','source_workflow'):
            state[key]=deepcopy(old[key])
        stop=next(i for i,row in enumerate(old['observations']) if row['operation']['capability']=='source.work_assessment')
        state['observations']=deepcopy(old['observations'][:stop+1])
        state['calls']=[{key:deepcopy(call[key]) for key in ('id','purpose','provider','status','dispatch_started') if key in call}
            for call in calls[:calls.index(review)+1]]
        state['source_pins']={row['path']:sha256(row['content'].encode()).hexdigest() for row in reviewed['selected_source']}
        state['artifacts']={'implementation':{'id':'implementation','kind':'SOURCE_CHANGES','value':{'changes':[
            {'path':row['path'],'content':row['content']} for row in reviewed['current_candidate_sources']]}}}
        state['candidate_source_bases']={'implementation':deepcopy(state['source_pins'])}
        first=state['observations'][-2]
        state['source_workflow']['work_assessments']={first['id']:deepcopy(old['source_workflow']['work_assessments'][first['id']])}
        state['source_workflow']['last_delivery']=deepcopy(first['result'])
        workspace.record_original_delta(state,service.tools.source)
        state['semantic_cloud']=problem_semantics.build(state)
        self.assertEqual(gen.focus(state)['status'],'NEEDS_REPAIR')
        return h,service,models,state,witness,first

    def test_actual_provider_is_literal_without_reading_worker_receipt_bindings(self):
        _,_,models,state,witness,first=self.fixture();before=deepcopy(state)
        old=next(call for call in witness['attempts'] if call['id']=='tiger-2252580288bab94653df01b0e01820d0d6e9992b')
        prior=prompt_data(old['prompt']);self.assertNotIn('provider',prior['work_attempt'])
        self.assertIn('providera',json.loads(old['answer'])['reason'])
        value=gen.packet(state,model_projection(state),'SAAS',gen.focus(state),8)
        seen=value['work_attempt'];self.assertEqual(seen['requested_provider'],'LOCAL')
        self.assertEqual(seen['provider'],'LOCAL');self.assertTrue(seen['provider_observed'])
        self.assertIn(seen['model_call_id'],first['ancestry']);self.assertEqual(seen['model_call_status'],'COMPLETED')
        self.assertEqual(value['goal'],before['goal']);self.assertEqual(value['input_context']['operator_context'],before['context']['operator_context'])
        self.assertEqual(state,before);self.assertEqual(models.calls,[]);self.assertFalse(agenda.closure(state)['ready'])

    def test_linked_actual_location_wins_over_requested_and_unrelated_recent_location(self):
        _,_,_,state,_,first=self.fixture()
        call=next(c for c in state['calls'] if c['id'] in first['ancestry'] and c['purpose']=='SOURCE_WORKER')
        call['provider']='SAAS'
        state['calls'].append({'id':'unrelated','purpose':'SOURCE_WORKER','provider':'LOCAL','dispatch_started':True,'status':'COMPLETED'})
        value=gen.packet(state,{},'LOCAL',gen.focus(state))['work_attempt']
        self.assertEqual(value['requested_provider'],'LOCAL');self.assertEqual(value['provider'],'SAAS')
        self.assertEqual(value['model_call_id'],call['id'])

    def test_unobserved_or_unlinked_call_never_becomes_an_actual_provider_fact(self):
        _,_,_,state,_,first=self.fixture()
        for mode in ('zero_send','unlinked'):
            changed=deepcopy(state)
            if mode=='zero_send':
                next(c for c in changed['calls'] if c['id'] in first['ancestry'] and c['purpose']=='SOURCE_WORKER')['dispatch_started']=False
            else:changed['calls']=[]
            value=gen.packet(changed,{},'LOCAL',gen.focus(changed))['work_attempt']
            self.assertEqual(value['requested_provider'],'LOCAL');self.assertFalse(value['provider_observed'])
            self.assertNotIn('provider',value)

    def test_duplicate_opinion_has_one_exact_literal_copy_and_complete_source(self):
        _,service,models,state,witness,_=self.fixture()
        operation=deepcopy(next(row['operation'] for row in witness['state']['observations']
            if row['operation']['capability']=='source.worker' and row['result']['status']=='INPUT_BUDGET'))
        binding=worker.capture(state,operation,service.tools.source)
        data=worker.task_data(state,operation,binding);before=deepcopy(data)
        opinion=data['work_feedback']['value'];ref=operation['arguments']['context_refs'][0]
        self.assertEqual(data['refs'][ref],opinion)
        value=worker.literal_packet(data,binding['files'])
        self.assertEqual(value['refs'],before['refs']);self.assertEqual(value['files'],binding['files'])
        self.assertEqual(value['files'][0]['content'],state['artifacts']['implementation']['value']['changes'][0]['content'])
        self.assertEqual(value['work_feedback']['opinion_literal_in_refs'],ref);self.assertNotIn('value',value['work_feedback'])
        self.assertEqual(value['goal'],data['goal']);self.assertEqual(value['task'],data['task']);self.assertEqual(value['criteria'],data['criteria'])
        self.assertEqual(data,before);self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_real_full_source_and_explicit_opinion_fit_existing_saas_wire_after_lossless_factoring(self):
        _,service,models,state,witness,_=self.fixture()
        operation=deepcopy(next(row['operation'] for row in witness['state']['observations']
            if row['operation']['capability']=='source.worker' and row['result']['status']=='INPUT_BUDGET'))
        binding=worker.capture(state,operation,service.tools.source)
        data=worker.literal_packet(worker.task_data(state,operation,binding),binding['files'])
        self.assertEqual(len(data['files'][0]['content']),104)
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Wykonawca pracy',
            instruction=spans.LITERAL_SAAS_INSTRUCTION,data=data,max_tokens=4096,allow_input_handoff=False)
        self.assertNotIn('admission_failure',call)
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        actual=prompt_data(call['prompt']);self.assertEqual(actual['files'],data['files']);self.assertEqual(actual['refs'],data['refs'])
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_actual_oversized_need_stays_refused_and_existing_limits_are_visible_without_source_trimming(self):
        _,service,_,state,witness,_=self.fixture()
        attempt=next(a for a in witness['attempts'] if a['purpose']=='SOURCE_WORKER' and a['provider']=='SAAS')
        old=prompt_data(attempt['prompt']);reply=json.loads(attempt['answer'])
        self.assertGreater(len(reply['needs'][0]),400);self.assertNotIn('reply_limits',old)
        with self.assertRaises(ValueError):spans.resolve_literal(reply,old['files'])
        operation=deepcopy(next(row['operation'] for row in witness['state']['observations']
            if row['operation']['capability']=='source.worker' and row['result'].get('reason')=='PROBLEM_SPAN_OUTPUT_FIELDS'))
        binding=worker.capture(state,operation,service.tools.source)
        value=worker.literal_packet(worker.task_data(state,operation,binding),binding['files'])
        self.assertEqual(value['files'],old['files']);self.assertEqual(value['files'][0]['content'],'P')
        self.assertEqual(value['reply_limits']['need_chars'],[1,400])
        replacements,_=spans.resolve_literal({'edits':[],'needs':['api.py: complete current function beyond the supplied first character']},old['files'])
        self.assertEqual(replacements,{})


if __name__=='__main__':unittest.main()
