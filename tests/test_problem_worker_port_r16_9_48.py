"""Bounded worker representation and failed-work/availability separation."""
from copy import deepcopy
import json
import unittest

from lion_studio import problem_spans as spans, problem_kernel as kernel, problem_agenda as agenda
from lion_studio import problem_reconnaissance as recon, problem_worker as worker
from lion_studio.cognitive_prompt import cognitive_prompt
from lion_studio.store import digest
import test_problem_collaboration_r16_9_27 as fixtures


class WorkerPortTests(unittest.TestCase):
    def files(self):
        return [{'source_index':0,'path':'a.js','content':'// retained\n'*300+'const answer=1;\n','start_offset':0},
            {'source_index':1,'path':'b.css','content':'.panel { width: 166px; }\n','start_offset':13}]

    def test_compact_table_preserves_every_captured_byte_and_coordinate(self):
        files=self.files();original=spans.table(files);view=spans.compact_table(files)
        restored=[]
        for cells in view['rows']:
            row=dict(zip(view['columns'],cells));row['path']=view['source_paths'][row['source_index']];restored.append(row)
        self.assertEqual(restored,original)
        self.assertEqual(view['table_digest'],digest(original))
        self.assertLess(len(json.dumps(view)),len(json.dumps(original)))

    def test_small_schema_is_independent_of_number_of_range_pairs(self):
        files=self.files();view=spans.compact_table(files);schema=spans.single_schema(view)
        self.assertEqual(schema['properties']['edits']['items']['properties']['span']['enum'],list(range(len(view['rows']))))
        self.assertLess(len(json.dumps(schema)),1000)
        self.assertEqual(schema['properties']['edits']['maxItems'],4)

    def test_single_literal_resolves_to_original_owner_coordinates(self):
        files=self.files();view=spans.compact_table(files)
        selected=next(row[0] for row in view['rows'] if row[1]==1)
        patch,receipt=spans.resolve_single({'edits':[{'span':selected,'match':'166px','replacement':'332px'}],'needs':[]},files)
        start=13+files[1]['content'].index('166px')
        self.assertEqual(patch,{'b.css':[(start,start+5,'332px')]})
        self.assertEqual(receipt['policy'],spans.SINGLE_POLICY)
        self.assertEqual(receipt['span_table_digest'],digest(spans.table(files)))

    def test_invalid_addresses_duplicate_matches_and_mixed_carriers_fail_closed(self):
        files=self.files()
        for edit in [{'span':True,'match':'x','replacement':'y'},
                {'span':1000,'match':'x','replacement':'y'},
                {'span':-1,'match':'x','replacement':'y'},
                {'span':0,'match':'retained','replacement':'x'},
                {'span':0,'match':'','replacement':'x','end_span':1}]:
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                spans.resolve_single({'edits':[edit],'needs':[]},files)

    def test_wrong_span_reports_location_facts_without_rebinding_the_edit(self):
        files=self.files();before=deepcopy(files)
        actual=next(row['id'] for row in spans.table(files) if row['source_index']==1)
        with self.assertRaises(spans.SpanBindingError) as raised:
            spans.resolve_single({'edits':[{'span':0,'match':'166px','replacement':'332px'}],'needs':[]},files)
        error=raised.exception
        self.assertEqual(str(error),'PROBLEM_SPAN_MATCH_NOT_UNIQUE_OR_ABSENT')
        self.assertEqual(error.diagnostic['selected_occurrences'],0)
        self.assertEqual(error.diagnostic['unique_match_span_ids'],[actual])
        self.assertEqual(error.diagnostic['span_table_digest'],digest(spans.table(files)))
        self.assertEqual(files,before)

    def test_runtime_measures_and_generates_with_same_single_span_grammar(self):
        import test_local_model_invocations_r16_9_2 as inv
        f=inv.LocalModelInvocationTests();f.setUp();self.addCleanup(f.doCleanups)
        f.context_tokens=8192
        view=spans.compact_table(self.files())
        prompt,_=cognitive_prompt(spans.SINGLE_INSTRUCTION,{'edit_spans':view},mission_id='mission',call_id='single-worker',provider='LOCAL')
        f.response['choices']=[{'message':{'content':'{"edits":[],"needs":[]}'},'finish_reason':'stop'}]
        result=f.bridge.invoke_model({**f.arguments('single-worker'),'message':prompt,'instruction_profile':'SOURCE_WORKER_V5'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=f.generations()[0][2];measured=next(data for _,path,data in f.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],spans.single_schema(view))

    def fixture(self):
        h=fixtures.CollaborationTests();self.addCleanup(h.doCleanups)
        fixture,state,tools=h.source({'a.py':'VALUE=1\n','b.py':'OTHER=2\n'})
        state['acceptance_policy']=agenda.POLICY
        state['planning_review_policy']='MODEL_PLAN_REVIEW_V1'
        agenda.plan(state,{'obligations':[
            {'id':'a','kind':'IMPLEMENTATION','artifact_id':'code','description':'Change a','paths':['a.py']},
            {'id':'b','kind':'IMPLEMENTATION','artifact_id':'code','description':'Change b','paths':['b.py']},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'code','description':'Observe both requested results'}]})
        h.patch(state,tools,'VALUE=1','VALUE=3','a.py')
        return h,fixture,state,tools

    def test_negative_bound_worker_is_not_erased_by_unchanged_source_availability(self):
        _,_,state,tools=self.fixture()
        read={'capability':'source.read','arguments':{'path':'b.py'}}
        kernel.observe(state,read,tools.run(state,read),observer='deterministic:source.read')
        row=state['goal_agenda']['obligations'][1]
        op={'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':'b','sources':[{'path':'b.py','selection':'CURRENT_FILE'}]},
            'work_obligation_digest':digest(row)}
        kernel.observe(state,op,{'status':'REJECTED','reason':'RUNTIME_LOCAL_CONTEXT_EXHAUSTED: input=9000 context=8192'},observer='deterministic:model_result_validation')
        self.assertEqual(next(r for r in agenda.view(state)['obligations'] if r['id']=='b')['status'],'PROPOSED')
        self.assertTrue(recon.construction_missing(state,'code'))
        frontier=recon.construction_frontier(state)
        last=next(r for r in frontier['work'] if r['obligation_id']=='b')['last_worker_attempt']
        self.assertEqual(last['status'],'REJECTED');self.assertIn('CONTEXT_EXHAUSTED',last['reason'])
        kernel.observe(state,op,{'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        self.assertFalse(recon.construction_missing(state,'code'))
        self.assertFalse(agenda.view(state)['declared_outcome_verified'])

    def test_old_work_refusal_does_not_bind_to_revised_work(self):
        _,_,state,_=self.fixture();row=state['goal_agenda']['obligations'][0]
        op={'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':'a'},'work_obligation_digest':digest(row)}
        kernel.observe(state,op,{'status':'FAILED','reason':'Old scope'},observer='deterministic:worker_patch_binding')
        self.assertIsNotNone(recon.last_work_attempt(state,row))
        agenda.revise(state,{'reason':'A different implementation tactic','obligations':[{**row,'description':'A revised work meaning'}]})
        revised=state['goal_agenda']['obligations'][0]
        self.assertIsNone(recon.last_work_attempt(state,revised))


if __name__=='__main__':unittest.main()
