"""Actual UI-shaped input must fit final SaaS admission without changing the provider.

Only prompt construction is exercised. No model answer, execution decision,
external request or artifact content is seeded by this regression.
"""
from copy import deepcopy
from types import SimpleNamespace
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio.problem_solving import ProblemSolving, saas_preflight
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest


class FinalPromptBudgetTests(unittest.TestCase):
    def start(self, extra_context=None):
        fixture=fixtures.ProblemLoopTests('runTest')
        fixture.setUp();self.addCleanup(fixture.doCleanups)
        rows=[{'path':'src/lion_studio/web/'+name,'sha256':'a'*64,'bytes':12000}
              for name in ('scene-controls.js','scene-controls.css','renderer.js')]
        core={'identity':'ui:scene.controls','name':'Manipulator sceny','kind':'UI_COMPONENT',
              'function':'Manipulator sceny','boundary':'SECTION',
              'composition':{'parent_component_id':'ui:studio.scene'},
              'inputs':['Kontekst projektu i jawne działanie operatora'],
              'outputs':['Stan widoku lub żądanie do właściwego kontraktu']}
        fixture.owner.model=SimpleNamespace(fresh_subject=lambda ref,ctx:{
            'sources':deepcopy(rows),'core':deepcopy(core)})
        models=fixtures.Models([])
        service=ProblemSolving(fixture.owner,models=models,background=False)
        context={'instance_ref':'ui-instance:r31-production-manipulator-'+'f'*32,
                 'project_id':'qa-project:r31-production-manipulator-'+'d'*32,
                 'project_revision':1,'selection_semantics':'POINTED_OBJECT',
                 'session_id':'ui-session:'+'e'*36,**(extra_context or {})}
        run=service.prepare({
            'id':'r31-autonomous-production-manipulator-'+'c'*12,
            'description':'Manipulator ma być szerszy, kompaktowy, ma mieć możliwość minimalizacji do paska i powiększania, ma też mieć możliwość przemieszczania.',
            'ref':'ui:scene.controls','context':context,'criteria':[],
            'coordinator':'SAAS','review_provider':'SAAS',
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'budget':{'max_steps':24,'max_model_calls':64}})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        return fixture,service,models,run

    def test_real_three_file_ui_context_stays_on_selected_saas_provider(self):
        fixture,service,models,run=self.start()
        call=service._prepare_call(run)
        self.assertEqual(call['provider'],'SAAS')
        actual=saas_preflight(run,call)
        self.assertLessEqual(actual['characters'],actual['limit'])
        self.assertEqual(actual,call['transport_preflight'])
        self.assertEqual(actual['characters'],run['reasoning_input_projection']['compiled_characters'])
        data=prompt_data(call['prompt'])
        self.assertEqual(data['goal'],run['goal'])
        self.assertEqual(data['input_context']['operator_context'],run['context']['operator_context'])
        self.assertEqual(data['input_context']['selected_subject']['composition'],
                         {'parent_component_id':'ui:studio.scene'})
        self.assertEqual(data['capability_registration']['phase'],'INITIAL_PLAN_REQUIRED')
        self.assertTrue(data['capability_registration']['construction']['registered'])
        self.assertEqual(data['capability_registration']['construction']['current_admission'],'PLAN_REQUIRED')
        self.assertNotIn('source.worker',data['allowed_action_ids'])
        self.assertEqual(models.calls,[])
        self.assertEqual(run.get('input_routing',[]),[])
        self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual(run['budget']['max_steps'],24)

    def test_pure_final_projection_keeps_input_and_owner_state_unchanged(self):
        _,service,models,run=self.start()
        supplied={'goal':run['goal'],'focus_ids':['root']}
        state_before=deepcopy(run);data_before=deepcopy(supplied)
        instruction,data,binding=service._cognitive_input(
            run,purpose='REASON',provider='SAAS',instruction='Choose one action.',
            data=supplied,representation_level=7)
        self.assertEqual(run,state_before);self.assertEqual(supplied,data_before)
        self.assertEqual(data['goal'],run['goal'])
        self.assertEqual(data['initial_plan_binding_digest'],binding['binding_digest'])
        registration=data['capability_registration']
        self.assertEqual(registration['registered_catalog'],
                         {'capability':'capability.discover','arguments':{}})
        self.assertEqual(registration['contracts'],{'capability':'capability.discover','argument':'id'})
        self.assertIn('goal.plan',registration['current_role_allowed_ids'])
        self.assertEqual(models.calls,[])

    def test_oversized_literal_context_is_retained_in_known_zero_send_handoff(self):
        literal='Operator supplied indispensable data. '*220
        _,service,models,run=self.start({'literal':literal})
        call=service._prepare_call(run)
        self.assertEqual(call['provider'],'LOCAL')
        data=prompt_data(call['prompt'])
        self.assertEqual(data['input_context']['operator_context']['literal'],literal)
        self.assertEqual(data['goal'],run['goal'])
        self.assertEqual(run['input_routing'][-1]['external_send_count'],0)
        self.assertEqual(models.calls,[])


if __name__=='__main__':unittest.main()

