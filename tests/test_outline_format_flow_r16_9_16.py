"""Production HTTP/journal/mission owners, exact final answers, isolated files."""
from copy import deepcopy
from hashlib import sha256
import json
from unittest.mock import patch
import unittest

from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_outline import prepare_outline
from lion_studio.development_outline_format import contract
from lion_studio.store import digest
import test_outline_full_chain_r16_9_2 as base
from test_outline_format_r16_9_16 import FIXTURE


class OutlineFormatFlowTests(unittest.TestCase):
    for _method in ('setUp','invoke','wait_for','base_setup','finish_jobs','local','provider','start',
                    'read_until','worker_plan','route_invocations','reopen_real','outline_until_stopped'):
        locals()[_method]=getattr(base.OutlineFullChainTests,_method)
    del _method

    def prepare_incident(self, identifier='outline-format-incident'):
        for path,text in FIXTURE['source_baseline'].items():
            file=self.root/path;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(text.encode())
        self.outline_finish=['stop'];self.final_answers=[a['answer'] for a in FIXTURE['attempts']]
        def response(result,body):
            index=len(self.http_model_calls)-1
            result['choices'][0]['message']['content']=self.final_answers[min(index,len(self.final_answers)-1)]
        self.model_response_hook=response
        with patch('lion_studio.development_task_interpretation.contract',return_value=None):
            return self.service.prepare({'id':identifier,'execution_mode':'IMPLEMENT','description':FIXTURE['description'],
                'ref':{'kind':'SOURCE_FILE','id':FIXTURE['source_pins'][0]['path']},
                'source_selection':[{'path':p['path'],'sha256':p['sha256']} for p in FIXTURE['source_pins']]})['run']

    def no_writes(self):
        for path,text in FIXTURE['source_baseline'].items():self.assertEqual((self.root/path).read_bytes(),text.encode())

    def test_captured_two_finals_reach_outline_ready_with_one_declared_correction_and_exact_journal(self):
        prepared=self.prepare_incident();self.start(prepared);ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.assertEqual(len(self.http_model_calls),2);self.assertEqual(self.provider_calls,[])
        attempts=ready['outline_attempts'];self.assertEqual([a['outcome']['status'] for a in attempts],['REJECTED','VALID'])
        correction=prompt_data(self.http_model_calls[1]['messages'][-1]['content'])['correction']
        self.assertEqual(len(correction['validation_issues']),3)
        self.assertNotIn('text',correction['previous_output'])
        routed=self.route_invocations()
        self.assertEqual([r['result']['answer'] for _,r in routed],self.final_answers)
        self.assertEqual(ready['task_outline']['raw_response'],self.final_answers[1])
        self.assertEqual(ready['planning_data']['local_task_outline']['format_evidence'],ready['task_outline']['format_evidence'])
        self.assertEqual(ready['source_pins'],prepared['source_pins']);self.no_writes()
        self.reopen_real();observed=self.service.observe(prepared['id'])['run']
        self.assertEqual(observed['state'],'OUTLINE_READY');self.assertEqual(len(self.http_model_calls),2)

    def test_saas_is_separate_explicit_start_and_receives_independent_intent_plus_conversion_evidence(self):
        prepared=self.prepare_incident();self.final_answers=self.final_answers[1:]
        self.start(prepared);ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'));self.assertEqual(len(self.http_model_calls),1)
        captured=[]
        def plan(data):
            captured.append(deepcopy(data))
            return {'schema':'lion.fleet-implementation-plan/v2','title':'Potrzebne rozstrzygnięcie',
                'summary':'SaaS osobno ustala znaczenie przemieszczania.', 'steps':[], 'unknowns':[], 'changes':[],
                'worker_tasks':[], 'needs':[{'kind':'INTENT_AMBIGUITY','reason':'Czy przesuwać panel, czy artefakt?',
                    'predicate':'Określ przedmiot przemieszczania.'}]}
        self.owner.plan_factory=plan
        self.service.ensure_provider=lambda:self.provider_calls.append('EXPLICIT_SAAS_START') or {'state':'CANONICAL_NODE_READY'}
        self.start(ready);stopped=self.read_until(ready['id'],{'NEEDS_DECISION','NEEDS_SOURCE','REJECTED','BLOCKED'})
        self.assertEqual(stopped['state'],'NEEDS_DECISION',stopped.get('reason'))
        self.assertEqual(captured[-1]['description'],FIXTURE['description'])
        handoff=captured[-1]['local_task_outline']
        self.assertEqual(handoff['format_evidence'],ready['task_outline']['format_evidence'])
        self.assertEqual(handoff['proposal'],ready['task_outline']['proposal'])
        self.assertEqual(self.provider_calls,['EXPLICIT_SAAS_START']);self.assertEqual(len(self.http_model_calls),1);self.no_writes()

    def test_invalid_second_final_is_terminal_and_does_not_start_saas_or_third_local_call(self):
        prepared=self.prepare_incident();self.final_answers=self.final_answers[:1]
        self.start(prepared);blocked=self.outline_until_stopped(prepared)
        self.assertEqual(blocked['state'],'OUTLINE_BLOCKED');self.assertEqual(len(self.http_model_calls),2)
        # This historical contract can prepare the separately introduced
        # interpretation policy, but its two invocations cannot be replayed.
        self.assertTrue(blocked['outline_control']['successor']['allowed'])
        self.service.observe(blocked['id']);self.start(blocked)
        self.assertEqual(len(self.http_model_calls),2);self.assertEqual(self.provider_calls,[]);self.no_writes()

    def test_historical_known_rejection_prepares_one_new_format_program_without_replay(self):
        # Construct the historical input before registration, exactly as a
        # prior application version would. Its program/output stays immutable.
        original=prepare_outline
        def historical(run):
            run.pop('outline_format_contract',None)
            return original(run)
        with patch('lion_studio.development_outline.prepare_outline',side_effect=historical):
            prepared=self.prepare_incident('old-format-program')
        self.start(prepared);old=self.outline_until_stopped(prepared)
        self.assertEqual(old['state'],'OUTLINE_BLOCKED',old.get('reason'))
        self.assertTrue(old['outline_control']['successor']['allowed'])
        self.wait_for(lambda:old['id'] not in self.service.fleet.outline_jobs)
        before=deepcopy(self.service._load(old['id'])['payload']);calls=len(self.http_model_calls)
        body={'id':'new-format-program','execution_mode':'IMPLEMENT','description':old['description'],
            'ref':old['reference'],'predecessor_id':old['id'],
            'source_selection':[{'path':p['path'],'sha256':p['sha256']} for p in old['source_pins']]}
        successor=self.service.prepare(body)['run']
        self.assertEqual(successor['state'],'PREPARED',successor.get('reason'))
        self.assertEqual(successor['outline_format_contract'],contract())
        self.assertNotEqual(successor['program']['canonical_source_digest'],old['program']['canonical_source_digest'])
        self.assertEqual(successor['description'],old['description']);self.assertEqual(successor['source_pins'],old['source_pins'])
        self.assertEqual(len(self.http_model_calls),calls);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.service._load(old['id'])['payload'],before)
        repeated=self.service.prepare({**body,'id':'duplicate-format-preparation'})['run']
        self.assertEqual(repeated['state'],'DEFERRED');self.assertEqual(repeated['defer']['reason'],'NO_NEW_EVIDENCE')
        self.no_writes()


if __name__=='__main__':unittest.main()
