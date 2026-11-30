"""Role-context invariants across code, documents, data and capabilities."""
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
import json,unittest
from lion_studio import problem_kernel as kernel,problem_context as context,problem_agenda as agenda
from lion_studio import problem_generation as generation,problem_reconnaissance as recon,problem_input_view as inputs
from lion_studio import problem_cognitive_workspace as workspace
from lion_studio.problem_tools import catalog,action_response_schema
from lion_studio.problem_solving import ProblemSolving,capability_registration,semantic_projection
from lion_studio.problem_prompt_view import selected_delivery
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import canonical,digest
import test_problem_loop_r16_9_24 as loop


class CommonRoleContextTests(unittest.TestCase):
    def fixture(self,kind='code'):
        operator={'requested_product':kind,'literal':{'flag':False,'value':1.0,'missing':None},'note':'pełny zakres'}
        owner={'operator_context':operator,'selection':{'kind':'REGISTRY','id':kind,'revision':7},
            'source_index':[{'path':'reference.txt','sha256':'a'*64}],
            'construction_contract':{'rules':[{'id':str(i),'rule':'Retain the exact declared behavior; no implicit authority. '*8}for i in range(12)]},
            'subject':{'core':{'name':kind,'kind':'artifact','function':'Read the declared purpose. '*80}}}
        state=kernel.create('role-context-'+kind,'Produce the complete requested '+kind,owner,catalog())
        state.update(coordination_policy=generation.POLICY,source_pins={},calls=[])
        packet={'goal':state['goal'],'frozen_criteria':[{'value':False,'number':1.0}],
            'input_context':recon.planning_projection(state,{})['input_context'],
            'subject_binding':{'id':kind,'revision':7,'digest':'d'*64},
            'interfaces':{'context.read':{'pointer*':'exact retained address'}},
            'latest_tool_result':{'capability':'context.read','result':{'value':{'data':[False,1.0,None]}}}}
        return state,packet
    def test_code_document_data_and_capability_views_share_one_owner_context_policy(self):
        for kind in ('code','README-report','dataset','capability-contract'):
            for purpose in ('REASON','PLAN_REVIEW','PLAN_REPAIR','REVIEW'):
                with self.subTest(kind=kind,purpose=purpose):
                    state,packet=self.fixture(kind);old=deepcopy(state);shown=deepcopy(packet)
                    out=workspace.prioritize_delivery(state,packet,purpose)
                    self.assertLess(len(canonical(out)),len(canonical(packet))-4000)
                    for key in ('goal','frozen_criteria','subject_binding','latest_tool_result','interfaces'):
                        self.assertEqual(canonical(out[key]),canonical(packet[key]))
                    self.assertEqual(out['input_context']['operator_context'],state['context']['operator_context'])
                    rule=out['input_context']['construction_contract']
                    actual=context.read(state,{'pointer':rule['read'],'limit':1})
                    self.assertEqual(actual['root_digest'],digest(state['context']['construction_contract']))
                    self.assertIn('UNREAD',rule['delivery'])
                    self.assertEqual(state,old);self.assertEqual(packet,shown)
    def test_unknown_context_fields_remain_literal(self):
        state,packet=self.fixture();packet['input_context']['selected_user_payload']={'exact':'Do not index this'}
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['input_context'],packet['input_context'])
    def test_typed_operator_values_cannot_borrow_another_context_identity(self):
        state,packet=self.fixture();packet['input_context']['operator_context']['literal']['flag']=0
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['input_context'],packet['input_context'])
    def test_substituted_owner_rules_are_not_silently_indexed(self):
        state,packet=self.fixture();packet['input_context']['construction_contract']['rules'][0]['rule']='different rule'
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['input_context'],packet['input_context'])
    def test_an_unrecognized_qualification_object_is_preserved_without_an_exception(self):
        state,packet=self.fixture();packet['input_context']['qualification']={'literal':False}
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['input_context'],packet['input_context'])
    def test_a_foreign_owner_read_address_is_not_normalized(self):
        state,packet=self.fixture();packet['input_context']['read']='/input_context/other'
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['input_context'],packet['input_context'])
    def test_metadata_is_indexed_idempotently_without_making_a_result(self):
        state,packet=self.fixture();first=workspace.prioritize_delivery(state,packet,'REASON')
        self.assertEqual(workspace.prioritize_delivery(state,first,'REASON'),first)
        for key in ('goal_verified','authority_effect','execution_effect','result'):self.assertNotIn(key,first)
    def test_large_selected_context_values_stay_literal(self):
        state,packet=self.fixture('dataset');packet['latest_tool_result']['result']['value']={'rows':[{'v':i,'exact':'value '*100}for i in range(20)]}
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result'],packet['latest_tool_result'])
    def source(self):
        state,packet=self.fixture();text='żółć \\"\n'*400;path='sources/reference.txt';pin=sha256(text.encode()).hexdigest()
        state['source_pins'][path]=pin
        result={'status':'OBSERVED','path':path,'sha256':pin,'content':text,'source_navigation':{'kind':'INDEX'},
            'selection':{'offset':0,'length':len(text),'range_characters':len(text),'range_complete':True},
            'start_line':1,'end_line':400,'total_lines':400,'file_characters':len(text),'file_complete':True,
            'next_read':{'path':path,'offset':len(text),'limit':8000}}
        row=kernel.observe(state,{'capability':'source.read','arguments':{'path':path}},result,observer='deterministic:source.read')
        packet['latest_tool_result']=selected_delivery(state)
        return state,packet,row
    def test_literal_source_delivery_uses_the_same_carrier_in_every_role(self):
        for purpose in ('REASON','PLAN_REVIEW','PLAN_REPAIR','REVIEW'):
            state,packet,row=self.source();out=workspace.prioritize_delivery(state,packet,purpose)['latest_tool_result']
            self.assertEqual(out['result']['content'],row['result']['content'])
            self.assertEqual(out['read'],packet['latest_tool_result']['read']);self.assertEqual(out['result_digest'],digest(row['result']))
            self.assertNotIn('selection',out['result']);self.assertNotIn('next_read',out['result'])
    def test_a_forged_source_literal_cannot_use_a_real_receipt_digest(self):
        state,packet,_=self.source();packet['latest_tool_result']['result']['content']='foreign'
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result'],packet['latest_tool_result'])
    def test_a_stale_source_or_inference_does_not_become_current_delivery(self):
        for change in ('pin','fact','observer'):
            state,packet,row=self.source()
            if change=='pin':state['source_pins'][row['result']['path']]='x'*64
            elif change=='fact':row['fact_digest']='foreign'
            else:row['observer']='model:LOCAL';row['epistemic_class']='INFER'
            self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result'],packet['latest_tool_result'])
    def test_a_source_identity_substitution_is_preserved_for_validation_not_factored(self):
        state,packet,_=self.source();packet['latest_tool_result']['result']['path']='other.txt'
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result'],packet['latest_tool_result'])
    def test_a_model_word_named_selection_does_not_acquire_owner_semantics(self):
        state,packet=self.fixture('dataset');packet['input_context']['selection']={'literal':'selected'}
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['input_context'],packet['input_context'])
    def context_value(self):
        state,packet=self.fixture('dataset')
        state['context']['samples']=[{'flag':False,'number':1.0,'missing':None,'text':'zażółć \\"\n'},'literal tail']
        arguments={'pointer':'/input_context/samples','offset':0,'limit':1,'keys':False}
        result=context.read(state,arguments)
        row=kernel.observe(state,{'capability':'context.read','arguments':arguments},result,observer='deterministic:context.read')
        packet['latest_tool_result']=selected_delivery(state)
        return state,packet,row
    def test_context_wrapper_factoring_preserves_typed_values_root_digest_and_cursor_in_all_roles(self):
        for purpose in ('REASON','PLAN_REVIEW','PLAN_REPAIR','REVIEW'):
            state,packet,row=self.context_value();before=deepcopy(state)
            delivery=workspace.prioritize_delivery(state,packet,purpose)['latest_tool_result']
            self.assertLess(len(canonical(delivery)),len(canonical(packet['latest_tool_result'])))
            for key,item in row['result'].items():
                if key not in {'qualification','ordering','page_units'}:
                    self.assertEqual(canonical(delivery['result'][key]),canonical(item))
            self.assertEqual(delivery['read'],packet['latest_tool_result']['read'])
            self.assertEqual(delivery['result_digest'],digest(row['result']))
            next_page=context.read(state,{'pointer':delivery['result']['root_ref'],
                'offset':delivery['result']['cursor']['next_offset'],'limit':1,'keys':False})
            self.assertEqual(next_page['value'],['literal tail']);self.assertTrue(next_page['cursor']['complete'])
            self.assertEqual(state,before)
    def test_a_context_value_cannot_substitute_false_with_zero_under_a_real_digest(self):
        state,packet,_=self.context_value();packet['latest_tool_result']['result']['value'][0]['flag']=0
        self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result'],packet['latest_tool_result'])
    def test_context_fact_or_cursor_substitution_is_not_factored(self):
        for change in ('fact','observer','cursor','root'):
            state,packet,row=self.context_value()
            if change=='fact':row['fact_digest']='foreign'
            elif change=='observer':row['observer']='model:SAAS';row['epistemic_class']='INFER'
            elif change=='cursor':packet['latest_tool_result']['result']['cursor']['next_offset']=99
            else:packet['latest_tool_result']['result']['root_ref']='/input_context/other'
            self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result'],packet['latest_tool_result'])
    def test_an_irreducible_operator_payload_remains_literal_even_when_large(self):
        state,packet=self.fixture('dataset');operator={'rows':[{'index':i,'literal':'do not discard '*100}for i in range(30)]}
        state['context']['operator_context']=deepcopy(operator);packet['input_context']=recon.planning_projection(state,{})['input_context']
        out=workspace.prioritize_delivery(state,packet,'REASON')
        self.assertEqual(canonical(out['input_context']['operator_context']),canonical(operator))
        self.assertGreater(len(canonical(out)),7000)


class PrerequisiteContextTests(unittest.TestCase):
    def fixture(self,kind='SOURCE'):
        h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=ProblemSolving(h.owner,models=loop.Models([]),background=False)
        state=service.prepare({'id':'generic-prerequisite','description':'Construct the declared result from its exact input',
            'coordinator':'SAAS','review_provider':'SAAS','coordination_policy':generation.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','criteria':[]})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        target='reference.txt'if kind=='SOURCE'else'catalog.required.port'
        agenda.plan(state,{'obligations':[{'id':'input','kind':kind,'target':target,'description':'Read the exact required input'},
            {'id':'other','kind':kind,'target':'second.txt'if kind=='SOURCE'else'other.required.port','description':'A sibling input'},
            {'id':'build','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['result.py'],
                'description':'Produce requested source','depends_on':['input','other']}]})
        service.tools.run(state,{'capability':'goal.inspect','arguments':{'plan_digest':state['goal_agenda']['plan_digest'],
            'verdict':'ACCEPT','assessment':'Controlled future plan opinion, not proof'}})
        state['semantic_cloud']=semantic_projection(state)
        chosen=inputs.focus(state);self.assertIsNotNone(chosen)
        task,packet=inputs.packet(state,{},chosen,'SAAS',capability_registration(state)['current_role_allowed_ids'])
        return h,service,state,packet,chosen
    def test_source_prerequisite_keeps_target_basis_description_and_typed_scope(self):
        _,_,state,packet,chosen=self.fixture();before=deepcopy(state)
        out=workspace.prioritize_delivery(state,packet,'REASON')
        self.assertEqual(out['input_focus']['obligation'],chosen['obligation'])
        self.assertEqual(out['input_focus']['source_basis'],chosen['source_basis'])
        self.assertEqual(out['input_focus']['other_ready_count'],1)
        self.assertNotIn('other_ready_inputs',out['input_focus'])
        self.assertEqual(context.read(state,{'pointer':out['input_focus']['all_obligations_read'],'limit':1})['value'][0]['id'],'input')
        original=action_response_schema(allowed_ids=packet['allowed_action_ids'],focus_ids=['root'],strict_carrier=True)
        self.assertEqual(recon.constrain_read_grammar(original,out),recon.constrain_read_grammar(original,packet))
        self.assertEqual(state,before)
    def test_capability_prerequisite_keeps_its_tool_identity_and_unknown_status(self):
        _,_,state,packet,chosen=self.fixture('CAPABILITY');out=workspace.prioritize_delivery(state,packet,'REASON')
        self.assertEqual(out['input_focus']['obligation'],chosen['obligation'])
        self.assertEqual(out['input_focus']['status'],chosen['status'])
        self.assertIn('capability.discover',out['allowed_action_ids']);self.assertNotIn('source.worker',out['allowed_action_ids'])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')
    def test_foreign_current_prerequisite_is_not_merged_with_real_sibling_metadata(self):
        _,_,state,packet,_=self.fixture();packet['input_focus']['obligation']['target']='foreign.txt'
        out=workspace.prioritize_delivery(state,packet,'REASON');self.assertEqual(out['input_focus'],packet['input_focus'])
        self.assertNotIn('cognitive_workspace_role',out)
    def test_a_divergent_role_capability_list_is_never_removed_as_a_duplicate(self):
        _,_,state,packet,_=self.fixture();packet['capability_registration']['current_role_allowed_ids']=['source.worker']
        out=workspace.prioritize_delivery(state,packet,'REASON')
        self.assertEqual(out['capability_registration'],packet['capability_registration'])
    def test_projection_does_not_change_plan_observations_budgets_or_proof(self):
        _,_,state,packet,_=self.fixture();before=deepcopy(state)
        out=workspace.prioritize_delivery(state,packet,'REASON');self.assertEqual(state,before)
        self.assertNotIn('source.worker',out['allowed_action_ids']);self.assertNotIn('problem.finish',out['allowed_action_ids'])
        self.assertEqual(state['artifacts'],{});self.assertFalse(state.get('goal_verified',False))
    def test_role_instruction_preserves_original_vs_draft_and_unread_boundaries(self):
        for text in ('FULL goal/criteria','PINNED_ORIGINAL','CURRENT_CANDIDATE','input_source_artifact_ids',
                'UNREAD','not implementation/proof/authority','Host review/write'):
            self.assertIn(text,workspace.INPUT_TASK)


class MathematicalMissionTests(unittest.TestCase):
    def test_numerical_goal_with_registry_artifact_local_worker_real_counterexample_and_publication(self):
        from lion_studio import problem_selection as selection,problem_python_verification as checker
        h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        original='def transform(x):\n    return x\n';(h.root/'calculate.py').write_text(original)
        (h.root/'README.md').write_text('The module maps each input to twice that value. Preserve the public transform name.\n')
        original_bytes=(h.root/'calculate.py').read_bytes();documentation_bytes=(h.root/'README.md').read_bytes()
        newline='\r\n'if b'\r\n'in original_bytes else'\n'
        record=h.owner.registry.put({'id':'calculation-module','kind':'source_module','name':'Numeric transform','description':'Double each input'},expected_revision=0)['artifact']
        goal='Implement transform(x) = 2*x in calculate.py; preserve its public name and README.md.'
        def materialize(ref,operator):
            current=h.owner.registry.get(record['id'])['artifact']
            return {'ref':deepcopy(ref),'artifact':current,'identity_ref':current['id'],'core':{'name':'Numeric transform','kind':'source_module'},
                'relations':[],'dependencies':[],'projection_digest':digest(current),'context_digest':digest(operator),'coverage':'SOURCE_BOUND',
                'sources':[{'path':path,'sha256':h.owner.source.read(path)['sha256']}for path in ('calculate.py','README.md')]}
        h.owner.model=SimpleNamespace(fresh_subject=materialize)
        ref={'kind':'REGISTRY','id':record['id'],'revision':record['revision'],'digest':record['digest']};operator={'project_id':'numbers'}
        pinned=selection.from_subject(materialize(ref,operator),'CONFIGURATION')
        class Boundary(loop.Models):
            def __init__(self):super().__init__([]);self.workers=0
            def submit(self,run,call):
                self.calls.append(deepcopy(call));purpose=call['purpose']
                if purpose=='PLAN_REVIEW':answer={'verdict':'ACCEPT','assessment':'One numerical implementation and actual postimage samples; documentation preserved.'}
                elif purpose=='SOURCE_WORKER':
                    self.workers+=1;captured=call['worker_binding']['files'][0]['content']
                    ending='\r\n'if'\r\n'in captured else'\n'
                    replacement=('def transform(x):\n    return '+('3'if self.workers==1 else'2')+'*x\n').replace('\n',ending)
                    answer={'edits':[{'file':0,'match':captured,'replacement':replacement}],'needs':[]}
                elif purpose=='REVIEW':answer={'verdict':'APPROVE','summary':'Controlled independent opinion; executed samples still govern closure.',
                    'findings':[],'blocking_issues':[],'unverified':[]}
                elif purpose=='REASON':
                    observations=run['observations'];reads={o['operation']['arguments'].get('path')for o in observations if o['operation']['capability']=='source.read'}
                    if not run.get('goal_agenda'):
                        unread=next((p for p in ('README.md','calculate.py')if p not in reads),None)
                        answer=(loop.brief('source.read',{'path':unread,'limit':1500})if unread else loop.brief('goal.plan',
                            {'source':{'work':[{'description':'Double each argument, preserving the callable name','paths':['calculate.py']}],
                                'evidence':[{'description':'Observe transform on positive and negative arguments'}]},'data':[]}))
                    else:
                        candidate=run['artifacts'].get('implementation');checks=[o for o in observations if o['operation']['capability']=='source.check'and o['result'].get('behavior')]
                        current=next((o for o in reversed(checks)if o['result'].get('artifact_digest')==digest(candidate)),None)
                        if candidate is None or current and current['result']['status']=='FAIL':
                            work=next(r for r in run['goal_agenda']['obligations']if r['kind']=='IMPLEMENTATION')
                            answer=loop.brief('source.worker',{'artifact_id':'implementation','provider':'LOCAL','obligation_id':work['id'],
                                'task':'Implement 2*x; retain callable name and original documentation','completion':'CONTINUE',
                                'sources':[{'path':'calculate.py','selection':'CURRENT_FILE'}]})
                        elif current is None:
                            eid=next(r['id']for r in run['goal_agenda']['obligations']if r['kind']=='EVIDENCE')
                            answer=loop.brief('source.check',{'artifact_id':'implementation','behavior_provider':checker.POLICY,'obligation_ids':[eid],
                                'configuration':{'path':'calculate.py','function':'transform','cases':[{'id':eid,'function':'transform','args':[n],
                                    'predicate':{'op':'equals','value':2*n}}for n in (3,-2)]}})
                        else:answer=loop.brief('problem.finish',{'artifact_id':'implementation','summary':'Numerical samples on exact current candidate pass'})
                else:raise AssertionError(purpose)
                result={'status':'COMPLETED','answer':json.dumps(answer),'receipt':{'id':call['id'],'qualification':'CONTROLLED_MODEL_BOUNDARY'}}
                self.results[call['id']]=deepcopy(result);return result
        models=Boundary();service=ProblemSolving(h.owner,models=models,background=False)
        prepared=service.prepare({'id':'math-universality','description':goal,'ref':ref,'context':operator,'criteria':[],
            'selection_policy':selection.POLICY,'selection':{k:pinned[k]for k in ('origin','context_digest','selection_digest')},
            'coordinator':'SAAS','review_provider':'SAAS','coordination_policy':generation.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','work_dispatch_policy':'COORDINATOR_WORK_V1',
            'budget':{'max_steps':64,'max_model_calls':128}})['run']
        start=service.start({'id':prepared['id'],'expected_digest':prepared['digest']})['run'];states=[]
        for _ in range(120):
            run=service.advance(start['id'])['run'];states.append(deepcopy(run))
            if run['state']in kernel.TERMINAL|{'OUTCOME_UNKNOWN'}:break
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED');self.assertEqual(models.workers,2)
        statuses=[o['result']['status']for o in run['observations']if o['operation']['capability']=='source.check']
        self.assertIn('FAIL',statuses);self.assertIn('PASS',statuses)
        self.assertTrue(all(s['goal']==goal and s['bound_subject']==start['bound_subject']for s in states))
        self.assertTrue(all((c.get('transport_preflight')or{}).get('characters',0)<=7000 for c in models.calls))
        self.assertEqual((h.root/'calculate.py').read_text(),'def transform(x):\n    return 2*x\n')
        self.assertEqual((h.root/'calculate.py').read_bytes(),'def transform(x):\n    return 2*x\n'.replace('\n',newline).encode())
        self.assertEqual((h.root/'README.md').read_bytes(),documentation_bytes)
        self.assertEqual((h.root/'README.md').read_text(),'The module maps each input to twice that value. Preserve the public transform name.\n')
        self.assertFalse(run['goal_verified']);self.assertTrue(run['declared_outcome_verified'])
