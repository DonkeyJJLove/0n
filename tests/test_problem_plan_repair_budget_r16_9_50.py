"""Actual eight-row repair lost meanings to indexes although its metadata can fit."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from lion_studio import problem_agenda as agenda, problem_generation as gen
from lion_studio import problem_plan_revision as revision, problem_context
from lion_studio import problem_kernel as kernel
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.problem_solving import ProblemSolving, saas_preflight
from lion_studio.problem_semantics import build
from lion_studio.store import digest


class PlanRepairBudgetTests(unittest.TestCase):
    def fixture(self,large=False):
        import test_problem_loop_r16_9_24 as f
        actual=json.loads((Path(__file__).parent/'fixtures/problem_plan_repair_input_i41.json').read_text(encoding='utf-8'))
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        h.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:{
            **deepcopy(actual['context']['subject']),'sources':deepcopy(actual['context']['source_index'])})
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        operator=deepcopy(actual['context']['operator_context'])
        if large:operator['selected_note']='Literal operator note.\n'*3
        state=service.prepare({'id':'repair-budget-counterexample','description':actual['goal'],
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'ref':actual['context']['selection'],'context':operator,
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        # Controlled past input, used only to measure representation. No file
        # read, source proposal, future plan verdict or model answer is seeded.
        rows=deepcopy(actual['obligations'])
        if large:
            for row in rows:row['description']=(row['description']+' Exact retained future requirement. ')*3
        agenda.plan(state,{'obligations':rows})
        supplied={'plan_review_focus':{'source_artifact_id':'implementation',
            'obligation_ids':[r['id'] for r in rows],'plan_digest':state['goal_agenda']['plan_digest']},
            'previous_assessment':deepcopy(actual['previous_assessment'])}
        return service,models,state,supplied,actual

    def wire(self,state,data,instruction):
        prompt,contract=cognitive_prompt(instruction,data,mission_id=state['program']['mission_id'],
            call_id='tiger-'+'1'*40,provider='SAAS',recipient_kind='LOGICAL_DRONE',
            recipient_id='role:'+digest('Projektant korekty planu')[:24],operator_goal=state['goal'])
        return saas_preflight(state,{'id':'tiger-'+'1'*40,'purpose':'PLAN_REPAIR','role':'Projektant korekty planu',
            'prompt':prompt,'context_digest':digest({'data':data,'contract':contract})})

    def test_actual_full_plan_now_fits_without_indexing_its_meanings_or_changing_literal_input(self):
        _,models,state,supplied,actual=self.fixture();before=deepcopy(state)
        self.assertGreater(actual['full_wire_characters'],7000)
        self.assertNotIn('description',actual['actual_repair_packet']['plan']['columns'])
        full=revision.packet(state,supplied,revision.bind(state),'SAAS',0)
        compact=revision.packet(state,supplied,revision.bind(state),'SAAS',8)
        self.assertLessEqual(self.wire(state,compact,revision.COMPACT_GENERATION_INSTRUCTION)['characters'],7000)
        for key in ('goal','frozen_criteria','previous_assessment','source_artifact_id'):
            self.assertEqual(compact[key],full[key])
        self.assertEqual(compact['plan']['columns'],full['plan']['columns'])
        self.assertEqual(compact['plan']['rows'],full['plan']['rows'])
        self.assertEqual(compact['input_context']['operator_context'],actual['context']['operator_context'])
        self.assertIn('description',compact['plan']['columns']);self.assertIn('paths',compact['plan']['columns'])
        self.assertEqual(state,before);self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_actual_call_admits_complete_packet_and_retains_exact_owner_binding_with_one_call(self):
        service,models,state,supplied,_=self.fixture();before=deepcopy(state)
        call=service._new_call(state,purpose='PLAN_REPAIR',provider='SAAS',role='Projektant korekty planu',
            instruction='',data=supplied)
        self.assertNotIn('admission_failure',call)
        value=prompt_data(call['prompt'])
        self.assertIn('description',value['plan']['columns']);self.assertIn('paths',value['plan']['columns'])
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(call['plan_revision_contract']['agenda_digest'],digest(state['goal_agenda']))
        self.assertEqual(len(state['calls'])-len(before['calls']),1)
        self.assertEqual(state['model_calls']-before['model_calls'],1)
        self.assertEqual(state['goal_agenda'],before['goal_agenda'])
        self.assertFalse(any(r['operation']['capability']=='cognitive_input_admission' for r in state['observations']))
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_oversized_complete_plan_uses_one_finite_indexed_fallback_and_keeps_selected_read_literal(self):
        service,models,state,supplied,_=self.fixture(large=True)
        op={'capability':'context.read','arguments':{'pointer':'/input_context/operator_context/selected_note','limit':1000}}
        result=problem_context.read(state,op['arguments']);kernel.observe(state,op,result,observer='deterministic:context.read')
        state['semantic_cloud']=build(state)
        full=revision.packet(state,supplied,revision.bind(state),'SAAS',8)
        self.assertGreater(self.wire(state,full,revision.COMPACT_GENERATION_INSTRUCTION)['characters'],7000)
        before=deepcopy(state)
        call=service._new_call(state,purpose='PLAN_REPAIR',provider='SAAS',role='Projektant korekty planu',
            instruction='',data=supplied)
        self.assertNotIn('admission_failure',call);value=prompt_data(call['prompt'])
        self.assertEqual(value['plan']['row_meanings_read'],'/problem/goal_agenda/obligations')
        self.assertNotIn('description',value['plan']['columns'])
        self.assertEqual(value['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(value['latest_tool_result']['result']['value'],result['value'])
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(len(state['calls'])-len(before['calls']),1)
        self.assertEqual(state['model_calls']-before['model_calls'],1)
        self.assertEqual(state['goal_agenda'],before['goal_agenda']);self.assertEqual(models.calls,[])

    def test_local_and_legacy_projection_keep_their_existing_carriers(self):
        _,models,state,supplied,_=self.fixture();binding=revision.bind(state)
        for provider in ('LOCAL','SAAS'):
            full=revision.packet(state,supplied,binding,provider,0)
            self.assertIn('description',full['plan']['columns'])
        state.pop('coordination_policy')
        legacy=revision.packet(state,supplied,revision.bind(state),'SAAS',8)
        self.assertNotIn('description',legacy['plan']['columns'])
        self.assertIn('MEANINGS_AND_PATHS_INDEXED',legacy['plan']['qualification'])
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
