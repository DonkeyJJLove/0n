"""Bounded acquisition for declared large inputs is input, never proof."""
import unittest
import test_problem_declared_work_r16_9_42 as fixtures
from lion_studio import problem_declared_work as work, problem_kernel as kernel


class DeclaredInputTests(unittest.TestCase):
    def start(self):
        helper=fixtures.DeclaredWorkTests('runTest');self.addCleanup(helper.doCleanups)
        fixture,service,models,run,_=helper.start()
        (fixture.root/'api.py').write_text('x'*10001)
        op={'capability':'source.discover','arguments':{'path':''}}
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:source.discover')
        return fixture,service,models,run

    def test_first_page_is_exact_owner_input_then_worker_uses_observed_coordinates(self):
        _,service,models,run=self.start();op=kernel.reserve_declared_work(run,work.next_operation(run))
        self.assertEqual(op['origin'],'BOUND_DECLARED_INPUT_PROTOCOL')
        self.assertEqual(op['capability'],'source.read')
        run=service._operate(run)['run'];next_op=work.next_operation(run)
        self.assertEqual(next_op['capability'],'source.worker')
        selection=next_op['arguments']['sources'][0]
        self.assertNotIn('selection',selection);self.assertEqual(selection['path'],'api.py')
        self.assertEqual(selection['limit'],4000)
        self.assertFalse(run['goal_verified']);self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual(models.calls,[])

    def test_input_reservation_rejects_path_outside_declared_work(self):
        _,_,_,run=self.start();operation=work.next_operation(run)
        operation['arguments']['path']='outside.py'
        with self.assertRaisesRegex(ValueError,'INPUT_SCOPE'):kernel.reserve_declared_work(run,operation)
        self.assertIsNone(run['pending']);self.assertEqual(run['step'],0)


if __name__=='__main__':unittest.main()
