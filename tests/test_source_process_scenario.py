"""One modeled path is distinguishable from the complete inventory of source call sites."""
from pathlib import Path
import tempfile
import unittest

from lion_studio.source_process_scenario import MAX_STEPS, model_scenario


def calls(result):
    return [s['label'] for s in result['steps'] if s['kind'] == 'CALL']


class SourceScenarioTests(unittest.TestCase):
    def test_shipped_launcher_fresh_and_existing_are_disjoint(self):
        path = Path(__file__).resolve().parents[1] / 'run_studio.py'
        text = path.read_text(encoding='utf-8')
        fresh = model_scenario(text, path.name)
        decision = next(d for d in fresh['decisions']
                        if d['scope'] == 'launch' and 'same_studio' in d['label'])
        self.assertEqual((fresh['status'], decision['value'], decision['origin']), ('MODELED', True, 'ASSUMED'))
        self.assertIn('main', calls(fresh))
        self.assertNotIn('webbrowser.open', calls(fresh))
        start_server = next(step for step in fresh['steps'] if step.get('target_ref') == 'lion_studio.server.main')
        self.assertFalse(start_server['modeled_local'])
        self.assertEqual(start_server['scope'], 'launch')
        self.assertTrue(start_server['conditions'])
        reused = model_scenario(text, path.name, choices={decision['id']:False})
        self.assertEqual(reused['status'], 'MODELED')
        self.assertFalse(reused['runtime_observed'])
        self.assertIn('webbrowser.open', calls(reused))
        self.assertNotIn('main', calls(reused))
        self.assertNotIn('KeyboardInterrupt', calls(fresh))
        explicit = next(d for d in reused['decisions'] if d['id'] == decision['id'])
        self.assertEqual((explicit['origin'], explicit['value']), ('OPERATOR', False))
        ids = {s['id'] for s in fresh['steps']}
        self.assertTrue(all(not s['parent_id'] or s['parent_id'] in ids for s in fresh['steps']))
        self.assertEqual(fresh, model_scenario(text, path.name))

    def test_call_order_known_inputs_return_and_short_circuit(self):
        text = """def choose(x):
    first()
    if x + 1 == 3:
        return yes()
    return no()

False and never()
True or never_again()
choose(2)
after()
"""
        result = model_scenario(text, 'x.py')
        self.assertEqual(calls(result), ['choose', 'first', 'yes', 'after'])
        self.assertFalse(result['decisions'])
        self.assertEqual(result['steps'][-1]['line'], 10)

    def test_one_matching_exception_and_finally_run(self):
        text = """def inner():
    raise ValueError()
try:
    inner()
    skips()
except ValueError:
    captured()
else:
    no_error()
finally:
    cleanup()
after()
"""
        result = model_scenario(text, 'x.py')
        self.assertEqual(result['status'], 'MODELED')
        self.assertEqual(calls(result), ['inner','ValueError','captured','cleanup','after'])
        general = model_scenario(text.replace('except ValueError:', 'except OSError:\n    other()\nexcept Exception:'), 'x.py')
        self.assertEqual(calls(general), calls(result))
        uncaught = model_scenario('raise ValueError()\nnever()', 'x.py')
        self.assertEqual(uncaught['status'], 'RAISED')
        self.assertEqual(calls(uncaught), ['ValueError'])

    def test_external_code_remains_data_and_inputs_are_explicit(self):
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / 'must_not_exist'
            text = f"from pathlib import Path\nif mystery():\n    Path({str(marker)!r}).touch()\nelse:\n    nothing()\n"
            base = model_scenario(text, 'x.py')
            changed = model_scenario(text, 'x.py', choices={base['decisions'][0]['id']:True})
            self.assertNotIn('nothing', calls(changed))
            self.assertFalse(marker.exists())
            self.assertTrue(any(s.get('target_ref') == 'pathlib.Path' for s in changed['steps']))
            self.assertNotIn(str(marker), str(changed))
            with self.assertRaises(ValueError):
                model_scenario(text, 'x.py', choices={'x':'true'})

    def test_shadowed_import_and_independent_method(self):
        text = """from package import target
def helper():
    original()
class C:
    def selected(self):
        target = helper
        target()
"""
        selected = model_scenario(text, 'x.py', 5)
        self.assertEqual(calls(selected), ['target', 'original'])
        self.assertFalse(any(s.get('target_ref') == 'package.target' for s in selected['steps']))

    def test_bounded_or_unsupported_stops_before_later_effects(self):
        for text, reason in [('def recur():\n    recur()\nrecur()','CALL_DEPTH_LIMIT'),
                             ('for _ in range(2):\n    x()\nunseen()','STATEMENT_FOR'),
                             ('if :','SYNTAX_OR_DEPTH_UNMODELED'),
                             ('def needs(x):\n    hidden()\nneeds()\nunseen()','REQUIRED_ARGUMENT_MISSING'),
                             ('go()\n' * (MAX_STEPS+2),'STEP_LIMIT')]:
            with self.subTest(reason=reason):
                result = model_scenario(text, 'x.py')
                self.assertEqual((result['status'],result['reason']), ('PARTIAL', reason))
                self.assertLessEqual(len(result['steps']), MAX_STEPS)
                self.assertNotIn('unseen', calls(result))
                self.assertNotIn('hidden', calls(result))
