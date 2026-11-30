"""Missing recipient input returns to coordination, never fabricated progress."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from lion_studio import problem_agenda as agenda, problem_generation as generation
from lion_studio import problem_kernel as kernel, problem_plan_review as review
from lion_studio import problem_worker as worker, problem_work_review as work_review
from lion_studio.problem_solving import model_plan_review_required
from lion_studio.store import digest
import test_worker_inputs_r71 as fixtures


class WorkerRecoveryTests(unittest.TestCase):
    def missing(self, *, coordinator_assigned=True, needs=('compass panel CSS',)):
        helper=fixtures.WorkerInputReassessmentTests('runTest')
        self.addCleanup(helper.doCleanups)
        host,service,models,state,observation=helper.fixture(needs)
        state['work_dispatch_policy']=('COORDINATOR_WORK_V1' if coordinator_assigned
            else 'DECLARED_SOURCE_WORK_V1')
        work=state['goal_agenda']['obligations'][0]
        # The source fixture records the real private-owner no-change result;
        # this test changes only the dispatch policy under examination.
        return host,service,models,state,work,observation

    def test_opaque_reference_need_returns_exact_work_to_coordinator(self):
        host,_,models,state,work,_=self.missing()
        before=deepcopy(state);evidence=kernel.evidence_digest(state)
        self.assertEqual(review.execution_obstacles(state),[])
        self.assertFalse(model_plan_review_required(state))
        focused=generation.focus(state)
        self.assertEqual(focused['status'],'NEEDS_INPUT')
        self.assertEqual(focused['work']['id'],work['id'])
        self.assertEqual(focused['last_attempt']['needs'],['compass panel CSS'])
        self.assertIsNone(worker.recipient_input_need(state,work['id'])['requested_paths'])
        self.assertIsNone(work_review.pending(state))
        self.assertEqual(state,before);self.assertEqual(kernel.evidence_digest(state),evidence)
        self.assertEqual(state['artifacts'],{});self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual((host.root/'widgets.css').read_text(encoding='utf-8'),'.widget { color: cyan; }\n')

    def test_legacy_declared_work_still_reopens_structural_plan_assessment(self):
        _,_,_,state,work,_=self.missing(coordinator_assigned=False)
        obstacles=review.execution_obstacles(state)
        self.assertEqual(len(obstacles),1);self.assertEqual(obstacles[0]['work_id'],work['id'])
        self.assertTrue(model_plan_review_required(state))
        self.assertEqual(obstacles[0]['worker_attempt']['needs'],['compass panel CSS'])

    def test_reworded_tactic_or_unrelated_read_does_not_retry_unchanged_input(self):
        host,service,models,state,work,observation=self.missing()
        (host.root/'unrelated.css').write_bytes(b'.elsewhere { margin: 3px; }\n')
        op={'capability':'source.read','arguments':{'path':'unrelated.css','limit':1000}}
        kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
        retry=deepcopy(observation['operation']);retry['arguments']['task']='Try matching the reference again.'
        before=deepcopy(state)
        with patch.object(service.tools.source,'read',wraps=service.tools.source.read) as read:
            with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
                worker.capture(state,retry,service.tools.source)
            read.assert_not_called()
        self.assertEqual(generation.focus(state)['status'],'NEEDS_INPUT')
        self.assertEqual(state,before);self.assertEqual(models.calls,[])
        self.assertEqual(state['artifacts'],{});self.assertFalse(state['goal_verified'])

    def test_explicit_current_reference_can_be_delivered_without_expanding_edit_scope(self):
        host,service,models,state,work,observation=self.missing()
        text='.reference { color: blue; }\n'
        (host.root/'reference.css').write_bytes(text.encode())
        read={'capability':'source.read','arguments':{'path':'reference.css','limit':1000}}
        acquired=kernel.observe(state,read,service.tools.run(state,read),observer='deterministic:source.read')
        reference='/observations/'+acquired['id']+'/result/content'
        retry=deepcopy(observation['operation'])
        retry['arguments'].update(task='Match only widgets color to this explicit literal reference.',
            context_refs=[reference])
        from lion_studio.problem_solving import model_projection
        selected=worker.delivery_context_options(state,work['id'])
        self.assertEqual([row['path'] for row in selected],['reference.css'])
        focused=generation.focus(state)
        packet=generation.packet(state,model_projection(state),'SAAS',focused,10)
        self.assertIn('source.worker',packet['allowed_action_ids'])
        self.assertEqual(packet['input_delivery']['read_only_contexts'][0]['context_ref'],reference)
        untouched,receipt=worker.bind_requested_input(state,observation['operation'])
        self.assertIsNone(receipt,'Opaque needs never cause automatic source resolution')
        before=deepcopy(state)
        captured=worker.capture(state,retry,service.tools.source)
        self.assertEqual([row['path'] for row in captured['files']],['widgets.css'])
        self.assertEqual([row['path'] for row in captured['context_input_windows']],['reference.css'])
        self.assertTrue(captured['context_input_windows'][0]['read_only'])
        self.assertEqual(worker.task_data(state,retry,captured)['refs'][reference],text)
        self.assertEqual(state,before);self.assertEqual(models.calls,[])
        self.assertEqual(state['artifacts'],{});self.assertFalse(agenda.closure(state)['ready'])
        invalid=deepcopy(retry)
        invalid['arguments']['sources'].append({'path':'reference.css','selection':'CURRENT_FILE'})
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_WORK_SCOPE'):
            worker.capture(state,invalid,service.tools.source)
        self.assertEqual((host.root/'reference.css').read_bytes(),text.encode())

    def test_repeated_reference_bytes_do_not_buy_another_worker_call(self):
        host,service,models,state,work,observation=self.missing()
        (host.root/'reference.css').write_bytes(b'.reference { color: blue; }\n')
        read={'capability':'source.read','arguments':{'path':'reference.css','limit':1000}}
        acquired=kernel.observe(state,read,service.tools.run(state,read),observer='deterministic:source.read')
        retry=deepcopy(observation['operation'])
        retry['arguments']['context_refs']=['/observations/'+acquired['id']+'/result/content']
        captured=worker.capture(state,retry,service.tools.source)
        result=worker.accept(state,retry,captured,json.dumps({'edits':[],
            'needs':['compass panel CSS']}),service.tools)
        state['calls'].append({'id':'second-worker','purpose':'SOURCE_WORKER','provider':'LOCAL',
            'worker_binding':captured})
        kernel.observe(state,retry,result,observer='deterministic:worker_patch_binding',
            epistemic_class='INFER',ancestry=['second-worker'])
        worker.retain_input_need(state,retry,result,'second-worker')
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
            worker.capture(state,retry,service.tools.source)
        self.assertEqual(state['artifacts'],{});self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_empty_delivery_without_candidate_has_no_impossible_critic_phase(self):
        _,_,_,state,work,_=self.missing(needs=())
        focused=generation.focus(state)
        self.assertEqual(focused['status'],'NEEDS_REPAIR')
        self.assertEqual(focused['work']['id'],work['id'])
        self.assertIsNone(work_review.pending(state))
        self.assertEqual(state['artifacts'],{});self.assertFalse(agenda.closure(state)['ready'])

    def test_missing_input_transport_factors_metadata_without_clipping_operator_or_need(self):
        from lion_studio.problem_source_navigation import transport_packet
        element={'label':'Łódź 🌌','locator':'#selected','mount_id':'literal-selected-instance'}
        value={'goal':'Use the reference and preserve behavior',
            'input_context':{'operator_context':{'ui_element':deepcopy(element)}},
            'worker_input_need':{'needs':['compass panel CSS']},
            'perceptual_context':{'read':'/input_context/bound_subject','ui_element':deepcopy(element),
                'ui_locators':{'selectors':['#selected'],'definition_digest':'a'*64},
                'relations':{'read':'/input_context/bound_subject/relations','count':31},
                'relations_read':'/input_context/bound_subject/relations',
                'source_pins':{'read':'/input_context/bound_subject/source_pins'}},
            'latest_tool_result':{'result':{'value':'The selected literal page stays complete. Łódź'}}}
        policy={'coordinator':'SAAS','work_dispatch_policy':'COORDINATOR_WORK_V1'}
        before=deepcopy(value);result=transport_packet(policy,value)
        self.assertEqual(value,before)
        self.assertEqual(result['input_context'],value['input_context'])
        self.assertEqual(result['worker_input_need'],value['worker_input_need'])
        self.assertEqual(result['latest_tool_result'],value['latest_tool_result'])
        self.assertEqual(result['perceptual_context']['ui_locators']['selectors'],value['perceptual_context']['ui_locators']['selectors'])
        self.assertEqual(result['perceptual_context']['ui_locators']['binding'],'subject_binding.ref;SOURCE_DECLARED')
        self.assertEqual(result['perceptual_context']['read'],'/input_context/bound_subject')
        self.assertNotIn('relations',result['perceptual_context'])
        observed=deepcopy(value);observed['perceptual_context']['status']='OBSERVED'
        self.assertIn('relations',transport_packet(policy,observed)['perceptual_context'])
        distinct=deepcopy(value);distinct['worker_input_need']={};distinct['perceptual_context']['ui_element']['locator']='#different'
        self.assertEqual(transport_packet(policy,distinct)['perceptual_context']['ui_element']['locator'],'#different')


if __name__=='__main__':unittest.main()
