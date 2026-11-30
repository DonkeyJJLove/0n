"""I60's requested source was acquired but not delivered to its recipient.

These tests reconstruct private in-memory prefixes, never replay a mission,
dispatch a model, write owner source, or manufacture behavioral acceptance.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from historical_ui_r50 import source_bytes
from unittest.mock import Mock
from lion_studio import problem_worker as worker,problem_spans as spans
from lion_studio import problem_generation as gen
from lion_studio.problem_solving import ProblemSolving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_tools import ProblemTools
from lion_studio.store import canonical,digest
import test_problem_loop_r16_9_24 as loops

class RecipientFlowTests(unittest.TestCase):
    def actual(self):
        raw=(Path(__file__).parent/'fixtures/problem_recipient_flow_i60.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'8ccf7174f7e2892dddb4d7e53c61062a3e766e93b21efa491ce02b9b81c5c046')
        return json.loads(raw)

    def prefix(self):
        w=self.actual();s=deepcopy(w['state']);observations=deepcopy(s['observations'])
        at=next(i for i,r in enumerate(observations) if r['operation']['capability']=='source.worker'
            and r['result'].get('status')=='NO_CHANGES_PROPOSED'
            and r['result'].get('needs')==['src/lion_studio/web/renderer.js'])
        reported=observations[at]
        call_id=next(k for k in reported.get('ancestry',[]) if any(a['id']==k and a['purpose']=='SOURCE_WORKER' for a in w['attempts']))
        a=next(a for a in w['attempts'] if a['id']==call_id)
        next(c for c in s['calls'] if c['id']==call_id)['worker_binding']=deepcopy(a['worker_binding'])
        s['observations']=observations[:at+1];s['source_workflow']['input_needs']={}
        worker.retain_input_need(s,reported['operation'],reported['result'],call_id)
        read_at=next(i for i in range(at+1,len(observations)) if observations[i]['operation']['capability']=='source.read'
            and observations[i]['result'].get('path')=='src/lion_studio/web/renderer.js')
        s['observations']=observations[:read_at+1]
        op=json.loads(next(a['answer'] for a in w['attempts'] if a['id']=='tiger-79d144d87801bcc5673a58f1db5a572850474d68'))['operation']
        return s,op,reported,observations[read_at]

    def fixture(self,state):
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        for name in ('src/lion_studio/web/scene-controls.js','src/lion_studio/web/renderer.js','src/lion_studio/web/scene-controls.css'):
            # This incident is bound to the historical renderer, not today's UI.
            # Current GEOMETRY compatibility is checked independently by
            # test_problem_verification_scope_r16_9_50.GeometryRegressionTests.
            raw=((Path(__file__).parent/'fixtures/renderer_before_r56_670ff959.mjs').read_bytes()
                 if name=='src/lion_studio/web/renderer.js' else source_bytes(name))
            if name=='src/lion_studio/web/renderer.js':
                self.assertEqual(sha256(raw).hexdigest(),'670ff959f1bac412ec07d27107788999b2104b4292e7acc8ef5e956a37b78b48')
            self.assertEqual(sha256(raw).hexdigest(),state['source_pins'][name])
            p=h.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        return h

    def capture(self):
        state,op,reported,acquired=self.prefix();h=self.fixture(state)
        bound,receipt=worker.bind_requested_input(state,op)
        self.assertIsNotNone(receipt)
        binding=worker.capture(state,bound,h.owner.source)
        return h,state,op,bound,receipt,binding,acquired

    def test_actual_stalled_order_gets_only_the_exact_requested_readonly_input(self):
        s,op,reported,acquired=self.prefix();before=deepcopy(s);raw=deepcopy(op)
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):worker.work_scope(s,op)
        bound,receipt=worker.bind_requested_input(s,op)
        self.assertIsNotNone(receipt);self.assertEqual(op,raw);self.assertEqual(s,before)
        self.assertEqual(bound['arguments']['sources'],op['arguments']['sources'])
        self.assertEqual(bound['arguments']['provider'],op['arguments']['provider'])
        units=worker.source_context_windows(s,bound['arguments']['context_refs'])
        self.assertEqual(len(units),1);self.assertEqual(units[0]['path'],'src/lion_studio/web/renderer.js')
        self.assertEqual(units[0]['source_observation_id'],acquired['id'])
        self.assertTrue(units[0]['read_only'])
        self.assertEqual(receipt['authority_effect'],'NONE');self.assertIn('NEED_NOT_RESOLVED',receipt['qualification'])
        self.assertEqual(worker.work_scope(s,bound)['id'],op['arguments']['obligation_id'])
        self.assertIsNotNone(worker.recipient_input_need(s,op['arguments']['obligation_id']))

    def test_capture_revalidates_readonly_input_and_does_not_expand_editable_files(self):
        h,s,op,bound,receipt,binding,acquired=self.capture()
        self.assertEqual([r['path'] for r in binding['files']],['src/lion_studio/web/scene-controls.js'])
        self.assertEqual(len(binding['context_input_windows']),1)
        self.assertEqual(binding['context_input_windows'][0]['path'],'src/lion_studio/web/renderer.js')
        self.assertTrue(binding['context_input_windows'][0]['read_only'])
        self.assertEqual(s['source_effect'],'NONE')

    def test_real_worker_preparation_routes_complete_literal_input_without_dispatch_or_need_resolution(self):
        h,s,op,bound,receipt,binding,acquired=self.capture()
        models=loops.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        service._current=Mock();service._event=Mock()
        s['state']='REASONING';s['active_call']=None;s['pending']=deepcopy(op)
        original=deepcopy(s['source_workflow']['input_needs']);budget=deepcopy(s['budget'])
        call=service._prepare_call(s)
        self.assertNotIn('admission_failure',call);self.assertEqual(call['purpose'],'SOURCE_WORKER')
        self.assertEqual(s['pending']['arguments']['sources'],op['arguments']['sources'])
        data=prompt_data(call['prompt'])
        ref=receipt['added_context_refs'][0]
        self.assertEqual(data['refs'][ref],acquired['result']['content'])
        self.assertEqual(data['files'][0]['content'],binding['files'][0]['content'])
        self.assertEqual(call['worker_binding']['context_input_windows'],binding['context_input_windows'])
        self.assertEqual(call['worker_binding']['operation_digest'],digest(s['pending']))
        self.assertEqual(s['source_workflow']['input_needs'],original);self.assertEqual(s['budget'],budget)
        self.assertEqual(len(s['source_input_bindings']),1);self.assertEqual(models.calls,[])
        self.assertEqual(s['source_effect'],'NONE');self.assertFalse(s.get('declared_outcome_verified',False))

    def test_an_older_cached_page_is_not_selected_as_a_new_delivery(self):
        s,op,reported,acquired=self.prefix()
        at=next(i for i,r in enumerate(s['observations']) if r['id']==reported['id'])
        s['observations']=s['observations'][:at+1]
        bound,receipt=worker.bind_requested_input(s,op)
        self.assertIsNone(receipt);self.assertEqual(bound,op)
        with self.assertRaisesRegex(ValueError,'INPUT_UNCHANGED'):worker.work_scope(s,bound)

    def test_tampered_source_fact_cannot_be_delivered(self):
        s,op,reported,acquired=self.prefix()
        next(r for r in s['observations'] if r['id']==acquired['id'])['fact_digest']='0'*64
        bound,receipt=worker.bind_requested_input(s,op)
        self.assertIsNone(receipt);self.assertEqual(bound,op)

    def test_changed_source_pin_cannot_be_delivered(self):
        s,op,reported,acquired=self.prefix();s['source_pins']['src/lion_studio/web/renderer.js']='0'*64
        bound,receipt=worker.bind_requested_input(s,op)
        self.assertIsNone(receipt);self.assertEqual(bound,op)

    def test_no_path_is_guessed_from_an_opaque_or_different_reported_need(self):
        for requested in (None,['src/lion_studio/web/scene-controls.css']):
            with self.subTest(requested=requested):
                s,op,_,_=self.prefix()
                entry=s['source_workflow']['input_needs'][op['arguments']['obligation_id']]
                entry['requested_paths']=requested
                bound,receipt=worker.bind_requested_input(s,op)
                self.assertIsNone(receipt);self.assertEqual(bound,op)

    def test_existing_explicit_fresh_context_is_kept_exactly_without_another_binding(self):
        s,op,_,_=self.prefix();bound,receipt=worker.bind_requested_input(s,op)
        original=deepcopy(bound);again,new=worker.bind_requested_input(s,bound)
        self.assertIsNone(new);self.assertEqual(again,original)

    def test_existing_explicit_fresh_editable_window_is_kept_exactly(self):
        s,op,_,acquired=self.prefix()
        selected=acquired['operation']['arguments']
        op['arguments']['sources'].append({k:v for k,v in selected.items() if k!='artifact_id'})
        before=deepcopy(op);bound,receipt=worker.bind_requested_input(s,op)
        self.assertIsNone(receipt);self.assertEqual(bound,before)

    def test_reference_limit_is_not_raised_and_selected_references_are_not_removed(self):
        s,op,_,_=self.prefix()
        op['arguments']['context_refs']=['/input_context/operator_context/item'+str(i) for i in range(8)]
        before=deepcopy(op);bound,receipt=worker.bind_requested_input(s,op)
        self.assertIsNone(receipt);self.assertEqual(bound,before)

    def test_legacy_or_revised_work_does_not_receive_a_stale_dependency_binding(self):
        for mode in ('legacy','revision'):
            with self.subTest(mode=mode):
                s,op,_,_=self.prefix()
                if mode=='legacy':s.pop('coordination_policy')
                else:next(r for r in s['goal_agenda']['obligations'] if r['id']==op['arguments']['obligation_id'])['description']+=' Revised scope.'
                bound,receipt=worker.bind_requested_input(s,op)
                self.assertIsNone(receipt);self.assertEqual(bound,op)

    def test_unadmitted_editable_path_is_not_repaired_by_readonly_delivery(self):
        s,op,_,_=self.prefix()
        op['arguments']['sources'][0]['path']='other.js'
        bound,receipt=worker.bind_requested_input(s,op)
        self.assertIsNone(receipt);self.assertEqual(bound,op)
        with self.assertRaisesRegex(ValueError,'WORK_SCOPE'):worker.work_scope(s,bound)

    def test_already_received_units_cannot_discharge_the_same_need_again(self):
        s,op,_,_=self.prefix();bound,receipt=worker.bind_requested_input(s,op)
        entry=s['source_workflow']['input_needs'][op['arguments']['obligation_id']]
        for unit in worker.source_context_windows(s,bound['arguments']['context_refs']):
            entry['delivered_input_windows'].append({'path':unit['path'],'file_sha256':unit['sha256'],
                'original_sha256':unit['original_sha256'],'start_offset':unit['start_offset'],'end_offset':unit['end_offset'],
                'selection':unit['selection'],'whole_file':unit['whole_file']})
        again,new=worker.bind_requested_input(s,op)
        self.assertIsNone(new);self.assertEqual(again,op)
        with self.assertRaisesRegex(ValueError,'INPUT_UNCHANGED'):worker.work_scope(s,again)

    def test_symbols_are_exact_current_static_hints_and_never_an_editable_scope_extension(self):
        h,s,op,bound,receipt,binding,acquired=self.capture();before=deepcopy(binding)
        view=worker.source_symbol_view(s,binding)
        self.assertIsNotNone(view);self.assertLessEqual(len(canonical(view)),500)
        rows={row[0]:row for row in view['rows']}
        self.assertIn('function drawOrientation',rows['src/lion_studio/web/scene-controls.js'][2])
        self.assertIn('class CanvasScene',rows['src/lion_studio/web/renderer.js'][2])
        self.assertEqual(rows['src/lion_studio/web/scene-controls.js'][1],0)
        self.assertIsNone(rows['src/lion_studio/web/renderer.js'][1])
        for selected,_,needles,_ in view['rows']:
            exact={r['needle'] for o in s['observations'] if o['result'].get('path')==selected
                for r in o['result'].get('source_navigation',{}).get('items',[])}
            self.assertTrue(set(needles)<=exact)
        self.assertIn('NOT_SOURCE_CONTENT_OR_PROOF',view['qualification']);self.assertEqual(binding,before)

    def test_symbol_metadata_does_not_rewrite_selected_source_or_explicit_references(self):
        h,s,op,bound,receipt,binding,acquired=self.capture()
        packet=worker.literal_packet(worker.task_data(s,bound,binding),binding['files'])
        self.assertEqual(packet['files'],binding['files'])
        self.assertEqual(packet['goal'],s['goal']);self.assertEqual(packet['criteria'],s['criteria'])
        self.assertEqual(packet['refs'][receipt['added_context_refs'][0]],acquired['result']['content'])
        self.assertEqual(packet['source_symbols'],worker.source_symbol_view(s,binding))
        legacy=deepcopy(s);legacy.pop('coordination_policy')
        self.assertIsNone(worker.source_symbol_view(legacy,binding))

    def test_file_change_after_binding_is_still_refused_before_an_answer_can_be_retained(self):
        h,s,op,bound,receipt,binding,_=self.capture()
        p=h.root/'src/lion_studio/web/renderer.js';original=p.read_bytes();p.write_bytes(original+b'\n// concurrent save\n')
        with self.assertRaisesRegex(ValueError,'CONTEXT_SOURCE_CHANGED'):
            worker.accept(s,bound,binding,'{"edits":[],"needs":[]}',ProblemTools(h.owner.source))
        self.assertEqual(p.read_bytes(),original+b'\n// concurrent save\n');self.assertEqual(s['source_effect'],'NONE')

    def test_readonly_input_does_not_create_an_additional_patch_file_index(self):
        h,s,op,bound,receipt,binding,_=self.capture()
        with self.assertRaises(ValueError):
            worker.accept(s,bound,binding,json.dumps({'edits':[{'file':1,'match':'x','replacement':'changed'}],'needs':[]}),ProblemTools(h.owner.source))
        self.assertEqual(len(binding['files']),1);self.assertEqual(s['source_effect'],'NONE')

    def test_no_change_with_missing_input_gets_acquisition_guidance_without_completion(self):
        h,s,op,bound,receipt,binding,_=self.capture();tools=Mock()
        before=deepcopy(s)
        result=worker._retain(s,binding,{},None,tools,needs=['src/lion_studio/web/renderer.js'])
        self.assertIn('ACQUIRE_AND_DELIVER_REPORTED_INPUT',result['next'])
        self.assertEqual(result['status'],'NO_CHANGES_PROPOSED');self.assertEqual(s,before);tools.run.assert_not_called()
        done=worker._retain(s,binding,{},None,tools,needs=[])
        self.assertIn('CHECK_CURRENT_CANDIDATE',done['next'])

    def test_oversized_required_input_is_not_clipped_or_marked_delivered_by_a_pure_refusal(self):
        h,s,op,bound,receipt,binding,acquired=self.capture()
        s['context']['operator_context']['huge_selected']='Literal required input. '*600
        ref='/input_context/operator_context/huge_selected';op['arguments']['context_refs']=[ref];op['arguments']['provider']='SAAS'
        compiled,_=worker.bind_requested_input(s,op)
        captured=worker.capture(s,compiled,h.owner.source)
        packet=worker.literal_packet(worker.task_data(s,compiled,captured),captured['files'])
        self.assertEqual(packet['refs'][ref],s['context']['operator_context']['huge_selected'])
        models=loops.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        service._current=Mock();service._event=Mock()
        s['state']='REASONING';s['pending']=deepcopy(op);s['active_call']=None
        count=s['model_calls'];need=deepcopy(s['source_workflow']['input_needs'])
        call=service._prepare_call(s)
        self.assertIn('admission_failure',call)
        self.assertEqual(s['model_calls'],count);self.assertEqual(models.calls,[])
        self.assertEqual(s['source_workflow']['input_needs'],need);self.assertEqual(s['source_effect'],'NONE')
        self.assertIn(ref,s['pending']['arguments']['context_refs'])

if __name__=='__main__':unittest.main()
