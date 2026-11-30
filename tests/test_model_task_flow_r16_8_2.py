"""LOCAL outline and independent SaaS plan receive the unchanged task.

The cognitive boundaries are controlled. This proves delivery and typed decisions,
not semantic competence or completion of a new live SaaS task.
"""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import test_coordination_e2e_r16_8 as fixture
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import canonical


class ModelTaskFlowTests(unittest.TestCase):
    setUp=fixture.CoordinationOwnerIntegrationTests.setUp
    invoke=fixture.CoordinationOwnerIntegrationTests.invoke
    wait_for=fixture.CoordinationOwnerIntegrationTests.wait_for
    configure=fixture.CoordinationOwnerIntegrationTests.configure
    proposal=fixture.CoordinationOwnerIntegrationTests.proposal
    run_to_stop=fixture.CoordinationOwnerIntegrationTests.run_to_stop

    def prepared(self):
        self.configure()
        launcher=(Path(__file__).resolve().parents[1]/'run_studio.py').read_bytes()
        (self.root/'run_studio.py').write_bytes(launcher)
        (self.root/'statistics.py').write_bytes(b'COUNTER = 0\n')
        self.goal='Dodaj na końcu podsumowanie działania aplikacji.'
        with patch('lion_studio.development_sources.discover',side_effect=AssertionError('keyword expansion forbidden')):
            return self.service.prepare({'id':'model-goal-source','execution_mode':'IMPLEMENT',
                'description':self.goal,'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'}})['run']

    def model_reply(self,data,need):
        self.captured=deepcopy(data)
        value=self.proposal(data,[need])
        value['title']='Rozpoznanie zadania'
        value['summary']='Model potrzebuje doprecyzowania zakresu podsumowania.'
        value['steps'][0].update(source_refs=['run_studio.py'],target_refs=['source:run_studio.py'])
        return value

    def test_original_prompt_and_selected_source_reach_local_then_saas_before_any_worker(self):
        run=self.prepared();self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(run['description'],self.goal)
        self.assertEqual([p['path'] for p in run['source_pins']],['run_studio.py'])
        self.assertEqual(run['task_interpretation_policy'],'MODEL_INTERPRETATION_V1')
        self.assertEqual(prompt_data(run['prompt_preview'])['description'],self.goal)
        self.assertEqual(prompt_data(run['outline_prompt_preview'])['description'],self.goal)
        self.assertEqual(self.outline_calls,[])
        self.owner.plan_factory=lambda data:self.model_reply(data,{'kind':'INTENT_AMBIGUITY','reason':'Czy chodzi o cykl procesu czy o wyniki misji?'})
        result=self.run_to_stop(run)
        self.assertEqual(result['state'],'NEEDS_DECISION',result.get('reason'))
        self.assertEqual(self.captured['description'],self.goal)
        self.assertEqual(len(self.outline_calls),1)
        self.assertEqual(self.outline_calls[0]['description'],self.goal)
        self.assertEqual(self.captured['local_task_outline']['proposal']['summary'],
            result['task_outline']['proposal']['summary'])
        self.assertEqual([f['path'] for f in self.captured['source_package']],['run_studio.py'])
        self.assertEqual(self.captured['source_package'][0]['content'],run['source_baseline']['run_studio.py'])
        self.assertFalse(self.local_calls)
        self.assertEqual((self.root/'run_studio.py').read_text(),run['source_baseline']['run_studio.py'])

    def test_model_can_name_a_missing_source_without_keyword_scope_or_file_effect(self):
        run=self.prepared()
        need={'kind':'INPUT_FILE','path':'src/lion_studio/server.py','reason':'Model wskazuje właściciela cyklu aplikacji z importu launchera.'}
        self.owner.plan_factory=lambda data:self.model_reply(data,need)
        result=self.run_to_stop(run)
        self.assertEqual(result['state'],'NEEDS_SOURCE',result.get('reason'))
        self.assertTrue(any(n.get('path')==need['path'] for n in result['needs']))
        self.assertEqual([p['path'] for p in result['source_pins']],['run_studio.py'])
        self.assertEqual(result['description'],self.goal);self.assertFalse(self.local_calls)
        self.assertEqual(len(self.outline_calls),1)
        self.assertFalse((self.root/need['path']).exists())


if __name__=='__main__':unittest.main()
