"""Exact I55 source-window and literal-prefix failures; no actual call replay."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from lion_studio import problem_kernel as kernel,problem_recovery as recovery
from lion_studio import problem_generation as gen,problem_spans as spans,problem_worker as worker
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_tools import ProblemTools,catalog
from lion_studio.problem_solving import ProblemSolving,saas_preflight
import test_problem_loop_r16_9_24 as loops

class ExactBlockTests(unittest.TestCase):
    def actual(self):
        raw=(Path(__file__).parent/'fixtures/problem_exact_blocks_i55.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'5070d93d6e54b5a4f477bf836438c747e17f7a89f7cc36c4937262b93899c159')
        return json.loads(raw)

    def prefix(self):
        w=self.actual();s=deepcopy(w['state'])
        end=next(i for i,r in enumerate(s['observations']) if r['operation']['capability']=='source.read'
            and r['result'].get('start_offset')==1600)
        s['observations']=s['observations'][:end+1]
        return w,s

    def file(self,text,start=17):
        return {'source_index':0,'path':'sample.js','content':text,'start_offset':start,
            'end_offset':start+len(text),'new_file':False}

    def patch(self,**kwargs):
        return {'edits':[{'file':0,'match':'function scale(', 'end_match':'const tail=','replacement':'function scale(v){return v*3;}\n',**kwargs}],'needs':[]}

    def test_actual_delivery_choice_also_has_persistent_labeled_window(self):
        w,s=self.prefix();before=deepcopy(s)
        old=prompt_data(next(a for a in w['attempts'] if a['id']=='tiger-b3f9a519b63e9031277cf770e53f377b1a8c15c1')['prompt'])
        self.assertTrue(any(x.get('start_line')==27 and x.get('end_line')==55 for x in old['source_selections']))
        rows=recovery.frame(s)['pinned_ranges']
        self.assertTrue(any(x['selection'].get('start_line')==27 and x['selection'].get('end_line')==55 for x in rows))
        self.assertTrue(any(x['selection'].get('offset')==1600 for x in rows))
        self.assertEqual(s,before);self.assertEqual(s['source_effect'],'NONE')

    def test_all_actual_search_matches_survive_as_current_exact_choices(self):
        _,s=self.prefix();observed=next(r for r in s['observations'] if r['operation']['capability']=='source.search')
        rows=recovery.frame(s)['pinned_ranges']
        self.assertGreater(len(observed['result']['matches']),1)
        for match in observed['result']['matches']:
            row=next(r for r in rows if r['selection']==match['selection'])
            self.assertEqual(row['search_needle'],'drawOrientation')
            self.assertEqual(row['content_hint'],match['content'][:80])
            self.assertEqual(row['hint_complete'],len(match['content'])<=80)

    def test_changed_source_pin_never_reuses_previous_window(self):
        _,s=self.prefix();selected='src/lion_studio/web/scene-controls.js';s['source_pins'][selected]='f'*64
        self.assertFalse(any(r['selection']['path']==selected for r in recovery.frame(s)['pinned_ranges']))
        self.assertEqual(s['artifacts'],{})

    def test_complete_block_uses_two_captured_anchors_and_preserves_boundary(self):
        text='const before=1;\nfunction scale(v){\n  return v*2;\n}\nconst tail=99;\n'
        row=self.file(text);edits,receipt=spans.resolve_literal(self.patch(),[row])
        lo,hi,new=edits['sample.js'][0]
        current=text[:lo-17]+new+text[hi-17:]
        self.assertEqual(current,'const before=1;\nfunction scale(v){return v*3;}\nconst tail=99;\n')
        self.assertEqual(receipt['policy'],spans.LITERAL_POLICY)
        self.assertEqual(receipt['authority_effect'],'NONE')

    def test_literal_without_endpoint_keeps_exact_prior_semantics(self):
        text='function scale(v){return v*2;}\nconst tail=99;\n'
        value=self.patch(match='v*2',replacement='v*3');value['edits'][0].pop('end_match')
        edits,_=spans.resolve_literal(value,[self.file(text)])
        self.assertEqual(edits['sample.js'],[(17+text.index('v*2'),20+text.index('v*2'),'v*3')])

    def test_endpoint_refuses_ambiguous_missing_reversed_and_oversized_ranges(self):
        for text,end in [
            ('function scale(v){}\nconst tail=1;\nconst tail=2;','const tail='),
            ('function scale(v){}\nconst tail=1;','absent'),
            ('const tail=1;\nfunction scale(v){}','const tail='),
            ('function scale(v){'+('x'*1800)+'}\nconst tail=1;','const tail=')]:
            with self.subTest(text_length=len(text),end=end):
                with self.assertRaises(ValueError):spans.resolve_literal(self.patch(end_match=end),[self.file(text)])
        with self.assertRaises(ValueError):spans.resolve_literal(self.patch(match='',end_match='const tail='),[self.file('')])
        with self.assertRaises(ValueError):spans.resolve_literal(self.patch(end_match=''),[self.file('function scale(v){}\nconst tail=1;')])

    def test_two_anchored_edits_cannot_overlap_or_reach_outside_capture(self):
        text='function scale(v){return v*2;}\nconst tail=1;'
        value=self.patch();value['edits'].append({'file':0,'match':'return v*2;','replacement':'return 0;'})
        with self.assertRaisesRegex(ValueError,'OVERLAP'):spans.resolve_literal(value,[self.file(text)])
        with self.assertRaises(ValueError):spans.resolve_literal(self.patch(end_match='not captured'),[self.file(text)])

    def test_actual_bad_prefix_answer_still_fails_syntax_without_retention_or_writes(self):
        w=self.actual();attempt=next(a for a in w['attempts'] if a['id']=='tiger-29fff7a84c9a56d21f3f26e936b32efaad231652')
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        selected='src/lion_studio/web/scene-controls.js'
        original=(Path(__file__).parent.parent/selected).read_bytes()
        p=h.root/selected;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(original)
        s=kernel.create('bad-prefix-private','Preserve source syntax.',{},catalog())
        tools=ProblemTools(h.owner.source);tools.run(s,{'capability':'source.read','arguments':{'path':selected}})
        op=deepcopy(next(r['operation'] for r in w['state']['observations']
            if attempt['id'] in r.get('ancestry',[]) and r['operation']['capability']=='source.worker'))
        op['arguments'].pop('obligation_id',None);op['arguments'].pop('context_refs',None)
        binding=worker.capture(s,op,tools.source)
        with self.assertRaisesRegex(ValueError,'JAVASCRIPT_SYNTAX'):worker.accept(s,op,binding,attempt['answer'],tools)
        self.assertEqual(s['artifacts'],{});self.assertEqual(s['source_effect'],'NONE');self.assertEqual(p.read_bytes(),original)

    def test_actual_syntax_failure_is_literal_in_next_worker_packet(self):
        w=self.actual();s=deepcopy(w['state'])
        at=next(i for i,r in enumerate(s['observations']) if str(r['result'].get('reason','')).startswith('PROBLEM_JAVASCRIPT_SYNTAX'))
        failed=s['observations'][at];s['observations']=s['observations'][:at+1]
        attempt=next(a for a in w['attempts'] if a['id']=='tiger-d3bb5ca6835be3582a421a885d34bdc877d142c0')
        op=deepcopy(next(r['operation'] for r in w['state']['observations']
            if attempt['id'] in r.get('ancestry',[]) and r['operation']['capability']=='source.worker'))
        binding=deepcopy(attempt['worker_binding']);before=deepcopy(s)
        data=worker.task_data(s,op,binding);packet=worker.literal_packet(data,binding['files'])
        self.assertTrue(any(r.get('failure',{}).get('reason')==failed['result']['reason'] for r in packet['feedback']))
        self.assertEqual(packet['files'],binding['files']);self.assertEqual(packet['goal'],s['goal'])
        self.assertEqual(packet['refs'],data['refs']);self.assertEqual(s,before)

    def test_source_hint_indexes_remain_correct_after_filtering_sibling_write_scope(self):
        _,s=self.prefix();before=deepcopy(s);work=gen.focus(s)['work']
        choice=next(r['selection'] for r in recovery.frame(s)['pinned_ranges']
            if r['selection'].get('start_line')==27 and r['selection'].get('end_line')==55)
        value={'work_focus':{'work':deepcopy(work)},'source_selections':[
            {'path':'outside-work.js','selection':'CURRENT_FILE'},choice],
            'source_selection_hints':[{'selection_index':1,'content_hint':'function drawOrientation(s){','hint_complete':False}],
            'goal':s['goal']}
        packet=gen.reference_packet(s,value)
        self.assertEqual(packet['source_selections'],[choice])
        self.assertEqual(packet['source_selection_hints'][0]['selection_index'],0)
        self.assertEqual(packet['source_selection_hints'][0]['content_hint'],'function drawOrientation(s){')
        self.assertEqual(packet['goal'],s['goal']);self.assertEqual(s,before)

    def test_block_endpoint_flows_through_capture_static_check_and_candidate_only(self):
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        original='function compute(x){\n  return x*2;\n}\nconst preserve=7;\n'
        (h.root/'module.js').write_bytes(original.encode())
        s=kernel.create('block-capture-private','Adjust one function without changing its neighbor.',{},catalog())
        tools=ProblemTools(h.owner.source);tools.run(s,{'capability':'source.read','arguments':{'path':'module.js'}})
        op={'capability':'source.worker','arguments':{'artifact_id':'code','provider':'LOCAL',
            'task':'Adjust compute.','sources':[{'path':'module.js','selection':'CURRENT_FILE'}],'completion':'CONTINUE'}}
        binding=worker.capture(s,op,tools.source)
        value={'edits':[{'file':0,'match':'function compute(', 'end_match':'const preserve=',
            'replacement':'function compute(x){return x*3;}\n'}],'needs':[]}
        result=worker.accept(s,op,binding,json.dumps(value),tools)
        self.assertEqual(result['status'],'PROPOSED')
        self.assertEqual(s['artifacts']['code']['value']['changes'][0]['content'],
            'function compute(x){return x*3;}\nconst preserve=7;\n')
        self.assertEqual((h.root/'module.js').read_bytes(),original.encode())
        self.assertEqual(s['source_effect'],'NONE')

    def test_complete_function_and_following_boundary_have_admitted_saas_port(self):
        w=self.actual();attempt=next(a for a in w['attempts'] if a['id']=='tiger-29fff7a84c9a56d21f3f26e936b32efaad231652')
        data=prompt_data(attempt['prompt']);self.assertIn('/problem/goal_agenda/obligations',data['refs'])
        data['refs']={};data['goal_obligations']=None;data['task']='Implement one bounded change in the supplied function; preserve its callers.'
        files=deepcopy(attempt['worker_binding']['files'])
        boundary='\n  let dockPosition=null,dockDrag=null;'
        full=files[0]['content'];stop=full.index(boundary)+len(boundary)
        files[0]['content']=full[:stop]
        files[0]['end_offset']=files[0]['start_offset']+stop
        files[0]['end_line']=files[0]['start_line']+files[0]['content'].count('\n')
        self.assertTrue(files[0]['content'].endswith(boundary))
        self.assertIn("glyph.append(polygon);",files[0]['content'])
        self.assertGreater(len(files[0]['content']),500)
        data=worker.literal_packet(data,files)
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=loops.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        s=service.prepare({'id':'function-port-private','description':w['state']['goal'],'criteria':[]})['run']
        s=service.start({'id':s['id'],'expected_digest':s['digest']})['run']
        call=service._new_call(s,purpose='SOURCE_WORKER',provider='SAAS',role='Bounded worker',
            instruction=spans.LITERAL_SAAS_INSTRUCTION,data=data,max_tokens=4096,allow_input_handoff=False)
        self.assertNotIn('admission_failure',call)
        self.assertLessEqual(saas_preflight(s,call)['characters'],7000)
        actual=prompt_data(call['prompt'])
        self.assertEqual(actual['files'],files)
        self.assertEqual(actual['work_obligation'],data['work_obligation'])
        self.assertEqual(actual['goal'],w['state']['goal']);self.assertEqual(models.calls,[])
        self.assertEqual(s['source_effect'],'NONE')

if __name__=='__main__':unittest.main()
