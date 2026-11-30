"""Recorded I62 endpoint refusals and exact SaaS worker admission; no replay."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from lion_studio import problem_spans as spans, problem_worker as worker, problem_generation as generation
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_ranges import select
from lion_studio.problem_solving import saas_preflight
import test_problem_loop_r16_9_24 as loops


class LiteralBoundaryTests(unittest.TestCase):
    def witness(self):
        raw=(Path(__file__).parent/'fixtures/problem_literal_boundary_i62.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'0251f8efaa6bffef41f809e7674419e71a1dada07080cefcc9a8f862f637c5f4')
        return json.loads(raw)

    def css_attempt(self,identifier):
        return next(a for a in self.witness()['attempts'] if a['id']==identifier)

    def test_repeated_media_endpoint_remains_refused_with_exact_repair_facts(self):
        a=self.css_attempt('tiger-c32cd8f83b6507e72617f3c3ea5212befc4999a4')
        files=deepcopy(a['worker_binding']['files']);before=deepcopy(files)
        value=json.loads(a['answer'])
        with self.assertRaises(spans.SpanBindingError) as caught:spans.resolve_literal(value,files)
        detail=caught.exception.diagnostic
        self.assertEqual(detail['match'],value['edits'][0]['match'])
        self.assertEqual(detail['end_match'],value['edits'][0]['end_match'])
        self.assertEqual(detail['selected_end_occurrences'],2)
        self.assertEqual(len(detail['captured_end_offsets']),2)
        self.assertEqual(files,before)
        # An explicit new proposal can replace only the full original literal.
        # The host does not delete the invalid endpoint on the model's behalf.
        repaired=deepcopy(value);repaired['edits'][0].pop('end_match')
        replacements,_=spans.resolve_literal(repaired,files)
        lo,hi,new=replacements[files[0]['path']][0]
        self.assertEqual(hi-lo,len(value['edits'][0]['match']))
        self.assertEqual(new,value['edits'][0]['replacement'])

    def test_repeated_actual_endpoint_is_not_rebound_to_nearest_brace(self):
        a=self.css_attempt('tiger-2991d1ab0958354ce1533a3f325905a59d9ba9ab')
        files=a['worker_binding']['files'];value=json.loads(a['answer'])
        with self.assertRaises(spans.SpanBindingError) as caught:spans.resolve_literal(value,files)
        d=caught.exception.diagnostic;content=files[0]['content'];base=files[0]['start_offset']
        self.assertGreater(d['selected_end_occurrences'],1)
        self.assertEqual(d['selected_end_occurrences'],content.count('}'))
        self.assertEqual(d['captured_end_offsets'],[base+i for i,c in enumerate(content) if c=='}'][:8])
        self.assertIn('NO_PATCH_ADOPTED',d['qualification'])

    def test_absent_endpoint_exposes_zero_occurrences_and_never_uses_file_end(self):
        row={'path':'component.css','source_index':0,'content':'.button{color:red}',
            'start_offset':41,'end_offset':59,'new_file':False}
        value={'edits':[{'file':0,'match':'.button{','end_match':'.missing{',
            'replacement':'.button{color:blue}'}],'needs':[]}
        with self.assertRaises(spans.SpanBindingError) as caught:spans.resolve_literal(value,[row])
        self.assertEqual(caught.exception.diagnostic['selected_end_occurrences'],0)
        self.assertEqual(caught.exception.diagnostic['captured_end_offsets'],[])

    def actual_packet(self):
        w=self.witness();state=deepcopy(w['state'])
        at=next(i for i,o in enumerate(state['observations'])
            if o['operation']['capability']=='source.worker'
            and o['result'].get('actual_characters')==6770)
        operation=deepcopy(state['observations'][at]['operation'])
        state['observations']=state['observations'][:at]
        state['source_workflow'].pop('input_needs',None)
        a=self.css_attempt('tiger-c32cd8f83b6507e72617f3c3ea5212befc4999a4')
        files=deepcopy(a['worker_binding']['files']);page=select(files[0]['content'],operation['arguments']['sources'][0],require_end=True)
        files[0].update({k:page[k] for k in ('content','start_offset','end_offset','start_line','end_line','total_lines')})
        binding={'files':files,'artifact_id':'implementation','work_obligation':deepcopy(next(
            o for o in state['goal_agenda']['obligations'] if o['id']==operation['arguments']['obligation_id']))}
        return state,worker.literal_packet(worker.task_data(state,operation,binding),files)

    def service(self,goal):
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.service([])
        state=service.prepare({'id':'literal-admission-private','description':goal,'criteria':[],
            'acceptance_policy':'GOAL_OBLIGATIONS_V1','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':generation.POLICY})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        return service,state

    def test_actual_complete_css_window_is_admitted_without_changing_selected_inputs(self):
        old,data=self.actual_packet();before=deepcopy(data)
        service,state=self.service(old['goal'])
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Worker kodu',
            instruction=spans.LITERAL_SAAS_INSTRUCTION,data=data,max_tokens=4096)
        self.assertNotIn('admission_failure',call)
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        actual=prompt_data(call['prompt'])
        for field in ('goal','task','files','criteria','refs','work_obligation','review_feedback','feedback'):
            self.assertEqual(actual[field],data[field],field)
        self.assertEqual(actual['files'][0]['content'],data['files'][0]['content'])
        self.assertEqual(len(actual['files'][0]['content']),1500)
        self.assertEqual(data,before);self.assertEqual(service.models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')
        projection=call.get('input_projection')or call['transport_projection']
        self.assertEqual(projection['external_send_count'],0)

    def test_full_oversized_file_is_still_refused_without_dispatch_or_clipping(self):
        old,data=self.actual_packet()
        a=self.css_attempt('tiger-c32cd8f83b6507e72617f3c3ea5212befc4999a4')
        data['files']=deepcopy(a['worker_binding']['files']);before=deepcopy(data)
        service,state=self.service(old['goal'])
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Worker kodu',
            instruction=spans.LITERAL_SAAS_INSTRUCTION,data=data,max_tokens=4096)
        self.assertEqual(call['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(data,before);self.assertEqual(service.models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')

    def test_projection_preserves_selected_history_and_all_critic_blockers(self):
        _,data=self.actual_packet()
        data['refs']={'/problem/source_workspace':{'literal':'selected full history'}}
        data['work_feedback']={'value':{'verdict':'REJECT','blocking_issues':['Preserve keyboard behavior.']}}
        before=deepcopy(data);projected=worker.literal_saas_packet(data)
        for key in ('files','refs','task','work_obligation','work_feedback','goal','criteria','reply_limits'):
            self.assertEqual(projected[key],before[key],key)
        self.assertEqual(data,before)


if __name__=='__main__':unittest.main()
