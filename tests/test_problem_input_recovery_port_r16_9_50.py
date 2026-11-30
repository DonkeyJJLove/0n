"""Wrong worker input reports retain the normal, reviewed plan correction port."""
from copy import deepcopy
import unittest

from lion_studio import problem_generation as gen,problem_worker as worker
from lion_studio import problem_kernel as kernel
from lion_studio.problem_solving import model_projection
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build
import test_problem_worker_context_scope_r16_9_50 as fixtures


class InputRecoveryPortTests(unittest.TestCase):
    def fixture(self):
        h=fixtures.WorkerContextScopeTests('runTest');self.addCleanup(h.doCleanups)
        owner,service,models,state,_=h.source_case()
        work=state['goal_agenda']['obligations'][0]
        op={'capability':'source.worker','arguments':{'artifact_id':work['artifact_id'],
            'obligation_id':work['id'],'sources':[{'path':'a.js','selection':'CURRENT_FILE'}],
            'provider':'LOCAL','task':work['description'],'completion':'CONTINUE'}}
        binding=worker.capture(state,op,service.tools.source)
        call_id='controlled-missing-input-worker'
        state['calls'].append({'id':call_id,'purpose':'SOURCE_WORKER','provider':'LOCAL',
            'status':'COMPLETED','worker_binding':binding})
        result={'status':'NO_CHANGES_PROPOSED','needs':['b.css – full source of a misplaced function']}
        kernel.observe(state,op,result,observer='deterministic:worker_patch_binding',ancestry=[call_id])
        worker.retain_input_need(state,op,result,call_id)
        state['semantic_cloud']=build(state)
        return owner,service,models,state,op

    def test_all_saas_views_deliver_correction_contract_and_preserve_report_and_literal_goal(self):
        for level in (0,8,9,10):
            with self.subTest(level=level):
                _,service,models,state,op=self.fixture();before=deepcopy(state)
                call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
                    instruction='',data=model_projection(state),representation_level=level)
                packet=prompt_data(call['prompt'])
                self.assertIn('goal.revise',packet['allowed_action_ids'])
                port=packet['interfaces']['goal.revise']
                self.assertIn('reason*',port);self.assertIn('obligations*',port)
                self.assertIn('fresh plan review',port['obligations*'])
                self.assertEqual(packet['goal'],before['goal'])
                self.assertEqual(packet['worker_input_need']['needs'],
                    before['source_workflow']['input_needs'][op['arguments']['obligation_id']]['needs'])
                self.assertEqual(state['goal_agenda'],before['goal_agenda'])
                self.assertEqual(state['source_workflow'],before['source_workflow'])
                self.assertEqual(state['source_effect'],'NONE');self.assertEqual(models.calls,[])

    def test_correction_port_does_not_admit_a_repeated_worker_or_write(self):
        _,service,models,state,op=self.fixture();before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
            worker.capture(state,op,service.tools.source)
        self.assertEqual(state,before);self.assertEqual(models.calls,[])

    def test_local_view_exposes_the_actual_existing_source_page_ceiling(self):
        from lion_studio.problem_input_limits import LOCAL_SOURCE_PAGE_CHARACTERS
        _,service,models,state,_=self.fixture()
        value=gen.packet(state,model_projection(state),'LOCAL',gen.focus(state))
        self.assertEqual(value['interfaces']['source.read']['limit*'],
            'integer 1..'+str(LOCAL_SOURCE_PAGE_CHARACTERS))
        self.assertEqual(LOCAL_SOURCE_PAGE_CHARACTERS,8000)
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(models.calls,[])


if __name__=='__main__':unittest.main()
