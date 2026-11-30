"""Delayed selection and exact capacity refusal regressions; no live providers."""
from copy import deepcopy
import unittest
import subprocess,shutil,json
from pathlib import Path
import test_problem_provider_availability_r16_9_46 as fixtures
from lion_studio.problem_provider_availability import local_context_capacity
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_prompt_view import local_generation_projection
from lion_studio.cognitive_prompt import prompt_data
import test_problem_model_view_r16_9_34 as views

class CapacityTests(unittest.TestCase):
    def test_exact_capacity_refusal_is_not_a_model_answer_and_never_replayed(self):
        f=fixtures.AvailabilityTests('runTest');self.addCleanup(f.doCleanups)
        helper=f.fixture()
        class Full(fixtures.fixtures.Models):
            def submit(self,run,call):
                self.calls.append(deepcopy(call));value=fixtures.refusal(run,call)
                value['reason']='RUNTIME_LOCAL_CONTEXT_EXHAUSTED: input=3762 context=4096; potrzeba co najmniej 512 tokenów odpowiedzi i 64 rezerwy'
                return value
        models=Full([]);service=ProblemSolving(helper.owner,models=models,background=False)
        run=service.prepare({'id':'r66-context','description':'Evaluate the selected artifact','coordinator':'LOCAL'})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        run=service.advance(run['id'])['run']
        self.assertEqual(run['defer']['reason'],'PROVIDER_CONTEXT_BLOCKED')
        self.assertEqual(run['model_calls'],1);self.assertEqual(run['source_effect'],'NONE')
        for _ in range(4):service.advance(run['id'])
        self.assertEqual(len(models.calls),1)
        call=models.calls[0];value=fixtures.refusal(run,call);value['reason']='RUNTIME_LOCAL_CONTEXT_EXHAUSTED: controlled'
        self.assertIsNotNone(local_context_capacity(run,call,value))
        for field,replacement in [('inference_attempt_count',1),('invocation_id','other'),('provider_response_observed',True)]:
            changed=deepcopy(value);changed['receipt'][field]=replacement
            self.assertIsNone(local_context_capacity(run,call,changed))

    def test_duplicate_decoder_view_removed_but_literal_goal_and_sources_unchanged(self):
        data=views.input_data();data['decision_port']={'core':{str(i):'string with exact value'*40 for i in range(12)}}
        original=deepcopy(data);grammar={'type':'object','properties':{'core':{'type':'object'}}}
        result=local_generation_projection(views.source(data),grammar)
        projected=prompt_data(result['message'])
        self.assertNotIn('decision_port',projected)
        self.assertEqual(projected['selected_source'],original['selected_source'])
        self.assertEqual(projected['goal'],original['goal']);self.assertEqual(data,original)
        self.assertEqual(grammar,{'type':'object','properties':{'core':{'type':'object'}}})

class PreparationTests(unittest.TestCase):
    def test_delayed_catalog_and_frozen_selection_navigation(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/manual_preparation_r66.cjs')],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report=json.loads(result.stdout)
        self.assertEqual(report['status'],'PASS')
        self.assertIn('delayed_catalog_has_visible_preparation_state',report['checks'])
