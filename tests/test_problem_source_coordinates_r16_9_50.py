"""Recorded I63 coordinate refusal; representation never grants source scope."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from lion_studio import problem_generation as generation, problem_worker as worker
from lion_studio import problem_spans as spans
from lion_studio.communication_contracts import validate
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.problem_solving import model_projection,saas_preflight
import test_problem_worker_context_scope_r16_9_50 as fixtures


class SourceCoordinateTests(unittest.TestCase):
    def actual(self):
        raw=(Path(__file__).parent/'fixtures/problem_source_coordinates_i63.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'889c1cb7e016459a5e1ceb8aceed4fc5de824c907644ae6d23cf0d582858f56d')
        return json.loads(raw)

    def fixture(self):
        helper=fixtures.WorkerContextScopeTests('runTest')
        self.addCleanup(helper.doCleanups)
        host,service,models,state,texts=helper.source_case()
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=model_projection(state),representation_level=9)
        self.assertNotIn('admission_failure',call)
        return host,service,models,state,texts,call

    def proposal(self,source=None):
        return {'focus':'root','reason':'Capture exactly the supplied input, then assess a separate proposal.',
            'operation':{'capability':'source.worker','role':'worker','arguments':{
                'artifact_id':'@artifact','obligation_id':'@work','provider':'LOCAL',
                'task':'Implement the declared script behavior without editing companions.',
                'sources':[source or {'path':'a.js','selection':{
                    'start_line':1,'end_line':1,'offset':7,'limit':5}}],
                'completion':'CONTINUE'}}}

    def test_actual_nested_coordinates_compile_to_the_exact_existing_public_port(self):
        actual=self.actual();proposal=json.loads(actual['answer']);before=deepcopy(proposal)
        sources,receipt=worker.lower_source_windows(proposal['operation']['arguments']['sources'])
        self.assertEqual(sources,actual['expected_sources'])
        arguments={**proposal['operation']['arguments'],'sources':sources}
        _,service,models,state,_,_=self.fixture()
        entry=next(row for row in state['catalog'] if row['id']=='source.worker')
        with self.assertRaisesRegex(ValueError,'selection'):
            validate(proposal['operation']['arguments'],entry['input_schema'],'source.worker')
        validate(arguments,entry['input_schema'],'source.worker')
        self.assertEqual(proposal,before);self.assertEqual(receipt['authority_effect'],'NONE')
        self.assertEqual(receipt['converted_indices'],[0,1]);self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')

    def test_bound_compilation_captures_only_explicit_coordinates_without_mutation_or_dispatch(self):
        host,service,models,state,texts,call=self.fixture();before=deepcopy(state)
        raw=self.proposal();original=deepcopy(raw)
        lowered,receipt=generation.lower_references(state,call,raw)
        operation=lowered['operation'];captured=worker.capture(state,operation,host.owner.source)
        row=captured['files'][0]
        self.assertEqual(row['content'],texts['a.js'][7:12])
        self.assertEqual((row['start_offset'],row['end_offset']),(7,12))
        self.assertEqual(operation['arguments']['sources'],[{
            'path':'a.js','start_line':1,'end_line':1,'offset':7,'limit':5}])
        self.assertIn('source_window_compilation',receipt)
        self.assertEqual(raw,original);self.assertEqual(state,before);self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')

    def test_conflicts_unknown_fields_and_non_integer_or_missing_coordinates_are_refused(self):
        _,_,models,state,_,call=self.fixture();before=deepcopy(state)
        variants=[{'path':'a.js','start_line':1,'selection':{'start_line':1,'end_line':1}},
            {'path':'a.js','selection':{'start_line':1,'end_line':1,'path':'b.css'}},
            {'path':'a.js','selection':{'offset':0,'limit':10}},
            {'path':'a.js','selection':{'start_line':True,'end_line':1}},
            {'path':'a.js','selection':{'start_line':1,'end_line':1,'limit':0}},
            {'path':'a.js','selection':{'start_line':2,'end_line':1}},
            {'path':'a.js','selection':{'start_line':1,'end_line':1,'offset':-1}}]
        for source in variants:
            with self.subTest(source=source),self.assertRaisesRegex(ValueError,'NESTED_WINDOW'):
                generation.lower_references(state,call,self.proposal(source))
        self.assertEqual(state,before);self.assertEqual(models.calls,[])

    def test_compiled_window_cannot_expand_work_scope_or_rebase_a_physical_edit(self):
        host,_,models,state,texts,call=self.fixture()
        raw=self.proposal({'path':'b.css','selection':{'start_line':1,'end_line':1,'limit':5}})
        lowered,_=generation.lower_references(state,call,raw)
        with self.assertRaisesRegex(ValueError,'WORK_SCOPE'):
            worker.capture(state,lowered['operation'],host.owner.source)
        lowered,_=generation.lower_references(state,call,self.proposal())
        (host.root/'a.js').write_text(texts['a.js']+'// concurrent edit\n')
        with self.assertRaisesRegex(ValueError,'READ_AND_PIN_SOURCE_FIRST'):
            worker.capture(state,lowered['operation'],host.owner.source)
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_stale_reference_binding_is_refused_before_coordinate_compilation(self):
        _,_,models,state,_,call=self.fixture()
        state['source_pins']['a.js']='f'*64;before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'REFERENCE_SCOPE_CHANGED'):
            generation.lower_references(state,call,self.proposal())
        self.assertEqual(state,before);self.assertEqual(models.calls,[])

    def test_old_carriers_and_current_file_spellings_are_not_reinterpreted(self):
        _,_,models,state,_,call=self.fixture();data=prompt_data(call['prompt'])
        self.assertEqual(data.pop('source_selection_encoding'),worker.WINDOW_ENCODING)
        old=deepcopy(call);old['prompt'],_=cognitive_prompt('Old explicit carrier',data,
            mission_id=state['program']['mission_id'],call_id=call['id'],provider='SAAS',operator_goal=state['goal'])
        value,receipt=generation.lower_references(state,old,self.proposal())
        self.assertIsInstance(value['operation']['arguments']['sources'][0]['selection'],dict)
        self.assertNotIn('source_window_compilation',receipt)
        source=[{'path':'a.js','selection':'CURRENT_FILE'},
            {'path':'other.py','start_line':1,'end_line':2,'limit':100}]
        self.assertEqual(worker.lower_source_windows(source),(source,None));self.assertEqual(models.calls,[])

    def test_representation_preserves_duplicate_paths_for_the_existing_refusal(self):
        host,_,models,state,_,call=self.fixture();proposal=self.proposal()
        proposal['operation']['arguments']['sources']*=2
        lowered,_=generation.lower_references(state,call,proposal)
        self.assertEqual(len(lowered['operation']['arguments']['sources']),2)
        with self.assertRaisesRegex(ValueError,'DUPLICATE_PATH'):
            worker.capture(state,lowered['operation'],host.owner.source)
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def packet_service(self,data):
        helper=fixtures.WorkerContextScopeTests('runTest');self.addCleanup(helper.doCleanups)
        _,service,models,state=helper.service(data['goal'])
        return service,models,state

    def test_recorded_two_file_input_fits_after_indexing_only_owner_metadata(self):
        data=self.actual()['worker_packet_reconstruction']['packet'];before=deepcopy(data)
        service,models,state=self.packet_service(data)
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Worker kodu',
            instruction=spans.LITERAL_SAAS_INSTRUCTION,data=data,max_tokens=4096)
        self.assertNotIn('admission_failure',call)
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        supplied=prompt_data(call['prompt'])
        for field in ('goal','task','criteria','refs','review_feedback','feedback'):
            self.assertEqual(supplied[field],before[field],field)
        for original,projected in zip(before['files'],supplied['files']):
            self.assertEqual(projected,{k:v for k,v in original.items() if k not in {'sha256','original_sha256'}})
        self.assertEqual(supplied['work_obligation'],{k:v for k,v in before['work_obligation'].items()
            if k not in {'id','artifact_id'}})
        self.assertEqual(supplied['source_symbols'],{'delivery':'UNREAD_STATIC_INDEX'})
        self.assertEqual(call['input_projection']['external_send_count'],0)
        self.assertIn('OWNER_BINDINGS_INDEXED',call['input_projection']['qualification'])
        self.assertEqual(data,before);self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')

    def test_large_explicit_reference_still_refuses_without_shortening_any_input(self):
        data=self.actual()['worker_packet_reconstruction']['packet']
        data['refs']['/problem/goal_agenda']={'meaning':'Required literal plan '*600}
        before=deepcopy(data);service,models,state=self.packet_service(data)
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Worker kodu',
            instruction=spans.LITERAL_SAAS_INSTRUCTION,data=data,max_tokens=4096)
        self.assertEqual(call['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(data,before);self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')

    def test_explicit_metadata_references_and_all_critic_blockers_remain_literal(self):
        data=self.actual()['worker_packet_reconstruction']['packet']
        data['refs']={'/selected_navigation':deepcopy(data['source_symbols']),
            '/selected_hashes':[{k:v for k,v in row.items() if k in {'path','sha256','original_sha256'}}
                for row in data['files']]}
        data['work_feedback']={'value':{'verdict':'REJECT','blocking_issues':['Preserve camera input.'],
            'unverified':['The complete glyph body is missing.']}}
        before=deepcopy(data);projected=worker.literal_saas_binding_packet(data)
        self.assertEqual(projected['refs'],before['refs'])
        self.assertEqual(projected['work_feedback'],before['work_feedback'])
        self.assertEqual(data,before)


if __name__=='__main__':unittest.main()
