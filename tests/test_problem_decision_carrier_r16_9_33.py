"""Regressions from real mixed calls; no model solution is supplied here."""
from copy import deepcopy
import unittest

import test_problem_final_prompt_budget_r16_9_32 as budget_fixture
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_prompt_view as views
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots


class DecisionCarrierTests(unittest.TestCase):
    def start(self, extra=None):
        helper = budget_fixture.FinalPromptBudgetTests('runTest')
        result = helper.start(extra)
        self.addCleanup(helper.doCleanups)
        return result

    def plan(self, run, reviewed=False):
        work = [{'id': 'plan:'+'a'*32+':work:'+str(i), 'kind': 'IMPLEMENTATION',
            'description': 'Implement an existing interaction using the observed owner and event wiring.',
            'artifact_id': 'implementation', 'paths': ['component.js' if i else 'layout.css']}
            for i in range(3)]
        evidence = [{'id': 'plan:'+'a'*32+':evidence:'+str(i), 'kind': 'EVIDENCE',
            'description': 'Observe the requested interaction after construction in the actual host.',
            'artifact_id': 'implementation', 'depends_on': [row['id'] for row in work]}
            for i in range(3)]
        agenda.plan(run, {'obligations': work+evidence})
        if reviewed:
            pin = run['goal_agenda']['plan_digest']
            run['model_plan_reviews'] = {pin: {'plan_digest': pin, 'verdict': 'ACCEPT',
                'epistemic_class': 'INFER', 'authority_effect': 'NONE', 'execution_effect': 'NONE'}}

    def read(self, fixture, service, run):
        path = fixture.root/'component.js'
        path.write_text('const observedOwner = "preserve me";\n', encoding='utf-8')
        operation = {'capability': 'source.read', 'arguments': {'path': 'component.js'}}
        return kernel.observe(run, operation, service.tools.run(run, operation), observer='deterministic:source.read')

    def test_actual_saas_decision_has_literal_focus_ids_reason_and_typed_operation(self):
        _, service, models, run = self.start()
        call = service._prepare_call(run)
        data = prompt_data(call['prompt'])
        self.assertEqual(call['provider'], 'SAAS')
        self.assertEqual(data['decision_port']['focus*'], {'type':'string', 'enum':['root']})
        self.assertEqual(data['decision_protocol'],'BOUNDED_OPERATION_DECISION_V1')
        self.assertIn('reason*',data['decision_port'])
        self.assertNotIn('core*',data['decision_port'])
        self.assertEqual(set(data['decision_port']['operation*']), {'capability*', 'arguments*', 'role*'})
        self.assertLessEqual(call['transport_preflight']['characters'], 7000)
        self.assertEqual(models.calls, [])

    def test_display_projection_does_not_accept_prose_as_executable_focus(self):
        with self.assertRaisesRegex(ValueError, 'PORT_LENGTH.*focus'):
            kernel.decode({'focus': 'A paragraph naming the selected component. '*8,
                'core': {key:'unknown' for key in kernel.CORE_FIELDS},
                'hypothesis':'May hold', 'counter_hypothesis':'May not hold', 'falsifier':'Observe it',
                'operation': {'capability':'capability.discover', 'arguments':{}, 'role':'MODEL'}})

    def test_known_oversize_local_call_keeps_preferred_reasoning_location(self):
        literal = 'Complete indispensable operator data. '*230
        _, service, models, run = self.start({'literal': literal})
        run['reasoning_provider'] = 'SAAS'
        call = service._prepare_call(run)
        self.assertEqual(call['provider'], 'LOCAL')
        self.assertEqual(run['reasoning_provider'], 'SAAS')
        self.assertEqual(prompt_data(call['prompt'])['input_context']['operator_context']['literal'], literal)
        self.assertEqual(run['input_routing'][-1]['external_send_count'], 0)
        self.assertEqual(run['model_calls'], 1)
        self.assertEqual(models.calls, [])

    def test_post_plan_window_stays_saas_and_preserves_exact_selected_code(self):
        fixture, service, models, run = self.start()
        self.plan(run, reviewed=True)
        row = self.read(fixture, service, run)
        service._save(run)
        call = service._prepare_call(run)
        data = prompt_data(call['prompt'])
        self.assertEqual(call['provider'], 'SAAS')
        self.assertLessEqual(call['transport_preflight']['characters'], 7000)
        self.assertEqual(data['latest_tool_result']['result']['content'], row['result']['content'])
        self.assertEqual(data['input_context']['operator_context'], run['context']['operator_context'])
        self.assertEqual(data['goal'], run['goal'])
        self.assertEqual(pointer(roots(run), data['goal_agenda']['obligations_read']),
                         run['goal_agenda']['obligations'])
        self.assertEqual(run['source_effect'], 'NONE')
        self.assertEqual(models.calls, [])

    def test_large_plan_handoff_preserves_full_owner_scope_and_preference(self):
        _, service, models, run = self.start({'literal':'Complete indispensable operator data. '*230})
        self.plan(run)
        expected_ids = [row['id'] for row in run['goal_agenda']['obligations']]
        before = deepcopy(run['goal_agenda'])
        run['reasoning_provider'] = 'SAAS'
        call = service._prepare_call(run)
        data = prompt_data(call['prompt'])
        self.assertEqual(call['provider'], 'LOCAL')
        self.assertGreater(run['input_routing'][-1]['reason']['transport_preflight']['characters'], 7000)
        self.assertEqual(run['input_routing'][-1]['external_send_count'], 0)
        self.assertEqual(run['reasoning_provider'], 'SAAS')
        table = data['derived_plan']
        restored = [{key: value for key,value in zip(table['columns'], row) if value is not None}
                    for row in table['rows']]
        self.assertEqual(table['null_cells'], 'ABSENT_FIELDS;DO_NOT_COPY_AS_NULL_ARGUMENTS')
        self.assertEqual(table['owner_ids_read'],'/problem/goal_agenda/obligations')
        self.assertEqual(call['purpose'],'PLAN_REVIEW')
        self.assertEqual([row['description'] for row in restored], [row['description'] for row in before['obligations']])
        self.assertEqual(table['dependencies'],{str(i):[expected_ids.index(dep) for dep in row['depends_on']]
            for i,row in enumerate(before['obligations']) if row.get('depends_on')})
        self.assertEqual(call['plan_review_contract']['focus']['obligation_ids'], expected_ids)
        self.assertEqual(run['goal_agenda'], before)
        self.assertEqual(models.calls, [])

    def test_small_plan_review_has_complete_table_and_exact_control_binding(self):
        _, service, models, run = self.start()
        agenda.plan(run, {'obligations': [
            {'id':'build', 'kind':'IMPLEMENTATION', 'description':'Change one observed interaction.',
             'artifact_id':'implementation', 'paths':['component.js']},
            {'id':'proof', 'kind':'EVIDENCE', 'description':'Observe the changed interaction.',
             'artifact_id':'implementation', 'depends_on':['build']}]})
        call = service._prepare_call(run)
        data = prompt_data(call['prompt'])
        self.assertEqual(call['provider'], 'SAAS')
        self.assertLessEqual(call['transport_preflight']['characters'], 7000)
        self.assertEqual(call['plan_review_contract']['focus']['obligation_ids'], ['build','proof'])
        self.assertEqual(len(data['derived_plan']['rows']), 2)
        self.assertEqual(models.calls, [])

    def test_discovered_api_delivers_complete_compact_types(self):
        _, service, _, run = self.start()
        operation = {'capability':'capability.discover', 'arguments':{'id':'source.worker'}}
        result = service.tools.run(run, operation)
        kernel.observe(run, operation, result, observer='deterministic:capability.discover')
        before = deepcopy(run)
        delivered = views.selected_delivery(run)['result']['capabilities'][0]
        self.assertEqual(delivered['id'], 'source.worker')
        self.assertIn('sources*', delivered['input'])
        self.assertIn('task*', delivered['input'])
        self.assertEqual(run, before)

    def test_pure_delivery_and_packet_do_not_create_a_candidate_or_evidence(self):
        fixture, service, _, run = self.start()
        self.plan(run, reviewed=True)
        self.read(fixture, service, run)
        before = deepcopy(run)
        value = views.indexed_packet(run, {'goal':run['goal'], 'focus_ids':['root'],
            'reference_frame':{'criteria':run['criteria']}})
        self.assertEqual(run, before)
        self.assertEqual(value['latest_tool_result']['qualification'],
            'SELECTED_INPUT;METADATA_PROJECTED;NOT_ACCEPTANCE_PROOF')
        self.assertEqual(run['artifacts'], {})
        self.assertFalse(run['goal_verified'])


if __name__ == '__main__':
    unittest.main()
