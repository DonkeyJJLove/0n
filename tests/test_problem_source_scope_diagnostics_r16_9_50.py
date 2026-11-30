"""Actual I59 source-scope failures, bounded diagnostics and complete review transport."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from historical_ui_r50 import source_bytes
from unittest.mock import Mock
from lion_studio import problem_spans as spans,problem_generation as gen
from lion_studio import problem_worker as worker,problem_plan_review as review
from lion_studio import problem_kernel as kernel,problem_reconnaissance as recon
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data
from lion_studio.problem_solving import ProblemSolving,saas_preflight
from lion_studio.problem_tools import ProblemTools,catalog
from lion_studio.store import canonical,digest
import test_problem_loop_r16_9_24 as loops

class SourceScopeDiagnosticsTests(unittest.TestCase):
    def actual(self):
        raw=(Path(__file__).parent/'fixtures/problem_worker_scope_i59.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'ba238dfe48c6d8187653c79fbb1dfc1f98c6e9459a44e0c4558d8d85c5320c81')
        return json.loads(raw)

    def attempt(self,key):
        return next(a for a in self.actual()['attempts'] if a['id']==key)

    def fixture(self):
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        return h

    def actual_sources(self,h,state):
        for name in ('src/lion_studio/web/scene-controls.js','src/lion_studio/web/renderer.js'):
            # This incident is bound to the historical renderer, not today's UI.
            # Current GEOMETRY compatibility is checked independently by
            # test_problem_verification_scope_r16_9_50.GeometryRegressionTests.
            raw=((Path(__file__).parent/'fixtures/renderer_before_r56_670ff959.mjs').read_bytes()
                 if name=='src/lion_studio/web/renderer.js' else source_bytes(name))
            if name=='src/lion_studio/web/renderer.js':
                self.assertEqual(sha256(raw).hexdigest(),'670ff959f1bac412ec07d27107788999b2104b4292e7acc8ef5e956a37b78b48')
            self.assertEqual(sha256(raw).hexdigest(),state['source_pins'][name])
            target=h.root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)

    def test_actual_end_anchor_before_start_is_not_reported_as_an_oversized_span(self):
        a=self.attempt('tiger-136843c9b24e8b6b0f62a7cb530a7cb7b2ad53df')
        files=deepcopy(a['worker_binding']['files']);before=deepcopy(files)
        self.assertEqual(len(files[0]['content']),1200)
        with self.assertRaises(spans.SpanBindingError) as caught:
            spans.resolve_literal(json.loads(a['answer']),files)
        detail=caught.exception.diagnostic
        self.assertEqual(detail['kind'],'END_BOUNDARY_PRECEDES_MATCH_END')
        self.assertEqual((detail['match_start_offset'],detail['match_end_offset'],detail['end_match_start_offset']),(937,1177,883))
        self.assertEqual(detail['span_characters'],-54);self.assertEqual(detail['max_span_characters'],1800)
        self.assertIn('precedes',str(caught.exception));self.assertEqual(files,before)

    def test_actual_missing_match_keeps_exact_negative_locations_and_never_becomes_a_patch(self):
        a=self.attempt('tiger-d3684a47e1ac616ecaab727c31b0f466090f5daa')
        with self.assertRaises(spans.SpanBindingError) as caught:
            spans.resolve_literal(json.loads(a['answer']),a['worker_binding']['files'])
        self.assertEqual(caught.exception.diagnostic['selected_occurrences'],0)
        self.assertEqual(caught.exception.diagnostic['captured_match_offsets'],[])

    def test_real_oversized_span_is_distinguished_and_still_refused(self):
        files=[{'path':'sample.py','content':'A'+'x'*1800+'Z','start_offset':700,'new_file':False}]
        value={'edits':[{'file':0,'match':'A','end_match':'Z','replacement':'changed'}],'needs':[]}
        with self.assertRaises(spans.SpanBindingError) as caught:spans.resolve_literal(value,files)
        d=caught.exception.diagnostic
        self.assertEqual(d['kind'],'REPLACEMENT_SPAN_TOO_LARGE')
        self.assertEqual((d['match_start_offset'],d['end_match_start_offset'],d['span_characters']),(700,2501,1801))
        self.assertEqual(d['max_span_characters'],1800)

    def test_boundary_inside_match_is_an_order_error_even_when_span_is_positive(self):
        files=[{'path':'sample.py','content':'ABCDE','start_offset':10,'new_file':False}]
        with self.assertRaises(spans.SpanBindingError) as caught:
            spans.resolve_literal({'edits':[{'file':0,'match':'ABC','end_match':'B','replacement':'X'}],'needs':[]},files)
        self.assertEqual(caught.exception.diagnostic['kind'],'END_BOUNDARY_PRECEDES_MATCH_END')
        self.assertEqual(caught.exception.diagnostic['span_characters'],1)

    def test_exact_1800_character_boundary_remains_accepted_and_exclusive(self):
        content='A'+'x'*1799+'Ztail'
        files=[{'path':'sample.py','content':content,'start_offset':40,'new_file':False}]
        edits,receipt=spans.resolve_literal({'edits':[{'file':0,'match':'A','end_match':'Ztail','replacement':'updated'}],'needs':[]},files)
        self.assertEqual(edits,{'sample.py':[(40,1840,'updated')]})
        self.assertEqual(content[edits['sample.py'][0][1]-40:],'Ztail')
        self.assertEqual(receipt['authority_effect'],'NONE')

    def test_literal_schema_limits_and_nonunique_end_guards_remain_unchanged(self):
        files=[{'path':'sample.py','content':'A Z Z','start_offset':0,'new_file':False}]
        schema=spans.literal_schema(files)['properties']['edits']
        self.assertEqual(schema['maxItems'],4)
        self.assertEqual(schema['items']['properties']['match']['maxLength'],240)
        self.assertEqual(schema['items']['properties']['replacement']['maxLength'],4000)
        self.assertEqual(spans.REPLACE_CHARACTERS,1800)
        with self.assertRaisesRegex(ValueError,'UNIQUE_CAPTURED_BOUNDARY'):
            spans.resolve_literal({'edits':[{'file':0,'match':'A','end_match':'Z','replacement':'x'}],'needs':[]},files)

    def test_actual_duplicate_path_request_stays_rejected_without_state_or_source_changes(self):
        w=self.actual();state=deepcopy(w['state']);h=self.fixture();self.actual_sources(h,state)
        before=deepcopy(state)
        op=next(r['operation'] for r in state['observations'] if r['operation']['capability']=='source.worker'
            and str(r['result'].get('reason','')).startswith('PROBLEM_WORKER_DUPLICATE_PATH'))
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_DUPLICATE_PATH'):
            worker.capture(state,op,h.owner.source)
        self.assertEqual(state,before)
        self.assertEqual(state['source_effect'],'NONE')
        for name in ('src/lion_studio/web/scene-controls.js','src/lion_studio/web/renderer.js'):
            self.assertEqual(sha256((h.root/name).read_bytes()).hexdigest(),state['source_pins'][name])

    def test_both_worker_port_views_explain_one_editable_window_per_path(self):
        state=deepcopy(self.actual()['state'])
        supplied=gen.packet(state,{},'SAAS',gen.focus(state),8)
        direction=gen.direction_packet(state,supplied)
        self.assertIn('per path',direction['interfaces']['source.worker']['sources*']['items'])
        referenced=gen.reference_packet(state,direction)
        self.assertIn('one per path',referenced['interfaces']['source.worker'])
        self.assertIn('context_refs',referenced['interfaces']['source.worker'])
        local=gen.packet(state,{},'LOCAL',gen.focus(state))
        self.assertIn('per path',local['interfaces']['source.worker']['sources*']['description'])

    def test_real_long_navigation_exposes_all_exact_declaration_search_literals_in_same_bound(self):
        state=self.actual()['state']
        observed=next(r for r in state['observations'] if r['operation']['capability']=='source.read'
            and r['result'].get('path')=='src/lion_studio/web/scene-controls.js')
        nav=observed['result']['source_navigation'];before=deepcopy(nav)
        value=gen.navigation_view(nav,'/retained/navigation')
        declarations=list(dict.fromkeys(r['needle'] for r in nav['items'] if r['kind']=='declaration'))
        self.assertEqual(len(declarations),10)
        self.assertEqual(value['declarations'],declarations)
        self.assertTrue(value['declarations_complete']);self.assertFalse(value['complete'])
        self.assertEqual(value['read'],'/retained/navigation');self.assertLessEqual(len(canonical(value)),800)
        self.assertIn('NOT_SOURCE_COVERAGE_OR_PROOF',value['qualification']);self.assertEqual(nav,before)

    def test_small_navigation_keeps_exact_existing_representation(self):
        nav=gen.navigation('def actual_name():\n    return 1\n','sample.py')
        self.assertLessEqual(len(canonical(nav)),800)
        self.assertEqual(gen.navigation_view(nav,'/retained/navigation'),nav)

    def test_many_python_declarations_are_explicitly_incomplete_and_never_over_budget(self):
        text='\n'.join('def function_'+str(i)+'():\n    return '+str(i) for i in range(100))
        nav=gen.navigation(text,'sample.py');self.assertTrue(nav['complete'])
        value=gen.navigation_view(nav,'/retained/navigation')
        self.assertLessEqual(len(canonical(value)),800)
        self.assertFalse(value['declarations_complete']);self.assertFalse(value['complete'])
        self.assertLess(len(value['declarations']),100)
        self.assertTrue(all(needle in text for needle in value['declarations']))

    def test_navigation_alone_cannot_discharge_the_literal_source_prerequisite(self):
        h=self.fixture();(h.root/'sample.py').write_text('\n'.join('def function_'+str(i)+'():\n    return 1' for i in range(50)),encoding='utf-8')
        state=kernel.create('scope-navigation-private','Inspect source.',{'source_index':[{'path':'sample.py'}]},catalog())
        state['coordination_policy']=gen.POLICY
        op={'capability':'source.search','arguments':{'path':'sample.py','needle':'unseen_identifier'}}
        result=ProblemTools(h.owner.source).run(state,op);kernel.observe(state,op,result,observer='deterministic:source.search')
        self.assertEqual(result['matches'],[]);self.assertTrue(gen.source_inspection_required(state))
        self.assertEqual(state['artifacts'],{});self.assertEqual(state['source_effect'],'NONE')

    def test_actual_selected_source_remains_literal_when_its_navigation_is_compacted(self):
        state=deepcopy(self.actual()['state'])
        at=next(i for i,r in enumerate(state['observations']) if r['operation']['capability']=='source.read'
            and r['result'].get('path')=='src/lion_studio/web/scene-controls.js')
        observed=state['observations'][at];state['observations']=state['observations'][:at+1]
        state['source_workflow']['input_needs']={}
        value=recon.latest_delivery(state)
        self.assertEqual(value['result']['content'],observed['result']['content'])
        self.assertEqual(len(value['result']['content']),1200)
        self.assertEqual(value['result']['source_navigation']['declarations'],
            [r['needle'] for r in observed['result']['source_navigation']['items'] if r['kind']=='declaration'])
        self.assertEqual(state['source_effect'],'NONE')

    def test_actual_repaired_plan_now_fits_saas_without_altering_any_literal_meaning(self):
        w=self.actual();state=deepcopy(w['state']);before=deepcopy(state)
        a=next(a for a in w['attempts'] if a['purpose']=='PLAN_REVIEW' and a['provider']=='LOCAL')
        old=next(r for r in state['input_routing'] if r['purpose']=='PLAN_REVIEW')
        self.assertEqual(old['reason']['transport_preflight']['characters'],7299)
        data=prompt_data(a['prompt']);untouched=deepcopy(data)
        text,contract=cognitive_prompt(review.GENERATION_INSTRUCTION,data,mission_id=state['program']['mission_id'],
            call_id=a['id'],provider='SAAS',recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(a['role'])[:24],operator_goal=state['goal'])
        measured=saas_preflight(state,{'id':a['id'],'purpose':'PLAN_REVIEW','role':a['role'],
            'prompt':text,'context_digest':digest({'data':data,'contract':contract})})
        self.assertLessEqual(measured['characters'],7000)
        self.assertEqual(prompt_data(text),untouched);self.assertEqual(data,untouched);self.assertEqual(state,before)

    def test_real_call_builder_admits_the_full_repaired_plan_on_saas_with_no_model_dispatch(self):
        w=self.actual();state=deepcopy(w['state']);h=self.fixture();models=loops.Models([])
        service=ProblemSolving(h.owner,models=models,background=False)
        service._current=Mock();service._event=Mock()
        a=next(a for a in w['attempts'] if a['purpose']=='PLAN_REVIEW' and a['provider']=='LOCAL')
        index=next(i for i,c in enumerate(state['calls']) if c['id']==a['id'])
        state['calls']=state['calls'][:index];state['model_calls']=len(state['calls']);state['active_call']=None;state['state']='REASONING'
        at=next(i for i,r in enumerate(state['observations']) if r['operation']['capability']=='goal.revise')
        state['observations']=state['observations'][:at+1];state['source_workflow']['input_needs']={}
        budget=deepcopy(state['budget']);count=state['model_calls']
        state['model_plan_reviews'].pop(state['goal_agenda']['plan_digest'],None)
        call=service._plan_review_call(state)
        self.assertNotIn('admission_failure',call);self.assertEqual(call['provider'],'SAAS')
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(prompt_data(call['prompt']),prompt_data(a['prompt']))
        self.assertEqual(state['model_calls'],count+1);self.assertEqual(state['budget'],budget)
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

if __name__=='__main__':unittest.main()
