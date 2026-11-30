"""Counterexamples from real generation: read != repair or another send."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest

from lion_studio import problem_generation as gen, problem_kernel as kernel, problem_agenda as agenda
from lion_studio import problem_work_review as reviews
from lion_studio.problem_solving import ProblemModels, ProblemSolving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest


class GenerationControlTests(unittest.TestCase):
    def navigation_repair_fixture(self):
        import test_problem_bound_plan_revision_r16_9_47 as f
        h=f.BoundPlanRevisionTests('runTest');self.addCleanup(h.doCleanups)
        _,service,_,prior=h.state()
        state=service.prepare({'id':'generation-navigation-repair','description':prior['goal'],'criteria':[],
            'context':{'operator_literal':'All input remains literal.',
                'selected_text':'Selected literal page for plan amendment.'},
            'coordinator':'LOCAL','review_provider':'LOCAL','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':gen.POLICY,'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        agenda.plan(state,{'obligations':deepcopy(prior['goal_agenda']['obligations'])})
        h.negative(service,state)
        return service,state

    def test_pure_budget_notes_preserve_selected_literal_input_and_failed_read_diagnostics(self):
        from lion_studio import problem_context
        from lion_studio.problem_prompt_view import selected_delivery
        _,state=self.intake_state();literal='Exact selected operator input.\n'*20
        state['context']['selected_text']=literal
        op={'capability':'context.read','arguments':{'pointer':'/input_context/selected_text','limit':4000}}
        result=problem_context.read(state,op['arguments'])
        kernel.observe(state,op,result,observer='deterministic:context.read')
        original=selected_delivery(state)
        for _ in range(2):kernel.observe(state,{'capability':'cognitive_input_admission','arguments':{}},
            {'status':'INPUT_BUDGET'},observer='deterministic:input_preflight')
        before=deepcopy(state)
        self.assertEqual(selected_delivery(state),original)
        self.assertEqual(selected_delivery(state)['result']['value'],literal)
        self.assertEqual(state,before)
        legacy=deepcopy(state);legacy.pop('coordination_policy')
        self.assertIsNone(selected_delivery(legacy))
        failure={'status':'FAILED','reason':'MAPPING_JSON_POINTER_REQUIRED'}
        kernel.observe(state,{'capability':'context.read','arguments':{'pointer':'file.js'}},
            failure,observer='deterministic:context.read')
        kernel.observe(state,{'capability':'cognitive_input_admission','arguments':{}},
            {'status':'INPUT_BUDGET'},observer='deterministic:input_preflight')
        self.assertEqual(selected_delivery(state)['result'],failure)
        kernel.observe(state,{'capability':'goal.plan','arguments':{}},
            {'status':'PLAN_RETAINED'},observer='deterministic:goal.plan')
        self.assertIsNone(selected_delivery(state))

    def test_repair_read_addresses_are_concrete_context_choices_and_separate_file_choices(self):
        import json
        from lion_studio import problem_plan_revision as revision,problem_context
        service,state=self.navigation_repair_fixture();text=state['context']['operator_context']['selected_text']
        address='/input_context/operator_context/selected_text'
        op={'capability':'context.read','arguments':{'pointer':address,'limit':4000}}
        returned=problem_context.read(state,op['arguments'])
        kernel.observe(state,op,returned,observer='deterministic:context.read')
        kernel.observe(state,{'capability':'cognitive_input_admission','arguments':{}},
            {'status':'INPUT_BUDGET'},observer='deterministic:input_preflight')
        service._save(state)
        before=deepcopy(state);call=service._prepare_call(state);data=prompt_data(call['prompt'])
        self.assertEqual(data['latest_tool_result']['result']['value'],text)
        options=data['read_options']
        self.assertIn('/input_context/operator_context',options['context'])
        self.assertIn('/problem/goal_agenda/obligations/0',options['context'])
        self.assertIn('a.js',options['source']);self.assertNotIn('a.js',options['context'])
        grammar=revision.generation_schema(data['repair_control'],options)['oneOf']
        self.assertEqual(grammar[-2]['properties']['read']['properties']['pointer']['enum'],options['context'])
        self.assertEqual(grammar[-1]['properties']['source_read']['properties']['path']['enum'],options['source'])
        operation,_=revision.compile_response(state,call,json.dumps({'read':{'pointer':address}}))
        self.assertEqual(operation,{'capability':'context.read','arguments':{'pointer':address}})
        for wrong in ('a.js','plan','/problem/bad~2address'):
            with self.subTest(pointer=wrong),self.assertRaisesRegex(ValueError,'PROBLEM_PLAN_REPAIR_CONTEXT_POINTER'):
                revision.compile_response(state,call,json.dumps({'read':{'pointer':wrong}}))
        # A cognitive call is recorded, but planning grants no source effect.
        self.assertEqual(state['source_effect'],before['source_effect'])
        self.assertEqual(state['artifacts'],before['artifacts'])

    def test_repair_v2_measurement_and_invocation_share_the_navigation_grammar(self):
        import json
        import test_local_model_invocations_r16_9_2 as invocations
        from lion_studio import problem_plan_revision as revision
        service,state=self.navigation_repair_fixture()
        call=service._prepare_call(state);data=prompt_data(call['prompt'])
        f=invocations.LocalModelInvocationTests();f.setUp();self.addCleanup(f.doCleanups);f.context_tokens=8192
        f.response['choices']=[{'message':{'content':json.dumps({'read':{'pointer':data['read_options']['context'][0]}})},'finish_reason':'stop'}]
        result=f.bridge.invoke_model({**f.arguments('navigation-repair-profile'),'message':call['prompt'],
            'instruction_profile':'TIGER_PLAN_REPAIR_V2','reasoning_effort':'low'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=f.generations()[0][2];measured=next(value for _,path,value in f.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],
            revision.generation_schema(data['repair_control'],data['read_options']))

    def test_index_navigation_metadata_projection_keeps_values_cursor_and_source_currentness(self):
        from lion_studio import problem_context
        from lion_studio.problem_prompt_view import selected_delivery,indexed_navigation_delivery
        state,_=self.range_handoff();state['context']['large']={
            str(i):'Exact input\n'*200 for i in range(4)}
        op={'capability':'context.read','arguments':{'pointer':'/input_context/large','limit':4}}
        returned=problem_context.read(state,op['arguments'])
        kernel.observe(state,op,returned,observer='deterministic:context.read')
        delivery=selected_delivery(state);before=deepcopy(delivery)
        view=indexed_navigation_delivery(delivery)
        self.assertEqual(view['result']['value'],returned['value'])
        self.assertEqual(view['result']['cursor'],returned['cursor'])
        self.assertEqual(problem_context.read(state,{'pointer':view['read']})['root_ref'],returned['root_ref'])
        self.assertEqual(delivery,before)
        for other in ({'capability':'source.read','result':{'content':'literal code'}},
                {'capability':'context.read','result':{'status':'OBSERVED','value':'literal text'}}):
            self.assertEqual(indexed_navigation_delivery(other),other)

    def test_plan_repair_single_known_envelopes_preserve_the_exact_proposal_and_raw_digest(self):
        import json
        import test_problem_bound_plan_revision_r16_9_47 as f
        from lion_studio import problem_plan_revision as revision
        h=f.BoundPlanRevisionTests('runTest');self.addCleanup(h.doCleanups)
        _,_,_,state=h.state();state['coordination_policy']=gen.POLICY
        call={'plan_revision_contract':revision.bind(state)};proposal=h.amendment();before=deepcopy(state)
        plain,_=revision.compile_response(state,call,json.dumps(proposal))
        for label in ('repair_port','plan_repair'):
            wrapped={label:deepcopy(proposal)}
            operation,record=revision.compile_response(state,call,json.dumps(wrapped))
            self.assertEqual(operation,plain)
            self.assertEqual(record['raw_response_digest'],digest(wrapped))
            self.assertEqual(record['proposal_value_digest'],digest(proposal))
            self.assertEqual(record['authority_effect'],'NONE')
        self.assertEqual(state,before);self.assertEqual(state['source_effect'],'NONE')
        for value in ({'repair_port':{}},{'repair_port':proposal,'extra':1},
                {'repair_port':{'plan_repair':proposal}},{'repair_port':{'reason':{},'changes':[]}}):
            with self.subTest(value=value),self.assertRaises(ValueError):
                revision.compile_response(state,call,json.dumps(value))
        state.pop('coordination_policy');call={'plan_revision_contract':revision.bind(state)}
        with self.assertRaises(ValueError):revision.compile_response(state,call,json.dumps({'repair_port':proposal}))

    def test_unbuilt_candidate_evidence_cannot_be_a_direct_or_transitive_construction_precondition(self):
        for transitive in (False,True):
            _,state=self.intake_state();before=deepcopy(state)
            proof={'id':'proof','kind':'EVIDENCE','description':'Observe candidate','artifact_id':'product'}
            work={'id':'work','kind':'IMPLEMENTATION','description':'Construct requested source',
                'artifact_id':'product','paths':['new.py'],'depends_on':['middle' if transitive else 'proof']}
            rows=[work,proof]
            if transitive:rows.append({'id':'middle','kind':'CAPABILITY','target':'source.read',
                'description':'Read dependency','depends_on':['proof']})
            with self.subTest(transitive=transitive),self.assertRaisesRegex(ValueError,'EVIDENCE_REQUIRES_UNBUILT_CANDIDATE'):
                agenda.plan(state,{'obligations':rows})
            self.assertEqual(state,before)
            state.pop('coordination_policy')
            self.assertEqual(agenda.plan(state,{'obligations':rows})['status'],'PLAN_RETAINED')

    def test_existing_artifact_observation_can_remain_a_construction_precondition(self):
        for same_artifact in (False,True):
            _,state=self.intake_state()
            state['artifacts']['baseline']={'kind':'SOURCE_CHANGES' if same_artifact else 'DATA_RESULT',
                'value':{'changes':[]} if same_artifact else {'value':1}}
            result='baseline' if same_artifact else 'product'
            rows=[{'id':'work','kind':'IMPLEMENTATION','description':'Construct or repair source',
                'artifact_id':result,'paths':['new.py'],'depends_on':['proof']},
                {'id':'proof','kind':'EVIDENCE','description':'Observe existing baseline','artifact_id':'baseline'}]
            with self.subTest(same_artifact=same_artifact):
                self.assertEqual(agenda.plan(state,{'obligations':rows})['status'],'PLAN_RETAINED')
                self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_an_independent_initial_producer_can_enable_observation_before_a_later_shared_repair(self):
        _,state=self.intake_state()
        rows=[{'id':'initial','kind':'IMPLEMENTATION','description':'Build initial candidate',
            'artifact_id':'product','paths':['new.py']},
            {'id':'probe','kind':'EVIDENCE','description':'Observe constructed candidate',
             'artifact_id':'product','depends_on':['initial']},
            {'id':'repair','kind':'IMPLEMENTATION','description':'Repair after actual observation',
             'artifact_id':'product','paths':['new.py'],'depends_on':['probe']}]
        self.assertEqual(agenda.plan(state,{'obligations':rows})['status'],'PLAN_RETAINED')
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['artifacts'],{})

    def test_index_delivery_keeps_every_returned_field_and_the_exact_next_cursor(self):
        from lion_studio import problem_context
        state,_=self.range_handoff();state['context']['owner_data']={
            f'key_{i}':'Exact retained text\n'*100 for i in range(4)}
        operation={'capability':'context.read','arguments':{
            'pointer':'/input_context/owner_data','offset':0,'limit':1500}}
        returned=problem_context.read(state,operation['arguments'])
        self.assertEqual(returned['status'],'INDEXED')
        kernel.observe(state,operation,returned,observer='deterministic:context.read')
        before=deepcopy(state);data=gen.packet(state,{},'SAAS',gen.focus(state),8)
        delivered=data['latest_tool_result']['result']
        self.assertEqual(delivered['value'],returned['value'])
        self.assertEqual(delivered['cursor'],returned['cursor'])
        self.assertEqual(delivered['status'],'INDEXED')
        self.assertEqual(state,before);self.assertFalse(agenda.closure(state)['ready'])

    def test_collection_navigation_indexes_structure_and_preserves_selected_text_and_legacy_reads(self):
        from lion_studio import problem_context
        _,state=self.intake_state();content='Literal source content with numbers 123.\n'*60
        state['context']['opaque']={f'field_{i}':content for i in range(3)}
        # This is below the old 10000-character threshold, but cannot be
        # combined with coordinator instructions inside its transport frame.
        self.assertLess(len(__import__('json').dumps(state['context']['opaque'])),10000)
        before=deepcopy(state)
        result=problem_context.read(state,{'pointer':'/input_context/opaque','offset':0,'limit':1500})
        self.assertEqual(result['status'],'INDEXED')
        self.assertEqual(result['value']['projection'],'WINDOW_OF_RETAINED_VALUE')
        self.assertLess(len(__import__('json').dumps(result['value'])),1200)
        for field in result['value']['fields'].values():
            selected=problem_context.read(state,{'pointer':field['read'],'offset':0,'limit':4000})
            self.assertEqual(selected['status'],'OBSERVED');self.assertEqual(selected['value'],content)
        self.assertEqual(state,before)
        state['context']['long_text']='Exact retained text.\n'*1000
        text_result=problem_context.read(state,{'pointer':'/input_context/long_text'})
        state.pop('coordination_policy')
        self.assertEqual(text_result,problem_context.read(state,{'pointer':'/input_context/long_text'}))
        legacy=problem_context.read(state,{'pointer':'/input_context/opaque','offset':0,'limit':1500})
        self.assertEqual(legacy['status'],'OBSERVED');self.assertEqual(legacy['value'],before['context']['opaque'])

    def test_cognitive_transport_keeps_exact_lpcl_owner_binding_and_literal_proposal_inputs(self):
        from lion_studio.problem_solving import saas_request,saas_preflight
        from lion_studio.canonical_saas import CanonicalSaaSBroker,sha
        from lion_studio.communication_hub import compile_cognitive_message,SAAS_COMPILED_PROMPT_CHARACTERS,CommunicationHub
        models,run,_,call,_=self.admit_review();before=deepcopy(run)
        request=saas_request(run,call);identity={**request,'binding_epoch':run['conversation']['binding_epoch']}
        adapter=object.__new__(CanonicalSaaSBroker)
        body=adapter._canonical_body(call['id'],identity,{},run['conversation'])
        self.assertLessEqual(len(body['message']),4000)
        self.assertEqual(body['context']['operator_request'],call['prompt'])
        self.assertEqual(body['context']['operator_request_sha256'],sha(call['prompt']))
        self.assertEqual(body['context']['application_projection']['application_binding_epoch'],run['conversation']['binding_epoch'])
        self.assertEqual(prompt_data(body['context']['operator_request']),prompt_data(call['prompt']))
        original_body=deepcopy(body)
        rendered=compile_cognitive_message(body['source'],body['context'],body['message'])
        if call.get('cognitive_wire_layout'):
            from lion_studio.cognitive_prompt import proposal_projection,proposal_data
            from lion_studio.store import canonical
            shown=proposal_projection(call['prompt'])
            self.assertIn(canonical(shown),rendered)
            self.assertEqual(canonical(proposal_data(shown)),canonical(prompt_data(call['prompt'])))
        else:
            self.assertTrue(rendered.endswith(call['prompt'].strip()))
            self.assertEqual(rendered.count(call['prompt'].strip()),1)
        self.assertEqual(body,original_body)
        hub=object.__new__(CommunicationHub)
        hub.invoke=Mock(return_value={'schema':'lion.studio-runtime-binding/v1','binding_digest':'a'*64})
        normalized=hub._normalize(body)
        self.assertEqual(normalized['legs'][0]['compiled_message'],rendered)
        hub.invoke.assert_called_once_with('runtime.binding',{})
        # The previous direct-message layout fit the compiled-size check but
        # failed the actual API's independent4000-character field contract.
        bad=deepcopy(body);bad['message']=call['prompt']
        self.assertGreater(len(bad['message']),4000)
        with self.assertRaisesRegex(ValueError,'COMMUNICATION_MESSAGE'):hub._normalize(bad)
        self.assertEqual(hub.invoke.call_count,1)
        legacy=deepcopy(identity);legacy['source']['communication'].pop('cognitive_wire')
        old=adapter._canonical_body(call['id'],legacy,{},run['conversation'])
        self.assertEqual(old['context']['operator_request'],call['prompt'])
        attached=deepcopy(identity)
        attached['artifacts']=[{'id':'rag-input','media_type':'text/plain','content':'Exact retained RAG input',
            'sha256':sha('Exact retained RAG input')}]
        with_rag=adapter._canonical_body(call['id'],attached,{},run['conversation'])
        self.assertEqual(with_rag['context']['operator_request'],call['prompt'])
        self.assertEqual(with_rag['context']['application_projection']['artifacts'],attached['artifacts'])
        self.assertLess(len(rendered),len(compile_cognitive_message(old['source'],old['context'],old['message'])))
        self.assertEqual(saas_preflight(run,call)['characters'],len(rendered))
        self.assertEqual(saas_preflight(run,call)['api_envelope_validation'],'PASS_PURE_OWNER_INPUT_VALIDATION')
        self.assertEqual(SAAS_COMPILED_PROMPT_CHARACTERS,7000)
        self.assertEqual(run,before);self.assertEqual(models.calls,[])

    def test_wire_cannot_substitute_source_or_claim_cognitive_effect_authority(self):
        from lion_studio.problem_solving import saas_request
        from lion_studio.canonical_saas import CanonicalSaaSBroker
        from lion_studio.cognitive_prompt import wire_metadata
        _,run,_,call,_=self.admit_review()
        original={**saas_request(run,call),'binding_epoch':run['conversation']['binding_epoch']}
        adapter=object.__new__(CanonicalSaaSBroker);adapter._call=Mock()
        for mutation in ('digest','authority','runtime'):
            identity=deepcopy(original)
            if mutation=='digest':identity['source']['communication']['cognitive_wire']['source_sha256']='0'*64
            else:
                field='AUTHORITY_EFFECT' if mutation=='authority' else 'RUNTIME_EFFECT'
                identity['message']=identity['message'].replace(field+'=NONE',field+'=WRITE',1)
                identity['source']['communication']['cognitive_wire']=wire_metadata(identity['message'])
            with self.subTest(mutation=mutation),self.assertRaisesRegex(ValueError,'CANONICAL_COGNITIVE_WIRE_'):
                adapter._canonical_body(call['id'],identity,{},run['conversation'])
        adapter._call.assert_not_called()

    def test_selected_source_phase_reads_text_before_directory_enumeration(self):
        h,state=self.intake_state();before=deepcopy(state)
        value=self.intake_packet(state)
        self.assertIn('source.read',value['allowed_action_ids'])
        self.assertNotIn('source.discover',value['allowed_action_ids'])
        self.assertNotIn('source.discover',value['interfaces'])
        h.page(state,'component.js','function example(){return 1;}')
        raw=state['observations'].pop()
        kernel.observe(state,raw['operation'],raw['result'],observer='deterministic:source.read')
        self.assertIn('source.discover',self.intake_packet(state)['allowed_action_ids'])
        self.assertNotEqual(state,before)

    def test_saas_capture_choices_exclude_large_whole_files_stale_windows_and_foreign_paths(self):
        state,_=self.range_handoff();before=deepcopy(state)
        choices=gen.source_selections(state,'code',['component.js','theme.css','new.py'])
        self.assertIn({'path':'theme.css','selection':'CURRENT_FILE'},choices)
        self.assertIn({'path':'new.py','selection':'CURRENT_FILE'},choices)
        self.assertNotIn({'path':'component.js','selection':'CURRENT_FILE'},choices)
        windows=[r for r in choices if r['path']=='component.js']
        self.assertTrue(windows);self.assertTrue(all('start_line' in r and 'end_line' in r for r in windows))
        self.assertEqual(state,before)
        state['source_pins']['component.js']='f'*64
        self.assertFalse(any(r['path']=='component.js' for r in gen.source_selections(state,'code',['component.js'])))
        self.assertNotIn('content',str(choices));self.assertFalse(agenda.closure(state)['ready'])

    def test_planned_output_is_not_presented_as_an_existing_readable_draft(self):
        import test_problem_generation_r16_9_50 as f
        h=f.GenerationFrontierTests('runTest');self.addCleanup(h.doCleanups)
        _,state,_=h.state();state['artifacts'].pop('code',None)
        for provider in ('LOCAL','SAAS'):
            data=gen.packet(state,{},provider,gen.focus(state),8)
            self.assertFalse(data['source_workspace']['draft_exists'])
            self.assertNotIn('artifact_id',data['interfaces']['source.read'])
            self.assertEqual(data['source_workspace']['artifact_id'],'code')
        state['artifacts']['code']={'kind':'SOURCE_CHANGES','value':{'changes':[]}}
        data=gen.packet(state,{},'SAAS',gen.focus(state),8)
        self.assertTrue(data['source_workspace']['draft_exists'])
        self.assertEqual(data['interfaces']['source.read']['artifact_id'],'code')

    def test_observed_duplicate_batch_keeps_single_file_after_an_intervening_delivery(self):
        import test_problem_generation_r16_9_50 as f
        from lion_studio import problem_worker
        h=f.GenerationFrontierTests('runTest');self.addCleanup(h.doCleanups)
        _,state,_=h.state()
        kernel.observe(state,h.operation(state,'a'),{'status':'FAILED','reason':'PROBLEM_WORKER_DUPLICATE_PATH'},
            observer='deterministic:worker_patch_binding')
        attempt=kernel.observe(state,h.operation(state,'a'),{'status':'PROPOSED','needs':[],'changed_paths':['a.py']},
            observer='deterministic:worker_patch_binding')
        reviews.retain(state,reviews.binding(state,state['goal_agenda']['obligations'][0],attempt),{
            'verdict':'REJECT','summary':'Still missing behavior.','findings':[],
            'blocking_issues':['Implement the remaining handler.'],'unverified':[]},call_id='review',provider='LOCAL')
        service=object.__new__(ProblemSolving);before=deepcopy(state)
        for provider in ('LOCAL','SAAS'):
            _,data,_=service._cognitive_input(state,purpose='REASON',provider=provider,instruction='',
                data={'goal':state['goal'],'focus_ids':['root'],'source_workspace':{'artifact_id':'code'}})
            if provider=='LOCAL':
                self.assertEqual(data['worker_batch_limit'],1)
                self.assertEqual({r['obligation_id'] for r in data['source_work_bindings']},{'a','b'})
                schema=problem_worker.constrain_selection_grammar(
                    __import__('lion_studio.problem_tools',fromlist=['action_response_schema']).action_response_schema(
                        worker_code=True,allowed_ids=['source.worker']),data)
                for branch in schema['properties']['operation']['oneOf']:
                    self.assertEqual(branch['properties']['arguments']['properties']['sources']['maxItems'],1)
            else:
                port=data['interfaces']['source.worker']
                self.assertEqual(port['sources*']['maxItems'],1)
                self.assertEqual(set(port['obligation_id*']),{'a','b'})
        self.assertEqual(state,before);self.assertEqual(state['source_effect'],'NONE')

    def test_direction_view_keeps_selected_source_and_complete_operator_intent(self):
        from lion_studio import problem_context
        state,_=self.range_handoff()
        state['context'].setdefault('operator_context',{})['literal']='Exact operator restriction with numbers: 123.'
        supplied={'budget_remaining':{'steps':7,'calls':13}}
        before=deepcopy(state)
        old=gen.packet(state,supplied,'SAAS',gen.focus(state))
        value=gen.packet(state,supplied,'SAAS',gen.focus(state),8)
        for key in ('goal','reference_frame','input_context','latest_tool_result','budget_remaining'):
            self.assertEqual(value[key],old[key])
        self.assertEqual(value['work_focus']['work'],old['work_focus']['work'])
        self.assertEqual(problem_context.read(state,{'pointer':value['other_work_read']})['value'],
            state['goal_agenda']['obligations'])
        self.assertEqual(value['interfaces']['source.worker']['sources*']['maxItems'],4)
        self.assertEqual(state,before);self.assertFalse(agenda.closure(state)['ready'])

    def test_direction_view_delivers_full_blockers_or_explicitly_indexes_a_previous_opinion(self):
        import test_problem_work_review_r16_9_50 as f
        from lion_studio import problem_context
        h=f.WorkReviewTests('runTest');self.addCleanup(h.doCleanups)
        state,work,attempt,_=h.fixture()
        opinion=h.opinion('REJECT');opinion['unverified']=['Exact dependency must be acquired.']
        row=reviews.retain(state,reviews.binding(state,work,attempt),opinion,call_id='review',provider='LOCAL')
        supplied=gen.packet(state,{},'SAAS',gen.focus(state))
        supplied.pop('latest_tool_result',None);before=deepcopy(state)
        value=gen.direction_packet(state,supplied);feedback=value['work_focus']['work_assessment']
        self.assertEqual(feedback['value']['blocking_issues'],opinion['blocking_issues'])
        self.assertEqual(feedback['value']['unverified'],opinion['unverified'])
        self.assertEqual(problem_context.read(state,{'pointer':feedback['read']})['value'],row['value'])
        supplied['latest_tool_result']={'capability':'source.read','result':{'content':'Exact new input\n'}}
        value=gen.direction_packet(state,supplied)
        self.assertEqual(value['latest_tool_result'],supplied['latest_tool_result'])
        self.assertEqual(value['work_focus']['work_assessment']['delivery'],'UNREAD_PREVIOUS_WORK_OPINION')
        self.assertEqual(state,before)

    def test_work_review_receives_cumulative_related_edits_without_foreign_paths_or_effects(self):
        import test_problem_work_review_r16_9_50 as f
        h=f.WorkReviewTests('runTest');self.addCleanup(h.doCleanups)
        state,work,attempt,_=h.fixture()
        work=deepcopy(work);work['paths']=['a.py','b.py']
        edits=[{'path':'a.py','edits':[{'old_text':'before A','new_text':'after A'}]},
            {'path':'b.py','edits':[{'old_text':'before B','new_text':'after B'}]},
            {'path':'foreign.py','edits':[{'old_text':'x','new_text':'y'}]}]
        state['source_workflow']['original_delta']=deepcopy(edits);before=deepcopy(state)
        value=reviews.packet(state,work,attempt,{'files':[{'path':'b.py','content':'current B'}]})
        self.assertEqual(value['current_candidate_edits'],edits[:2])
        self.assertEqual(value['selected_source'],[{'path':'b.py','content':'current B',
            'basis':'CAPTURED_INPUT_BEFORE_THIS_WORKER;NOT_CURRENT_CANDIDATE'}])
        self.assertEqual(value['proposal_edits'],attempt['result'].get('proposal_edits',[]))
        self.assertEqual(state,before);self.assertNotIn('last_review',state)
        self.assertFalse(agenda.closure(state)['ready'])

    def test_repeated_receipts_have_an_exact_inverse_and_keep_distinct_observation_addresses(self):
        from lion_studio import problem_review
        state,data=self.review_input();indexed=problem_review.indexed_receipt_packet(state,data)
        before=deepcopy(indexed);owner_before=deepcopy(state)
        value=problem_review.shared_receipt_packet(indexed)
        self.assertEqual(value['behavior'][1]['behavior_ref'],0)
        self.assertEqual(value['behavior'][1]['full_receipt_read'],indexed['behavior'][1]['full_receipt_read'])
        self.assertNotEqual(value['behavior'][1]['full_receipt_read'],value['behavior'][0]['full_receipt_read'])
        self.assertEqual(problem_review.expand_shared_receipt_packet(value),indexed)
        self.assertEqual(indexed,before);self.assertEqual(state,owner_before)
        for key in ('candidate_changes','source_context','goal','frozen_criteria'):
            self.assertEqual(value[key],indexed[key])

    def test_final_review_with_repeated_samples_is_admitted_without_model_or_source_effect(self):
        from lion_studio import problem_review
        from lion_studio.problem_solving import saas_preflight
        import test_problem_loop_r16_9_24 as f
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        _,data=self.review_input()
        third=deepcopy(data['behavior'][1]);third['full_receipt_read']='/observations/observation:'+'7'*64+'/result'
        original=third['behavior']['cases'][0]['case'];replacement=original+'-another'
        for row in third['behavior']['cases']:row['case']=replacement
        for row in third['behavior']['specification']['cases']:row['id']=replacement
        data['behavior'].append(third)
        run=service.prepare({'id':'repeated-actual-sample-shape','description':data['goal'],
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'review_provider':'SAAS','budget':{'max_steps':24,'max_model_calls':64}})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        run['publication_candidate']={'artifact_digest':data['candidate_digest']};before=deepcopy(run)
        call=service._new_call(run,purpose='REVIEW',provider='SAAS',role='Krytyk kandydata',
            instruction=problem_review.COMPACT_SAAS_INSTRUCTION,data=data,max_tokens=2048)
        self.assertNotIn('admission_failure',call)
        literal=prompt_data(call['prompt'])
        expanded=problem_review.expand_shared_receipt_packet(literal)
        indexed=problem_review.indexed_receipt_packet(run,data)
        if any('behavior_ref' in r for r in literal['behavior']):
            self.assertEqual(expanded['behavior'],indexed['behavior'])
        else:
            for projected,original in zip(expanded['behavior'],data['behavior']):
                for key in ('cases','specification','status','policy'):
                    self.assertEqual(projected['behavior'][key],original['behavior'][key])
        self.assertEqual(expanded['candidate_changes'],data['candidate_changes'])
        self.assertLessEqual(saas_preflight(run,call)['characters'],7000)
        self.assertEqual(run['budget'],before['budget']);self.assertEqual(run['deadline_unix'],before['deadline_unix'])
        self.assertEqual(run['step'],before['step']);self.assertEqual(models.calls,[])
        self.assertEqual(run['source_effect'],'NONE');self.assertNotIn('last_review',run)

    def test_different_inputs_outcomes_predicates_scopes_and_unbound_receipts_are_never_shared(self):
        from lion_studio import problem_review
        for mode in ('input','outcome','predicate','scope','status','unbound'):
            state,data=self.review_input();data=problem_review.indexed_receipt_packet(state,data)
            entry=data['behavior'][1];proof=entry['behavior']
            if mode=='input':proof['specification']['cases'][0]['args']=[999]
            elif mode=='outcome':proof['cases'][0]['observed']=999
            elif mode=='predicate':proof['cases'][0]['predicate']['value']=999
            elif mode=='scope':proof['qualification']='A different observed scope'
            elif mode=='status':proof['status']='FAIL';proof['cases'][0]['status']='FAIL'
            else:entry['artifact_digest']='0'*64
            before=deepcopy(data)
            with self.subTest(mode=mode):
                projected=problem_review.shared_receipt_packet(data)
                self.assertFalse(any('behavior_ref' in row for row in projected['behavior']))
                self.assertEqual(problem_review.expand_shared_receipt_packet(projected),data)
                self.assertEqual(data,before)

    def test_one_suggested_repair_keeps_other_unblocked_work_selectable(self):
        from lion_studio import problem_worker
        import test_problem_generation_r16_9_50 as f
        h=f.GenerationFrontierTests('runTest');self.addCleanup(h.doCleanups)
        _,state,tools=h.state()
        # Work A had an assessed proposal; a later binding failure now makes
        # it the suggested repair. B is still a distinct unattempted duty.
        kernel.observe(state,h.operation(state,'a'),{'status':'FAILED','reason':'Exact input changed'},
            observer='deterministic:worker_patch_binding')
        focused=gen.focus(state);self.assertEqual(focused['work']['id'],'a')
        before=deepcopy(state)
        service=object.__new__(ProblemSolving)
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='LOCAL',instruction='',
            data={'goal':state['goal'],'focus_ids':['root'],'source_workspace':{'artifact_id':'code'}})
        self.assertEqual({row['obligation_id'] for row in data['source_work_bindings']},{'a','b'})
        self.assertEqual(data['work_focus']['work']['id'],'a')
        self.assertEqual([row['id'] for row in data['other_work_choices']],['b'])
        from lion_studio.problem_tools import action_response_schema
        schema=problem_worker.constrain_selection_grammar(action_response_schema(worker_code=True,
            allowed_ids=['source.worker']),data)
        choices=schema['properties']['operation']['oneOf']
        by_work={row['properties']['arguments']['properties']['obligation_id']['enum'][0]:
            row['properties']['arguments']['properties']['sources']['items']['oneOf'] for row in choices}
        self.assertIn('b',by_work)
        self.assertEqual({p for row in by_work['b'] for p in row['properties']['path']['enum']},{'b.py'})
        with self.assertRaisesRegex(ValueError,'WORK_SCOPE'):
            problem_worker.work_scope(state,{'capability':'source.worker','arguments':{
                'artifact_id':'code','obligation_id':'b','sources':[{'path':'a.py','selection':'CURRENT_FILE'}]}})
        self.assertEqual(state,before);self.assertFalse(agenda.closure(state)['ready'])

    def test_work_critic_receives_sibling_responsibilities_without_shared_acceptance(self):
        import test_problem_work_review_r16_9_50 as f
        h=f.WorkReviewTests('runTest');self.addCleanup(h.doCleanups)
        state,work,attempt,tools=h.fixture();before=deepcopy(state)
        packet=reviews.packet(state,work,attempt,{'files':[]})
        expected=[{key:row[key] for key in ('id','description','paths')}
            for row in state['goal_agenda']['obligations'] if row['kind']=='IMPLEMENTATION'
            and row.get('paths') and row['id']!=work['id']]
        self.assertEqual(packet['other_declared_work'],expected)
        self.assertEqual(packet['work'],work);self.assertEqual(packet['goal'],state['goal'])
        self.assertEqual(state,before);self.assertIsNone(reviews.assessment(state,work,attempt))
        self.assertFalse(agenda.closure(state)['ready'])

    def intake_state(self):
        import test_problem_source_affordances_r16_9_30 as f
        h=f.InitialSourceAffordanceTests('runTest');self.addCleanup(h.doCleanups)
        state=h.state('component.js');state['coordination_policy']=gen.POLICY
        state['planning_review_policy']='MODEL_PLAN_REVIEW_V1'
        return h,state

    def intake_packet(self,state):
        from lion_studio.problem_intake import packet
        return packet(state,{'goal':state['goal'],'input_context':state['context'],'budget_remaining':{}},'LOCAL')

    def test_selected_text_must_be_observed_before_planning_but_one_window_is_enough(self):
        h,state=self.intake_state();before=deepcopy(state)
        data=self.intake_packet(state)
        self.assertNotIn('goal.plan',data['allowed_action_ids'])
        self.assertIn('source.read',data['allowed_action_ids']);self.assertIn('intake_prerequisite',data)
        self.assertNotIn('goal.plan',data['capability_registration']['current_role_allowed_ids'])
        self.assertEqual(state,before)
        h.page(state,'component.js','const value=1;\n'+'// More source\n'*1000,{'limit':30})
        raw=state['observations'].pop()
        kernel.observe(state,raw['operation'],raw['result'],observer='deterministic:source.read')
        self.assertFalse(state['observations'][-1]['result']['file_complete'])
        self.assertIn('goal.plan',self.intake_packet(state)['allowed_action_ids'])
        self.assertFalse(agenda.closure(state)['ready'])

    def test_listing_hash_model_claim_and_stale_content_are_not_current_source_acquisitions(self):
        h,state=self.intake_state()
        state['source_pins']['component.js']='a'*64
        kernel.observe(state,{'capability':'source.discover','arguments':{}},
            {'status':'OBSERVED','items':[{'path':'component.js','sha256':'a'*64}]},observer='deterministic:source.discover')
        self.assertTrue(gen.source_inspection_required(state))
        h.page(state,'component.js','const value=1;')
        state['observations'][-1].update(observer='model:LOCAL',epistemic_class='INFER')
        self.assertTrue(gen.source_inspection_required(state))
        state['observations'][-1].update(observer='deterministic:source.read',epistemic_class='OBS')
        state['source_pins']['component.js']='f'*64
        self.assertTrue(gen.source_inspection_required(state))

    def test_absent_sources_data_only_and_earlier_programs_are_not_forced_to_read_nonexistent_code(self):
        _,state=self.intake_state()
        kernel.observe(state,{'capability':'source.read','arguments':{'path':'component.js'}},
            {'status':'MISSING_INPUT','path':'component.js'},observer='deterministic:source.read')
        self.assertFalse(gen.source_inspection_required(state))
        state['observations']=[];state['context']['source_index']=[]
        self.assertFalse(gen.source_inspection_required(state))
        state['context']['source_index']=[{'path':'component.js'}];state.pop('coordination_policy')
        self.assertFalse(gen.source_inspection_required(state))

    def test_every_saas_intake_projection_exposes_the_current_phase_interface(self):
        from lion_studio.problem_intake import packet
        h,state=self.intake_state();before=deepcopy(state)
        supplied={'goal':state['goal'],'input_context':state['context'],'budget_remaining':{}}
        for level in range(9):
            with self.subTest(phase='READ_SELECTED_SOURCE',level=level):
                data=packet(state,supplied,'SAAS',level)
                self.assertIn('source.read',data['interfaces'])
                self.assertNotIn('goal.plan',data['interfaces'])
                self.assertNotIn('goal.plan',data['capability_registration']['current_role_allowed_ids'])
                self.assertEqual(data['selected_sources'],[{'path':'component.js'}])
                self.assertEqual(data['goal'],state['goal'])
                self.assertEqual(data['reference_frame']['criteria'],state['criteria'])
                self.assertEqual(state,before)
        h.page(state,'component.js','const value=1;\\n'+'// Retained literal source\\n'*40,{'limit':100})
        raw=state['observations'].pop()
        kernel.observe(state,raw['operation'],raw['result'],observer='deterministic:source.read')
        before=deepcopy(state)
        for level in range(9):
            with self.subTest(phase='PLAN_FROM_OBSERVED_INPUT',level=level):
                data=packet(state,supplied,'SAAS',level)
                self.assertIn('goal.plan',data['interfaces'])
                self.assertNotIn('intake_prerequisite',data)
                self.assertEqual(data['latest_tool_result']['result']['content'],raw['result']['content'])
                self.assertEqual(data['goal'],state['goal']);self.assertEqual(state,before)

    def test_selected_three_file_intake_admits_saas_source_inspection_without_model_send(self):
        import test_problem_final_prompt_budget_r16_9_32 as f
        h=f.FinalPromptBudgetTests('runTest');self.addCleanup(h.doCleanups)
        _,service,models,prior=h.start()
        run=service.prepare({'id':'generation-selected-source-saas-intake','description':prior['goal'],
            'ref':'ui:scene.controls','context':prior['context']['operator_context'],
            'coordinator':'SAAS','review_provider':'SAAS','coordination_policy':gen.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'budget':{'max_steps':24,'max_model_calls':64}})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        for number in range(3):
            kernel.observe(run,{'capability':'source.discover','arguments':{'path':'src/lion_studio/web'}},
                {'status':'OBSERVED','path':'src/lion_studio/web','offset':0,'limit':50,'total':3,
                    'items':[{'path':row['path'],'kind':'FILE','readonly':True}
                        for row in run['context']['source_index']]},observer='deterministic:source.discover')
        service._save(run)
        call=service._prepare_call(run)
        self.assertNotIn('admission_failure',call);self.assertEqual(call['provider'],'SAAS')
        data=prompt_data(call['prompt'])
        self.assertIn('source.read',data['interfaces'])
        self.assertNotIn('goal.plan',data['capability_registration']['current_role_allowed_ids'])
        self.assertEqual(data['goal'],run['goal'])
        self.assertLessEqual(call['transport_preflight']['characters'],call['transport_preflight']['limit'])
        self.assertEqual(data['input_context']['operator_context'],run['context']['operator_context'])
        self.assertEqual(models.calls,[]);self.assertEqual(run['source_effect'],'NONE')

    def rejected_model_report(self, *, frozen=False):
        from lion_studio.problem_tools import catalog
        state=kernel.create('reclassified-model-report','Create the requested source and verify it.',
            {'operator_context':{}},catalog(),criteria=([{'id':'must-report','description':'Deliver the requested report',
                'check':{'path':'/model-report/value/status','predicate':{'op':'equals','value':'PASS'}}}] if frozen else []))
        state.update(acceptance_policy=agenda.POLICY,coordination_policy=gen.POLICY,
            planning_review_policy='MODEL_PLAN_REVIEW_V1',source_effect='NONE')
        agenda.plan(state,{'obligations':[
            {'id':'code-work','kind':'IMPLEMENTATION','artifact_id':'code','description':'Create module','paths':['module.py']},
            {'id':'code-proof','kind':'EVIDENCE','artifact_id':'code','description':'Observe module behavior','depends_on':['code-work']},
            {'id':'ghost-work','kind':'IMPLEMENTATION','artifact_id':'model-report','description':'Run the source tests as a report output'},
            {'id':'ghost-proof','kind':'EVIDENCE','artifact_id':'model-report','description':'Observe the test report','depends_on':['ghost-work']}]})
        state['model_plan_reviews']={state['goal_agenda']['plan_digest']:{
            'plan_digest':state['goal_agenda']['plan_digest'],'verdict':'REVISE',
            'assessment':'Testing source is EVIDENCE on the source candidate, not a separately requested DATA output.',
            'epistemic_class':'INFER','authority_effect':'NONE','execution_effect':'NONE'}}
        replacement=deepcopy(state['goal_agenda']['obligations'][1]);replacement['description']='Observe actual candidate tests before publication'
        args={'reason':'Reclassify the unmaterialized model-only test report into source evidence; preserve the requested source.',
            'obligations':[replacement], 'supersedes':[
                {'id':'ghost-work','replaced_by':['code-proof']}, {'id':'ghost-proof','replaced_by':['code-proof']}]}
        return state,args

    def test_rejected_unmaterialized_model_report_can_be_reclassified_with_full_history_and_fresh_review(self):
        from lion_studio.problem_solving import model_plan_review_required
        state,args=self.rejected_model_report();before=deepcopy(state)
        result=agenda.revise(state,args)
        self.assertEqual(result['status'],'PLAN_REVISED')
        self.assertEqual({row['id'] for row in state['goal_agenda']['obligations']},{'code-work','code-proof'})
        history=state['goal_agenda']['revision_history'][-1]
        self.assertEqual(history['superseded_rows'],before['goal_agenda']['obligations'][2:])
        self.assertEqual(history['reason'],args['reason'])
        self.assertTrue(model_plan_review_required(state));self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(state['goal'],before['goal']);self.assertEqual(state['criteria'],before['criteria'])
        self.assertEqual(state['artifacts'],{});self.assertEqual(state['source_effect'],'NONE')
        self.assertFalse(state.get('goal_verified',False))

    def test_reclassification_cannot_drop_frozen_materialized_partial_or_legacy_results(self):
        for mode in ('frozen','materialized','partial','legacy','operator_identity','not_evidence'):
            state,args=self.rejected_model_report(frozen=mode=='frozen')
            if mode=='materialized':state['artifacts']['model-report']={'kind':'DATA_RESULT','value':{'status':'pending'}}
            elif mode=='partial':args['supersedes'].pop()
            elif mode=='legacy':state.pop('coordination_policy')
            elif mode=='operator_identity':state['context']['operator_context']['artifact_id']='model-report'
            elif mode=='not_evidence':
                args['obligations']=[deepcopy(state['goal_agenda']['obligations'][0])]
                for row in args['supersedes']:row['replaced_by']=['code-work']
            before=deepcopy(state)
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,'RESULT_SCOPE'):
                agenda.revise(state,args)
            self.assertEqual(state,before)

    def review_input(self):
        from lion_studio import problem_review
        candidate=digest('candidate bytes');rows=[]
        for number in range(2):
            identity='plan:'+('a'*32)+':evidence:'+str(number)
            rows.append({'status':'PASS','artifact_id':'new-module','artifact_digest':candidate,
                'full_receipt_read':'/observations/observation:'+str(number)*64+'/result',
                'behavior':{'status':'PASS','policy':'BOUNDED_PYTHON_FUNCTION_BEHAVIOR_V1',
                    'candidate_digest':'b'*64,'source_pins_digest':'c'*64,
                    'provider_digest':'d'*64,'scenario_digest':str(number)*64,
                    'qualification':'BOUNDED_PURE_FUNCTION_SUBSET_SAMPLE_OBSERVATIONS;NOT_WHOLE_PYTHON_PROJECT_OR_GENERAL_GOAL_PROOF',
                    'cases':[{'case':identity,'sample_index':i,'observed':n*3,
                        'predicate':{'op':'equals','value':n*3},'status':'PASS'} for i,n in enumerate((2,0,-3))],
                    'specification':{'path':'util/scale.py','function':'triple',
                        'cases':[{'id':identity,'args':[n],'predicate':{'op':'equals','value':n*3}} for n in (2,0,-3)]}}})
        state={'criteria':[],'publication_candidate':{'artifact_digest':candidate}}
        data={'goal':'Create a new module with a public triple(value) returning value * 3; preserve all existing files.',
            'candidate_digest':candidate,'checks':[{'path':'util/scale.py','checker':'PYTHON_AST','operation':'CREATE'}],
            'candidate_changes':[{'path':'util/scale.py','before_sha256':None,'after_sha256':'e'*64,
                'edits':[{'offset':0,'old_text':'','new_text':'def triple(value):\n    return value * 3\n'}]}],
            'behavior':rows,'criteria_status':[],
            'source_context':[{'content':'# Original project\n','qualification':'EXACT_SELECTED_SOURCE'}],
            'input_context':{'selection':'ui:qa.new-module','operator_context':{
                'project_id':'qa-project:'+'f'*32,'instance_ref':'ui-instance:'+'f'*32,
                'session_id':'ui-session:'+'a'*36,'project_revision':1,'selection_semantics':'POINTED_OBJECT'},
                'source_index':[{'path':'README.md','sha256':'f'*64,'bytes':53}],
                'subject':{'context_digest':'f'*64,'core':{'identity':'ui:qa.new-module','name':'new-module',
                    'currentness':'CURRENT_SOURCE_SNAPSHOT','execution':'UNKNOWN','kind':'UI_COMPONENT'},
                    'coverage':{'runtime_attested':False,'scope':'ISOLATED_OWNER_SOURCE_SNAPSHOT','source_files':1},
                    'ref':{'digest':'f'*64,'id':'ui:qa.new-module','kind':'UI_COMPONENT','revision':1}}}}
        return state,problem_review.compact_source_packet(state,data)

    def test_final_review_indexes_bindings_but_keeps_every_literal_case_and_input(self):
        from lion_studio import problem_review
        state,data=self.review_input();before=deepcopy(data);owner_before=deepcopy(state)
        value=problem_review.indexed_receipt_packet(state,data)
        for key in ('goal','candidate_changes','candidate_digest','source_context','frozen_criteria','criteria_status'):
            self.assertEqual(value[key],data[key])
        self.assertEqual(value['input_context']['operator_context'],data['input_context']['operator_context'])
        self.assertEqual(value['input_context']['selection'],data['input_context']['selection'])
        self.assertEqual(value['input_context']['metadata_read'],'/input_context')
        self.assertEqual(len(value['behavior']),len(data['behavior']))
        for projected,original in zip(value['behavior'],data['behavior']):
            for key in ('cases','specification','status','policy'):
                self.assertEqual(projected['behavior'][key],original['behavior'][key])
            self.assertEqual(projected['full_receipt_read'],original['full_receipt_read'])
            self.assertEqual(value['behavior_qualifications'][projected['behavior']['policy']],original['behavior']['qualification'])
        self.assertEqual(data,before);self.assertEqual(state,owner_before)
        self.assertFalse({'verdict','blocking_issues','unverified'}&set(value))

    def test_mismatched_receipt_is_never_presented_as_current_candidate_metadata(self):
        from lion_studio import problem_review
        state,data=self.review_input();data['behavior'][0]['artifact_digest']='0'*64
        original=deepcopy(data['behavior'][0]);value=problem_review.indexed_receipt_packet(state,data)
        self.assertEqual(value['behavior'][0],original)
        self.assertEqual(value['behavior'][0]['behavior']['scenario_digest'],original['behavior']['scenario_digest'])

    def test_distinct_qualifications_for_one_policy_are_not_combined(self):
        from lion_studio import problem_review
        state,data=self.review_input();data['behavior'][0]['behavior']['qualification']='A narrower observed scope'
        value=problem_review.indexed_receipt_packet(state,data)
        self.assertNotIn('behavior_qualifications',value)
        self.assertEqual([r['behavior']['qualification'] for r in value['behavior']],
                         [r['behavior']['qualification'] for r in data['behavior']])

    def admit_review(self, *, legacy=False, large_literal=False):
        import test_problem_loop_r16_9_24 as f
        from lion_studio import problem_review
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        _,data=self.review_input()
        body={'id':'new-generation-review-budget','description':data['goal'],
            'review_provider':'SAAS','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'budget':{'max_steps':24,'max_model_calls':64}}
        if not legacy:body['coordination_policy']=gen.POLICY
        run=service.prepare(body)['run'];run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        run['publication_candidate']={'artifact_digest':data['candidate_digest']}
        if large_literal:data['source_context'][0]['content']='Exact selected source\n'*1200
        before=deepcopy(run)
        call=service._new_call(run,purpose='REVIEW',provider='SAAS',role='Krytyk kandydata',
            instruction=problem_review.COMPACT_SAAS_INSTRUCTION,data=data,max_tokens=2048)
        return models,run,before,call,data

    def test_complete_final_review_fits_real_hub_without_changing_provider_or_budget(self):
        from lion_studio.problem_solving import saas_preflight
        models,run,before,call,data=self.admit_review()
        self.assertNotIn('admission_failure',call)
        self.assertEqual(call['provider'],'SAAS');self.assertEqual(call['purpose'],'REVIEW')
        self.assertLessEqual(saas_preflight(run,call)['characters'],7000)
        literal=prompt_data(call['prompt'])
        self.assertEqual(literal['goal'],run['goal']);self.assertEqual(literal['candidate_changes'],data['candidate_changes'])
        self.assertEqual(literal['source_context'],data['source_context'])
        self.assertEqual(literal['input_context']['operator_context'],data['input_context']['operator_context'])
        self.assertEqual(run['budget'],before['budget']);self.assertEqual(run['deadline_unix'],before['deadline_unix'])
        self.assertEqual(run['step'],before['step']);self.assertEqual(run['review_provider'],'SAAS')
        self.assertEqual(models.calls,[]);self.assertEqual(run['source_effect'],'NONE')
        self.assertNotIn('last_review',run)

    def test_literal_overflow_remains_zero_send_refusal_without_source_clipping(self):
        models,run,before,call,data=self.admit_review(large_literal=True)
        self.assertEqual(call['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(call['admission_failure']['provider'],'SAAS')
        self.assertEqual(models.calls,[]);self.assertEqual(run['model_calls'],before['model_calls'])
        self.assertEqual(run['budget'],before['budget']);self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual(data['source_context'][0]['content'],'Exact selected source\n'*1200)

    def test_old_program_retains_its_prior_final_review_admission(self):
        models,run,before,call,_=self.admit_review(legacy=True)
        self.assertEqual(call['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(models.calls,[]);self.assertEqual(run['model_calls'],before['model_calls'])

    def range_handoff(self):
        import test_problem_collaboration_r16_9_27 as fixtures
        helper=fixtures.CollaborationTests('runTest');self.addCleanup(helper.doCleanups)
        content='function tick(){ return 1; }\n'+'// retained source line\n'*700
        fixture,state,tools=helper.source({'component.js':content,'theme.css':'.box{width:100px}\n'})
        state.update(acceptance_policy=agenda.POLICY,planning_review_policy='MODEL_PLAN_REVIEW_V1',
            coordination_policy=gen.POLICY)
        agenda.plan(state,{'obligations':[
            {'id':'work','kind':'IMPLEMENTATION','artifact_id':'code','description':'Update the requested interaction',
                'paths':['component.js','theme.css']},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'code','description':'Observe the changed interaction'}]})
        for path in ['component.js','theme.css']:
            op={'capability':'source.read','arguments':{'path':path,'limit':1200}}
            kernel.observe(state,op,tools.run(state,op),observer='deterministic:source.read')
        return state,tools

    def test_saas_handoff_view_cannot_remove_local_worker_source_windows(self):
        from lion_studio import problem_recovery,problem_worker
        state,_=self.range_handoff();before=deepcopy(state)
        # This is the last SaaS representation that keeps paths as metadata
        # and current ranges behind an exact read address. No inference runs.
        supplied={'repair_frame':{'read':'/problem/recovery'},'focus_ids':['root'],
            'source_workspace':{'artifact_id':'code'},'goal':state['goal']}
        service=object.__new__(ProblemSolving)
        _,value,_=service._cognitive_input(state,purpose='REASON',provider='LOCAL',instruction='',data=supplied)
        frame=problem_recovery.frame(state)
        self.assertEqual(value['repair_frame']['pinned_ranges'],frame['pinned_ranges'])
        choices=problem_worker.selection_grammar(value)['oneOf']
        windows=[row for row in choices if 'selection' not in row['properties']]
        self.assertTrue(any(row['properties']['path']['enum']==['component.js'] for row in windows))
        complete=[row for row in choices if 'selection' in row['properties']]
        self.assertIn('theme.css',complete[0]['properties']['path']['enum'])
        self.assertNotIn('component.js',complete[0]['properties']['path']['enum'])
        self.assertEqual(state,before);self.assertEqual(value['goal'],state['goal'])
        self.assertEqual(value['reference_frame']['criteria'],state['criteria'])

    def test_focused_local_packet_restores_only_current_owner_coordinates(self):
        from lion_studio import problem_recovery,problem_worker
        state,_=self.range_handoff()
        supplied={'repair_frame':{'read':'/problem/recovery','pinned_ranges':[{
            'selection':{'path':'foreign.js','start_line':1,'end_line':999}}]},
            'worker_source_inventory':[{'path':'component.js','file_characters':20000},
                {'path':'theme.css','file_characters':18}]}
        value=gen.packet(state,supplied,'LOCAL',gen.focus(state))
        self.assertEqual(value['repair_frame']['pinned_ranges'],problem_recovery.frame(state)['pinned_ranges'])
        self.assertNotIn('foreign.js',str(problem_worker.selection_grammar(value)))
        state['source_pins']['component.js']='f'*64
        value=gen.packet(state,supplied,'LOCAL',gen.focus(state))
        self.assertFalse(any(row['selection']['path']=='component.js' for row in value['repair_frame']['pinned_ranges']))

    def test_earlier_program_handoff_does_not_gain_new_implicit_source_windows(self):
        state,_=self.range_handoff();state.pop('coordination_policy')
        service=object.__new__(ProblemSolving)
        _,value,_=service._cognitive_input(state,purpose='REASON',provider='LOCAL',instruction='',
            data={'repair_frame':{'read':'/problem/recovery'},'focus_ids':['root'],
                'source_workspace':{'artifact_id':'code'},'goal':state['goal']})
        self.assertNotIn('pinned_ranges',value['repair_frame'])

    def test_reading_rejected_plan_rows_does_not_discard_the_required_repair(self):
        import test_problem_plan_semantics_r16_9_35 as plans
        h=plans.PlanSemanticsTests('runTest');self.addCleanup(h.doCleanups)
        _,service,_,old=h.start()
        run=service.prepare({'id':'new-generation-repair-read','description':old['goal'],
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'review_provider':'LOCAL'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        agenda.plan(run,{'obligations':deepcopy(old['goal_agenda']['obligations'])})
        prior=deepcopy(h.negative(run));pin=run['goal_agenda']['plan_digest']
        operation={'capability':'context.read','arguments':{'pointer':'/problem/goal_agenda/obligations'}}
        kernel.observe(run,operation,service.tools.run(run,operation),observer='deterministic:context.read')
        service._save(run);call=service._prepare_call(run)
        self.assertEqual(call['purpose'],'PLAN_REPAIR')
        self.assertEqual(call['plan_revision_contract']['plan_digest'],pin)
        self.assertNotIn('goal.inspect',call['plan_review_contract']['allowed_capabilities'])
        self.assertEqual(prompt_data(call['prompt'])['previous_assessment']['assessment'],prior['assessment'])
        self.assertEqual(run['source_effect'],'NONE')

    def test_rejected_delivery_precedes_an_earlier_unattempted_sibling(self):
        import test_problem_generation_r16_9_50 as f
        h=f.GenerationFrontierTests('runTest');self.addCleanup(h.doCleanups)
        _,state,_=h.state();work=state['goal_agenda']['obligations'][1]
        attempt=kernel.observe(state,h.operation(state,'b'),{'status':'PROPOSED','needs':[],
            'changed_paths':['b.py']},observer='deterministic:worker_patch_binding')
        reviews.retain(state,reviews.binding(state,work,attempt),{
            'verdict':'REJECT','summary':'Delivery lacks the required behavior.',
            'findings':[],'blocking_issues':['Implement the missing state transition.'],'unverified':[]},
            call_id='controlled-assessment',provider='LOCAL')
        # The earlier row is pending too, but a concrete failed delivery is
        # the immediate experiment to repair, not an excuse to restart reads.
        state['source_workflow']['work_assessments'].clear()
        reviews.retain(state,reviews.binding(state,work,attempt),{
            'verdict':'REJECT','summary':'Delivery lacks the required behavior.',
            'findings':[],'blocking_issues':['Implement the missing state transition.'],'unverified':[]},
            call_id='controlled-assessment',provider='LOCAL')
        focused=gen.focus(state)
        self.assertEqual(focused['work']['id'],'b');self.assertEqual(focused['status'],'NEEDS_REPAIR')
        self.assertIn('state transition',focused['work_assessment']['value']['blocking_issues'][0])
        self.assertFalse(agenda.closure(state)['ready'])

    def test_local_work_packet_does_not_repeat_the_whole_project_inventory(self):
        import test_problem_generation_r16_9_50 as f
        h=f.GenerationFrontierTests('runTest');self.addCleanup(h.doCleanups)
        _,state,_=h.state();source='literal selected source\n'*20
        op={'capability':'source.read','arguments':{'path':'b.py'}}
        observed=kernel.observe(state,op,{'status':'OBSERVED','path':'b.py','content':source,
            'file_complete':True},observer='deterministic:source.read')
        supplied={'worker_source_inventory':[{'path':'b.py','file_characters':len(source)},
            *[{'path':f'elsewhere/{i}.py','file_characters':200000} for i in range(80)]],
            'operation_subjects':{'discovered_capability_ids':['source.worker'],
                'worker_artifact_ids':['code'],'artifact_value_types':{'/code':'object'}}}
        before=deepcopy(state);value=gen.packet(state,supplied,'LOCAL',gen.focus(state))
        self.assertEqual(value['worker_source_inventory'],supplied['worker_source_inventory'][:1])
        self.assertEqual(value['latest_tool_result']['result']['content'],source)
        self.assertEqual(value['operation_subjects']['worker_artifact_ids'],['code'])
        self.assertEqual(value['operation_subjects']['discovered_capability_ids'],['source.worker'])
        self.assertEqual(value['goal'],state['goal']);self.assertEqual(state,before)

    def broker(self,*,fail=False,delivered=True):
        current={'id':'same-call','state':'SEND_UNKNOWN','send_count':1,
            'canonical_request_id':'same-canonical-request','error':'Transport attempt is not the answer.'}
        result={**current,'state':'DELIVERED','response':'Exact observed answer'} if delivered else current
        read=Mock(side_effect=ValueError('unavailable')) if fail else Mock(return_value={'exchange':result})
        owner=SimpleNamespace(devices=SimpleNamespace(broker=SimpleNamespace(
            get=Mock(return_value=current),read_waiting=read)))
        return owner,read

    def test_uncertain_admitted_send_reads_the_exact_owner_without_new_execution(self):
        owner,read=self.broker();models=ProblemModels(owner)
        value=models.read({'coordination_policy':gen.POLICY},{'id':'same-call','provider':'SAAS','dispatch_started':True})
        read.assert_called_once_with('same-call','same-canonical-request')
        self.assertEqual(value['status'],'COMPLETED');self.assertEqual(value['answer'],'Exact observed answer')
        self.assertEqual(value['receipt']['canonical_request_id'],'same-canonical-request')

    def test_failed_or_incomplete_exact_read_never_becomes_a_fresh_send_or_a_false_answer(self):
        for fail in (True,False):
            owner,read=self.broker(fail=fail,delivered=False)
            value=ProblemModels(owner).read({'coordination_policy':gen.POLICY},
                {'id':'same-call','provider':'SAAS','dispatch_started':True})
            self.assertEqual(value['status'],'OUTCOME_UNKNOWN');self.assertNotIn('answer',value)
            self.assertEqual(value['receipt']['send_count'],1);read.assert_called_once()

    def test_old_program_and_unadmitted_request_do_not_gain_an_implicit_transport_action(self):
        for state,started in (({},True),({'coordination_policy':gen.POLICY},False)):
            owner,read=self.broker()
            value=ProblemModels(owner).read(state,{'id':'same-call','provider':'SAAS','dispatch_started':started})
            self.assertEqual(value['status'],'OUTCOME_UNKNOWN');read.assert_not_called()

    def test_owner_keeps_polling_only_the_same_uncertain_call_until_original_deadline(self):
        run={'state':'OUTCOME_UNKNOWN','coordination_policy':gen.POLICY,'active_call':'same-call',
            'calls':[{'id':'same-call','provider':'SAAS','dispatch_started':True}]}
        terminal={**run,'state':'TIMED_OUT'}
        service=object.__new__(ProblemSolving);service.stop_event=Event();service.jobs={'mission'}
        from threading import RLock
        service.o=SimpleNamespace(lock=RLock())
        service.advance=Mock(side_effect=[{'run':run},{'run':terminal}])
        with patch.object(service.stop_event,'wait',return_value=False):service._work('mission')
        self.assertEqual(service.advance.call_count,2)
        self.assertEqual(service.advance.call_args_list[1].kwargs,{'readback_only':True})
        self.assertFalse(service.jobs);self.assertEqual(len(run['calls']),1)

    def test_generation_subject_exposes_its_actual_ui_worker_and_control_sources(self):
        from lion_studio.self_model import SelfModel,load_component_catalog
        from lion_studio.artifact_registry import ArtifactRegistry
        root=Path(__file__).resolve().parents[1];catalog=load_component_catalog()
        self.assertEqual(len(catalog['items']),195)
        self.assertTrue({'ui:backend.generation','ui:backend.mission-history',
            'ui:backend.generation.result','ui:backend.artifact-picker',
            'ui:studio.environment','ui:studio.focus-tools',
            'ui:scene.annotations','ui:scene.compass','ui:scene.legend-catalog','ui:scene.context'} <=
            {row['component_id'] for row in catalog['items']})
        with TemporaryDirectory() as temp:
            workspace=Path(temp);model=SelfModel(workspace,root,ArtifactRegistry(workspace))
            subject=model.subject('ui:backend.function')
        sources={row['path']:row for row in subject['sources']}
        for name in ('web/problem-solving.js','problem_solving.py','problem_generation.py',
                'problem_worker.py','problem_work_review.py','web/studio-theme.css','web/workspace-shell.js'):
            self.assertEqual(sources['src/lion_studio/'+name]['status'],'SOURCE_SNAPSHOT')
        self.assertFalse(subject['coverage']['runtime_attested'])


class WorkerInputDeliveryTests(unittest.TestCase):
    def fixture(self,needs=None,delivered='a.py'):
        import test_problem_generation_r16_9_50 as f
        from lion_studio import problem_worker as worker
        h=f.GenerationFrontierTests('runTest');self.addCleanup(h.doCleanups)
        fixture,state,tools=h.state()
        work=next(row for row in state['goal_agenda']['obligations'] if row['id']=='b')
        work['paths']=['a.py','b.py']
        operation={'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':'b',
            'task':'Bound subtask','completion':'CONTINUE','provider':'LOCAL',
            'sources':[{'path':delivered,'selection':'CURRENT_FILE'}]},'work_obligation_digest':digest(work)}
        captured=worker.capture(state,operation,tools.source)
        state.setdefault('calls',[]).append({'id':'need-reporting-call','purpose':'SOURCE_WORKER','provider':'LOCAL',
            'worker_binding':captured})
        result={'status':'NO_CHANGES_PROPOSED','needs':needs if needs is not None else ['b.py']}
        kernel.observe(state,operation,result,observer='deterministic:worker_patch_binding')
        worker.retain_input_need(state,operation,result,'need-reporting-call')
        return fixture,state,tools,operation

    def test_cached_but_undelivered_input_can_reach_the_next_worker_without_another_acquisition(self):
        from lion_studio import problem_worker as worker
        _,state,tools,old=self.fixture();before=deepcopy(state)
        self.assertEqual(worker.delivery_paths(state,'b'),['b.py'])
        incoming=deepcopy(old);incoming['arguments']['sources']=[{'path':'b.py','selection':'CURRENT_FILE'}]
        captured=worker.capture(state,incoming,tools.source)
        self.assertEqual(captured['files'][0]['content'],'OTHER=2\n')
        self.assertEqual(state,before,'Capture must not fabricate a new acquisition or clear the need')
        self.assertIsNotNone(worker.input_need(state,'b'))
        self.assertEqual(gen.focus(state)['status'],'NEEDS_INPUT')
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_rewording_or_unrelated_patch_cannot_repeat_the_old_worker_input(self):
        from lion_studio import problem_worker as worker
        _,state,tools,old=self.fixture()
        state['artifacts']['code']['value']['changes'][0]['content']='VALUE=999\n'
        retry=deepcopy(old);retry['arguments']['task']='A different wording of the same task'
        with patch.object(tools.source,'read',wraps=tools.source.read) as read:
            with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
                worker.capture(state,retry,tools.source)
            read.assert_not_called()
        self.assertEqual(worker.delivery_paths(state,'b'),['b.py'])

    def test_whole_file_delivery_or_legacy_opaque_need_keeps_the_existing_acquisition_gate(self):
        from lion_studio import problem_worker as worker
        for needs,delivered in ((['b.py'],'b.py'),(['Need more of b.py'],'a.py')):
            _,state,tools,old=self.fixture(needs=needs,delivered=delivered)
            if needs[0].startswith('Need '):
                state['source_workflow']['input_needs']['b']['delivery_policy']='RECIPIENT_INPUT_PATHS_V1'
            with self.subTest(needs=needs):
                self.assertEqual(worker.delivery_paths(state,'b'),[])
                retry=deepcopy(old);retry['arguments']['sources']=[{'path':'b.py','selection':'CURRENT_FILE'}]
                with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
                    worker.capture(state,retry,tools.source)
                self.assertIsNotNone(worker.input_need(state,'b'))

    def test_foreign_or_legacy_metadata_cannot_create_a_delivery_exception(self):
        from lion_studio import problem_worker as worker
        for mutation in ('foreign_binding','legacy'):
            _,state,tools,old=self.fixture()
            if mutation=='foreign_binding':
                state['calls'][-1]['worker_binding']['operation_digest']='f'*64
                worker.retain_input_need(state,old,{'needs':['b.py']},'need-reporting-call')
            else:
                state.pop('coordination_policy')
                worker.retain_input_need(state,old,{'needs':['b.py']},'need-reporting-call')
            with self.subTest(mutation=mutation):
                self.assertEqual(worker.delivery_paths(state,'b'),[])
                retry=deepcopy(old);retry['arguments']['sources']=[{'path':'b.py','selection':'CURRENT_FILE'}]
                with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
                    worker.capture(state,retry,tools.source)

    def test_delivery_preserves_work_scope_currentness_and_companion_context(self):
        from lion_studio import problem_worker as worker
        _,state,tools,old=self.fixture()
        incoming=deepcopy(old);incoming['arguments']['sources']=[
            {'path':'b.py','selection':'CURRENT_FILE'},{'path':'a.py','selection':'CURRENT_FILE'}]
        captured=worker.capture(state,incoming,tools.source)
        self.assertEqual([row['path'] for row in captured['files']],['b.py','a.py'])
        foreign=deepcopy(incoming);foreign['arguments']['sources'][0]['path']='outside.py'
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_WORK_SCOPE'):
            worker.capture(state,foreign,tools.source)
        current=tools.source.read('b.py')
        with patch.object(tools.source,'read',return_value={**current,'sha256':'f'*64}):
            with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_READ_AND_PIN_SOURCE_FIRST'):
                worker.capture(state,incoming,tools.source)
        self.assertIsNotNone(worker.input_need(state,'b'));self.assertEqual(state['source_effect'],'NONE')

    def test_both_model_views_offer_delivery_and_keep_the_original_work_and_batch_ceiling(self):
        from lion_studio import problem_worker as worker
        _,state,_,old=self.fixture()
        kernel.observe(state,deepcopy(old),{'status':'FAILED','reason':'PROBLEM_WORKER_DUPLICATE_PATH'},
            observer='deterministic:worker_patch_binding')
        before=deepcopy(state);focused=gen.focus(state)
        self.assertEqual(gen.source_batch_limit(state),4)
        for provider in ('LOCAL','SAAS'):
            value=gen.packet(state,{},provider,focused)
            self.assertIn('source.worker',value['allowed_action_ids'])
            self.assertEqual(value['input_delivery']['paths'],['b.py'])
            self.assertEqual(value['work_focus']['work']['description'],focused['work']['description'])
            if provider=='LOCAL':
                self.assertEqual(value['source_work_bindings'][0]['paths'],['a.py','b.py'])
                choices=worker.selection_grammar(value)['oneOf']
                self.assertEqual(choices[0]['properties']['path']['enum'][0],'b.py')
            else:
                self.assertEqual(value['source_selections'][0]['path'],'b.py')
                self.assertEqual(gen.direction_packet(state,value)['input_delivery'],value['input_delivery'])
        self.assertEqual(state,before);self.assertFalse(agenda.closure(state)['ready'])

    def test_reported_input_gap_returns_to_coordinator_before_automatic_candidate_diagnostics(self):
        from lion_studio.problem_solving import ProblemSolving
        _,state,_,_=self.fixture();state['coordinator']='LOCAL';state['reasoning_provider']='LOCAL'
        helper=GenerationControlTests('runTest');self.addCleanup(helper.doCleanups)
        service,_=helper.navigation_repair_fixture();observed=[]
        def verification(run,*,diagnostic=False):observed.append(diagnostic);return None
        with patch('lion_studio.problem_solving.model_plan_review_required',return_value=False),\
                patch.object(service,'_work_review_call',return_value=None),\
                patch.object(service,'_data_verification_call',return_value=None),\
                patch.object(service,'_verification_call',side_effect=verification),\
                patch.object(service,'_artifact_call',return_value=None),\
                patch.object(service,'_new_call',side_effect=lambda *a,**kw:{'purpose':kw['purpose'],'role':kw['role']}):
            call=service._prepare_call(state)
        self.assertEqual(observed,[False]);self.assertEqual(call['purpose'],'REASON')
        self.assertEqual(call['role'],'Koordynator problemu');self.assertEqual(state['source_effect'],'NONE')


class RevisionInputScopeTests(unittest.TestCase):
    def fixture(self):
        import test_problem_bound_plan_revision_r16_9_47 as f
        from lion_studio import problem_plan_revision as revision
        h=f.BoundPlanRevisionTests('runTest');self.addCleanup(h.doCleanups)
        _,service,_,state=h.state();state['coordination_policy']=gen.POLICY
        return h,service,state,revision

    def proposal(self,*,transitive=False):
        return {'reason':'Separate an input prerequisite from the retained product observation.',
            'changes':[{'row':'r0','set':{'description':'Construct the full requested result',
                **({'depends_on':['n0']} if transitive else {})}}],
            'additions':[{'row':'n0','kind':'SOURCE','description':'Read required existing input','target':'README.md'},
                {'row':'n1','kind':'EVIDENCE','description':'Observe the whole constructed result',
                 'artifact_id':'implementation','depends_on':['r0','r1']+([] if transitive else ['n0'])}],
            'supersedes':[{'row':'r2','replaced_by':['n0','n1']}]}

    def test_same_result_observation_may_explicitly_include_its_direct_or_transitive_input(self):
        import json
        for transitive in (False,True):
            _,_,state,revision=self.fixture();call={'plan_revision_contract':revision.bind(state)}
            before=deepcopy(state)
            operation,_=revision.compile_response(state,call,json.dumps(self.proposal(transitive=transitive)))
            self.assertEqual(state,before)
            result=agenda.revise(state,operation['arguments'])
            self.assertEqual(result['status'],'PLAN_REVISED')
            self.assertEqual(state['goal'],before['goal']);self.assertEqual(state['criteria'],before['criteria'])
            self.assertIn('original:proof:0',state['goal_agenda']['superseded_obligations'])
            self.assertEqual(state['goal_agenda']['revision_history'][-1]['superseded_rows'],
                [before['goal_agenda']['obligations'][2]])
            self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')
            from lion_studio.problem_solving import model_plan_review_required
            self.assertTrue(model_plan_review_required(state))

    def test_input_is_never_a_substitute_for_product_scope_or_an_unrelated_dependency(self):
        import json
        for mutation in ('unrelated_input','input_only','other_product','cycle','legacy'):
            _,_,state,revision=self.fixture();proposal=self.proposal()
            if mutation=='unrelated_input':proposal['additions'][1]['depends_on']=['r0','r1']
            elif mutation=='input_only':proposal['supersedes'][0]['replaced_by']=['n0']
            elif mutation=='other_product':proposal['additions'][1]['artifact_id']='different-product'
            elif mutation=='cycle':proposal['additions'][0]['depends_on']=['n1']
            else:state.pop('coordination_policy')
            call={'plan_revision_contract':revision.bind(state)};before=deepcopy(state)
            with self.subTest(mutation=mutation),self.assertRaisesRegex(ValueError,
                    'CYCLE' if mutation=='cycle' else 'SUPERSESSION_RESULT_SCOPE'):
                revision.compile_response(state,call,json.dumps(proposal))
            self.assertEqual(state,before)

    def test_input_dependency_does_not_remove_a_frozen_evidence_requirement(self):
        helper,service,state,_=self.fixture()
        state['criteria']=[{'id':'frozen','description':'Observe the exact operator condition','check':{
            'path':'/implementation/value/changes','predicate':{'op':'length_equals','value':1}}}]
        state.pop('goal_agenda');state['model_plan_reviews']={}
        rows=[{'id':'work','kind':'IMPLEMENTATION','description':'Construct requested source',
            'artifact_id':'implementation','paths':['a.js']},
            {'id':'proof1','kind':'EVIDENCE','description':'Frozen proof','artifact_id':'implementation','criterion_ids':['frozen']},
            {'id':'proof2','kind':'EVIDENCE','description':'Observe candidate','artifact_id':'implementation'}]
        agenda.plan(state,{'obligations':rows});helper.negative(service,state)
        args={'reason':'Separate input while retaining the observation',
            'obligations':[{**rows[2],'depends_on':['work','input'],'check':{
                'path':'/implementation/value/changes','predicate':{'op':'length_equals','value':1}}}],
            'additions':[{'id':'input','kind':'SOURCE','description':'Read baseline input','target':'README.md'}],
            'supersedes':[{'id':'proof1','replaced_by':['input','proof2']}]}
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'SUPERSESSION_FROZEN_CRITERIA'):agenda.revise(state,args)
        self.assertEqual(state,before)
        args['obligations'][0]['criterion_ids']=['frozen'];agenda.revise(state,args)
        self.assertEqual(state['criteria'],before['criteria']);self.assertFalse(agenda.closure(state)['ready'])


class DeferralReviewTests(unittest.TestCase):
    """Controlled cognitive choices test owner routing, not live model quality."""
    def decision(self,capability,arguments):
        return {'focus':'root','reason':'Controlled proposal for this control-path test.',
            'operation':{'capability':capability,'arguments':deepcopy(arguments),'role':'Test role'}}

    def fixture(self,proposals,*,generation=True,acquired=True):
        import test_problem_loop_r16_9_24 as f
        helper=f.ProblemLoopTests('runTest');helper.setUp();self.addCleanup(helper.doCleanups)
        (helper.root/'component.js').write_text('const width = 1;\n',encoding='utf-8')
        helper.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:{'ref':ref,
            'sources':[{'path':'component.js'}]})
        models=f.Models(proposals);service=ProblemSolving(helper.owner,models=models,background=False)
        body={'id':'deferral-control','description':'Modify the selected component, preserving other behavior.',
            'ref':'file:component.js','context':{'operator_literal':'Retain this exact operator input.'},
            'criteria':[],'coordinator':'LOCAL','review_provider':'SAAS',
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'budget':{'max_steps':24,'max_model_calls':64}}
        if generation:body['coordination_policy']=gen.POLICY
        state=service.prepare(body)['run'];state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        if generation and acquired:
            # These cases exercise a later independently reviewed boundary.
            # Obtain a real owner page in fixture setup, rather than let an
            # unread-input stop stand in for an observed acquisition outcome.
            operation={'capability':'source.read','arguments':{'path':'component.js','limit':100}}
            result=service.tools.run(state,operation)
            kernel.observe(state,operation,result,observer='deterministic:source.read')
            service._save(state)
        return helper,service,models,state

    def test_unread_input_stop_is_rejected_then_actual_owner_read_still_executes(self):
        missing={'description':'Claimed unavailable without an owner read.'}
        helper,service,models,state=self.fixture([
            self.decision('problem.defer',{'reason':'Cannot determine implementation without reading sources.','missing':missing}),
            self.decision('source.read',{'path':'component.js','limit':100})],acquired=False)
        goal=state['goal'];budget=deepcopy(state['budget']);before=(helper.root/'component.js').read_bytes()
        state=service.advance(state['id'])['run']
        self.assertEqual(state['state'],'REASONING');self.assertIsNone(state['pending'])
        self.assertEqual(state['step'],1);self.assertEqual(state['model_calls'],1)
        self.assertNotIn('deferral_review',state)
        self.assertEqual(state['observations'][-1]['result']['reason'],'PROBLEM_ROLE_OPERATION_BLOCKED: problem.defer')
        self.assertEqual(state['source_pins'],{});self.assertFalse(state['goal_verified'])
        state=service.advance(state['id'])['run']
        self.assertEqual(state['pending']['capability'],'source.read')
        state=service.advance(state['id'])['run']
        self.assertEqual([c['provider']for c in models.calls],['LOCAL','LOCAL'])
        self.assertEqual(state['observations'][-1]['result']['content'],before.decode())
        self.assertEqual(state['step'],2);self.assertEqual(state['goal'],goal)
        self.assertEqual(state['budget'],budget);self.assertEqual(state['source_effect'],'NONE')
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual((helper.root/'component.js').read_bytes(),before)

    def test_peer_can_confirm_the_exact_same_deferral_without_retrying_an_effect(self):
        args={'reason':'An external instrument observation is missing.','missing':{'external_observation':'instrument sample'}}
        helper,service,models,state=self.fixture([self.decision('problem.defer',args),self.decision('problem.defer',args)])
        for _ in range(3):state=service.advance(state['id'])['run']
        self.assertEqual(state['state'],'DEFERRED');self.assertEqual(state['defer']['reason'],args['reason'])
        self.assertEqual(state['deferral_review']['status'],'CONFIRMED')
        self.assertEqual([c['provider'] for c in models.calls],['LOCAL','SAAS'])
        self.assertEqual(state['step'],2);self.assertEqual(state['model_calls'],2)
        self.assertFalse(any(o['result'].get('reason')=='PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE' for o in state['observations']))
        self.assertEqual(state['source_effect'],'NONE');self.assertFalse(state['goal_verified'])
        service.advance(state['id']);self.assertEqual(len(models.calls),2)

    def test_uncertain_review_is_read_exactly_and_never_replaced_by_another_call(self):
        args={'reason':'Need an input.','missing':{'input':'specific external value'}}
        helper,service,models,state=self.fixture([self.decision('problem.defer',args),
            {'status':'OUTCOME_UNKNOWN','reason':'Exact SaaS result not yet observed.'}])
        state=service.advance(state['id'])['run'];state=service.advance(state['id'])['run']
        self.assertEqual(state['state'],'OUTCOME_UNKNOWN');exact=state['active_call']
        state=service.advance(state['id'],readback_only=True)['run']
        self.assertEqual(len(models.calls),2);self.assertEqual(models.reads,[exact])
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(state['step'],1)

    def test_legacy_model_deferral_keeps_existing_path(self):
        args={'reason':'Missing external input.','missing':{'external':'value'}}
        _,service,models,state=self.fixture([self.decision('problem.defer',args)],generation=False)
        state=service.advance(state['id'])['run'];self.assertEqual(state['pending']['capability'],'problem.defer')
        state=service.advance(state['id'])['run'];self.assertEqual(state['state'],'DEFERRED')
        self.assertNotIn('deferral_review',state);self.assertEqual(len(models.calls),1)

    def test_changed_goal_pins_or_forged_peer_cannot_confirm_old_proposal(self):
        from lion_studio.problem_decision import deferral_review_control,reserve_with_deferral_review,decode
        from functools import partial
        args={'reason':'Need a specific input.','missing':{'external':'value'}}
        _,service,_,state=self.fixture([self.decision('problem.defer',args)])
        state=service.advance(state['id'])['run'];control=deferral_review_control(state)
        for field,value in (('goal','Another goal'),('source_pins',{'component.js':'a'*64})):
            changed=deepcopy(state);changed[field]=value
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):
                deferral_review_control(changed)
        stored={'id':'not-an-owner-call','purpose':'REASON','provider':'SAAS','status':'COMPLETED',
            'deferral_review_binding':control}
        result=reserve_with_deferral_review(state,self.decision('problem.defer',args),stored=stored,
            reserve=partial(kernel.reserve,decoder=decode))
        self.assertIsNone(result);self.assertIsNone(state['pending'])
        self.assertEqual(state['observations'][-1]['result']['reason'],'PROBLEM_DEFERRAL_REVIEW_CALL_CHANGED')
        self.assertEqual(state['deferral_review']['status'],'REQUIRES_REVIEW')
        self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')

    def test_second_perspective_does_not_raise_global_model_or_action_budgets(self):
        args={'reason':'Need external input.','missing':{'external':'value'}}
        _,service,models,state=self.fixture([self.decision('problem.defer',args)])
        state=service.advance(state['id'])['run'];budget=deepcopy(state['budget'])
        state['model_calls']=state['budget']['max_model_calls'];service._save(state)
        state=service.advance(state['id'])['run']
        self.assertEqual(state['state'],'DEFERRED');self.assertEqual(state['defer']['reason'],'MODEL_CALL_BUDGET_EXHAUSTED')
        self.assertEqual(state['budget'],budget);self.assertEqual(len(models.calls),1)
        self.assertEqual(state['source_effect'],'NONE')

    def test_pure_saas_capacity_refusal_does_not_send_or_return_review_to_same_proposer(self):
        args={'reason':'Need actual selected source.','missing':{'source':'component.js'}}
        _,service,models,state=self.fixture([self.decision('problem.defer',args)])
        state=service.advance(state['id'])['run'];budget=deepcopy(state['budget'])
        with patch('lion_studio.problem_solving.saas_preflight',return_value={
                'characters':7001,'limit':7000,'qualification':'PURE_CAPACITY_TEST;NO_SEND'}):
            state=service.advance(state['id'])['run']
        self.assertEqual(state['state'],'DEFERRED')
        self.assertEqual(state['defer']['reason'],'DEFERRAL_REVIEW_INPUT_BUDGET')
        self.assertEqual(len(models.calls),1);self.assertEqual(state['model_calls'],1)
        self.assertFalse(state.get('input_routing'));self.assertEqual(state['budget'],budget)
        self.assertEqual(state['deferral_review']['status'],'REQUIRES_REVIEW')
        self.assertEqual(state['source_effect'],'NONE')

    def test_no_review_is_started_past_the_original_action_budget(self):
        args={'reason':'Need input.','missing':{'external':'value'}}
        _,service,models,state=self.fixture([self.decision('problem.defer',args)])
        state=service.advance(state['id'])['run'];state['step']=state['budget']['max_steps']
        service._save(state);state=service.advance(state['id'])['run']
        self.assertEqual(state['state'],'DEFERRED');self.assertEqual(state['defer']['reason'],'STEP_BUDGET_EXHAUSTED')
        self.assertEqual(len(models.calls),1);self.assertEqual(state['source_effect'],'NONE')


class DiagnosticPythonScopeTests(unittest.TestCase):
    def fixture(self):
        import test_problem_python_verification_r16_9_30 as f
        helper=f.BoundedPythonOwnerTests('runTest');helper.setUp();self.addCleanup(helper.doCleanups)
        state=helper.candidate();state['coordination_policy']=gen.POLICY
        agenda.revise(state,{'reason':'Include a second separately required observation',
            'obligations':[deepcopy(state['goal_agenda']['obligations'][-1])], 'additions':[{'id':'other-proof','kind':'EVIDENCE',
                'artifact_id':'code','description':'Other required candidate property','depends_on':['build']}]})
        operation=helper.operation(state);operation['arguments'].pop('obligation_ids')
        operation.pop('goal_evidence_binding')
        operation['arguments']['configuration']['cases']=[{'id':'proof','args':[n],
            'predicate':{'op':'equals','value':n*2}} for n in (2,-3,0,1.5)]
        state['pending']=deepcopy(operation)
        return helper,state,operation

    def test_actual_multi_sample_diagnostic_runs_but_cannot_satisfy_any_obligation(self):
        from lion_studio import problem_python_verification as python
        helper,state,operation=self.fixture();before=deepcopy(state['artifacts'])
        result=helper.tools.run(state,operation)
        self.assertEqual(result['status'],'PASS');self.assertEqual(result['behavior']['status'],'PASS')
        samples=result['behavior']['cases'];self.assertEqual(len(samples),4)
        self.assertEqual([r['observed'] for r in samples],[4,-6,0,3.0])
        self.assertEqual([r['sample_index'] for r in samples],list(range(4)))
        observation=kernel.observe(state,operation,result,observer='deterministic:source.check')
        with self.assertRaisesRegex(ValueError,'ASSIGNMENT_NOT_BOUND_BEFORE_EXECUTION'):
            agenda.record_behavior(state,['proof'],observation['id'])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['artifacts'],before)
        self.assertFalse(state.get('goal_verified'));self.assertFalse((helper.root/'utils/numbers.py').exists())
        self.assertNotIn('last_review',state)

    def test_bound_check_empty_assignment_foreign_subject_and_direct_calls_remain_strict(self):
        for mutation in ('bound_incomplete','empty_assignment','foreign_case','foreign_subject','direct','legacy','duplicate'):
            helper,state,operation=self.fixture();args=operation['arguments']
            if mutation=='bound_incomplete':args['obligation_ids']=['proof','other-proof']
            elif mutation=='empty_assignment':args['obligation_ids']=[]
            elif mutation=='foreign_case':args['configuration']['cases'][0]['id']='foreign-proof'
            elif mutation=='foreign_subject':args['artifact_id']='other-code';state['artifacts']['other-code']=deepcopy(state['artifacts']['code'])
            elif mutation=='direct':state['pending']=None
            elif mutation=='legacy':state.pop('coordination_policy')
            else:args['configuration']['cases'].append(deepcopy(args['configuration']['cases'][0]))
            if mutation!='direct':state['pending']=deepcopy(operation)
            with self.subTest(mutation=mutation),self.assertRaisesRegex(ValueError,'EVIDENCE_(CASE_IDS|SUBJECT)'):
                helper.tools.run(state,operation)
            self.assertFalse(agenda.closure(state)['ready'])

    def test_real_negative_sample_remains_fail_and_cannot_be_bound_as_completion(self):
        helper,state,operation=self.fixture()
        operation['arguments']['configuration']['cases'][2]['predicate']['value']=99
        state['pending']=deepcopy(operation)
        result=helper.tools.run(state,operation)
        self.assertEqual(result['status'],'FAIL');self.assertEqual(result['behavior']['status'],'FAIL')
        self.assertEqual(result['behavior']['cases'][2]['status'],'FAIL')
        self.assertEqual(result['behavior']['cases'][2]['observed'],0)
        observation=kernel.observe(state,operation,result,observer='deterministic:source.check')
        with self.assertRaises(ValueError):agenda.record_behavior(state,['proof'],observation['id'])
        self.assertFalse(agenda.closure(state)['ready'])


class WorkReviewPostimageTests(unittest.TestCase):
    def fixture(self):
        import test_problem_python_verification_r16_9_30 as f
        helper=f.BoundedPythonOwnerTests('runTest');helper.setUp();self.addCleanup(helper.doCleanups)
        state=helper.candidate();state['coordination_policy']=gen.POLICY
        work=state['goal_agenda']['obligations'][0];path=work['paths'][0]
        content=state['artifacts']['code']['value']['changes'][0]['content']
        attempt={'result':{'status':'PROPOSED','changed_paths':[path],'needs':[],
            'proposal_edits':[{'path':path,'offset':0,'old_text':'','new_text':content}]}}
        capture={'files':[{'path':path,'content':'','start_offset':0,'end_offset':0}]}
        return helper,state,work,attempt,capture

    def test_empty_creation_input_and_actual_current_postimage_are_explicitly_distinct(self):
        from hashlib import sha256
        from lion_studio import problem_context
        helper,state,work,attempt,capture=self.fixture();before=deepcopy(state)
        packet=reviews.packet(state,work,attempt,capture)
        self.assertEqual(packet['selected_source'][0]['content'],'')
        self.assertIn('BEFORE_THIS_WORKER',packet['selected_source'][0]['basis'])
        current=packet['current_candidate_sources'][0]
        code=state['artifacts']['code']['value']['changes'][0]['content']
        self.assertTrue(current['complete']);self.assertEqual(current['content'],code)
        self.assertEqual(current['sha256'],sha256(code.encode()).hexdigest())
        self.assertEqual(problem_context.read(state,{'pointer':current['content_read'],'limit':10000})['value'],code)
        self.assertEqual(state,before);self.assertFalse((helper.root/work['paths'][0]).exists())
        self.assertFalse(agenda.closure(state)['ready']);self.assertNotIn('last_review',state)
        self.assertEqual(packet['proposal_edits'],attempt['result']['proposal_edits'])

    def test_large_current_source_is_indexed_without_cutting_the_captured_input_or_foreign_paths(self):
        from lion_studio import problem_context
        _,state,work,attempt,capture=self.fixture()
        changes=state['artifacts']['code']['value']['changes'];changes[0]['content']+='\n# complete retained text\n'*500
        changes.insert(0,{'path':'foreign.py','content':'unrelated sibling code'})
        capture['files'][0]['content']='exact selected before window\n'*30
        before=deepcopy(state);selected=deepcopy(capture)
        packet=reviews.packet(state,work,attempt,capture)
        self.assertEqual(len(packet['current_candidate_sources']),1)
        current=packet['current_candidate_sources'][0]
        self.assertEqual(current['path'],work['paths'][0]);self.assertFalse(current['complete'])
        self.assertNotIn('content',current)
        self.assertEqual(current['content_read'],'/artifacts/code/value/changes/1/content')
        pieces=[];offset=0
        while offset<len(changes[1]['content']):
            result=problem_context.read(state,{'pointer':current['content_read'],'offset':offset,'limit':1000})
            self.assertEqual(result['status'],'OBSERVED');pieces.append(result['value'])
            self.assertGreater(result['cursor']['next_offset'],offset);offset=result['cursor']['next_offset']
        self.assertEqual(''.join(pieces),changes[1]['content'])
        self.assertEqual(packet['selected_source'][0]['content'],selected['files'][0]['content'])
        self.assertEqual(packet['proposal_edits'],attempt['result']['proposal_edits'])
        self.assertEqual(state,before);self.assertEqual(capture,selected)

    def test_a_proposal_without_a_source_candidate_cannot_supply_a_materialized_postimage(self):
        for replacement in (None,{'kind':'DATA_RESULT','value':42}):
            _,state,work,attempt,capture=self.fixture()
            if replacement is None:state['artifacts'].pop('code')
            else:state['artifacts']['code']=replacement
            before=deepcopy(state);packet=reviews.packet(state,work,attempt,capture)
            self.assertEqual(packet['current_candidate_sources'],[])
            self.assertEqual(packet['proposal_edits'],attempt['result']['proposal_edits'])
            self.assertEqual(state,before);self.assertFalse(state.get('goal_verified'))


class RecipientWindowDeliveryTests(unittest.TestCase):
    def fixture(self,*,opaque=False,companions=False):
        from lion_studio import problem_worker as worker
        helper=WorkerInputDeliveryTests('runTest');self.addCleanup(helper.doCleanups)
        _,state,tools,operation=helper.fixture(delivered='b.py')
        work=next(r for r in state['goal_agenda']['obligations'] if r['id']=='b')
        work['paths']=['a.py','b.py'] if companions else ['b.py']
        state['source_workflow']['input_needs'].clear()
        operation['arguments']['sources']=[{'path':'b.py','start_line':1,'end_line':1,'offset':0,'limit':4}]
        operation['work_obligation_digest']=digest(work)
        capture=worker.capture(state,operation,tools.source)
        state['calls'].append({'id':'range-need-call','purpose':'SOURCE_WORKER','provider':'LOCAL','status':'COMPLETED',
            'worker_binding':capture})
        result={'status':'NO_CHANGES_PROPOSED','needs':['Need the remaining code around the supplied b.py fragment.'] if opaque else ['b.py']}
        kernel.observe(state,operation,result,observer='deterministic:worker_patch_binding')
        worker.retain_input_need(state,operation,result,'range-need-call')
        return state,tools,operation

    def test_cached_other_units_of_the_same_file_reach_a_stateless_worker_without_a_new_owner_read(self):
        from lion_studio import problem_worker as worker
        state,tools,old=self.fixture();before=deepcopy(state)
        need=worker.input_need(state,'b');self.assertEqual(need['delivery_policy'],'RECIPIENT_INPUT_WINDOWS_V2')
        self.assertEqual(need['delivered_input_windows'][0]['end_offset'],4)
        self.assertFalse(need['delivered_input_windows'][0]['whole_file'])
        self.assertEqual(worker.delivery_paths(state,'b'),['b.py'])
        incoming=deepcopy(old);incoming['arguments']['sources']=[{'path':'b.py','selection':'CURRENT_FILE'}]
        result=worker.capture(state,incoming,tools.source)
        self.assertEqual(result['files'][0]['content'],'OTHER=2\n')
        self.assertEqual(state,before);self.assertIsNotNone(worker.input_need(state,'b'))
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_reworded_same_window_and_contained_slice_are_refused_before_model_or_source_read(self):
        from lion_studio import problem_worker as worker
        for offset,limit in ((0,4),(1,2)):
            state,tools,old=self.fixture();retry=deepcopy(old)
            retry['arguments']['task']='Different words do not add source input'
            retry['arguments']['sources'][0].update(offset=offset,limit=limit)
            with patch.object(tools.source,'read',wraps=tools.source.read) as reading:
                with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
                    worker.capture(state,retry,tools.source)
                reading.assert_not_called()

    def test_opaque_need_does_not_guess_a_path_or_claim_resolution_but_allows_a_scoped_new_input(self):
        from lion_studio import problem_worker as worker
        state,tools,old=self.fixture(opaque=True);need=worker.input_need(state,'b')
        self.assertIsNone(need['requested_paths']);self.assertEqual(need['needs'],['Need the remaining code around the supplied b.py fragment.'])
        incoming=deepcopy(old);incoming['arguments']['sources'][0].update(offset=4,limit=4)
        captured=worker.capture(state,incoming,tools.source)
        self.assertEqual(captured['files'][0]['content'],'R=2\n')
        self.assertEqual(worker.input_need(state,'b'),need);self.assertFalse(agenda.closure(state)['ready'])

    def test_changed_coordinates_cannot_disguise_the_same_captured_bytes(self):
        from lion_studio import problem_worker as worker
        state,tools,old=self.fixture();incoming=deepcopy(old)
        incoming['arguments']['sources'][0]['end_line']=100
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
            worker.capture(state,incoming,tools.source)
        self.assertEqual(state['source_effect'],'NONE')

    def test_new_inputs_keep_exact_pins_work_scope_and_companion_context(self):
        from lion_studio import problem_worker as worker
        state,tools,old=self.fixture(companions=True);incoming=deepcopy(old)
        incoming['arguments']['sources']=[{'path':'b.py','selection':'CURRENT_FILE'},
            {'path':'a.py','selection':'CURRENT_FILE'}]
        result=worker.capture(state,incoming,tools.source)
        self.assertEqual({r['path'] for r in result['files']},{'a.py','b.py'})
        unrelated=deepcopy(incoming);unrelated['arguments']['sources']=[{'path':'a.py','selection':'CURRENT_FILE'}]
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
            worker.capture(state,unrelated,tools.source)
        state['source_pins']['b.py']='f'*64
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_READ_AND_PIN_SOURCE_FIRST'):
            worker.capture(state,incoming,tools.source)


class BoundWorkReferenceTests(unittest.TestCase):
    def fixture(self):
        from lion_studio.cognitive_prompt import cognitive_prompt
        helper=GenerationControlTests('runTest');self.addCleanup(helper.doCleanups)
        state,tools=helper.range_handoff()
        state.update(source_root_binding='root-binding',request_digest='request-binding',
            program={'mission_id':'reference-test'},deadline_unix=__import__('time').time()+300)
        state.setdefault('calls',[])
        plan=state['goal_agenda']['plan_digest']
        state['model_plan_reviews']={plan:{'plan_digest':plan,'epistemic_class':'INFER',
            'authority_effect':'NONE','execution_effect':'NONE','verdict':'ACCEPT'}}
        state['context']['operator_context']={'literal':'Keep @work and @artifact in source strings.\nEND\npełny opis'}
        service=object.__new__(ProblemSolving)
        supplied={'goal':state['goal'],'focus_ids':['root'],'budget_remaining':{'steps':24,'model_calls':64}}
        instruction,value,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',
            instruction='',data=supplied,representation_level=8)
        prompt,_=cognitive_prompt(instruction,value,mission_id=state['program']['mission_id'],
            call_id='bound-reference-test',provider='SAAS',operator_goal=state['goal'])
        call={'prompt':prompt,'operation_reference_binding':gen.work_reference_binding(state)}
        return state,tools,service,instruction,value,call

    def test_projection_preserves_all_selected_literal_input_and_pins_only_opaque_addresses(self):
        state,_,_,instruction,value,call=self.fixture();before=deepcopy(state)
        original=gen.direction_packet(state,gen.packet(state,{},'SAAS',gen.focus(state)))
        self.assertEqual(value['goal'],state['goal']);self.assertEqual(value['reference_frame']['criteria'],state['criteria'])
        self.assertEqual(value['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(value['latest_tool_result']['result'],original['latest_tool_result']['result'])
        self.assertEqual(value['work_focus']['work']['description'],gen.focus(state)['work']['description'])
        self.assertEqual(value['work_focus']['work']['paths'],gen.focus(state)['work']['paths'])
        self.assertEqual(value['work_focus']['work']['id'],'@work')
        self.assertEqual(value['source_workspace']['artifact_id'],'@artifact')
        self.assertEqual(value['latest_tool_result']['read'],'@delivery')
        self.assertEqual(value['reference_binding_digest'],digest(call['operation_reference_binding']))
        self.assertEqual(prompt_data(call['prompt']),value)
        self.assertIn('copy them literally',instruction)
        self.assertEqual(state,before);self.assertFalse(agenda.closure(state)['ready'])

    def test_resolution_changes_only_typed_identifiers_and_keeps_raw_code_and_prose_exact(self):
        state,_,_,_,_,call=self.fixture();before=deepcopy(state)
        proposal={'focus':'root','reason':'Use @work literally in the public explanation.',
            'operation':{'capability':'source.worker','role':'worker @artifact',
                'arguments':{'artifact_id':'@artifact','obligation_id':'@work','provider':'LOCAL',
                    'task':'Retain the string @artifact, @work and @delivery in code.',
                    'sources':[{'path':'component.js','start_line':1,'end_line':2,'offset':0,'limit':1200}],
                    'context_refs':['@delivery'],'completion':'CONTINUE'}}}
        original=deepcopy(proposal);value,receipt=gen.lower_references(state,call,proposal)
        self.assertEqual(value['operation']['arguments']['artifact_id'],'code')
        self.assertEqual(value['operation']['arguments']['obligation_id'],'work')
        self.assertEqual(value['operation']['arguments']['context_refs'],[call['operation_reference_binding']['refs']['@delivery']])
        for key in ('task','sources'):self.assertEqual(value['operation']['arguments'][key],proposal['operation']['arguments'][key])
        self.assertEqual(value['reason'],proposal['reason']);self.assertEqual(value['operation']['role'],proposal['operation']['role'])
        self.assertEqual(proposal,original);self.assertEqual(state,before)
        self.assertEqual(receipt['raw_decision_digest'],digest(proposal));self.assertEqual(receipt['authority_effect'],'NONE')
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_material_scope_drift_or_forged_input_digest_cannot_reuse_a_reference(self):
        state,_,_,_,_,call=self.fixture()
        proposal={'focus':'root','reason':'Read bound work','operation':{
            'capability':'context.read','arguments':{'pointer':'@work_review'},'role':'reader'}}
        changes={'goal':'A different goal','criteria':['new criterion'],'source_pins':{'component.js':'f'*64},
            'context_digest':'other-context','request_digest':'other-request','source_root_binding':'other-root',
            'artifacts':{'code':{'kind':'SOURCE_CHANGES','value':{'changes':[]}}}}
        for key,replacement in changes.items():
            altered=deepcopy(state);altered[key]=replacement;before=deepcopy(altered)
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'SCOPE_CHANGED|GOAL_AGENDA_BINDING_CHANGED'):
                gen.lower_references(altered,call,proposal)
            self.assertEqual(altered,before)
        forged=deepcopy(call);forged['operation_reference_binding']['refs']['@work']='foreign-work'
        with self.assertRaisesRegex(ValueError,'SCOPE_CHANGED'):gen.lower_references(state,forged,proposal)

    def test_unknown_exact_tokens_are_rejected_and_substrings_or_file_paths_are_not_rewritten(self):
        state,_,_,_,_,call=self.fixture()
        proposal={'focus':'root','reason':'Read','operation':{'capability':'context.read',
            'arguments':{'pointer':'@delivery/content'},'role':'reader'}}
        with self.assertRaisesRegex(ValueError,'REFERENCE_UNKNOWN'):
            gen.lower_references(state,call,proposal)
        proposal['operation']={'capability':'source.read','role':'reader',
            'arguments':{'path':'@delivery.py','limit':100}}
        value,_=gen.lower_references(state,call,proposal)
        self.assertEqual(value['operation']['arguments']['path'],'@delivery.py')
        proposal['operation']={'capability':'context.read','role':'reader','arguments':{'pointer':'@dependencies'}}
        value,_=gen.lower_references(state,call,proposal)
        self.assertEqual(value['operation']['arguments']['pointer'],'/problem/goal_agenda/obligations/0/depends_on')

    def test_alias_metadata_does_not_leak_into_legacy_or_local_model_views(self):
        state,_,service,_,value,_=self.fixture()
        original=deepcopy(value);legacy=deepcopy(state);legacy.pop('coordination_policy')
        self.assertEqual(gen.reference_packet(legacy,value),original)
        plain={'operation':{'capability':'context.read','arguments':{'pointer':'/input_context'}}}
        self.assertEqual(gen.lower_references(legacy,{},plain),(plain,None))
        _,local,_=service._cognitive_input(state,purpose='REASON',provider='LOCAL',instruction='',data={})
        self.assertNotIn('reference_policy',local)
        self.assertEqual(local['work_focus']['work']['id'],'work')
        self.assertFalse(agenda.closure(state)['ready'])

    def test_owner_call_admits_and_reserves_canonical_work_without_an_effect_or_input_rewrite(self):
        import json
        state,_,service,_,_,_=self.fixture()
        service._current=Mock();service._event=Mock()
        with patch('lion_studio.problem_solving.saas_preflight',return_value={
                'characters':6000,'limit':7000,'qualification':'PURE_CONTROL_TEST;NO_SEND'}):
            call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
                instruction='',data={},representation_level=8)
        self.assertEqual(call['operation_reference_binding'],gen.work_reference_binding(state))
        answer={'focus':'root','reason':'Change the bound interaction','operation':{'capability':'source.worker',
            'arguments':{'artifact_id':'@artifact','obligation_id':'@work','provider':'LOCAL',
                'task':'Implement the work using this literal input.',
                'sources':[{'path':'component.js','start_line':1,'end_line':52,'offset':0,'limit':1200}],
                'completion':'CONTINUE'},'role':'worker'}}
        raw=json.dumps(answer);call['result']={'answer':raw};call['status']='COMPLETED'
        service._reserve_reasoning(state,call,raw)
        self.assertEqual(state['pending']['capability'],'source.worker')
        self.assertEqual(state['pending']['arguments']['artifact_id'],'code')
        self.assertEqual(state['pending']['arguments']['obligation_id'],'work')
        self.assertEqual(call['result']['answer'],raw)
        self.assertEqual(call['reference_compilation']['authority_effect'],'NONE')
        self.assertEqual(state['source_effect'],'NONE');self.assertFalse(state['goal_verified'])
        self.assertEqual(state['model_calls'],1)


class RetainedPlanReadBasisTests(unittest.TestCase):
    """A revised plan is new read input, never new proof or write authority."""
    def state(self):
        from lion_studio.problem_tools import catalog
        s=kernel.create('retained-plan-read','Read the current corrected plan',
            {'selected_text':'Preserve this literal operator input.'},catalog())
        s.update(coordination_policy=gen.POLICY,acceptance_policy=agenda.POLICY,
            goal_agenda={'revision':1,'plan_digest':'a'*64,'obligations':[
                {'id':'one','description':'Original first responsibility'},
                {'id':'two','description':'Original second responsibility'}]})
        return s

    def proposal(self,pointer='/problem/goal_agenda/obligations'):
        return {'focus':'root','core':{k:'Retained owner input' for k in kernel.CORE_FIELDS},
            'hypothesis':'The current target contains the corrected responsibility',
            'counter_hypothesis':'The target still contains the earlier responsibility',
            'falsifier':'Observe the exact current retained target',
            'operation':{'capability':'context.read','arguments':{'pointer':pointer,
                'offset':0,'limit':1500},'role':'reader'}}

    def acquire(self,state,proposal):
        from lion_studio import problem_context
        op=kernel.reserve(state,proposal);self.assertIsNotNone(op)
        return kernel.settle(state,op['id'],problem_context.read(state,op['arguments']),
            observer='deterministic:context.read')

    def revise(self,state):
        state['goal_agenda']['revision']=2
        state['goal_agenda']['plan_digest']='b'*64
        state['goal_agenda']['obligations'][0]['description']='Corrected first responsibility'

    def test_changed_plan_can_be_read_after_the_same_address_was_already_observed(self):
        s=self.state();p=self.proposal();old=self.acquire(s,p)
        evidence=kernel.evidence_digest(s);self.revise(s)
        new=self.acquire(s,p)
        self.assertNotEqual(old['result']['root_digest'],new['result']['root_digest'])
        self.assertEqual(new['result']['value'][0]['description'],'Corrected first responsibility')
        self.assertEqual(kernel.evidence_digest(s),evidence)
        self.assertEqual(s['source_effect'],'NONE');self.assertFalse(s['goal_verified'])
        self.assertEqual(s['model_calls'],0);self.assertEqual(s['artifacts'],{})

    def test_unchanged_selected_row_is_not_unlocked_by_a_different_row_or_role(self):
        s=self.state();p=self.proposal('/problem/goal_agenda/obligations/1')
        self.acquire(s,p);self.revise(s);p['operation']['role']='another reader'
        p['hypothesis']='Different prose does not change the selected second row'
        self.assertIsNone(kernel.reserve(s,p))
        self.assertEqual(s['observations'][-1]['result']['reason'],
            'PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE')

    def test_historical_read_alias_and_direct_address_share_the_current_target(self):
        from lion_studio import problem_context
        s=self.state();p=self.proposal();old=self.acquire(s,p);self.revise(s)
        alias=self.proposal('/observations/'+old['id']+'/result/value')
        self.assertEqual(kernel.action_signature(s,p['operation']),
            kernel.action_signature(s,alias['operation']))
        new=self.acquire(s,alias)
        self.assertEqual(new['result']['value'][0]['description'],'Corrected first responsibility')
        self.assertIsNone(kernel.reserve(s,p))

    def test_plan_revision_does_not_unlock_a_repeated_operator_input_read(self):
        s=self.state();p=self.proposal('/input_context/selected_text')
        self.acquire(s,p);self.revise(s)
        self.assertIsNone(kernel.reserve(s,p))
        self.assertEqual(s['observations'][-1]['result']['reason'],
            'PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE')

    def test_legacy_program_keeps_its_existing_repeat_rule(self):
        s=self.state();s.pop('coordination_policy');p=self.proposal()
        self.acquire(s,p);self.revise(s)
        self.assertIsNone(kernel.reserve(s,p))
        self.assertEqual(s['observations'][-1]['result']['reason'],
            'PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE')


if __name__=='__main__':unittest.main()
