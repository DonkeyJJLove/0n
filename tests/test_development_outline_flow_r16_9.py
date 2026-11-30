"""Real Studio phase owners with controlled LOCAL and SaaS replies only.

These tests establish admission, receipts and readback boundaries. They do not
claim a live model understands a goal or that a browser/SaaS roundtrip occurred.
"""
from copy import deepcopy
import json
from threading import Event
import time
import unittest
from unittest.mock import patch
from legacy_outline_fixture_r16_9 import historical_outline_factory

import test_fleet_r16_7 as fixture
from lion_studio.branch_development import BranchDevelopment
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_outline import POLICY, SCHEMA
from lion_studio.store import ConflictError


class LocalOutlineFlowTests(unittest.TestCase):
    def setUp(self):
        fixture.FleetTests.setUp(self)
        self.addCleanup(self.finish_outline_jobs)

    def finish_outline_jobs(self):
        deadline=time.monotonic()+4
        while self.service.fleet.outline_jobs and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertFalse(self.service.fleet.outline_jobs)
    ready=fixture.FleetTests.ready
    until=fixture.FleetTests.until
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for

    def start(self,run):
        # These tests exercise each explicit UI action separately; the legacy
        # fleet fixture's full-flow helper deliberately performs both actions.
        return self.service.start({'id':run['id'],'expected_digest':run['digest']})['run']

    def prepared(self,goal='Dodaj na końcu podsumowanie działania aplikacji.'):
        self.previous=self.ready();self.previous_record=deepcopy(self.service._load(self.previous['id']))
        self.outline_calls=[];self.provider_calls=[];self.goal=goal
        original=self.service.invoke
        self.outline_transform=lambda value:value
        def invoke(operation,arguments):
            if operation=='runtime.model.invoke' and arguments.get('instruction_profile')=='LOCAL_TASK_OUTLINE_V1':
                self.outline_calls.append(deepcopy(arguments));data=prompt_data(arguments['message'])
                proposal={'schema':SCHEMA,
                    'title':'Szkic zadania','summary':'Lokalna propozycja interpretacji; SaaS może ją poprawić.',
                    'steps':[{'id':'s1','description':'Oceń cel względem wybranego kodu.',
                        'source_refs':['core.py'],'verification':['Zachowano oryginalny cel.']}],
                    'needs':[],'unknowns':[]}
                value={'status':'COMPLETED','provider':'local_model','answer':json.dumps(proposal,ensure_ascii=False),
                    'runtime_model_receipt':{'requested_recipient':'local_model',
                        'endpoint':'http://127.0.0.1:8772/v1/chat/completions','model_inference_observed':True,
                        'request_payload_sha256':'c'*64,'instruction_profile':'LOCAL_TASK_OUTLINE_V1'}}
                return self.outline_transform(value)
            return original(operation,arguments)
        self.service.invoke=invoke
        def unavailable():
            self.provider_calls.append('ensure_provider')
            raise ValueError('CANONICAL_SAAS_TEMPORARILY_UNAVAILABLE')
        self.service.ensure_provider=unavailable
        self.owner.plan_factory=lambda data:{'schema':'lion.fleet-implementation-plan/v2','title':'Plan po szkicu',
            'summary':'Niezależna kontrolowana propozycja SaaS.',
            'steps':[{'id':'s1','title':'Zmiana','description':'Dodaj komentarz test.',
                'source_refs':['core.py'],'target_refs':['source:core.py'],'depends_on':[],
                'verification':['Komentarz istnieje; AST bez zmian.']}],
            'unknowns':[],'needs':[],'changes':[],
            'worker_tasks':[{'id':'t1','drone_id':'drone:builder-01','depends_on':[],
                'order':{'schema':'lion.source-worker-order/v1','request_id':data['request_id'],
                    'intent_digest':data['intent_digest'],'worker_ref':'worker.source.local',
                    'instruction':'Dodaj komentarz test.','source_refs':['core.py'],
                    'verification':['Komentarz test; AST bez zmian.']}}]}
        with historical_outline_factory():
            return self.service.prepare({'id':'outline-flow-r169','execution_mode':'IMPLEMENT',
                'description':goal,'ref':{'kind':'SOURCE_FILE','id':'core.py'}})['run']

    def outlined(self,goal='Dodaj na końcu podsumowanie działania aplikacji.'):
        run=self.prepared(goal);self.start(run)
        result=self.until(run['id'],{'OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'OUTLINE_READY',result.get('reason'))
        self.wait_for(lambda:run['id'] not in self.service.fleet.outline_jobs)
        return result

    def test_prepare_is_read_only_and_declares_local_phase_and_exact_analyst(self):
        run=self.prepared()
        self.assertEqual(run['state'],'PREPARED');self.assertEqual(run['outline_policy'],POLICY)
        self.assertEqual(run['program']['phase_contracts'][0]['phase_id'],'LOCAL_OUTLINE')
        self.assertEqual(run['outline_preflight']['prompt_contract']['recipient_id'],'drone:analyst')
        self.assertTrue(any(d['id']=='drone:analyst' and d['role']=='ANALYST' and d['provider']=='LOCAL' for d in run['logical_fleet']))
        self.assertEqual(prompt_data(run['outline_prompt_preview'])['description'],self.goal)
        self.assertEqual(self.outline_calls,[]);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_local_outline_finishes_while_saas_is_unavailable_without_a_saas_call(self):
        run=self.outlined()
        self.assertEqual(len(self.outline_calls),1);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.create'),0)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(run['description'],self.goal)
        self.assertEqual(run['planning_data']['description'],self.goal)
        self.assertEqual(run['planning_data']['local_task_outline']['proposal'],run['task_outline']['proposal'])
        self.assertEqual(run['outline_readback']['output_digest'],run['task_outline']['output_digest'])
        self.assertEqual(run['outline_readback']['runtime_binding_digest'],run['local_runtime_binding']['binding_digest'])
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)
        self.assertEqual(self.service._load(self.previous['id']),self.previous_record)

    def test_separate_saas_refusal_is_durable_and_never_repeats_local_or_resets_deadline(self):
        run=self.outlined();before=deepcopy(run['task_outline']);deadline=run['deadline_unix']
        stopped=self.start(run)
        self.assertEqual(stopped['state'],'OUTLINE_READY')
        self.assertIn('SAAS_CONTINUATION_BLOCKED',stopped['reason'])
        self.assertIn('CANONICAL_SAAS_TEMPORARILY_UNAVAILABLE',stopped['saas_blocker']['reason'])
        self.assertEqual(stopped['task_outline'],before);self.assertEqual(stopped['deadline_unix'],deadline)
        self.assertEqual(len(self.outline_calls),1);self.assertEqual(self.provider_calls,['ensure_provider'])
        self.assertEqual(self.owner.count('runtime.conversations.create'),0)

    def test_explicit_continuation_sends_original_goal_and_outline_then_runs_existing_worker_review_owner(self):
        run=self.outlined('Dodaj komentarz: test');deadline=run['deadline_unix'];captured=[]
        plan=self.owner.plan_factory
        self.owner.plan_factory=lambda data:(captured.append(deepcopy(data)) or plan(data))
        self.service.ensure_provider=lambda:{'state':'CANONICAL_NODE_READY'}
        self.start(run)
        result=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(self.outline_calls),1);self.assertEqual(len(self.local_calls),1)
        self.assertEqual(result['deadline_unix'],deadline)
        self.assertEqual(captured[0]['description'],'Dodaj komentarz: test')
        self.assertEqual(captured[0]['local_task_outline']['output_digest'],run['task_outline']['output_digest'])
        self.assertEqual(result['change_bundle']['status'],'APPLIED')
        self.assertEqual(result['saas_review']['verdict'],'APPROVE')
        self.assertEqual((self.root/'core.py').read_text().count('# test'),1)

    def test_duplicate_start_and_poll_never_repeat_a_running_local_call(self):
        run=self.prepared();entered=Event();release=Event();self.addCleanup(release.set)
        def held(value):entered.set();release.wait(8);return value
        self.outline_transform=held;self.start(run);self.assertTrue(entered.wait(8))
        for _ in range(3):
            self.start(self.service.get(run['id'])['run']);self.service.observe(run['id'])
        self.assertEqual(len(self.outline_calls),1);self.assertEqual(self.provider_calls,[])
        release.set();result=self.until(run['id'],{'OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'OUTLINE_READY',result.get('reason'))
        self.wait_for(lambda:run['id'] not in self.service.fleet.outline_jobs)

    def test_cancelled_outline_keeps_late_result_as_evidence_without_advancing(self):
        run=self.prepared();entered=Event();release=Event();self.addCleanup(release.set)
        def held(value):entered.set();release.wait(8);return value
        self.outline_transform=held;self.start(run);self.assertTrue(entered.wait(8))
        current=self.service.get(run['id'])['run']
        self.service.cancel({'id':run['id'],'expected_revision':current['revision']})
        release.set();self.wait_for(lambda:run['id'] not in self.service.fleet.outline_jobs)
        after=self.service.observe(run['id'])['run']
        self.assertEqual(after['state'],'CANCELLED')
        self.assertIn('outline_late_observation',after)
        self.assertNotIn('task_outline',after)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_runtime_no_final_text_is_blocked_without_replay(self):
        run=self.prepared();self.outline_transform=lambda value:{**value,'status':'NO_FINAL_TEXT','answer':'','finish_reason':'length'}
        self.start(run);result=self.until(run['id'],{'OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'OUTLINE_BLOCKED',result.get('reason'))
        self.assertIn('LOCAL_OUTLINE_NO_FINAL_TEXT',result['reason'])
        self.start(result);self.service.observe(run['id'])
        self.assertEqual(len(self.outline_calls),1);self.assertEqual(self.provider_calls,[])

    def test_missing_local_binding_is_a_reviewable_typed_blocker_without_provider_or_model_calls(self):
        self.prepared();original=self.service.invoke
        for index,response in enumerate(({'enabled':False},{'schema':'lion.routing-run/v1','status':'FAILED','result':None})):
            with self.subTest(response=response):
                self.service.invoke=lambda op,args:response if op=='runtime.binding' else original(op,args)
                with historical_outline_factory():
                    run=self.service.prepare({'id':'outline-runtime-missing-'+str(index),'execution_mode':'IMPLEMENT',
                        'description':self.goal,'ref':{'kind':'SOURCE_FILE','id':'core.py'}})['run']
                self.assertEqual(run['state'],'PREPARED')
                self.assertEqual(run['outline_preflight']['status'],'BLOCKED')
                self.start(run);result=self.until(run['id'],{'OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
                self.assertEqual(result['state'],'OUTLINE_BLOCKED',result.get('reason'))
                self.wait_for(lambda:run['id'] not in self.service.fleet.outline_jobs)
                self.assertEqual(result['needs'][0]['kind'],'CAPABILITY')
        self.assertEqual(self.outline_calls,[]);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_selected_source_change_prevents_first_inference(self):
        run=self.prepared();(self.root/'core.py').write_bytes(self.original+b'# editor change\n')
        with self.assertRaisesRegex(ConflictError,'DEVELOPMENT_(SUBJECT|SOURCE)_CHANGED'):self.start(run)
        self.assertEqual(self.outline_calls,[]);self.assertEqual(self.provider_calls,[])

    def test_restart_without_result_marks_unknown_and_never_starts_another_call(self):
        run=self.prepared();self.service.fleet.outline_jobs.add(run['id'])
        with patch.object(self.service.fleet,'outline_worker',lambda identifier:None):self.start(run)
        self.service.fleet.outline_jobs.clear()
        result=self.service.observe(run['id'])['run']
        self.assertEqual(result['state'],'OUTLINE_OUTCOME_UNKNOWN')
        self.start(result);self.service.observe(run['id'])
        self.assertEqual(self.outline_calls,[]);self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_exact_durable_result_repairs_lost_phase_checkpoint_after_reopen_without_inference(self):
        run=self.prepared();mission=self.service.fleet.outline_mission;finish=mission._finish;failed=[]
        def fail_once(db,program,phase,attempt,outcome):
            if phase=='LOCAL_OUTLINE' and outcome.get('state')=='PASS' and not failed:
                failed.append(True);raise OSError('simulated checkpoint acknowledgment loss')
            return finish(db,program,phase,attempt,outcome)
        with patch.object(mission,'_finish',side_effect=fail_once):
            self.start(run)
            self.wait_for(lambda:run['id'] not in self.service.fleet.outline_jobs)
        stored=self.service.get(run['id'])['run']
        self.assertEqual(stored['state'],'OUTLINE_OUTCOME_UNKNOWN')
        self.assertIn('task_outline',stored)
        binding=deepcopy(stored['local_runtime_binding'])
        def readback_only(operation,arguments):
            if operation=='runtime.binding':return {'enabled':True,**binding}
            raise AssertionError('exact readback must not invoke a model')
        self.service=BranchDevelopment(self.workspace,self.model,self.devices,self.registry,source_root=self.root,
            ensure_provider=lambda:(_ for _ in ()).throw(AssertionError('no SaaS during readback')),
            invoke=readback_only)
        repaired=self.service.observe(run['id'])['run']
        self.assertEqual(repaired['state'],'OUTLINE_READY',repaired.get('reason'))
        self.assertNotIn('ended_unix',repaired)
        self.assertEqual(len(self.outline_calls),1)
        phase=next(p for p in self.service.fleet.outline_mission.snapshot(run['id'])['phases'] if p['phase_id']=='LOCAL_OUTLINE')
        self.assertEqual(phase['result']['state'],'PASS')

    def test_expired_whole_program_cannot_be_renewed_by_saas_continuation(self):
        run=self.outlined()
        with self.service.lock:
            row=self.service._load(run['id']);body=deepcopy(row['payload']);body['deadline_unix']=time.time()-1
            self.service._save(row,body)
        result=self.start(self.service.get(run['id'])['run'])
        self.assertEqual(result['state'],'TIMED_OUT')
        self.assertEqual(self.provider_calls,[]);self.assertEqual(len(self.outline_calls),1)


if __name__=='__main__':unittest.main()
