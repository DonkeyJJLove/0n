"""New LOCAL-first mission flow over actual journals and source owners.

Cognitive responses are inert fixtures. No model, SaaS, native service or user
project is called; completion assertions concern local phase evidence only.
"""
from copy import deepcopy
from hashlib import sha256
import json
import time
from threading import Event
import unittest
from unittest.mock import patch
from legacy_outline_fixture_r16_9 import historical_outline_factory

import test_branch_canonical_r16_1 as canonical_fixture
from fleet_fixture_r16_7 import FleetOwner, bound_worker_reply
from lion_studio.branch_development import BranchDevelopment
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_outline import POLICY
from lion_studio.store import ConflictError,digest


class LocalOutlineIntegrationTests(unittest.TestCase):
    invoke=canonical_fixture.BranchCanonicalR161Tests.invoke
    wait_for=canonical_fixture.BranchCanonicalR161Tests.wait_for

    def setUp(self):
        canonical_fixture.BranchCanonicalR161Tests.setUp(self)
        self.owner=FleetOwner();self.hub.invoke=self.owner
        self.model_calls=[];self.provider_calls=[];self.model_hook=None
        self.binding={'enabled':True,'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'}
        self.service.invoke=self.local
        self.service.ensure_provider=self.provider
        self.broker.on_readback=lambda rid:self.service.advance_pending(request_id=rid)
        self.broker.max_watch_seconds=10
        self.services=[self.service]
        self.addCleanup(self.finish_jobs)

    def finish_jobs(self):
        # OUTLINE_READY is durable before the background timing/event tail.
        # Let those real local owners finish before deleting their SQLite files.
        deadline=time.monotonic()+4
        while any(service.fleet.outline_jobs for service in self.services) and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertFalse(any(service.fleet.outline_jobs for service in self.services))

    def local(self,operation,arguments):
        if operation=='runtime.binding':return deepcopy(self.binding)
        self.assertEqual(operation,'runtime.model.invoke')
        self.model_calls.append(deepcopy(arguments))
        data=prompt_data(arguments['message'])
        if self.model_hook:self.model_hook(data,arguments)
        if arguments.get('instruction_profile')=='SOURCE_WORKER_V2':
            proposal={'changes':[{'source_index':0,'old_text':data['files'][0]['content'],
                'new_text':'# outline integration\n'+data['files'][0]['content']}]}
        else:proposal={'schema':'lion.local-task-outline/v1',
            'title':'Szkic zadania','summary':'Lokalna propozycja, przed oceną SaaS.',
            'steps':[{'id':'o1','description':'Rozwiń wskazany istniejący plik.',
                'source_refs':[data['source_pins'][0]['path']],'verification':['Zachowano dotychczasowy wynik.']}],
            'needs':[],'unknowns':[]}
        return bound_worker_reply(arguments, {'status':'COMPLETED','provider':'local_model','answer':json.dumps(proposal,ensure_ascii=False),
            'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':self.binding['local_model_url']+'/v1/chat/completions',
                'instruction_profile':arguments['instruction_profile'],'model_inference_observed':True,
                'request_payload_sha256':sha256(json.dumps(arguments,sort_keys=True).encode()).hexdigest()}})

    def provider(self):
        self.provider_calls.append('EXPLICIT_SAAS_START')
        raise ValueError('CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK')

    def prepare(self,identifier='outline-integration',description='Dodaj proste podsumowanie wykonania po zakończeniu programu.'):
        with historical_outline_factory():
            return self.prepare_current(identifier, description)

    def prepare_current(self,identifier='outline-integration',description='Dodaj proste podsumowanie wykonania po zakończeniu programu.'):
        return self.service.prepare({'id':identifier,'execution_mode':'IMPLEMENT','description':description,
            'ref':{'kind':'SOURCE_FILE','id':'core.py'},'context':{},
            'source_selection':[{'path':'core.py','sha256':self.service.source.read('core.py')['sha256']}]})['run']

    def start(self,run):return self.service.start({'id':run['id'],'expected_digest':run['digest']})['run']

    def read_until(self,identifier,states):
        def read():
            run=self.service.observe(identifier)['run']
            return run if run['state'] in states else None
        return self.wait_for(read)

    def ready(self,identifier='outline-integration'):
        prepared=self.prepare(identifier);self.start(prepared)
        return self.read_until(identifier,{'OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})

    def reopen(self):
        self.service=BranchDevelopment(self.workspace,self.model,self.devices,self.registry,
            source_root=self.root,ensure_provider=self.provider,invoke=self.local)
        self.services.append(self.service)

    def test_old_global_saas_barrier_does_not_block_local_outline_or_start_saas(self):
        prepared=self.prepare()
        self.assertEqual(prepared['outline_policy'],POLICY)
        self.assertEqual(self.model_calls,[]);self.assertEqual(self.provider_calls,[])
        self.start(prepared);result=self.read_until(prepared['id'],{'OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'OUTLINE_READY',result.get('reason'))
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(result['call_count'],0);self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_original_instruction_and_source_hash_survive_the_local_proposal(self):
        text='Dodaj na końcu wynik: "KONIEC", pozostawiając obecne API i kod.'
        prepared=self.prepare(description=text);self.start(prepared)
        result=self.read_until(prepared['id'],{'OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'OUTLINE_READY',result.get('reason'))
        sent=prompt_data(self.model_calls[0]['message'])
        self.assertEqual(sent['description'],text);self.assertEqual(result['description'],text)
        self.assertEqual(result['task_outline']['provenance']['description_digest'],digest(text))
        # The model receives pin identities; complete write-policy and ownership
        # metadata stay in the durable mission, bound by owner provenance.
        self.assertEqual(sent['source_pins'],[
            {'path':pin['path'],'sha256':pin['sha256']} for pin in prepared['source_pins']])
        self.assertEqual(result['source_pins'],prepared['source_pins'])
        self.assertEqual(result['task_outline']['provenance']['source_pins_digest'],digest(prepared['source_pins']))
        for visible,original in zip(sent['source_package'],prepared['planning_data']['source_package']):
            self.assertEqual(visible['content'],original['content'])
            self.assertEqual(visible['context_windows'],original['context_windows'])
        self.assertEqual(len(sent['source_package']),len(prepared['planning_data']['source_package']))
        self.assertEqual(
            [(row['path'],row['replace_existing']) for row in sent['execution_capabilities']['files']],
            [(row['path'],row['replace_existing']) for row in prepared['execution_capabilities']['files']])
        self.assertEqual(result['planning_data']['description'],text)
        self.assertEqual(result['planning_data']['local_task_outline']['provenance']['input_digest'],sent['input_digest'])
        self.assertNotIn('input_digest',result['task_outline']['proposal'])
        self.assertNotIn('request_id',result['task_outline']['proposal'])
        self.assertTrue(self.model_calls[0]['message'].startswith('RUN=cognitive-'))
        self.assertNotEqual(result['state'],'CHANGES_APPLIED');self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_second_explicit_start_records_saas_refusal_and_preserves_outline_deadline(self):
        result=self.ready();self.assertEqual(result['state'],'OUTLINE_READY',result.get('reason'))
        proof=deepcopy(result['task_outline']);deadline=result['deadline_unix'];admitted=result['admitted_at']
        second=self.start(result)
        self.assertEqual(second['state'],'OUTLINE_READY');self.assertIn('SAAS_CONTINUATION_BLOCKED',second['reason'])
        self.assertEqual(second['task_outline'],proof);self.assertEqual(second['deadline_unix'],deadline)
        self.assertEqual(second['admitted_at'],admitted);self.assertEqual(len(self.model_calls),1)
        self.assertEqual(len(self.provider_calls),1);self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_elapsed_overall_deadline_stops_before_any_saas_continuation(self):
        result=self.ready();self.assertEqual(result['state'],'OUTLINE_READY',result.get('reason'))
        self.wait_for(lambda:result['id'] not in self.service.fleet.outline_jobs)
        deadline=result['deadline_unix']
        with patch('lion_studio.development_fleet.time.time',return_value=deadline+1):
            expired=self.start(result)
        self.assertEqual(expired['state'],'TIMED_OUT');self.assertEqual(expired['deadline_unix'],deadline)
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_source_drift_before_local_invocation_stops_without_any_provider_call(self):
        prepared=self.prepare();(self.root/'core.py').write_bytes(b'def value():\n    return 2\n')
        with self.assertRaises(ConflictError):self.start(prepared)
        self.assertEqual(self.model_calls,[]);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_source_drift_after_model_return_cannot_accept_or_advance_outline(self):
        self.model_hook=lambda data,args:(self.root/'core.py').write_bytes(b'def value():\n    return 2\n')
        prepared=self.prepare();self.start(prepared)
        stopped=self.read_until(prepared['id'],{'OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
        self.assertNotIn('task_outline',stopped);self.assertEqual(len(self.model_calls),1)
        self.start(stopped);self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])

    def test_runtime_binding_drift_after_model_return_cannot_advance_to_saas(self):
        self.model_hook=lambda data,args:self.binding.update(binding_digest='b'*64)
        prepared=self.prepare();self.start(prepared)
        stopped=self.read_until(prepared['id'],{'OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
        self.assertNotIn('task_outline',stopped);self.assertEqual(len(self.model_calls),1)
        self.start(stopped);self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])

    def test_cancelled_local_result_is_archived_without_continuation_or_replay(self):
        entered=Event();release=Event();self.addCleanup(release.set)
        def pause(data,args):entered.set();self.assertTrue(release.wait(3),'test cancellation did not release fixture inference')
        self.model_hook=pause;prepared=self.prepare();self.start(prepared)
        self.assertTrue(entered.wait(2),'LOCAL invocation did not enter fixture boundary')
        current=self.service.get(prepared['id'])['run']
        cancelled=self.service.cancel({'id':current['id'],'expected_revision':current['revision']})['run']
        self.assertEqual(cancelled['state'],'CANCELLED');release.set()
        self.wait_for(lambda:prepared['id'] not in self.service.fleet.outline_jobs)
        archived=self.service.get(prepared['id'])['run']
        self.assertEqual(archived['state'],'CANCELLED');self.assertNotIn('task_outline',archived)
        self.assertIn('outline_late_observation',archived);self.start(archived)
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_unknown_local_outcome_reopens_without_model_replay(self):
        def unknown(data,args):raise OSError('FIXTURE_RESPONSE_CONNECTION_LOST')
        self.model_hook=unknown;prepared=self.prepare();self.start(prepared)
        stopped=self.read_until(prepared['id'],{'OUTLINE_OUTCOME_UNKNOWN','OUTLINE_BLOCKED'})
        self.assertEqual(stopped['state'],'OUTLINE_OUTCOME_UNKNOWN',stopped.get('reason'))
        self.wait_for(lambda:prepared['id'] not in self.service.fleet.outline_jobs);self.reopen()
        for _ in range(2):self.service.observe(prepared['id']);self.start(stopped)
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])

    def interrupt_phase_commit(self):
        mission=self.service.fleet.outline_mission;finish=mission._finish
        def interrupted(db,program,phase,attempt,outcome):
            if phase=='LOCAL_OUTLINE':raise OSError('FIXTURE_HELP_PHASE_COMMIT_LOST')
            return finish(db,program,phase,attempt,outcome)
        mission._finish=interrupted

    def test_durable_local_result_reconciles_after_restart_without_reinvoking_model(self):
        self.interrupt_phase_commit();prepared=self.prepare();self.start(prepared)
        # Read the raw owner document so foreground reconciliation cannot hide
        # the intentionally interrupted phase checkpoint before reopening.
        self.wait_for(lambda:self.service._load(prepared['id'])['payload']['state']=='OUTLINE_OUTCOME_UNKNOWN')
        raw=self.service._load(prepared['id'])['payload'];self.assertIn('task_outline',raw)
        self.wait_for(lambda:prepared['id'] not in self.service.fleet.outline_jobs);self.reopen()
        recovered=self.service.observe(prepared['id'])['run']
        self.assertEqual(recovered['state'],'OUTLINE_READY',recovered.get('reason'))
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])
        self.assertEqual(recovered['task_outline']['output_digest'],raw['task_outline']['output_digest'])

    def test_durable_outline_restart_rechecks_actual_source_currentness(self):
        self.interrupt_phase_commit();prepared=self.prepare();self.start(prepared)
        self.wait_for(lambda:self.service._load(prepared['id'])['payload']['state']=='OUTLINE_OUTCOME_UNKNOWN')
        self.wait_for(lambda:prepared['id'] not in self.service.fleet.outline_jobs)
        (self.root/'core.py').write_bytes(b'def value():\n    return 2\n');self.reopen()
        recovered=self.service.observe(prepared['id'])['run']
        self.assertNotEqual(recovered['state'],'OUTLINE_READY')
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])

    def test_durable_outline_restart_rechecks_actual_runtime_binding(self):
        self.interrupt_phase_commit();prepared=self.prepare();self.start(prepared)
        self.wait_for(lambda:self.service._load(prepared['id'])['payload']['state']=='OUTLINE_OUTCOME_UNKNOWN')
        self.wait_for(lambda:prepared['id'] not in self.service.fleet.outline_jobs)
        self.binding.update(binding_digest='b'*64);self.reopen()
        recovered=self.service.observe(prepared['id'])['run']
        self.assertNotEqual(recovered['state'],'OUTLINE_READY')
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])

    def worker_plan(self,data,drone='drone:builder-01'):
        from lion_studio.development_fleet import COORDINATED_PLAN_ID
        return {'schema':COORDINATED_PLAN_ID,'title':'Komentarz','summary':'Minimalna zmiana z niezależną kontrolą.',
            'steps':[{'id':'s1','title':'Komentarz','description':'Zmień przypięty plik i odczytaj zapis.',
                'source_refs':['core.py'],'target_refs':['source:core.py'],'depends_on':[],
                'verification':['Składnia i komentarz; zachowanie wymaga osobnych dowodów.']}],
            'changes':[],'unknowns':[],'needs':[],
            'worker_tasks':[{'id':'w1','drone_id':drone,'depends_on':[],
                'order':{'schema':'lion.source-worker-order/v1','request_id':data['request_id'],
                    'intent_digest':data['intent_digest'],'worker_ref':'worker.source.local',
                    'instruction':'Dodaj komentarz outline integration.','source_refs':['core.py'],
                    'verification':['Komentarz obecny, AST zachowane.']}}]}

    def test_outline_saas_worker_review_and_actual_owner_apply_form_one_bounded_flow(self):
        self.service.ensure_provider=lambda:self.provider_calls.append('EXPLICIT_SAAS_START') or {'state':'CANONICAL_NODE_READY'}
        self.owner.plan_factory=self.worker_plan
        prepared=self.prepare(description='Dodaj komentarz: outline integration');self.start(prepared)
        outlined=self.read_until(prepared['id'],{'OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})
        self.assertEqual(outlined['state'],'OUTLINE_READY',outlined.get('reason'))
        deadline=outlined['deadline_unix'];self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.start(outlined)
        result=self.read_until(prepared['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION','NEEDS_DECISION'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(result['deadline_unix'],deadline);self.assertEqual(len(self.provider_calls),1)
        self.assertEqual(len(self.model_calls),2)
        self.assertEqual([call['instruction_profile'] for call in self.model_calls],['LOCAL_TASK_OUTLINE_V1','SOURCE_WORKER_V2'])
        self.assertEqual(prompt_data(self.model_calls[1]['message'])['operator_instruction'],prepared['description'])
        self.assertEqual((self.root/'core.py').read_bytes(),b'# outline integration\n'+self.original)
        self.assertEqual(result['change_bundle']['status'],'APPLIED')
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified']);self.assertEqual(result['goal_status'],'NOT_VERIFIED')

    def test_saas_cannot_assign_an_analyst_as_a_source_worker(self):
        from lion_studio.development_worker import intent_digest
        prepared=self.prepare()
        plan=self.worker_plan({'request_id':prepared['id'],'intent_digest':intent_digest(prepared)},drone='drone:analyst')
        with self.assertRaises(ValueError):self.service.fleet.validate_plan(prepared,plan)
        self.assertEqual(self.model_calls,[]);self.assertEqual(self.provider_calls,[])

    def test_logical_analyst_identity_matches_lpcl_and_is_never_a_source_worker(self):
        prepared=self.prepare();analyst=next(drone for drone in prepared['logical_fleet'] if drone['role']=='ANALYST')
        self.assertEqual(analyst['provider'],'LOCAL')
        self.assertIn(analyst['id'],prepared['outline_prompt_preview'])
        builders=[drone for drone in prepared['logical_fleet'] if drone['role']=='BUILDER']
        self.assertTrue(builders);self.assertNotIn(analyst['id'],{drone['id'] for drone in builders})
        for key in ['drone:coordinator','drone:architect','drone:reviewer']:
            self.assertEqual(next(drone for drone in prepared['logical_fleet'] if drone['id']==key)['provider'],'SAAS')


if __name__=='__main__':unittest.main()
