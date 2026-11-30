"""Finite source proposal units; controlled provider replies, no external calls."""
from copy import deepcopy
from hashlib import sha256
import json
from threading import RLock
import time
import unittest
from unittest.mock import patch

from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_worker import intent_digest
from lion_studio.development_worker_frames import (POLICY, WorkerOutputError, contract,
    generate, restore, revalidate_task, inspect_readback, reconcile_readback)
from lion_studio.store import digest


class Owner:
    def __init__(self, run):
        self.run=deepcopy(run); self.lock=RLock(); self.calls=[]; self.journal={}; self.replies=[]
        self.current_calls=0
    def _load(self, identifier): return {'payload':deepcopy(self.run)}
    def _current(self, run):
        self.current_calls+=1
        if run.get('currentness_error'): raise ValueError('SOURCE_CHANGED')
    def invoke(self, operation, arguments):
        self.calls.append((operation,deepcopy(arguments)))
        if operation == 'runtime.model.readback':
            return deepcopy(self.journal.get(arguments['invocation_id'],{
                'status':'NOT_FOUND','local_invocation':{**arguments,'status':'NOT_FOUND',
                    'provider_response_observed':False}}))
        self.assert_admitted(arguments)
        reply=self.replies.pop(0)
        value=reply(arguments) if callable(reply) else deepcopy(reply)
        if isinstance(value,Exception): raise value
        if value is None:
            return {'status':'OUTCOME_UNKNOWN','local_invocation':{
                'invocation_id':arguments['_local_invocation_id'],
                'invocation_context_digest':arguments['_local_invocation_context_digest'],
                'runtime_binding_digest':arguments['_expected_runtime_binding_digest'],
                'status':'OUTCOME_UNKNOWN','provider_response_observed':False}}
        self.journal[arguments['_local_invocation_id']]=deepcopy(value)
        return value
    def assert_admitted(self, args):
        current=self.run['tasks']['t1']['worker_output']
        assert current['state']=='ADMITTED'
        assert current['active_attempt']['identity']['invocation_id']==args['_local_invocation_id']


class Fleet:
    def __init__(self, owner): self.o=owner
    def save(self, run): self.o.run=deepcopy(run); return {'payload':deepcopy(run)}


def result(arguments, answer=None, status='COMPLETED', finish='stop'):
    if answer is None:
        data=prompt_data(arguments['message']); code=data['files'][0]['content']
        answer={'changes':[{'source_index':0,'old_text':code,'new_text':code+'# changed\n'}]}
    text=json.dumps(answer,ensure_ascii=False) if not isinstance(answer,str) else answer
    identity={'schema':'lion.local-model-invocation/v1',
        'invocation_id':arguments['_local_invocation_id'],
        'invocation_context_digest':arguments['_local_invocation_context_digest'],
        'runtime_binding_digest':arguments['_expected_runtime_binding_digest'],
        'status':status,'inference_attempt_count':1,'provider_response_observed':True,
        'response_complete':True,'http_status':200,'response_observed_at':'2026-10-21T18:00:00+00:00'}
    return {'status':status,'provider':'local_model','finish_reason':finish,'answer':text,
        'local_invocation':identity,'usage':{'prompt_tokens':1965,'completion_tokens':4096 if finish=='length' else 200,'total_tokens':6061 if finish=='length' else 2165},
        'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:9999/v1/chat/completions',
            'request_payload_sha256':sha256(json.dumps(arguments,sort_keys=True).encode()).hexdigest(),
            'model_inference_observed':True,'local_capacity':{'context_tokens':8192,'input_tokens':1965,
                'requested_output_tokens':4096,'effective_output_tokens':4096,'reserve_tokens':64}}}


class WorkerFramesTests(unittest.TestCase):
    def setUp(self):
        self.files={'module.py':'a = 1\n'}
        self.child={'id':'worker-frame-test-t1','description':'Change the selected code',
            'source_writable':True,'source_pins':[{'path':'module.py','sha256':sha256(self.files['module.py'].encode()).hexdigest(),'readonly':False}],
            'context_policy':'PINNED_SOURCE_WINDOWS_V1','coordination_profile':'SOURCE_COORDINATION_V1',
            'prompt_language':'LPCL/1.2','local_runtime_binding':{'binding_digest':'b'*64,'local_model_url':'http://127.0.0.1:9999'},
            'worker_seconds':300,'parent_mission_id':'mission-worker-frame-test'}
        self.order={'schema':'lion.source-worker-order/v1','request_id':self.child['id'],
            'intent_digest':intent_digest(self.child),'worker_ref':'worker.source.local',
            'instruction':'Change the selected code.','source_refs':['module.py'],'verification':['Check syntax and behavior.']}
        self.run={'id':'worker-frame-test','description':self.child['description'],'state':'WORKER_RUNNING',
            'worker_output_policy':POLICY,'program':{'canonical_source_digest':'c'*64},
            'deadline_unix':time.time()+1000,'budget':{'max_output_bytes':192000},
            'tasks':{'t1':{'state':'RUNNING','spec':{'id':'t1','drone_id':'drone:builder-01','order':deepcopy(self.order)}}}}
        self.owner=Owner(self.run); self.fleet=Fleet(self.owner)
    def generate(self): return generate(self.fleet,self.run,'t1',self.files,self.child,self.order)
    def checkpoint(self): return deepcopy(self.owner.run['tasks']['t1']['worker_output'])
    def calls(self, operation='runtime.model.invoke'): return [args for op,args in self.owner.calls if op==operation]
    def change(self, before, after, more=False):
        return lambda args:result(args,{'changes':[{'source_index':0,'old_text':before,'new_text':after}],'more':more})

    def test_single_legacy_compact_frame_has_durable_identity_before_dispatch(self):
        self.owner.replies=[lambda args:result(args)]
        generated=self.generate(); cp=self.checkpoint()
        self.assertTrue(cp['complete']); self.assertEqual(cp['state'],'COMPLETE')
        self.assertEqual(generated['changes'][0]['content'],'a = 1\n# changed\n')
        self.assertEqual(self.files['module.py'],'a = 1\n')
        self.assertEqual(self.calls()[0]['max_tokens'],4096)
        self.assertEqual(self.calls()[0]['reasoning_effort'],'low')
        self.assertEqual(cp['seed']['contract_digest'],digest(contract()))
        self.assertEqual(generated['generated']['frame_count'],1)

    def test_two_complete_frames_use_verified_draft_and_different_exact_invocations(self):
        self.owner.replies=[self.change('a = 1\n','a = 2\n',True),self.change('a = 2\n','a = 3\n')]
        generated=self.generate()
        self.assertEqual(generated['changes'][0]['content'],'a = 3\n')
        self.assertEqual(prompt_data(self.calls()[1]['message'])['files'][0]['content'],'a = 2\n')
        self.assertNotEqual(self.calls()[0]['_local_invocation_id'],self.calls()[1]['_local_invocation_id'])
        self.assertEqual(len(self.checkpoint()['frames']),2)

    def test_actual_empty_length_result_gets_one_distinct_declared_compact_attempt(self):
        self.owner.replies=[lambda args:result(args,'','TRUNCATED','length'),self.change('a = 1\n','a = 2\n')]
        generated=self.generate(); cp=self.checkpoint()
        self.assertEqual(len(self.calls()),2); self.assertEqual(len(cp['frames']),1)
        self.assertEqual(cp['attempts'][0]['outcome']['final_bytes'],0)
        self.assertEqual(cp['attempts'][0]['outcome']['local_capacity']['effective_output_tokens'],4096)
        self.assertNotEqual(self.calls()[0]['_local_invocation_id'],self.calls()[1]['_local_invocation_id'])
        self.assertIn('DEVELOPMENT_LOCAL_TRUNCATED',prompt_data(self.calls()[1]['message'])['worker_frame']['previous_error'])
        self.assertEqual(generated['changes'][0]['content'],'a = 2\n')

    def test_valid_looking_json_with_finish_length_is_never_promoted(self):
        self.owner.replies=[lambda args:result(args,{'changes':[{'source_index':0,'old_text':'a = 1\n','new_text':'a = 99\n'}]},'TRUNCATED','length'),
            self.change('a = 1\n','a = 2\n')]
        generated=self.generate()
        self.assertEqual(generated['changes'][0]['content'],'a = 2\n')
        self.assertEqual(prompt_data(self.calls()[1]['message'])['files'][0]['content'],'a = 1\n')
        self.assertNotIn('a = 99',json.dumps(self.checkpoint(),ensure_ascii=False))

    def test_two_known_truncations_stop_and_retain_only_measurements(self):
        self.owner.replies=[lambda args:result(args,'','TRUNCATED','length')]*2
        with self.assertRaises(WorkerOutputError) as caught:self.generate()
        self.assertEqual(caught.exception.detail['classification'],'CAPACITY')
        self.assertEqual(len(self.calls()),2); self.assertFalse(self.checkpoint()['frames'])
        self.assertEqual(self.checkpoint()['state'],'CAPACITY')

    def test_invalid_json_has_one_format_repair_without_promoting_prefix(self):
        self.owner.replies=[lambda args:result(args,'{"changes":['),self.change('a = 1\n','a = 2\n')]
        self.assertEqual(self.generate()['changes'][0]['content'],'a = 2\n')
        self.assertEqual(len(self.calls()),2)

    def test_bad_anchor_is_not_a_second_inference_and_keeps_proposal_diagnostics(self):
        self.owner.replies=[self.change('absent','a = 2\n')]
        with self.assertRaises(WorkerOutputError) as caught:self.generate()
        self.assertEqual(len(self.calls()),1)
        self.assertFalse(caught.exception.detail['repairable'])
        self.assertIn('anchor',caught.exception.detail)
        self.assertIn('rejected_proposal',caught.exception.detail)

    def test_unknown_outcome_allows_exact_readback_only_and_can_materialize_lost_answer(self):
        self.owner.replies=[None]
        with self.assertRaises(WorkerOutputError) as caught:self.generate()
        self.assertEqual(caught.exception.detail['classification'],'OUTCOME_UNKNOWN')
        with self.assertRaises(WorkerOutputError):self.generate()
        self.assertEqual(len(self.calls()),1); self.assertEqual(len(self.calls('runtime.model.readback')),1)
        args=self.calls()[0]; self.owner.journal[args['_local_invocation_id']]=result(args,{
            'changes':[{'source_index':0,'old_text':'a = 1\n','new_text':'a = 2\n'}]})
        observed=inspect_readback(self.fleet,self.run,'t1',self.files,self.child,self.order)
        projected=reconcile_readback(self.fleet,self.run,'t1',self.files,observed,self.child,self.order)
        self.assertTrue(projected['complete']); self.assertEqual(projected['files']['module.py'],'a = 2\n')
        self.assertEqual(len(self.calls()),1)

    def test_complete_restore_is_read_only_and_rejects_tampered_proposal(self):
        self.owner.replies=[self.change('a = 1\n','a = 2\n')]; original=self.generate(); count=len(self.owner.calls)
        restored=restore(self.fleet,self.run,'t1',self.files,self.child,self.order)
        self.assertEqual(restored,original); self.assertEqual(len(self.owner.calls),count)
        self.owner.run['tasks']['t1']['worker_output']['frames'][0]['generated']['output']['changes'][0]['new_text']='a = 7\n'
        with self.assertRaisesRegex(WorkerOutputError,'PROPOSAL_CHANGED'):restore(self.fleet,self.run,'t1',self.files,self.child,self.order)

    def test_fourth_more_frame_is_capacity_stop_and_preserves_all_four_valid_units(self):
        self.owner.replies=[self.change('a = '+str(n)+'\n','a = '+str(n+1)+'\n',True) for n in range(1,5)]
        with self.assertRaisesRegex(WorkerOutputError,'FRAME_BUDGET'):self.generate()
        view=revalidate_task(self.fleet,self.run,'t1',self.files,self.child,self.order,allow_partial=True)
        self.assertFalse(view['complete']); self.assertEqual(len(view['frames']),4)
        self.assertEqual(view['files']['module.py'],'a = 5\n')
        self.assertEqual(len(self.calls()),4)

    def test_total_final_byte_budget_stops_without_promoting_candidate(self):
        self.run['budget']['max_output_bytes']=20;self.owner.run=deepcopy(self.run)
        self.owner.replies=[self.change('a = 1\n','a = 2\n')]
        with self.assertRaisesRegex(WorkerOutputError,'BYTES_BUDGET'):self.generate()
        self.assertFalse(self.checkpoint()['frames']);self.assertEqual(self.checkpoint()['state'],'CAPACITY')
        self.assertGreater(self.checkpoint()['total_final_bytes'],20)

    def test_expired_mission_and_cancellation_never_dispatch(self):
        self.run['deadline_unix']=time.time()-1;self.owner.run=deepcopy(self.run)
        with self.assertRaisesRegex(WorkerOutputError,'TIME_BUDGET'):self.generate()
        self.assertFalse(self.calls())
        self.run['deadline_unix']=time.time()+1000
        self.run['tasks']['t1'].pop('worker_output',None)
        self.owner.run=deepcopy(self.run);self.owner.run['state']='CANCELLED'
        with self.assertRaisesRegex(WorkerOutputError,'CANCELLED_OR_RETIRED'):self.generate()
        self.assertFalse(self.calls())

    def test_seed_or_pending_identity_tamper_refuses_before_readback(self):
        self.owner.replies=[None]
        with self.assertRaises(WorkerOutputError):self.generate()
        cp=self.owner.run['tasks']['t1']['worker_output'];cp['active_attempt']['identity']['invocation_id']='foreign'
        with self.assertRaises(WorkerOutputError):inspect_readback(self.fleet,self.run,'t1',self.files,self.child,self.order)
        self.assertFalse(self.calls('runtime.model.readback'))

    def test_task_deadline_is_shared_across_frames_and_provider_timeout_cannot_expand_it(self):
        clock=[100.2]
        self.child['worker_seconds']=10
        self.run['deadline_unix']=1000;self.run['tasks']['t1']['admitted_unix']=100
        self.owner.run=deepcopy(self.run)
        def first(args):
            self.assertEqual(args['timeout_seconds'],9)
            clock[0]=109.5
            return result(args,{'changes':[{'source_index':0,'old_text':'a = 1\n','new_text':'a = 2\n'}],'more':True})
        self.owner.replies=[first]
        with patch('lion_studio.development_worker_frames.time.time',side_effect=lambda:clock[0]):
            with self.assertRaisesRegex(WorkerOutputError,'TIME_BUDGET'):self.generate()
            self.assertEqual(len(self.calls()),1)
            self.assertEqual(self.checkpoint()['seed']['task_deadline_unix'],110)
            clock[0]=10000
            view=revalidate_task(self.fleet,self.run,'t1',self.files,self.child,self.order,allow_partial=True)
            self.assertEqual(view['files']['module.py'],'a = 2\n')
            self.assertEqual(view['frames'][0]['attempt']['timeout_seconds'],9)

    def test_empty_truncation_does_not_admit_second_attempt_after_shared_deadline(self):
        clock=[100.2];self.child['worker_seconds']=10
        self.run['deadline_unix']=1000;self.run['tasks']['t1']['admitted_unix']=100;self.owner.run=deepcopy(self.run)
        def first(args):
            clock[0]=110.1
            return result(args,'','TRUNCATED','length')
        self.owner.replies=[first]
        with patch('lion_studio.development_worker_frames.time.time',side_effect=lambda:clock[0]):
            with self.assertRaisesRegex(WorkerOutputError,'TIME_BUDGET'):self.generate()
        self.assertEqual(len(self.calls()),1)

    def test_verified_ranges_follow_inserted_lines_without_source_widening(self):
        before='def f():\n    return 1\n';self.files={'module.py':before}
        self.child['source_pins'][0]['sha256']=sha256(before.encode()).hexdigest()
        self.child['source_requirements']=[{'kind':'READ_RANGE','path':'module.py','start_line':2,'end_line':2,
            'sha256':sha256(before.encode()).hexdigest(),'reason':'Selected return.'}]
        self.order['intent_digest']=intent_digest(self.child)
        self.run['tasks']['t1']['spec']['order']=deepcopy(self.order);self.owner.run=deepcopy(self.run)
        self.owner.replies=[self.change('    return 1\n','    value = 1\n    return value\n',True),
            self.change('    value = 1\n','    value = 2\n')]
        generated=self.generate()
        self.assertIn('value = 2',generated['changes'][0]['content'])
        view=revalidate_task(self.fleet,self.run,'t1',self.files,self.child,self.order,allow_partial=True)
        # The second prompt includes the complete rebased 2..3 declaration.
        second=prompt_data(self.calls()[1]['message'])
        self.assertEqual(second['files'][0]['context_window']['start_line'],2)
        self.assertEqual(second['files'][0]['context_window']['end_line'],3)
        self.assertEqual(view['source_requirements'],[])  # no future frame

    def test_repeated_draft_cycle_is_not_progress_and_preserves_prior_unit(self):
        self.owner.replies=[self.change('a = 1\n','a = 2\n',True),self.change('a = 2\n','a = 1\n',True)]
        with self.assertRaisesRegex(WorkerOutputError,'NO_PROGRESS'):self.generate()
        view=revalidate_task(self.fleet,self.run,'t1',self.files,self.child,self.order,allow_partial=True)
        self.assertEqual(len(self.calls()),2);self.assertEqual(view['files']['module.py'],'a = 2\n')

    def test_public_provenance_mutation_and_malformed_utf8_never_promote_code(self):
        self.owner.replies=[lambda args:result(args,'\ud800'),self.change('a = 1\n','a = 2\n')]
        self.generate();cp=self.owner.run['tasks']['t1']['worker_output']
        self.assertEqual(cp['attempts'][0]['failure']['reason'],'FLEET_WORKER_OUTPUT_INVALID_UTF8')
        cp['frames'][0]['generated']['local_invocation']['invocation_id']='foreign'
        with self.assertRaisesRegex(WorkerOutputError,'PROVENANCE_CHANGED'):
            restore(self.fleet,self.run,'t1',self.files,self.child,self.order)

    def test_final_selected_declaration_can_be_deleted_or_renamed_without_future_window(self):
        for symbolic,new in [(False,''),(True,'def renamed():\n    return 1\n')]:
            with self.subTest(symbolic=symbolic):
                self.setUp();before='def selected():\n    return 1\n'
                self.files={'module.py':before};pin=sha256(before.encode()).hexdigest()
                self.child['source_pins'][0]['sha256']=pin
                requirement={'kind':'READ_RANGE','path':'module.py','sha256':pin,'reason':'Selected declaration.'}
                requirement.update({'symbol':'selected'} if symbolic else {'start_line':1,'end_line':2})
                self.child['source_requirements']=[requirement]
                self.order['intent_digest']=intent_digest(self.child)
                self.run['tasks']['t1']['spec']['order']=deepcopy(self.order);self.owner.run=deepcopy(self.run)
                self.owner.replies=[self.change(before,new)]
                generated=self.generate();restored=restore(self.fleet,self.run,'t1',self.files,self.child,self.order)
                self.assertEqual(generated['changes'][0]['content'],new)
                self.assertEqual(restored,generated)
                self.assertTrue(self.checkpoint()['complete'])

    def test_insertion_at_exact_required_range_end_is_supplied_to_following_unit(self):
        before='VALUE = 1\n';self.files={'module.py':before}
        self.child['source_pins'][0]['sha256']=sha256(before.encode()).hexdigest()
        self.child['source_requirements']=[{'kind':'READ_RANGE','path':'module.py','start_line':1,'end_line':1,
            'sha256':sha256(before.encode()).hexdigest(),'reason':'Selected value.'}]
        self.order['intent_digest']=intent_digest(self.child)
        self.run['tasks']['t1']['spec']['order']=deepcopy(self.order);self.owner.run=deepcopy(self.run)
        self.owner.replies=[self.change(before,before+'APPEND = 2\n',True),self.change('APPEND = 2\n','APPEND = 3\n')]
        generated=self.generate();second=prompt_data(self.calls()[1]['message'])
        self.assertEqual(second['files'][0]['context_window']['end_line'],2)
        self.assertIn('APPEND = 2',second['files'][0]['content'])
        self.assertEqual(generated['changes'][0]['content'],before+'APPEND = 3\n')

    def test_continuation_carries_accepted_unit_bytes_without_resetting_output_ceiling(self):
        self.child['worker_carried_final_bytes']=47999
        self.owner.replies=[self.change('a = 1\n','a = 2\n')]
        with self.assertRaisesRegex(WorkerOutputError,'BYTES_BUDGET'):self.generate()
        self.assertEqual(self.checkpoint()['seed']['carried_final_bytes'],47999)
        self.assertFalse(self.checkpoint()['frames'])
        self.setUp();self.child['worker_carried_final_bytes']=True
        with self.assertRaisesRegex(WorkerOutputError,'CARRIED_BYTES_INVALID'):self.generate()
        self.assertFalse(self.calls())


if __name__ == '__main__':unittest.main()
