"""Actual HTTP/mission/source flow with controlled provider responses."""
from copy import deepcopy
import unittest

import test_worker_flow_r16_9_8 as harness
from lion_studio.store import ConflictError


class SourceInputFlowTests(unittest.TestCase):
    for method in ('setUp','base_setup','invoke','local','provider','start','read_until','worker_plan',
            'route_invocations','outline_until_stopped','wait_for','finish_jobs','launch','configure'):
        locals()[method] = getattr(harness.WorkerFlowR1698Tests, method)

    def full_inputs(self, identifier='pinned-full-inputs'):
        run = self.configure(identifier)
        path = 'core.py'; pin = next(p for p in run['source_pins'] if p['path'] == path)
        need = {'kind':'INPUT_FILE','path':path,'sha256':pin['sha256'],'reason':'Worker needs the entire pinned source.'}
        self.plan['needs'] = [deepcopy(need)]
        self.plan['worker_tasks'][0]['source_requirements'] = [deepcopy(need)]
        return run

    def test_full_pinned_input_plan_runs_worker_review_and_readback_once_without_replanning(self):
        run = self.full_inputs(); r = self.launch(run)
        self.assertEqual(r['state'], 'CHANGES_APPLIED', r.get('reason'))
        self.assertEqual(len(self.worker_requests), 1)
        self.assertEqual(self.worker_requests[0][0]['files'][0]['content'], self.before['core.py'])
        self.assertEqual((self.root/'core.py').read_text(), '# unit-final\n'+self.before['core.py'])
        self.assertEqual(r['plan_proposal'], self.plan)
        self.assertFalse(r['plan_requirements']['before_worker'])
        self.assertEqual(r['plan_requirements']['available_inputs'][0]['proof']['model_read'], 'NOT_ASSERTED')
        self.assertEqual(r['source_pins'], run['source_pins'])
        count = len(self.http_model_calls)
        for _ in range(3): self.service.observe(r['id'])
        self.assertEqual(len(self.http_model_calls), count)

    def test_contract_removal_or_mutation_cannot_fall_back_to_historical_execution(self):
        run = self.full_inputs('pinned-contract-tamper')
        for remove in (False, True):
            modified = deepcopy(run)
            if remove: modified.pop('source_input_contract')
            else: modified['source_input_contract']['max_selected_files'] = 999
            with self.subTest(remove=remove), self.assertRaises(ConflictError): self.service._current(modified)
        self.assertEqual(self.http_model_calls, [])

    def test_saved_worker_continuation_retains_source_availability_without_replanning(self):
        from lion_studio.development_worker_continuation import prepare
        from lion_studio.store import digest
        run = self.full_inputs('source-input-parent'); self.actions = ['TRUNCATED','TRUNCATED','FINAL']
        parent = self.launch(run)
        self.assertEqual(parent['state'], 'NEEDS_CAPABILITY', parent.get('reason'))
        record = self.service._load(parent['id'])
        child = prepare(self.service.fleet, {'id':'source-input-child','parent_id':parent['id'],
            'expected_parent_revision':record['revision'],'expected_parent_digest':record['digest'],
            'expected_tasks_digest':digest(record['payload']['tasks'])})['run']
        self.assertEqual(child['source_input_contract'], parent['source_input_contract'])
        self.assertEqual(len(self.worker_requests), 2)
        self.start(child)
        result = self.read_until(child['id'], {'CHANGES_APPLIED','WORKER_FAILED','REJECTED','NEEDS_SOURCE','NEEDS_CAPABILITY'})
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(len(self.worker_requests), 3)
        self.assertEqual(self.service._load(parent['id']), record)

    def test_captured_full_source_request_reports_worker_capacity_instead_of_missing_source(self):
        import test_manipulator_flow_r16_9_14 as component
        import test_source_resolution_r16_9_15 as captured
        from lion_studio.development_coordination import classify_plan_needs
        from lion_studio.development_fleet import WorkerPlanInputError
        from lion_studio.development_worker import intent_digest
        run = component.ManipulatorMissionFlowTests.prepare_component(self, 'actual-input-capacity')
        plan = deepcopy(captured.incident()['result'])
        for task in plan['worker_tasks']:
            task['order'].update(request_id=run['id'], intent_digest=intent_digest(run))
        self.assertEqual(classify_plan_needs(run, plan), {})
        with self.assertRaises(WorkerPlanInputError) as caught:
            self.service.fleet.validate_plan(run, plan)
        self.assertEqual(caught.exception.detail['reason'], 'FLEET_WORKER_INPUT_BUDGET')
        self.assertTrue(caught.exception.detail['metrics']['characters'] > caught.exception.detail['metrics']['limit_characters'])
        self.assertEqual(self.http_model_calls, [])


if __name__ == '__main__': unittest.main()
