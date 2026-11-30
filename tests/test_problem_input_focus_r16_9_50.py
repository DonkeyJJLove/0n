"""Actual accepted-plan bootstrap gap; no model output or domain solution."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from lion_studio import problem_agenda as agenda,problem_generation as gen,problem_input_view as inputs
from lion_studio import problem_kernel as kernel
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build
from lion_studio.problem_solving import ProblemSolving,capability_registration,saas_preflight
from lion_studio.problem_prompt_view import selected_delivery


class InputFocusTests(unittest.TestCase):
    def state(self,actual=True):
        import test_problem_loop_r16_9_24 as fixtures
        h=fixtures.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=fixtures.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        historical=json.loads((Path(__file__).parent/'fixtures/problem_acquisition_focus_i37.json').read_text(encoding='utf-8'))
        if actual:
            original=historical['run']
            # A fresh private program uses this revision's real adapter and
            # owner binding. Literal counterexample meanings/acquisitions are
            # controlled fixtures, not replayed Windows calls or live proof.
            subject=deepcopy(original['context']['subject'])
            subject['sources']=deepcopy(original['context']['source_index'])
            h.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:deepcopy(subject))
            state=service.prepare({'id':'actual-input-focus-counterexample','description':original['goal'],
                'context':original['context']['operator_context'],'ref':original['reference'],
                'coordinator':original['coordinator'],'review_provider':original['review_provider'],
                'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
                'criteria':original['criteria'],'budget':{'max_steps':24,'max_model_calls':64}})['run']
            state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
            for name in ('goal_agenda','model_plan_reviews','source_pins','observations','knowledge_ledger','source_workflow'):
                state[name]=deepcopy(original[name])
            state['semantic_cloud']=build(state)
        else:
            state=service.prepare({'id':'input-focus-private','description':'Read the required input, then construct the requested file.',
                'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
                'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
            state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        return h,service,models,state,historical

    def test_actual_accepted_plan_exposes_ready_inputs_with_literal_meaning_in_a_complete_bounded_wire_packet(self):
        _,service,models,state,historical=self.state();before=deepcopy(state)
        self.assertIsNone(gen.focus(state))
        self.assertNotIn('work_focus',historical['original_packet'])
        self.assertTrue(all(r['status']=='BLOCKED' for r in agenda.view(state)['obligations'] if r['kind']=='IMPLEMENTATION'))
        chosen=inputs.focus(state);self.assertEqual(chosen['obligation']['kind'],'SOURCE')
        self.assertEqual(chosen['obligation']['target'],'src/lion_studio/web/renderer.js')
        self.assertEqual(chosen['other_ready_inputs'][0]['target'],'src/lion_studio/web/scene-controls.css')
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='Coordinate the same complete goal.',data={'budget_remaining':{'steps':11,'calls':50}},max_tokens=3072)
        self.assertNotIn('admission_failure',call)
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        data=prompt_data(call['prompt'])
        self.assertEqual(data['goal'],before['goal']);self.assertEqual(data['frozen_criteria'],before['criteria'])
        self.assertEqual(data['input_context']['operator_context'],before['context']['operator_context'])
        self.assertEqual(data['input_focus'],chosen)
        self.assertIn('source.read',data['interfaces']);self.assertIn('source.search',data['interfaces'])
        self.assertEqual(data['latest_tool_result'],selected_delivery(before))
        self.assertNotIn('last_obstacle',data.get('repair_frame',{}))
        self.assertEqual(data['retained_inputs']['diagnostics'],'/problem/recovery')
        self.assertEqual(set(call['role_contract']['allowed_capabilities']),set(data['capability_registration']['current_role_allowed_ids']))
        self.assertEqual(state['goal_agenda'],before['goal_agenda']);self.assertEqual(state['observations'],before['observations'])
        self.assertEqual(state['budget'],before['budget']);self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE');self.assertFalse(agenda.closure(state)['ready'])

    def test_real_read_releases_only_that_prerequisite_and_does_not_construct_or_accept_a_result(self):
        h,service,models,state,_=self.state()
        target=inputs.focus(state)['obligation']['target'];p=h.root/target;p.parent.mkdir(parents=True);p.write_text('// observed private input\n')
        before=deepcopy(state['goal_agenda']);op={'capability':'source.read','arguments':{'path':target,'limit':1000}}
        result=service.tools.run(state,op);kernel.observe(state,op,result,observer='deterministic:source.read')
        self.assertEqual(result['status'],'OBSERVED')
        self.assertIsNone(inputs.focus(state));self.assertIsNotNone(gen.focus(state))
        css=next(r for r in agenda.view(state)['obligations'] if r.get('target')=='src/lion_studio/web/scene-controls.css')
        self.assertEqual(css['status'],'UNKNOWN')
        self.assertEqual(state['goal_agenda'],before);self.assertEqual(state['artifacts'],{})
        self.assertEqual(models.calls,[]);self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_unblocked_construction_keeps_its_work_focus_instead_of_acquiring_an_unrelated_input(self):
        _,_,_,state,_=self.state(False)
        agenda.plan(state,{'obligations':[
            {'id':'read','kind':'SOURCE','target':'notes.py','description':'An independent optional input'},
            {'id':'work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['new.py'],'description':'Requested new file'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'implementation','description':'Observe the requested result','depends_on':['work']}]})
        self.assertIsNotNone(gen.focus(state));self.assertIsNone(inputs.focus(state))

    def test_missing_capability_prerequisite_uses_its_identity_without_claiming_availability(self):
        _,service,models,state,_=self.state(False)
        agenda.plan(state,{'obligations':[
            {'id':'port','kind':'CAPABILITY','target':'requested.plugin.tool','description':'Identify the requested missing port'},
            {'id':'work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['new.py'],
             'description':'Construct requested content','depends_on':['port']} ]})
        service.tools.run(state,{'capability':'goal.inspect','arguments':{
            'plan_digest':state['goal_agenda']['plan_digest'],'verdict':'ACCEPT','assessment':'Controlled future plan assessment'}})
        chosen=inputs.focus(state);self.assertEqual(chosen['obligation']['target'],'requested.plugin.tool')
        task,data=inputs.packet(state,{},chosen,'LOCAL',capability_registration(state)['current_role_allowed_ids'])
        self.assertIn('capability.discover',data['interfaces'])
        op={'capability':'capability.discover','arguments':{'id':'requested.plugin.tool'}}
        result=service.tools.run(state,op);kernel.observe(state,op,result,observer='deterministic:capability.discover')
        self.assertIsNotNone(inputs.focus(state));self.assertIsNone(gen.focus(state));self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE');self.assertFalse(agenda.closure(state)['ready'])

    def test_large_explicitly_selected_input_is_never_cut_to_make_an_admission_pass(self):
        _,service,models,state,_=self.state()
        op={'capability':'context.read','arguments':{'pointer':'/input_context/operator_context'}}
        literal={'status':'OBSERVED','value':{'literal':'X'*12000,'tail':'FULL_SELECTED_TAIL'}}
        kernel.observe(state,op,literal,observer='deterministic:context.read');state['semantic_cloud']=build(state)
        chosen=inputs.focus(state);task,data=inputs.packet(state,{},chosen,'SAAS',capability_registration(state)['current_role_allowed_ids'])
        self.assertEqual(data['latest_tool_result']['result'],literal)
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction=task,data={},max_tokens=3072,allow_input_handoff=False)
        self.assertEqual(call['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_data_only_and_legacy_programs_receive_no_source_prerequisite_focus(self):
        _,_,_,state,_=self.state(False)
        agenda.plan(state,{'obligations':[
            {'id':'data','kind':'IMPLEMENTATION','artifact_id':'result','description':'Retain requested data'}]})
        self.assertIsNone(inputs.focus(state))
        state['coordination_policy']='LEGACY'
        self.assertIsNone(inputs.focus(state))

if __name__=='__main__':unittest.main()
