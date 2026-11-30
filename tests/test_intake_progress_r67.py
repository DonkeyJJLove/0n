"""Source acquisition, lossless context indexing and owner stage boundaries."""
from copy import deepcopy
import unittest
from lion_studio import problem_kernel as kernel,problem_intake
from lion_studio.problem_prompt_view import local_generation_projection
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_tools import action_response_schema
from lion_studio.problem_reconnaissance import constrain_read_grammar
import test_problem_generation_control_r16_9_50 as fixtures
import test_problem_model_view_r16_9_34 as views

class IntakeProgressTests(unittest.TestCase):
    def fixture(self):
        f=fixtures.GenerationControlTests('runTest');self.addCleanup(f.doCleanups)
        h,state=f.intake_state();return f,h,state

    def test_acquisition_role_cannot_enumerate_construction_catalog_or_emit_a_plan(self):
        f,h,state=self.fixture();before=deepcopy(state);data=f.intake_packet(state)
        self.assertEqual(state,before)
        self.assertNotIn('capability.discover',data['allowed_action_ids'])
        self.assertNotIn('goal.plan',data['allowed_action_ids'])
        self.assertNotIn('initial_plan_binding',data)
        self.assertEqual(data['read_page_limit'],1500)
        grammar=constrain_read_grammar(action_response_schema(allowed_ids=data['allowed_action_ids'],strict_carrier=True),data)
        ids=[row['properties']['capability']['enum'][0]for row in grammar['properties']['operation']['oneOf']]
        self.assertIn('source.read',ids);self.assertIn('source.search',ids);self.assertNotIn('problem.defer',ids)
        self.assertNotIn('source.worker',ids);self.assertNotIn('capability.discover',ids)

    def test_one_actual_current_page_restores_future_planning_but_not_completion(self):
        f,h,state=self.fixture();h.page(state,'component.js','const actual = 1;\n'*200,{'limit':1500})
        raw=state['observations'].pop();kernel.observe(state,raw['operation'],raw['result'],observer='deterministic:source.read')
        data=f.intake_packet(state)
        self.assertIn('goal.plan',data['allowed_action_ids']);self.assertIn('initial_plan_binding',data)
        self.assertEqual(data['latest_tool_result']['result']['content'],raw['result']['content'])
        self.assertEqual(state['source_effect'],'NONE')

    def test_automatic_policy_is_explicitly_unread_index_while_selected_page_survives(self):
        data=views.input_data();rules=['Preserve exact ownership and evidence semantics']
        data['input_context']['read']='/input_context'
        data['input_context']['construction_contract']={'rules':rules,'source_pin':{'sha256':'a'*64},'modules':{str(i):'src/owner/'+str(i)+'.py'for i in range(50)}}
        before=deepcopy(data);result=local_generation_projection(views.source(data),{'type':'object'})
        projected=prompt_data(result['message']);contract=projected['input_context']['construction_contract']
        self.assertEqual(contract['read'],'/input_context/construction_contract')
        self.assertIn('INDEX_ONLY',contract['delivery'])
        self.assertNotIn('rules',contract)
        from lion_studio.store import digest
        self.assertEqual(contract['digest'],digest(before['input_context']['construction_contract']))
        self.assertEqual(contract['source_pin'],before['input_context']['construction_contract']['source_pin'])
        self.assertEqual(projected['selected_source'],before['selected_source']);self.assertEqual(data,before)
