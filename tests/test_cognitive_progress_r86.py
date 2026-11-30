"""A read, a delivery, a plan and a tested effect are separate owner facts."""
from copy import deepcopy
import unittest

from lion_studio import problem_cognitive_progress as progress
from lion_studio.store import digest


class CognitiveProgressTests(unittest.TestCase):
    def state(self,text='x'*1500,base=0):
        result={'status':'OBSERVED','path':'src/component.js','sha256':'a'*64,
            'content':text,'start_offset':base,'end_offset':base+len(text)}
        row={'id':'source-owned','operation':{'capability':'source.read','arguments':{'path':result['path']}},'result':result}
        state={'id':'problem-owned','source_root_binding':'b'*64,'context':{},'observations':[row],
            'calls':[],'source_pins':{result['path']:result['sha256']},'artifacts':{},'source_effect':'NONE','goal_verified':False}
        return state,row
    def selected(self,row):
        return {'latest_tool_result':{'read':'/observations/'+row['id']+'/result',
            'capability':row['operation']['capability'],'result_digest':digest(row['result']),'result':deepcopy(row['result'])}}
    def completed(self,state,record):
        state['calls'].append({'id':'call-'+str(len(state['calls'])),'status':'COMPLETED','context_delivery':record})
    def test_measured_source_delivery_preserves_unicode_exact_owner_and_global_offsets(self):
        state,row=self.state('ą漢😀\nEND',4300);before=deepcopy(state)
        value=progress.delivery(state,self.selected(row));span=value['source_spans'][0]
        self.assertEqual(span['start'],4300);self.assertEqual(span['end'],4307)
        self.assertEqual(span['source']['path'],'src/component.js');self.assertEqual(span['source']['sha256'],'a'*64)
        self.assertEqual(state,before)
        self.completed(state,value);out=progress.view(state)
        self.assertEqual(out['acquisition']['source_characters'],7);self.assertEqual(out['model_delivery']['source_characters'],7)
        self.assertFalse(out['publication']['goal_verified']);self.assertEqual(out['publication']['state'],'NONE')
    def test_observed_acquisition_does_not_imply_completed_model_delivery(self):
        state,row=self.state();record=progress.delivery(state,self.selected(row))
        state['calls']=[{'id':'still-waiting','status':'WAITING_TRANSPORT','context_delivery':record}]
        out=progress.view(state)
        self.assertEqual(out['acquisition']['source_characters'],1500);self.assertEqual(out['model_delivery']['source_characters'],0)
    def test_context_source_window_uses_original_root_not_wrapper_identity(self):
        state,row=self.state();root='/observations/source-owned/result/content'
        result={'status':'OBSERVED','root_ref':root,'root_digest':digest(row['result']['content']),
            'value':'x'*80,'cursor':{'offset':130,'next_offset':210,'total':1500}}
        read={'id':'context-owned','operation':{'capability':'context.read','arguments':{'pointer':root,'offset':130,'limit':80}},'result':result}
        state['observations'].append(read)
        record=progress.delivery(state,self.selected(read));span=record['source_spans'][0]
        self.assertEqual([span['start'],span['end']],[130,210])
        self.assertEqual(span['identity'],progress.delivery(state,self.selected(row))['source_spans'][0]['identity'])
    def test_mismatched_digest_foreign_pointer_or_changed_bytes_do_not_count(self):
        state,row=self.state()
        for change in ('digest','read','text'):
            data=self.selected(row);value=data['latest_tool_result']
            if change=='digest':value['result_digest']='0'*64
            elif change=='read':value['read']='/observations/foreign/result'
            else:value['result']['content']='wrong source text'
            self.assertIsNone(progress.delivery(state,data))
        state['source_pins']['src/component.js']='c'*64
        self.assertIsNone(progress.delivery(state,self.selected(row)))
    def test_schema_and_dict_indexes_are_not_source_characters(self):
        state,_=self.state()
        for value in ({'projection':'WINDOW_OF_RETAINED_VALUE','fields':{'name':{'read':'/problem/name'}}},['kind','paths']):
            row={'id':'schema','operation':{'capability':'context.read','arguments':{'pointer':'/problem/catalog'}},
                'result':{'status':'INDEXED','root_ref':'/problem/catalog','value':value}}
            state['observations'].append(row);self.assertIsNone(progress.delivery(state,self.selected(row)))
    def test_projection_cannot_widen_the_owner_selected_source_window(self):
        state,_=self.state();root='/observations/source-owned/result/content'
        row={'id':'small','operation':{'capability':'context.read','arguments':{'pointer':root,'offset':130,'limit':20}},
            'result':{'status':'OBSERVED','root_ref':root,'value':'x'*20,'cursor':{'offset':130,'next_offset':150,'total':1500}}}
        state['observations'].append(row);data=self.selected(row)
        data['latest_tool_result']['result']['value']={'projection':'MEASURED_RETAINED_TOOL_WINDOW_V1','read':root,'offset':0,'text':'x'*20}
        self.assertIsNone(progress.delivery(state,data))
    def test_actual_incident_legacy_windows_sum_to287_not1500_or_calls(self):
        state,_=self.state();ref='/observations/source-owned/result/content'
        for start,end in ((0,130),(130,208),(208,287),(130,208)):
            state['calls'].append({'id':'c'+str(len(state['calls'])),'status':'COMPLETED','transport_delivery':{
                'policy':'MEASURED_RETAINED_TOOL_WINDOW_V1','read':ref,'offset':start,'next_offset':end,'units':'CHARACTERS'}})
        out=progress.view(state)
        self.assertEqual(out['acquisition']['source_characters'],1500)
        self.assertEqual(out['model_delivery']['source_characters'],287)
        self.assertEqual(out['model_delivery']['completed_responses'],4)
        self.assertFalse(out['publication']['goal_verified'])
    def test_same_coordinates_from_distinct_source_versions_do_not_merge(self):
        state,row=self.state('first');self.completed(state,progress.delivery(state,self.selected(row)))
        newer=deepcopy(row);newer['id']='source-new';newer['result'].update(sha256='c'*64,content='other')
        state['observations'].append(newer);state['source_pins'][newer['result']['path']]='c'*64
        self.completed(state,progress.delivery(state,self.selected(newer)))
        out=progress.view(state);self.assertEqual(out['model_delivery']['source_characters'],10)
        self.assertEqual(out['model_delivery']['source_versions'],2)
    def test_planning_and_deterministic_behavior_evidence_are_reported_separately(self):
        state,_=self.state()
        for name in ('goal.plan','goal.inspect','goal.revise'):
            state['observations'].append({'id':name,'operation':{'capability':name},'result':{'status':'OK'}})
        for i,status in enumerate(('FAIL','PASS')):
            state['observations'].append({'id':'check'+str(i),'operation':{'capability':'source.check'},
                'result':{'behavior':{'status':status}},'observer':'deterministic:source-check','epistemic_class':'OBS'})
        state['artifacts']={'implementation':{'kind':'SOURCE_CHANGES','value':{'changes':[{'path':'src/component.js','content':'candidate'}]}}}
        out=progress.view(state)
        self.assertEqual(out['planning_control'],{'plans':1,'revisions':1,'assessments':1})
        self.assertEqual(out['behavior_checks'],{'FAIL':1,'PASS':1});self.assertEqual(out['implementation']['candidate_paths'],1)
        self.assertEqual(out['publication']['state'],'NONE');self.assertFalse(out['publication']['goal_verified'])


if __name__=='__main__':unittest.main()
