"""Original-vs-draft evidence and bounded worker representation regressions.

Controlled responses qualify mechanics only. The separate native model probe
uses real production sources and does not treat a model's verdict as a test.
"""
from copy import deepcopy
import json
import unittest
from lion_studio import problem_workspace as shared, problem_worker as worker
from lion_studio.cognitive_prompt import cognitive_prompt
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.store import digest
from lion_studio import problem_spans as spans
import test_problem_collaboration_r16_9_27 as fixtures


class OriginalBasisTests(unittest.TestCase):
    def helper(self):
        helper = fixtures.CollaborationTests()
        self.addCleanup(helper.doCleanups)
        return helper

    def test_two_different_edits_keep_the_original_comparison_not_the_last_draft(self):
        h = self.helper(); fixture, state, tools = h.source({'theme.css': '.panel{width:166px;padding:8px}\n'})
        h.patch(state, tools, 'width:166px', 'width:332px', 'theme.css')
        h.patch(state, tools, 'padding:8px', 'padding:4px', 'theme.css')
        row = shared.view(state)['original_delta'][0]
        text = json.dumps(row, ensure_ascii=False)
        self.assertIn('166', text); self.assertIn('332', text)
        self.assertIn('8', text); self.assertIn('4', text)
        before = (fixture.root/'theme.css').read_text()
        for edit in reversed(state['source_workflow']['original_delta'][0]['edits']):
            self.assertEqual(before[edit['start_offset']:edit['end_offset']], edit['old_text'])
            before = before[:edit['start_offset']] + edit['new_text'] + before[edit['end_offset']:]
        self.assertEqual(before, state['artifacts']['code']['value']['changes'][0]['content'])
        self.assertEqual((fixture.root/'theme.css').read_text(), '.panel{width:166px;padding:8px}\n')

    def test_large_delta_has_an_exact_read_pointer_to_the_retained_full_value(self):
        h = self.helper(); _, state, tools = h.source({'text.txt': 'before\n'})
        h.patch(state, tools, 'before', 'x'*5000, 'text.txt')
        view = shared.view(state)
        projection = view['original_delta']
        self.assertIsInstance(projection, dict)
        self.assertEqual(pointer(roots(state), projection['read']), state['source_workflow']['original_delta'])
        self.assertIn('x'*5000, json.dumps(state['source_workflow']['original_delta']))

    def test_original_pin_drift_cannot_be_promoted_to_a_new_relative_baseline(self):
        h = self.helper(); fixture, state, tools = h.source()
        h.patch(state, tools, 'value = 1', 'value = 2'); before = deepcopy(state)
        (fixture.root/'logic.py').write_text('value = 9\n')
        with self.assertRaisesRegex(ValueError, 'BASELINE_CHANGED'):
            shared.record_original_delta(state, tools.source)
        self.assertEqual(state, before)

    def test_new_file_has_empty_original_and_an_explicit_current_read(self):
        h = self.helper(); fixture, state, tools = h.source()
        op = h.task('new.py'); binding = worker.capture(state, op, tools.source)
        worker.accept(state, op, binding, json.dumps({'changes': [{'source_index': 0,
            'old_text': '', 'new_text': 'value = 7\n'}]}), tools)
        row = shared.view(state)['original_delta'][0]
        self.assertIsNone(row['original_sha256']); self.assertFalse((fixture.root/'new.py').exists())
        self.assertEqual(pointer(roots(state), row['current_read']), 'value = 7\n')

    def test_oversized_copy_and_five_patch_batch_are_rejected_atomically(self):
        h = self.helper(); _, state, tools = h.source({'text.txt': 'x'*1500})
        op = h.task('text.txt'); binding = worker.capture(state, op, tools.source); before = deepcopy(state)
        for edits, reason in [([{'source_index':0,'old_text':'x'*1500,'new_text':'y'}], 'PATCH_SIZE'),
                ([{'source_index':0,'old_text':'x','new_text':'y'}]*5, 'PATCH_FIELDS'),
                ([{'source_index':0,'old_text':'x','new_text':'y'*6001}], 'PATCH_SIZE')]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                worker.accept(state, op, binding, json.dumps({'changes':edits}), tools)
            self.assertEqual(state, before)

    def test_worker_grammar_has_only_captured_indices_and_valid_span_ranges(self):
        table=spans.table([{'path':'a','content':'existing','start_offset':0},{'path':'b','content':'','start_offset':0}])
        schema=spans.schema(table);rows=schema['properties']['edits']['items']['oneOf']
        self.assertEqual([r['properties']['start_span']['enum'] for r in rows],[[0],[1]])
        self.assertEqual([r['properties']['end_span']['enum'] for r in rows],[[0],[1]])
        self.assertEqual(schema['properties']['edits']['maxItems'],4)
        self.assertTrue(all(r['properties']['replacement']['maxLength']==4000 for r in rows))

    def test_runtime_measures_and_generates_with_the_same_span_worker_grammar(self):
        import test_local_model_invocations_r16_9_2 as inv
        fixture = inv.LocalModelInvocationTests(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        fixture.context_tokens = 8192
        files = [{'path':'a.py','content':'value = 1\n','new_file':False,'source_index':0,'start_offset':0}]
        prompt, _ = cognitive_prompt(spans.INSTRUCTION, {'edit_spans':spans.table(files)}, mission_id='mission',call_id='worker-v3',provider='LOCAL')
        fixture.response['choices']=[{'message':{'content':'{"edits":[],"needs":[]}'},'finish_reason':'stop'}]
        result = fixture.bridge.invoke_model({**fixture.arguments('worker-v3'), 'message':prompt,'instruction_profile':'SOURCE_WORKER_V4'})
        self.assertEqual(result['status'],'COMPLETED')
        sent = fixture.generations()[0][2]
        measured = next(data for _,path,data in fixture.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],spans.schema(spans.table(files)))

    def test_views_do_not_recompute_or_modify_the_recorded_basis(self):
        h = self.helper(); _, state, tools = h.source(); h.patch(state,tools,'value = 1','value = 2')
        before = digest(state)
        for _ in range(3): shared.view(state)
        self.assertEqual(before,digest(state))

    def test_spans_select_an_exact_repeated_fragment_without_guessing_an_anchor(self):
        h=self.helper();fixture,state,tools=h.source({'text.txt':('same\n'*400)})
        op=h.task('text.txt',start=201,end=205);binding=worker.capture(state,op,tools.source)
        table=spans.table(binding['files']);self.assertEqual(len(table),1)
        result=worker.accept(state,op,binding,json.dumps({'edits':[{'start_span':0,'end_span':0,
            'replacement':'changed\n'+('same\n'*4)}],'needs':[]}),tools)
        self.assertEqual(result['status'],'PROPOSED')
        expected=('same\n'*200)+'changed\n'+('same\n'*199)
        self.assertEqual(state['artifacts']['code']['value']['changes'][0]['content'],expected)
        self.assertEqual((fixture.root/'text.txt').read_text(),'same\n'*400)

    def test_spans_preserve_unicode_crlf_and_bytes_outside_exact_capture(self):
        h=self.helper();fixture,state,tools=h.source({'text.txt':'żółw\r\nold\r\n尾\r\n'})
        op=h.task('text.txt',start=2,end=2);binding=worker.capture(state,op,tools.source)
        worker.accept(state,op,binding,json.dumps({'edits':[{'start_span':0,'end_span':0,
            'replacement':'nowy\r\n'}],'needs':[]}),tools)
        self.assertEqual(state['artifacts']['code']['value']['changes'][0]['content'],'żółw\r\nnowy\r\n尾\r\n')
        self.assertEqual((fixture.root/'text.txt').read_bytes(),'żółw\r\nold\r\n尾\r\n'.encode())

    def test_span_output_cannot_select_another_file_reverse_or_overlap_ranges(self):
        files=[{'path':'a','content':'a'*950,'start_offset':10},{'path':'b','content':'b','start_offset':0}]
        for edits in [
            [{'start_span':0,'end_span':2,'replacement':'new'}],
            [{'start_span':1,'end_span':0,'replacement':'new'}],
            [{'start_span':0,'end_span':1,'replacement':'x'},{'start_span':1,'end_span':1,'replacement':'y'}],
            [{'start_span':True,'end_span':1,'replacement':'x'}]]:
            with self.subTest(edits=edits),self.assertRaises(ValueError):spans.resolve({'edits':edits,'needs':[]},files)

    def test_truncated_span_output_never_reaches_candidate_adoption(self):
        h=self.helper();_,state,tools=h.source();op=h.task();binding=worker.capture(state,op,tools.source);before=deepcopy(state)
        with self.assertRaises(ValueError):worker.accept(state,op,binding,'{"edits":[{"start_span":0',tools)
        self.assertEqual(state,before)

    def test_span_output_cannot_rebase_after_concurrent_source_edit(self):
        h=self.helper();fixture,state,tools=h.source();op=h.task();binding=worker.capture(state,op,tools.source);before=deepcopy(state)
        (fixture.root/'logic.py').write_text('value = 9\n')
        with self.assertRaisesRegex(ValueError,'READ_AND_PIN'):
            worker.accept(state,op,binding,json.dumps({'edits':[{'start_span':0,'end_span':0,'replacement':'value = 2\n'}],'needs':[]}),tools)
        self.assertEqual(state,before)

    def test_span_missing_input_is_explicit_and_does_not_discard_the_draft(self):
        h=self.helper();_,state,tools=h.source();h.patch(state,tools,'value = 1','value = 2')
        op=h.task();binding=worker.capture(state,op,tools.source);before=deepcopy(state)
        result=worker.accept(state,op,binding,json.dumps({'edits':[],'needs':['Read the missing event handler before modifying it.']}),tools)
        self.assertEqual(result['status'],'NO_CHANGES_PROPOSED');self.assertTrue(result['needs'])
        self.assertEqual(state,before)

    def test_new_file_span_is_bound_to_the_empty_original(self):
        h=self.helper();fixture,state,tools=h.source();op=h.task('new.py');binding=worker.capture(state,op,tools.source)
        worker.accept(state,op,binding,json.dumps({'edits':[{'start_span':0,'end_span':0,'replacement':'value = 7\n'}],'needs':[]}),tools)
        self.assertFalse((fixture.root/'new.py').exists())
        self.assertEqual(state['artifacts']['code']['value']['changes'][0]['content'],'value = 7\n')

    def test_invalid_syntax_span_is_rejected_without_losing_an_earlier_valid_version(self):
        h=self.helper();_,state,tools=h.source();h.patch(state,tools,'value = 1','value = 2');op=h.task()
        binding=worker.capture(state,op,tools.source);before=deepcopy(state)
        with self.assertRaises((ValueError,SyntaxError)):
            worker.accept(state,op,binding,json.dumps({'edits':[{'start_span':0,'end_span':0,'replacement':'def broken(\n'}],'needs':[]}),tools)
        self.assertEqual(state,before)

    def test_span_worker_input_contains_source_text_once_and_complete_operator_goal(self):
        h=self.helper();_,state,tools=h.source();op=h.task();binding=worker.capture(state,op,tools.source)
        data=worker.task_data(state,op,binding,span_mode=True)
        self.assertEqual(data['goal'],state['goal']);self.assertNotIn('content',data['files'][0])
        self.assertEqual(''.join(s['text'] for s in data['edit_spans']),binding['files'][0]['content'])

    def test_direction_check_preserves_bound_budgets_and_includes_the_known_interface(self):
        h=self.helper();fixture=h.fixture();service=fixture.service([])
        run=service.prepare({'id':'direction','description':'Implement the complete goal'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        (fixture.root/'a.txt').write_text('value\n');op={'capability':'source.read','arguments':{'path':'a.txt'}}
        from lion_studio import problem_kernel as kernel
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:source.read')
        run['source_workflow']['attempts_since_direction']=2;limits=deepcopy(run['budget']);step=run['step']
        from lion_studio.problem_semantics import build
        run['semantic_cloud']=build(run)
        call=service._prepare_call(run)
        from lion_studio.cognitive_prompt import prompt_data
        data=prompt_data(call['prompt'])
        self.assertIn('source.worker',data['interfaces']);self.assertEqual(call['provider'],'SAAS')
        self.assertEqual(run['budget'],limits);self.assertEqual(run['step'],step);self.assertFalse(fixture.models.calls)

    def test_behavior_grammar_uses_registered_checkers_instead_of_model_locations(self):
        from lion_studio.problem_tools import action_response_schema,behavior_provider_ids
        options=action_response_schema()['properties']['operation']['oneOf']
        check=next(o for o in options if o['properties']['capability']['enum']==['source.check'])
        values=check['properties']['arguments']['properties']['behavior_provider']['enum']
        self.assertEqual(values,behavior_provider_ids());self.assertNotIn('LOCAL',values);self.assertNotIn('SAAS',values)

    def test_reported_missing_input_does_not_submit_an_incomplete_candidate_for_review(self):
        import test_problem_loop_r16_9_24 as f
        h=self.helper();fixture=h.fixture();(fixture.root/'logic.py').write_bytes(b'value = 1\n')
        service=fixture.service([f.brief('source.worker',h.task(completion='REVIEW')['arguments']),
            {'edits':[],'needs':['Read the missing caller before changing this behavior.']}])
        run=service.prepare({'id':'missing-worker-input','description':'Complete both behaviors'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        service.tools.run(run,{'capability':'source.read','arguments':{'path':'logic.py'}})
        service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'logic.py','old_text':'value = 1','new_text':'value = 2'}})
        service._save(run)
        for _ in range(2):run=service.advance(run['id'])['run']
        self.assertEqual([c['purpose'] for c in fixture.models.calls],['REASON','SOURCE_WORKER'])
        self.assertEqual(run['state'],'REASONING');self.assertTrue(run['source_workflow']['last_delivery']['needs'])
        self.assertEqual(run['artifacts']['code']['value']['changes'][0]['content'],'value = 2\n')

    def test_failed_range_preparations_count_toward_a_direction_check_without_inference(self):
        import test_problem_loop_r16_9_24 as f
        from lion_studio import problem_kernel as kernel
        h=self.helper();fixture=h.fixture();(fixture.root/'logic.py').write_bytes(b'value = 1\n')
        service=fixture.service([]);run=service.prepare({'id':'range-direction','description':'Implement the complete goal'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        for n in (20,30):
            kernel.reserve(run,f.brief('source.worker',h.task(start=n,end=n)['arguments']))
            service._save(run)  # Bind the queued fixture state before admission, as advance() does.
            with self.assertRaises(ValueError):service._prepare_call(run)
            kernel.settle(run,run['pending']['id'],{'status':'FAILED','reason':'Known invalid range'},observer='deterministic:call_preparation')
            service._save(run)
        self.assertEqual(run['source_workflow']['attempts_since_direction'],2)
        self.assertEqual(run['model_calls'],0);self.assertFalse(fixture.models.calls)
        self.assertEqual(run['source_effect'],'NONE')

    def test_offline_transport_refuses_new_intent_before_broker_plan_or_execute(self):
        from lion_studio.problem_solving import ProblemModels
        h=self.helper();fixture=h.fixture();service=fixture.service([])
        run=service.prepare({'id':'offline-admission','description':'An exact new provider request'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        call=service._new_call(run,purpose='REASON',provider='SAAS',role='Coordinator',instruction='Select an operation',data={'goal':run['goal']})
        service._save(run)
        previous=fixture.owner.invoke
        fixture.owner.invoke=lambda op,args: {'schema':'lion.studio-runtime-status/v1','services':{'gateway':{'status':'UNAVAILABLE'}}} if op=='runtime.status' else previous(op,args)
        result=ProblemModels(fixture.owner).submit(run,call)
        self.assertEqual(result['status'],'REJECTED');self.assertEqual(result['receipt']['state'],'TRANSPORT_UNAVAILABLE')
        self.assertEqual(result['receipt']['send_count'],0);self.assertEqual(result['inference_count'],0)
        self.assertFalse(hasattr(fixture.owner.devices.broker,'plan'))

    def test_offline_new_direction_uses_a_separate_local_role_without_a_saas_intent(self):
        from lion_studio.problem_solving import ProblemModels
        h=self.helper();fixture=h.fixture();service=fixture.service([])
        run=service.prepare({'id':'offline-direction','description':'Assess progress toward the complete goal'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        previous=fixture.owner.invoke
        fixture.owner.invoke=lambda op,args: {'schema':'lion.studio-runtime-status/v1','services':{'gateway':{'status':'UNAVAILABLE'}}} if op=='runtime.status' else previous(op,args)
        service.models=ProblemModels(fixture.owner);run['source_workflow']['attempts_since_direction']=2
        call=service._prepare_call(run)
        self.assertEqual(call['provider'],'LOCAL');self.assertEqual(call['role'],'Audytor kierunku')
        self.assertEqual(len(run['calls']),1);self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual(run['progress_handoffs'][0]['readiness']['status'],'UNAVAILABLE')

    def test_existing_unknown_send_is_never_reclassified_by_new_intent_readiness(self):
        from lion_studio.problem_solving import ProblemModels
        from types import SimpleNamespace
        calls=[]
        owner=SimpleNamespace(invoke=lambda op,args:calls.append(op),
            devices=SimpleNamespace(broker=SimpleNamespace(get=lambda ident:{'id':ident,'state':'SEND_UNKNOWN','send_count':0,'error':'exact uncertain outcome'})))
        result=ProblemModels(owner).read({}, {'id':'old-exact-id','provider':'SAAS'})
        self.assertEqual(result['status'],'OUTCOME_UNKNOWN');self.assertFalse(calls)

    def test_malformed_readiness_is_unknown_rather_than_evidence_of_no_send(self):
        from lion_studio.problem_solving import ProblemModels
        from types import SimpleNamespace
        for value in [None,{'schema':'lion.studio-runtime-status/v1','services':[]},
                {'schema':'lion.studio-runtime-status/v1','services':{'gateway':True}}]:
            with self.subTest(value=value):
                owner=SimpleNamespace(invoke=lambda op,args:value)
                self.assertIsNone(ProblemModels(owner).gateway_observation())

    def test_small_span_match_preserves_every_byte_of_a_long_unrelated_tail(self):
        h=self.helper();before='.panel{width:160px;color:red}\n/*'+'x'*16000+'*/\n'
        fixture,state,tools=h.source({'theme.css':before});op=h.task('theme.css',start=1,end=1)
        binding=worker.capture(state,op,tools.source)
        worker.accept(state,op,binding,json.dumps({'edits':[{'start_span':0,'end_span':0,
            'match':'width:160px','replacement':'width:320px'}],'needs':[]}),tools)
        expected=before.replace('width:160px','width:320px')
        self.assertEqual(state['artifacts']['code']['value']['changes'][0]['content'],expected)
        self.assertEqual((fixture.root/'theme.css').read_bytes(),before.encode())

    def test_small_match_is_exact_within_its_captured_span_and_cannot_select_a_remote_occurrence(self):
        files=[{'path':'a','content':'same same','start_offset':0},{'path':'b','content':'target','start_offset':0}]
        for match in ['same','target']:
            with self.subTest(match=match),self.assertRaisesRegex(ValueError,'MATCH_NOT_UNIQUE_OR_ABSENT'):
                spans.resolve({'edits':[{'start_span':0,'end_span':0,'match':match,'replacement':'new'}],'needs':[]},files)


if __name__ == '__main__': unittest.main()
