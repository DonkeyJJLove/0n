"""The I51 missing coverage refusal must remain repairable and finite."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from lion_studio import problem_agenda as agenda,problem_verifiers as verifiers
from lion_studio.problem_check_configuration import CheckConfigurationError
from lion_studio.problem_solving import ProblemSolving,saas_preflight
from lion_studio.problem_plan_review import GENERATION_INSTRUCTION
from lion_studio.cognitive_prompt import prompt_data,cognitive_prompt
from lion_studio.store import digest


class CheckConfigurationTests(unittest.TestCase):
    def witness(self):
        return json.loads((Path(__file__).parent/'fixtures/problem_configuration_i51.json').read_bytes())

    def prepared(self):
        s=deepcopy(self.witness()['state'])
        index=next(i for i,o in enumerate(s['observations']) if o['result'].get('reason')=='PROBLEM_VERIFIER_EVIDENCE_CASE_IDS')
        operation=deepcopy(s['observations'][index]['operation']);s['observations']=s['observations'][:index]
        s.update(state='REASONING',pending=operation,stalls=2,active_call=None);s.pop('defer',None)
        return s,operation

    def verify(self,state,operation):
        args=operation['arguments'];changes=state['artifacts'][args['artifact_id']]['value']['changes']
        return verifiers.verify(state,None,changes,args['behavior_provider'],args['configuration'])

    def test_actual_repeated_samples_are_legal_but_missing_assigned_id_is_exact(self):
        s,operation=self.prepared();before=deepcopy(s)
        with patch('lion_studio.problem_verifiers.source_run',side_effect=AssertionError('No behavioral execution')):
            with self.assertRaises(CheckConfigurationError) as raised:self.verify(s,operation)
        self.assertEqual(raised.exception.details['missing_ids'],[s['goal_agenda']['obligations'][-1]['id']])
        self.assertFalse(raised.exception.details['duplicate_samples'])
        self.assertEqual(str(raised.exception),'PROBLEM_VERIFIER_EVIDENCE_CASE_IDS')
        self.assertEqual(s,before)

    def service(self):
        owner=object.__new__(ProblemSolving)
        class Tools:
            def run(inner,state,operation):return self.verify(state,operation)
        owner.tools=Tools();owner._save=lambda s:s;owner.view=lambda s:s
        owner._event=lambda *args,**kwargs:None
        owner._submit_ready_results=lambda s:None
        owner._known_stall_handoff=lambda s:None
        return owner

    def test_owner_keeps_one_configuration_recovery_without_behavioral_proof(self):
        s,operation=self.prepared();before=deepcopy(s);owner=self.service();owner._operate(s)
        self.assertEqual(s['state'],'REASONING');self.assertEqual(s['stalls'],1)
        result=s['observations'][-1]['result']
        self.assertEqual(result['status'],'REJECTED_PROPOSAL');self.assertTrue(result['control_recovery_applied'])
        self.assertEqual(s['observations'][:-1],before['observations'])
        self.assertEqual(s['behavior_receipts'],before['behavior_receipts'])
        self.assertEqual(s['artifacts'],before['artifacts']);self.assertEqual(s['source_effect'],'NONE')
        self.assertFalse(agenda.closure(s)['ready']);self.assertEqual(s['model_calls'],before['model_calls'])

    def test_different_invalid_configuration_spellings_cannot_reset_again(self):
        s,operation=self.prepared();owner=self.service();budget=deepcopy(s['budget']);owner._operate(s)
        for number in (16,17):
            op=deepcopy(operation);op['id']='controlled-config-'+str(number)
            op['arguments']['configuration']['cases'][0]['args']=[number]
            s.update(pending=op,step=number);owner._operate(s)
            self.assertFalse(s['observations'][-1]['result']['control_recovery_applied'])
        self.assertEqual(s['state'],'DEFERRED');self.assertEqual(len(s['checker_configuration_recovery']),1)
        self.assertEqual(s['budget'],budget);self.assertFalse(agenda.closure(s)['ready'])

    def test_actual_ten_row_plan_meanings_fit_separate_saas_critique(self):
        x=self.witness();s=x['state'];a=next(a for a in x['attempts'] if a['purpose']=='PLAN_REVIEW')
        data=prompt_data(a['prompt']);before=deepcopy(data)
        text,c=cognitive_prompt(GENERATION_INSTRUCTION,data,mission_id=s['program']['mission_id'],call_id=a['id'],
            provider='SAAS',recipient_kind='LOGICAL_DRONE',recipient_id=a['prompt_contract']['recipient_id'],operator_goal=s['goal'])
        measured=saas_preflight(s,{**a,'provider':'SAAS','prompt':text,'context_digest':digest({'data':data,'contract':c})})
        self.assertLessEqual(measured['characters'],measured['limit']);self.assertEqual(prompt_data(text),before)
        self.assertEqual(len(data['derived_plan']['rows']),10)
