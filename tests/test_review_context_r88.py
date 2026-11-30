"""Cross-layer metadata and real owner-addressed postimage delivery."""
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch
import json,os,unittest
from lion_studio import problem_review_windows as pages,problem_saas_roles as roles
from lion_studio import problem_context as context,problem_kernel as kernel
from lion_studio.problem_tools import catalog
from lion_studio.problem_prompt_view import verification_packet
from lion_studio.problem_verification_view import saas_packet
from lion_studio.store import canonical,digest
from lion_studio.cognitive_prompt import prompt_data
import test_problem_verification_scope_r16_9_50 as scope
import test_cognitive_mission_r86 as cycle
import test_problem_loop_r16_9_24 as loop


class ReviewPageTests(unittest.TestCase):
    def fixture(self):
        state=kernel.create('review-r88','Keep the entire requested behavior',{},catalog())
        state.update(state='REASONING',calls=[],source_pins={})
        text='żółć😀\\"\n'*1000;state['artifacts']['code']={'kind':'SOURCE_CHANGES',
            'value':{'changes':[{'path':'style.css','content':text}]}}
        ref='/artifacts/code/value/changes/0/content'
        group={'path':'style.css','sha256':sha256(text.encode()).hexdigest(),'read':ref,
            'changed_regions':[[200,250],[350,400]],'windows':[{'start_offset':0,'end_offset':len(text),
                'content':text,'complete_file':True}]}
        packet={'goal':state['goal'],'frozen_criteria':[],'work':{'id':'work','artifact_id':'code',
            'paths':['style.css'],'description':'Keep all requested UI states'},'worker_delivery':{'status':'PROPOSED'},
            'subject_binding':{'id':'bound','revision':7},'current_candidate_windows':[group]}
        return state,packet,text
    def measure(self,value):
        raw=canonical(value);return raw,{}, {'characters':len(raw)+415,'limit':2500}
    def fitted(self,state,packet):
        result=pages.fit(state,packet,self.measure);self.assertIsNotNone(result)
        self.assertLessEqual(result[1][2]['characters'],2500)
        return result
    def test_measured_page_preserves_frozen_fields_and_exact_unicode_coordinates(self):
        state,packet,text=self.fixture();before=deepcopy(state)
        out=self.fitted(state,packet);shown=out[0]['current_candidate_windows'][0]['windows'][0]
        self.assertEqual(shown['content'],text[shown['start_offset']:shown['end_offset']])
        self.assertEqual(shown['start_offset'],136);self.assertFalse(shown['complete_file'])
        for key in ('goal','frozen_criteria','work','subject_binding'):self.assertEqual(out[0][key],packet[key])
        self.assertEqual(state,before);self.assertEqual(out[2]['external_send_count'],0)
    def test_continuation_uses_the_real_artifact_owner_without_rewriting_the_candidate(self):
        state,packet,text=self.fixture();out=self.fitted(state,packet);cursor=out[2]['windows'][0]
        args=cursor['next_read'];read=context.read(state,args)
        self.assertEqual(read['root_ref'],cursor['read'])
        self.assertEqual(read['value'],text[args['offset']:args['offset']+args['limit']])
        self.assertFalse(state.get('goal_verified',False));self.assertIsNone(state['pending'])
    def test_selected_tool_values_remain_literal_while_automatic_previews_are_allocated(self):
        state,packet,_=self.fixture();packet['latest_tool_result']={'result':{'value':'selected literal\n'*8}}
        out=self.fitted(state,packet);self.assertEqual(out[0]['latest_tool_result'],packet['latest_tool_result'])
    def test_a_large_goal_remains_a_real_refusal(self):
        state,packet,_=self.fixture();state['goal']=packet['goal']='whole goal '*1000
        self.assertIsNone(pages.fit(state,packet,self.measure))
    def test_foreign_candidate_hash_cannot_lend_identity_to_a_page(self):
        state,packet,_=self.fixture();packet['current_candidate_windows'][0]['sha256']='a'*64
        self.assertIsNone(pages.fit(state,packet,self.measure))
    def test_substituted_literal_text_is_rejected(self):
        state,packet,_=self.fixture();packet['current_candidate_windows'][0]['windows'][0]['content']='foreign'
        self.assertIsNone(pages.fit(state,packet,self.measure))
    def test_boolean_offsets_are_not_integer_coordinates(self):
        state,packet,_=self.fixture();packet['current_candidate_windows'][0]['windows'][0]['start_offset']=False
        self.assertIsNone(pages.fit(state,packet,self.measure))
    def test_unrelated_artifact_or_work_scope_is_not_reinterpreted(self):
        state,packet,_=self.fixture()
        for field in ('read','path'):
            other=deepcopy(packet);other['current_candidate_windows'][0][field]='foreign'
            self.assertIsNone(pages.fit(state,other,self.measure))
        packet['work']['paths']=[];self.assertIsNone(pages.fit(state,packet,self.measure))
    def test_overlapping_automatic_windows_are_unioned_without_losing_a_character(self):
        state,packet,text=self.fixture();group=packet['current_candidate_windows'][0]
        packet['current_candidate_windows']=[dict(path=group['path'],sha256=group['sha256'],content_read=group['read'],
            changed_start=lo,changed_end=hi,start_offset=start,end_offset=end,content=text[start:end],complete_file=False)
            for lo,hi,start,end in [(200,250,100,500),(350,400,300,700)]]
        out=roles.work_review(state,packet)['current_candidate_windows'][0]
        self.assertEqual(out['windows'],[{'start_offset':100,'end_offset':700,'content':text[100:700],'complete_file':False}])
        self.assertEqual(out['changed_regions'],[[200,250],[350,400]])
    def test_conflicting_overlap_is_preserved_for_refusal_not_silently_reconciled(self):
        state,packet,text=self.fixture();g=packet['current_candidate_windows'][0]
        rows=[dict(path=g['path'],sha256=g['sha256'],content_read=g['read'],changed_start=200,changed_end=250,
            start_offset=100,end_offset=500,content=text[100:500],complete_file=False)]
        rows.append({**rows[0],'start_offset':300,'end_offset':700,'content':'x'*400})
        packet['current_candidate_windows']=rows
        out=roles.work_review(state,packet);self.assertEqual(len(out['current_candidate_windows'][0]['windows']),2)
        self.assertIsNone(pages.fit(state,out,self.measure))
    def test_duplicate_incomplete_full_file_index_preserves_length_at_the_window_owner(self):
        state,packet,text=self.fixture();g=packet['current_candidate_windows'][0]
        packet['current_candidate_windows']=[dict(path=g['path'],sha256=g['sha256'],content_read=g['read'],
            changed_start=200,changed_end=250,start_offset=100,end_offset=500,content=text[100:500],complete_file=False)]
        packet['current_candidate_sources']=[{'path':g['path'],'sha256':g['sha256'],'content_read':g['read'],
            'characters':len(text),'complete':False}]
        out=roles.work_review(state,packet)
        self.assertNotIn('current_candidate_sources',out)
        self.assertEqual(out['current_candidate_windows'][0]['file_characters'],len(text))
    def test_an_explicit_complete_file_is_not_removed_as_a_redundant_index(self):
        state,packet,text=self.fixture();packet['current_candidate_windows']=[]
        packet['current_candidate_sources']=[{'path':'style.css','content':text,'complete':True}]
        self.assertEqual(roles.work_review(state,packet)['current_candidate_sources'],packet['current_candidate_sources'])
    def requested(self,state,packet,*,origin='BOUND_WORK_REVIEW_INPUT_PROTOCOL'):
        ref=packet['current_candidate_windows'][0]['read'];args={'pointer':ref,'offset':200,'limit':100}
        row=kernel.observe(state,{'capability':'context.read','arguments':args,'origin':origin},
            context.read(state,args),observer='deterministic:context.read')
        packet['latest_tool_result']={'capability':'context.read','read':context.child('/observations',row['id'])+'/result',
            'result_digest':digest(row['result']),'result':deepcopy(row['result'])}
        return row
    def test_requested_current_read_outranks_only_the_same_automatic_postimage(self):
        state,packet,_=self.fixture();self.requested(state,packet);before=deepcopy(packet)
        out=pages.prefer_requested_read(state,packet)
        self.assertEqual(out['current_candidate_windows'][0]['windows'],[])
        self.assertEqual(out['latest_tool_result'],before['latest_tool_result'])
        self.assertEqual(out['current_candidate_windows'][0]['changed_regions'],[[200,250],[350,400]])
        self.assertEqual(packet,before)
    def test_an_earlier_role_read_does_not_replace_the_review_preview(self):
        state,packet,_=self.fixture();self.requested(state,packet,origin='OTHER_ROLE')
        self.assertEqual(pages.prefer_requested_read(state,packet),packet)
    def test_tampered_receipt_or_changed_artifact_cannot_suppress_current_code(self):
        state,packet,_=self.fixture();row=self.requested(state,packet)
        row['result']['value']='foreign'
        self.assertEqual(pages.prefer_requested_read(state,packet),packet)
        state,packet,_=self.fixture();self.requested(state,packet)
        state['artifacts']['code']['value']['changes'][0]['content']='new candidate'
        self.assertEqual(pages.prefer_requested_read(state,packet),packet)


class VerificationCompositionTests(unittest.TestCase):
    def fixture(self,identifier=None):
        helper=scope.CheckerProjectionTests();_,value=helper.packet()
        paths=value['verification_focus']['source_paths']
        value['artifact_id']='code'
        for row in value['registered_checkers']:
            if row['id']==scope.cad.POLICY:row['contract']=deepcopy(scope.cad.CONTRACT)
        value['bound_source_assets']=[{'path':path,'sha256':'a'*64,'characters':9000,'content':'automatic'*30,
            'complete':False,'read':{'capability':'source.read','arguments':{'path':path,'artifact_id':'code'}}}for path in paths]
        state={'observations':[scope.checker_observation(identifier)]if identifier else []}
        return state,value
    def test_two_projection_layers_factor_the_same_whole_file_recipe(self):
        state,value=self.fixture(scope.cad.POLICY);before=deepcopy(value)
        out=saas_packet(state,verification_packet(state,value))
        self.assertEqual(out['bound_source_assets'],{'paths_from':'verification_focus.source_paths',
            'delivery':'UNREAD;source.read(path,artifact_id)'})
        self.assertEqual(out['goal'],value['goal']);self.assertEqual(out['obligations'],value['obligations'])
        self.assertEqual(value,before)
    def test_selected_checker_keeps_optional_width_ratio_meaning_and_exact_bounds(self):
        state,value=self.fixture(scope.cad.POLICY);out=saas_packet(state,verification_packet(state,value))
        row=next(r for r in out['registered_checkers']if r['id']==scope.cad.POLICY)
        self.assertEqual(row['configuration_semantics'],scope.cad.CONTRACT['test_data'])
        self.assertIn('0.25',canonical(row['configuration']));self.assertIn('Omit this field',row['configuration_semantics']['width_ratio'])
    def test_selected_ui_still_has_the_real_action_assertion_type_unions(self):
        state,value=self.fixture(scope.ui.POLICY);out=saas_packet(state,verification_packet(state,value))
        row=next(r for r in out['registered_checkers']if r['id']==scope.ui.POLICY)
        self.assertEqual([r['action*'][0]for r in row['configuration']['cases*']['items']['actions*']['items']['oneOf']],list(scope.ui.ACTIONS))
        self.assertEqual(len(row['configuration']['cases*']['items']['assertions*']['items']['oneOf']),4)
    def test_actual_selected_input_and_failed_measurements_are_not_replaced_by_catalog_indexes(self):
        state,value=self.fixture(scope.ui.POLICY);value['latest_tool_result']={'result':{'value':'literal '*500}}
        value['current_check_attempts']=[{'status':'FAIL','reason':'actual wrong style'}]
        out=saas_packet(state,verification_packet(state,value))
        self.assertEqual(out['latest_tool_result'],value['latest_tool_result'])
        self.assertEqual(out['current_check_attempts'],value['current_check_attempts'])
    def test_html_uses_the_same_finite_port_without_unavailable_surface_prose(self):
        state,value=self.fixture(scope.ui.POLICY)
        value['verification_focus']['source_paths']=['panels.html','theme.css']
        value['verification_focus']['baseline_paths']=['panels.html','theme.css']
        out=saas_packet(state,verification_packet(state,value))
        port=next(r['configuration']for r in out['registered_checkers']if r['id']==scope.ui.POLICY)
        self.assertEqual(port['surface*']['kind*'],['HTML'])
        self.assertNotIn('CAD_CONTROLS',port['surface*']);self.assertNotIn('STUDIO_COMMUNICATION',port['surface*'])
        self.assertEqual(port['types']['selector'],'CSS selector <=200 chars')
        self.assertEqual(port['cases*']['count'],[1,8]);self.assertIn('total actions/assertions<=32',port['limits'])
    def test_complete_code_and_custom_range_recipes_survive_composition(self):
        state,value=self.fixture(scope.ui.POLICY)
        value['bound_source_assets'][0]={'path':'exact.css','content':'complete bytes','complete':True}
        value['bound_source_assets'][1]={'path':'ranged.css','delivery':'INDEX_ONLY;custom',
            'read':{'capability':'source.read','arguments':{'path':'ranged.css','start_line':8,'limit':71}}}
        first=verification_packet(state,value)
        self.assertEqual(first['bound_source_assets'][1],value['bound_source_assets'][1])
        out=saas_packet(state,first);self.assertEqual(out['bound_source_assets'][0]['content'],'complete bytes')
        self.assertEqual(out['bound_source_assets'][1],value['bound_source_assets'][1])


class ReceiptTableTests(unittest.TestCase):
    def fixture(self):
        from lion_studio import problem_review as review
        rows=[{'id':'sample'+str(i),'op':'equals','status':'FAIL'if i==3 else'PASS',
            'expected':{'value':False if i==0 else None if i==1 else 1.0},
            'observed':{'after':True if i==0 else 1 if i==2 else None}}for i in range(8)]
        value={'goal':'Keep every predicate and failed observation','frozen_criteria':[{'value':False}],
            'behavior':[{'full_receipt_read':'/observations/exact/result','status':'FAIL',
                'behavior':{'cases':[{'case':'e0','assertions':rows,'status':'FAIL'}],
                    'specification':{'cases':[{'id':'e0','assertions':deepcopy(rows),'actions':[]}]}}}]}
        return review,value
    def test_nested_native_assertions_round_trip_without_changing_typed_values_or_failures(self):
        review,value=self.fixture();before=deepcopy(value);out=review.shared_receipt_packet(value)
        self.assertEqual(len(out['nested_assertion_tables']),2)
        self.assertEqual(canonical(review.expand_shared_receipt_packet(out)),canonical(value))
        self.assertEqual(value,before);self.assertLess(len(canonical(out)),len(canonical(value)))
        table=out['behavior'][0]['behavior']['cases'][0]['assertions']
        self.assertIn('FAIL',canonical(table));self.assertIn('false',canonical(table));self.assertIn('1.0',canonical(table))
    def test_an_original_assertion_dictionary_is_not_mistaken_for_a_projected_table(self):
        review,value=self.fixture();value['behavior'][0]['behavior']['cases'][0]['assertions']={'common':{},'columns':[],'rows':[]}
        out=review.shared_receipt_packet(value)
        self.assertEqual(canonical(review.expand_shared_receipt_packet(out)),canonical(value))
        self.assertEqual(len(out['nested_assertion_tables']),1)
    def test_distinct_receipts_and_assertion_values_do_not_become_shared_proof(self):
        review,value=self.fixture();other=deepcopy(value['behavior'][0]);other['full_receipt_read']='/observations/second/result'
        other['behavior']['cases'][0]['assertions'][0]['observed']['after']='different'
        value['behavior'].append(other);out=review.shared_receipt_packet(value)
        self.assertNotIn('behavior_ref',out['behavior'][1])
        self.assertEqual(canonical(review.expand_shared_receipt_packet(out)),canonical(value))
    def ui_fixture(self):
        from lion_studio import problem_review as review
        declared=[];observed=[]
        for i,value in enumerate([{'text':'teal'},{'boolean':False},{'number':1.0},{'text':'serif'}]*2):
            identity='p'+str(i);declared.append({'id':identity,'selector':'#panel'+str(i),'property':'style',
                'op':'equals','value':deepcopy(value)})
            observed.append({'id':identity,'op':'equals','expected':deepcopy(value),
                'observed':{'before':None,'after':False if i==1 else 1,'original':'old'},'status':'FAIL'if i==1 else'PASS'})
        return review,{'goal':'All declared samples','behavior':[{'full_receipt_read':'/observations/exact/result',
            'behavior':{'cases':[{'case':'e0','assertions':observed,'status':'FAIL','measurement_status':'COMPLETE'}],
                'specification':{'cases':[{'id':'e0','actions':[],'assertions':declared}],'viewport':{'width':800,'height':600}}}}]}
    def test_native_ui_declarations_and_measurements_join_losslessly_without_losing_counterexamples(self):
        review,value=self.ui_fixture();out=review.shared_receipt_packet(value)
        self.assertIn('ui_samples',out['behavior'][0]['behavior'])
        self.assertEqual(canonical(review.expand_shared_receipt_packet(out)),canonical(value))
        self.assertLess(len(canonical(out)),len(canonical(value)))
        self.assertIn('FAIL',canonical(out));self.assertIn('false',canonical(out));self.assertIn('1.0',canonical(out))
    def test_a_typed_predicate_mismatch_is_not_joined_to_another_test(self):
        review,value=self.ui_fixture();value['behavior'][0]['behavior']['cases'][0]['assertions'][2]['expected']={'number':True}
        out=review.shared_receipt_packet(value)
        self.assertNotIn('ui_samples',out['behavior'][0]['behavior'])
        self.assertEqual(canonical(review.expand_shared_receipt_packet(out)),canonical(value))
    def test_final_role_indexes_owner_background_but_keeps_every_operator_context_value(self):
        from lion_studio.problem_review_content import packet
        operator={'project':'exact','scope':{'flag':False,'value':1.0},'requested':'all three panels'}
        state={'context':{'operator_context':operator},'publication_candidate':{'artifact_id':'code','artifact_digest':'pin'}}
        supplied={'goal':'entire goal','frozen_criteria':[{'expected':False}], 'candidate_digest':'pin',
            'input_context':{'operator_context':deepcopy(operator),'automatic_index':'owner data'}}
        out=packet(state,supplied)
        self.assertEqual(canonical(out['input_context']['operator_context']),canonical(operator))
        self.assertEqual(out['goal'],supplied['goal']);self.assertEqual(out['frozen_criteria'],supplied['frozen_criteria'])
        self.assertEqual(out['input_context']['read'],'/input_context')
        self.assertIn('UNREAD',out['input_context']['delivery'])
    def test_unknown_operator_context_or_unbound_final_candidate_is_not_rewritten(self):
        from lion_studio.problem_review_content import packet
        state={'context':{'operator_context':{'flag':False}},'publication_candidate':{'artifact_id':'code','artifact_digest':'pin'}}
        supplied={'candidate_digest':'pin','input_context':{'operator_context':{'flag':0},'custom':'keep'}}
        self.assertEqual(packet(state,supplied)['input_context'],supplied['input_context'])
        supplied['candidate_digest']='foreign';self.assertEqual(packet(state,supplied),supplied)


class NativeThreePanelMissionTests(unittest.TestCase):
    @unittest.skipUnless(os.name=='nt','Native pinned Electron owner is Windows-only')
    def test_real_ui_check_after_saas_design_local_patch_and_independent_review(self):
        from lion_studio import problem_ui_verification as ui
        self.assertIsNotNone(ui.provider(),'The already pinned native verifier must exist')
        original={
            'panels.html':'<!doctype html><link rel="stylesheet" href="theme.css"><button id="compass">Compass</button><button id="navigator">Navigator</button><button id="menu">Menu</button>',
            'theme.css':'#compass{color:rgb(0,128,128);font-family:monospace}#navigator,#menu{color:rgb(255,0,0);font-family:serif}'}
        class Boundary(cycle.CognitiveBoundary):
            def reason(self,run,call):
                if not run.get('goal_agenda'):
                    reads={o['operation']['arguments'].get('path')for o in run['observations']if o['operation']['capability']=='source.read'}
                    for name in original:
                        if name not in reads:return loop.brief('source.read',{'path':name,'limit':1500})
                    return loop.brief('goal.plan',{'source':{'work':[{'description':'Match Navigator/Menu color and font to Compass; preserve all buttons','paths':['theme.css']}],
                        'evidence':[{'description':'Observe actual computed color and font on all three buttons'}]},'data':[]})
                if not run.get('artifacts'):
                    work=next(r for r in run['goal_agenda']['obligations']if r['kind']=='IMPLEMENTATION')
                    return loop.brief('source.worker',{'artifact_id':'implementation','provider':'LOCAL','obligation_id':work['id'],
                        'task':'Replace only Navigator/Menu color and font with Compass color/font',
                        'completion':'CONTINUE','sources':[{'path':'theme.css','selection':'CURRENT_FILE'}]})
                evidence=next(r['id']for r in run['goal_agenda']['obligations']if r['kind']=='EVIDENCE')
                checks=[o for o in run['observations']if o['operation']['capability']=='source.check']
                if not checks:
                    discoveries=[o for o in run['observations']if o['operation']['capability']=='verification.discover']
                    if not discoveries:return loop.brief('verification.discover',{'id':ui.POLICY})
                    return loop.brief('source.check',{'artifact_id':'implementation','behavior_provider':ui.POLICY,
                        'obligation_ids':[evidence],'configuration':{'surface':{'kind':'HTML','entry':'panels.html','assets':list(original)},
                        'viewport':{'width':800,'height':600},'cases':[{'id':evidence,'actions':[],
                        'assertions':[{'id':'color_'+name,'selector':'#'+name,'property':'style','name':'color','op':'equals','value':{'text':'rgb(0, 128, 128)'}}for name in ('compass','navigator','menu')]+
                        [{'id':'font_'+name,'selector':'#'+name,'property':'style','name':'font-family','op':'equals','value':{'text':'monospace'}}for name in ('compass','navigator','menu')]}]}})
                return loop.brief('problem.finish',{'artifact_id':'implementation','summary':'Actual native samples match the reference color/font'})
            def submit(self,run,call):
                if call['purpose']=='PLAN_REVIEW':
                    self.calls.append(deepcopy(call));answer={'verdict':'ACCEPT','assessment':'Both requested consumer styles and native postimage observations are planned.'}
                elif call['purpose']=='SOURCE_WORKER':
                    self.worker_turns+=1;self.calls.append(deepcopy(call))
                    answer={'edits':[{'file':0,'match':'#navigator,#menu{color:rgb(255,0,0);font-family:serif}',
                        'replacement':'#navigator,#menu{color:rgb(0,128,128);font-family:monospace}'}],'needs':[]}
                else:return super().submit(run,call)
                result={'status':'COMPLETED','answer':json.dumps(answer),'receipt':{'id':call['id'],'qualification':'CONTROLLED_MODEL_BOUNDARY'}}
                self.results[call['id']]=result;return result
        helper=cycle.CognitiveMissionTests('runTest')
        with patch.object(cycle,'ORIGINALS',original),patch.object(cycle,'CognitiveBoundary',Boundary):
            h,service,models,start=helper.fixture(coordinator='SAAS');self.addCleanup(helper.doCleanups)
            run,states=helper.drive(service,start)
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        checks=[o for o in run['observations']if o['operation']['capability']=='source.check']
        self.assertTrue(checks);self.assertTrue(all(o['result']['status']=='PASS'for o in checks))
        self.assertTrue(any(o['operation']['capability']=='verification.discover'for o in run['observations']))
        self.assertTrue(any(c['purpose']=='SOURCE_WORKER'and c['provider']=='LOCAL'for c in models.calls))
        self.assertTrue(any(c['purpose']=='REVIEW'and c['provider']=='SAAS'for c in models.calls))
        self.assertTrue(all((c.get('transport_preflight')or{}).get('characters',0)<=7000 for c in models.calls))
        self.assertTrue(all(s['bound_subject']==start['bound_subject']and s['goal']==start['goal']for s in states))
        self.assertFalse(run['goal_verified']);self.assertTrue(run['declared_outcome_verified'])
        self.assertEqual((h.root/'panels.html').read_text(),original['panels.html'])
