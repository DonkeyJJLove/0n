"""Real HTTP/runtime/mission journals and controlled replies; no live sends."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from lion_studio import development_input_negotiation as policy
from lion_studio.development_worker import intent_digest
from lion_studio.store import ConflictError
import test_capability_phase_flow_r16_9_18 as harness


class InputNegotiationFlowTests(unittest.TestCase):
    for _name in ('setUp','invoke','wait_for','base_setup','finish_jobs','local','provider','start',
                  'read_until','worker_plan','route_invocations','reopen_real','outline_until_stopped','prepare_subject','plan'):
        locals()[_name]=getattr(harness.CapabilityPhaseFlowTests,_name)
    del _name

    def prepare_large(self,identifier='large-input',legacy=False):
        # Existing source owner and real exact chat-token capacity admission.
        prepared=self.prepare_subject(identifier,answer=1,small=True)
        self.wait_for(lambda:not self.service.fleet.outline_jobs)
        path=next(p for p in self.before if p.endswith('.css'))
        self.before[path]='.cad-panel{width:166px}\n'+''.join('.p%d{--value:%d}\n'%(i,i) for i in range(800))
        (self.root/path).write_bytes(self.before[path].encode())
        body={'id':identifier+'-fresh','execution_mode':'IMPLEMENT','description':prepared['description'],'ref':prepared['reference'],
            'source_selection':[{'path':p,'sha256':sha256(t.encode()).hexdigest()} for p,t in self.before.items()]}
        if legacy:
            with patch('lion_studio.development_input_negotiation.contract',return_value=None):
                prepared=self.service.prepare(body)['run']
        else:prepared=self.service.prepare(body)['run']
        self.start(prepared);ready=self.outline_until_stopped(prepared);self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.planning_inputs=[]
        def plan(data):
            
            if data not in self.planning_inputs:self.planning_inputs.append(deepcopy(data))
            value=self.plan(prepared)
            # Keep all three before-apply obligations even on the corrected plan.
            task=value['worker_tasks'][0];task['source_requirements']=[{'kind':'READ_RANGE','path':path,
                'sha256':sha256(self.before[path].encode()).hexdigest(),'start_line':1,'end_line':1 if data.get('input_feedback') else 801,
                'reason':'Complete selected functional rule; owner retains all source bytes.'}]
            return self.plan_transform(value,data) if hasattr(self,'plan_transform') else value
        self.owner.plan_factory=plan
        self.service.ensure_provider=lambda:{'state':'CONTROLLED_READY'}
        return prepared,ready

    def execute(self,ready):
        self.start(ready)
        
        import time
        deadline=time.monotonic()+20
        run=None
        while time.monotonic()<deadline:
            run=self.service.observe(ready['id'])['run']
            if run['state'] in {'NEEDS_VERIFICATION','NEEDS_CAPABILITY','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN','BLOCKED'}:return run
            time.sleep(.01)
        self.fail(str({k:run.get(k) for k in ('state','reason','worker_stage','planning_repair_attempt','tasks','terminal_detail')}))

    def test_delivered_oversize_plan_gets_one_measured_correction_without_source_resend(self):
        prepared,ready=self.prepare_large();run=self.execute(ready)
        self.assertEqual(run['state'],'NEEDS_VERIFICATION',run.get('reason'))
        self.assertEqual(len(self.planning_inputs),2);self.assertIn('source_package',self.planning_inputs[0])
        correction=self.planning_inputs[1];self.assertNotIn('source_package',correction)
        self.assertEqual(correction['description'],prepared['description']);self.assertEqual(correction['source_pins'],prepared['source_pins'])
        self.assertEqual(len(correction['input_feedback']['failed_tasks']),1)
        self.assertEqual(run['planning_repair_attempt'],1);self.assertEqual(len(run['planning_repair_history']),1)
        self.assertTrue(run['candidate_changes']);self.assertEqual(run['tasks']['w1']['state'],'PROPOSED')
        self.assertEqual(len(self.http_model_calls),2)
        ids=[row['client_request_id'] for row in self.owner.chats];self.assertEqual(len(ids),len(set(ids)))
        self.assertIn('input-replan-1',run['plan_format']['exchange_id'])
        for call in run['planning_repair_result']['calls']:
            exchange=self.broker.get(call['request_id'])
            self.assertEqual(exchange['send_count'],1)
            self.assertEqual(call['transport_preflight']['compiled_sha256'],exchange['canonical_sent_message_sha256'])
        for call in self.owner.chats:self.assertLessEqual(len(call['message']),7000)
        old=run['planning_repair_history'][0];self.assertTrue(old['context_receipts'])
        self.assertEqual(len(run['plan_requirements']['before_apply']),2)
        self.reopen_real();again=self.service.observe(run['id'])['run'];self.assertEqual(again['candidate_changes'],run['candidate_changes'])
        self.assertEqual(len(self.http_model_calls),2)
        for path,text in self.before.items():self.assertEqual((self.root/path).read_bytes(),text.encode())

    def test_second_oversize_plan_stops_with_measurements_without_a_third_plan(self):
        prepared,ready=self.prepare_large('still-large')
        def transform(value,data):value['worker_tasks'][0]['source_requirements'][0]['end_line']=801;return value
        self.plan_transform=transform;run=self.execute(ready)
        self.assertEqual(run['state'],'NEEDS_CAPABILITY',run.get('reason'));self.assertEqual(run['reason'],'FLEET_WORKER_INPUT_BUDGET')
        self.assertEqual(len(self.planning_inputs),2);self.assertEqual(len(self.http_model_calls),1)
        self.assertFalse(run.get('candidate_changes'));self.assertEqual(run['planning_repair_attempt'],1)

    def test_corrected_plan_cannot_drop_verification_obligations(self):
        prepared,ready=self.prepare_large('dropped-proof')
        def transform(value,data):
            if data.get('input_feedback'):value['needs']=[]
            return value
        self.plan_transform=transform;run=self.execute(ready)
        self.assertEqual(run['state'],'REJECTED');self.assertIn('OBLIGATION_REMOVED',run['reason'])
        self.assertEqual(len(self.http_model_calls),1);self.assertFalse(run.get('candidate_changes'))

    def test_negotiation_contract_drift_blocks_before_any_inference(self):
        run=self.prepare_subject('changed-negotiation',answer=1,small=True)
        record=self.service._load(run['id']);changed=deepcopy(record['payload']);changed.pop('input_negotiation_contract')
        self.service.registry.put({**record,'payload':changed},record['revision'])
        with self.assertRaises(ConflictError):self.start(run)
        self.assertEqual(self.http_model_calls,[])

    def test_planner_projection_cannot_advertise_a_different_input_contract(self):
        run=self.prepare_subject('changed-input-projection',answer=1,small=True)
        record=self.service._load(run['id']);changed=deepcopy(record['payload'])
        changed['planning_data']['local_input_contract']['initial_prompt_characters']=30000
        self.service.registry.put({**record,'payload':changed},record['revision'])
        with self.assertRaisesRegex(ConflictError,'INPUT_NEGOTIATION_PROJECTION_CHANGED'):self.start(run)
        self.assertEqual(self.http_model_calls,[])

    def test_restart_at_correction_admission_uses_saved_distinct_request_without_replay(self):
        prepared,ready=self.prepare_large('restart-correction');fleet=self.service.fleet
        original=fleet.submit_call;held=[]
        def stop_at_saved_cursor(run):
            if run.get('planning_repair_attempt') and not held:
                held.append(deepcopy(run));return
            return original(run)
        with patch.object(fleet,'submit_call',side_effect=stop_at_saved_cursor):
            self.start(ready)
            self.wait_for(lambda:self.service.observe(ready['id']) and bool(held))
        before=len(self.owner.chats);self.assertIsNone(held[0]['sequence']['active'])
        self.reopen_real();run=self.read_until(ready['id'],{'NEEDS_VERIFICATION','REJECTED','NEEDS_CAPABILITY','OUTCOME_UNKNOWN'})
        self.assertEqual(run['state'],'NEEDS_VERIFICATION',run.get('reason'))
        self.assertEqual(len(self.http_model_calls),2);self.assertEqual(len(run['planning_repair_history']),1)
        ids=[c['client_request_id'] for c in self.owner.chats];self.assertEqual(len(ids),len(set(ids)))
        self.assertGreater(len(ids),before)

    def test_all_task_input_failures_are_measured_before_requesting_one_correction(self):
        prepared,ready=self.prepare_large('two-input-failures')
        value=self.owner.plan_factory({});first=value['worker_tasks'][0];second=deepcopy(first)
        second.update(id='w2',drone_id='drone:builder-02',depends_on=[first['id']]);value['worker_tasks'].append(second)
        from lion_studio.development_fleet import WorkerPlanInputError
        with self.assertRaises(WorkerPlanInputError) as raised:self.service.fleet.validate_plan(prepared,value)
        self.assertEqual({r['task_id'] for r in raised.exception.detail['failed_tasks']},{'w1','w2'})
        self.assertEqual(len(self.http_model_calls),1)

    def test_r18_input_stop_offers_one_new_unlaunched_program_and_retains_old_result(self):
        prepared,ready=self.prepare_large('legacy-input',legacy=True);old=self.execute(ready)
        self.assertEqual(old['state'],'NEEDS_CAPABILITY');self.assertEqual(len(self.planning_inputs),1)
        self.assertNotIn('input_negotiation_contract',old)
        self.assertTrue(old['outline_control']['successor']['allowed'])
        before=deepcopy(self.service._load(old['id'])['payload']);calls=len(self.http_model_calls)
        body={'id':'negotiated-successor','execution_mode':'IMPLEMENT','description':old['description'],'ref':old['reference'],
            'predecessor_id':old['id'],'planning_strategy':'DECOMPOSE_REQUIRED_CONTEXT',
            'source_selection':[{'path':p['path'],'sha256':p['sha256']} for p in old['source_pins']]}
        new=self.service.prepare(body)['run'];self.assertEqual(new['state'],'PREPARED',new.get('reason'))
        self.assertEqual(new['input_negotiation_contract'],policy.contract());self.assertEqual(len(self.http_model_calls),calls)
        self.assertEqual(self.service._load(old['id'])['payload'],before)
        duplicate=self.service.prepare({**body,'id':'no-repeat-successor'})['run']
        self.assertEqual(duplicate['state'],'DEFERRED');self.assertEqual(duplicate['defer']['reason'],'NO_NEW_EVIDENCE')


if __name__=='__main__':unittest.main()
