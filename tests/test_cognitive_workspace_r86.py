"""Current role input outranks background INFER, with exact retained owners."""
from copy import deepcopy
import unittest

from lion_studio.problem_cognitive_workspace import prioritize_delivery,INTAKE_TASK,DIAGNOSTIC_TASK,_literal_table
from lion_studio.communication_contracts import pointer
from lion_studio.store import canonical,digest
from lion_studio import problem_context,problem_kernel


class CognitiveWorkspaceTests(unittest.TestCase):
    def fixture(self):
        inference='Prior interpretation remains revisable. '*10
        assessment='The plan confuses acquisition, implementation and post-change evidence. '*22
        result={'plan_digest':'current-plan','verdict':'REVISE','assessment':assessment}
        row={'id':'assessment/with~escapes','observer':'deterministic:goal.inspect',
            'operation':{'capability':'goal.inspect'},'result':deepcopy(result)}
        state={'briefs':[{'value':{'reason':inference}}],
            'goal_agenda':{'plan_digest':'current-plan'},'model_plan_reviews':{'current-plan':deepcopy(result)},
            'observations':[row]}
        packet={'goal':'Ujednolić grafikę trzech paneli; zachować ich zachowanie.',
            'frozen_criteria':[{'id':'exact','predicate':{'op':'eq','value':False}}],
            'input_context':{'operator_context':{'literal':'Do not remove this context.','nested':{'prior_model_inference':inference}}},
            'subject_binding':{'selected_artifact':{'id':'selected-A','revision':7,'digest':'a'*64}},
            'prior_model_inference':{'read':'/problem/briefs/0/value','shown':{'reason':inference},'unread':[]},
            'previous_assessment':{'verdict':'REVISE','assessment':assessment},
            'latest_tool_result':{'capability':'source.read','result':{'content':'Selected source literal. '*120}},
            'repair_port':'ROOT closed typed amendment grammar; retain exactly',
            'plan':{'columns':['row','kind','depends_on','paths'],'rows':[['r0','IMPLEMENTATION',[],['a.css']],['r1','EVIDENCE',['r0'],None]]}}
        return state,packet

    def test_protected_operator_selected_input_and_grammar_survive_exactly(self):
        state,packet=self.fixture();old_state=deepcopy(state);old_packet=deepcopy(packet)
        projected=prioritize_delivery(state,packet,'PLAN_REPAIR')
        for key in ('goal','frozen_criteria','input_context','subject_binding','latest_tool_result','repair_port','plan'):
            self.assertEqual(projected[key],packet[key],key)
        self.assertEqual(state,old_state);self.assertEqual(packet,old_packet)
        self.assertLess(len(canonical(projected)),len(canonical(packet))-1000)

    def test_inference_only_indexes_a_real_verified_brief_address(self):
        state,packet=self.fixture();projected=prioritize_delivery(state,packet,'REASON')
        self.assertEqual(projected['prior_model_inference']['read'],'/problem/briefs/0/value')
        self.assertIn('UNREAD',projected['prior_model_inference']['delivery'])
        self.assertNotIn('shown',projected['prior_model_inference'])
        self.assertEqual(projected['previous_assessment'],packet['previous_assessment'])

    def test_unknown_or_substituted_inference_is_not_silently_removed(self):
        for change in ('address','text','rejected','index'):
            state,packet=self.fixture()
            if change=='address':packet['prior_model_inference']['read']='/input_context/operator_context'
            elif change=='text':packet['prior_model_inference']['shown']['reason']='different private meaning'
            elif change=='rejected':state['briefs'][0]['rejected']='historical'
            else:packet['prior_model_inference']['read']='/problem/briefs/4/value'
            self.assertEqual(prioritize_delivery(state,packet,'REASON'),packet,change)

    def test_assessment_reference_resolves_exact_original_unicode_text(self):
        state,packet=self.fixture();packet['previous_assessment']['assessment']+='ą'
        state['model_plan_reviews']['current-plan']['assessment']+='ą'
        state['observations'][0]['result']['assessment']+='ą'
        projected=prioritize_delivery(state,packet,'PLAN_REPAIR')
        selected=projected['previous_assessment']['assessment']
        root={'observations':{row['id']:row for row in state['observations']}}
        self.assertEqual(pointer(root,selected['read']),packet['previous_assessment']['assessment'])
        self.assertEqual(selected['digest'],digest(pointer(root,selected['read'])))
        self.assertIn('UNREAD',selected['delivery']);self.assertEqual(projected['previous_assessment']['verdict'],'REVISE')

    def test_stale_plan_or_missing_owner_observation_does_not_index_assessment(self):
        for change in ('plan','observation','text','verdict','observer'):
            state,packet=self.fixture()
            if change=='plan':state['goal_agenda']['plan_digest']='successor-plan'
            elif change=='observation':state['observations']=[]
            elif change=='text':state['observations'][0]['result']['assessment']='different'
            elif change=='verdict':state['model_plan_reviews']['current-plan']['verdict']='ACCEPT'
            else:state['observations'][0]['observer']='model:untrusted'
            projected=prioritize_delivery(state,packet,'PLAN_REPAIR')
            self.assertEqual(projected['previous_assessment'],packet['previous_assessment'],change)

    def test_projection_is_idempotent_and_cannot_create_proof_or_authority(self):
        state,packet=self.fixture();first=prioritize_delivery(state,packet,'PLAN_REPAIR')
        self.assertEqual(prioritize_delivery(state,first,'PLAN_REPAIR'),first)
        self.assertNotIn('goal_verified',first);self.assertNotIn('authority_effect',first)
        self.assertNotIn('result',first)

    def test_intake_frees_capacity_without_losing_requested_source_window(self):
        state,packet=self.fixture();before=len(canonical(packet));projected=prioritize_delivery(state,packet,'REASON')
        saved=before-len(canonical(projected))
        self.assertGreater(saved,250)
        self.assertEqual(projected['latest_tool_result']['result']['content'],packet['latest_tool_result']['result']['content'])
        self.assertLess(len(INTAKE_TASK),550)
        for term in ('FULL goal/criteria','all named components','GROUP /problem/initial_plan_port/schema',
                '/problem/catalog/<capability>/input_schema','post-change falsifiers','UNREAD','not proof/authority'):
            self.assertIn(term,INTAKE_TASK)

    def diagnosis_fixture(self):
        artifact={'id':'implementation','kind':'SOURCE_CHANGES','value':{'changes':[
            {'path':'navigator.py','content':'def appearance():\n return "wrong-style"\n'},
            {'path':'menu.py','content':'def appearance():\n return "wrong-style"\n'}]}}
        cases=[{'case':'evidence:0','function':'appearance','observed':'wrong-style',
            'path':path,'predicate':{'op':'equals','value':'compass'},'sample_index':n,'status':'FAIL'}
            for n,path in enumerate(('navigator.py','menu.py'))]
        observed={'id':'check/owner~1','observer':'deterministic:source.check','epistemic_class':'OBS',
            'operation':{'capability':'source.check','arguments':{'artifact_id':'implementation',
                'configuration':{'cases':cases},'obligation_ids':['evidence:0']}},
            'result':{'status':'FAIL','artifact_id':'implementation','artifact_digest':digest(artifact),
                'behavior':{'status':'FAIL','cases':cases}}}
        observed['fact_digest']=problem_kernel.observation_fact_digest(observed)
        original={'id':'source/owner~2','observer':'deterministic:source.read','epistemic_class':'OBS',
            'operation':{'capability':'source.read','arguments':{'path':'navigator.py'}},
            'result':{'path':'navigator.py','sha256':'a'*64,'content':'original body','start_line':1,'end_line':1}}
        original['fact_digest']=problem_kernel.observation_fact_digest(original)
        duplicate=deepcopy(original);duplicate['id']='source/duplicate'
        description='Compare actual consumer appearances with the Compass reference. '*25
        state={'artifacts':{'implementation':artifact},'observations':[original,duplicate,observed],
            'source_pins':{'navigator.py':'a'*64},'source_workflow':{'artifact_id':'implementation'},
            'goal_agenda':{'obligations':[{'id':'evidence:0','description':description}]}}
        ref=problem_context.child('/observations',observed['id'])
        source_ref=problem_context.child('/observations',original['id'])+'/result'
        packet={'goal':'Match Compass, preserve every panel behavior.','frozen_criteria':[{'description':description}],
            'input_context':{'operator_context':{'description':description}},
            'subject_binding':{'id':'selected','revision':7},'artifact_id':'implementation',
            'bound_source_assets':deepcopy(artifact['value']['changes']),
            'verification_focus':{'artifact_ids':['implementation'],'obligation_ids':['evidence:0']},
            'verification_failure_focus':{'observation_refs':[observed['id']]},
            'obligations':[{'id':'evidence:0','description':description}],
            'interfaces':{'source.worker':{'provider':['LOCAL','SAAS'],'required':['artifact_id','sources','task']}},
            'allowed_action_ids':['source.worker','goal.revise','context.read'],
            'original_source_refs':[{'path':'navigator.py','sha256':'a'*64,'read':source_ref},
                {'path':'navigator.py','sha256':'a'*64,'read':problem_context.child('/observations',duplicate['id'])+'/result'}],
            'original_source_reads':[{'capability':'source.read','arguments':{'path':'navigator.py'}}],
            'source_workspace':{'artifact_id':'implementation','candidate_digest':digest(artifact)},
            'current_check_attempts':[{'observation_ref':observed['id'],'fact_digest':observed['fact_digest'],
                'status':'FAIL','behavior_status':'FAIL','measurement_status':'UNSPECIFIED',
                'failure_details':{'reason':None,'error_type':None,'findings':[],
                    'cases':problem_context.window(cases,ref+'/result/behavior/cases',1000)},
                'metadata':'Repeated automatic receipt carrier. '*40}]}
        return state,packet

    def test_failed_candidate_keeps_exact_counterexample_code_and_protected_inputs(self):
        state,packet=self.diagnosis_fixture();old=deepcopy(state)
        projected=prioritize_delivery(state,packet,'REASON')
        self.assertEqual(projected['cognitive_workspace_role'],'FAILED_CANDIDATE_DIAGNOSIS')
        for key in ('goal','frozen_criteria','input_context','subject_binding','interfaces','allowed_action_ids','bound_source_assets'):
            self.assertEqual(projected[key],packet[key],key)
        self.assertEqual(projected['candidate_digest'],digest(state['artifacts']['implementation']))
        check=projected['current_check_attempts'][0];table=check['failure_details']['cases']
        restored=[{**table['common'],**dict(zip(table['columns'],row))}for row in table['rows']]
        self.assertEqual(restored,packet['current_check_attempts'][0]['failure_details']['cases'])
        for literal in ('wrong-style','compass','navigator.py','menu.py'):
            self.assertIn(literal,canonical(projected))
        self.assertLess(len(canonical(projected)),len(canonical(packet))-1500)
        self.assertEqual(state,old)

    def test_diagnosis_indexes_only_exact_current_immutable_owner(self):
        for invalid in ('fact','failure','candidate','observer','membership'):
            state,packet=self.diagnosis_fixture()
            if invalid=='fact':state['observations'][-1]['fact_digest']='different'
            elif invalid=='failure':packet['current_check_attempts'][0]['failure_details']['cases'][0]['observed']='invented'
            elif invalid=='candidate':state['artifacts']['implementation']['value']['changes'][0]['content']='new candidate'
            elif invalid=='observer':state['observations'][-1]['observer']='model:source.check'
            else:packet['verification_failure_focus']['observation_refs']=['unknown']
            self.assertEqual(prioritize_delivery(state,packet,'REASON'),packet,invalid)

    def test_diagnosis_owner_paths_are_real_and_original_duplicates_lossless(self):
        state,packet=self.diagnosis_fixture();projected=prioritize_delivery(state,packet,'REASON')
        roots={'observations':{row['id']:row for row in state['observations']},'problem':{'goal_agenda':state['goal_agenda']}}
        selected=projected['current_check_attempts'][0]
        self.assertEqual(pointer(roots,selected['owner_read'])['result']['status'],'FAIL')
        originals=projected['original_source_refs'];self.assertEqual(len(originals['rows']),1)
        row=dict(zip(originals['columns'],originals['rows'][0]))
        self.assertEqual(pointer(roots,row['read'])['path'],row['path'])
        self.assertEqual(pointer(roots,row['read']+originals['worker_content_pointer_suffix']),'original body')
        description=projected['obligations'][0]['description']
        self.assertEqual(pointer(roots,description['read']),packet['obligations'][0]['description'])
        self.assertIn('UNREAD',description['delivery'])
        self.assertEqual(prioritize_delivery(state,projected,'REASON'),projected)

    def test_diagnosis_never_relabels_untrusted_original_as_readable_owner_input(self):
        state,packet=self.diagnosis_fixture();state['observations'][0]['observer']='model:source.read'
        state['observations'][0]['fact_digest']=problem_kernel.observation_fact_digest(state['observations'][0])
        projected=prioritize_delivery(state,packet,'REASON')
        self.assertEqual(projected['original_source_refs'],packet['original_source_refs'])
        self.assertEqual(projected['original_source_reads'],packet['original_source_reads'])

    def test_diagnostic_task_preserves_repair_and_recheck_boundary(self):
        for text in ('FULL goal/criteria','expected/observed','SAME artifact','SAME IDs/dependencies/outcomes',
                'independent critique','postimage recheck','No unchanged failedcheck retry','NONE/PARTIAL','UNREAD'):
            self.assertIn(text,DIAGNOSTIC_TASK)

    def test_lossless_sample_factoring_distinguishes_boolean_integer_and_float(self):
        rows=[{'observed':value,'predicate':{'op':'equals','value':value},'status':'FAIL',
            'path':'target.py','long_shared_field':'retained exact sample value '*30}
            for value in (True,1,1.0,False,0,0.0)]
        table=_literal_table(rows)
        self.assertIn('columns',table)
        restored=[{**table['common'],**dict(zip(table['columns'],row))}for row in table['rows']]
        self.assertEqual(canonical(restored),canonical(rows))
        self.assertIn('observed',table['columns']);self.assertIn('predicate',table['columns'])

    def test_typed_sample_substitution_is_not_adopted_as_the_same_owner_fact(self):
        state,packet=self.diagnosis_fixture()
        owner=state['observations'][-1]
        owner['result']['behavior']['cases'][0]['observed']=True
        owner['fact_digest']=problem_kernel.observation_fact_digest(owner)
        check=packet['current_check_attempts'][0]
        check['fact_digest']=owner['fact_digest']
        # Python equality would accept 1 == True, but the retained JSON value
        # and its meaning differ. The projection must refuse this substitution.
        check['failure_details']['cases'][0]['observed']=1
        self.assertEqual(prioritize_delivery(state,packet,'REASON'),packet)


if __name__=='__main__':unittest.main()
