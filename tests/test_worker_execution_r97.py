"""Bounded execution repair, real private owners, controlled model boundaries."""
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch
import json, unittest

from lion_studio import problem_agenda as agenda, problem_kernel as kernel, problem_generation as generation
from lion_studio import problem_worker as worker, problem_spans as spans, problem_worker_repair as repair
from lion_studio import problem_coordination_feedback as feedback, problem_source_navigation as navigation
from lion_studio import problem_context as context
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.problem_solving import ProblemSolving, model_projection
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as base


class WorkerExecutionTests(unittest.TestCase):
    def fixture(self, text='def calculate(x):\n    return x + 1\n'):
        h=base.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        (h.root/'calculate.py').write_bytes(text.encode())
        (h.root/'reference.json').write_bytes(b'{"increment":2}\n')
        models=base.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'unit-repair','description':'Increment every input by two, preserving the public function.',
            'coordination_policy':generation.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordinator':'SAAS','criteria':[],'budget':{'max_steps':40,'max_model_calls':80}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        agenda.plan(state,{'obligations':[
            {'id':'work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['calculate.py'],
                'depends_on':['reference'],'description':'Implement the numeric increment using the reference; preserve the function.'},
            {'id':'reference','kind':'SOURCE','target':'reference.json','description':'Read the actual numeric reference'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'implementation','depends_on':['work'],
                'description':'Evaluate positive and negative inputs on the current implementation'}]})
        self.approve(service,state)
        for name in ('calculate.py','reference.json'):
            operation={'capability':'source.read','arguments':{'path':name,'limit':1500}}
            kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
        return h,service,models,state

    def approve(self,service,state):
        service.tools.run(state,{'capability':'goal.inspect','arguments':{'plan_digest':state['goal_agenda']['plan_digest'],
            'verdict':'ACCEPT','assessment':'Controlled current plan review; not implementation evidence.'}})

    def operation(self,state):
        work=state['goal_agenda']['obligations'][0]
        return {'capability':'source.worker','work_obligation_digest':digest(work),
            'arguments':{'artifact_id':'implementation','obligation_id':'work','provider':'LOCAL',
                'task':'Implement one numeric increment step.','sources':[{'path':'calculate.py','selection':'CURRENT_FILE'}],
                'completion':'CONTINUE'}}

    def worker_failure(self,state,*,status='FAILED',reason='PROBLEM_LITERAL_MATCH_NOT_UNIQUE_OR_ABSENT',diagnostic=None):
        return kernel.observe(state,self.operation(state),{'status':status,'reason':reason,
            **({'binding_diagnostic':diagnostic} if diagnostic else {})},observer='deterministic:worker_patch_binding')

    def test_truncation_remains_visible_after_reads_and_is_delivered_to_the_worker(self):
        _,service,_,state=self.fixture();self.worker_failure(state,status='TRUNCATED',reason='RUNTIME_MODEL_OUTPUT_TRUNCATED')
        op={'capability':'context.read','arguments':{'pointer':'/problem/goal_agenda','limit':1}}
        kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')
        work=state['goal_agenda']['obligations'][0]
        self.assertEqual(feedback.action_feedback(state,work)['summary']['status'],'TRUNCATED')
        operation=self.operation(state);binding=worker.capture(state,operation,service.tools.source)
        supplied=worker.task_data(state,operation,binding)
        self.assertEqual(supplied['feedback'][-1]['failure']['status'],'TRUNCATED')
        self.assertIsNotNone(repair.failure(state,work))

    def test_repair_affordances_do_not_change_stalls_budget_evidence_or_source(self):
        _,_,models,state=self.fixture();self.worker_failure(state)
        before=deepcopy(state);work=state['goal_agenda']['obligations'][0];evidence=kernel.evidence_digest(state)
        for _ in range(5):
            self.assertTrue(repair.view(state,work)['sources'])
            self.assertTrue(generation.source_selections(state,'implementation',['calculate.py']))
        self.assertEqual(state,before);self.assertEqual(kernel.evidence_digest(state),evidence)
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_wrong_work_forged_receipt_and_stale_lineage_cannot_choose_repair_mode(self):
        for mutation in ('work','fact','observer','lineage','policy'):
            _,_,_,state=self.fixture();row=self.worker_failure(state);work=state['goal_agenda']['obligations'][0]
            if mutation=='work':work['description']='Different work meaning'
            elif mutation=='fact':row['result']['reason']='PROBLEM_LITERAL_FORGED'
            elif mutation=='observer':row['observer']='model:LOCAL'
            elif mutation=='lineage':
                row['lineage']={'foreign':True};state['selection_policy']='BOUND_ARTIFACT_V1'
                state['bound_subject']={'selection_digest':'a'*64};state['mission_id']='controlled-bound-mission'
            else:state.pop('coordination_policy')
            with self.subTest(mutation=mutation):self.assertIsNone(repair.failure(state,work))

    def test_later_delivery_replaces_a_failure_without_reusing_it_as_goal_proof(self):
        _,_,_,state=self.fixture();self.worker_failure(state);work=state['goal_agenda']['obligations'][0]
        kernel.observe(state,self.operation(state),{'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        self.assertIsNone(repair.failure(state,work));self.assertIsNone(feedback.action_feedback(state,work))
        self.assertFalse(agenda.closure(state)['ready']);self.assertFalse(state['goal_verified'])

    def test_bounded_choices_preserve_line_relative_offsets_and_work_scope(self):
        text='# prefix\n'+('def calculate(x): return x + 1\n'*100)
        _,service,_,state=self.fixture(text)
        self.worker_failure(state,reason='PROBLEM_LITERAL_END_MATCH_RANGE: at most 1800 captured characters',
            diagnostic={'path':'calculate.py','match_start_offset':1000,'span_characters':2400})
        work=state['goal_agenda']['obligations'][0];choices=repair.choices(state,work)
        self.assertEqual(len(choices),1);choice=choices[0]
        self.assertEqual(choice['path'],'calculate.py');self.assertLessEqual(choice['limit'],900)
        self.assertEqual(choice['offset'],900)
        operation=self.operation(state);operation['arguments']['sources']=choices
        captured=worker.capture(state,operation,service.tools.source)
        self.assertEqual(captured['files'][0]['content'],text[900:1500])
        self.assertEqual(captured['files'][0]['start_offset'],900)

    def test_stale_or_forbidden_pages_do_not_produce_edit_choices(self):
        for change in ('pin','forbidden','fact'):
            _,_,_,state=self.fixture();self.worker_failure(state);work=state['goal_agenda']['obligations'][0]
            row=next(r for r in state['observations']if r['result'].get('path')=='calculate.py')
            if change=='pin':state['source_pins']['calculate.py']='f'*64
            elif change=='fact':row['result']['content']='forged'
            else:row['result']['path']='TESTS\\FIXTURES\\AUTOMATIC_CONTEXT_R16_7_5.HTML'
            with self.subTest(change=change):self.assertEqual(repair.choices(state,work),[])

    def test_compact_and_final_transport_keep_the_bounded_choice_over_a_full_file(self):
        _,service,_,state=self.fixture('# padding\n'*320+'def calculate(x): return x + 1\n');self.worker_failure(state)
        from lion_studio.problem_semantics import build
        state['semantic_cloud']=build(state)
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=model_projection(state),representation_level=9)
        self.assertNotIn('admission_failure',call)
        supplied=prompt_data(call['prompt']);table=supplied['coordinate_table']
        values=dict(zip(table['columns'],table['rows'][0]))
        self.assertIsNone(values['selection']);self.assertLessEqual(values['limit'],900)
        self.assertNotIn('inputs=',supplied['interfaces']['source.worker'])
        brief={'focus':'root','reason':'Select a bounded new proposal.','operation':{'role':'worker','capability':'source.worker',
            'arguments':{'artifact_id':'@artifact','obligation_id':'@work','provider':'LOCAL',
                'task':'Implement one numeric step.','sources':[{'choice':0}],'completion':'CONTINUE'}}}
        final=navigation.transport_packet(state,supplied)
        from lion_studio.cognitive_prompt import cognitive_prompt
        prompt,_=cognitive_prompt(navigation.TRANSPORT_INSTRUCTION,final,mission_id=state['program']['mission_id'],
            call_id=call['id'],provider='SAAS',operator_goal=state['goal'])
        final_call={**call,'prompt':prompt}
        lowered,_=generation.lower_references(state,final_call,brief)
        self.assertLessEqual(lowered['operation']['arguments']['sources'][0]['limit'],900)

    def test_no_public_worker_port_advertises_the_nonexistent_inputs_argument(self):
        _,service,_,state=self.fixture();self.worker_failure(state)
        for level in (8,9,10,11):
            _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
                data=model_projection(state),representation_level=level)
            self.assertNotIn('inputs=',data['interfaces']['source.worker'])
        self.assertNotIn('inputs=',generation.reference_worker_port(4,True))

    def test_unrecognized_repair_metadata_is_not_silently_indexed(self):
        _,service,_,state=self.fixture();self.worker_failure(state)
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data=model_projection(state),representation_level=8)
        data['worker_repair']['operator_annotation']='Keep this unknown literal value.'
        projected=navigation.compact_packet(state,data)
        self.assertEqual(projected['worker_repair'],data['worker_repair'])

    def test_new_worker_call_uses_unit_protocol_without_replaying_rejected_output(self):
        h,service,models,state=self.fixture();self.worker_failure(state);self.approve(service,state)
        kernel.reserve(state,base.brief('source.worker',self.operation(state)['arguments']))
        from lion_studio.problem_semantics import build
        state['semantic_cloud']=build(state)  # Bind fixture observations as advance() does before preparation.
        call=service._prepare_call(state)
        self.assertEqual(call['worker_span_policy'],spans.UNIT_POLICY)
        data=prompt_data(call['prompt']);self.assertEqual(data['patch_protocol'],spans.UNIT_POLICY)
        self.assertNotIn('content',data['files'][0]);self.assertTrue(data['edit_units']['rows'])
        self.assertEqual(data['goal'],state['goal']);self.assertEqual(data['work_obligation'],state['goal_agenda']['obligations'][0])
        self.assertEqual(models.calls,[]);self.assertEqual((h.root/'calculate.py').read_text(),'def calculate(x):\n    return x + 1\n')

    def test_unit_replacement_retains_a_real_candidate_but_does_not_write_source_or_prove_work(self):
        h,service,_,state=self.fixture();op=self.operation(state);binding=worker.capture(state,op,service.tools.source)
        result=worker.accept(state,op,binding,json.dumps({'edits':[{'unit':0,
            'replacement':'def calculate(x):\n    return x + 2\n'}],'needs':[]}),service.tools,policy=spans.UNIT_POLICY)
        self.assertEqual(result['status'],'PROPOSED');self.assertIn('implementation',state['artifacts'])
        self.assertIn('return x + 2',state['artifacts']['implementation']['value']['changes'][0]['content'])
        self.assertIn('return x + 1',(h.root/'calculate.py').read_text());self.assertEqual(state['source_effect'],'NONE')
        self.assertFalse(agenda.closure(state)['ready'])

    def test_unit_mode_rejects_old_literal_port_foreign_units_overlap_and_oversize(self):
        files=[{'path':'calculate.py','start_offset':0,'content':'def calculate(x): return x + 1\n'}]
        for edits in ([{'file':0,'match':'1','replacement':'2'}], [{'unit':True,'replacement':'x'}],
                [{'unit':1,'replacement':'x'}], [{'unit':0,'replacement':'x'*4001}],
                [{'unit':0,'replacement':'x'},{'unit':0,'replacement':'y'}]):
            with self.subTest(edits=str(edits)[:80]),self.assertRaises(ValueError):spans.resolve_units({'edits':edits,'needs':[]},files)

    def test_capture_is_revalidated_after_generation_before_any_candidate_change(self):
        h,service,_,state=self.fixture();op=self.operation(state);binding=worker.capture(state,op,service.tools.source)
        (h.root/'calculate.py').write_bytes(b'def calculate(x): return x + 99\n');before=deepcopy(state)
        with self.assertRaises(ValueError):
            worker.accept(state,op,binding,'{"edits":[],"needs":[]}',service.tools,policy=spans.UNIT_POLICY)
        self.assertEqual(state,before);self.assertEqual(state['artifacts'],{})

    def test_whole_unit_can_create_a_new_file_without_inventing_a_literal(self):
        files=[{'path':'new.py','start_offset':0,'content':'','new_file':True}]
        changes,_=spans.resolve_units({'edits':[{'unit':0,'replacement':'VALUE=2\n'}],'needs':[]},files)
        self.assertEqual(changes,{'new.py':[(0,0,'VALUE=2\n')]})

    def test_unit_wire_bytes_preserve_unicode_crlf_and_each_unmodified_source_unit(self):
        text=('# żółć\r\n'*170)+'VALUE=1\r\n';files=[{'path':'unicode.py','start_offset':17,'content':text}]
        packet=worker.unit_packet({'files':files,'goal':'Retain Unicode and newlines','task':'One bounded unit'},files)
        self.assertEqual(''.join(r[4]for r in packet['edit_units']['rows']),text)
        replacement=packet['edit_units']['rows'][0][4].replace('żółć','opis',1)
        result,_=spans.resolve_units({'edits':[{'unit':0,'replacement':replacement}],'needs':[]},files)
        self.assertEqual(result['unicode.py'][0],(17,packet['edit_units']['rows'][0][3],replacement))

    def test_search_literal_delivery_counts_as_input_without_any_edit_scope(self):
        _,service,_,state=self.fixture();op={'capability':'source.search','arguments':{'path':'reference.json','needle':'increment'}}
        found=kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.search')
        ref=context.child('/observations',found['id'])+'/result/matches/0/content'
        incoming=self.operation(state);incoming['arguments']['context_refs']=[ref]
        binding=worker.capture(state,incoming,service.tools.source);data=worker.task_data(state,incoming,binding)
        self.assertEqual([f['path']for f in binding['files']],['calculate.py'])
        self.assertEqual(binding['context_input_windows'][0]['path'],'reference.json')
        self.assertNotIn('unread_reference_inputs',data);self.assertEqual(data['refs'][ref],'{"increment":2}\n')

    def test_older_unique_search_receipt_has_exact_coordinates_but_ambiguous_one_does_not(self):
        _,service,_,state=self.fixture();op={'capability':'source.search','arguments':{'path':'reference.json','needle':'increment'}}
        found=kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.search')
        ref=context.child('/observations',found['id'])+'/result/matches/0/content';match=found['result']['matches'][0]
        match.pop('start_offset');match.pop('end_offset');found['fact_digest']=kernel.observation_fact_digest(found)
        self.assertEqual(worker.source_context_windows(state,[ref])[0]['start_offset'],0)
        match['content']='increment increment';match['selection']['limit']=len(match['content'])
        found['fact_digest']=kernel.observation_fact_digest(found)
        self.assertEqual(worker.source_context_windows(state,[ref]),[])

    def test_search_result_forgery_stale_pin_and_physical_change_cannot_reach_a_worker(self):
        for mutation in ('fact','pin','physical'):
            h,service,_,state=self.fixture();op={'capability':'source.search','arguments':{'path':'reference.json','needle':'increment'}}
            found=kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.search')
            ref=context.child('/observations',found['id'])+'/result/matches/0/content'
            if mutation=='fact':found['result']['matches'][0]['content']='invented'
            elif mutation=='pin':state['source_pins']['reference.json']='f'*64
            else:(h.root/'reference.json').write_bytes(b'{"increment":9}\n')
            with self.subTest(mutation=mutation):
                if mutation=='physical':
                    incoming=self.operation(state);incoming['arguments']['context_refs']=[ref]
                    with self.assertRaisesRegex(ValueError,'CONTEXT_SOURCE_CHANGED'):worker.capture(state,incoming,service.tools.source)
                else:self.assertEqual(worker.source_context_windows(state,[ref]),[])

    def test_v7_measures_and_invokes_identical_typed_output_and_reserves_worker_capacity(self):
        import test_local_model_invocations_r16_9_2 as inv
        from lion_studio.local_cognitive_capacity import FLOORS
        h=inv.LocalModelInvocationTests();h.setUp();self.addCleanup(h.doCleanups);h.context_tokens=8192
        files=[{'path':'calculate.py','start_offset':0,'content':'VALUE=1\n'}]
        data=worker.unit_packet({'files':files,'goal':'Increment the value','task':'One bound change'},files)
        prompt,_=cognitive_prompt(spans.UNIT_INSTRUCTION,data,mission_id='mission',call_id='unit-worker',provider='LOCAL')
        h.response['choices']=[{'message':{'content':'{"edits":[],"needs":[]}'},'finish_reason':'stop'}]
        result=h.bridge.invoke_model({**h.arguments('unit-worker'),'message':prompt,'instruction_profile':'SOURCE_WORKER_V7'})
        self.assertEqual(result['status'],'COMPLETED');self.assertEqual(FLOORS['SOURCE_WORKER_V7'],2048)
        sent=h.generations()[0][2];measured=next(data for _,path,data in h.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],spans.unit_schema(data['edit_units']))


class ExecutionMissionTests(unittest.TestCase):
    def test_format_failure_then_unit_patch_real_fail_repair_pass_publication_and_private_git(self):
        self.cycle('LOCAL')

    def test_saas_unit_worker_uses_the_same_owners_and_preserves_the_explicit_provider(self):
        self.cycle('SAAS')

    def cycle(self,unit_provider):
        import test_cognitive_mission_r86 as cycle
        from lion_studio.development_git import DevelopmentGit
        h=cycle.CognitiveMissionTests('runTest');self.addCleanup(h.doCleanups)
        original_prepare=ProblemSolving.prepare;original_submit=cycle.CognitiveBoundary.submit
        original_reason=cycle.CognitiveBoundary.reason
        seen=[]
        def prepare(service,body):return original_prepare(service,{**body,'version_control':'GIT_REVIEW_V1'})
        def reason(boundary,run,call):
            result=original_reason(boundary,run,call);op=result.get('operation',{})
            if op.get('capability')=='source.worker':
                work=next(r for r in run['goal_agenda']['obligations']if r['kind']=='IMPLEMENTATION')
                if repair.failure(run,work):
                    op['arguments'].update(sources=repair.choices(run,work),provider=unit_provider,
                        task='Implement the two small captured consumer functions using the bound unit port; retain the reference owner.')
            return result
        def submit(boundary,run,call):
            if call['purpose']!='SOURCE_WORKER':return original_submit(boundary,run,call)
            seen.append(call['worker_span_policy'])
            if len(seen)==1:
                answer={'edits':[{'file':0,'match':'NONEXISTENT_EXACT_LITERAL','replacement':'invalid'}],'needs':[]}
            elif len(seen)==2:
                self.assertEqual(call['worker_span_policy'],spans.UNIT_POLICY);boundary.worker_turns+=1
                self.assertEqual(call['provider'],unit_provider)
                data=prompt_data(call['prompt'])
                answer={'edits':[{'unit':r[0],'replacement':'def appearance():\n    return "wrong-style"\n'}
                    for r in data['edit_units']['rows']],'needs':[]}
            else:return original_submit(boundary,run,call)
            boundary.calls.append(deepcopy(call));value={'status':'COMPLETED','answer':json.dumps(answer),
                'receipt':{'qualification':'CONTROLLED_MODEL_OUTPUT;NO_LIVE_INFERENCE','id':call['id']}}
            boundary.results[call['id']]=deepcopy(value);return value
        with patch.object(ProblemSolving,'prepare',prepare),patch.object(cycle.CognitiveBoundary,'submit',submit),\
                patch.object(cycle.CognitiveBoundary,'reason',reason):
            host,service,models,start=h.fixture(coordinator='SAAS');run,_=h.drive(service,start)
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(seen,[spans.LITERAL_POLICY,spans.UNIT_POLICY,spans.LITERAL_POLICY])
        checks=[o['result']['status']for o in run['observations']if o['operation']['capability']=='source.check']
        self.assertIn('FAIL',checks);self.assertIn('PASS',checks)
        self.assertEqual(run['git_finalization']['state'],'COMPLETE')
        review=run['git_review'];git=DevelopmentGit(host.owner)
        self.assertEqual(git.ref(review['integration_ref']),review['integration_commit'])
        self.assertFalse(run['git_finalization']['automatic_deploy'])
        for name in cycle.TARGETS:self.assertIn('return "compass"',(host.root/name).read_text())


if __name__=='__main__':unittest.main()
