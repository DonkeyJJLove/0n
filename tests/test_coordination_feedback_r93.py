"""Operational feedback, exact ports and recipient input, independent of a UI goal."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import json, os, unittest

from lion_studio import problem_agenda as agenda, problem_context as context
from lion_studio import problem_generation as generation, problem_kernel as kernel
from lion_studio import problem_worker as worker, problem_coordination_feedback as feedback
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving, model_projection
from lion_studio.problem_tools import catalog
from lion_studio.store import canonical, digest


class CoordinationFeedbackTests(unittest.TestCase):
    def state(self):
        state=kernel.create('feedback-contract','Implement a numerical mapping and preserve its public API',{},catalog())
        state.update(coordination_policy=generation.POLICY,work_dispatch_policy='COORDINATOR_WORK_V1',
            acceptance_policy=agenda.POLICY,state='REASONING',calls=[],source_pins={})
        agenda.plan(state,{'obligations':[
            {'id':'work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['calculate.py'],
                'description':'Implement the specified numeric mapping'},
            {'id':'test','kind':'EVIDENCE','artifact_id':'implementation','depends_on':['work'],
                'description':'Execute positive and negative numeric samples'}]})
        return state

    def failure(self,state,capability='goal.revise',reason='PROBLEM_EXPLICIT_FAILURE: retained exact diagnosis',**arguments):
        return kernel.observe(state,{'capability':capability,'arguments':arguments},
            {'status':'FAILED','reason':reason,'error_type':'ValueError'},
            observer='deterministic:'+capability,epistemic_class='INFER')

    def test_plan_additions_have_a_different_field_from_existing_replacements(self):
        state=self.state();before=deepcopy(state);work=deepcopy(state['goal_agenda']['obligations'][0])
        new={'id':'reference','kind':'SOURCE','target':'reference.json','description':'Read the numeric reference'}
        work['depends_on']=['reference']
        with self.assertRaisesRegex(ValueError,'PROBLEM_GOAL_REVISION_UNKNOWN_ID_USE_PLAN'):
            agenda.revise(state,{'reason':'Add the required reference','obligations':[work,new]})
        self.assertEqual(state,before)
        port=feedback.revision_interface()
        self.assertIn('EXISTING-ID',port['obligations*']);self.assertIn('NEW-ID',port['additions'])
        result=agenda.revise(state,{'reason':'Add the required reference','obligations':[work],'additions':[new]})
        self.assertEqual(result['status'],'PLAN_REVISED')
        self.assertEqual([r['id'] for r in state['goal_agenda']['obligations']],['work','test','reference'])
        self.assertEqual(state['goal_agenda']['obligations'][1],before['goal_agenda']['obligations'][1])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_failed_control_operation_survives_an_older_worker_and_new_input_reads(self):
        state=self.state();work=state['goal_agenda']['obligations'][0]
        kernel.observe(state,{'capability':'source.worker','arguments':{'obligation_id':'work'}},
            {'status':'NO_CHANGES_PROPOSED','needs':['a reference']},observer='deterministic:worker_patch_binding')
        failed=self.failure(state)
        for pointer in ('/problem/goal_agenda/obligations','/problem/goal_agenda/revision_history'):
            operation={'capability':'context.read','arguments':{'pointer':pointer,'limit':1}}
            kernel.observe(state,operation,context.read(state,operation['arguments']),observer='deterministic:context.read')
            value=feedback.action_feedback(state,work)
            self.assertEqual(value['summary']['reason'],failed['result']['reason'])
            self.assertEqual(value['result_read'],'/observations/'+failed['id']+'/result')

    def test_later_success_on_the_same_capability_replaces_the_error(self):
        state=self.state();self.failure(state)
        kernel.observe(state,{'capability':'goal.revise','arguments':{}},{'status':'PLAN_REVISED'},observer='deterministic:goal.revise')
        self.assertIsNone(feedback.action_feedback(state))

    def test_an_unrelated_success_does_not_resolve_the_error(self):
        state=self.state();self.failure(state)
        kernel.observe(state,{'capability':'source.worker','arguments':{}},{'status':'PROPOSED'},observer='deterministic:worker_patch_binding')
        self.assertEqual(feedback.action_feedback(state)['capability'],'goal.revise')

    def test_work_specific_failures_do_not_follow_the_selection_to_another_work(self):
        state=self.state();self.failure(state,'source.worker',obligation_id='different-work')
        self.assertIsNone(feedback.action_feedback(state,state['goal_agenda']['obligations'][0]))

    def test_failure_bound_to_an_old_work_revision_is_not_current_feedback(self):
        state=self.state();work=state['goal_agenda']['obligations'][0]
        operation={'capability':'source.worker','arguments':{'obligation_id':'work'},'work_obligation_digest':digest(work)}
        kernel.observe(state,operation,{'status':'FAILED','reason':'Old work admission failed'},observer='deterministic:call_preparation')
        self.assertIsNotNone(feedback.action_feedback(state,work))
        newer=deepcopy(work);newer['description']='A revised numerical implementation'
        self.assertIsNone(feedback.action_feedback(state,newer))

    def test_negative_behavior_is_not_reclassified_as_an_operation_admission_error(self):
        state=self.state()
        kernel.observe(state,{'capability':'source.check','arguments':{'artifact_id':'implementation'}},
            {'status':'FAIL','reason':'Actual counterexample on this candidate'},observer='deterministic:source.check')
        self.assertIsNone(feedback.action_feedback(state))

    def test_foreign_or_forged_receipts_are_not_owner_feedback(self):
        for change in ('observer','fact','lineage'):
            state=self.state();row=self.failure(state)
            if change=='observer':row['observer']='model:SAAS'
            elif change=='fact':row['result']['reason']='forged'
            else:
                state['selection_policy']='BOUND_ARTIFACT_V1';state['bound_subject']={'selection_digest':'a'*64}
                state['mission_id']='mission-bound';state['context_digest']='b'*64
                row['lineage']={'foreign':True}
            with self.subTest(change=change):self.assertIsNone(feedback.action_feedback(state))

    def test_long_protocol_diagnostic_is_explicitly_indexed_without_clipping_free_text(self):
        state=self.state();row=self.failure(state,reason='PROBLEM_INPUT_NEED: '+'specific retained need '*30)
        value=feedback.action_feedback(state)
        self.assertEqual(value['summary']['reason'],'PROBLEM_INPUT_NEED')
        self.assertIn('FULL_REASON_AT',value['summary']['reason_delivery'])
        self.assertEqual(context.read(state,{'pointer':value['result_read']+'/reason','limit':1000})['value'],row['result']['reason'])
        self.failure(state,reason='A natural language error without a protocol code. '*8)
        self.assertEqual(feedback.action_feedback(state)['summary']['reason'],state['observations'][-1]['result']['reason'])

    def test_projection_does_not_change_knowledge_stalls_effects_or_evidence(self):
        state=self.state();self.failure(state);before=deepcopy(state);evidence=kernel.evidence_digest(state)
        for _ in range(8):feedback.action_feedback(state,state['goal_agenda']['obligations'][0])
        self.assertEqual(state,before);self.assertEqual(kernel.evidence_digest(state),evidence)
        self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')

    def fixture(self):
        import test_worker_inputs_r71 as old
        helper=old.WorkerInputReassessmentTests('runTest');self.addCleanup(helper.doCleanups)
        h,service,models,state,observed=helper.fixture(['an arbitrary external reference'])
        state['work_dispatch_policy']='COORDINATOR_WORK_V1'
        return h,service,models,state,observed

    def test_current_undelivered_reference_acquired_before_the_need_remains_available(self):
        h,service,models,state,old=self.fixture();need=state['source_workflow']['input_needs']['work']
        content='{"coefficient":2,"unit":"exact reference"}\r\n';(h.root/'reference.json').write_bytes(content.encode('utf-8'))
        operation={'capability':'source.read','arguments':{'path':'reference.json','limit':1000}}
        acquired=kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
        # Reconstruct acquisition BEFORE the actual worker attempt; recipient
        # history and exact hashes are unchanged, only chronology differs.
        state['observations'].remove(acquired);state['observations'].insert(state['observations'].index(old),acquired)
        options=worker.delivery_context_options(state,'work')
        self.assertEqual([r['path'] for r in options],['reference.json'])
        retry=deepcopy(old['operation']);retry['arguments']['context_refs']=[options[0]['context_ref']]
        captured=worker.capture(state,retry,service.tools.source)
        self.assertEqual([r['path'] for r in captured['files']],['widgets.css'])
        self.assertEqual(worker.task_data(state,retry,captured)['refs'][options[0]['context_ref']],content)
        self.assertTrue(captured['context_input_windows'][0]['read_only'])
        untouched,receipt=worker.bind_requested_input(state,old['operation'])
        self.assertIsNone(receipt);self.assertEqual(untouched,old['operation'])
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_old_reference_cannot_be_redelivered_after_its_units_were_seen(self):
        h,service,_,state,old=self.fixture();(h.root/'reference.json').write_text('{"coefficient":2}\n')
        operation={'capability':'source.read','arguments':{'path':'reference.json','limit':1000}}
        row=kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
        retry=deepcopy(old['operation']);retry['arguments']['context_refs']=['/observations/'+row['id']+'/result/content']
        captured=worker.capture(state,retry,service.tools.source)
        state['calls'].append({'id':'second-worker','purpose':'SOURCE_WORKER','worker_binding':captured})
        worker.retain_input_need(state,retry,{'needs':['an arbitrary external reference']},'second-worker')
        self.assertEqual(worker.delivery_context_options(state,'work'),[])
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
            worker.capture(state,retry,service.tools.source)

    def test_companion_search_offers_exact_coordinates_without_guessing_a_file_from_need_text(self):
        h,service,_,state,old=self.fixture();(h.root/'reference.json').write_text('{"coefficient":2}\n')
        operation={'capability':'source.search','arguments':{'path':'reference.json','needle':'coefficient'}}
        found=kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.search')
        work=state['goal_agenda']['obligations'][0];before=deepcopy(state)
        offered=feedback.reference_reads(state,work)
        self.assertEqual(offered['source_reads'][0],found['result']['matches'][0]['read'])
        self.assertFalse(offered['complete']);self.assertEqual(state,before)
        found['result']['matches'][0]['content']='forged'
        self.assertIsNone(feedback.reference_reads(state,work))

    def test_stale_reference_search_does_not_offer_current_coordinates(self):
        h,service,_,state,_=self.fixture();(h.root/'reference.json').write_text('{"coefficient":2}\n')
        op={'capability':'source.search','arguments':{'path':'reference.json','needle':'coefficient'}}
        kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.search')
        state['source_pins']['reference.json']='f'*64
        self.assertIsNone(feedback.reference_reads(state,state['goal_agenda']['obligations'][0]))

    def test_every_finite_source_view_keeps_new_failure_and_correct_revision_port(self):
        _,service,_,state,_=self.fixture();failed=self.failure(state)
        for level in (8,9,10):
            _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
                data=model_projection(state),representation_level=level)
            with self.subTest(level=level):
                self.assertEqual(data['action_feedback']['summary']['reason'],failed['result']['reason'])
                self.assertIn('additions',data['interfaces']['goal.revise'])
                self.assertIn('other rows retained',data['interfaces']['goal.revise']['obligations*'])
                self.assertEqual(data['action_feedback']['result_read'],'@action_result')

    def test_last_source_page_has_an_exact_edit_coordinate_offer_after_common_delivery_normalization(self):
        _,service,_,state,_=self.fixture()
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data=model_projection(state),representation_level=9)
        table=data['coordinate_table'];choices=[]
        for values in table['rows']:
            choice={key:value for key,value in zip(table['columns'],values) if value is not None}
            choice['path']=table['paths'][choice.pop('path_index')];choices.append(choice)
        self.assertTrue(choices)
        self.assertTrue(all(row['path']=='widgets.css' for row in choices))
        self.assertTrue(all(row.get('selection')=='CURRENT_FILE' or {'start_line','end_line'}<=set(row) for row in choices))


class CoordinationMissionTests(unittest.TestCase):
    def test_numerical_mission_recovers_failed_revision_and_missing_reference_before_real_verification(self):
        import test_role_context_r89 as numerical
        import test_problem_loop_r16_9_24 as loop
        counters={'bad_revision':0,'read_after_failure':0,'fixed_revision':0,'reference_acquired':0,
            'worker_needs':0,'reference_delivered':0,'feedback_seen':0}
        final=[];original_service=ProblemSolving
        def create(owner,*,models,background):
            service=original_service(owner,models=models,background=background);submit=models.submit
            def controlled(run,call):
                answer=None
                if call['purpose']=='REASON' and run.get('goal_agenda'):
                    work=next(r for r in run['goal_agenda']['obligations'] if r['kind']=='IMPLEMENTATION')
                    new={'id':'numeric-reference','kind':'SOURCE','target':'README.md','description':'Read the declared numeric mapping'}
                    changed=deepcopy(work);changed['depends_on']=['numeric-reference']
                    if not counters['bad_revision']:
                        counters['bad_revision']+=1
                        answer=loop.brief('goal.revise',{'reason':'Add reference dependency','obligations':[changed,new]})
                    elif not counters['read_after_failure']:
                        data=prompt_data(call['prompt'])
                        self.assertIn('PROBLEM_GOAL_REVISION_UNKNOWN_ID_USE_PLAN',data['action_feedback']['summary']['reason'])
                        counters['feedback_seen']+=1;counters['read_after_failure']+=1
                        answer=loop.brief('context.read',{'pointer':'/problem/goal_agenda/obligations/0','limit':1000})
                    elif not counters['fixed_revision']:
                        data=prompt_data(call['prompt']);self.assertIn('action_feedback',data)
                        counters['feedback_seen']+=1;counters['fixed_revision']+=1
                        answer=loop.brief('goal.revise',{'reason':'Use separate typed additions','obligations':[changed],'additions':[new]})
                    elif not counters['reference_acquired']:
                        counters['reference_acquired']+=1
                        answer=loop.brief('source.read',{'path':'README.md','limit':1500})
                    elif counters['worker_needs'] and not counters['reference_delivered']:
                        options=worker.delivery_context_options(run,work['id'])
                        chosen=next(r for r in options if r['path']=='README.md')
                        counters['reference_delivered']+=1
                        answer=loop.brief('source.worker',{'artifact_id':'implementation','obligation_id':work['id'],
                            'provider':'LOCAL','task':'Implement the numeric mapping from this literal reference',
                            'completion':'CONTINUE','sources':[{'path':'calculate.py','selection':'CURRENT_FILE'}],
                            'context_refs':[chosen['context_ref']]})
                elif call['purpose']=='SOURCE_WORKER' and not counters['worker_needs']:
                    counters['worker_needs']+=1;answer={'edits':[],'needs':['the declared numerical reference']}
                elif call['purpose']=='SOURCE_WORKER' and counters['reference_delivered']==1:
                    self.assertTrue(call['worker_binding']['context_input_windows'])
                    counters['reference_delivered']+=1
                if answer is None:return submit(run,call)
                models.calls.append(deepcopy(call));value={'status':'COMPLETED','answer':json.dumps(answer),
                    'receipt':{'id':call['id'],'qualification':'CONTROLLED_MODEL_BOUNDARY;NOT_LIVE_SAAS'}}
                models.results[call['id']]=deepcopy(value);return value
            models.submit=controlled
            advance=service.advance
            def record(*args,**kwargs):
                value=advance(*args,**kwargs);final[:]=[deepcopy(value['run'])];return value
            service.advance=record;return service
        helper=numerical.MathematicalMissionTests('test_numerical_goal_with_registry_artifact_local_worker_real_counterexample_and_publication')
        try:
            with patch.object(numerical,'ProblemSolving',side_effect=create):
                helper.test_numerical_goal_with_registry_artifact_local_worker_real_counterexample_and_publication()
        finally:helper.doCleanups()
        self.assertEqual(counters,{'bad_revision':1,'read_after_failure':1,'fixed_revision':1,'reference_acquired':1,
            'worker_needs':1,'reference_delivered':2,'feedback_seen':2})
        self.assertEqual(final[0]['state'],'RESULT_READY')
        self.assertEqual(final[0]['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        if os.environ.get('LION_R93_SCENARIO_PROOF'):
            Path(os.environ['LION_R93_SCENARIO_PROOF']).write_text(json.dumps({'status':'PASS','counters':counters,
                'outcome':final[0],'new_live_model_calls':0,'new_saas_sends':0,
                'qualification':'CONTROLLED_MODEL_RESPONSES;REAL_PRIVATE_SOURCE_CHECKS_AND_PUBLICATION;NOT_LIVE_SAAS_REASONING'},
                ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':unittest.main()
