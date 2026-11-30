"""Actual partial candidate index and a no-delta message mistaken for missing input."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from lion_studio import problem_agenda as agenda, problem_worker as worker, problem_work_review as review
from lion_studio import problem_generation as gen, problem_kernel as kernel, problem_spans as spans
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest


class ScopedCandidateContextTests(unittest.TestCase):
    def actual(self):
        return json.loads((Path(__file__).parent/'fixtures/problem_scoped_work_i42.json').read_text(encoding='utf-8'))

    def review_case(self):
        x=self.actual();state=deepcopy(x['state']);call=x['work_review_calls'][0]
        bound=call['work_review_binding'];work=next(r for r in state['goal_agenda']['obligations'] if r['id']==bound['work_id'])
        attempt=next(r for r in x['worker_observations'] if r['id']==bound['worker_observation_ref'])
        captured=next(c['worker_binding'] for c in x['worker_calls'] if c['id'] in attempt['ancestry'])
        return x,state,call,work,attempt,captured

    def test_actual_consumer_review_receives_truthful_complete_path_index_and_readonly_api_candidate(self):
        _,state,old,work,attempt,captured=self.review_case();before=deepcopy(state)
        prior=prompt_data(old['prompt'])
        self.assertEqual(prior['candidate_state']['retained_changed_paths'],['consumer.py'])
        self.assertIn('api.py',[r['path'] for r in state['artifacts']['implementation']['value']['changes']])
        self.assertEqual(old['last_observation']['status'],'COMPLETED')
        value=review.packet(state,work,attempt,captured)
        self.assertEqual(set(value['candidate_state']['retained_changed_paths']),{'api.py','consumer.py'})
        self.assertEqual(value['candidate_state']['scoped_changed_paths'],['consumer.py'])
        self.assertEqual([r['path'] for r in value['current_candidate_sources']],['consumer.py'])
        peer=value['related_candidate_sources'][0]
        expected=next(r['content'] for r in state['artifacts']['implementation']['value']['changes'] if r['path']=='api.py')
        self.assertEqual(peer['content'],expected);self.assertEqual(peer['sha256'],sha256(expected.encode()).hexdigest())
        self.assertTrue(peer['read_only']);self.assertTrue(peer['complete'])
        self.assertEqual(work['paths'],['consumer.py']);self.assertEqual(state,before)

    def test_large_peer_stays_openly_indexed_without_truncation_or_false_absence(self):
        _,state,_,work,attempt,captured=self.review_case()
        api=next(r for r in state['artifacts']['implementation']['value']['changes'] if r['path']=='api.py')
        api['content']+='\n# exact related source tail\n'*1000;before=deepcopy(state)
        value=review.packet(state,work,attempt,captured);peer=value['related_candidate_sources'][0]
        self.assertFalse(peer['complete']);self.assertNotIn('content',peer)
        self.assertEqual(peer['characters'],len(api['content']))
        self.assertEqual(peer['sha256'],sha256(api['content'].encode()).hexdigest())
        self.assertEqual(peer['content_read'],'/artifacts/implementation/value/changes/0/content')
        self.assertIn('api.py',value['candidate_state']['retained_changed_paths']);self.assertEqual(state,before)

    def source_case(self):
        import test_problem_loop_r16_9_24 as f
        from lion_studio.problem_solving import ProblemSolving
        x=self.actual();h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        originals={}
        for c in x['worker_calls']:
            for row in c['worker_binding']['files']:
                if row['sha256']==row['original_sha256']:originals.setdefault(row['path'],row['content'])
        self.assertEqual(set(originals),{'api.py','consumer.py'})
        for name,text in originals.items():(h.root/name).write_bytes(text.encode('utf-8'))
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'no-delta-reply','description':x['state']['goal'],
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        agenda.plan(state,{'obligations':[
            {'id':'api','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['api.py'],'description':'Construct requested API behavior'},
            {'id':'consumer','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['consumer.py'],'description':'Construct requested consumer behavior'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'implementation','description':'Observe the complete requested behavior','depends_on':['api','consumer']}]})
        service.tools.run(state,{'capability':'goal.inspect','arguments':{'plan_digest':state['goal_agenda']['plan_digest'],
            'verdict':'ACCEPT','assessment':'Controlled future-plan assessment, not implemented proof'}})
        for name in originals:
            op={'capability':'source.read','arguments':{'path':name,'limit':1000}}
            kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
        # Previously generated real postimages are fixture input. No expected
        # implementation or new live model answer is injected into a trial.
        service.tools.run(state,{'capability':'artifact.propose','arguments':deepcopy(x['state']['artifacts']['implementation'])})
        op={'capability':'source.worker','arguments':{'artifact_id':'implementation','obligation_id':'api',
            'provider':'LOCAL','task':'Complete only the declared API work.','completion':'CONTINUE',
            'sources':[{'path':'api.py','selection':'CURRENT_FILE'}]}}
        op['work_obligation_digest']=digest(state['goal_agenda']['obligations'][0])
        binding=worker.capture(state,op,service.tools.source)
        packet=worker.literal_packet(worker.task_data(state,op,binding),binding['files'])
        return h,service,models,state,op,binding,packet

    def test_owner_no_change_reply_matches_real_consumer_and_retains_cumulative_candidate_without_proof(self):
        h,service,models,state,op,binding,packet=self.source_case();before=deepcopy(state['artifacts'])
        disk={p.name:p.read_bytes() for p in h.root.iterdir() if p.is_file()}
        reply=packet['no_change_reply'];self.assertEqual(reply,{'edits':[],'needs':[]})
        edits,_=spans.resolve_literal(reply,binding['files']);self.assertEqual(edits,{})
        result=worker.accept(state,op,binding,json.dumps(reply),service.tools)
        self.assertEqual(result['status'],'NO_CHANGES_PROPOSED');self.assertEqual(result['needs'],[])
        self.assertEqual(state['artifacts'],before)
        state['calls'].append({'id':'controlled-no-delta','purpose':'SOURCE_WORKER','provider':'LOCAL','worker_binding':binding})
        kernel.observe(state,op,result,observer='deterministic:worker_patch_binding',ancestry=['controlled-no-delta'])
        worker.retain_input_need(state,op,result,'controlled-no-delta')
        self.assertIsNone(worker.input_need(state,'api'));self.assertEqual(review.pending(state)[0]['id'],'api')
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual({p.name:p.read_bytes() for p in h.root.iterdir() if p.is_file()},disk);self.assertEqual(models.calls,[])

    def test_no_delta_text_in_actual_needs_is_not_silently_parsed_or_cleared_by_packet_preparation(self):
        _,service,models,state,op,binding,_=self.source_case()
        actual=self.actual();old=next(c for c in actual['worker_calls']
            if 'NO_DELTA_REQUIRED' in c['last_observation'].get('answer',''))
        reply=json.loads(old['last_observation']['answer'])
        self.assertTrue(reply['needs']);result=worker.accept(state,op,binding,json.dumps(reply),service.tools)
        state['calls'].append({'id':'controlled-opaque-needs','purpose':'SOURCE_WORKER','provider':'LOCAL','worker_binding':binding})
        kernel.observe(state,op,result,observer='deterministic:worker_patch_binding')
        worker.retain_input_need(state,op,result,'controlled-opaque-needs')
        self.assertEqual(worker.input_need(state,'api')['needs'],reply['needs'])
        before=deepcopy(state)
        worker.literal_packet(worker.task_data(state,op,binding),binding['files'])
        self.assertEqual(state,before);self.assertEqual(models.calls,[])

    def test_preparing_broader_review_context_preserves_prior_failed_review_and_reported_needs(self):
        _,state,_,work,attempt,captured=self.review_case();before=deepcopy(state)
        self.assertTrue(state['source_workflow']['input_needs'])
        self.assertTrue(state['source_workflow']['work_assessments'])
        review.packet(state,work,attempt,captured)
        self.assertEqual(state,before)


if __name__=='__main__':unittest.main()
