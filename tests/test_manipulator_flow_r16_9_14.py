"""Real self-model/source/mission owners; controlled LOCAL proposal only."""
from pathlib import Path
import json
import unittest

import test_local_outline_integration_r16_9 as fixture
import test_outline_full_chain_r16_9_2 as durable_fixture
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_input_limits import outline_input_contract
from lion_studio.store import ConflictError


class ManipulatorMissionFlowTests(unittest.TestCase):
    base_setup = fixture.LocalOutlineIntegrationTests.setUp
    finish_jobs = fixture.LocalOutlineIntegrationTests.finish_jobs
    local = fixture.LocalOutlineIntegrationTests.local
    provider = fixture.LocalOutlineIntegrationTests.provider
    invoke = fixture.LocalOutlineIntegrationTests.invoke
    wait_for = fixture.LocalOutlineIntegrationTests.wait_for
    start = fixture.LocalOutlineIntegrationTests.start
    read_until = fixture.LocalOutlineIntegrationTests.read_until
    worker_plan = fixture.LocalOutlineIntegrationTests.worker_plan

    def setUp(self):
        durable_fixture.OutlineFullChainTests.setUp(self)
        self.outline_finish = ['stop']
        def answer(result, body):
            data = prompt_data(body['messages'][-1]['content'])
            if 'files' in data: return
            result['choices'][0]['message']['content'] = json.dumps({
                'schema': 'lion.local-task-outline/v1', 'title': 'Szerszy manipulator',
                'summary': 'Propozycja zwiększenia szerokości panelu i kostki w istniejącym CSS.',
                'steps': [{'id': 'css', 'description': 'Zmień reguły rozmiaru panelu i kostki z uwzględnieniem widoków responsywnych.',
                    'source_refs': ['src/lion_studio/web/scene-controls.css'],
                    'verification': ['Panel i kostka pozostają dostępne przy małej szerokości okna.']}],
                'needs': [], 'unknowns': []}, ensure_ascii=False)
        self.model_response_hook = answer

    def prepare_component(self, identifier='manipulator-new-input'):
        source = Path(__file__).resolve().parents[1]
        for name in ['scene-controls.js', 'scene-controls.css', 'renderer.js']:
            path = Path('src/lion_studio/web') / name
            destination = self.root / path; destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes((source / path).read_bytes())
        return self.service.prepare({'id': identifier, 'execution_mode': 'IMPLEMENT',
            'description': 'Wolałbym aby manipulator był nieco szerszy, kostka jest za mała.',
            'ref': 'ui:scene.controls', 'context': {}})['run']

    def test_component_selection_captures_css_and_completes_local_outline_without_saas(self):
        run = self.prepare_component()
        self.assertEqual(run['outline_input_contract'], outline_input_contract())
        self.assertEqual(run['outline_preflight']['status'], 'READY')
        self.assertGreater(run['outline_preflight']['metrics']['characters'], 12000)
        self.assertIn('src/lion_studio/web/scene-controls.css', [pin['path'] for pin in run['source_pins']])
        baseline = dict(run['source_baseline']); self.assertFalse(self.model_calls)
        self.start(run)
        result = self.read_until(run['id'], {'OUTLINE_READY', 'OUTLINE_BLOCKED', 'OUTLINE_OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'], 'OUTLINE_READY', result.get('reason'))
        self.assertEqual(len(self.http_model_calls), 1)
        self.assertEqual(self.provider_calls, [])
        self.assertEqual(result['subject_ref']['id'], 'ui:scene.controls')
        history = self.service.get_api('runs', {'ref': ['"ui:scene.controls"']})
        self.assertEqual([item['id'] for item in history['items']], [run['id']])
        self.assertEqual(history['reference']['kind'], 'UI_COMPONENT')
        for name, text in baseline.items(): self.assertEqual((self.root/name).read_text(encoding='utf-8'), text)

    def test_duplicate_prepare_reuses_preview_and_changed_css_invalidates_start(self):
        run = self.prepare_component()
        repeated = self.prepare_component()
        self.assertEqual(run['id'], repeated['id'])
        self.assertEqual(run['program'], repeated['program'])
        path = self.root / 'src/lion_studio/web/scene-controls.css'
        path.write_text(path.read_text(encoding='utf-8') + '\n/* changed after preview */\n', encoding='utf-8')
        with self.assertRaisesRegex(ConflictError, 'CHANGED|STALE'): self.start(run)
        self.assertEqual(self.model_calls, [])
        self.assertEqual(self.http_model_calls, [])
        self.assertEqual(self.provider_calls, [])


if __name__ == '__main__': unittest.main()
