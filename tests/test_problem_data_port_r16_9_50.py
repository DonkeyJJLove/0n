"""The actual missing SaaS interface counterexample, without inference."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio import problem_tools as tools,problem_agenda as agenda
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_recovery import compact_schema
from lion_studio.problem_solving import artifact_value_types,saas_preflight
import test_problem_work_cadence_r16_9_50 as fixtures


class DataPortTests(unittest.TestCase):
    def state(self):
        h=fixtures.WorkCadenceTests('runTest');self.addCleanup(h.doCleanups)
        service,state,models=h.data_state()
        focus={'artifact_id':'result','obligation_ids':['check']}
        data={'goal':state['goal'],'frozen_criteria':state['criteria'],
            'candidate':deepcopy(state['artifacts']['result']),
            'obligations':[{'id':'check','description':'Observe the mean'}],
            'data_verification_focus':focus,'focus_ids':['root'],
            'allowed_action_ids':['goal.revise','artifact.read','context.read','problem.defer']}
        return service,state,models,data

    def test_factored_display_has_an_exact_inverse_for_every_typed_pointer_and_predicate(self):
        _,state,_,data=self.state();focus=data['data_verification_focus'];types=artifact_value_types(state)
        expected=compact_schema(tools._data_verification_generation_schema(focus,types))
        view=tools.data_verification_port(focus,types);actual=deepcopy(view['interface'])
        row=actual['obligations*']['items'];variants=[]
        for path,index in view['check_path_choices']['rows']:
            variants.append({'path*':[path],'predicate*':deepcopy(view['check_predicate_grammars'][index])})
        row['check*']={'oneOf':variants}
        actual['obligations*']['items']={'oneOf':[row]}
        self.assertEqual(actual,expected)
        self.assertIn(['/result/value/mean',next(index for path,index in view['check_path_choices']['rows']
            if path=='/result/value/mean')],view['check_path_choices']['rows'])

    def test_saas_receives_the_missing_typed_revision_port_with_full_absolute_paths(self):
        historical=json.loads((Path(__file__).parent/'fixtures/problem_data_design_missing_interface_i34.json').read_text(encoding='utf-8'))
        self.assertNotIn('interfaces',prompt_data(historical['lpcl_prompt']))
        service,state,models,data=self.state();before=deepcopy(data)
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Projektant sprawdzeń danych',
            instruction='Design a check using the exact shown interface. Never claim PASS.',data=data,max_tokens=3072)
        self.assertNotIn('admission_failure',call)
        actual=prompt_data(call['prompt']);port=actual['interfaces']['goal.revise']
        self.assertEqual(port['obligations*']['items']['kind*'],['EVIDENCE'])
        self.assertEqual(port['obligations*']['items']['artifact_id*'],['result'])
        self.assertIn('/result/value/mean',[row[0] for row in actual['check_path_choices']['rows']])
        self.assertIn('equals',json.dumps(actual['check_predicate_grammars']))
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        self.assertEqual(data,before);self.assertEqual(models.calls,[])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_a_well_formed_design_remains_a_test_proposal_and_an_observed_mismatch_fails(self):
        service,state,models,data=self.state()
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Projektant sprawdzeń danych',
            instruction='Design one check; no verdict.',data=data)
        check={'path':'/result/value/mean','predicate':{'op':'equals','value':999}}
        brief={'focus':'root','reason':'Controlled wrong expectation must produce an actual FAIL.',
            'operation':{'capability':'goal.revise','role':'MODEL','arguments':{
                'reason':'Observe the supplied predicate rather than asserting success.',
                'obligations':[{'id':'check','kind':'EVIDENCE','description':'Test numeric mean',
                    'artifact_id':'result','check':check}]}}}
        service._reserve_reasoning(state,call,json.dumps(brief))
        self.assertEqual(state['pending']['capability'],'goal.revise')
        service.tools.run(state,state['pending'])
        op={'capability':'evidence.check','arguments':{'checks':[check]}}
        self.assertEqual(service.tools.run(state,op)['status'],'FAIL')
        self.assertEqual(state['artifacts']['result']['value'],{'mean':10})
        self.assertEqual(models.calls,[]);self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
