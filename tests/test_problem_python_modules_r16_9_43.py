"""Closed module IR handles ordinary source relations without Python exec."""
import unittest
from hashlib import sha256
from lion_studio import problem_python_verification as checker
from lion_studio.problem_python_modules import compile_module


class PythonModulesTests(unittest.TestCase):
    def files(self):return {'maths.py':'TAG = "preserve"\n\ndef scale(value, factor=3):\n    return value * factor\n',
        'client.py':'from maths import scale as multiply\n\ndef describe(value):\n    return f"Result={multiply(value, factor=4)}"\n'}

    def test_keyword_import_alias_defaults_and_fstrings_use_closed_ir(self):
        files=self.files();functions,names,used=compile_module(files,'client.py')
        self.assertEqual(set(used),set(files))
        self.assertEqual(checker.Interpreter(functions).call(names['describe'],[2]),'Result=8')
        functions,names,_=compile_module(files,'maths.py')
        self.assertEqual(checker.Interpreter(functions).call(names['scale'],[2]),6)

    def test_provider_checks_every_bound_unchanged_dependency_hash(self):
        files=self.files();run={'source_baseline':files,'source_pins':[{'path':p,'sha256':sha256(s.encode()).hexdigest()} for p,s in files.items()],
            'candidate_changes':[]}
        configuration={'path':'client.py','function':'describe','cases':[{'id':'evidence','args':[2],'predicate':{'op':'equals','value':'Result=8'}}]}
        self.assertEqual(checker.verify(run,configuration)['status'],'PASS')
        run['source_pins'][0]['sha256']='0'*64
        result=checker.verify(run,configuration)
        self.assertEqual(result['status'],'UNAVAILABLE');self.assertIn('SOURCE_BASIS',result['findings'][0])

    def test_missing_external_cycles_and_dynamic_module_effects_are_unavailable(self):
        negatives=[{'x.py':'from os import system\n\ndef f(x):\n    return system(x)\n'},
            {'x.py':'from y import g\n\ndef f(x):\n    return g(x)\n','y.py':'from x import f\n\ndef g(x):\n    return f(x)\n'},
            {'x.py':'VALUE = open("secret")\n\ndef f(x):\n    return x\n'},
            {'x.py':'import os\n\ndef f(x):\n    return x\n'},
            {'x.py':'__debug__ = True\n\ndef f(x):\n    return x\n'}]
        for files in negatives:
            with self.subTest(files=files),self.assertRaises((ValueError,SyntaxError)):compile_module(files,'x.py')

    def test_dynamic_formatting_and_duplicate_keywords_are_not_general_python(self):
        for text in ('def f(x):\n    return f"{x:1000000}"\n',
            'def g(x):\n    return x\n\ndef f(x):\n    return g(x=x, x=x)\n'):
            with self.subTest(text=text),self.assertRaises((ValueError,SyntaxError)):compile_module({'x.py':text},'x.py')

    def test_scalar_constants_are_data_but_dynamic_exports_remain_unsupported(self):
        functions,names,_=compile_module({'x.py':'K = 7\n\ndef f(x):\n    return x + K\n'},'x.py')
        self.assertEqual(checker.Interpreter(functions).call(names['f'],[2]),9)
        with self.assertRaisesRegex(ValueError,'TOP_LEVEL_EFFECT'):
            compile_module({'x.py':'__all__ = ["f"]\n\ndef f(x):\n    return x\n'},'x.py')


if __name__=='__main__':unittest.main()
