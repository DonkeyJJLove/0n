"""Producer identity must survive indexing into every bounded owner role."""
from copy import deepcopy
import unittest
from lion_studio.problem_prompt_view import selected_delivery,indexed_navigation_delivery
from lion_studio.problem_saas_context import fit_tool_window
from lion_studio.store import canonical,digest


class RoleWindowTests(unittest.TestCase):
    def state(self,fields=False):
        projected={'projection':'WINDOW_OF_RETAINED_VALUE','read':'/input_context/large',
            'digest':'a'*64,'offset':0,'next_offset':8,'total':8}
        if fields:
            projected['fields']={str(i):{'read':'/input_context/large/'+str(i),'type':'dict','value':{'status':False}}for i in range(8)}
        else:projected['items']=[{'read':'/input_context/large/'+str(i),'type':'dict'}for i in range(8)]
        result={'status':'INDEXED','value':projected,'root_ref':'/input_context/large','root_digest':'a'*64,
            'cursor':{'offset':0,'next_offset':8,'total':10,'complete':False}}
        row={'id':'owned-index','operation':{'capability':'context.read','arguments':{'pointer':'/input_context/large'}},'result':result}
        return {'observations':[row]}
    def packet(self,state):
        row=state['observations'][0]
        delivery={'capability':'context.read','read':'/observations/owned-index/result',
            'result_digest':digest(row['result']),'result':deepcopy(row['result'])}
        return {'goal':'literal goal','frozen_criteria':[{'op':'eq','expected':False}],
            'latest_tool_result':indexed_navigation_delivery(delivery)}
    def measure(self,value):
        return canonical(value),{}, {'characters':len(canonical(value)),'limit':1000}
    def test_indexed_list_keeps_owner_digest_and_measured_continuation(self):
        state=self.state();packet=self.packet(state)
        self.assertEqual(packet['latest_tool_result']['result_digest'],digest(state['observations'][0]['result']))
        output=fit_tool_window(state,packet,self.measure);self.assertIsNotNone(output)
        data,(_,_,preview),window=output
        self.assertLessEqual(preview['characters'],1000)
        self.assertEqual(data['goal'],packet['goal']);self.assertEqual(data['frozen_criteria'],packet['frozen_criteria'])
        self.assertGreater(window['next_offset'],0);self.assertLess(window['next_offset'],8)
        self.assertEqual(window['next_read']['pointer'],'/input_context/large')
    def test_dictionary_field_index_fits_without_inventing_field_values(self):
        state=self.state(True);packet=self.packet(state);before=deepcopy(state)
        output=fit_tool_window(state,packet,self.measure);self.assertIsNotNone(output)
        selected=output[0]['latest_tool_result']['result']['value']
        self.assertEqual(selected['fields']['0']['value'],{'status':False})
        self.assertTrue(output[2]['next_read']['keys'])
        self.assertIn('UNREAD',selected['field_delivery']);self.assertEqual(state,before)
    def test_changed_or_unowned_digest_cannot_acquire_transport_window(self):
        state=self.state();packet=self.packet(state)
        for fault in ('read','digest'):
            changed=deepcopy(packet)
            if fault=='read':changed['latest_tool_result']['read']='/observations/foreign/result'
            else:changed['latest_tool_result']['result_digest']='b'*64
            self.assertIsNone(fit_tool_window(state,changed,self.measure))


if __name__=='__main__':unittest.main()
