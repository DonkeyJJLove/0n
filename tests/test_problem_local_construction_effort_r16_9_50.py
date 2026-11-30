"""More LOCAL construction thought within the existing finite resource gates."""
from copy import deepcopy
import unittest
from unittest.mock import Mock,patch

from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving
import test_problem_worker_context_scope_r16_9_50 as fixtures


class LocalConstructionEffortTests(unittest.TestCase):
    def prepared(self):
        h=fixtures.WorkerContextScopeTests('runTest');self.addCleanup(h.doCleanups)
        return h.service()

    def test_generation_local_worker_has_medium_thought_and_unchanged_literal_and_limits(self):
        _,service,models,state=self.prepared();before=deepcopy(state)
        data={'goal':state['goal'],'task':'One bounded change.',
            'files':[{'source_index':0,'path':'current.js','content':'const value=1;\n'}]}
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='LOCAL',role='Worker kodu',
            instruction='Return the bound source-worker JSON.',data=data,max_tokens=4096)
        self.assertEqual(call['reasoning_effort'],'medium')
        self.assertEqual(call['max_tokens'],4096)
        self.assertEqual(prompt_data(call['prompt']),data)
        for key in ('budget','deadline_unix','step','artifacts','source_effect','program'):
            self.assertEqual(state[key],before[key],key)
        self.assertEqual(state['model_calls'],before['model_calls']+1)
        self.assertEqual(models.calls,[])

    def test_legacy_worker_and_other_roles_keep_their_existing_effort(self):
        import test_problem_loop_r16_9_24 as legacy
        h=legacy.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.service([])
        state=service.prepare({'id':'legacy-construction-effort','description':'One bounded legacy result.'})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='LOCAL',role='Legacy worker',
            instruction='Return a bounded proposal.',data={'goal':state['goal']})
        self.assertEqual(call['reasoning_effort'],'low')

    def test_saas_worker_is_not_given_an_unrequested_local_setting(self):
        _,service,models,state=self.prepared()
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Worker kodu',
            instruction='Return a bounded proposal.',data={'goal':state['goal'],'files':[]})
        self.assertNotIn('admission_failure',call)
        self.assertEqual(call['reasoning_effort'],'low');self.assertEqual(models.calls,[])

    def test_local_work_review_can_use_existing_adaptive_medium_capacity_floor(self):
        import test_problem_work_review_r16_9_50 as reviews
        h=reviews.WorkReviewTests('runTest');self.addCleanup(h.doCleanups)
        state,work,attempt,_=h.fixture();state['coordinator']='LOCAL'
        attempt['ancestry']=['owned-worker-call']
        state['calls']=[{'id':'owned-worker-call','purpose':'SOURCE_WORKER','provider':'LOCAL',
            'status':'COMPLETED','worker_binding':{'files':[]}}]
        service=object.__new__(ProblemSolving)
        service._new_call=Mock(return_value={'id':'new-review'})
        before=deepcopy(state);service._work_review_call(state)
        self.assertEqual(service._new_call.call_args.kwargs['max_tokens'],3072)
        self.assertEqual(service._new_call.call_args.kwargs['provider'],'LOCAL')
        self.assertEqual(state,before)

    def test_existing_bridge_sends_medium_once_after_real_capacity_measurement(self):
        import test_local_model_invocations_r16_9_2 as provider
        h=provider.LocalModelInvocationTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        h.context_tokens=32768;h.input_tokens=12000
        h.response={'id':'controlled-medium-response','model':'fixture-model',
            'choices':[{'message':{'content':'{"observed":"controlled"}'},'finish_reason':'stop'}],
            'usage':{'prompt_tokens':12000,'completion_tokens':12,'total_tokens':12012}}
        result=h.bridge.invoke_model({**h.arguments('construction-medium'),
            'reasoning_effort':'medium','max_tokens':4096})
        requests=h.generations();self.assertEqual(len(requests),1)
        self.assertEqual(requests[0][2]['reasoning_effort'],'medium')
        self.assertEqual(result['status'],'COMPLETED')


if __name__=='__main__':unittest.main()
