"""A model plan dispatches distinct work without claiming acceptance."""
from copy import deepcopy
import unittest
import test_problem_discovered_worker_r16_9_41 as fixtures
from lion_studio import problem_declared_work as work, problem_kernel as kernel, problem_agenda as agenda


class DeclaredWorkTests(unittest.TestCase):
    def start(self):
        helper=fixtures.DiscoveredWorkerTests('runTest');self.addCleanup(helper.doCleanups)
        return helper.start()

    def test_two_declared_jobs_advance_to_distinct_bound_inputs_not_first_uuid(self):
        _,_,_,run,_=self.start();before=deepcopy(run)
        first=work.next_operation(run)
        self.assertEqual(first['arguments']['obligation_id'],'api-work')
        self.assertEqual(first['arguments']['task'],'Update the API')
        self.assertEqual(first['arguments']['sources'],[{'path':'api.py','selection':'CURRENT_FILE'}])
        self.assertEqual(run,before)
        operation=kernel.reserve_declared_work(run,first)
        kernel.settle(run,operation['id'],{'status':'PROPOSED'},observer='deterministic:worker_patch_binding')
        second=work.next_operation(run)
        self.assertEqual(second['arguments']['obligation_id'],'caller-work')
        self.assertEqual(second['arguments']['sources'],[{'path':'consumer.py','selection':'CURRENT_FILE'}])
        self.assertEqual(run['source_effect'],'NONE');self.assertFalse(run['goal_verified'])

    def test_failed_or_no_change_trial_is_not_automatically_replayed(self):
        for status in ('FAILED','NO_CHANGES_PROPOSED'):
            with self.subTest(status=status):
                _,_,_,run,_=self.start()
                for _ in range(2):
                    operation=kernel.reserve_declared_work(run,work.next_operation(run))
                    kernel.settle(run,operation['id'],{'status':status},observer='deterministic:worker_patch_binding')
                self.assertIsNone(work.next_operation(run))
                self.assertEqual(run['artifacts'],{});self.assertEqual(run['budget']['max_steps'],24)

    def test_reserved_work_waits_for_existing_call_and_never_grants_source_effect(self):
        _,service,models,run,_=self.start();service._save(run)
        state=service.advance(run['id'])['run']
        self.assertEqual(state['pending']['origin'],'BOUND_DECLARED_WORK_PROTOCOL')
        self.assertEqual(state['pending']['capability'],'source.worker')
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual(state['step'],1);self.assertEqual(state['artifacts'],{})
        self.assertIsNone(work.next_operation(state))

    def test_model_revision_needs_a_new_assessment_before_dispatch(self):
        _,_,_,run,_=self.start();proposal=work.next_operation(run)
        changed=deepcopy(run['goal_agenda']['obligations'][0]);changed['description']='A corrected scope'
        agenda.revise(run,{'reason':'A model correction','obligations':[changed]})
        self.assertIsNone(work.next_operation(run))
        with self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):kernel.reserve_declared_work(run,proposal)

    def test_manual_policy_and_unmet_dependencies_keep_coordinator_in_charge(self):
        _,_,_,run,_=self.start();run['work_dispatch_policy']=work.MANUAL
        self.assertIsNone(work.next_operation(run))
        run['work_dispatch_policy']=work.POLICY
        run['goal_agenda']['obligations'][0]['depends_on']=['proof']
        operation=work.next_operation(run)
        self.assertEqual(operation['arguments']['obligation_id'],'caller-work')

    def test_large_input_is_not_silently_selected_as_whole_file(self):
        fixture,service,_,run,_=self.start();(fixture.root/'api.py').write_text('x'*10001)
        op={'capability':'source.discover','arguments':{'path':''}}
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:source.discover')
        operation=work.next_operation(run)
        self.assertEqual(operation['capability'],'source.read')
        self.assertEqual(operation['arguments'],{'path':'api.py','limit':4000})


if __name__=='__main__':unittest.main()
