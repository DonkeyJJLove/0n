"""Observed carrier failures and causal logging, without live model claims."""
from copy import deepcopy
import json
import unittest

from lion_studio import problem_plan_revision as revision,problem_journal as journal
from lion_studio.communication_contracts import validate
from lion_studio.cognitive_prompt import prompt_data
import test_problem_bound_plan_revision_r16_9_47 as fixtures


class CoordinationTests(unittest.TestCase):
    def state(self):
        fixture=fixtures.BoundPlanRevisionTests('runTest');self.addCleanup(fixture.doCleanups)
        return fixture.state()

    def test_generation_rejects_the_observed_cross_kind_fields_before_inference(self):
        _,service,_,state=self.state();call=service._prepare_call(state)
        generation=revision.generation_schema(prompt_data(call['prompt'])['repair_control'])
        branches=generation['oneOf'][0]['properties']['changes']['items']['oneOf']
        for kind,wrong in [('IMPLEMENTATION',{'target':'modify'}),('EVIDENCE',{'paths':['a.js']})]:
            branch=next(row for row in branches if row['properties']['set']['properties']['kind']['enum']==[kind])
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                validate({'row':'r0','set':{'kind':kind,'artifact_id':'implementation',**wrong}},branch,'change')
        self.assertEqual(generation['oneOf'][0]['properties']['changes']['minItems'],1)
        self.assertEqual(generation['oneOf'][0]['required'],['reason','changes'])
        self.assertEqual(generation['oneOf'][1]['required'],['reason','additions'])

    def test_generation_partial_patch_passes_unchanged_owner_and_retains_scope(self):
        _,service,_,state=self.state();call=service._prepare_call(state)
        proposal={'reason':'Preserve the complete goal while clarifying work',
            'changes':[{'row':'r0','set':{'kind':'IMPLEMENTATION','artifact_id':'implementation',
                'description':'First behavior and all shared movement'}}]}
        before=deepcopy(state)
        operation,_=revision.compile_response(state,call,json.dumps(proposal))
        self.assertEqual(state,before)
        self.assertEqual(operation['arguments']['obligations'][0]['paths'],['a.js'])
        self.assertEqual(state['source_effect'],'NONE')

    def test_new_profile_measures_and_generates_the_identical_kind_closed_grammar(self):
        import test_local_model_invocations_r16_9_2 as inv
        f=inv.LocalModelInvocationTests();f.setUp();self.addCleanup(f.doCleanups);f.context_tokens=8192
        _,service,_,state=self.state();call=service._prepare_call(state)
        f.response['choices']=[{'message':{'content':'{"reason":"Read the exact plan","read":{"pointer":"/problem/goal_agenda"}}'},'finish_reason':'stop'}]
        result=f.bridge.invoke_model({**f.arguments('repair-v2'),'message':call['prompt'],
            'instruction_profile':'TIGER_PLAN_REPAIR_V2','reasoning_effort':'low'})
        self.assertEqual(result['status'],'COMPLETED')
        generated=f.generations()[0][2];measured=next(v for _,path,v in f.requests if path=='/apply-template')
        self.assertEqual(generated['response_format'],measured['response_format'])
        self.assertEqual(generated['response_format']['json_schema']['schema'],
            revision.generation_schema(prompt_data(call['prompt'])['repair_control']))

    def test_delivery_and_rejected_proposal_have_distinct_persisted_events(self):
        _,service,models,state=self.state();call=service._prepare_call(state)
        models.proposals=[{'reason':'Invalid fixture','changes':[{'row':'r0','set':{'target':'modify'}}]}]
        service._save(state);result=service.advance(state['id'])['run']
        stored=next(row for row in result['calls'] if row['id']==call['id'])
        self.assertEqual(stored['status'],'COMPLETED')
        self.assertEqual(stored['proposal_status'],'REJECTED_PROPOSAL')
        rows=result['journal']['events'];bad=next(row for row in rows if row.get('call_id')==call['id'] and row['phase']=='VALIDATION')
        self.assertIn('KIND_FIELDS',bad['reason']);self.assertEqual(bad['status'],'REJECTED_PROPOSAL')
        self.assertTrue(bad['observation_ref']);self.assertTrue(bad['archive_ref'])
        self.assertEqual(result['journal']['counts']['rejected_proposals'],1)
        self.assertFalse(result['journal']['counts']['published'])

    def test_accepted_proposal_is_not_reported_as_executed_effect(self):
        _,service,models,state=self.state();call=service._prepare_call(state)
        models.proposals=[{'reason':'Clarify existing work','changes':[{'row':'r0','set':{'description':'Preserve all behavior and shared movement'}}]}]
        service._save(state);result=service.advance(state['id'])['run']
        self.assertEqual(result['pending']['capability'],'goal.revise')
        event=next(row for row in result['journal']['events'] if row.get('status')=='ACCEPTED_FOR_EXECUTION')
        self.assertEqual(event['operation_id'],result['pending']['id'])
        self.assertEqual(result['source_effect'],'NONE');self.assertFalse(result['journal']['counts']['published'])

    def test_historical_rejections_are_visible_without_mutating_or_fabricating_causation(self):
        state={'id':'old','events':[],'calls':[],'observations':[{'id':'observation:old',
            'operation':{'capability':'decision_contract'},'observed_at':'2026-10-25T06:00:00Z',
            'result':{'status':'REJECTED_PROPOSAL','reason':'PORT_TYPE: example'}}],'source_effect':'NONE'}
        before=deepcopy(state);view=journal.project(state)
        self.assertEqual(state,before);self.assertEqual(len(view['events']),1)
        self.assertNotIn('call_id',view['events'][0]);self.assertIn('NOT_RECORDED',view['events'][0]['correlation'])
        self.assertEqual(view['events'][0]['reason'],'PORT_TYPE: example')

    def test_final_repair_view_preserves_selected_input_and_all_operator_meaning(self):
        _,service,_,state=self.state();call=service._prepare_call(state)
        supplied={'plan_review_focus':call['plan_review_contract']['focus'],
            'previous_assessment':state['model_plan_reviews'][state['goal_agenda']['plan_digest']]}
        _,data,_=service._cognitive_input(state,purpose='PLAN_REPAIR',provider='SAAS',instruction='',
            data=supplied,representation_level=8)
        self.assertEqual(data['goal'],state['goal']);self.assertEqual(data['frozen_criteria'],state['criteria'])
        self.assertEqual(data['input_context']['operator_context'],state['context']['operator_context'])
        self.assertIn('MEANINGS_AND_PATHS_INDEXED',data['plan']['qualification'])
        self.assertEqual(data['previous_assessment']['assessment'],supplied['previous_assessment']['assessment'])


class VerificationFrontierTests(unittest.TestCase):
    def state(self, *, downstream=True):
        import test_problem_reconnaissance_r16_9_31 as f
        from lion_studio import problem_agenda as agenda
        h=f.ReconnaissanceTests('runTest');self.addCleanup(h.doCleanups)
        _,service,state=h.start()
        agenda.plan(state,{'obligations':[
            {'id':'first','kind':'IMPLEMENTATION','artifact_id':'code','paths':['first.py'],'description':'Construct first result'},
            {'id':'intermediate','kind':'EVIDENCE','artifact_id':'code','depends_on':['first'],'description':'Observe first result before dependent work'},
            {'id':'later','kind':'IMPLEMENTATION','artifact_id':'code','paths':['later.py'],'description':'Construct the dependent result',
                **({'depends_on':['intermediate']} if downstream else {})},
            {'id':'final','kind':'EVIDENCE','artifact_id':'code','depends_on':['later'],'description':'Observe complete result'}]})
        service.tools.run(state,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'first.py',
            'old_text':'','new_text':'def first(value):\n    return value + 1\n'}})
        return service,state

    def test_eligible_check_does_not_wait_for_work_that_depends_on_its_result(self):
        from lion_studio import problem_reconnaissance as recon,problem_agenda as agenda
        service,state=self.state();before=deepcopy(state)
        self.assertTrue(recon.construction_missing(state,'code'))
        self.assertFalse(recon.construction_missing(state,'code',evidence_ids=['intermediate']))
        self.assertEqual(state,before)
        focus=service._verification_focus(state)
        self.assertEqual(focus['obligation_ids'],['intermediate'])
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(state['source_effect'],'NONE')

    def test_unrelated_missing_integration_still_blocks_early_tests(self):
        from lion_studio import problem_reconnaissance as recon
        service,state=self.state(downstream=False)
        self.assertTrue(recon.construction_missing(state,'code',evidence_ids=['intermediate']))
        self.assertIsNone(service._verification_focus(state))
        self.assertIsNone(service._verification_call(state))

    def test_failed_ancestor_work_is_not_cleared_by_file_availability(self):
        from lion_studio import problem_reconnaissance as recon,problem_kernel as kernel
        from lion_studio.store import digest
        service,state=self.state();row=state['goal_agenda']['obligations'][0]
        kernel.observe(state,{'capability':'source.worker','arguments':{'obligation_id':'first','artifact_id':'code'},
            'work_obligation_digest':digest(row)}, {'status':'FAILED','reason':'Actual bound worker refusal'},
            observer='deterministic:worker_patch_binding')
        self.assertTrue(recon.construction_missing(state,'code',evidence_ids=['intermediate']))
        self.assertIsNone(service._verification_focus(state))

    def test_frontier_requires_existing_evidence_of_the_exact_artifact(self):
        from lion_studio import problem_reconnaissance as recon
        _,state=self.state()
        for key,ids in [('code',['first']),('code',['unknown']),('other',['intermediate'])]:
            with self.subTest(key=key,ids=ids),self.assertRaisesRegex(ValueError,'FRONTIER_EVIDENCE_REQUIRED'):
                recon.construction_missing(state,key,evidence_ids=ids)


class ReasoningAdmissionTests(unittest.TestCase):
    def state(self,content):
        import test_problem_reconnaissance_r16_9_31 as fixtures
        from lion_studio.problem_semantics import build
        h=fixtures.ReconnaissanceTests('runTest');self.addCleanup(h.doCleanups)
        _,service,state=h.start({'operator_note':'Keep the complete operator meaning'})
        row=h.read(state,content=content);state['semantic_cloud']=build(state)
        return service,state,row

    def test_reasoning_exhausts_its_finite_view_before_handoff_without_spending_a_second_call(self):
        from unittest.mock import patch
        service,state,selected=self.state('Exact selected source page\n')
        before=deepcopy(state['budget'])
        with patch('lion_studio.problem_solving.saas_preflight',side_effect=[
                {'characters':7030,'limit':7000},{'characters':6000,'limit':7000}]) as preview:
            call=service._new_call(state,purpose='REASON',provider='SAAS',role='Synteza rozpoznania',
                instruction='Reason about the full goal',data={},allow_input_handoff=True)
        data=prompt_data(call['prompt'])
        self.assertEqual(preview.call_count,2);self.assertEqual(call['provider'],'SAAS')
        self.assertEqual(call['representation_level'],8);self.assertEqual(state['model_calls'],1)
        self.assertEqual(data['goal'],state['goal'])
        self.assertEqual(data['reference_frame']['criteria'],state['criteria'])
        self.assertEqual(data['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(data['latest_tool_result']['result'],selected['result'])
        self.assertFalse(state.get('input_routing'));self.assertEqual(state['budget'],before)
        self.assertEqual(state['source_effect'],'NONE')

    def test_an_indispensable_oversized_selected_page_still_receives_honest_refusal(self):
        from unittest.mock import patch
        service,state,selected=self.state('Required exact source bytes '*1400)
        before=deepcopy(selected)
        with patch('lion_studio.problem_solving.saas_preflight',return_value={'characters':40000,'limit':7000}) as preview:
            result=service._new_call(state,purpose='REASON',provider='SAAS',role='Synteza rozpoznania',
                instruction='Reason about the full goal',data={},allow_input_handoff=False)
        self.assertEqual(preview.call_count,2)
        self.assertEqual(result['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(state['model_calls'],0);self.assertFalse(state['calls'])
        self.assertEqual(selected,before);self.assertEqual(state['source_effect'],'NONE')

    def test_final_intake_indexes_catalog_metadata_with_an_exact_read_and_keeps_refusal(self):
        from lion_studio import problem_kernel as kernel
        service,state,_=self.state('Exact prior source page')
        row=kernel.observe(state,{'capability':'capability.discover','arguments':{}},
            {'status':'FOUND','capabilities':[{'input_schema':{'properties':{'long':'metadata '*400}}}]},
            observer='deterministic:capability_owner')
        kernel.observe(state,{'capability':'decision_contract','arguments':{}},
            {'status':'REJECTED_PROPOSAL','reason':'PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE'},
            observer='deterministic:proposal_validation')
        before=deepcopy(state)
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',data={},representation_level=8)
        indexed=data['latest_observation']
        self.assertEqual(indexed['status'],'FOUND');self.assertEqual(indexed['ref'],row['id'])
        self.assertEqual(indexed['read'],'/observations/'+row['id']+'/result')
        self.assertIn('UNREAD_CATALOG_INDEX',indexed['delivery']);self.assertNotIn('result',indexed)
        self.assertIn('REPEATED_ACTION',data['decision_feedback']['diagnostic']['reason'])
        self.assertEqual(data['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(state,before)

    def test_final_intake_does_not_index_an_explicit_selected_context_page(self):
        from lion_studio import problem_kernel as kernel
        service,state,_=self.state('An exact source')
        selected=kernel.observe(state,{'capability':'context.read','arguments':{'pointer':'/input_context'}},
            {'status':'OBSERVED','value':{'literal':'Necessary selected value '*200}},
            observer='deterministic:context_owner')
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',data={},representation_level=8)
        self.assertEqual(data['latest_tool_result']['result'],selected['result'])


class VerificationHistoryTests(unittest.TestCase):
    def test_final_saas_verifier_view_retains_the_exact_allowed_action_control(self):
        from unittest.mock import patch
        helper=VerificationFrontierTests('runTest');self.addCleanup(helper.doCleanups)
        service,state=helper.state();state['review_provider']='SAAS'
        with patch.object(service,'_new_call',side_effect=lambda run,**kwargs:kwargs):
            selected=service._verification_call(state)
        original=deepcopy(selected['data'])
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',
            instruction=selected['instruction'],data=selected['data'],representation_level=8)
        self.assertEqual(data['allowed_action_ids'],original['allowed_action_ids'])
        self.assertEqual(data['verification_focus'],original['verification_focus'])
        self.assertEqual(data['goal'],state['goal']);self.assertEqual(data['frozen_criteria'],state['criteria'])
        self.assertEqual(state['source_effect'],'NONE')

    def test_only_automatic_history_is_indexed_and_grammar_binding_is_identical(self):
        import test_problem_verification_projection_r16_9_47 as fixtures
        from lion_studio.problem_prompt_view import indexed_verification_history
        helper=fixtures.VerificationProjectionTests('runTest');before=helper.input(worker=True)
        before['current_check_attempts']=[{'status':'FAIL','behavior_status':'FAIL','fact_digest':'exact',
            'read':'/observations/failed/result','result':{'large':'detail '*1000},
            'configuration':{'cases':['prior configuration']},
            'configuration_read':'/observations/failed/operation/arguments/configuration',
            'failure_details':{'reason':'The actual selected button does not exist'}}]
        before['source_workspace']={'artifact_id':'implementation','original_delta':['prior changes'],
            'original_delta_read':'/problem/source_workspace/original_delta'}
        original=deepcopy(before);after=indexed_verification_history(before)
        for key in ('goal','frozen_criteria','input_context','latest_tool_result','verification_focus',
                'operation_subjects','worker_source_inventory','source_work_bindings','allowed_action_ids'):
            self.assertEqual(after[key],before[key])
        self.assertEqual(helper.grammar(before),helper.grammar(after))
        row=after['current_check_attempts'][0]
        self.assertEqual(row['status'],'FAIL');self.assertEqual(row['failure_details'],before['current_check_attempts'][0]['failure_details'])
        self.assertEqual(row['configuration']['read'],before['current_check_attempts'][0]['configuration_read'])
        self.assertIn('INDEX_ONLY',row['result']['delivery']);self.assertEqual(before,original)

    def test_explicit_selected_input_is_literal_even_when_larger_than_the_limit(self):
        from lion_studio.problem_prompt_view import indexed_verification_history
        before={'latest_tool_result':{'capability':'context.read','result':{'value':'Exact selected evidence '*3000}},
            'goal':'Complete goal','frozen_criteria':[{'id':'operator'}]}
        self.assertEqual(indexed_verification_history(before)['latest_tool_result'],before['latest_tool_result'])


class SourceReviewPacketTests(unittest.TestCase):
    def test_operator_candidate_and_observed_evidence_are_literal_not_a_plan_substitute(self):
        from lion_studio.problem_review import compact_source_packet
        before={'goal':'The full original result','candidate_changes':[{'path':'new.py','edits':[{'new_text':'def exact(): return 2\n'}]}],
            'behavior':[{'status':'FAIL','cases':[{'case':'actual','status':'FAIL'}]}],
            'source_context':[{'content':'Exact source bytes'}],
            'input_context':{'operator_context':{'literal':'Whole operator input'}},
            'latest_tool_result':{'result':{'content':'Explicit selected page'*1000}},
            'goal_agenda':{'obligations':[{'id':'old','description':'Model-derived meaning'}]},
            'projection':{'full_view_digest':'old-projection'}}
        original=deepcopy(before);state={'criteria':[{'id':'frozen','description':'Exact operator condition'}]}
        after=compact_source_packet(state,before)
        for key in ('goal','candidate_changes','behavior','source_context','input_context','latest_tool_result'):
            self.assertEqual(after[key],before[key])
        self.assertEqual(after['frozen_criteria'],state['criteria']);self.assertEqual(before,original)
        self.assertEqual(after['goal_agenda']['read'],'/problem/goal_agenda')
        self.assertIn('UNREAD',after['goal_agenda']['delivery'])

    def test_review_verdict_remains_a_separate_model_response(self):
        from lion_studio.problem_review import compact_source_packet
        after=compact_source_packet({'criteria':[]},{'goal':'Full goal','candidate_changes':[],'behavior':[]})
        self.assertFalse({'verdict','summary','blocking_issues','unverified'}&set(after))


class ObjectReadTests(unittest.TestCase):
    def helper(self):
        import test_problem_knowledge_r16_9_29 as f
        return f.KnowledgeTests('runTest')

    def test_object_pages_are_literal_fields_in_stable_lexical_order(self):
        from lion_studio import problem_context as context
        h=self.helper();state=h.state({'mapping':{'z':9,'a':1,'b':{'literal':'full value'}}})
        before=deepcopy(state)
        result=context.read(state,{'pointer':'/mapping','offset':0,'limit':2})
        self.assertEqual(result['value'],{'a':1,'b':{'literal':'full value'}})
        self.assertEqual(result['cursor'],{'offset':0,'next_offset':2,'total':3,'complete':False})
        self.assertEqual(result['read_mode'],'OBJECT_FIELDS');self.assertEqual(state,before)

    def test_key_index_and_value_pages_share_the_same_order_for_equal_objects(self):
        from lion_studio import problem_context as context
        h=self.helper();one=h.state({'mapping':{'z':9,'b':2,'a':1}});two=h.state({'mapping':{'a':1,'z':9,'b':2}})
        a=context.read(one,{'pointer':'/mapping','keys':True,'offset':1,'limit':1})
        b=context.read(two,{'pointer':'/mapping','offset':1,'limit':1})
        self.assertEqual(a['value'][0]['key'],next(iter(b['value'])))
        self.assertEqual(a['root_digest'],b['root_digest'])

    def test_partial_object_reads_and_overlap_do_not_claim_the_whole_value(self):
        h=self.helper();state=h.state({'mapping':{str(i):i for i in range(8)}})
        one=h.observe_read(state,{'pointer':'/mapping','offset':1,'limit':3})
        two=h.observe_read(state,{'pointer':'/mapping','offset':2,'limit':3})
        self.assertEqual(one['knowledge_acquisition']['new_units'],3)
        self.assertEqual(two['knowledge_acquisition']['new_units'],1)
        entry=next(iter(state['knowledge_ledger']['roots'].values()))
        self.assertEqual(entry['ranges'],[[1,5]]);self.assertEqual(entry['values'],[])

    def test_object_alias_slice_composes_offset_without_widening(self):
        from lion_studio import problem_context as context
        h=self.helper();state=h.state({'mapping':{'a':1,'b':2,'c':3,'d':4}})
        row=h.observe_read(state,{'pointer':'/mapping','offset':1,'limit':2})
        result=context.read(state,{'pointer':'/observations/'+row['id']+'/result/value','offset':1,'limit':20})
        self.assertEqual(result['value'],{'c':3});self.assertEqual(result['selection']['offset'],2)
        self.assertEqual(result['selection']['limit'],1)
        with self.assertRaisesRegex(ValueError,'OBJECT_KEY_OUTSIDE_SELECTION'):
            context.read(state,{'pointer':'/observations/'+row['id']+'/result/value/a'})
        self.assertEqual(context.read(state,{'pointer':'/observations/'+row['id']+'/result/value/b'})['value'],2)

    def test_empty_page_at_the_end_is_not_new_knowledge(self):
        h=self.helper();state=h.state({'mapping':{'a':1}})
        row=h.observe_read(state,{'pointer':'/mapping','offset':1,'limit':2})
        self.assertIsNone(row.get('knowledge_acquisition'))

    def test_large_object_field_remains_an_explicit_index_not_delivered_content(self):
        from lion_studio import problem_context as context
        h=self.helper();state=h.state({'mapping':{'a':'large '*3000,'b':2}})
        result=context.read(state,{'pointer':'/mapping','offset':0,'limit':1})
        self.assertEqual(result['status'],'INDEXED');self.assertIn('fields',result['value'])
        self.assertNotIn('large '*10,json.dumps(result['value']))

    def test_plan_object_with_model_supplied_page_parameters_is_readable(self):
        from lion_studio import problem_context as context
        h=self.helper();state=h.state();state['goal_agenda']={'revision':1,'obligations':[{'id':'work','description':'Exact model meaning'}]}
        result=context.read(state,{'pointer':'/problem/goal_agenda','offset':0,'limit':1500})
        self.assertEqual(result['value'],state['goal_agenda']);self.assertEqual(result['status'],'OBSERVED')


class MultiSampleEvidenceTests(unittest.TestCase):
    def candidate(self):
        import test_problem_python_verification_r16_9_30 as f
        h=f.BoundedPythonOwnerTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        state=h.candidate();operation=h.operation(state)
        operation['arguments']['configuration']['cases']=[{'id':'proof','args':[number],
            'predicate':{'op':'equals','value':number*2}} for number in (0,3,-2,1.5)]
        return h,state,operation

    def test_one_obligation_keeps_and_runs_all_distinct_parameter_samples(self):
        from lion_studio import problem_kernel as kernel,problem_agenda as agenda
        h,state,operation=self.candidate();result=h.tools.run(state,operation)
        self.assertEqual(result['status'],'PASS');cases=result['behavior']['cases']
        self.assertEqual([row['observed'] for row in cases],[0,6,-4,3.0])
        self.assertEqual([row['sample_index'] for row in cases],[0,1,2,3])
        observed=kernel.observe(state,operation,result,observer='deterministic:source.check')
        agenda.record_behavior(state,['proof'],observed['id'])
        self.assertTrue(agenda.closure(state)['ready'])
        self.assertEqual(state.get('source_effect','NONE'),'NONE');self.assertFalse((h.root/'utils/numbers.py').exists())

    def test_one_failing_sample_blocks_the_whole_assigned_obligation(self):
        from lion_studio import problem_kernel as kernel,problem_agenda as agenda
        h,state,operation=self.candidate();operation['arguments']['configuration']['cases'][2]['predicate']['value']=99
        result=h.tools.run(state,operation);self.assertEqual(result['status'],'FAIL')
        self.assertEqual([row['status'] for row in result['behavior']['cases']],['PASS','PASS','FAIL','PASS'])
        observed=kernel.observe(state,operation,result,observer='deterministic:source.check')
        agenda.record_behavior(state,['proof'],observed['id']);self.assertFalse(agenda.closure(state)['ready'])

    def test_duplicate_identical_sample_is_not_counted_as_new_coverage(self):
        h,state,operation=self.candidate();cases=operation['arguments']['configuration']['cases']
        cases.append(deepcopy(cases[0]))
        with self.assertRaisesRegex(ValueError,'EVIDENCE_CASE_IDS'):h.tools.run(state,operation)

    def test_foreign_obligation_and_missing_assigned_obligation_remain_refused(self):
        from lion_studio import problem_agenda as agenda
        h,state,operation=self.candidate();operation['arguments']['configuration']['cases'][0]['id']='foreign'
        with self.assertRaisesRegex(ValueError,'EVIDENCE_CASE_IDS'):h.tools.run(state,operation)
        operation['arguments']['configuration']['cases'][0]['id']='proof'
        agenda.plan(state,{'obligations':[{'id':'second','kind':'EVIDENCE','artifact_id':'code','description':'Another required observation'}]})
        with self.assertRaisesRegex(ValueError,'EVIDENCE_CASE_IDS'):h.tools.run(state,operation)

    def test_a_dropped_or_reordered_sample_cannot_be_accepted_as_an_exact_receipt(self):
        from unittest.mock import patch
        from lion_studio import problem_python_verification as provider
        h,state,operation=self.candidate();real=provider.verify
        for mode in ('drop','reorder'):
            def tamper(run,config):
                value=real(run,config)
                if mode=='drop':value['cases'].pop()
                else:value['cases'][0],value['cases'][1]=value['cases'][1],value['cases'][0]
                return value
            with self.subTest(mode=mode),patch.object(provider,'verify',side_effect=tamper),self.assertRaisesRegex(ValueError,'EVIDENCE_.*RECEIPT'):
                h.tools.run(state,operation)

    def test_critic_address_factoring_is_lossless_for_all_sample_semantics(self):
        from lion_studio.problem_review import compact_source_packet,expand_source_packet_metadata
        identity='plan:long-exact-obligation-address:evidence:0'
        before={'goal':'The whole goal','candidate_changes':[],'behavior':[{'behavior':{
            'cases':[{'case':identity,'sample_index':i,'status':'PASS','observed':i} for i in range(4)],
            'specification':{'cases':[{'id':identity,'args':[i],'predicate':{'op':'equals','value':i}} for i in range(4)]}}}]}
        packet=compact_source_packet({'criteria':[]},before)
        self.assertLess(len(json.dumps(packet['behavior'])),len(json.dumps(before['behavior'])))
        self.assertEqual(expand_source_packet_metadata(packet)['behavior'],before['behavior'])

    def test_critic_address_handles_do_not_shadow_original_short_ids(self):
        from lion_studio.problem_review import compact_source_packet,expand_source_packet_metadata
        identity='plan:long-exact-obligation-address:evidence:0'
        before={'behavior':[{'behavior':{'cases':[{'case':value} for value in ('e0',identity,identity)]}}]}
        packet=compact_source_packet({'criteria':[]},before)
        self.assertNotIn('e0',packet['evidence_id_table'])
        self.assertEqual(expand_source_packet_metadata(packet)['behavior'],before['behavior'])


if __name__=='__main__':unittest.main()
