"""Owned profile coordinates, conflict/scope rejection, versioned proof and errors."""
from copy import deepcopy
import json
import unittest
from lion_studio.communication_contracts import PortValidationError,validate
from lion_studio.development_plan_format import (PLAN_CODEC_POLICY,LEGACY_PLAN_CODEC_POLICY,
    PlanCodecError,plan_codec_contract,decode_plan,validate_plan_codec)
from lion_studio.development_fleet import plan_schema,COORDINATION_PROFILE
from lion_studio.development_plan_requirements import bind_verifier,POLICY
from lion_studio.development_verification import POLICY as BINDINGS
from test_plan_codec_r16_9_10 import pinned_run,plan


class ProfileLayoutTests(unittest.TestCase):
    def sample(self):
        run=pinned_run(); value=plan(run,end=11,nested=False)
        value['worker_tasks'][0]['verification_profile']='PYTHON_AST_PARSE'
        return run,value

    def decode(self,run,value):return decode_plan(json.dumps(value),run)

    def test_single_task_profile_lifts_losslessly_and_recomputes(self):
        run,value=self.sample(); raw,effective,receipt=self.decode(run,value)
        self.assertEqual(raw,value);self.assertEqual(raw['worker_tasks'][0]['verification_profile'],'PYTHON_AST_PARSE')
        self.assertEqual(effective['verification_profile'],'PYTHON_AST_PARSE');self.assertNotIn('verification_profile',effective['worker_tasks'][0])
        validate(effective,plan_schema(COORDINATION_PROFILE),'fleet_plan')
        validate_plan_codec(json.dumps(value),run,effective,receipt,raw_plan=raw)
        self.assertEqual(len(receipt['changes']),1);self.assertEqual(receipt['external_send_count'],0)

    def test_all_tasks_may_unanimously_express_same_global_profile(self):
        run,value=self.sample();value['worker_tasks'].append(deepcopy(value['worker_tasks'][0]));value['worker_tasks'][1]['id']='t2'
        _,effective,receipt=self.decode(run,value)
        self.assertEqual(effective['verification_profile'],'PYTHON_AST_PARSE');self.assertEqual(len(receipt['changes']),2)
        self.assertEqual(receipt['changes'][0]['task_count'],2)

    def test_partial_task_profile_cannot_expand_scope_to_unannotated_task(self):
        run,value=self.sample();other=deepcopy(value['worker_tasks'][0]);other.pop('verification_profile');value['worker_tasks'].append(other)
        with self.assertRaisesRegex(PlanCodecError,'FLEET_PLAN_PROFILE_SCOPE_AMBIGUOUS'):self.decode(run,value)
        self.assertNotIn('verification_profile',value)

    def test_conflicting_task_profiles_are_not_merged(self):
        run,value=self.sample();other=deepcopy(value['worker_tasks'][0]);other['verification_profile']='JSON_PARSE';value['worker_tasks'].append(other)
        with self.assertRaisesRegex(PlanCodecError,'FLEET_PLAN_PROFILE_CONFLICT'):self.decode(run,value)

    def test_existing_global_and_task_profile_must_match(self):
        run,value=self.sample();value['verification_profile']='JSON_PARSE'
        with self.assertRaisesRegex(PlanCodecError,'FLEET_PLAN_PROFILE_CONFLICT'):self.decode(run,value)

    def test_matching_global_removes_only_explicit_identical_redundancy(self):
        run,value=self.sample();value['verification_profile']='PYTHON_AST_PARSE'
        _,effective,receipt=self.decode(run,value)
        self.assertEqual(receipt['changes'][0]['operation'],'REMOVE_IDENTICAL_TASK_PROFILE')
        self.assertEqual(effective['verification_profile'],value['verification_profile'])

    def test_invalid_profile_type_stays_rejected(self):
        run,value=self.sample();value['worker_tasks'][0]['verification_profile']=['PYTHON_AST_PARSE']
        with self.assertRaisesRegex(PlanCodecError,'FLEET_PLAN_PROFILE_TYPE'):self.decode(run,value)

    def test_historical_v1_contract_and_no_new_dialect_remain_unchanged(self):
        run,value=self.sample();run.update(plan_codec_policy=LEGACY_PLAN_CODEC_POLICY,plan_codec_contract=plan_codec_contract(LEGACY_PLAN_CODEC_POLICY))
        _,effective,receipt=self.decode(run,value)
        self.assertEqual(effective,value);self.assertEqual(receipt['policy'],LEGACY_PLAN_CODEC_POLICY)
        self.assertNotIn('profile_layout',run['plan_codec_contract'])
        with self.assertRaises(PortValidationError):validate(effective,plan_schema(COORDINATION_PROFILE),'fleet_plan')

    def test_declared_new_policy_with_changed_contract_is_not_trusted(self):
        run,value=self.sample();run['plan_codec_contract']['profile_layout']='ALLOW_EVERYTHING'
        with self.assertRaisesRegex(PlanCodecError,'FLEET_PLAN_CODEC_CONTRACT_CHANGED'):self.decode(run,value)

    def test_unknown_provider_is_not_granted_by_layout_conversion(self):
        run,value=self.sample();value['worker_tasks'][0]['verification_profile']='UNREGISTERED_EXECUTOR'
        _,effective,_=self.decode(run,value)
        run.update(plan_requirements_policy=POLICY,verification_binding_policy=BINDINGS)
        with self.assertRaisesRegex(ValueError,'FLEET_VERIFICATION_PROFILE_UNAVAILABLE'):bind_verifier(run,effective)
        self.assertNotIn('selected_behavior_contract',run)

    def test_unknown_extra_fields_are_reported_with_stable_names_and_allowed_paths(self):
        run,value=self.sample();value['worker_tasks'][0].update(unknown_executor='shell',future_setting=True)
        _,effective,_=self.decode(run,value)
        with self.assertRaises(PortValidationError) as caught:validate(effective,plan_schema(COORDINATION_PROFILE),'fleet_plan')
        d=caught.exception.diagnostic
        self.assertEqual(d['field_path'],'fleet_plan.worker_tasks/0')
        self.assertEqual(d['unexpected_fields'],['future_setting','unknown_executor'])
        self.assertIn('source_requirements',d['allowed_fields']);self.assertNotIn('shell',str(d))
        self.assertFalse(d['automatic_retry']);self.assertEqual(d['authority_effect'],'NONE')

    def test_error_order_is_schema_order_independent_of_provider_key_order(self):
        schema={'type':'object','properties':{'a':{'type':'object','properties':{}},'b':{'type':'object','properties':{}}}}
        for value in [{'b':{'extra':2},'a':{'extra':1}},{'a':{'extra':1},'b':{'extra':2}}]:
            with self.assertRaises(PortValidationError) as caught:validate(value,schema,'response')
            self.assertEqual(caught.exception.diagnostic['field_path'],'response.a')

    def test_receipt_cannot_erase_profile_selection(self):
        run,value=self.sample();raw,effective,receipt=self.decode(run,value);effective.pop('verification_profile')
        with self.assertRaises(ValueError):validate_plan_codec(json.dumps(value),run,effective,receipt,raw_plan=raw)

if __name__=='__main__':unittest.main()
