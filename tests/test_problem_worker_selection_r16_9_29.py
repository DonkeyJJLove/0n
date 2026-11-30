"""Exact owner-selected worker inputs; mocked runtime HTTP never calls a model."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from lion_studio import problem_kernel as k, problem_worker as worker
from lion_studio.problem_tools import ProblemTools, catalog, action_response_schema
from lion_studio.problem_recovery import frame
import test_problem_loop_r16_9_24 as f


class WorkerSelectionTests(unittest.TestCase):
    def setup_source(self, content=None, selected='module.py'):
        fixture=f.ProblemLoopTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        if content is not None:
            target=fixture.root/selected;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(content.encode('utf-8'))
        state=k.create('selection','Implement the complete supplied goal',{},catalog())
        state['source_pins']={}
        return fixture,state,ProblemTools(fixture.owner.source)

    def operation(self, selection):
        return {'capability':'source.worker','arguments':{'artifact_id':'implementation','provider':'LOCAL',
            'task':'Make the exact bounded change','sources':[selection]}}

    def read(self,state,tools,selection):
        operation={'capability':'source.read','arguments':worker.read_arguments(selection)}
        result=tools.run(state,operation)
        return k.observe(state,operation,result,observer='deterministic:worker_input_capture')

    def test_current_file_resolves_exact_existing_bytes_after_mechanical_pin(self):
        content='VALUE = 1\r\nLABEL = "żółw"\r\n'
        fixture,state,tools=self.setup_source(content)
        selection={'path':'module.py','selection':'CURRENT_FILE'}
        self.assertEqual(worker.read_arguments(selection),{'path':'module.py'})
        with self.assertRaisesRegex(ValueError,'READ_AND_PIN_SOURCE_FIRST'):
            worker.capture(state,self.operation(selection),tools.source)
        self.read(state,tools,selection)
        before=deepcopy(state);binding=worker.capture(state,self.operation(selection),tools.source)
        self.assertEqual(state,before)
        row=binding['files'][0]
        self.assertEqual(row['content'],content);self.assertEqual((row['start_line'],row['end_line']),(1,2))
        self.assertEqual((row['start_offset'],row['end_offset']),(0,len(content)))
        self.assertFalse(row['new_file'])
        self.assertEqual((fixture.root/'module.py').read_bytes(),content.encode('utf-8'))

    def test_current_file_creates_new_empty_input_at_one_one_without_fake_range(self):
        fixture,state,tools=self.setup_source()
        operation=self.operation({'path':'nested/new.py','selection':'CURRENT_FILE'})
        binding=worker.capture(state,operation,tools.source)
        row=binding['files'][0]
        self.assertTrue(row['new_file']);self.assertEqual(row['content'],'')
        self.assertEqual((row['start_line'],row['end_line']),(1,1))
        result=worker.accept(state,operation,binding,json.dumps({'changes':[
            {'source_index':0,'old_text':'','new_text':'VALUE = 2\n'}]}),tools)
        self.assertEqual(result['status'],'PROPOSED')
        self.assertEqual(state['artifacts']['implementation']['value']['changes'],[
            {'path':'nested/new.py','content':'VALUE = 2\n'}])
        self.assertFalse((fixture.root/'nested/new.py').exists(),'Worker retains a proposal, never publishes files')

    def test_current_file_refuses_large_input_without_clipping_and_explicit_guess_still_fails(self):
        _,state,tools=self.setup_source(('VALUE = 1\n')*1500)
        self.read(state,tools,{'path':'module.py','selection':'CURRENT_FILE'})
        with self.assertRaisesRegex(ValueError,'FULL_FILE_BUDGET.*no content was clipped'):
            worker.capture(state,self.operation({'path':'module.py','selection':'CURRENT_FILE'}),tools.source)
        with self.assertRaisesRegex(ValueError,'PROBLEM_SOURCE_RANGE'):
            worker.capture(state,self.operation({'path':'module.py','start_line':1,'end_line':999999}),tools.source)

    def test_current_file_and_explicit_range_are_mutually_exclusive(self):
        _,state,tools=self.setup_source('VALUE = 1\n')
        self.read(state,tools,{'path':'module.py'})
        for selection in ({'path':'module.py','selection':'CURRENT_FILE','end_line':200},
                {'path':'module.py','selection':'CURRENT_PAGE'},
                {'path':'module.py','selection':'CURRENT_FILE','offset':0}):
            with self.subTest(selection=selection):
                with self.assertRaisesRegex(ValueError,'SELECTION_MODE'):
                    worker.capture(state,self.operation(selection),tools.source)

    def test_current_file_uses_current_draft_and_refuses_a_changed_original_pin(self):
        fixture,state,tools=self.setup_source('VALUE = 1\n')
        selection={'path':'module.py','selection':'CURRENT_FILE'};self.read(state,tools,selection)
        tools.run(state,{'capability':'artifact.propose','arguments':{'id':'implementation','kind':'SOURCE_CHANGES',
            'value':{'changes':[{'path':'module.py','content':'VALUE = 2\nEXTRA = True\n'}]}}})
        binding=worker.capture(state,self.operation(selection),tools.source)
        self.assertEqual(binding['files'][0]['content'],'VALUE = 2\nEXTRA = True\n')
        (fixture.root/'module.py').write_text('FOREIGN = 3\n')
        with self.assertRaisesRegex(ValueError,'READ_AND_PIN_SOURCE_FIRST'):
            worker.capture(state,self.operation(selection),tools.source)

    def test_generation_uses_only_current_file_or_exact_owner_observed_windows(self):
        _,state,tools=self.setup_source('VALUE = "'+'q'*12000+'"\n')
        self.read(state,tools,{'path':'module.py','start_line':1,'end_line':1,'offset':5000,'limit':2000})
        working={'repair_frame':frame(state)}
        schema=worker.selection_grammar(working)
        self.assertEqual(len(schema['oneOf']),1,'Known oversized file cannot be selected again as CURRENT_FILE')
        exact=schema['oneOf'][0]
        self.assertEqual(exact['properties']['start_line']['enum'],[1])
        self.assertEqual(exact['properties']['end_line']['enum'],[1])
        self.assertEqual(exact['properties']['offset']['enum'],[5000])
        self.assertEqual(exact['properties']['limit']['enum'],[2000])
        selection=working['repair_frame']['pinned_ranges'][0]['selection']
        binding=worker.capture(state,self.operation(selection),tools.source)
        self.assertEqual(binding['files'][0]['content'],'q'*2000)

    def test_four_actual_large_files_keep_exact_partial_windows_without_current_file_option(self):
        content='const value = "'+'x'*20000+'";\n'
        fixture,state,tools=self.setup_source(content,selected='large0.js')
        paths=['large'+str(index)+'.js' for index in range(4)]
        for index,selected in enumerate(paths):
            if index:(fixture.root/selected).write_text(content,encoding='utf-8',newline='')
            observed=self.read(state,tools,{'path':selected,'start_line':1,'end_line':1,'offset':1000,'limit':2000})
            self.assertEqual(observed['result']['file_characters'],len(content))
            self.assertEqual(len(observed['result']['content']),2000)
        recovery=frame(state)
        self.assertEqual([row['file_characters'] for row in recovery['source_files']],[len(content)]*4)
        self.assertEqual([row['file_characters'] for row in recovery['source_inventory']],[len(content)]*4)
        working={'repair_frame':recovery,'source_destination_paths':paths,
            'worker_source_inventory':[{'path':row['path'],'file_characters':row['file_characters']}
                for row in recovery['source_inventory']]}
        choices=worker.selection_grammar(working)['oneOf']
        self.assertEqual(len(choices),4)
        self.assertTrue(all('selection' not in row['properties'] for row in choices))
        operation=self.operation(recovery['pinned_ranges'][0]['selection'])
        operation['arguments']['sources']=[row['selection'] for row in recovery['pinned_ranges']]
        binding=worker.capture(state,operation,tools.source)
        self.assertEqual([len(row['content']) for row in binding['files']],[2000]*4)

    def test_small_minified_file_and_unknown_new_destination_keep_current_file(self):
        content='const value="'+'x'*3000+'";'
        _,state,tools=self.setup_source(content,selected='small.js')
        observed=self.read(state,tools,{'path':'small.js'})
        self.assertEqual(observed['result']['file_characters'],len(content))
        working={'repair_frame':frame(state),'source_destination_paths':['small.js','new/output.py']}
        choices=worker.selection_grammar(working)['oneOf']
        current=next(row for row in choices if 'selection' in row['properties'])
        self.assertEqual(current['properties']['path']['enum'],['small.js','new/output.py'])
        binding=worker.capture(state,self.operation({'path':'small.js','selection':'CURRENT_FILE'}),tools.source)
        self.assertEqual(binding['files'][0]['content'],content)

    def test_large_metadata_survives_omitted_repair_windows_and_forces_a_read(self):
        working={'worker_source_inventory':[{'path':'renderer.js','file_characters':50356}],
            'source_destination_paths':['renderer.js'],'repair_frame':{'read':'/problem/recovery'}}
        self.assertEqual(worker.selection_grammar(working)['oneOf'],[])
        original=action_response_schema(worker_code=True,allowed_ids=['source.worker','source.read'])
        constrained=worker.constrain_selection_grammar(original,working)
        names=[row['properties']['capability']['enum'][0] for row in constrained['properties']['operation']['oneOf']]
        self.assertEqual(names,['source.read'])
        working['source_destination_paths'].append('new.js')
        working['known_source_paths']=['README.md','renderer.js']
        current=worker.selection_grammar(working)['oneOf'][0]
        self.assertEqual(current['properties']['path']['enum'],['new.js'])

    def test_current_candidate_size_overrides_old_small_original_metadata(self):
        _,state,tools=self.setup_source('VALUE = 1\n')
        self.read(state,tools,{'path':'module.py'})
        draft='# '+'x'*12000+'\n'
        tools.run(state,{'capability':'artifact.propose','arguments':{'id':'implementation','kind':'SOURCE_CHANGES',
            'value':{'changes':[{'path':'module.py','content':draft}]}}})
        operation={'capability':'source.read','arguments':{'path':'module.py','artifact_id':'implementation','offset':0,'limit':2000}}
        observed=tools.run(state,operation);k.observe(state,operation,observed,observer='deterministic:source.read')
        self.assertEqual(observed['file_characters'],len(draft))
        self.assertEqual(frame(state)['source_inventory'][0]['file_characters'],len(draft))
        working={'worker_source_inventory':[{'path':'module.py','file_characters':10}],
            'source_workspace':{'paths':[{'path':'module.py','characters':len(draft)}]}}
        self.assertEqual(worker.selection_grammar(working)['oneOf'],[])

    def test_generation_postprocess_changes_only_worker_and_keeps_existing_pinned_mode(self):
        before=action_response_schema(worker_code=True)
        after=worker.constrain_selection_grammar(before,{'repair_frame':{'pinned_ranges':[]}})
        self.assertNotEqual(before,after)
        a=deepcopy(before);b=deepcopy(after)
        for schema in (a,b):
            schema['properties']['operation']['oneOf']=[row for row in schema['properties']['operation']['oneOf']
                if row['properties']['capability']['enum']!=['source.worker']]
        self.assertEqual(a,b)
        actual=next(row for row in after['properties']['operation']['oneOf']
            if row['properties']['capability']['enum']==['source.worker'])
        choices=actual['properties']['arguments']['properties']['sources']['items']['oneOf']
        self.assertEqual(len(choices),1)
        self.assertEqual(choices[0]['properties']['selection']['enum'],['CURRENT_FILE'])

    def test_v4_generation_adapts_batch_limit_without_changing_public_multifile_owner(self):
        public=next(row for row in catalog() if row['id']=='source.worker')
        self.assertEqual(public['input_schema']['properties']['sources']['maxItems'],4)
        before=action_response_schema(worker_code=True)
        constrained=worker.constrain_selection_grammar(before,{'repair_frame':{'pinned_ranges':[]}})
        port=next(row for row in constrained['properties']['operation']['oneOf']
            if row['properties']['capability']['enum']==['source.worker'])
        self.assertEqual(port['properties']['arguments']['properties']['sources']['maxItems'],4)
        narrowed=worker.constrain_selection_grammar(before,{'worker_batch_limit':1,
            'repair_frame':{'pinned_ranges':[]}})
        port=next(row for row in narrowed['properties']['operation']['oneOf']
            if row['properties']['capability']['enum']==['source.worker'])
        self.assertEqual(port['properties']['arguments']['properties']['sources']['maxItems'],1)
        self.assertEqual(next(row for row in before['properties']['operation']['oneOf']
            if row['properties']['capability']['enum']==['source.worker'])['properties']['arguments']['properties']['sources']['maxItems'],4)
        _,state,tools=self.setup_source('VALUE = 1\n')
        selection={'path':'module.py','selection':'CURRENT_FILE'}
        self.read(state,tools,selection)
        operation=self.operation(selection);operation['arguments']['sources']=[selection,deepcopy(selection)]
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_DUPLICATE_PATH'):
            worker.capture(state,operation,tools.source)
        self.assertEqual(state,before)

    def test_v4_runtime_measures_and_sends_the_same_exact_selection_grammar(self):
        import test_local_model_invocations_r16_9_2 as inv
        fixture=inv.LocalModelInvocationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.context_tokens=8192
        fixture.response['choices']=[{'message':{'content':json.dumps(f.brief('source.read',{'path':'module.py'}))},'finish_reason':'stop'}]
        working={'repair_frame':{'pinned_ranges':[{'selection':{'path':'module.py','start_line':2,'end_line':3}}]}}
        with patch('lion_studio.cognitive_prompt.prompt_data',return_value=working):
            result=fixture.bridge.invoke_model({**fixture.arguments('exact-selection-v4'),
                'instruction_profile':'TIGER_NEXT_ACTION_V4'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=fixture.generations()[0][2]
        measured=next(data for method,path,data in fixture.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        choices=sent['response_format']['json_schema']['schema']['properties']['operation']['oneOf']
        worker_port=next(row for row in choices if row['properties']['capability']['enum']==['source.worker'])
        actual=worker_port['properties']['arguments']['properties']['sources']['items']
        self.assertEqual(actual,worker.selection_grammar(working))


if __name__=='__main__':unittest.main()
