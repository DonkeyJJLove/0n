"""Owner-bound generation pages survive alias factoring and exact SaaS sizing.

These use real private source owners and the production LPCL/Hub renderer;
no model, external send, Main write or mission completion is exercised.
"""
from copy import deepcopy
import unittest

import test_worker_inputs_r71 as fixtures
from lion_studio import problem_context as context, problem_generation as generation
from lion_studio import problem_kernel as kernel, problem_saas_context as windows
from lion_studio import problem_source_navigation as navigation
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.problem_solving import saas_preflight
from lion_studio.store import digest


class BoundTransportTests(unittest.TestCase):
    def fixture(self, *, text=None, offset=0):
        helper=fixtures.WorkerInputReassessmentTests('runTest')
        self.addCleanup(helper.doCleanups)
        h,service,models,state,_=helper.fixture(['reference style CSS'])
        state.update(coordinator='SAAS',reasoning_provider='SAAS',work_dispatch_policy='COORDINATOR_WORK_V1')
        state['context']['operator_context']={'literal':'Exact operator note\nEND\nsource_navigation=not metadata'}
        if text is None:text='/* reference Łódź */\n'+'.ref{color:cyan;border-radius:8px}\n'*230
        content='prefix that is outside the acquired window\n'+text
        (h.root/'reference.css').write_bytes(content.encode('utf-8'))
        operation={'capability':'source.read','arguments':{'path':'reference.css','offset':offset,'limit':min(9000,len(content)-offset)}}
        row=kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
        selected=generation.focus(state)
        packet=generation.packet(state,{},'SAAS',selected)
        return h,service,models,state,row,packet

    def measure(self,state,value):
        prompt,contract=cognitive_prompt('Select the next bounded operation',value,
            mission_id=state['program']['mission_id'],call_id='r80-bound-window',provider='SAAS',
            operator_goal=state['goal'])
        preview=saas_preflight(state,{'id':'r80-bound-window','purpose':'REASON',
            'role':'Koordynator problemu','prompt':prompt,
            'context_digest':digest({'data':value,'contract':contract})})
        return prompt,contract,preview

    def test_source_packet_and_evidence_packet_preserve_exact_owner_result_digest(self):
        _,_,models,state,row,packet=self.fixture(text='.ref{color:cyan}\n'*80)
        original=deepcopy(state)
        self.assertEqual(packet['latest_tool_result']['result_digest'],digest(row['result']))
        self.assertEqual(packet['latest_tool_result']['result']['content'],row['result']['content'])
        work,evidence=deepcopy(state['goal_agenda']['obligations'])
        selected={'mode':'EVIDENCE_REPAIR','status':'UNKNOWN','artifact_id':'implementation',
                  'works':[work],'evidence':evidence}
        projected=generation.packet(state,{},'SAAS',selected)
        self.assertEqual(projected['latest_tool_result']['result_digest'],digest(row['result']))
        self.assertEqual(projected['latest_tool_result']['result']['content'],row['result']['content'])
        self.assertEqual(projected['latest_tool_result']['read'],context.child('/observations',row['id'])+'/result')
        self.assertEqual(state,original);self.assertEqual(models.calls,[])

    def test_compact_execution_keeps_nonzero_source_window_coordinates(self):
        _,_,models,state,row,packet=self.fixture(text='.ref{color:cyan}\n'*180,offset=17)
        aliased=generation.reference_packet(state,packet)
        compact=navigation.compact_packet(state,aliased)
        result=navigation.transport_packet(state,compact)
        page=result['latest_tool_result']['result']
        self.assertEqual(page['selection'],row['result']['selection'])
        self.assertEqual(page['selection']['offset'],17)
        self.assertEqual(page['selection']['length'],len(row['result']['content']))
        self.assertEqual(page['start_line'],row['result']['start_line'])
        self.assertEqual(page['end_line'],row['result']['end_line'])
        self.assertEqual(page['content'],row['result']['content'])
        self.assertEqual(result['latest_tool_result']['result_digest'],digest(row['result']))
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_typed_delivery_alias_fits_actual_envelope_and_has_canonical_continuation(self):
        _,_,models,state,row,packet=self.fixture(offset=17)
        aliased=generation.reference_packet(state,packet)
        self.assertEqual(aliased['latest_tool_result']['read'],'@delivery')
        self.assertGreater(self.measure(state,aliased)[2]['characters'],7000)
        before=deepcopy(state);original=deepcopy(aliased)
        fitted=windows.fit_tool_window(state,aliased,lambda value:self.measure(state,value))
        self.assertIsNotNone(fitted)
        value,rendered,receipt=fitted
        self.assertLessEqual(rendered[2]['characters'],7000)
        self.assertEqual(rendered[2]['api_envelope_validation'],'PASS_PURE_OWNER_INPUT_VALIDATION')
        self.assertLessEqual(len(rendered[0]),8000)
        actual=prompt_data(rendered[0]);window=actual['latest_tool_result']['result']['content']
        self.assertEqual(window['projection'],windows.WINDOW_POLICY)
        self.assertGreater(window['next_offset'],0)
        self.assertLess(window['next_offset'],len(row['result']['content']))
        self.assertEqual(window['text'],row['result']['content'][:window['next_offset']])
        self.assertEqual(window['next_read']['pointer'],context.child('/observations',row['id'])+'/result/content')
        self.assertFalse(window['next_read']['pointer'].startswith('@'))
        tail=context.read(state,window['next_read'])
        self.assertEqual(tail['value'],row['result']['content'][window['next_offset']:window['next_offset']+window['next_read']['limit']])
        self.assertEqual(actual['goal'],state['goal'])
        self.assertEqual(actual['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(actual['reference_frame']['criteria'],state['criteria'])
        self.assertEqual(actual['latest_tool_result']['result_digest'],digest(row['result']))
        self.assertEqual(receipt['external_send_count'],0)
        self.assertEqual(state,before);self.assertEqual(aliased,original)
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_unbound_alias_or_tampered_digest_is_rejected_before_measurement(self):
        _,_,_,state,_,packet=self.fixture()
        aliased=generation.reference_packet(state,packet)
        mutations=['missing-policy','wrong-policy','missing-binding','wrong-binding','unknown-alias','wrong-result','missing-result']
        for mutation in mutations:
            value=deepcopy(aliased)
            if mutation=='missing-policy':value.pop('reference_policy')
            elif mutation=='wrong-policy':value['reference_policy']='MODEL_LABEL'
            elif mutation=='missing-binding':value.pop('reference_binding_digest')
            elif mutation=='wrong-binding':value['reference_binding_digest']='f'*64
            elif mutation=='unknown-alias':value['latest_tool_result']['read']='@other_delivery'
            elif mutation=='wrong-result':value['latest_tool_result']['result_digest']='f'*64
            else:value['latest_tool_result'].pop('result_digest')
            with self.subTest(mutation=mutation):
                self.assertIsNone(windows.fit_tool_window(state,value,lambda _:self.fail('unbound alias reached sizing')))

    def test_alias_binding_does_not_survive_new_current_source_selection(self):
        _,service,_,state,_,packet=self.fixture()
        old=generation.reference_packet(state,packet)
        operation={'capability':'source.read','arguments':{'path':'widgets.css','limit':1000}}
        kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
        self.assertNotEqual(old['reference_binding_digest'],digest(generation.work_reference_binding(state)))
        self.assertIsNone(windows.fit_tool_window(state,old,lambda _:self.fail('stale alias reached sizing')))

    def test_exact_canonical_owner_read_needs_no_alias_contract(self):
        _,_,_,state,row,packet=self.fixture()
        self.assertNotIn('reference_policy',packet)
        self.assertEqual(packet['latest_tool_result']['read'],context.child('/observations',row['id'])+'/result')
        fitted=windows.fit_tool_window(state,packet,lambda value:self.measure(state,value))
        self.assertIsNotNone(fitted)
        self.assertLessEqual(fitted[1][2]['characters'],7000)

    def test_navigation_indexes_only_automatic_metadata_preserving_selected_literals(self):
        _,_,_,state,row,packet=self.fixture(text='.ref{color:cyan}\n'*70)
        work=state['goal_agenda']['obligations'][0]
        selected=generation.focus(state)
        packet=generation.packet(state,{},'SAAS',selected)
        aliased=generation.reference_packet(state,packet)
        aliased['latest_tool_result']['result']['source_navigation']={'items':[{'name':'automatic label'}]*40}
        aliased['perceptual_context']={'read':'/input_context/bound_subject',
            'ui_element':deepcopy(state['context']['operator_context']['literal'])}
        original=deepcopy(aliased);before=deepcopy(state)
        value=navigation.transport_packet(state,aliased)
        self.assertEqual(value['goal'],state['goal'])
        self.assertEqual(value['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(value['latest_tool_result']['result']['content'],row['result']['content'])
        self.assertEqual(value['latest_tool_result']['result_digest'],digest(row['result']))
        self.assertNotIn('source_navigation',value['latest_tool_result']['result'])
        self.assertEqual(value['work_focus']['work']['description'],work['description'])
        self.assertEqual(value['work_focus']['work']['paths'],work['paths'])
        self.assertEqual(aliased,original);self.assertEqual(state,before)

    def test_unknown_work_description_is_not_replaced_with_an_owned_index(self):
        _,_,_,state,_,packet=self.fixture(text='.ref{color:cyan}\n'*50)
        packet['work_focus']['work']['description']='Unbound description must remain literal. '*20
        original=packet['work_focus']['work']['description']
        projected=navigation.transport_packet(state,packet)
        self.assertEqual(projected['work_focus']['work']['description'],original)


if __name__=='__main__':unittest.main()
