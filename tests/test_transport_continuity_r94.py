"""Bound navigation, current table choices and an actual private owner cycle."""
from copy import deepcopy
from unittest.mock import patch
import unittest
from lion_studio import problem_generation as gen,problem_worker as worker,problem_context as context
from lion_studio import problem_kernel as kernel,problem_cognitive_workspace as workspace
from lion_studio import problem_coordination_feedback as feedback
from lion_studio.problem_reconnaissance import latest_delivery
from lion_studio.problem_saas_context import fit_tool_window,source_delivery
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest,canonical
import test_problem_worker_context_scope_r16_9_50 as scope
import test_search_record_delivery_r87 as search
import test_coordination_feedback_r93 as coordination
import test_cognitive_mission_r86 as cycle


class SourceChoiceTests(unittest.TestCase):
    def fixture(self,ranged=False):
        helper=scope.WorkerContextScopeTests('runTest');self.addCleanup(helper.doCleanups)
        host,service,models,state,texts=helper.source_case()
        if ranged:
            operation={'capability':'source.read','arguments':{'path':'a.js','offset':7,'limit':5}}
            kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
            from lion_studio.problem_semantics import build
            state['semantic_cloud']=build(state)
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Coordinator',instruction='',
            data={'goal':state['goal']},representation_level=10)
        self.assertNotIn('admission_failure',call)
        self.assertEqual(prompt_data(call['prompt'])['source_selection_encoding'],worker.TABLE_ENCODING)
        return host,service,models,state,texts,call
    def proposal(self,sources=None):
        return {'focus':'root','reason':'Select a current explicit capture choice','operation':{
            'capability':'source.worker','role':'Worker','arguments':{'artifact_id':'@artifact','obligation_id':'@work',
            'provider':'LOCAL','task':'Construct only the bound work; retain @delivery literally in this prose',
            'sources':sources or[{'choice':0}],'completion':'CONTINUE'}}}
    def test_offered_whole_file_choice_captures_the_exact_owner_source_without_dispatch(self):
        host,_,models,state,texts,call=self.fixture();before=deepcopy(state);raw=self.proposal()
        lowered,receipt=gen.lower_references(state,call,raw)
        captured=worker.capture(state,lowered['operation'],host.owner.source)
        self.assertEqual(captured['files'][0]['content'],texts['a.js'])
        self.assertEqual(lowered['operation']['arguments']['sources'],[{'path':'a.js','selection':'CURRENT_FILE'}])
        self.assertEqual(receipt['source_window_compilation']['policy'],worker.TABLE_ENCODING)
        self.assertEqual(state,before);self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')
    def test_nonzero_returned_window_compiles_without_guessing_line_coordinates(self):
        host,_,_,state,texts,call=self.fixture(True)
        lowered,_=gen.lower_references(state,call,self.proposal())
        selected=lowered['operation']['arguments']['sources'][0]
        self.assertEqual(selected,{'path':'a.js','start_line':1,'end_line':1,'offset':7,'limit':5})
        self.assertEqual(worker.capture(state,lowered['operation'],host.owner.source)['files'][0]['content'],texts['a.js'][7:12])
    def test_choice_indices_are_typed_and_must_exist(self):
        _,_,_,state,_,call=self.fixture();before=deepcopy(state)
        for value in (True,False,0.0,'0',-1,999,None):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'TABLE_CHOICE'):
                gen.lower_references(state,call,self.proposal([{'choice':value}]))
        self.assertEqual(state,before)
    def test_a_choice_cannot_be_mixed_with_model_coordinates(self):
        _,_,_,state,_,call=self.fixture()
        for extra in ({'path':'b.css'},{'offset':0},{'selection':'CURRENT_FILE'}):
            with self.subTest(extra=extra),self.assertRaisesRegex(ValueError,'TABLE_CHOICE'):
                gen.lower_references(state,call,self.proposal([{'choice':0,**extra}]))
    def test_a_table_cannot_add_a_foreign_or_sibling_work_path(self):
        _,_,_,state,_,call=self.fixture();data=prompt_data(call['prompt']);table=data['coordinate_table']
        allowed=gen.source_selections(state,'implementation',['a.js'])
        for foreign in ('b.css','foreign.py'):
            forged=deepcopy(table);forged['paths'][0]=foreign
            with self.subTest(foreign=foreign),self.assertRaisesRegex(ValueError,'NOT_CURRENT'):
                worker.lower_source_choices([{'choice':0}],forged,allowed)
    def test_a_stale_pin_invalidates_the_call_before_table_expansion(self):
        _,_,_,state,_,call=self.fixture();state['source_pins']['a.js']='f'*64
        with self.assertRaisesRegex(ValueError,'REFERENCE_SCOPE_CHANGED'):
            gen.lower_references(state,call,self.proposal())
    def test_changed_physical_source_still_fails_capture(self):
        host,_,models,state,texts,call=self.fixture();lowered,_=gen.lower_references(state,call,self.proposal())
        (host.root/'a.js').write_text(texts['a.js']+'// concurrent edit\n',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'READ_AND_PIN_SOURCE_FIRST'):
            worker.capture(state,lowered['operation'],host.owner.source)
        self.assertEqual(models.calls,[])
    def test_duplicate_expansions_keep_the_existing_duplicate_path_refusal(self):
        host,_,_,state,_,call=self.fixture();lowered,_=gen.lower_references(state,call,self.proposal([{'choice':0}]*2))
        self.assertEqual(len(lowered['operation']['arguments']['sources']),2)
        with self.assertRaisesRegex(ValueError,'DUPLICATE_PATH'):
            worker.capture(state,lowered['operation'],host.owner.source)
    def test_legacy_explicit_nested_windows_keep_their_original_capture(self):
        host,_,_,state,texts,call=self.fixture()
        lowered,_=gen.lower_references(state,call,self.proposal([{'path':'a.js','selection':{
            'start_line':1,'end_line':1,'offset':7,'limit':5}}]))
        self.assertEqual(worker.capture(state,lowered['operation'],host.owner.source)['files'][0]['content'],texts['a.js'][7:12])
    def test_invalid_flat_coordinates_are_not_automatically_repaired(self):
        host,_,_,state,_,call=self.fixture()
        lowered,_=gen.lower_references(state,call,self.proposal([{'path':'a.js','offset':0,'limit':5}]))
        self.assertEqual(lowered['operation']['arguments']['sources'],[{'path':'a.js','offset':0,'limit':5}])
        with self.assertRaisesRegex(ValueError,'SOURCE_RANGE'):
            worker.capture(state,lowered['operation'],host.owner.source)
    def test_wrong_work_does_not_borrow_an_offered_choice(self):
        _,_,_,state,_,call=self.fixture();raw=self.proposal();raw['operation']['arguments']['obligation_id']='css'
        with self.assertRaisesRegex(ValueError,'TABLE_WORK_MISMATCH'):gen.lower_references(state,call,raw)
    def test_pointer_child_expansion_preserves_prose_and_exact_owner_text(self):
        _,_,_,state,texts,call=self.fixture();raw=self.proposal()
        raw['operation']['capability']='context.read';raw['operation']['arguments']={'pointer':'@delivery/content','limit':1000}
        raw['reason']='@delivery/content stays literal in free prose'
        lowered,_=gen.lower_references(state,call,raw)
        self.assertEqual(context.read(state,lowered['operation']['arguments'])['value'],texts['b.css'])
        self.assertEqual(lowered['reason'],raw['reason'])
    def test_suffixes_are_exact_json_pointers_not_identifier_or_substring_guesses(self):
        refs={'@root':'/input_context/a~1b','@artifact':'implementation'}
        self.assertEqual(gen.pointer_reference('@root/x~0y',refs),'/input_context/a~1b/x~0y')
        self.assertEqual(gen.pointer_reference('/literal/@root',refs),'/literal/@root')
        for value in ('@unknown/path','@rootExtra/path','@artifact/content'):
            with self.subTest(value=value),self.assertRaises(ValueError):gen.pointer_reference(value,refs)


class NavigationContinuityTests(unittest.TestCase):
    def fixture(self):
        helper=search.SearchRecordDeliveryTests('runTest')
        state=helper.state(['żółć😀\\\"\n'*180,'second literal record','third literal record'])
        for row in state['observations'][0]['result']['matches'][1:]:row.pop('display_metadata')
        from lion_studio import problem_agenda as agenda
        agenda.plan(state,{'obligations':[{'id':'work','kind':'IMPLEMENTATION','artifact_id':'implementation',
            'paths':['ui/style.css'],'description':'Construct an independent bounded change'}]})
        packet=helper.packet(state);bound=gen.work_reference_binding(state)
        packet.update(reference_policy=gen.REFERENCE_POLICY,reference_binding_digest=digest(bound),
            source_selection_encoding=worker.TABLE_ENCODING)
        packet['latest_tool_result']['read']='@delivery'
        return helper,state,packet
    def test_bound_fragment_has_literal_unicode_and_absolute_durable_receipt(self):
        helper,state,packet=self.fixture();before=deepcopy(state)
        fitted=fit_tool_window(state,packet,helper.measure);self.assertIsNotNone(fitted)
        shown=fitted[0]['latest_tool_result']['result']['matches'];receipt=fitted[2]
        self.assertTrue(shown['read'].startswith('@delivery/'));self.assertNotIn('text_sha256',shown)
        self.assertTrue(receipt['read'].startswith('/observations/'))
        from hashlib import sha256
        self.assertEqual(receipt['text_sha256'],sha256(shown['text'].encode('utf-8')).hexdigest())
        self.assertEqual(shown['text'],state['observations'][0]['result']['matches'][0]['content'][:shown['next_offset']])
        self.assertEqual(state,before)
    def test_a_whole_fitting_followup_keeps_sibling_navigation_before_budget_reduction(self):
        helper,state,packet=self.fixture();fitted=fit_tool_window(state,packet,helper.measure);receipt=fitted[2]
        state['calls'].append({'status':'COMPLETED','transport_delivery':receipt})
        operation={'capability':'context.read','arguments':receipt['next_read']}
        kernel.observe(state,operation,context.read(state,operation['arguments']),observer='deterministic:context.read')
        current=latest_delivery(state)
        self.assertEqual(current['following_read'],receipt['following_read'])
        self.assertEqual(context.read(state,current['following_read'])['value'],state['observations'][0]['result']['matches'][1:])
        self.assertEqual(source_delivery(current,state)['following_read'],receipt['following_read'])
    def test_pending_send_or_stale_source_never_restores_sibling_navigation(self):
        for fault in ('pending','pin'):
            helper,state,packet=self.fixture();receipt=fit_tool_window(state,packet,helper.measure)[2]
            state['calls'].append({'status':'ADMISSION_PENDING'if fault=='pending'else'COMPLETED','transport_delivery':receipt})
            operation={'capability':'context.read','arguments':receipt['next_read']}
            kernel.observe(state,operation,context.read(state,operation['arguments']),observer='deterministic:context.read')
            if fault=='pin':state['source_pins']['ui/style.css']='f'*64
            self.assertNotIn('following_read',latest_delivery(state))
    def test_literal_goal_and_typed_criteria_are_not_removed_to_fit(self):
        helper,state,packet=self.fixture();original=deepcopy(packet)
        value=fit_tool_window(state,packet,helper.measure)[0]
        for key in ('goal','frozen_criteria','subject_binding'):self.assertEqual(canonical(value[key]),canonical(original[key]))
        packet['goal']='G'*4000;self.assertIsNone(fit_tool_window(state,packet,helper.measure))
    def test_indexed_root_wrapper_can_be_omitted_without_losing_the_owner_window(self):
        helper,state,_=self.fixture();read=context.child('/observations',state['observations'][0]['id'])+'/result/matches/0/content'
        row=helper.observe_read(state,{'pointer':read,'offset':23,'limit':500})
        packet=helper.packet(state,row);packet['latest_tool_result']['result'].pop('root_ref')
        fitted=fit_tool_window(state,packet,helper.measure);self.assertIsNotNone(fitted)
        self.assertEqual(fitted[2]['read'],read);self.assertEqual(fitted[2]['offset'],23)
        shown=fitted[0]['latest_tool_result']['result']['value']
        self.assertEqual(shown['text'],state['observations'][0]['result']['matches'][0]['content'][23:shown['next_offset']])
    def test_owner_indexed_multi_item_read_retains_only_its_requested_unread_siblings(self):
        helper,state,_=self.fixture();read=context.child('/observations',state['observations'][0]['id'])+'/result/matches'
        for item in state['observations'][0]['result']['matches']:
            item.pop('display_metadata',None);item['content']='n'*245
            item['read']['limit']=245;item['selection']['limit']=245
        row=helper.observe_read(state,{'pointer':read,'offset':0,'limit':3})
        self.assertEqual(row['result']['status'],'INDEXED')
        self.assertEqual(row['result']['cursor']['next_offset'],1)
        packet=helper.packet(state,row);packet['latest_tool_result']['result'].pop('root_ref')
        fitted=fit_tool_window(state,packet,helper.measure);self.assertIsNotNone(fitted)
        following=fitted[2]['following_read']
        self.assertEqual(following,{'pointer':read,'offset':1,'limit':2,'keys':False})


class FeedbackFactoringTests(unittest.TestCase):
    def packet(self):
        helper=coordination.CoordinationFeedbackTests('runTest');state=helper.state()
        work=state['goal_agenda']['obligations'][0]
        row=kernel.observe(state,{'capability':'source.worker','arguments':{
            'artifact_id':'implementation','obligation_id':'work'},'work_obligation_digest':digest(work)},
            {'status':'FAILED','reason':'PROBLEM_EXPLICIT_FAILURE: retained exact diagnosis'},
            observer='deterministic:call_preparation')
        binding=gen.work_reference_binding(state);summary={'status':'FAILED','reason':row['result']['reason']}
        value={'reference_policy':gen.REFERENCE_POLICY,'reference_binding_digest':digest(binding),
            'action_feedback':{'summary':summary,'result_read':'@action_result'},
            'work_attempt':{'result':deepcopy(summary),'read':'@last_worker','requested_provider':'SAAS','provider_observed':False}}
        return state,value
    def test_only_the_same_current_owner_feedback_is_rendered_once(self):
        state,value=self.packet();before=deepcopy(state);workspace._shared_operation_feedback(state,value)
        self.assertNotIn('result',value['work_attempt']);self.assertEqual(value['work_attempt']['result_from'],'DATA.action_feedback.summary')
        self.assertFalse(value['work_attempt']['provider_observed']);self.assertEqual(state,before)
    def test_different_or_unbound_feedback_remains_literal(self):
        for fault in ('meaning','type','binding','address'):
            state,value=self.packet()
            if fault=='meaning':value['work_attempt']['result']['reason']='different failure'
            elif fault=='type':value['work_attempt']['result']['status']=False
            elif fault=='binding':value['reference_binding_digest']='f'*64
            else:value['action_feedback']['result_read']='/observations/other/result'
            expected=deepcopy(value);workspace._shared_operation_feedback(state,value);self.assertEqual(value,expected)


class BoundChoiceMissionTests(unittest.TestCase):
    def test_bound_choices_run_through_real_private_capture_check_repair_and_publication(self):
        class Boundary(cycle.CognitiveBoundary):
            selected_choices=0
            def reason(self,state,call):
                answer=super().reason(state,call);data=prompt_data(call['prompt'])
                if answer['operation']['capability']=='source.worker'and data.get('source_selection_encoding')==worker.TABLE_ENCODING:
                    table=data['coordinate_table'];sources=answer['operation']['arguments']['sources']
                    answer['operation']['arguments']['sources']=[{'choice':next(i for i,row in enumerate(table['rows'])
                        if table['paths'][row[0]]==source['path'])}for source in sources]
                    self.selected_choices+=1
                return answer
        helper=cycle.CognitiveMissionTests('runTest');self.addCleanup(helper.doCleanups)
        host,service,_,start=helper.fixture(coordinator='SAAS');models=Boundary();service.models=models
        original=service._new_call
        def bounded(state,**arguments):
            if arguments['purpose']=='REASON'and gen.work_reference_binding(state):arguments['representation_level']=10
            return original(state,**arguments)
        with patch.object(service,'_new_call',side_effect=bounded):run,_=helper.drive(service,start)
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertGreater(models.selected_choices,0);self.assertEqual(models.worker_turns,2)
        checks=[o['result']['status']for o in run['observations']if o['operation']['capability']=='source.check']
        self.assertIn('FAIL',checks);self.assertIn('PASS',checks)


if __name__=='__main__':unittest.main()
