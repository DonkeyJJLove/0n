"""Initial UI carrier reaches the actual measured LOCAL HTTP grammar.

The HTTP provider here is inert. Actual model inference is qualified separately.
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_local_model_invocations_r16_9_2 as inv
import test_problem_loop_r16_9_24 as loop
from lion_studio import problem_plan
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_tools import action_response_schema
from lion_studio.problem_solving import adapter_digest


class InitialPlanRuntimeTests(unittest.TestCase):
    def test_ui_context_without_output_ids_uses_same_grouped_generation_and_measurement(self):
        owner=loop.ProblemLoopTests();owner.setUp();self.addCleanup(owner.doCleanups)
        service=owner.service([])
        context={'instance_ref':'instance:test','project_id':'ui-project','project_revision':1,
            'selection_semantics':'POINTED_OBJECT','session_id':'ui-session'}
        run=service.prepare({'id':'ui-initial-runtime','description':'Poszerz i przesuń panel.',
            'context':context,'criteria':[],'acceptance_policy':'GOAL_OBLIGATIONS_V1'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        call=service._prepare_call(run);working=prompt_data(call['prompt'])
        self.assertEqual(call['reasoning_effort'],'adaptive')
        self.assertEqual(working['input_context']['operator_context'],context)
        self.assertEqual(working['reference_frame']['criteria'],[])
        self.assertEqual(working['initial_plan_binding'],call['initial_plan_binding'])
        self.assertIn('source.discover',working['allowed_action_ids'])
        packet={'source':{'work':[{'description':'Modify panel behavior','paths':['panel.js']}],
            'evidence':[{'description':'Observe panel width and movement'}]},'data':[]}
        raw=loop.brief('goal.plan',packet)
        runtime=inv.LocalModelInvocationTests();runtime.setUp();self.addCleanup(runtime.doCleanups)
        runtime.context_tokens=8192
        runtime.response['choices']=[{'message':{'content':json.dumps(raw)},'finish_reason':'stop'}]
        value=runtime.bridge.invoke_model({**runtime.arguments(call['id']),'message':call['prompt'],
            'instruction_profile':'TIGER_NEXT_ACTION_V4'})
        self.assertEqual(value['status'],'COMPLETED')
        sent=runtime.generations()[0][2]
        measured=next(payload for _,path,payload in runtime.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        options={row['properties']['capability']['enum'][0]:row['properties']['arguments']
            for row in sent['response_format']['json_schema']['schema']['properties']['operation']['oneOf']}
        self.assertEqual(options['goal.plan'],problem_plan.schema(call['initial_plan_binding']))
        self.assertNotIn('obligations',options['goal.plan'].get('properties',{}))
        system=sent['messages'][0]['content']
        self.assertIn('source/data result groups',system)
        self.assertNotIn('goal.plan declares obligations',system)
        self.assertNotIn('EVIDENCE.artifact_id names',system)
        self.assertNotIn('source.worker',options)
        self.assertEqual(owner.models.calls,[])

    def test_public_flat_port_is_unchanged_without_trusted_initial_binding(self):
        options=action_response_schema(allowed_ids=['goal.plan'])['properties']['operation']['oneOf']
        self.assertIn('obligations',options[0]['properties']['arguments']['properties'])

    def test_initial_plan_compiler_bytes_are_part_of_the_bound_adapter_identity(self):
        original = Path.read_bytes
        before = adapter_digest()
        seen = []
        def changed(selected):
            raw = original(selected)
            if selected.name == 'problem_plan.py':
                seen.append(selected.name)
                return raw + b'\n# controlled alternate compiler revision\n'
            return raw
        with patch.object(Path, 'read_bytes', changed):
            self.assertNotEqual(adapter_digest(), before)
        self.assertEqual(seen, ['problem_plan.py'])
        self.assertEqual(adapter_digest(), before)


if __name__=='__main__':unittest.main()
