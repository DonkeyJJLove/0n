"""Literal empty/nonempty values across the actual bounded SaaS compiler."""
from copy import deepcopy
from unittest.mock import patch
import json,unittest
from lion_studio import problem_kernel as kernel,problem_context as context,problem_generation as generation
from lion_studio import problem_cognitive_workspace as workspace
from lion_studio.problem_tools import catalog
from lion_studio.problem_prompt_view import selected_delivery
from lion_studio.problem_reconnaissance import latest_delivery
from lion_studio.problem_saas_context import source_delivery,source_delivery_owner,fit_tool_window
from lion_studio.problem_solving import saas_preflight,ProblemSolving
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data
from lion_studio.store import canonical,digest
import test_role_context_r89 as numerical
import test_problem_loop_r16_9_24 as loop


class CommunicationValueTests(unittest.TestCase):
    def fixture(self,matches=(),count=60):
        state=kernel.create('communication-values','Inspect this exact input and preserve its scope',
            {'operator_context':{'exact':[False,1.0,None],'label':'pełna intencja'}},catalog())
        state.update(coordination_policy=generation.POLICY,calls=[],source_pins={'reference.py':'a'*64},
            conversation={'id':'conversation-values','binding_epoch':1,'transport':'CHATGPT_SENTINELX_MCP'},
            program={'mission_id':'mission-values'})
        nav={'kind':'LEXICAL_CANDIDATES_NOT_AST','complete':True,'total':count,
            'qualification':'STATIC_INDEX_ONLY;SOURCE_CONTENT_MUST_BE_EXPLICITLY_READ;NOT_BEHAVIOR_PROOF',
            'items':[{'kind':'declaration','line':i+1,'name':'function declared_'+str(i),'needle':'function declared_'+str(i)}for i in range(count)]}
        result={'status':'OBSERVED','path':'reference.py','sha256':'a'*64,'needle':'specific token',
            'scope':'LITERAL_MATCH_WINDOWS;ABSENCE_ONLY_FOR_THIS_NEEDLE_IN_THIS_SOURCE',
            'next_offset':None,'characters':40000,'total_lines':count,'source_navigation':nav,
            'qualification':'EXACT_LITERAL_SOURCE_MATCHES;NOT_BEHAVIORAL_EVIDENCE',
            'matches':[{'content':value,'line':i+1,'flag':False,'number':1.0}for i,value in enumerate(matches)]}
        row=kernel.observe(state,{'capability':'source.search','arguments':{'path':'reference.py','needle':'specific token'}},
            result,observer='deterministic:source.search')
        packet={'goal':state['goal'],'frozen_criteria':[{'expected':False,'number':1.0}],
            'operator_context':deepcopy(state['context']['operator_context']),
            'subject_binding':{'id':'numeric-reference','revision':7,'digest':'b'*64},
            'interfaces':{'context.read':{'pointer*':'retained owner address'}},'latest_tool_result':latest_delivery(state)}
        return state,packet,row
    def measure(self,state,value):
        prompt,contract=cognitive_prompt('FULL goal/criteria; literal data; metadata unread; no proof or authority.',value,
            mission_id=state['program']['mission_id'],call_id='call-values',provider='SAAS',
            recipient_kind='LOGICAL_DRONE',recipient_id='role-values',operator_goal=state['goal'])
        return prompt,contract,saas_preflight(state,{'id':'call-values','purpose':'REASON','role':'Input role','prompt':prompt,
            'context_digest':digest({'data':value,'contract':contract})})
    def test_an_empty_search_has_a_literal_negative_result_and_readable_automatic_metadata(self):
        state,packet,row=self.fixture();before=deepcopy(state);delivery=source_delivery(packet['latest_tool_result'],state)
        self.assertEqual(delivery['result']['matches'],[])
        for key in ('status','path','sha256','needle','scope','next_offset'):
            self.assertEqual(canonical(delivery['result'][key]),canonical(row['result'][key]))
        self.assertNotIn('source_navigation',delivery['result']);self.assertIn('UNREAD_AT_READ',delivery['delivery'])
        full=context.read(state,{'pointer':delivery['read']+'/source_navigation/total'})
        self.assertEqual(full['value'],60);self.assertEqual(state,before)
    def test_empty_and_nonempty_searches_share_one_literal_carrier_in_all_cognitive_roles(self):
        for values in ([],[''],['one'],['one','żółć😀\\"\n']):
            for role in ('REASON','PLAN_REVIEW','PLAN_REPAIR','REVIEW'):
                with self.subTest(values=values,role=role):
                    state,packet,row=self.fixture(values);before=deepcopy(packet)
                    out=workspace.prioritize_delivery(state,packet,role)
                    self.assertEqual(canonical(out['latest_tool_result']['result']['matches']),canonical(row['result']['matches']))
                    for key in ('goal','frozen_criteria','operator_context','subject_binding','interfaces'):
                        self.assertEqual(canonical(out[key]),canonical(packet[key]))
                    self.assertNotIn('source_navigation',out['latest_tool_result']['result']);self.assertEqual(packet,before)
    def test_exact_native_navigation_preview_is_recognized_without_substituting_its_meaning(self):
        state,packet,row=self.fixture([]);shown=packet['latest_tool_result']['result']['source_navigation']
        self.assertNotEqual(canonical(shown),canonical(row['result']['source_navigation']))
        self.assertIs(source_delivery_owner(state,packet['latest_tool_result']),row)
        shown['complete']=0
        self.assertIsNone(source_delivery_owner(state,packet['latest_tool_result']))
        self.assertEqual(source_delivery(packet['latest_tool_result'],state),packet['latest_tool_result'])
    def test_false_does_not_equal_zero_in_a_match_even_with_the_real_result_digest(self):
        state,packet,_=self.fixture(['literal']);packet['latest_tool_result']['result']['matches'][0]['flag']=0
        self.assertIsNone(source_delivery_owner(state,packet['latest_tool_result']))
        self.assertEqual(source_delivery(packet['latest_tool_result'],state),packet['latest_tool_result'])
    def test_foreign_fact_stale_pin_and_model_inference_cannot_be_used_as_owner_metadata(self):
        for fault in ('fact','pin','class','digest','read','path'):
            state,packet,row=self.fixture([])
            if fault=='fact':row['fact_digest']='foreign'
            elif fault=='pin':state['source_pins']['reference.py']='b'*64
            elif fault=='class':row['epistemic_class']='INFER';row['observer']='model:SAAS'
            elif fault=='digest':packet['latest_tool_result']['result_digest']='b'*64
            elif fault=='read':packet['latest_tool_result']['read']='/observations/foreign/result'
            else:packet['latest_tool_result']['result']['path']='foreign.py'
            self.assertIsNone(source_delivery_owner(state,packet['latest_tool_result']))
            self.assertEqual(source_delivery(packet['latest_tool_result'],state),packet['latest_tool_result'])
    def test_search_scope_needle_and_cursor_cannot_be_omitted_to_claim_broader_absence(self):
        for key in ('scope','needle','next_offset','path','sha256','status'):
            state,packet,_=self.fixture([]);packet['latest_tool_result']['result'].pop(key)
            self.assertIsNone(source_delivery_owner(state,packet['latest_tool_result']))
            self.assertEqual(source_delivery(packet['latest_tool_result'],state),packet['latest_tool_result'])
    def test_nonterminal_source_search_cursor_survives_normalization(self):
        state,packet,row=self.fixture(['literal']);row['result']['next_offset']=600
        row['fact_digest']=kernel.observation_fact_digest(row);packet['latest_tool_result']=latest_delivery(state)
        out=source_delivery(packet['latest_tool_result'],state)
        self.assertEqual(out['result']['next_offset'],600);self.assertEqual(out['result']['matches'],row['result']['matches'])
    def test_unrecognized_literal_result_fields_are_retained(self):
        state,packet,row=self.fixture([]);row['result']['future_payload']={'exact':False,'body':'preserve me'}
        row['fact_digest']=kernel.observation_fact_digest(row);packet['latest_tool_result']=latest_delivery(state)
        self.assertEqual(source_delivery(packet['latest_tool_result'],state)['result']['future_payload'],row['result']['future_payload'])
        packet['latest_tool_result']['result']['future_payload']['exact']=0
        self.assertIsNone(source_delivery_owner(state,packet['latest_tool_result']))
    def test_empty_context_values_are_literal_in_every_role_including_false_zero_and_null(self):
        for value in ('',[],{},False,0,None):
            for role in ('REASON','PLAN_REVIEW','PLAN_REPAIR','REVIEW'):
                state,packet,_=self.fixture([]);state['context']['chosen']=deepcopy(value)
                operation={'capability':'context.read','arguments':{'pointer':'/input_context/chosen'}}
                observed=context.read(state,operation['arguments']);kernel.observe(state,operation,observed,observer='deterministic:context.read')
                packet['latest_tool_result']=selected_delivery(state);out=workspace.prioritize_delivery(state,packet,role)
                self.assertEqual(canonical(out['latest_tool_result']['result']['value']),canonical(value))
                self.assertEqual(out['latest_tool_result']['result']['root_digest'],digest(value))
    def test_normalization_is_idempotent_and_does_not_create_progress_or_execute_a_tool(self):
        state,packet,_=self.fixture([]);before=deepcopy(state)
        first=source_delivery(packet['latest_tool_result'],state)
        self.assertEqual(source_delivery(first,state),first);self.assertEqual(state,before)
        self.assertNotIn('source.worker',canonical(first));self.assertNotIn('goal_verified',first)
    def test_read_and_reconnaissance_views_keep_the_same_original_or_candidate_identity(self):
        for candidate in (False,True):
            state,packet,row=self.fixture([])
            if candidate:
                artifact={'id':'candidate','kind':'SOURCE_CHANGES','value':{'changes':[{'path':'reference.py','content':'new bytes'}]}}
                state['artifacts']['candidate']=artifact
                from hashlib import sha256
                row['result'].update(artifact_id='candidate',candidate_digest=digest(artifact),draft_sha256=sha256(b'new bytes').hexdigest())
                row['operation']['arguments']['artifact_id']='candidate';row['fact_digest']=kernel.observation_fact_digest(row)
            for delivery in (selected_delivery(state),latest_delivery(state)):
                self.assertIsNotNone(source_delivery_owner(state,delivery))
                result=source_delivery(delivery,state)['result']
                for key in ('path','sha256','needle','scope','next_offset','artifact_id','candidate_digest','draft_sha256'):
                    if key in row['result']:self.assertEqual(canonical(result[key]),canonical(row['result'][key]))
    def test_an_explicit_metadata_read_keeps_the_requested_value_literal(self):
        state,packet,row=self.fixture([]);reference=context.child('/observations',row['id'])+'/result/source_navigation/items/0'
        operation={'capability':'context.read','arguments':{'pointer':reference}}
        observed=context.read(state,operation['arguments']);kernel.observe(state,operation,observed,observer='deterministic:context.read')
        packet['latest_tool_result']=selected_delivery(state)
        result=workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result']['result']
        self.assertEqual(result['value'],row['result']['source_navigation']['items'][0])
        self.assertEqual(result['root_ref'],reference);self.assertEqual(result['source_basis']['path'],'reference.py')
    def test_a_large_explicit_goal_remains_an_honest_refusal(self):
        state,packet,_=self.fixture([]);packet['goal']='literal intent '*700
        out=workspace.prioritize_delivery(state,packet,'REASON');measured=self.measure(state,out)
        self.assertGreater(measured[2]['characters'],7000)
        self.assertIsNone(fit_tool_window(state,out,lambda value:self.measure(state,value)))
        self.assertEqual(out['goal'],packet['goal'])
    def test_actual_compiler_accounts_for_escaping_and_metadata_then_pages_the_nonempty_value(self):
        for contents in ([],['word'],['żółć😀\\"\n'*900]):
            state,packet,row=self.fixture(contents)
            # Retain the full owner navigation rather than its existing small
            # preview to expose actual envelope cost without fake counters.
            packet['latest_tool_result']['result']=deepcopy(row['result'])
            self.assertGreater(self.measure(state,packet)[2]['characters'],7000)
            projected=workspace.prioritize_delivery(state,packet,'REASON')
            measured=self.measure(state,projected)
            if measured[2]['characters']>7000:
                fitted=fit_tool_window(state,projected,lambda value:self.measure(state,value))
                self.assertIsNotNone(fitted);projected,measured,window=fitted
                shown=projected['latest_tool_result']['result']['matches']
                self.assertEqual(shown['text'],contents[0][:shown['next_offset']]);self.assertGreater(shown['next_offset'],0)
            self.assertLessEqual(measured[2]['characters'],7000)
            self.assertEqual(measured[2]['api_envelope_validation'],'PASS_PURE_OWNER_INPUT_VALIDATION')
            self.assertEqual(projected['goal'],packet['goal'])


class GeneralMissionCommunicationTests(unittest.TestCase):
    def test_three_real_empty_searches_precede_a_numerical_mission_with_failure_repair_and_publication(self):
        create=ProblemSolving;observed=[]
        def service(owner,*,models,background):
            file='reference_catalog.py';(owner.root/file).write_text(''.join('def entry_'+str(i)+'():\n    return '+str(i)+'\n'for i in range(100)),encoding='utf-8',newline='')
            original=models.submit;turns=0
            def submit(run,call):
                nonlocal turns
                data=prompt_data(call['prompt']);delivery=data.get('latest_tool_result')or{}
                if delivery.get('capability')=='source.search':
                    self.assertEqual(delivery['result']['matches'],[])
                    self.assertNotIn('source_navigation',delivery['result']);observed.append(deepcopy(delivery))
                if call['purpose']=='REASON'and turns<3:
                    turns+=1;models.calls.append(deepcopy(call))
                    answer=loop.brief('source.search',{'path':file,'needle':'no_such_literal_'+str(turns),'offset':0})
                    result={'status':'COMPLETED','answer':json.dumps(answer),'receipt':{'id':call['id'],'qualification':'CONTROLLED_MODEL_BOUNDARY'}}
                    models.results[call['id']]=deepcopy(result);return result
                return original(run,call)
            models.submit=submit;return create(owner,models=models,background=background)
        helper=numerical.MathematicalMissionTests('test_numerical_goal_with_registry_artifact_local_worker_real_counterexample_and_publication')
        try:
            with patch.object(numerical,'ProblemSolving',side_effect=service):
                helper.test_numerical_goal_with_registry_artifact_local_worker_real_counterexample_and_publication()
        finally:helper.doCleanups()
        self.assertGreaterEqual(len(observed),3)
