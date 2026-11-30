"""The declared correction profile is a phase choice, never a retry fallback."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import test_fleet_r16_7 as fixture
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_fleet import FleetWorkflow,REPAIR_POLICY,ROUND_LIMIT,REVIEW_SCHEMA,plan_schema
from lion_studio.development_worker import invoke_worker
from lion_studio.store import digest


class RevisionEffortTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for

    def prepared(self):
        run=fixture.FleetTests.ready(self)
        spec=self.owner.plan_factory(run['planning_data'])['worker_tasks'][0]
        return run,spec,run['source_baseline']

    def test_prepared_phase_profile_is_visible_in_planning_and_bound_to_lpcl_criteria(self):
        run,_,_=self.prepared()
        expected={'max_output_tokens':4096,'reasoning_effort':'medium','revision_reasoning_effort':'low',
            'response_format':'json_object','output_contract':'OWNER_BOUND_PATCH_V2',
            'instruction_profile':'SOURCE_WORKER_V2','capacity_policy':'EXACT_LLAMA_CHAT_TOKENIZER_V1'}
        self.assertEqual(run['local_inference_contract'],expected)
        self.assertEqual(run['planning_data']['local_inference_contract'],expected)
        self.assertEqual(prompt_data(run['prompt_preview'])['local_inference_contract'],expected)
        criteria={'plan':plan_schema(run.get('coordination_profile')),'coordination_profile':run['coordination_profile'],
            'planning_strategy':run['planning_strategy'],'input_contract':run['worker_input_contract'],
            'capabilities':run['execution_capabilities'],'review':REVIEW_SCHEMA,'budget':run['budget'],'fleet':run['logical_fleet'],
            'repair_policy':REPAIR_POLICY,'round_limit':ROUND_LIMIT,
            'behavior_contract':run['planning_data'].get('trusted_behavior_contract'),'local_inference_contract':expected}
        self.assertEqual(run['program']['binding']['criteria_digest'],digest(criteria))
        self.assertIn('criteria-sha256:'+digest(criteria),run['program']['canonical_source'])
        changed=deepcopy(criteria);del changed['local_inference_contract']['revision_reasoning_effort']
        self.assertNotEqual(digest(changed),run['program']['binding']['criteria_digest'])

    def test_only_declared_second_round_feedback_uses_low_without_changing_other_budgets(self):
        run,spec,files=self.prepared()
        initial,_=FleetWorkflow.child_order(run,spec,files)
        run.update(candidate_round=2,repair_feedback={'policy':REPAIR_POLICY})
        revision,_=FleetWorkflow.child_order(run,spec,files)
        self.assertEqual(initial['model_reasoning_effort'],'medium')
        self.assertEqual(revision['model_reasoning_effort'],'low')
        self.assertEqual(initial['model_output_tokens'],4096)
        self.assertEqual(revision['model_output_tokens'],4096)
        self.assertEqual(initial['worker_seconds'],revision['worker_seconds'])
        self.assertEqual(run['round_limit'],2)
        self.assertEqual(run['budget']['max_attempts'],1)

    def test_low_is_not_inferred_from_a_round_number_or_unbound_feedback(self):
        original,spec,files=self.prepared()
        variants=[{'candidate_round':2}, {'candidate_round':1,'repair_feedback':{'policy':REPAIR_POLICY}},
            {'candidate_round':2,'repair_feedback':{'policy':'FINITE_REVIEW_REPAIR_V1'}}]
        for changes in variants:
            run=deepcopy(original);run.update(changes)
            with self.subTest(changes=changes):
                child,_=FleetWorkflow.child_order(run,spec,files)
                self.assertEqual(child['model_reasoning_effort'],'medium')
        run=deepcopy(original);run.update(candidate_round=2,repair_feedback={'policy':REPAIR_POLICY})
        del run['local_inference_contract']['revision_reasoning_effort']
        child,_=FleetWorkflow.child_order(run,spec,files)
        self.assertEqual(child['model_reasoning_effort'],'medium')
        run['local_inference_contract']['revision_reasoning_effort']='high'
        with self.assertRaisesRegex(ValueError,'FLEET_REVISION_REASONING_CONTRACT'):
            FleetWorkflow.child_order(run,spec,files)

    def test_failed_correction_does_not_retry_or_fall_back_and_v1_remains_unchanged(self):
        run,spec,files=self.prepared();run.update(candidate_round=2,repair_feedback={'policy':REPAIR_POLICY})
        revision,order=FleetWorkflow.child_order(run,spec,files)
        calls=[]
        def dispatch(operation,args):
            calls.append((operation,args))
            return {'result':{'status':'NO_FINAL_TEXT','finish_reason':'length'}}
        with patch('lion_studio.development_worker.worker_prompt',return_value='bounded LPCL'):
            with self.assertRaisesRegex(ValueError,'DEVELOPMENT_LOCAL_NO_FINAL_TEXT'):
                invoke_worker(dispatch,None,revision,order)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][1]['reasoning_effort'],'low')
        self.assertEqual(calls[0][1]['max_tokens'],4096)
        run['repair_policy']='FINITE_REVIEW_REPAIR_V1'
        legacy,order=FleetWorkflow.child_order(run,spec,files)
        self.assertNotIn('model_reasoning_effort',legacy)
        self.assertNotIn('model_output_tokens',legacy)
        calls.clear()
        with patch('lion_studio.development_worker.worker_prompt',return_value='bounded legacy prompt'):
            with self.assertRaisesRegex(ValueError,'DEVELOPMENT_LOCAL_NO_FINAL_TEXT'):
                invoke_worker(dispatch,None,legacy,order)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][1]['max_tokens'],2048)
        self.assertNotIn('reasoning_effort',calls[0][1])


if __name__=='__main__':unittest.main()
