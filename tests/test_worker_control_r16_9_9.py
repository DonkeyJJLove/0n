"""Stage and evidence-specific worker controls; no provider or source effects."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lion_studio.development_worker_continuation import POLICY, control, _criteria, compile_continuation_program
from lion_studio.store import ConflictError


class ReadOnlyOwner:
    def __init__(self):self.calls=[]
    def invoke(self,*arguments):
        self.calls.append(arguments)
        raise AssertionError('Projection must not invoke a runtime')
    def _load(self,identifier):return {'id':identifier,'revision':7,'digest':'a'*64}


class WorkerControlR1699Tests(unittest.TestCase):
    def setUp(self):
        self.owner=ReadOnlyOwner();self.fleet=SimpleNamespace(o=self.owner)

    def run_value(self,state,phase='',child=False,**extra):
        value={'id':'control-test','state':state,'worker_stage':phase,'tasks':{},'candidate_round':1,
            'worker_output_policy':'FINITE_WORKER_FRAMES_V1',**extra}
        if child:value.update(worker_continuation_policy=POLICY,worker_parent={'id':'saved-parent'})
        return value

    def project(self,value):
        before=deepcopy(value);result=control(self.fleet,value)
        self.assertEqual(value,before);self.assertEqual(self.owner.calls,[])
        return result

    def test_new_proposal_feedback_contract_is_explicit_and_legacy_compiler_stays_exact(self):
        from lion_studio.development_worker_frames import contract
        generation={'id':'contract-preview','mission_id':'mission-contract-preview','epoch':1,
            'context_digest':'a'*64,'criteria_digest':'b'*64,'budget':{'max_seconds':120,'max_attempts':1}}
        legacy=compile_continuation_program(generation)
        with_legacy=compile_continuation_program({**generation,'worker_output_contract':contract()})
        fresh=compile_continuation_program({**generation,'worker_output_contract':contract(proposal_repair=True)})
        self.assertEqual(legacy['canonical_source'],with_legacy['canonical_source'])
        self.assertEqual(legacy['panel_source'],with_legacy['panel_source'])
        self.assertNotIn('KNOWN_ANCHOR_FEEDBACK_CONTRACT',legacy['canonical_source'])
        self.assertIn('KNOWN_ANCHOR_FEEDBACK_CONTRACT',fresh['canonical_source'])
        self.assertIn('KNOWN_ANCHOR_FEEDBACK_V1',fresh['panel_source'])
        self.assertEqual(fresh['binding']['budget'],legacy['binding']['budget'])
        self.assertEqual(contract(proposal_repair=True)['max_attempts_per_frame'],2)
        self.assertEqual(contract(proposal_repair=True)['max_tokens'],4096)

    def test_completed_rejected_proposal_needs_fresh_program_not_unknown_readback(self):
        spec={'id':'t1','depends_on':[],'order':{'source_refs':['core.py']}}
        measured={'status':'COMPLETED','finish_reason':'stop','local_invocation':{'invocation_id':'local-complete'}}
        rejection={'classification':'KNOWN_REJECTED','stage':'VERIFY_PROPOSAL','outcome':deepcopy(measured)}
        value=self.run_value('WORKER_FAILED','LOCAL_WORKER_FAILED',workflow='lion.fleet-development/v1',
            execution_mode='IMPLEMENT',source_baseline={'core.py':'x=1\n'},result={'worker_tasks':[spec]},
            reason='DEVELOPMENT_WORKER_ANCHOR_NOT_FOUND',tasks={'t1':{'spec':spec,'state':'FAILED',
                'worker_output':{'frames':[],'attempts':[{'state':'KNOWN_REJECTED',
                    'outcome':measured,'failure':rejection}]}}})
        projection={'complete':False,'state':'REJECTED','frames':[],'changes':[],'pending':None}
        owner='lion_studio.development_worker_continuation._framed_projection'
        with patch(owner,return_value=projection):result=self.project(value)
        self.assertTrue(result['can_prepare']);self.assertFalse(result['can_readback'])
        self.assertEqual(result['tasks'][0]['outcome'],'KNOWN_REJECTED_PROPOSAL')
        self.assertEqual(result['status'],'KNOWN_REJECTED')
        for changed_field in ('attempt_state','failure_classification','outcome','finish_reason'):
            with self.subTest(changed_field=changed_field):
                changed=deepcopy(value);attempt=changed['tasks']['t1']['worker_output']['attempts'][0]
                if changed_field=='attempt_state':attempt['state']='ADMITTED'
                elif changed_field=='failure_classification':attempt['failure']['classification']='OUTCOME_UNKNOWN'
                elif changed_field=='outcome':attempt['failure']['outcome']['status']='TRUNCATED'
                else:attempt['outcome']['finish_reason']='length'
                with patch(owner,return_value=projection):blocked=self.project(changed)
                self.assertFalse(blocked['can_prepare']);self.assertFalse(blocked['can_readback'])
        pending={**projection,'state':'OUTCOME_UNKNOWN','pending':{'identity':{'invocation_id':'local-pending'}}}
        with patch(owner,return_value=pending):unknown=self.project(value)
        self.assertFalse(unknown['can_prepare']);self.assertTrue(unknown['can_readback'])

    def test_absent_revision_policy_preserves_frozen_legacy_criteria_digest(self):
        # This hash is the R16.9.8 owner result for this projection. Adding
        # optional null fields would invalidate already registered programs.
        value={key:{} for key in ('worker_parent','result','source_baseline','route',
            'local_runtime_binding','archived_tasks','worker_carry_bindings','worker_saved_evidence',
            'worker_output_contract','local_inference_contract','budget','plan_requirements','verification_bindings')}
        value.update(description='Frozen legacy criteria shape',source_pins=[],
            worker_parent={'revision_basis_digest':'a'*64},worker_output_policy='FINITE_WORKER_FRAMES_V1',
            repair_policy='FINITE_REVIEW_REPAIR_V2',plan_requirements_policy='TYPED_PLAN_REQUIREMENTS_V1',
            verification_binding_policy='EXPLICIT_VERIFICATION_BINDINGS_V1')
        self.assertEqual(_criteria(value),'aaf4ef5cb287a1b5f510805eb84e63f9194a190da084e7fd0267c1d2eea60a65')
        bound=deepcopy(value);bound.update(revision_source_policy='VERIFIED_CANDIDATE_RANGES_V1',
            revision_source_contract={'version':1},revision_source_context={'digest':'b'*64},
            worker_revision_preflight={'proof_digest':'c'*64})
        previous=_criteria(bound)
        self.assertNotEqual(previous,_criteria(value))
        for key in ('revision_source_policy','revision_source_contract','revision_source_context','worker_revision_preflight'):
            with self.subTest(key=key):
                changed=deepcopy(bound);changed.pop(key)
                self.assertNotEqual(_criteria(changed),previous)

    def test_captured_second_round_preflight_is_not_pending_output_and_keeps_prior_work(self):
        value=json.loads((Path(__file__).parent/'fixtures'/'worker_control_preflight_r16_9_9.json').read_text(encoding='utf-8'))
        with patch('lion_studio.development_worker_continuation._inspect',side_effect=AssertionError('No admitted attempt')):
            result=self.project(value)
        self.assertEqual(result['stage'],'NONE');self.assertFalse(result['applicable'])
        self.assertFalse(result['hint_applicable']);self.assertEqual(result['next_step'],'')
        self.assertEqual(result['reason'],'FLEET_REQUIRED_SOURCE_RANGE_UNAVAILABLE')
        self.assertFalse(result['can_readback']);self.assertFalse(result['can_prepare'])
        self.assertFalse(result['no_source_reselection']);self.assertNotIn('readback',result)
        self.assertEqual(result['candidate_round'],2)
        self.assertEqual(result['attempt_count_scope'],'CURRENT_CANDIDATE_ROUND')
        self.assertEqual(result['current_attempt_count'],0);self.assertEqual(result['prior_attempt_count'],1)
        self.assertEqual(result['tasks'][0]['candidate_round'],2)
        self.assertEqual(result['tasks'][0]['attempt_count'],0)
        self.assertIsNone(result['tasks'][0]['final_text_characters'])

    def test_planning_source_and_capability_gaps_do_not_inherit_worker_readback_hint(self):
        cases=[('PREPARED','',{}),('OUTLINE_READY','LOCAL_OUTLINE',{}),('SUBMITTED','SAAS_PLAN',{}),
            ('OUTCOME_UNKNOWN','SAAS_PLAN',{'reason':'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'}),
            ('NEEDS_SOURCE','CONTEXT_PREFLIGHT',{'reason':'FLEET_REQUIRED_SOURCE_RANGE_UNAVAILABLE'}),
            ('NEEDS_CAPABILITY','CONTEXT_PREFLIGHT',{'reason':'FLEET_WORKER_INPUT_BUDGET','tasks':{
                't1':{'state':'WAITING_INPUT','worker_output':{'state':'READY','attempts':[],'frames':[]}}}})]
        for state,phase,extra in cases:
            with self.subTest(state=state,phase=phase),patch('lion_studio.development_worker_continuation._inspect',side_effect=AssertionError('Wrong proof owner')):
                value=self.run_value(state,phase,**extra);result=self.project(value)
                self.assertEqual(result['stage'],'NONE');self.assertFalse(result['applicable'])
                self.assertEqual(result['next_step'],'');self.assertEqual(result['reason'],value.get('reason'))
                self.assertFalse(result['can_readback']);self.assertFalse(result['can_prepare'])
                self.assertFalse(result['no_source_reselection'])

    def test_child_identity_persists_while_verify_review_write_and_terminal_owners_change(self):
        cases=[('WORKER_RUNNING','VERIFY_CHANGES','VERIFY'),('NEEDS_VERIFICATION','VERIFICATION_WAIT','VERIFY'),
            ('REVIEW_PENDING','SAAS_REVIEW','REVIEW'),('APPLY_RUNNING','APPLY_CHANGES','WRITE'),
            ('CHANGES_APPLIED','DONE','TERMINAL'),('REJECTED','REVIEW_REJECTED','TERMINAL')]
        for state,phase,stage in cases:
            with self.subTest(state=state):
                result=self.project(self.run_value(state,phase,child=True))
                self.assertTrue(result['child']);self.assertEqual(result['parent_id'],'saved-parent')
                self.assertEqual(result['stage'],stage);self.assertFalse(result['applicable'])
                self.assertFalse(result['hint_applicable']);self.assertEqual(result['next_step'],'')
                self.assertFalse(result['can_readback'])

    def test_input_gap_on_child_allows_separately_bound_source_successor_without_losing_identity(self):
        result=self.project(self.run_value('NEEDS_SOURCE','CONTEXT_PREFLIGHT',child=True,reason='SOURCE_CHANGED'))
        self.assertTrue(result['child']);self.assertEqual(result['parent_id'],'saved-parent')
        self.assertFalse(result['no_source_reselection']);self.assertFalse(result['can_start'])
        self.assertFalse(result['can_readback']);self.assertEqual(result['next_step'],'')

    def test_prepared_child_and_known_unsent_review_resume_keep_exact_start_action(self):
        prepared=self.project(self.run_value('PREPARED',child=True))
        self.assertTrue(prepared['can_start']);self.assertTrue(prepared['hint_applicable'])
        self.assertEqual(prepared['stage'],'WORKER')
        waiting=self.project(self.run_value('ADMITTED','SAAS_REVIEW_READY',child=True,
            reason='WORKER_REVIEW_PROVIDER_BLOCKED'))
        self.assertEqual(waiting['stage'],'REVIEW');self.assertTrue(waiting['can_start'])
        self.assertTrue(waiting['hint_applicable']);self.assertIn('transportu',waiting['next_step'])
        self.assertEqual(waiting['reason'],'WORKER_REVIEW_PROVIDER_BLOCKED')
        with patch('lion_studio.development_worker_continuation._can_resume_unsent',return_value=True):
            blocked=self.project(self.run_value('BLOCKED','SAAS_REVIEW',child=True))
        self.assertTrue(blocked['can_start']);self.assertEqual(blocked['stage'],'REVIEW')

    def test_write_readback_is_source_owner_action_not_model_output_readback(self):
        result=self.project(self.run_value('OUTCOME_UNKNOWN','RECONCILE_CHANGES',child=True,
            change_bundle={'id':'saved-bundle'},saas_review={'verdict':'APPROVE'},reason='SOURCE_OWNER_READBACK_REQUIRED'))
        self.assertEqual(result['stage'],'WRITE');self.assertTrue(result['can_reconcile'])
        self.assertFalse(result['can_readback']);self.assertTrue(result['hint_applicable'])
        self.assertIn('zapisu',result['next_step']);self.assertEqual(result['reason'],'SOURCE_OWNER_READBACK_REQUIRED')

    def test_unverified_attempt_identity_never_becomes_a_pending_readback_instruction(self):
        value=self.run_value('OUTCOME_UNKNOWN','LOCAL_WORKER_READBACK',reason='DEVELOPMENT_LOCAL_UNKNOWN',tasks={
            't1':{'state':'OUTCOME_UNKNOWN','worker_output':{'attempts':[{'state':'OUTCOME_UNKNOWN'}],'frames':[]}}})
        with patch('lion_studio.development_worker_continuation._inspect',side_effect=ConflictError('EXACT_INVOCATION_IDENTITY_REQUIRED')):
            result=self.project(value)
        self.assertEqual(result['status'],'BLOCKED');self.assertFalse(result['can_readback'])
        self.assertFalse(result['can_prepare']);self.assertNotIn('readback',result)
        self.assertEqual(result['reason'],'EXACT_INVOCATION_IDENTITY_REQUIRED')
        self.assertEqual(result['failure_reason'],'DEVELOPMENT_LOCAL_UNKNOWN')
        self.assertNotIn('Odczytaj dokładny wynik',result['next_step'])

    def test_only_owner_validated_pending_projection_offers_exact_readback(self):
        value=self.run_value('OUTCOME_UNKNOWN','LOCAL_WORKER_READBACK',tasks={
            't1':{'state':'OUTCOME_UNKNOWN','worker_output':{'attempts':[{'state':'OUTCOME_UNKNOWN'}],'frames':[]}}})
        proof={'status':'WAITING_READBACK','pending':['t1'],'carried':{},'proofs':{}}
        with patch('lion_studio.development_worker_continuation._inspect',return_value=proof):
            result=self.project(value)
        self.assertEqual(result['stage'],'WORKER');self.assertTrue(result['can_readback'])
        self.assertFalse(result['can_prepare']);self.assertEqual(result['status'],'WAITING_READBACK')
        self.assertEqual(result['readback']['id'],value['id'])
        self.assertEqual(result['readback']['expected_revision'],7)

    def test_unknown_historical_attempt_measurements_are_not_reported_as_zero(self):
        result=self.project(self.run_value('NEEDS_SOURCE','CONTEXT_PREFLIGHT',candidate_round=2,
            candidate_history=[{'candidate_round':1,'tasks':{'legacy':{'state':'PROPOSED'}}}]))
        self.assertIsNone(result['prior_attempt_count'])
        self.assertEqual(result['current_attempt_count'],0)


if __name__=='__main__':unittest.main()
