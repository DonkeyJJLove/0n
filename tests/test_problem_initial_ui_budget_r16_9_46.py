"""Real UI input shape at the last pure SaaS representation boundary."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio.problem_solving import ProblemSolving, saas_preflight
from lion_studio.cognitive_prompt import prompt_data


class InitialUiBudgetTests(unittest.TestCase):
    def test_complete_ui_shape_fits_without_local_fallback_or_cut_operator_input(self):
        f=fixtures.ProblemLoopTests('runTest');f.setUp();self.addCleanup(f.doCleanups)
        supplied=json.loads((Path(__file__).parent/'fixtures/problem_initial_ui_context_r16_9_46.json').read_bytes())
        f.owner.model=SimpleNamespace(fresh_subject=lambda ref,ctx:{
            'sources':deepcopy(supplied['sources']),'core':deepcopy(supplied['core'])})
        models=fixtures.Models([]);service=ProblemSolving(f.owner,models=models,background=False)
        context={'instance_ref':'ui-instance:'+'d'*32,'project_id':'self-workspace:'+'4'*32,
            'project_revision':1,'selection_semantics':'POINTED_OBJECT','session_id':'ui-session:'+'2'*36}
        run=service.prepare({'id':'ui-initial-shape-'+'a'*32,
            'description':'Chciałbym aby manipulator był 2x szerszy, dawał się przesuwać, minimalizować i maksymalizować. ',
            'ref':'ui:scene.controls','context':context,'criteria':[],
            'coordinator':'SAAS','review_provider':'AUTO','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'budget':{'max_steps':24,'max_model_calls':64}})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        call=service._prepare_call(run)
        self.assertEqual(call['provider'],'SAAS')
        observed=saas_preflight(run,call)
        self.assertLessEqual(observed['characters'],7000)
        self.assertEqual(call['transport_preflight'],observed)
        data=prompt_data(call['prompt'])
        self.assertEqual(data['goal'],run['goal'])
        self.assertEqual(data['input_context']['operator_context'],context)
        self.assertEqual(data['input_context']['selected_subject']['composition'],supplied['core']['composition'])
        self.assertIn('goal.plan',data['interfaces'])
        self.assertIn('goal.plan',data['capability_registration']['current_role_allowed_ids'])
        self.assertEqual(run.get('input_routing',[]),[])
        self.assertEqual(models.calls,[])
        self.assertEqual(run['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
