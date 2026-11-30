"""Indivisible search rows must not strand a bounded cognitive role."""
from copy import deepcopy
from unittest.mock import patch
import json,unittest
from lion_studio import problem_context as context,problem_kernel as kernel,problem_generation as generation
from lion_studio.problem_tools import catalog
from lion_studio.problem_saas_context import fit_tool_window,source_delivery
from lion_studio.problem_prompt_view import verification_packet
from lion_studio.store import canonical,digest
from lion_studio.cognitive_prompt import prompt_data
import test_cognitive_mission_r86 as cycle
import test_problem_loop_r16_9_24 as loop


class SearchRecordDeliveryTests(unittest.TestCase):
    def state(self,contents):
        state=kernel.create('search-delivery-r87','Inspect source; do not infer success',{},catalog())
        state.update(state='REASONING',coordination_policy=generation.POLICY,calls=[])
        path='ui/style.css';pin='a'*64;state.setdefault('source_pins',{})[path]=pin
        result={'status':'OBSERVED','path':path,'sha256':pin,'needle':'.panel','scope':'THIS_NEEDLE_ONLY',
            'next_offset':100,'total_lines':len(contents),'characters':sum(map(len,contents)),'matches':[]}
        for index,text in enumerate(contents):
            locator={'path':path,'start_line':index+1,'end_line':index+1,'offset':0,'limit':len(text)}
            result['matches'].append({'content':text,'match_offset':index*100,
                'read':deepcopy(locator),'selection':deepcopy(locator),'display_metadata':'m'*400})
        state['observations'].append({'id':'search~/owned','epistemic_class':'OBS',
            'operation':{'capability':'source.search','arguments':{'path':path,'needle':'.panel'}},'result':result})
        return state
    def packet(self,state,row=None):
        row=row or state['observations'][-1]
        return {'goal':'Preserve the full operator request','frozen_criteria':[{'expected':False,'number':1.0}],
            'subject_binding':{'revision':7,'id':'chosen'},'latest_tool_result':{
                'capability':row['operation']['capability'],'read':context.child('/observations',row['id'])+'/result',
                'result_digest':digest(row['result']),'result':deepcopy(row['result'])}}
    def measure(self,value):
        raw=canonical(value)
        return raw,{}, {'characters':len(raw),'limit':1550}
    def observe_read(self,state,args):
        result=context.read(state,args)
        row={'id':'context-'+str(len(state['observations'])),'epistemic_class':'OBS',
            'operation':{'capability':'context.read','arguments':deepcopy(args)},'result':result}
        state['observations'].append(row);return row
    def fitted(self,state,packet):
        output=fit_tool_window(state,packet,self.measure);self.assertIsNotNone(output)
        self.assertLessEqual(output[1][2]['characters'],1550)
        return output
    def test_long_single_unicode_record_delivers_literal_span_and_keeps_original_immutable(self):
        text=('żółć😀\\"\n'*180);state=self.state([text]);before=deepcopy(state);packet=self.packet(state)
        fitted=self.fitted(state,packet);shown=fitted[0]['latest_tool_result']['result']['matches']
        self.assertEqual(shown['text'],text[:shown['next_offset']]);self.assertGreaterEqual(shown['next_offset'],64)
        self.assertEqual(shown['read'],context.child('/observations','search~/owned')+'/result/matches/0/content')
        self.assertEqual(context.read(state,shown['next_read'])['value'],text[shown['next_offset']:shown['next_offset']+1500])
        for key in ('goal','frozen_criteria','subject_binding'):self.assertEqual(canonical(fitted[0][key]),canonical(packet[key]))
        self.assertEqual(state,before);self.assertIn('UNREAD',shown['delivery']);self.assertIsNone(fitted[2]['next_read'].get('following_read'))
    def test_following_records_are_distinct_from_the_remaining_characters(self):
        state=self.state(['x'*900,'next record','third'])
        for item in state['observations'][0]['result']['matches'][1:]:item.pop('display_metadata')
        output=self.fitted(state,self.packet(state));window=output[2]
        self.assertTrue(window['read'].endswith('/matches/0/content'))
        self.assertTrue(window['following_read']['pointer'].endswith('/matches'))
        self.assertEqual((window['following_read']['offset'],window['following_read']['limit']),(1,2))
        self.assertEqual(context.read(state,window['following_read'])['value'],state['observations'][0]['result']['matches'][1:])
    def test_a_selected_singleton_page_uses_global_item_index_without_widening(self):
        state=self.state(['outside','z'*600,'outside-too'])
        state['observations'][0]['result']['matches'][1].pop('display_metadata')
        row=self.observe_read(state,{'pointer':context.child('/observations','search~/owned')+'/result/matches','offset':1,'limit':1})
        self.assertEqual(row['result']['status'],'OBSERVED')
        output=self.fitted(state,self.packet(state,row));window=output[2]
        self.assertTrue(window['read'].endswith('/matches/1/content'));self.assertNotIn('following_read',window)
        self.assertNotIn('outside',canonical(output[0]));self.assertNotIn('following_read',output[0]['latest_tool_result']['result']['value'])
    def test_ordinary_small_record_delivery_still_uses_items_not_a_text_fragment(self):
        state=self.state(['first','second','third']);packet=self.packet(state)
        for item in state['observations'][0]['result']['matches']:item.pop('display_metadata')
        output=self.fitted(state,self.packet(state));shown=output[0]['latest_tool_result']['result']['matches']
        self.assertEqual(shown['units'],'ITEMS');self.assertIn('items',shown);self.assertNotIn('text',shown)
    def test_literal_substitution_does_not_borrow_a_valid_receipt_digest(self):
        state=self.state(['x'*900]);packet=self.packet(state)
        packet['latest_tool_result']['result']['matches'][0]['content']='foreign'
        self.assertIsNone(fit_tool_window(state,packet,self.measure))
    def test_source_identity_and_cursor_metadata_cannot_borrow_a_valid_receipt(self):
        state=self.state(['x'*900]);packet=self.packet(state)
        for key,value in [('path','other.css'),('sha256','b'*64),('needle','other'),('status','PASS')]:
            with self.subTest(key=key):
                changed=deepcopy(packet);changed['latest_tool_result']['result'][key]=value
                self.assertIsNone(fit_tool_window(state,changed,self.measure))
        row=self.observe_read(state,{'pointer':context.child('/observations','search~/owned')+'/result/matches/0/content','limit':500})
        packet=self.packet(state,row);packet['latest_tool_result']['result']['cursor']['offset']=True
        self.assertIsNone(fit_tool_window(state,packet,self.measure))
    def test_typed_context_substitution_is_not_equal_owner_data(self):
        state=self.state(['x'*300]);source=state['observations'][0]
        source['result']['matches'][0]['flag']=True
        row=self.observe_read(state,{'pointer':context.child('/observations',source['id'])+'/result/matches','limit':1})
        packet=self.packet(state,row);packet['latest_tool_result']['result']['value'][0]['flag']=1
        self.assertIsNone(fit_tool_window(state,packet,self.measure))
    def test_stale_source_does_not_receive_a_nested_current_window(self):
        state=self.state(['x'*900]);packet=self.packet(state);state['source_pins']['ui/style.css']='b'*64
        self.assertIsNone(fit_tool_window(state,packet,self.measure))
    def test_non_source_lists_are_never_reinterpreted_as_search_content(self):
        state=self.state(['x'*900]);state['observations'][0]['operation']['capability']='context.read'
        value=state['observations'][0]['result'];value['value']=value.pop('matches');value['root_ref']='/problem/goal_agenda/obligations'
        self.assertIsNone(fit_tool_window(state,self.packet(state),self.measure))
    def test_a_genuinely_unrepresentable_goal_remains_an_honest_refusal(self):
        state=self.state(['x'*900]);packet=self.packet(state);packet['goal']='G'*3000
        self.assertIsNone(fit_tool_window(state,packet,self.measure))
    def test_sibling_navigation_survives_successive_text_reads_without_a_new_queue(self):
        state=self.state(['x'*900,'next']);output=self.fitted(state,self.packet(state));window=output[2]
        state['calls'].append({'status':'COMPLETED','transport_delivery':deepcopy(window)})
        row=self.observe_read(state,window['next_read']);before=deepcopy(state)
        packet=source_delivery(self.packet(state,row)['latest_tool_result'],state)
        self.assertEqual(packet['following_read'],window['following_read']);self.assertIn('UNREAD',packet['following_delivery'])
        self.assertEqual(state,before)
        row=self.observe_read(state,{'pointer':window['read'],'offset':800,'limit':100})
        self.assertEqual(source_delivery(self.packet(state,row)['latest_tool_result'],state)['following_read'],window['following_read'])
    def test_pending_or_mismatched_prior_deliveries_cannot_invent_sibling_navigation(self):
        state=self.state(['x'*900,'next']);window=self.fitted(state,self.packet(state))[2]
        row=self.observe_read(state,window['next_read']);packet=self.packet(state,row)['latest_tool_result']
        for fault in ('pending','digest','cursor','foreign'):
            call={'status':'COMPLETED','transport_delivery':deepcopy(window)}
            if fault=='pending':call['status']='ADMISSION_PENDING'
            elif fault=='digest':call['transport_delivery']['owner_result_digest']='b'*64
            elif fault=='cursor':call['transport_delivery']['following_read']['offset']=2
            else:call['transport_delivery']['read']='/input_context/foreign'
            state['calls']=[call]
            self.assertNotIn('following_read',source_delivery(packet,state))
    def test_incomplete_automatic_previews_at_and_below_400_are_indexed_but_selected_text_stays_literal(self):
        state=self.state(['x'*600]);original=self.packet(state)['latest_tool_result']
        for length in (0,200,400,401):
            value={'allowed_action_ids':['source.read'],'verification_focus':{},
                'latest_tool_result':deepcopy(original),'bound_source_assets':[
                    {'path':'candidate.py','content':'CURRENT_CODE','complete':True},
                    {'path':'background.py','content':'x'*length,'complete':False,
                        'read':{'capability':'source.read','arguments':{'path':'background.py'}}}]}
            before=deepcopy(value);out=verification_packet(state,value)
            self.assertEqual(out['bound_source_assets'][0],value['bound_source_assets'][0])
            self.assertNotIn('content',out['bound_source_assets'][1])
            self.assertIn('INDEX_ONLY',out['bound_source_assets'][1]['delivery'])
            self.assertEqual(out['bound_source_assets'][1]['read'],value['bound_source_assets'][1]['read'])
            self.assertEqual(out['latest_tool_result'],original);self.assertEqual(value,before)
    def test_equal_path_scope_is_lossless_factoring_not_a_narrower_or_wider_binding(self):
        state=self.state(['code']);paths=['a/'*40+'one.py','b/'*40+'two.py']
        value={'allowed_action_ids':['source.read'],'verification_focus':{
            'source_paths':deepcopy(paths),'baseline_paths':deepcopy(paths)}}
        out=verification_packet(state,value)
        self.assertTrue(out['verification_focus']['baseline_paths_same_as_source_paths'])
        self.assertEqual(out['verification_focus']['source_paths'],paths)
        self.assertEqual(value['verification_focus']['baseline_paths'],paths)
        value['verification_focus']['baseline_paths']=['different.py']
        out=verification_packet(state,value)
        self.assertEqual(out['verification_focus']['baseline_paths'],['different.py'])
        self.assertNotIn('baseline_paths_same_as_source_paths',out['verification_focus'])
    def test_whole_file_preview_route_can_be_factored_but_a_ranged_route_cannot(self):
        state=self.state(['code'])
        row={'path':'background.py','content':'p'*200,'complete':False,'sha256':'a'*64,'characters':2000,
            'read':{'capability':'source.read','arguments':{'path':'background.py','artifact_id':'implementation'}}}
        data={'artifact_id':'implementation','candidate_digest':'b'*64,'allowed_action_ids':['source.read'],
            'verification_focus':{},'bound_source_assets':[row]}
        out=verification_packet(state,data);asset=out['bound_source_assets'][0]
        self.assertEqual(asset['path'],row['path']);self.assertNotIn('read',asset)
        self.assertEqual(asset['delivery'],'INDEX_ONLY;source.read(path,artifact_id)')
        self.assertEqual(out['candidate_digest'],data['candidate_digest'])
        row['read']['arguments']['limit']=200
        out=verification_packet(state,data);asset=out['bound_source_assets'][0]
        self.assertEqual(asset['read'],row['read']);self.assertEqual(asset['sha256'],row['sha256'])


class SearchMissionTests(unittest.TestCase):
    def test_a_real_large_search_record_continues_through_plan_repair_code_tests_and_publication(self):
        selected='discovery_reference.py';needle='REFERENCE_ANCHOR'
        class Boundary(cycle.CognitiveBoundary):
            chunks=[];search_complete=False
            def reason(self,run,call):
                searched=[o for o in run['observations']if o['operation']['capability']=='source.search']
                if not searched:return loop.brief('source.search',{'path':selected,'needle':needle,'offset':0})
                if not self.search_complete:
                    payload=prompt_data(call['prompt'])['latest_tool_result'];result=payload['result']
                    shown=result.get('matches')if payload['capability']=='source.search'else result.get('value')
                    if type(shown)is dict:
                        if shown.get('units')!='CHARACTERS':raise AssertionError('Expected literal match-content delivery')
                        offset=shown['offset'];text=shown['text']
                    elif type(shown)is str:offset=result['cursor']['offset'];text=shown
                    elif type(shown)is list:offset=0;text=shown[0]['content']
                    else:raise AssertionError('Search content must stay literal')
                    if offset!=sum(map(len,self.chunks)):raise AssertionError('Search continuation overlapped or skipped source')
                    self.chunks.append(text)
                    window=call.get('transport_delivery')or{}
                    if window.get('next_read'):
                        return loop.brief('context.read',window['next_read'])
                    expected=searched[0]['result']['matches'][0]['content']
                    if ''.join(self.chunks)!=expected:raise AssertionError('Search content was not recovered exactly')
                    self.search_complete=True
                if not run.get('goal_agenda'):
                    # The discovery-only reference file is not a fourth
                    # requested product. Read the three actual goal owners.
                    acquired={o['operation']['arguments'].get('path')for o in run['observations']
                        if o['operation']['capability']=='source.read'}
                    for name in ('compass.py','navigator.py','context_menu.py'):
                        if name not in acquired:return loop.brief('source.read',{'path':name,'limit':1500})
                    return loop.brief('goal.plan',{'source':{'work':[{
                        'description':'Use the Compass appearance in Navigator; preserve its callable interface.',
                        'paths':['navigator.py']}],'evidence':[{
                        'description':'Check each changed appearance function against Compass on the actual post-image.'}]},'data':[]})
                return super().reason(run,call)
        helper=cycle.CognitiveMissionTests('runTest');self.addCleanup(helper.doCleanups)
        # The richer R91 carrier can deliver the earlier fixture whole. Keep
        # this an actual multi-page mission by retaining a longer literal
        # operator goal as well; no fake size counter or lower limit is used.
        goal=cycle.GOAL+' Preserve exact quoted reference bytes without inventing output.'*10
        with patch.dict(cycle.ORIGINALS,{selected:'#'+('\\"'*350)+needle+('\\"'*500)+'\n'}),patch.object(cycle,'GOAL',goal):
            host,service,_,start=helper.fixture(coordinator='SAAS')
            models=Boundary();service.models=models
            run,states=helper.drive(service,start)
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')or(run.get('calls')or[{}])[-1].get('last_observation')))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertTrue(models.search_complete);self.assertGreaterEqual(len(models.chunks),2)
        nested=[c for c in models.calls if(c.get('transport_delivery')or{}).get('read','').endswith('/matches/0/content')]
        self.assertTrue(nested,'A real SourceWorkspace.search row must cross the nested delivery boundary')
        self.assertEqual(models.worker_turns,2)
        self.assertEqual(run['goal_agenda']['revision'],2)
        checks=[o['result']['status']for o in run['observations']if o['operation']['capability']=='source.check']
        self.assertIn('FAIL',checks);self.assertIn('PASS',checks)
        for call in models.calls:
            if call['provider']=='SAAS':self.assertLessEqual(call['transport_preflight']['characters'],7000)
        for state in states:
            self.assertEqual(state['goal'],start['goal']);self.assertEqual(state['bound_subject'],start['bound_subject'])
        for name in cycle.TARGETS:
            expected='def appearance():\n    return "compass"\n'
            self.assertEqual((host.root/name).read_text(),expected)
        self.assertFalse(run['goal_verified']);self.assertTrue(run['declared_outcome_verified'])


if __name__=='__main__':unittest.main()
