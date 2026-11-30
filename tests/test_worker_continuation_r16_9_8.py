"""Saved empty-final incident through real local owners, with inert replies.

No user project or external provider is contacted. The legacy receipt, HTTP
provider responses, source write and exact readback are confined to test roots.
"""
from copy import deepcopy
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import test_outline_execution_r16_9_6 as harness
import test_worker_flow_r16_9_8 as flow
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_behavior import CONTRACT
from lion_studio.development_worker import intent_digest
from lion_studio.development_worker_continuation import (POLICY, _legacy_arguments,
    _criteria, _framed_projection, current, prepare, readback, tasks_digest)
from lion_studio.local_model_invocations import LocalModelInvocations, digest as invocation_digest
from lion_studio.store import ConflictError, digest


class LegacyReadbackConnectionTests(unittest.TestCase):
    def test_readonly_legacy_lookup_closes_connection_on_return_and_query_error(self):
        with TemporaryDirectory() as directory:
            workspace=Path(directory);path=workspace/'studio.sqlite3'
            with closing(sqlite3.connect(path)) as db:db.execute('PRAGMA user_version=1')
            connect=sqlite3.connect;connections=[];fail_query=False
            class TrackedConnection(sqlite3.Connection):
                def close(self):
                    self.close_count=getattr(self,'close_count',0)+1
                    return super().close()
                def execute(self,statement,*args,**kwargs):
                    if fail_query and statement.startswith('SELECT json_extract(document'):
                        raise sqlite3.DatabaseError('Controlled query error')
                    return super().execute(statement,*args,**kwargs)
            def tracked(*args,**kwargs):
                db=connect(*args,**kwargs,factory=TrackedConnection);connections.append(db);return db
            def lookup():return LocalModelInvocations.legacy_terminal(workspace,'a'*64,'b'*64,'c'*64)
            with patch('lion_studio.local_model_invocations.sqlite3.connect',side_effect=tracked):
                self.assertIsNone(lookup())  # early return: journal table absent
                self.assertEqual(connections[-1].close_count,1)
            with closing(connect(path)) as db:
                db.execute('CREATE TABLE runtime_local_model_invocations(id TEXT PRIMARY KEY, document TEXT)')
            with patch('lion_studio.local_model_invocations.sqlite3.connect',side_effect=tracked):
                self.assertIsNone(lookup())  # normal return: no exact row
                self.assertEqual(connections[-1].close_count,1)
                fail_query=True
                with self.assertRaisesRegex(sqlite3.DatabaseError,'Controlled query error'):lookup()
                self.assertEqual(connections[-1].close_count,1)
            self.assertEqual(len(connections),3)
            for db in connections:
                with self.assertRaisesRegex(sqlite3.ProgrammingError,'closed'):
                    db.execute('SELECT 1')


class SavedWorkerContinuationTests(unittest.TestCase):
    setUp=harness.CapturedOutlineExecutionTests.setUp
    base_setup=harness.CapturedOutlineExecutionTests.base_setup
    invoke=harness.CapturedOutlineExecutionTests.invoke
    local=harness.CapturedOutlineExecutionTests.local
    provider=harness.CapturedOutlineExecutionTests.provider
    wait_for=harness.CapturedOutlineExecutionTests.wait_for
    finish_jobs=harness.CapturedOutlineExecutionTests.finish_jobs
    worker_plan=harness.CapturedOutlineExecutionTests.worker_plan
    route_invocations=harness.CapturedOutlineExecutionTests.route_invocations
    read_until=harness.CapturedOutlineExecutionTests.read_until

    def parent(self, receipt=True):
        fixture=Path(__file__).parent/'fixtures'/'worker_truncated_r16_9_8.json'
        self.fixture=json.loads(fixture.read_text(encoding='utf-8'))
        for path, content in self.fixture['source_baseline'].items():
            (self.root/path).write_bytes(content.encode())
        # Reconstruct the captured pre-interpretation program, without silently
        # adding a later subject contract to its exact historical model request.
        with patch('lion_studio.development_task_interpretation.contract',return_value=None):
            prepared=self.service.prepare({'id':self.fixture['id']+'-scaffold','execution_mode':'IMPLEMENT',
                'description':self.fixture['description'],'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'},
                'source_selection':[{'path':'run_studio.py','sha256':self.fixture['source_pins'][0]['sha256']}]})['run']
        run=deepcopy(self.service._load(prepared['id'])['payload'])
        for key in ('source_pins','source_baseline','result','tasks','local_inference_contract','budget'):
            run[key]=deepcopy(self.fixture[key])
        # The capture predates framed workers and the plan codec. Preparation
        # only supplies isolated route/source scaffolding under a different ID;
        # never rewrite that registered fresh program into historical evidence.
        run['id']=self.fixture['id']
        for key in ('plan_codec_policy','plan_codec_contract'):
            run.pop(key,None)
            run['planning_data'].pop(key,None)
        run.pop('worker_output_policy');run.pop('worker_output_contract')
        run['planning_data'].update(request_id=run['id'],intent_digest=intent_digest(run))
        run['program']=self.service.fleet.mission_for(run).register({
            'id':run['id'],'mission_id':'mission-'+run['id'],'epoch':1,
            'context_digest':digest({'branch':run['branch'],'source_pins':run['source_pins']}),
            'criteria_digest':digest({'controlled_historical_fixture':run['id'],
                'plan':run['result'],'tasks':run['tasks'],'source_pins':run['source_pins'],
                'local_inference_contract':run['local_inference_contract'],'budget':run['budget'],
                'worker_output_policy':'HISTORICAL_UNFRAMED','plan_codec_policy':'ABSENT'}),
            'reference':run['subject_ref'],'budget':run['budget']})
        run['selected_behavior_contract']=deepcopy(CONTRACT)
        run['planning_data']['trusted_behavior_contract']=deepcopy(CONTRACT)
        run.update(state='WORKER_FAILED',worker_stage='LOCAL_WORKER',deadline_unix=time.time()-60,
            reason=run['tasks']['t1']['failure']['reason'])
        self.service.registry.put({'id':run['id'],'identity_ref':'branch-development:'+run['id'],
            'kind':'BRANCH_DEVELOPMENT_REQUEST','name':'Captured historical unframed worker',
            'scope':'CANDIDATE','payload':run},0)
        self.legacy_arguments,_,_=_legacy_arguments(self.service.fleet,run,'t1',run['source_baseline'])
        self.assertEqual(self.legacy_arguments,self.fixture['request_arguments'])
        if receipt:self.install_legacy_receipt(run)
        self.parent_record=deepcopy(self.service._load(run['id']))
        self.service.ensure_provider=lambda:self.provider_calls.append('NEW_REVIEW') or {'state':'CONTROLLED_READY'}
        self.owner.plan_factory=lambda data:(_ for _ in ()).throw(AssertionError('saved plan must not be regenerated'))
        return self.service.get(run['id'])['run']

    def install_legacy_receipt(self,run, *, changed_arguments=False):
        identity={'invocation_id':self.fixture['invocation_identity']['id'],
            'invocation_context_digest':self.fixture['invocation_identity']['invocation_context_digest'],
            'runtime_binding_digest':run['local_runtime_binding']['binding_digest']}
        self.journal_identity=identity
        value={**deepcopy(self.fixture['provider_result']),'provider':'local_model'}
        value['runtime_model_receipt']['endpoint']=run['local_runtime_binding']['local_model_url']+'/v1/chat/completions'
        arguments=deepcopy(self.legacy_arguments)
        if changed_arguments:arguments['message']+=' '
        journal=LocalModelInvocations(self.workspace)
        journal.admit(identity,arguments,{'receipt':deepcopy(value['runtime_model_receipt']),'timeout_seconds':300})
        # Private bytes may include provider reasoning. The legacy lookup must
        # neither decode nor expose them; only the public terminal projection.
        journal.observe(identity,b'PRIVATE_PROVIDER_BYTES_NOT_A_FINAL',200,complete=True)
        journal.finish(identity,value)

    def body(self,parent,identifier='saved-worker-child'):
        row=self.service._load(parent['id'])
        return {'id':identifier,'parent_id':parent['id'],'expected_parent_revision':row['revision'],
            'expected_parent_digest':row['digest'],'expected_tasks_digest':tasks_digest(row['payload'])}

    def child(self,parent=None,identifier='saved-worker-child'):
        parent=parent or self.parent();self.prepare_body=self.body(parent,identifier)
        return prepare(self.service.fleet,self.prepare_body)['run']

    def start(self,run):
        return self.service.start({'id':run['id'],'expected_digest':run['digest']})['run']

    def model_candidate(self):
        candidate=json.loads((Path(__file__).parent/'fixtures'/'verification_wait_r16_9_7.json').read_text(encoding='utf-8'))['candidate_changes'][0]['content']
        def model(reply,body):
            data=prompt_data(body['messages'][-1]['content'])
            self.assertIn('files',data,'No LOCAL outline may run during saved worker continuation')
            self.assertEqual(data['operator_instruction'],self.fixture['description'])
            reply['choices'][0]['message']['content']=json.dumps({'changes':[{'source_index':0,
                'old_text':data['files'][0]['content'],'new_text':candidate}],'more':False},ensure_ascii=False)
        self.model_response_hook=model
        return candidate

    def test_captured_empty_final_is_exactly_identified_and_new_program_preserves_history(self):
        parent=self.parent();control=parent['worker_control']
        self.assertTrue(control['can_prepare'],control['reason']);self.assertFalse(control['can_readback'])
        metric=control['tasks'][0]
        self.assertEqual(metric['final_text_characters'],0)
        self.assertEqual(metric['final_text_sha256'],sha256(b'').hexdigest())
        self.assertEqual(metric['usage']['completion_tokens'],4096)
        self.assertEqual(metric['frame_limit'],1);self.assertEqual(metric['attempt_limit'],1)
        self.assertEqual(metric['attempt_count'],1)
        self.assertEqual(invocation_digest(self.legacy_arguments),invocation_digest(self.fixture['request_arguments']))
        self.assertNotEqual(invocation_digest(self.legacy_arguments),digest(self.legacy_arguments))
        child=self.child(parent)
        self.assertEqual(child['worker_continuation_policy'],POLICY)
        for name in ('description','result','source_pins','source_baseline','route','local_runtime_binding'):
            self.assertEqual(child[name],parent[name])
        self.assertEqual(child['archived_tasks'],parent['tasks']);self.assertEqual(child['tasks']['t1']['state'],'QUEUED')
        self.assertNotIn('worker_output',child['tasks']['t1']);self.assertNotIn('outline_policy',child)
        self.assertEqual(child['worker_output_contract']['max_frames'],4)
        self.assertEqual(child['local_inference_contract']['reasoning_effort'],'low')
        self.assertFalse(child['progress']['activated']);self.assertTrue(child['worker_control']['can_start'])
        self.assertEqual(self.service._load(parent['id']),self.parent_record)
        self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_captured_plan_new_local_worker_nine_checks_new_review_and_actual_owner_write(self):
        child=self.child();candidate=self.model_candidate();self.reviews=[]
        def review(data,pin):
            self.reviews.append(deepcopy(data))
            self.assertEqual(data['behavior_evidence']['status'],'PASS')
            self.assertEqual(len(data['behavior_evidence']['cases']),9)
            self.assertTrue(all(row['status']=='PASS' for row in data['plan_verification']['obligations']))
            return {'schema':'lion.source-worker-review/v1','request_id':data['request_id'],
                'review_digest':pin,'verdict':'APPROVE','summary':'Controlled independent review.',
                'findings':[],'unverified':[]}
        self.owner.review_factory=review
        self.start(child)
        result=self.read_until(child['id'],{'CHANGES_APPLIED','WORKER_FAILED','REJECTED','NEEDS_CAPABILITY',
            'NEEDS_VERIFICATION','OUTCOME_UNKNOWN','BLOCKED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual((self.root/'run_studio.py').read_bytes(),candidate.encode())
        self.assertEqual(len(self.http_model_calls),1);self.assertEqual(len(self.route_invocations()),1)
        self.assertEqual(len(self.reviews),1);self.assertEqual(self.provider_calls,['NEW_REVIEW'])
        self.assertEqual(result['result'],self.fixture['result'])
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertGreater(result['deadline_unix'],self.parent_record['payload']['deadline_unix'])
        snapshot=self.service.fleet.mission_for(result).snapshot(result['id'])
        self.assertEqual(len(snapshot['phases']),6)
        self.assertTrue(all(row['result']['state']=='PASS' for row in snapshot['phases']))
        self.assertEqual(self.service._load(self.parent_record['id']),self.parent_record)

    def test_payload_hash_alone_or_changed_exact_arguments_cannot_authorize_continuation(self):
        parent=self.parent(receipt=False)
        self.assertFalse(parent['worker_control']['can_prepare'])
        self.install_legacy_receipt(self.parent_record['payload'],changed_arguments=True)
        refreshed=self.service.get(parent['id'])['run']
        self.assertFalse(refreshed['worker_control']['can_prepare'])
        with self.assertRaisesRegex(ConflictError,'EXACT_TERMINAL_RECEIPT'):
            self.child(refreshed)
        self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.provider_calls,[])

    def test_prepare_ack_is_idempotent_before_parent_staleness_and_inputs_are_frozen(self):
        child=self.child();record=self.service._load(self.parent_record['id'])
        with self.assertRaisesRegex(ConflictError,'PARENT_REVISION'):
            prepare(self.service.fleet,{**self.prepare_body,'id':'another-child','expected_parent_revision':record['revision']+1})
        changed=deepcopy(record['payload']);changed['reason']='New observation';self.service.fleet.save(changed)
        again=prepare(self.service.fleet,self.prepare_body)['run']
        self.assertEqual(again['artifact_digest'],child['artifact_digest'])
        with self.assertRaisesRegex(ConflictError,'PARENT_CHANGED'):self.start(child)
        with self.assertRaisesRegex(ConflictError,'REQUEST_ID_REUSED'):
            prepare(self.service.fleet,{**self.prepare_body,'expected_tasks_digest':'0'*64})
        self.assertEqual(self.http_model_calls,[])

    def test_child_task_contract_drift_stops_before_inference(self):
        child=self.child();run=deepcopy(self.service._load(child['id'])['payload'])
        run['tasks']['t1']['spec']['order']['instruction']='A different task'
        self.service.fleet.save(run)
        with self.assertRaisesRegex(ConflictError,'TASK_PLAN_CHANGED'):self.start(child)
        self.assertEqual(self.http_model_calls,[])

    def test_revision_feedback_history_and_prompt_context_are_frozen_in_new_program(self):
        child=self.child();original=deepcopy(self.service._load(child['id'])['payload'])
        mutations={'repair_feedback':{'policy':'FINITE_REVIEW_REPAIR_V2','findings':['A changed instruction']},
            'candidate_history':[{'candidate_changes':[]}],
            'prompt_language':'PLAIN','context_policy':'DIFFERENT',
            'planning_data':{**deepcopy(original['planning_data']),'trusted_behavior_contract':{'policy':'DIFFERENT'}}}
        for field,value in mutations.items():
            with self.subTest(field=field):
                run=deepcopy(original);run[field]=value
                with self.assertRaisesRegex(ConflictError,'INPUT_CHANGED'):current(self.service.fleet,run)
        self.assertEqual(self.http_model_calls,[])

    def test_removing_policy_flags_or_rewriting_program_binding_cannot_fall_back_to_legacy(self):
        child=self.child();original=deepcopy(self.service._load(child['id'])['payload'])
        run=deepcopy(original)
        for field in ('worker_continuation_policy','worker_output_policy','worker_output_contract','local_inference_contract'):
            run.pop(field)
        with self.assertRaisesRegex(ConflictError,'PROGRAM_POLICY_CHANGED'):self.service._current(run)
        run=deepcopy(original);run['repair_feedback']={'policy':'FINITE_REVIEW_REPAIR_V2','findings':['Changed']}
        run['program']['binding']['criteria_digest']=_criteria(run)
        with self.assertRaisesRegex(ConflictError,'REGISTERED_PROGRAM_CHANGED'):current(self.service.fleet,run)
        self.assertEqual(self.http_model_calls,[])

    def test_provider_refusal_after_worker_resumes_only_exact_new_review_on_explicit_start(self):
        child=self.child();candidate=self.model_candidate()
        self.service.ensure_provider=lambda:(_ for _ in ()).throw(ValueError('EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'))
        self.start(child)
        stopped=self.wait_for(lambda:(lambda value:value if value['state']=='ADMITTED' and value.get('review_package') else None)(self.service.get(child['id'])['run']))
        self.finish_jobs()
        deadline=stopped['deadline_unix'];package=deepcopy(stopped['review_package'])
        self.assertEqual(len(self.http_model_calls),1);self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.service.ensure_provider=lambda:{'state':'CONTROLLED_READY'}
        with patch.object(self.service.fleet,'compute',side_effect=AssertionError('No worker replay')):
            self.start(stopped)
            result=self.read_until(child['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(result['deadline_unix'],deadline);self.assertEqual(result['review_package'],package)
        self.assertEqual((self.root/'run_studio.py').read_text(),candidate)
        self.assertEqual(len(self.http_model_calls),1)


class PartialLineageContinuationTests(unittest.TestCase):
    setUp=flow.WorkerFlowR1698Tests.setUp
    base_setup=flow.WorkerFlowR1698Tests.base_setup
    invoke=flow.WorkerFlowR1698Tests.invoke
    local=flow.WorkerFlowR1698Tests.local
    provider=flow.WorkerFlowR1698Tests.provider
    start=flow.WorkerFlowR1698Tests.start
    read_until=flow.WorkerFlowR1698Tests.read_until
    worker_plan=flow.WorkerFlowR1698Tests.worker_plan
    route_invocations=flow.WorkerFlowR1698Tests.route_invocations
    outline_until_stopped=flow.WorkerFlowR1698Tests.outline_until_stopped
    wait_for=flow.WorkerFlowR1698Tests.wait_for
    finish_jobs=flow.WorkerFlowR1698Tests.finish_jobs
    configure=flow.WorkerFlowR1698Tests.configure
    launch=flow.WorkerFlowR1698Tests.launch
    partial_two_file_parent=flow.WorkerFlowR1698Tests.partial_two_file_parent

    def child(self,parent,identifier):
        record=self.service._load(parent['id'])
        return prepare(self.service.fleet,{'id':identifier,'parent_id':parent['id'],
            'expected_parent_revision':record['revision'],'expected_parent_digest':record['digest'],
            'expected_tasks_digest':tasks_digest(record['payload'])})['run']

    def test_partial_child_of_child_reconstructs_both_files_without_losing_earlier_prefix(self):
        # Source owners bind bytes, while Path.read_text() intentionally
        # normalizes CRLF. Exercise that distinction on every platform.
        (self.root/'core.py').write_bytes(self.original.replace(b'\n',b'\r\n'))
        parent=self.partial_two_file_parent('partial-lineage-parent')
        first=self.child(parent,'partial-lineage-child')
        self.actions=[('MORE',1),'TRUNCATED','TRUNCATED'];self.start(first)
        failed=self.read_until(first['id'],{'NEEDS_CAPABILITY','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(failed['state'],'NEEDS_CAPABILITY',failed.get('reason'))
        basis=deepcopy(failed['source_baseline'])
        self.assertIn('\r\n',basis['core.py'])
        with self.assertRaisesRegex(ConflictError,'CARRY_BASIS_CHANGED'):
            _framed_projection(self.service.fleet,failed,'t1',dict(self.before))
        projection=_framed_projection(self.service.fleet,failed,'t1',basis)
        self.assertEqual(projection['files']['core.py'],'# unit-more\n'+basis['core.py'])
        self.assertEqual(projection['files']['other.py'],'# unit-more\n'+basis['other.py'])
        second=self.child(failed,'partial-lineage-grandchild')
        self.actions=['NOOP'];self.start(second)
        result=self.read_until(second['id'],{'CHANGES_APPLIED','NEEDS_CAPABILITY','WORKER_FAILED','OUTCOME_UNKNOWN','REJECTED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual((self.root/'core.py').read_text(),'# unit-more\n'+self.before['core.py'])
        self.assertEqual((self.root/'other.py').read_text(),'# unit-more\n'+self.before['other.py'])
        self.assertEqual({row['path'] for row in result['candidate_changes']},{'core.py','other.py'})

    def test_completed_sibling_is_carried_across_two_continuations_without_reinference(self):
        def truncate_other(data):return 'TRUNCATED' if data['files'][0]['path']=='other.py' else 'FINAL'
        parent=self.launch(self.configure('complete-lineage-parent',actions=[truncate_other]*3,two=True))
        self.assertEqual(parent['state'],'NEEDS_CAPABILITY',parent.get('reason'))
        first=self.child(parent,'complete-lineage-child')
        self.actions=['TRUNCATED','TRUNCATED'];self.start(first)
        failed=self.read_until(first['id'],{'NEEDS_CAPABILITY','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(failed['state'],'NEEDS_CAPABILITY',failed.get('reason'))
        self.assertTrue(failed['worker_control']['can_prepare'],failed['worker_control']['reason'])
        self.assertNotIn('worker_output',failed['tasks']['t1'])
        second=self.child(failed,'complete-lineage-grandchild')
        self.actions=['FINAL'];self.start(second)
        result=self.read_until(second['id'],{'CHANGES_APPLIED','NEEDS_CAPABILITY','WORKER_FAILED','OUTCOME_UNKNOWN','REJECTED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        paths=[data['files'][0]['path'] for data,_ in self.worker_requests]
        self.assertEqual(paths.count('core.py'),1);self.assertEqual(paths.count('other.py'),5)
        self.assertTrue((self.root/'core.py').read_text().startswith('# unit-final'))
        self.assertTrue((self.root/'other.py').read_text().startswith('# unit-final'))

    def test_partial_child_lost_ack_readback_accepts_exact_late_more_frame_without_reinference(self):
        (self.root/'core.py').write_bytes(self.original.replace(b'\n',b'\r\n'))
        parent=self.partial_two_file_parent('partial-readback-parent')
        child=self.child(parent,'partial-readback-child');self.actions=[('MORE',1)]
        dispatch=self.service.invoke
        def lose_ack(operation,arguments):
            observed=dispatch(operation,arguments)
            if operation=='runtime.model.invoke':
                return {'status':'OUTCOME_UNKNOWN','local_invocation':{
                    'invocation_id':arguments['_local_invocation_id'],
                    'invocation_context_digest':arguments['_local_invocation_context_digest'],
                    'runtime_binding_digest':arguments['_expected_runtime_binding_digest'],
                    'provider_response_observed':False}}
            return observed
        self.service.invoke=lose_ack
        self.start(child)
        stopped=self.read_until(child['id'],{'OUTCOME_UNKNOWN','WORKER_FAILED','NEEDS_CAPABILITY'})
        self.finish_jobs();self.service.invoke=dispatch
        self.assertEqual(stopped['state'],'OUTCOME_UNKNOWN',stopped.get('reason'))
        self.assertTrue(stopped['worker_control']['can_readback'],stopped['worker_control']['reason'])
        self.assertFalse(stopped['worker_control']['can_prepare'])
        calls=len(self.http_model_calls)
        observed=readback(self.service.fleet,stopped['worker_control']['readback'])['run']
        self.assertEqual(len(self.http_model_calls),calls)
        self.assertEqual(observed['state'],'OUTCOME_UNKNOWN')
        self.assertTrue(observed['worker_control']['can_prepare'],observed['worker_control']['reason'])
        self.assertFalse(observed['worker_control']['can_readback'])
        self.assertEqual(observed['worker_control']['tasks'][0]['outcome'],'COMPLETED_PARTIAL')
        basis=deepcopy(observed['source_baseline'])
        self.assertIn('\r\n',basis['core.py'])
        with self.assertRaisesRegex(ConflictError,'CARRY_BASIS_CHANGED'):
            _framed_projection(self.service.fleet,observed,'t1',dict(self.before))
        projection=_framed_projection(self.service.fleet,observed,'t1',basis)
        self.assertEqual(projection['files']['core.py'],'# unit-more\n'+basis['core.py'])
        self.assertEqual(projection['files']['other.py'],'# unit-more\n'+basis['other.py'])
        next_child=self.child(observed,'partial-readback-grandchild')
        self.actions=['NOOP'];self.start(next_child)
        result=self.read_until(next_child['id'],{'CHANGES_APPLIED','NEEDS_CAPABILITY','WORKER_FAILED','OUTCOME_UNKNOWN','REJECTED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(self.http_model_calls),calls+1)
        self.assertEqual((self.root/'core.py').read_text(),'# unit-more\n'+self.before['core.py'])
        self.assertEqual((self.root/'other.py').read_text(),'# unit-more\n'+self.before['other.py'])


if __name__=='__main__':unittest.main()
