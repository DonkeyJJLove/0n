"""Independent owner tests for the registered, bounded Python AST adapter.

These do not import the native acceptance oracle or execute project Python.
Passing samples establish only the adapter's declared finite subset.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import problem_python_verification as python
from lion_studio import problem_verifiers as owners
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio.communication_contracts import schema_check, validate
from lion_studio.problem_tools import ProblemTools, catalog
from lion_studio.source_workspace import SourceWorkspace


CODE = 'def double(value):\n    return value * 2\n'
PATH = 'utils/numbers.py'


def configuration(expected=6, argument=3, identifier='proof'):
    return {'path':PATH,'function':'double','cases':[
        {'id':identifier,'args':[argument],'predicate':{'op':'equals','value':expected}}]}


def run(code=CODE, new=False):
    baseline = {} if new else {PATH:'def double(value):\n    return value + 1\n'}
    pin = None if new else sha256(baseline[PATH].encode()).hexdigest()
    return {'id':'bounded-python','description':'Observe the selected pure function',
        'source_baseline':baseline,'source_pins':[{'path':PATH,'sha256':pin}],
        'candidate_changes':[{'path':PATH,'expected_sha256':pin,'content':code}]}


class BoundedPythonContractTests(unittest.TestCase):
    def test_registered_vocabulary_and_scope_expose_data_not_callbacks(self):
        schema = python.configuration_schema()
        schema_check(schema)
        validate(configuration(),schema,'python.configuration')
        self.assertNotIn('script',schema['properties'])
        self.assertNotIn('command',schema['properties'])
        self.assertEqual(python.provider()['id'],python.POLICY)
        self.assertIn(python.POLICY,owners.providers())

    def test_existing_registered_behavior_profiles_remain_present(self):
        from lion_studio import development_behavior, development_cad_verification, problem_ui_verification
        actual=set(owners.providers())
        self.assertTrue({development_behavior.POLICY,development_cad_verification.POLICY,
            problem_ui_verification.POLICY,python.POLICY} <= actual)

    def test_actual_arithmetic_positive_negative_and_fractional_inputs(self):
        config=configuration()
        config['cases']=[{'id':identifier,'args':[value],'predicate':{'op':'equals','value':value*2}}
            for identifier,value in [('negative',-3),('zero',0),('fraction',2.5)]]
        result=python.verify(run(),config)
        self.assertEqual(result['status'],'PASS')
        self.assertEqual([(row['case'],row['status']) for row in result['cases']],
            [('negative','PASS'),('zero','PASS'),('fraction','PASS')])

    def test_wrong_expected_value_is_observed_fail_not_unavailable_or_pass(self):
        result=python.verify(run(),configuration(expected=7))
        self.assertEqual(result['status'],'FAIL')
        self.assertEqual(result['cases'][0]['status'],'FAIL')

    def test_helper_calls_local_assignment_if_and_comparison_are_interpreted(self):
        code=('def twice(value):\n    return value * 2\n\n'
            'def double(value):\n    amount = value\n    if amount < 0:\n'
            '        amount = -amount\n    return twice(amount)\n')
        self.assertEqual(python.verify(run(code),configuration(argument=-4,expected=8))['status'],'PASS')
        self.assertEqual(python.verify(run(code),configuration(argument=4,expected=8))['status'],'PASS')

    def test_literal_keys_and_parameter_names_do_not_collide_with_internal_ir_tags(self):
        mapping=configuration();mapping['cases'][0]['predicate']={'op':'length_equals','value':1}
        positional=configuration();positional['cases'][0]['args']=[3,9,8]
        for code,config in [
                ('def double(value):\n    return {"call": value * 2}\n',mapping),
                ('def double(call, other, last):\n    return call * 2\n',positional)]:
            with self.subTest(code=code):self.assertEqual(python.verify(run(code),config)['status'],'PASS')

    def test_tuples_are_unavailable_instead_of_coerced_to_observably_different_lists(self):
        for code in ['def double(value):\n    return (value, value)\n',
                'def double(value):\n    return (value,) == [value]\n']:
            with self.subTest(code=code):self.assertEqual(python.verify(run(code),configuration())['status'],'UNAVAILABLE')

    def test_helper_call_defaults_are_unavailable_in_the_literal_default_subset(self):
        code='def helper():\n    return 2\n\ndef double(value=helper()):\n    return value * 2\n'
        config=configuration(expected=4);config['cases'][0]['args']=[]
        self.assertEqual(python.verify(run(code),config)['status'],'UNAVAILABLE')

    def test_literal_default_is_supported_without_project_execution(self):
        config=configuration();config['cases'][0]['args']=[]
        self.assertEqual(python.verify(run('def double(value=3):\n    return value * 2\n'),config)['status'],'PASS')

    def test_shadowed_helper_calls_are_unavailable_even_before_the_local_assignment(self):
        prefix='def helper(value):\n    return value * 2\n\n'
        for body in ['def double(helper):\n    return helper(3)\n',
                'def double(value):\n    helper = 1\n    return helper(value)\n',
                'def double(value):\n    result = helper(value)\n    helper = 1\n    return result\n',
                'def double(value):\n    if False:\n        helper = 1\n    return helper(value)\n']:
            with self.subTest(body=body):self.assertEqual(python.verify(run(prefix+body),configuration())['status'],'UNAVAILABLE')

    def test_selected_new_file_requires_no_imaginary_baseline(self):
        value=run(new=True)
        self.assertTrue(python.supports(value))
        result=python.verify(value,configuration())
        self.assertEqual(result['status'],'PASS')
        self.assertEqual(value['source_baseline'],{})

    def test_unselected_source_with_effects_is_not_executed(self):
        value=run();value['source_baseline']['unrelated.py']='open("unexpected", "w").write("bad")\n'
        with patch('builtins.open',side_effect=AssertionError('Project IO was executed')) as opening:
            result=python.verify(value,configuration())
        opening.assert_not_called()
        self.assertEqual(result['status'],'PASS')

    def test_unrelated_non_python_candidate_stays_outside_selected_interpreter_scope(self):
        value=run();text='# Existing documentation\n'
        pin=sha256(text.encode()).hexdigest()
        value['source_baseline']['README.md']=text
        value['source_pins'].append({'path':'README.md','sha256':pin})
        value['candidate_changes'].append({'path':'README.md','expected_sha256':pin,'content':'# Updated documentation\n'})
        self.assertEqual(python.verify(value,configuration())['status'],'PASS')

    def test_invalid_selection_is_refused_before_owner_currentness_metadata(self):
        for name in ['../foreign.py','/foreign.py','C:/foreign.py','utils\\foreign.py',
                'TESTS/FIXTURES/AUTOMATIC_CONTEXT_R16_7_5.HTML']:
            config=configuration();config['path']=name
            with self.subTest(path=name),patch.object(python,'check_currentness',side_effect=AssertionError('metadata touched')):
                with self.assertRaises(ValueError):python.verify(run(),config)

    def test_imports_top_level_effects_and_decorators_are_unavailable(self):
        for code in ['import os\n'+CODE,'open("unexpected", "w")\n'+CODE,
                '@decorate\ndef double(value):\n    return value * 2\n']:
            with self.subTest(code=code),patch('builtins.open',side_effect=AssertionError('Project IO was executed')) as opening:
                result=python.verify(run(code),configuration())
                self.assertEqual(result['status'],'UNAVAILABLE')
                self.assertNotEqual(result.get('cases'),[{'case':'proof','status':'PASS'}])
                opening.assert_not_called()

    def test_nested_io_and_attribute_calls_are_never_executed(self):
        codes=['def double(value):\n    return open("unexpected").read()\n',
            'def double(value):\n    return value.__class__()\n',
            'def double(value):\n    return __import__("os").getcwd()\n']
        for code in codes:
            with self.subTest(code=code),patch('builtins.open',side_effect=AssertionError('Project IO was executed')) as opening:
                self.assertEqual(python.verify(run(code),configuration())['status'],'UNAVAILABLE')
                opening.assert_not_called()

    def test_recursion_and_output_growth_stop_at_a_bound(self):
        for code,config in [
                ('def double(value):\n    return double(value)\n',configuration()),
                ('def double(value):\n    return "x" * 100000000\n',configuration()),
                ('def double(value):\n    return value * 1000000000000\n',configuration())]:
            with self.subTest(code=code):
                self.assertEqual(python.verify(run(code),config)['status'],'UNAVAILABLE')

    def test_source_and_ast_size_bounds_refuse_instead_of_inferred_success(self):
        for code in ['"'+('x'*250000)+'"\n'+CODE,
                'def double(value):\n'+('    unused = 1\n'*2000)+'    return value * 2\n']:
            with self.subTest(size=len(code)):
                self.assertEqual(python.verify(run(code),configuration())['status'],'UNAVAILABLE')

    def test_schema_rejects_executable_fields_and_unbounded_case_input(self):
        invalid=[]
        c=configuration();c['script']='raise SystemExit()';invalid.append(c)
        c=configuration();c['cases'][0]['callback']='os.system';invalid.append(c)
        c=configuration();c['cases'][0]['args']=[{'unbounded':object()}];invalid.append(c)
        for config in invalid:
            with self.subTest(keys=list(config)),self.assertRaises((ValueError,TypeError)):
                validate(config,python.configuration_schema(),'python.configuration')
        empty=configuration();empty['cases']=[]
        with self.assertRaises(ValueError):python.verify(run(),empty)

    def test_generation_binds_actual_python_paths_and_evidence_ids_without_expected_truth(self):
        schema=python.generation_schema(['proof:one'],[PATH,'notes.txt'],[])
        self.assertEqual(schema['properties']['path']['enum'],[PATH])
        item=schema['properties']['cases']['items']
        self.assertEqual(item['properties']['id']['enum'],['proof:one'])
        variants=item['properties']['predicate']['oneOf']
        self.assertTrue(variants)
        self.assertTrue(all('enum' not in variant['properties']['value'] for variant in variants))
        self.assertNotIn('foreign.py',schema['properties']['path']['enum'])
        self.assertNotIn('foreign-proof',item['properties']['id']['enum'])
        validate(configuration(identifier='proof:one'),python.configuration_schema(),'python.configuration')


class BoundedPythonOwnerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'project';self.root.mkdir()
        self.workspace=Path(self.temp.name)/'workspace';self.workspace.mkdir()
        self.source=SourceWorkspace(self.workspace,self.root)
        self.tools=ProblemTools(self.source)

    def candidate(self):
        state=kernel.create('python-owner','Create the requested pure doubling function',{},catalog(),criteria=[])
        state['acceptance_policy']=agenda.POLICY
        agenda.plan(state,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','artifact_id':'code','description':'Create the public pure function','paths':[PATH]},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'code','description':'Observe doubling for the selected sample','depends_on':['build']}]})
        self.tools.run(state,{'capability':'source.edit','arguments':{
            'artifact_id':'code','path':PATH,'old_text':'','new_text':CODE}})
        return state

    def operation(self,state):
        return {'capability':'source.check','arguments':{'artifact_id':'code','behavior_provider':python.POLICY,
            'configuration':configuration(),'obligation_ids':['proof']},
            'goal_evidence_binding':agenda.behavior_binding(state,['proof'],'code')}

    def test_actual_owner_new_file_discovery_and_receipt_do_not_publish_or_close_automatically(self):
        state=self.candidate()
        row=next(row for row in owners.discover(state,self.source,artifact_id='code') if row['id']==python.POLICY)
        self.assertTrue(row['available_for_current_pins'])
        operation=self.operation(state);result=self.tools.run(state,operation)
        self.assertEqual(result['status'],'PASS');self.assertEqual(result['behavior']['status'],'PASS')
        self.assertFalse(agenda.closure(state)['ready'])
        observation=kernel.observe(state,operation,result,observer='deterministic:source.check')
        self.assertFalse(agenda.closure(state)['ready'])
        agenda.record_behavior(state,['proof'],observation['id'])
        self.assertTrue(agenda.closure(state)['ready'])
        self.assertNotEqual(state['state'],'RESULT_READY')
        self.assertNotIn('saas_review',state)
        self.assertFalse((self.root/PATH).exists())

    def test_owner_currentness_gate_precedes_behavior_execution(self):
        state=self.candidate()
        with patch.object(python,'check_currentness',side_effect=ValueError('CONTROLLED_PROVIDER_DRIFT')):
            with self.assertRaisesRegex(ValueError,'PROVIDER_DRIFT'):
                self.tools.run(state,self.operation(state))
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertFalse((self.root/PATH).exists())

    def test_actual_implementation_pin_check_rejects_changed_owner_bytes(self):
        with patch.object(Path,'read_bytes',return_value=b'controlled owner drift'):
            with self.assertRaisesRegex(ValueError,'IMPLEMENTATION_CHANGED'):python.check_currentness()

    def test_owner_refuses_foreign_case_even_when_the_sample_result_is_correct(self):
        state=self.candidate();operation=self.operation(state)
        operation['arguments']['configuration']['cases'][0]['id']='foreign-proof'
        with self.assertRaises(ValueError):self.tools.run(state,operation)
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertFalse((self.root/PATH).exists())

    def test_exact_binding_reuses_receipt_and_changed_candidate_has_a_new_observation(self):
        state=self.candidate();operation=self.operation(state)
        with patch.object(python,'verify',wraps=python.verify) as checking:
            first=self.tools.run(state,operation);second=self.tools.run(state,operation)
            self.assertEqual(first,second);self.assertEqual(checking.call_count,1)
            self.tools.run(state,{'capability':'source.edit','arguments':{
                'artifact_id':'code','path':PATH,'old_text':'value * 2','new_text':'value * 3'}})
            changed=self.tools.run(state,self.operation(state))
            self.assertEqual(checking.call_count,2);self.assertEqual(changed['behavior']['status'],'FAIL')
        self.assertFalse(agenda.closure(state)['ready'])


if __name__=='__main__':unittest.main()
