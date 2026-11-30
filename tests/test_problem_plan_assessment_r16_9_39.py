"""Typed plan assessment, reproduced from the actual R38 refusal.

Fixture decisions test protocol, not autonomous model quality. Real plan rows
are input only; no implementation, verdict or worker patch is preselected.
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import test_problem_final_prompt_budget_r16_9_32 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_plan_review as review
from lion_studio.cognitive_prompt import prompt_data


class PlanAssessmentTests(unittest.TestCase):
    def start(self, extra=None):
        helper=fixtures.FinalPromptBudgetTests('runTest');self.addCleanup(helper.doCleanups)
        fixture,service,models,run=helper.start(extra)
        rows=json.loads((Path(__file__).parent/'fixtures/plan_semantics_r16_9_39.json').read_text(encoding='utf-8'))
        agenda.plan(run,{'obligations':rows})
        return fixture,service,models,run

    def test_actual_r38_plan_fits_exact_canonical_transport_without_missing_meanings(self):
        _,service,models,run=self.start();before=deepcopy(run)
        call=service._prepare_call(run);value=prompt_data(call['prompt'])
        self.assertEqual((call['provider'],call['purpose']),('SAAS','PLAN_REVIEW'))
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        table=value['derived_plan'];description=table['columns'].index('description')
        self.assertEqual([row[description] for row in table['rows']],
            [row['description'] for row in before['goal_agenda']['obligations']])
        self.assertEqual(value['input_context']['operator_context'],before['context']['operator_context'])
        self.assertEqual(value['goal'],before['goal']);self.assertEqual(value['frozen_criteria'],before['criteria'])
        self.assertNotIn('decision_port',value);self.assertNotIn('interfaces',value)
        self.assertEqual(run['goal_agenda'],before['goal_agenda']);self.assertEqual(models.calls,[])
        self.assertEqual(run['source_effect'],'NONE')

    def test_assessment_uses_normal_owner_cursor_and_stays_infer_only(self):
        _,service,models,run=self.start();call=service._prepare_call(run)
        models.proposals=[{'verdict':'ACCEPT','assessment':'The planned observations cover the stated future outcomes.'}]
        service._save(run)
        value=service.advance(run['id'])['run']
        self.assertEqual(value['pending']['capability'],'goal.inspect')
        self.assertEqual(value['pending']['arguments']['plan_digest'],run['goal_agenda']['plan_digest'])
        self.assertNotIn('verdict',value.get('model_plan_reviews',{}))
        self.assertFalse(value['goal_verified']);self.assertEqual(value['source_effect'],'NONE')
        self.assertEqual(value['artifacts'],{})
        value=service.advance(run['id'])['run']
        observation=value['observations'][-1]
        self.assertEqual(observation['epistemic_class'],'INFER')
        self.assertEqual(observation['result']['status'],'MODEL_ASSESSMENT_RETAINED')
        self.assertEqual(observation['result']['authority_effect'],'NONE')
        self.assertFalse(value['goal_agenda_view']['declared_outcome_verified'])
        self.assertEqual(len(models.calls),1)

    def test_read_alternative_cannot_reserve_construction(self):
        _,service,_,run=self.start();call=service._prepare_call(run)
        operation,receipt=review.compile_response(run,call,json.dumps({'read':{'pointer':'/problem/goal_agenda'}}))
        self.assertEqual(operation['capability'],'context.read')
        bound=kernel.reserve_plan_assessment(run,operation,call['id'])
        self.assertEqual(bound['origin'],'BOUND_PLAN_ASSESSMENT_PROTOCOL')
        self.assertEqual(receipt['authority_effect'],'NONE');self.assertEqual(run['artifacts'],{})

    def test_exact_plan_binding_rejects_stale_and_duplicate_compilation(self):
        _,service,_,run=self.start();call=service._prepare_call(run)
        answer=json.dumps({'verdict':'ACCEPT','assessment':'Coverage is consistent.'})
        stale=deepcopy(run);stale['goal_agenda']['obligations'][0]['description']='Changed meaning'
        with self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):review.compile_response(stale,call,answer)
        call['plan_assessment_compilation']={'operation_id':'already-reserved'}
        with self.assertRaisesRegex(ValueError,'ALREADY_COMPILED'):review.compile_response(run,call,answer)

    def test_unknown_fields_verdict_duplicate_keys_and_writes_are_rejected(self):
        _,service,_,run=self.start();call=service._prepare_call(run)
        negatives=[{'verdict':'PASS','assessment':'No proof'},
            {'verdict':'ACCEPT','assessment':'Claim','operation':{'capability':'source.edit'}},
            {'read':{'pointer':'/problem','capability':'source.edit'}},
            {'verdict':'ACCEPT','assessment':' '}, {'read':{'pointer':'/problem','offset':True}}]
        for answer in negatives:
            with self.subTest(answer=answer),self.assertRaises(ValueError):
                review.compile_response(run,call,json.dumps(answer))
        with self.assertRaisesRegex(ValueError,'DUPLICATE_KEY'):
            review.compile_response(run,call,'{"verdict":"ACCEPT","verdict":"REVISE","assessment":"x"}')
        self.assertIsNone(run['pending']);self.assertEqual(run['source_effect'],'NONE')

    def test_oversized_literal_context_handoff_retains_all_inputs_and_small_role(self):
        literal='Complete indispensable operator input. '*230
        _,service,models,run=self.start({'literal':literal});call=service._prepare_call(run)
        value=prompt_data(call['prompt'])
        self.assertEqual((call['provider'],call['purpose']),('LOCAL','PLAN_REVIEW'))
        self.assertEqual(run['input_routing'][-1]['external_send_count'],0)
        self.assertEqual(value['input_context']['operator_context']['literal'],literal)
        self.assertEqual(call['plan_review_contract']['focus']['obligation_ids'][0],run['goal_agenda']['obligations'][0]['id'])
        table=value['derived_plan']
        self.assertEqual(table['rows'][0][table['columns'].index('description')],run['goal_agenda']['obligations'][0]['description'])
        self.assertNotIn('decision_port',value);self.assertEqual(models.calls,[])
        self.assertEqual(run['budget']['max_steps'],24);self.assertEqual(run['budget']['max_model_calls'],64)

    def test_runtime_uses_plan_role_and_same_trusted_grammar_for_measurement_and_generation(self):
        import test_local_model_invocations_r16_9_2 as invocations
        fixture=invocations.LocalModelInvocationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.context_tokens=8192
        fixture.response['choices']=[{'message':{'content':json.dumps({'verdict':'REVISE','assessment':'A required future output is missing.'})},'finish_reason':'stop'}]
        result=fixture.bridge.invoke_model({**fixture.arguments('plan-review-profile'),
            'instruction_profile':'TIGER_PLAN_REVIEW_V1','reasoning_effort':'adaptive'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=fixture.generations()[0][2];measured=next(data for method,path,data in fixture.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],review.schema())
        self.assertEqual(sent['messages'][0]['content'],review.SYSTEM)
        self.assertIn('future',sent['messages'][0]['content'])


if __name__=='__main__':unittest.main()
