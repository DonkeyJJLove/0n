"""Actual SaaS cross-work refusals and a read-only companion byte channel."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio import problem_generation as gen,problem_agenda as agenda,problem_worker as worker
from lion_studio import problem_kernel as kernel,problem_spans as spans
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data
from lion_studio.problem_solving import ProblemSolving,model_projection,saas_preflight
from lion_studio.problem_semantics import build
from lion_studio.store import digest


class WorkerContextScopeTests(unittest.TestCase):
    def service(self,goal='Construct the requested behavior in the two files.'):
        import test_problem_loop_r16_9_24 as fixtures
        h=fixtures.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=fixtures.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'read-only-context-scope','description':goal,
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        return h,service,models,state

    def test_real_counterexample_shows_only_the_focused_write_choices_and_keeps_full_literals_within_wire_budget(self):
        actual=json.loads((Path(__file__).parent/'fixtures/problem_worker_scope_i38.json').read_text(encoding='utf-8'))
        self.assertGreaterEqual(len(actual['source_scope_refusals']),2)
        _,_,models,state=self.service(actual['goal'])
        for old in actual['coordinator_packets']:
            original=prompt_data(old['prompt']);value=deepcopy(original)
            paths=set(value['work_focus']['work']['paths'])
            self.assertTrue(any(r['path'] not in paths for r in value['source_selections']))
            value['source_selections']=gen.reference_source_selections(value)
            self.assertTrue(value['source_selections'])
            self.assertTrue(all(r['path'] in paths for r in value['source_selections']))
            value['interfaces']['source.worker']=gen.reference_worker_port(1,True)
            prompt,contract=cognitive_prompt(gen.REFERENCE_INSTRUCTION,value,
                mission_id=state['program']['mission_id'],call_id='tiger-'+'1'*40,provider='SAAS',
                recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest('Koordynator problemu')[:24],operator_goal=state['goal'])
            preview=saas_preflight(state,{'id':'tiger-'+'1'*40,'purpose':'REASON','role':'Koordynator problemu',
                'prompt':prompt,'context_digest':digest({'data':value,'contract':contract})})
            self.assertLessEqual(preview['characters'],7000)
            for key in ('goal','reference_frame','input_context','latest_tool_result','work_focus'):
                self.assertEqual(value[key],original[key])
            self.assertEqual(value['other_work_read'],original['other_work_read'])
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def source_case(self,newline='\n'):
        h,service,models,state=self.service()
        texts={'a.js':'export const value = 1;\n','b.css':'.control { color: #abc; }\n/* FULL_CONTEXT_TAIL */\n'}
        texts={name:text.replace('\n',newline) for name,text in texts.items()}
        for name,text in texts.items():(h.root/name).write_bytes(text.encode('utf-8'))
        agenda.plan(state,{'obligations':[
            {'id':'js','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['a.js'],'description':'Construct the script behavior'},
            {'id':'css','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['b.css'],'description':'Construct the style behavior'}]})
        service.tools.run(state,{'capability':'goal.inspect','arguments':{
            'plan_digest':state['goal_agenda']['plan_digest'],'verdict':'ACCEPT','assessment':'Controlled future plan assessment'}})
        for name in texts:
            op={'capability':'source.read','arguments':{'path':name,'limit':1000}}
            kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
        state['semantic_cloud']=build(state)
        return h,service,models,state,texts

    def test_companion_content_is_literal_context_without_becoming_an_editable_file(self):
        for newline in ('\n','\r\n'):
            with self.subTest(newline=repr(newline)):self.check_companion(newline)

    def check_companion(self,newline):
        h,service,models,state,texts=self.source_case(newline);before=deepcopy(state)
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=model_projection(state),representation_level=8)
        self.assertNotIn('admission_failure',call)
        supplied=prompt_data(call['prompt'])
        self.assertTrue(all(r['path']=='a.js' for r in supplied['source_selections']))
        self.assertIn('@source_context',supplied['interfaces']['source.worker'])
        value={'focus':'root','reason':'Use the supplied companion only as input.','operation':{
            'capability':'source.worker','role':'worker','arguments':{'artifact_id':'@artifact','obligation_id':'@work',
                'provider':'LOCAL','task':'Implement only the declared script behavior.',
                'sources':[{'path':'a.js','selection':'CURRENT_FILE'}],'context_refs':['@source_context'],'completion':'CONTINUE'}}}
        lowered,_=gen.lower_references(state,call,value);operation=lowered['operation']
        self.assertEqual(worker.work_scope(state,operation)['id'],'js')
        binding=worker.capture(state,operation,h.owner.source)
        data=worker.task_data(state,operation,binding)
        self.assertEqual([r['path'] for r in binding['files']],['a.js'])
        ref=operation['arguments']['context_refs'][0]
        self.assertEqual(data['refs'][ref],texts['b.css'])
        with self.assertRaises(ValueError):spans.resolve_literal({'edits':[{
            'file':1,'match':'.control','replacement':'.changed'}],'needs':[]},binding['files'])
        wrong=deepcopy(operation);wrong['arguments']['sources'].append({'path':'b.css','selection':'CURRENT_FILE'})
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_WORK_SCOPE'):worker.work_scope(state,wrong)
        # Other declared work is still admitted through the normal owner API.
        sibling=deepcopy(operation);sibling['arguments'].update(obligation_id='css',sources=[{'path':'b.css','selection':'CURRENT_FILE'}])
        self.assertEqual(worker.work_scope(state,sibling)['id'],'css')
        self.assertEqual(state['goal_agenda'],before['goal_agenda']);self.assertEqual(state['source_pins'],before['source_pins'])
        self.assertEqual(state['budget'],before['budget']);self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_context_reference_disappears_when_the_source_is_no_longer_current(self):
        _,service,models,state,_=self.source_case()
        bound=gen.work_reference_binding(state)
        self.assertIn('@source_context',bound['refs'])
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=model_projection(state),representation_level=8)
        state['source_pins']['b.css']='f'*64
        self.assertNotIn('@source_context',gen.work_reference_binding(state)['refs'])
        with self.assertRaisesRegex(ValueError,'PROBLEM_BOUND_WORK_REFERENCE_SCOPE_CHANGED'):
            gen.lower_references(state,call,{'focus':'root','reason':'A stale pointer is not current input.',
                'operation':{'capability':'context.read','arguments':{'pointer':'@source_context'},'role':'reader'}})
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

if __name__=='__main__':unittest.main()
