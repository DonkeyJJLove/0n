"""Unsupported or noncompilable Python cannot receive an IR sample PASS."""
from hashlib import sha256
import sys
import unittest
from unittest.mock import patch

from lion_studio import problem_python_verification as python


class PythonScopeValidationTests(unittest.TestCase):
    def verify(self, source, args=None, expected=6):
        path = 'numeric.py'
        run = {'source_baseline': {path: source},
            'source_pins': [{'path': path, 'sha256': sha256(source.encode()).hexdigest()}],
            'candidate_changes': []}
        return python.verify(run, {'path': path, 'function': 'double', 'cases': [
            {'id': 'proof', 'args': [3] if args is None else args,
                'predicate': {'op': 'equals', 'value': expected}}]})

    @unittest.skipIf(sys.version_info < (3, 12), 'Generic function syntax requires Python 3.12')
    def test_generic_type_parameter_cannot_be_resolved_as_module_helper(self):
        source = 'def T(x):\n    return x*2\ndef double[T](x):\n    return T(x)\n'
        result = self.verify(source)
        self.assertEqual(result['status'], 'UNAVAILABLE')
        self.assertIn('PYTHON_FUNCTION_SIGNATURE', result['findings'][0])

    def test_duplicate_argument_names_cannot_bind_last_value_and_pass(self):
        result = self.verify('def double(x,x):\n    return x*2\n', args=[99, 3])
        self.assertEqual(result['status'], 'UNAVAILABLE')

    def test_reserved_debug_bindings_fail_compilation_without_source_execution(self):
        examples = [
            'def double(x):\n    __debug__=x\n    return __debug__*2\n',
            'def double(__debug__):\n    return __debug__*2\n',
            'def __debug__(x):\n    return x\ndef double(x):\n    return x*2\n']
        for source in examples:
            with self.subTest(source=source):
                self.assertEqual(self.verify(source)['status'], 'UNAVAILABLE')

    def test_valid_numeric_helpers_defaults_branches_and_collections_remain_observable(self):
        cases = [
            ('def helper(x):\n    return x+x\ndef double(x):\n    return helper(x)\n', [3], 6),
            ('def double(x=3):\n    return x*2\n', [], 6),
            ('def double(x):\n    if x>0:\n        y=x+x\n    else:\n        y=0\n    return y\n', [3], 6),
            ('def double(x):\n    return [x,x]\n', [3], [3, 3])]
        for source, args, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(self.verify(source, args, expected)['status'], 'PASS')

    def test_unsupported_nodes_are_rejected_before_compile_only_validation(self):
        real_compile = compile
        seen = []
        def observe(source, filename, mode, *args, **kwargs):
            seen.append(filename)
            return real_compile(source, filename, mode, *args, **kwargs)
        with patch('builtins.compile', side_effect=observe):
            self.assertEqual(self.verify('import os\ndef double(x):\n    return x*2\n')['status'], 'UNAVAILABLE')
        self.assertNotIn('<bounded-python-function-validation>', seen)


if __name__ == '__main__':
    unittest.main()
