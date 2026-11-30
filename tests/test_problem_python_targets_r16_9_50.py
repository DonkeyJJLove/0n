"""Missing case callable is a configuration error, not missing owner support."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from lion_studio import problem_python_verification as checker,problem_kernel as kernel,problem_agenda as agenda
from lion_studio.communication_contracts import validate
import test_problem_verification_failure_r16_9_50 as captured
import test_problem_loop_r16_9_24 as loop


class PythonTargetTests(unittest.TestCase):
    def missing_function(self):
        config=captured.scenario(True)
        for case in config['cases']:case.setdefault('function',config['function'])
        del config['cases'][-1]['function']
        return config

    def test_generated_cases_must_explicitly_name_callable_while_owner_defaults_remain_compatible(self):
        bad=self.missing_function();schema=checker.generation_schema(['proof'],['api.py','consumer.py'])
        validate(bad,checker.configuration_schema(),'legacy owner configuration')
        # The public validator has no oneOf vocabulary. Preserve the actual
        # generated address schema and use the owner's predicate shape here;
        # the full typed predicate alternatives have independent grammar tests.
        shape=deepcopy(schema)
        shape['properties']['cases']['items']['properties']['predicate']=checker.configuration_schema()['properties']['cases']['items']['properties']['predicate']
        with self.assertRaises(ValueError):validate(bad,shape,'generated checker address')
        good=deepcopy(bad);good['cases'][-1]['function']='format_result'
        validate(good,shape,'generated checker address')
        self.assertEqual(checker.verify(captured.MultiTargetTests().run_input(),good)['status'],'PASS')

    def test_unknown_case_target_reports_actual_exports_before_any_sample_executes(self):
        config=self.missing_function();before=deepcopy(config)
        with patch.object(checker.Interpreter,'call',side_effect=AssertionError('No sample may run for an invalid target')):
            result=checker.verify(captured.MultiTargetTests().run_input(),config)
        self.assertEqual(result['status'],'UNAVAILABLE');self.assertEqual(result['cases'],[])
        self.assertEqual(result['function_calls'],0);self.assertEqual(result['steps'],0)
        error=result['configuration_error'];self.assertEqual(error['kind'],'CALLABLE_TARGET')
        self.assertEqual(error['sample_index'],2);self.assertEqual(error['path'],'consumer.py')
        self.assertEqual(error['function'],'scale');self.assertEqual(error['available_functions'],['format_result'])
        self.assertEqual(config,before)

    def test_actual_owner_rejects_wrong_target_without_a_false_capability_need_or_erased_failure(self):
        helper=captured.VerificationFailureTests('runTest');helper.setUp();self.addCleanup(helper.doCleanups)
        service,state,failed=helper.candidate();before=deepcopy(state['artifacts'])
        args={'artifact_id':'code','behavior_provider':checker.POLICY,'configuration':self.missing_function(),'obligation_ids':['proof']}
        self.assertIsNotNone(kernel.reserve(state,loop.brief('source.check',args)))
        state=service._operate(state)['run']
        observed=next(r for r in reversed(state['observations']) if r['operation']['capability']=='source.check')
        self.assertEqual(observed['result']['status'],'REJECTED_PROPOSAL')
        self.assertEqual(observed['result']['reason'],'CHECK_CONFIGURATION_TARGET_NOT_FOUND')
        self.assertEqual(observed['result']['behavior']['status'],'UNAVAILABLE')
        self.assertEqual(observed['result']['behavior']['configuration_error']['available_functions'],['format_result'])
        self.assertEqual(next(r for r in state['observations'] if r['id']==failed['id']),failed)
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual(state['artifacts'],before)


if __name__=='__main__':unittest.main()
