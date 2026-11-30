"""The real 7071/7000 refusal: full DATA meaning, no source-role duplication."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio import problem_agenda as agenda,problem_generation as gen
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build
from lion_studio.problem_solving import ProblemSolving,saas_preflight


class DataBudgetTests(unittest.TestCase):
    def test_actual_refused_input_fits_without_shortening_any_selected_meaning_or_changing_its_authority(self):
        historical=json.loads((Path(__file__).parent/'fixtures/problem_data_design_budget_i36.json').read_text(encoding='utf-8'))
        previous=historical['data']
        keys=('goal','frozen_criteria','candidate','deterministic_observations','obligations',
            'data_verification_focus','focus_ids','finish_artifact_ids','allowed_action_ids')
        data={key:deepcopy(previous[key]) for key in keys}
        instruction=json.loads(next(line.split('=',1)[1] for line in historical['lpcl_prompt'].splitlines()
            if line.startswith('COGNITIVE_TASK=')))
        import test_problem_loop_r16_9_24 as f
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'actual-data-budget-counterexample','description':data['goal'],
            'coordination_policy':gen.POLICY,'acceptance_policy':agenda.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','criteria':data['frozen_criteria']})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        artifact=data['candidate'];evidence=data['obligations'][0]
        agenda.plan(state,{'obligations':[
            {'id':'producer','kind':'IMPLEMENTATION','artifact_id':artifact['id'],'description':'Retain the requested DATA result'},
            {'id':evidence['id'],'kind':'EVIDENCE','artifact_id':artifact['id'],'description':evidence['description']}]})
        service.tools.run(state,{'capability':'artifact.propose','arguments':artifact})
        state['semantic_cloud']=build(state);before=deepcopy(state);input_before=deepcopy(data)
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Projektant sprawdzeń danych',
            instruction=instruction,data=data,max_tokens=3072)
        self.assertNotIn('admission_failure',call)
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        supplied=prompt_data(call['prompt'])
        for key in keys:self.assertEqual(supplied[key],input_before[key])
        self.assertIn('goal.revise',supplied['interfaces'])
        self.assertNotIn('construction',supplied.get('capability_registration',{}))
        self.assertEqual(call['data_design_contract']['focus'],data['data_verification_focus'])
        self.assertEqual(set(call['role_contract']['allowed_capabilities']),set(data['allowed_action_ids']))
        self.assertEqual(state['budget'],before['budget']);self.assertEqual(models.calls,[])
        self.assertEqual(state['artifacts'],before['artifacts']);self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual(data,input_before);self.assertFalse(agenda.closure(state)['ready'])


if __name__=='__main__':unittest.main()
