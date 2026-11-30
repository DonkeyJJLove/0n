"""Construction continuity and exact read pointers; controlled model boundaries."""
from copy import deepcopy
import json
from unittest.mock import patch
import unittest

from lion_studio import problem_agenda as agenda, problem_generation as generation
from lion_studio import problem_context as context, problem_kernel as kernel
from lion_studio import problem_saas_context as saas, problem_construction_context as construction
from lion_studio import problem_cognitive_workspace as workspace
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.problem_solving import model_projection
from lion_studio.store import canonical, digest
import test_provider_cooperation_r79 as cooperation
import test_response_handoff_r100 as response


class ConstructionContextTests(unittest.TestCase):
    def fixture(self, *, kind='source'):
        h=cooperation.CooperationTests('runTest');self.addCleanup(h.doCleanups)
        _,s=h.service()
        state=s.prepare({'id':'construction-context-'+kind,
            'description':'Explain or implement the requested behavior without changing unrelated behavior.',
            'delivery_mode':'SOURCE_CHANGE',
            'coordinator':'SAAS','acceptance_policy':agenda.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordination_policy':generation.POLICY})['run']
        state=s.start({'id':state['id'],'expected_digest':state['digest']})['run']
        text='literal Unicode źródło 🦁\n'+('def owner(value): return value + 1\n'*55)
        state['context']['selected_text']=text
        op={'capability':'context.read','arguments':{'pointer':'/input_context/selected_text','limit':1500}}
        kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')
        reason='Observed owner and current behavior; remaining unknown is the boundary, not the file name. '*6
        state['briefs'].append({'step':state['step'],'value':{'focus':'root','reason':reason,
            'operation':{'capability':'context.read','arguments':op['arguments'],'role':'Inspect boundary'},
            'hypothesis':'An alternative remains to be tested.'}})
        with patch.object(s,'_current'):
            instruction,data,_=s._cognitive_input(state,purpose='REASON',provider='SAAS',
                instruction='Choose next action',data=model_projection(state),representation_level=13)
        return s,state,instruction,data,text,reason

    def test_previous_conclusion_and_literal_source_survive_common_projection(self):
        _,state,_,data,text,reason=self.fixture();old=deepcopy(data);before=deepcopy(state)
        shown=workspace.prioritize_delivery(state,data,'REASON')
        self.assertEqual(shown['latest_tool_result']['result']['value'],text[:1500])
        self.assertEqual(shown['prior_model_inference']['shown'],{'reason':reason})
        self.assertIn('INFER_REASSESS',shown['prior_model_inference']['delivery'])
        self.assertEqual(shown['goal'],state['goal']);self.assertEqual(data,old);self.assertEqual(state,before)

    def test_pointer_lowering_is_exact_and_cannot_retarget_source_or_prose(self):
        _,state,task,data,_,_=self.fixture()
        prompt,_=cognitive_prompt(task,data,mission_id=state['program']['mission_id'],call_id='test-read',
            provider='SAAS',operator_goal=state['goal'])
        call={'prompt':prompt,'operation_reference_binding':construction.binding(state)}
        decision={'focus':'root','reason':'@delivery is literal prose.',
            'operation':{'capability':'context.read','arguments':{'pointer':'@delivery/value','limit':80},'role':'Read'}}
        lowered,receipt=generation.lower_references(state,call,decision)
        self.assertEqual(lowered['operation']['arguments']['pointer'],call['operation_reference_binding']['refs']['@delivery']+'/value')
        self.assertEqual(lowered['reason'],decision['reason']);self.assertEqual(receipt['authority_effect'],'NONE')
        wrong=deepcopy(decision);wrong['operation']={'capability':'source.read','arguments':{'path':'@delivery','limit':80},'role':'Read'}
        self.assertEqual(generation.lower_references(state,call,wrong)[0],wrong)

    def test_foreign_and_changed_bindings_fail_before_operation_reservation(self):
        for mutation in ('problem','source','criteria','delivery','digest'):
            _,state,task,data,_,_=self.fixture(kind=mutation)
            prompt,_=cognitive_prompt(task,data,mission_id=state['program']['mission_id'],call_id='test-read',provider='SAAS',operator_goal=state['goal'])
            call={'prompt':prompt,'operation_reference_binding':construction.binding(state)}
            if mutation=='problem':state['id']+='foreign'
            elif mutation=='source':state['source_pins']['foreign.py']='f'*64
            elif mutation=='criteria':state['criteria'].append({'label':'another predicate'})
            elif mutation=='delivery':state['observations'][-1]['result']['value']='changed'
            else:call['operation_reference_binding']['delivery_digest']='f'*64
            with self.assertRaises(ValueError):generation.lower_references(state,call,{
                'focus':'root','reason':'Read','operation':{'capability':'context.read','arguments':{'pointer':'@delivery'},'role':'Read'}})

    def test_unknown_pointer_is_rejected_without_substring_replacement(self):
        _,state,task,data,_,_=self.fixture()
        prompt,_=cognitive_prompt(task,data,mission_id=state['program']['mission_id'],call_id='test-read',provider='SAAS',operator_goal=state['goal'])
        call={'prompt':prompt,'operation_reference_binding':construction.binding(state)}
        with self.assertRaises(ValueError):generation.lower_references(state,call,{
            'focus':'root','reason':'Read','operation':{'capability':'context.read','arguments':{'pointer':'@other'},'role':'Read'}})

    def test_bounded_window_keeps_immutable_cursor_and_previous_conclusion(self):
        _,state,_,data,text,reason=self.fixture();original=deepcopy(state)
        def measure(packet):
            size=len(canonical(packet))
            return '',{}, {'characters':size,'limit':len(canonical(data))-300,'input_characters':size}
        fitted=saas.fit_tool_window(state,data,measure)
        self.assertIsNotNone(fitted)
        projected,_,receipt=fitted;shown=projected['latest_tool_result']['result']['value']
        self.assertEqual(shown['text'],text[:shown['next_offset']])
        self.assertTrue(shown['next_read']['pointer'].startswith('@read_root'))
        self.assertTrue(receipt['next_read']['pointer'].startswith('/input_context/selected_text'))
        self.assertEqual(projected['prior_model_inference']['shown']['reason'],reason)
        self.assertEqual(state,original)

    def test_new_calls_retain_goal_criteria_and_worker_contract(self):
        s,state,_,_,_,_=self.fixture();before=deepcopy(state)
        with patch.object(s,'_current'):
            call=s._new_call(state,purpose='REASON',provider='SAAS',role='Coordinator',
                instruction='Choose next bounded action',data=model_projection(state),representation_level=13)
        self.assertNotIn('admission_failure',call)
        packet=prompt_data(call['prompt'])
        self.assertEqual(packet['goal'],before['goal'])
        self.assertEqual(packet['reference_frame']['criteria'],before['criteria'])
        self.assertEqual(state['context'],before['context']);self.assertEqual(state['artifacts'],before['artifacts'])
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(call['provider'],'SAAS')
        self.assertLessEqual(call['transport_preflight']['characters'],7000)

    def test_rejected_reason_is_never_carried_as_the_working_conclusion(self):
        _,state,_,data,_,reason=self.fixture()
        state['briefs'].append({'rejected':'invalid','value':{'reason':'Do not trust this proposal.'}})
        shown=construction.packet(state,{**data,'latest_tool_result':
            {**data['latest_tool_result'],'read':construction.binding(state)['refs']['@delivery']}})
        self.assertEqual(shown['prior_model_inference']['shown']['reason'],reason)

    def test_legacy_and_nonconstruction_inputs_are_unchanged(self):
        _,state,_,data,_,_=self.fixture();state.pop('coordination_policy')
        self.assertIsNone(construction.binding(state));self.assertEqual(construction.packet(state,data),data)
        state['coordination_policy']=generation.POLICY
        state['context'].pop('construction_context_policy')
        self.assertIsNone(construction.binding(state));self.assertEqual(construction.packet(state,data),data)
        state['context']['construction_context_policy']=construction.POLICY;state['observations']=[]
        self.assertIsNone(construction.binding(state));self.assertEqual(construction.packet(state,data),data)

    def test_display_allows_bound_completion_but_no_source_action_authority(self):
        s,state,_,_,_,_=self.fixture()
        from lion_studio.problem_solving import saas_request
        from lion_studio.canonical_saas import CanonicalSaaSBroker
        from lion_studio.communication_hub import compile_cognitive_message
        from lion_studio.cognitive_prompt import PROPOSAL_LAYOUT
        with patch.object(s,'_current'):
            call=s._new_call(state,purpose='REASON',provider='SAAS',role='Coordinator',instruction='Next',
                data=model_projection(state),representation_level=13)
        call['cognitive_wire_layout']=PROPOSAL_LAYOUT
        request=saas_request(state,call);identity={**request,'binding_epoch':state['conversation']['binding_epoch']}
        broker=CanonicalSaaSBroker.__new__(CanonicalSaaSBroker)
        body=broker._canonical_body(call['id'],identity,{},state['conversation'])
        message=compile_cognitive_message(body['source'],body['context'],body['message'])
        self.assertIn('bound request/read/completion transport',message)
        self.assertIn('No source/runtime action tools',message)
        self.assertNotIn('No tools, activation',message)


class ReadbackDiagnosticTests(unittest.TestCase):
    def test_busy_owner_code_survives_timeout_without_retry_or_answer_claim(self):
        h=response.ExactReadbackTests('runTest');self.addCleanup(h.doCleanups);f=h.fixture()
        def busy(*args):raise ValueError('EXACT_READ_REQUIRES_PAUSED_IDLE_CONSUMER')
        f.f.owner.devices.broker.read_waiting=busy
        state=f.advance();read=state['calls'][-1]['last_observation']['response_wait']['owner_readback']
        self.assertEqual(read['error_code'],'EXACT_READ_REQUIRES_PAUSED_IDLE_CONSUMER')
        self.assertIn('ANSWER_UNCONFIRMED',read['owner_state'])
        self.assertEqual(state['state'],'OUTCOME_UNKNOWN');self.assertFalse(state['goal_verified'])
        for _ in range(3):f.advance()
        self.assertEqual(len(f.submits),1);self.assertEqual(state['source_effect'],'NONE')

    def test_arbitrary_exception_text_is_not_exposed_as_diagnostic_code(self):
        h=response.ExactReadbackTests('runTest');self.addCleanup(h.doCleanups);f=h.fixture()
        def outage(*args):raise ValueError('credential=private-input')
        f.f.owner.devices.broker.read_waiting=outage
        state=f.advance();read=state['calls'][-1]['last_observation']['response_wait']['owner_readback']
        self.assertEqual(read['error_type'],'ValueError');self.assertNotIn('error_code',read)
        self.assertNotIn('private-input',canonical(read));self.assertEqual(len(f.submits),1)


if __name__=='__main__':unittest.main()
