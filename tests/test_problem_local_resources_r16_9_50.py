"""Comfortable larger LOCAL input, unchanged legacy/SaaS ceilings and real token gates.

HTTP fixtures observe exact request delivery; they are not GPU/model quality
claims. Host memory and live 32k inference are qualified separately.
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio import problem_input_limits as limits,problem_worker as worker
from lion_studio import problem_generation as generation
from lion_studio import problem_reconnaissance as reconnaissance
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import model_projection
from lion_studio.store import digest
import test_local_model_invocations_r16_9_2 as provider
import test_problem_worker_context_scope_r16_9_50 as fixtures


class LocalResourceBudgetTests(unittest.TestCase):
    def model(self,context):
        helper=provider.LocalModelInvocationTests('runTest');helper.setUp();self.addCleanup(helper.doCleanups)
        helper.context_tokens=context;helper.input_tokens=12000
        helper.response={'id':'controlled-32k-response','model':'fixture-model',
            'choices':[{'message':{'content':'{"observed":"controlled"}'},'finish_reason':'stop'}],
            'usage':{'prompt_tokens':12000,'completion_tokens':12,'total_tokens':12012}}
        return helper

    def arguments(self,helper):
        return {**helper.arguments('comfort-32k'), 'instruction_profile':'TIGER_REVIEW_V1',
            'message':'Exact selected source input. '*1600}

    def test_named_problem_profile_delivers_complete_large_message_once_in_32k_context(self):
        helper=self.model(32768);arguments=self.arguments(helper)
        self.assertGreater(len(arguments['message']),30000)
        result=helper.bridge.invoke_model(arguments);self.assertTrue(helper.generations())
        self.assertEqual(len(helper.generations()),1)
        self.assertEqual(helper.generations()[0][2]['messages'][-1]['content'],arguments['message'])
        self.assertEqual(result['status'],'COMPLETED')

    def test_same_literal_is_refused_by_measured_8k_context_before_generation(self):
        helper=self.model(8192)
        with self.assertRaisesRegex(ValueError,'CONTEXT_EXHAUSTED'):
            helper.bridge.invoke_model(self.arguments(helper))
        self.assertEqual(helper.generations(),[])

    def test_legacy_outline_profile_keeps_its_existing_30000_character_ceiling(self):
        helper=self.model(32768);arguments=self.arguments(helper)
        arguments['instruction_profile']='LOCAL_TASK_OUTLINE_V1'
        with self.assertRaisesRegex(ValueError,'MODEL_MESSAGE'):helper.bridge.invoke_model(arguments)
        self.assertEqual(helper.requests,[])

    def test_beyond_new_finite_ceiling_is_refused_without_template_or_tokenizer_dispatch(self):
        helper=self.model(32768);arguments=self.arguments(helper);arguments['message']='x'*(limits.LOCAL_PROMPT_CHARACTERS+1)
        with self.assertRaisesRegex(ValueError,'MODEL_MESSAGE'):helper.bridge.invoke_model(arguments)
        self.assertEqual(helper.requests,[])

    def test_generated_local_worker_keeps_a_selected_literal_above_old_ceiling(self):
        helper=fixtures.WorkerContextScopeTests('runTest');self.addCleanup(helper.doCleanups)
        _,service,models,state=helper.service()
        literal='Selected exact source bytes. '*1300
        packet={'goal':state['goal'],'task':'Assess these selected bytes.',
            'files':[{'path':'example.txt','content':literal}]}
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='LOCAL',role='Worker kodu',
            instruction='Return a bounded proposal only.',data=packet,max_tokens=2048)
        self.assertNotIn('admission_failure',call);self.assertGreater(len(call['prompt']),30000)
        self.assertLessEqual(len(call['prompt']),60000)
        self.assertEqual(prompt_data(call['prompt'])['files'][0]['content'],literal)
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_local_read_grammar_can_request_8000_exact_characters_while_saas_stays_1500(self):
        from lion_studio.problem_tools import action_response_schema
        schema=action_response_schema(allowed_ids=['source.read','context.read'])
        for maximum in (1500,limits.LOCAL_SOURCE_PAGE_CHARACTERS):
            value=reconnaissance.constrain_read_grammar(schema,{'read_delivery_policy':reconnaissance.POLICY,
                'read_page_limit':maximum})
            source=next(row for row in value['properties']['operation']['oneOf']
                if row['properties']['capability']['enum']==['source.read'])
            self.assertEqual(source['properties']['arguments']['properties']['limit']['maximum'],maximum)
        self.assertEqual(limits.local_prompt_limit({'coordination_policy':generation.POLICY}),60000)
        self.assertEqual(limits.local_prompt_limit({}),30000)

    def test_newest_observed_windows_remain_selectable_after_many_older_one_character_windows(self):
        rows=[{'selection':{'path':'long.js','start_line':1,'end_line':1,'offset':n,'limit':1}} for n in range(20)]
        desired={'path':'long.js','start_line':20,'end_line':30,'limit':1500}
        rows.append({'selection':desired})
        value={'repair_frame':{'pinned_ranges':rows},'known_source_paths':['long.js'],
            'worker_source_inventory':[{'path':'long.js','file_characters':50000}]}
        before=deepcopy(value);grammar=worker.selection_grammar(value)
        first=grammar['oneOf'][0]['properties']
        self.assertEqual({key:row['enum'][0] for key,row in first.items()},desired)
        self.assertEqual(len(grammar['oneOf']),16);self.assertEqual(value,before)

    def test_managed_qualified_16k_configuration_is_pinned_by_existing_supervisor_extension(self):
        source=Path(__file__).resolve().parents[1]
        model=source/'configs/local-model.moon-r16_9_46.json'
        policy=json.loads(model.read_bytes())
        self.assertEqual(policy['context_tokens'],16384)
        extension=json.loads((source/'configs/local-model-service.moon-r16_9_46.json').read_bytes())
        item=next(row for row in extension['services'][0]['start']['source_manifest'] if row['path']==model.relative_to(source).as_posix())
        from hashlib import sha256
        self.assertEqual(item['sha256'],sha256(model.read_bytes()).hexdigest())


if __name__=='__main__':unittest.main()

