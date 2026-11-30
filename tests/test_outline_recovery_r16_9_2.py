"""Finite outline corrections over real local mission journals, controlled models."""
from copy import deepcopy
from hashlib import sha256
import json
import time
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

import test_local_outline_integration_r16_9 as baseline
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_outline import RECOVERY_POLICY, prepare_outline
from lion_studio.development_outline_recovery import control
from lion_studio.store import ConflictError, digest
from lion_studio.workspace_db import connect_workspace


class OutlineRecoveryTests(unittest.TestCase):
    invoke=baseline.LocalOutlineIntegrationTests.invoke
    setUp=baseline.LocalOutlineIntegrationTests.setUp
    finish_jobs=baseline.LocalOutlineIntegrationTests.finish_jobs
    provider=baseline.LocalOutlineIntegrationTests.provider
    wait_for=baseline.LocalOutlineIntegrationTests.wait_for
    prepare=baseline.LocalOutlineIntegrationTests.prepare_current
    start=baseline.LocalOutlineIntegrationTests.start
    read_until=baseline.LocalOutlineIntegrationTests.read_until

    def local(self,operation,arguments):
        if operation=='runtime.binding':return deepcopy(self.binding)
        if operation=='runtime.model.readback':
            self.read_calls=getattr(self,'read_calls',[])+[deepcopy(arguments)]
            return deepcopy(self.results.get(arguments['invocation_id'],{'status':'NOT_FOUND','provider':'local_model'}))
        self.assertEqual(operation,'runtime.model.invoke')
        self.model_calls.append(deepcopy(arguments));data=prompt_data(arguments['message'])
        index=len(self.model_calls)-1;states=getattr(self,'states',['COMPLETED'])
        status=states[min(index,len(states)-1)]
        proposal={'schema':'lion.local-task-outline/v1','title':'Szkic', 'summary':'Oryginalny cel.',
            'steps':[{'id':'s1','description':'Zrealizuj wybrany cel.',
                'source_refs':[data['source_pins'][0]['path']],'verification':['Sprawdź wynik.']}], 'needs':[],'unknowns':[]}
        answer=json.dumps(proposal,ensure_ascii=False) if status=='COMPLETED' else '{"incomplete":'
        value={'status':status if status!='BAD_JSON' else 'COMPLETED','provider':'local_model','answer':answer,
            'finish_reason':'length' if status=='TRUNCATED' else 'stop',
            'response_sha256':sha256(answer.encode()).hexdigest(),
            'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':self.binding['local_model_url']+'/v1/chat/completions',
                'instruction_profile':arguments['instruction_profile'],'model_inference_observed':True,
                'provider_response_observed':True,'request_payload_sha256':digest(arguments)},
            'local_invocation':{'schema':'lion.local-model-invocation/v1','invocation_id':arguments['_local_invocation_id'],
                'invocation_context_digest':arguments['_local_invocation_context_digest'],
                'runtime_binding_digest':arguments['_expected_runtime_binding_digest'],
                'status':status,'inference_attempt_count':1,'provider_response_observed':True,
                'response_observed_at':datetime.now(timezone.utc).isoformat()}}
        if not hasattr(self,'results'):self.results={}
        self.results[arguments['_local_invocation_id']]=deepcopy(value)
        if getattr(self,'drop_return',False):raise OSError('CONTROLLED_RESPONSE_ACK_LOST')
        return value

    def stopped(self,run):
        return self.read_until(run['id'],{'OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'})

    def read(self,run,**changes):
        run=self.service.get(run['id'])['run'];identity=run['outline_control']['readback']
        body={'id':run['id'],'expected_revision':run['revision'],
            'invocation_id':identity.get('invocation_id'),'invocation_context_digest':identity.get('invocation_context_digest')}
        body.update(changes)
        return self.service.post_api('outline-readback',body)['run']

    def test_new_program_declares_two_distinct_phases_and_token_schedule_before_start(self):
        run=self.prepare();self.assertEqual(run['outline_recovery_policy'],RECOVERY_POLICY)
        self.assertEqual(self.model_calls,[])
        phaseids=[p['phase_id'] for p in self.service.fleet.mission_for(run).snapshot(run['id'])['phases']]
        self.assertEqual(phaseids[:2],['LOCAL_OUTLINE','LOCAL_OUTLINE_REPAIR'])
        self.assertEqual(run['outline_control']['token_schedule'],[2048,4096])
        self.assertEqual(run['outline_control']['maximum_total_output_tokens'],6144)

    def test_known_truncation_makes_one_distinct_correction_and_preserves_goal_pins_deadline(self):
        self.states=['TRUNCATED','COMPLETED'];run=self.prepare();self.start(run);done=self.stopped(run)
        self.assertEqual(done['state'],'OUTLINE_READY',done.get('reason'))
        self.assertEqual(len(self.model_calls),2);self.assertEqual(self.provider_calls,[])
        self.assertEqual([c['max_tokens'] for c in self.model_calls],[2048,4096])
        self.assertEqual(len({c['_local_invocation_id'] for c in self.model_calls}),2)
        for call in self.model_calls:
            data=prompt_data(call['message']);self.assertEqual(data['description'],run['description'])
            self.assertEqual(data['source_pins'],[{'path':p['path'],'sha256':p['sha256']} for p in run['source_pins']])
            self.assertEqual(data['source_package'][0]['content'],run['planning_data']['source_package'][0]['content'])
            self.assertTrue(call['message'].startswith('RUN=cognitive-'))
        self.assertEqual(done['outline_attempts'][0]['outcome']['failure']['reason'],'LOCAL_OUTLINE_TRUNCATED')
        self.assertEqual(done['outline_attempts'][1]['deadline_unix'],done['outline_attempts'][0]['deadline_unix'])
        self.assertEqual(done['call_count'],0);self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_second_rejected_output_is_terminal_and_no_third_call_from_start_or_poll(self):
        self.states=['TRUNCATED'];run=self.prepare();self.start(run);done=self.stopped(run)
        self.assertEqual(done['state'],'OUTLINE_BLOCKED',done.get('reason'))
        self.assertEqual(done['outline_control']['classification'],'KNOWN_REJECTED')
        self.assertFalse(done['outline_control']['successor']['allowed'])
        for _ in range(2):self.start(done);self.service.observe(run['id'])
        self.assertEqual(len(self.model_calls),2);self.assertEqual(self.provider_calls,[])

    def test_invalid_complete_json_is_known_rejected_and_corrected_without_partial_patch(self):
        self.states=['BAD_JSON','COMPLETED'];run=self.prepare();self.start(run);done=self.stopped(run)
        self.assertEqual(done['state'],'OUTLINE_READY',done.get('reason'))
        self.assertEqual(done['outline_attempts'][0]['outcome']['failure']['reason'],'LOCAL_OUTLINE_INVALID_PROPOSAL')
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_valid_first_result_carries_repair_phase_without_another_inference(self):
        run=self.prepare();self.start(run);done=self.stopped(run)
        self.assertEqual(done['state'],'OUTLINE_READY',done.get('reason'));self.assertEqual(len(self.model_calls),1)
        phases=self.service.fleet.mission_for(done).snapshot(done['id'])['phases']
        self.assertEqual([p['result']['state'] for p in phases[:2]],['PASS','PASS'])

    def test_lost_deterministic_carry_checkpoint_recovers_without_another_inference(self):
        run=self.prepare();mission=self.service.fleet.mission_for(run);original=mission._finish
        def lost(db,program,phase,attempt,outcome):
            if phase=='LOCAL_OUTLINE_REPAIR':raise OSError('CONTROLLED_CARRY_CHECKPOINT_ACK_LOST')
            return original(db,program,phase,attempt,outcome)
        with patch.object(mission,'_finish',side_effect=lost):
            self.start(run)
            self.wait_for(lambda:self.service._load(run['id'])['payload']['state']=='OUTLINE_OUTCOME_UNKNOWN')
            self.wait_for(lambda:run['id'] not in self.service.fleet.outline_jobs)
        recovered=self.service.observe(run['id'])['run']
        self.assertEqual(recovered['state'],'OUTLINE_READY',recovered.get('reason'))
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])
        self.assertEqual(recovered['progress']['phases'][1]['result']['state'],'PASS')

    def test_unknown_ack_is_recovered_by_exact_runtime_readback_without_reinference(self):
        self.drop_return=True;run=self.prepare();self.start(run);unknown=self.stopped(run)
        self.assertEqual(unknown['state'],'OUTLINE_OUTCOME_UNKNOWN',unknown.get('reason'))
        self.assertEqual(len(self.model_calls),1)
        for _ in range(2):self.service.observe(run['id']);self.start(unknown)
        self.assertFalse(hasattr(self,'read_calls'))
        recovered=self.read(unknown)
        self.assertEqual(recovered['state'],'OUTLINE_READY',recovered.get('reason'))
        self.assertEqual(len(self.model_calls),1);self.assertEqual(len(self.read_calls),1)
        self.assertEqual(self.provider_calls,[])

    def test_recovered_first_truncation_requires_explicit_second_start(self):
        self.drop_return=True;self.states=['TRUNCATED','COMPLETED'];run=self.prepare();self.start(run);unknown=self.stopped(run)
        ready=self.read(unknown);self.assertEqual(ready['state'],'OUTLINE_REPAIR_READY',ready.get('reason'))
        self.assertTrue(ready['outline_control']['repair']['allowed']);self.assertEqual(len(self.model_calls),1)
        self.drop_return=False;deadline=ready['deadline_unix'];self.start(ready);done=self.stopped(run)
        self.assertEqual(done['state'],'OUTLINE_READY',done.get('reason'));self.assertEqual(len(self.model_calls),2)
        self.assertEqual(done['deadline_unix'],deadline)

    def test_stale_read_revision_and_wrong_identity_refuse_before_runtime(self):
        self.drop_return=True;run=self.prepare();self.start(run);unknown=self.stopped(run)
        for change in ({'expected_revision':0},{'invocation_id':'other'},{'invocation_context_digest':'f'*64}):
            with self.subTest(change=change):
                with self.assertRaises(ConflictError):self.read(unknown,**change)
        self.assertFalse(hasattr(self,'read_calls'));self.assertEqual(len(self.model_calls),1)

    def test_source_drift_prevents_owner_readback_and_acceptance(self):
        self.drop_return=True;run=self.prepare();self.start(run);unknown=self.stopped(run)
        (self.root/'core.py').write_bytes(self.original+b'# drift\n')
        with self.assertRaises(ConflictError):self.read(unknown)
        self.assertFalse(hasattr(self,'read_calls'));self.assertEqual(len(self.model_calls),1)

    def test_historical_truncated_routing_error_can_be_classified_without_invented_text(self):
        run=self.prepare();record=self.service._load(run['id']);old=deepcopy(record['payload'])
        old['id']=run['id']+'-legacy';old['coordination']['lineage_root']=old['id']
        old.pop('outline_recovery_policy');old['outline_preflight']=prepare_outline(old)
        old['outline_preflight'].pop('prompt',None);old['outline_preflight'].pop('input',None)
        rid='00000000-0000-4000-8000-000000000001'
        old.update(state='OUTLINE_OUTCOME_UNKNOWN',outline_failure={'runtime_reason':'RUNTIME_MODEL_OUTPUT_TRUNCATED [run='+rid+']'})
        # Re-register historical mission separately; its original compiler is untouched.
        old['program']=self.service.fleet.outline_mission.register({'id':old['id'],'mission_id':'mission-'+old['id'],'epoch':1,
            'context_digest':'c'*64,'criteria_digest':'d'*64,'reference':old['reference'],'budget':old['budget']})
        prepared=prepare_outline(old)
        request={'operation':'runtime.model.invoke','arguments':{'provider':'local_model','message':prepared['prompt'],'instruction_profile':'LOCAL_TASK_OUTLINE_V1',
            '_expected_runtime_binding_digest':old['local_runtime_binding']['binding_digest']}}
        routing={'id':rid,'status':'FAILED','result':None,'request_digest':digest(request),'error':{'message':'RUNTIME_MODEL_OUTPUT_TRUNCATED'}}
        with connect_workspace(self.workspace) as db:
            db.execute('CREATE TABLE IF NOT EXISTS routing_runs(id TEXT PRIMARY KEY,created_at TEXT,status TEXT,request_json TEXT,record_json TEXT)')
            db.execute('INSERT INTO routing_runs VALUES(?,?,?,?,?)',(rid,'now','FAILED',json.dumps(request),json.dumps(routing)))
        self.service.registry.put({'id':old['id'],'kind':record['kind'],'name':'Historical outline','scope':'CANDIDATE','payload':old},0)
        before=deepcopy(old);permissions=control(self.service.fleet,old)
        self.assertTrue(permissions['readback']['allowed']);self.assertEqual(old,before)
        self.assertEqual(permissions['readback']['invocation_id'],'routing:'+rid)
        current=self.service.get(old['id'])['run'];blocked=self.read(current)
        self.assertEqual(blocked['state'],'OUTLINE_BLOCKED');self.assertTrue(blocked['outline_control']['successor']['allowed'])
        self.assertNotIn('task_outline',blocked)
        body={'id':'upgraded-outline','execution_mode':'IMPLEMENT','description':old['description'],'ref':old['reference'],
            'predecessor_id':old['id'],'source_selection':[{'path':p['path'],'sha256':p['sha256']} for p in old['source_pins']]}
        successor=self.service.prepare(body)['run']
        self.assertEqual(successor['state'],'PREPARED',successor.get('reason'))
        self.assertEqual(successor['outline_recovery_policy'],RECOVERY_POLICY)
        self.assertEqual(successor['source_pins'],old['source_pins'])
        upgrade=successor['coordination']['contract_upgrade']
        self.assertEqual(upgrade['predecessor_program_digest'],old['program']['canonical_source_digest'])
        self.assertEqual(upgrade['successor_program_digest'],successor['program']['canonical_source_digest'])
        repeated=self.service.prepare({**body,'id':'same-predecessor-repeat'})['run']
        self.assertEqual(repeated['state'],'DEFERRED');self.assertEqual(repeated['defer']['reason'],'NO_NEW_EVIDENCE')
        self.assertEqual(self.model_calls,[])

    def test_routing_suffix_keeps_known_model_selection_preflight_blocked_without_repair(self):
        original=self.service.invoke
        def denied(op,args):
            if op=='runtime.model.invoke':raise ValueError('RUNTIME_MODEL_SELECTION_REQUIRES_OBSERVED_MODEL_ID [run=00000000-0000-4000-8000-000000000001]')
            return original(op,args)
        self.service.invoke=denied;run=self.prepare();self.start(run);done=self.stopped(run)
        self.assertEqual(done['state'],'OUTLINE_BLOCKED',done.get('reason'))
        self.assertEqual(done['reason'],'LOCAL_OUTLINE_RUNTIME_BLOCKED')
        self.assertEqual(done['outline_control']['classification'],'PREFLIGHT_BLOCKED')
        self.assertEqual(len(done['outline_attempts']),1);self.assertEqual(self.model_calls,[])
        self.assertFalse(done['outline_control']['readback']['allowed'])

    def test_reconciliation_time_does_not_replace_durable_provider_completion_time(self):
        self.drop_return=True;run=self.prepare();self.start(run);unknown=self.stopped(run)
        self.wait_for(lambda:run['id'] not in self.service.fleet.outline_jobs)
        attempt=unknown['outline_attempt'];response=self.results[attempt['id']]
        original_observation=response['local_invocation']['response_observed_at']
        after_outline_deadline=unknown['outline_deadline_unix']+1
        self.assertLess(after_outline_deadline,unknown['deadline_unix'])
        with patch('lion_studio.development_outline_recovery.time.time',return_value=after_outline_deadline):
            done=self.read(unknown)
        self.assertEqual(done['state'],'OUTLINE_READY',done.get('reason'))
        self.assertLess(done['outline_attempt']['completed_unix'],unknown['outline_deadline_unix'])
        self.assertEqual(done['outline_attempt']['reconciled_unix'],after_outline_deadline)
        self.assertEqual(done['task_outline']['local_invocation']['response_observed_at'],original_observation)
        self.assertEqual(len(self.model_calls),1)

    def test_recovered_known_output_after_overall_budget_is_archived_with_finite_reason(self):
        self.drop_return=True;self.states=['TRUNCATED'];run=self.prepare();self.start(run);unknown=self.stopped(run)
        self.wait_for(lambda:run['id'] not in self.service.fleet.outline_jobs)
        with patch('lion_studio.development_outline_recovery.time.time',return_value=unknown['deadline_unix']+1):done=self.read(unknown)
        self.assertEqual(done['state'],'OUTLINE_BLOCKED');self.assertIn('KNOWN_RESULT_ARCHIVED',done['reason'])
        self.assertEqual(done['outline_attempt']['outcome']['failure']['reason'],'LOCAL_OUTLINE_TRUNCATED')
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.provider_calls,[])
