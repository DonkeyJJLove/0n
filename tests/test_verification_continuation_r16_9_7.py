"""Saved real incident through existing local owners and controlled SaaS replies.

The captured candidate is inert test data. No external model/SaaS or user source
is contacted. Source admission, write, receipts and readback use actual owners.
"""
from copy import deepcopy
import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import test_outline_execution_r16_9_6 as harness
from lion_studio.branch_development import BranchDevelopment
from lion_studio.development_verification_continuation import POLICY, prepare, start, control, current, phases
from lion_studio.development_worker import intent_digest
from lion_studio.functional_changes import FunctionalChanges
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.store import ConflictError, digest


class SavedCandidateContinuationTests(unittest.TestCase):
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

    def parent(self):
        self.fixture=json.loads((Path(__file__).parent/'fixtures'/'verification_wait_r16_9_7.json').read_text(encoding='utf-8'))
        for path, text in self.fixture['source_baseline'].items():
            (self.root/path).write_bytes(text.encode())
        prepared=self.service.prepare({'id':self.fixture['id']+'-scaffold', 'execution_mode':'IMPLEMENT',
            'description':self.fixture['description'], 'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'},
            'source_selection':[{'path':'run_studio.py','sha256':self.fixture['source_pins'][0]['sha256']}]})['run']
        run=deepcopy(self.service._load(prepared['id'])['payload'])
        # The capture predates the plan codec. Use the fresh preparation only
        # for isolated source/route scaffolding; its already registered program
        # must not claim that the captured plan has fresh codec observations.
        run['id']=self.fixture['id']
        for key in ('plan_codec_policy','plan_codec_contract'):
            run.pop(key,None)
            run['planning_data'].pop(key,None)
        for key in ['source_pins','source_baseline','result','candidate_changes','review_package',
                'saas_review','behavior_verification','plan_requirements','needs','execution_capabilities']:
            run[key]=deepcopy(self.fixture[key])
        run.pop('verification_binding_policy',None);run.pop('verification_bindings',None)
        run.pop('selected_behavior_contract',None)
        run['planning_data'].update(request_id=run['id'],intent_digest=intent_digest(run))
        policies={key:deepcopy(run[key]) for key in ('worker_output_policy','worker_output_contract',
            'local_inference_contract','revision_source_policy','revision_source_contract') if key in run}
        run['program']=self.service.fleet.mission_for(run).register({
            'id':run['id'],'mission_id':'mission-'+run['id'],'epoch':1,
            'context_digest':digest(self.service.fleet.worker_context(run)),
            'criteria_digest':digest({'controlled_historical_fixture':run['id'],
                'plan':run['result'],'candidate':run['candidate_changes'],
                'source_pins':run['source_pins'],'budget':run['budget'],**policies}),
            'reference':run['subject_ref'],'budget':run['budget'],**policies})
        run.update(state='NEEDS_VERIFICATION',worker_stage='VERIFICATION_WAIT',reason='FLEET_VERIFICATION_REQUIRED',
            tasks={'t1':{'state':'PROPOSED','spec':deepcopy(run['result']['worker_tasks'][0])}},
            deadline_unix=time.time()-100,operator_activation={'program_digest':run['program']['canonical_source_digest']})
        spaces=OperationalSpaces(self.workspace,self.root)
        indexed=spaces.index_sources(['run_studio.py'])['items']; artifact=indexed[0]['id']
        definition=spaces.save({'kind':'FUNCTIONALITY','name':'Captured candidate','purpose':run['description'],'intent':'CANDIDATE'})['definition']
        scope=spaces.save({'kind':'SCOPE','name':'Captured source','functionality_id':definition['id'],
            'seeds':[artifact],'profile':{'max_depth':0}})['definition']
        snapshot=spaces.capture(scope['id'],snapshot_role='BASELINE')['snapshot']
        bundle=FunctionalChanges(self.workspace,self.root).plan(snapshot['id'],[
            {'artifact_id':artifact,'content':run['candidate_changes'][0]['content']}],title='Captured historical bundle')['bundle']
        run.update(change_bundle=bundle,reviewed_bundle_digest=bundle['artifact_digest'])
        self.service.registry.put({'id':run['id'],'identity_ref':'branch-development:'+run['id'],
            'kind':'BRANCH_DEVELOPMENT_REQUEST','name':'Captured historical verification candidate',
            'scope':'CANDIDATE','payload':run},0)
        self.parent_record=deepcopy(self.service._load(run['id']))
        self.parent_bundle=deepcopy(bundle)
        self.service.ensure_provider=lambda:self.provider_calls.append('EXPLICIT_REVIEW') or {'state':'CONTROLLED_READY'}
        return self.service.get(run['id'])['run']

    def body(self,parent,identifier='verify-captured-candidate'):
        record=self.service._load(parent['id'])
        return {'id':identifier,'parent_id':parent['id'],'expected_parent_revision':record['revision'],
            'expected_parent_digest':record['digest'],'expected_candidate_digest':digest(record['payload']['candidate_changes'])}

    def child(self,parent=None,identifier='verify-captured-candidate'):
        parent=parent or self.parent()
        self.prepare_body=self.body(parent,identifier)
        return prepare(self.service.fleet,self.prepare_body)['run']

    def explicit_start(self,run):
        return self.service.start({'id':run['id'],'expected_digest':run['digest']})['run']

    def assert_parent_unchanged(self):
        self.assertEqual(self.service._load(self.parent_record['id']),self.parent_record)
        self.assertEqual(FunctionalChanges(self.workspace,self.root).get(self.parent_bundle['id'])['bundle'],self.parent_bundle)

    def test_actual_wait_is_actionable_and_prepare_preserves_exact_plan_candidate_and_parent(self):
        parent=self.parent(); self.assertTrue(parent['verification_control']['can_prepare'])
        self.assertEqual(parent['verification_control']['status'],'WAITING_EVIDENCE')
        parent_gap=parent['verification_control']['missing'][0]
        self.assertEqual(parent_gap['capability'],'LAUNCHER_STATS_STUB_CASES_V2')
        self.assertEqual(parent_gap['provider'],'LAUNCHER_STATS_STUB_CASES_V2')
        self.assertTrue(parent_gap['predicate']);self.assertEqual(parent_gap['status'],'UNAVAILABLE')
        child=self.child(parent)
        self.assertEqual(child['verification_continuation_policy'],POLICY)
        self.assertEqual(child['result'],self.fixture['result'])
        self.assertEqual(child['candidate_changes'],self.fixture['candidate_changes'])
        self.assertEqual(child['result']['worker_tasks'][0]['order']['request_id'],parent['id'])
        self.assertEqual(child['tasks'],{});self.assertIn('t1',child['archived_tasks'])
        self.assertNotIn('outline_policy',child);self.assertNotIn('sequence',child)
        self.assertEqual(child['repair_policy'],'FINITE_REVIEW_REPAIR_V2')
        self.assertEqual([p.phase_id for p in phases()],['BIND_CONTEXT','VERIFY_CHANGES','SAAS_REVIEW','APPLY_CHANGES','RECONCILE_CHANGES'])
        self.assertNotEqual(child['change_bundle']['id'],parent['change_bundle']['id'])
        self.assertNotEqual(child['change_bundle']['steps'][0]['plan_id'],parent['change_bundle']['steps'][0]['plan_id'])
        self.assertFalse(child['progress']['activated'])
        preview=child['verification_control']
        self.assertTrue(preview['can_start']);self.assertTrue(preview['no_source_reselection'])
        self.assertEqual(preview['status'],'READY');self.assertEqual(preview['checks'],{})
        self.assertEqual(preview['missing'][0]['status'],'NOT_RUN')
        self.assertEqual(preview['missing'][0]['binding_status'],'BOUND')
        self.assertEqual(preview['missing'][0]['predicate'],parent_gap['predicate'])
        self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['source_baseline']['run_studio.py'])
        self.assert_parent_unchanged()

    def test_actual_candidate_passes_nine_cases_then_only_new_review_and_actual_owner_write(self):
        child=self.child(); before_calls=len(self.http_model_calls);self.review_inputs=[]
        def review(data,pin):
            self.review_inputs.append(deepcopy(data))
            self.assertEqual(data['assessment_phase'],'PRE_APPLY_CANDIDATE')
            self.assertEqual(data['behavior_evidence']['status'],'PASS')
            self.assertEqual(len(data['behavior_evidence']['cases']),9)
            self.assertTrue(all(row['status']=='PASS' for row in data['plan_verification']['obligations']))
            self.assertTrue(all(value=='NOT_YET_PERFORMED' for key,value in data['future_owner_gates'].items() if key!='owner'))
            return {'schema':'lion.source-worker-review/v1','request_id':data['request_id'],'review_digest':pin,
                'verdict':'APPROVE','summary':'Pre-apply candidate verified in registered scope.','findings':[],'unverified':[]}
        self.owner.review_factory=review
        started=self.explicit_start(child)
        self.assertEqual(started['state'],'REVIEW_PENDING',started.get('reason'))
        result=self.read_until(child['id'],{'CHANGES_APPLIED','REJECTED','BLOCKED','WORKER_FAILED','NEEDS_VERIFICATION','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['candidate_changes'][0]['content'])
        self.assertEqual(len(self.http_model_calls),before_calls)
        self.assertEqual(self.route_invocations(),[])
        self.assertEqual(result['result'],self.fixture['result'])
        self.assertEqual(result['candidate_changes'],self.fixture['candidate_changes'])
        self.assertEqual(result['saas_review']['request_id'],child['id'])
        self.assertNotEqual(result['review_package']['digest'],self.fixture['review_package']['digest'])
        self.assertEqual(len(self.review_inputs),1)
        self.assertGreater(result['deadline_unix'],self.parent_record['payload']['deadline_unix'])
        self.assertEqual(result['operator_activation']['maximum_local_invocations'],0)
        self.assertTrue(result['change_bundle']['receipts'])
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        snapshot=self.service.fleet.mission_for(result).snapshot(result['id'])
        self.assertTrue(all(row['result']['state']=='PASS' for row in snapshot['phases']))
        self.assertEqual(len(snapshot['attempts']),5)
        reconciled=self.service.reconcile_worker({'id':result['id'],'expected_revision':result['revision']})['run']
        self.assertEqual(reconciled['state'],'CHANGES_APPLIED')
        self.assertEqual(reconciled['review_package'],result['review_package'])
        chats=self.owner.count('runtime.conversations.chat')
        self.explicit_start(result);self.service.observe(result['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),chats)
        self.assert_parent_unchanged()

    def test_prepare_idempotence_resolves_lost_ack_before_parent_stale_check(self):
        child=self.child();parent=self.service._load(self.parent_record['id'])
        changed=deepcopy(parent['payload']);changed['reason']='New operator note'
        self.service.fleet.save(changed)
        again=prepare(self.service.fleet,self.prepare_body)['run']
        self.assertEqual(again['id'],child['id']);self.assertEqual(again['artifact_digest'],child['artifact_digest'])
        mismatch={**self.prepare_body,'expected_candidate_digest':'0'*64}
        with self.assertRaisesRegex(ConflictError,'REQUEST_ID_REUSED'):prepare(self.service.fleet,mismatch)
        with self.assertRaisesRegex(ConflictError,'PARENT_CHANGED'):self.explicit_start(child)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_stale_bindings_candidate_and_source_drift_stop_before_activation_or_send(self):
        parent=self.parent();body=self.body(parent)
        with self.assertRaisesRegex(ConflictError,'PARENT_REVISION'):prepare(self.service.fleet,{**body,'expected_parent_revision':body['expected_parent_revision']+1})
        with self.assertRaisesRegex(ConflictError,'CANDIDATE_CHANGED'):prepare(self.service.fleet,{**body,'expected_candidate_digest':'0'*64})
        child=self.child(parent)
        (self.root/'run_studio.py').write_text('# drift\n'+self.fixture['source_baseline']['run_studio.py'])
        with self.assertRaisesRegex(ConflictError,'SOURCE_CHANGED|SUBJECT_CHANGED'):self.explicit_start(child)
        self.assertEqual(self.provider_calls,[]);self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertFalse(self.service.fleet.mission_for(child).snapshot(child['id'])['activated'])

    def test_bound_failed_checker_preserves_candidate_and_parent_without_saas_or_source_write(self):
        parent=self.parent();record=self.service._load(parent['id']);run=deepcopy(record['payload'])
        # A valid Python candidate with a false outcome is an actual test failure.
        run['candidate_changes'][0]['content']=run['candidate_changes'][0]['content'].replace('outcome=SUCCESS','outcome=FAILED')
        spaces=OperationalSpaces(self.workspace,self.root)
        old=run['change_bundle'];new=FunctionalChanges(self.workspace,self.root).plan(old['snapshot_ref']['id'],[
            {'artifact_id':old['steps'][0]['artifact_id'],'content':run['candidate_changes'][0]['content']}],title='Failed saved candidate')['bundle']
        run.update(change_bundle=new,reviewed_bundle_digest=new['artifact_digest']);self.service.fleet.save(run)
        self.parent_record=deepcopy(self.service._load(parent['id']));self.parent_bundle=deepcopy(new)
        child=self.child(self.service.get(parent['id'])['run'])
        result=self.explicit_start(child)
        self.assertEqual(result['state'],'REJECTED',result.get('reason'))
        self.assertEqual(result['behavior_verification']['status'],'FAIL')
        self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['source_baseline']['run_studio.py'])
        self.assert_parent_unchanged()

    def test_unknown_capability_and_identical_pass_review_wait_do_not_offer_review_loop(self):
        parent=self.parent();run=deepcopy(self.parent_record['payload'])
        run['result']['needs'][0]['capability']='NO_REGISTERED_CHECKER'
        value=control(self.service.fleet,run)
        self.assertFalse(value['can_prepare']);self.assertTrue(value['missing_obligations'])
        child=self.child(parent)
        self.owner.review_factory=lambda data,pin:{'schema':'lion.source-worker-review/v1','request_id':data['request_id'],
            'review_digest':pin,'verdict':'NEEDS_EVIDENCE','summary':'Needs another explicitly registered test.',
            'findings':[],'unverified':['A new broader behavior case is needed.']}
        self.explicit_start(child)
        result=self.read_until(child['id'],{'NEEDS_VERIFICATION','WORKER_FAILED','REJECTED','CHANGES_APPLIED'})
        self.assertEqual(result['state'],'NEEDS_VERIFICATION',result.get('reason'))
        self.assertFalse(result['verification_control']['can_prepare'])
        self.assertFalse(result['verification_control']['can_start'])
        with self.assertRaisesRegex(ConflictError,'NO_NEW_PROOF'):
            prepare(self.service.fleet,self.body(result,'another-identical-review'))
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['source_baseline']['run_studio.py'])
        self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()

    def test_provider_blocked_after_explicit_activation_resume_has_same_budget_and_no_check_replay(self):
        child=self.child()
        self.service.ensure_provider=lambda:(_ for _ in ()).throw(ValueError('EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'))
        stopped=self.explicit_start(child)
        self.assertEqual(stopped['state'],'ADMITTED')
        self.assertIn('PROVIDER_BLOCKED',stopped['reason'])
        deadline=stopped['deadline_unix'];package=deepcopy(stopped['review_package'])
        self.service=BranchDevelopment(self.workspace,self.model,self.devices,self.registry,
            source_root=self.root,ensure_provider=lambda:{'state':'CONTROLLED_READY'},invoke=self.control.dispatch)
        self.services.append(self.service)
        with patch('lion_studio.development_verification_continuation._verify',side_effect=AssertionError('no check replay')):
            resumed=self.explicit_start(stopped)
        self.assertEqual(resumed['deadline_unix'],deadline);self.assertEqual(resumed['review_package'],package)
        result=self.read_until(child['id'],{'CHANGES_APPLIED','WORKER_FAILED','REJECTED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()

    def test_unknown_review_restart_keeps_exact_request_and_does_not_replay_inference_or_send(self):
        child=self.child();self.owner.review_factory=lambda data,pin:None
        self.explicit_start(child)
        def final_review_pending():
            run=self.service.observe(child['id'])['run']
            active=(run.get('sequence') or {}).get('active') or {}
            return run if active.get('call_kind')=='final' and active.get('send_count')==1 else None
        pending=self.wait_for(final_review_pending)
        active=deepcopy(pending['sequence']['active']);count=self.owner.count('runtime.conversations.chat')
        self.service=BranchDevelopment(self.workspace,self.model,self.devices,self.registry,
            source_root=self.root,ensure_provider=lambda:{'state':'CONTROLLED_READY'},invoke=self.control.dispatch)
        self.services.append(self.service)
        for _ in range(3):
            again=self.explicit_start(pending);again=self.service.observe(child['id'])['run']
            self.assertEqual(again['sequence']['active']['request_id'],active['request_id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),count)
        self.assertEqual(self.http_model_calls,[])
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['source_baseline']['run_studio.py'])
        self.assert_parent_unchanged()

    def test_all_verifier_selection_and_requirement_fields_are_bound_before_activation(self):
        child=self.child()
        original=deepcopy(self.service._load(child['id'])['payload'])
        for key in ['repair_policy','verification_binding_policy','plan_requirements_policy',
                'plan_requirements','selected_behavior_contract']:
            with self.subTest(field=key):
                changed=deepcopy(original)
                changed[key]=('CHANGED' if isinstance(changed[key],str) else {'changed':True})
                self.service.fleet.save(changed)
                with self.assertRaisesRegex(ConflictError,'PROGRAM_INPUT_CHANGED'):
                    self.explicit_start(child)
                self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
                self.assertFalse(self.service.fleet.mission_for(child).snapshot(child['id'])['activated'])
                self.service.fleet.save(deepcopy(original))

    def test_review_render_budget_refusal_preserves_candidate_without_start_loop_or_provider(self):
        parent=self.parent();run=deepcopy(self.service._load(parent['id'])['payload'])
        run['budget']['max_input_bytes']=2000
        self.service.fleet.save(run)
        child=self.child(self.service.get(parent['id'])['run'])
        result=self.explicit_start(child)
        self.assertEqual(result['state'],'NEEDS_CAPABILITY',result.get('reason'))
        self.assertEqual(result['candidate_changes'],self.fixture['candidate_changes'])
        self.assertEqual(result['verification_review_preflight']['external_send_count'],0)
        self.assertFalse(result['verification_control']['can_start'])
        self.assertEqual(self.provider_calls,[]);self.assertEqual(self.http_model_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        again=self.explicit_start(result)
        self.assertEqual(again['artifact_digest'],result['artifact_digest'])
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['source_baseline']['run_studio.py'])

    def test_lost_verify_phase_checkpoint_reconciles_saved_check_evidence_without_new_program(self):
        import lion_studio.development_verification_continuation as continuation
        child=self.child();real_verify=continuation._verify
        def after_saved(fleet,run):
            real_verify(fleet,run)
            raise SystemExit('controlled loss after durable checks')
        with patch.object(continuation,'_verify',side_effect=after_saved):
            with self.assertRaises(SystemExit):self.explicit_start(child)
        pending=self.service.get(child['id'])['run']
        self.assertEqual(pending['state'],'ADMITTED')
        self.assertIn('verification_checked',pending)
        session=pending['fleet_session'];deadline=pending['deadline_unix']
        resumed=self.explicit_start(pending)
        self.assertEqual(resumed['fleet_session'],session);self.assertEqual(resumed['deadline_unix'],deadline)
        result=self.read_until(child['id'],{'CHANGES_APPLIED','OUTCOME_UNKNOWN','WORKER_FAILED','REJECTED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        snapshot=self.service.fleet.mission_for(result).snapshot(result['id'])
        self.assertEqual(len([a for a in snapshot['attempts'] if a['phase_id']=='VERIFY_CHANGES']),1)
        self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()

    def review_preparation_gap(self):
        child=self.child();original=self.service.fleet.begin_sequence
        def save_then_disconnect(run,kind,instruction,data,schema,phase):
            calls=self.service.fleet.sequence_calls(run,kind,instruction,data,schema)
            run['sequence']={'kind':kind,'phase':phase,'calls':calls,'index':0,'data_digest':digest(data),
                'receipts':[],'started_unix':time.time(),'deadline_unix':run['deadline_unix']}
            run.update(state='REVIEW_PENDING',worker_stage=phase,reason=None)
            self.service.fleet.save(run)
            raise SystemExit('controlled loss before phase admission')
        with patch.object(self.service.fleet,'begin_sequence',side_effect=save_then_disconnect):
            with self.assertRaises(SystemExit):self.explicit_start(child)
        return self.service.get(child['id'])['run']

    def test_review_preparation_gap_resumes_exact_new_review_once_after_explicit_activation(self):
        pending=self.review_preparation_gap()
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        deadline=pending['deadline_unix'];identity=deepcopy(pending['verification_review_intent'])
        resumed=self.explicit_start(pending)
        self.assertEqual(resumed['deadline_unix'],deadline);self.assertEqual(resumed['verification_review_intent'],identity)
        result=self.read_until(pending['id'],{'CHANGES_APPLIED','OUTCOME_UNKNOWN','WORKER_FAILED','REJECTED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()

    def test_review_preparation_gap_checks_activation_exact_call_identity_and_expiry(self):
        pending=self.review_preparation_gap();original=deepcopy(self.service._load(pending['id'])['payload'])
        for field in ['program_digest','request_digest','parent_digest']:
            with self.subTest(field=field):
                changed=deepcopy(original);changed['operator_activation'][field]='0'*64
                self.service.fleet.save(changed)
                with self.assertRaisesRegex(ConflictError,'ACTIVATION_CHANGED'):self.explicit_start(pending)
                self.service.fleet.save(deepcopy(original))
        changed=deepcopy(original);changed['sequence']['calls'][0]['text']+=' changed'
        self.service.fleet.save(changed)
        with self.assertRaisesRegex(ConflictError,'IDENTITY_CHANGED'):self.explicit_start(pending)
        self.service.fleet.save(deepcopy(original))
        with patch('lion_studio.development_verification_continuation.time.time',return_value=original['deadline_unix']+1):
            expired=self.explicit_start(pending)
        self.assertEqual(expired['state'],'TIMED_OUT')
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()

    def test_saved_apply_then_lost_readback_uses_owner_receipts_without_repeating_write(self):
        child=self.child();original=self.service._reconcile_worker_bundle
        self.service._reconcile_worker_bundle=lambda *args:(_ for _ in ()).throw(RuntimeError('controlled readback loss'))
        self.explicit_start(child)
        unknown=self.read_until(child['id'],{'OUTCOME_UNKNOWN','WORKER_FAILED','CHANGES_APPLIED'})
        self.assertEqual(unknown['state'],'OUTCOME_UNKNOWN',unknown.get('reason'))
        self.assertEqual((self.root/'run_studio.py').read_text(),self.fixture['candidate_changes'][0]['content'])
        self.assertTrue(unknown['verification_control']['can_reconcile'])
        self.service._reconcile_worker_bundle=original
        count=self.owner.count('runtime.conversations.chat')
        with patch.object(FunctionalChanges,'execute',side_effect=AssertionError('no repeated write')):
            result=self.service.reconcile_worker({'id':unknown['id'],'expected_revision':unknown['revision']})['run']
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(self.owner.count('runtime.conversations.chat'),count)
        self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()

    def test_blocked_proven_unsent_packet_can_resume_only_exact_transport_without_second_send(self):
        child=self.child();self.owner.bridge_status='UNAVAILABLE'
        self.owner.ack_transform=lambda value:None
        self.explicit_start(child)
        blocked=self.read_until(child['id'],{'BLOCKED','REJECTED','OUTCOME_UNKNOWN'})
        self.assertEqual(blocked['state'],'BLOCKED',blocked.get('reason'))
        transport=deepcopy(blocked['fleet_active_transport'])
        self.assertEqual(transport['send_count'],0)
        self.assertTrue(blocked['verification_control']['can_start'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),1)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),0)
        for _ in range(2):self.service.observe(child['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),1)
        self.owner.bridge_status='SCOPED_DISPATCH_READY'
        self.explicit_start(blocked)
        def dispatched():
            run=self.service.observe(child['id'])['run']
            return run if run['fleet_active_transport'].get('send_count')==1 else None
        pending=self.wait_for(dispatched)
        self.assertEqual(pending['fleet_active_transport']['request_id'],transport['request_id'])
        self.assertEqual(pending['fleet_active_transport']['identity_digest'],transport['identity_digest'])
        self.assertFalse(pending['verification_control']['can_start'])
        self.explicit_start(pending);self.service.observe(child['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),1)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),1)
        expired=deepcopy(blocked);expired['deadline_unix']=time.time()-1
        self.assertFalse(control(self.service.fleet,expired)['can_start'])
        self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()

    def test_lost_owner_plan_ack_restarts_exact_pending_admission_without_duplicate_phase_or_send(self):
        child=self.child();self.owner.ack_transform=lambda value:None
        real_plan=self.broker.plan;planned=[]
        def plan_then_disconnect(body):
            exchange=real_plan(body);planned.append(deepcopy(exchange))
            raise SystemExit('controlled loss after exact owner plan commit')
        with patch.object(self.broker,'plan',side_effect=plan_then_disconnect):
            with self.assertRaises(SystemExit):self.explicit_start(child)
        pending=self.service.get(child['id'])['run']
        self.assertEqual(pending['state'],'REVIEW_PENDING')
        self.assertNotIn('fleet_active_transport',pending)
        self.assertEqual(pending['sequence']['admission_pending']['request_id'],planned[0]['id'])
        self.assertFalse(pending['verification_control']['can_start'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.service=BranchDevelopment(self.workspace,self.model,self.devices,self.registry,
            source_root=self.root,ensure_provider=lambda:{'state':'CONTROLLED_READY'},invoke=self.control.dispatch)
        self.services.append(self.service)
        def exact_dispatched():
            run=self.service.observe(child['id'])['run']
            return run if (run.get('fleet_active_transport') or {}).get('send_count')==1 else None
        resumed=self.wait_for(exact_dispatched)
        self.assertEqual(resumed['fleet_active_transport']['request_id'],planned[0]['id'])
        self.assertEqual(resumed['fleet_active_transport']['identity_digest'],planned[0]['identity_digest'])
        for _ in range(2):self.service.observe(child['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),1)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),1)
        snapshot=self.service.fleet.mission_for(resumed).snapshot(child['id'])
        self.assertEqual(len([a for a in snapshot['attempts'] if a['phase_id']=='SAAS_REVIEW']),1)
        self.assertEqual(self.http_model_calls,[]);self.assert_parent_unchanged()


if __name__=='__main__':unittest.main()
