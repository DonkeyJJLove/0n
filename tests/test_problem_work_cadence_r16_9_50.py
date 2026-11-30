"""Real input-size counterexample and bounded attention across declared work."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from lion_studio import problem_worker as worker,problem_generation as gen
from lion_studio import problem_kernel as kernel,problem_agenda as agenda
from lion_studio import problem_spans as spans,problem_reconnaissance as recon
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving,saas_preflight
from lion_studio.store import digest


class WorkCadenceTests(unittest.TestCase):
    def service(self,goal='Modify the selected component.'):
        import test_problem_loop_r16_9_24 as f
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=f.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'cadence-counterexample','description':goal,
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        return service,state,models

    def test_real_refused_worker_packet_fits_after_explicit_window_selection_without_losing_constraints(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/problem_worker_budget_i33.json').read_text(encoding='utf-8'))
        supplied=fixture['packet'];files=deepcopy(fixture['files'])
        # This is a distinct explicit input selection, not truncation by the
        # packet projection. A whole-file request must still be refused.
        files[0]['content']=files[0]['content'][:1500]
        files[0]['end_offset']=files[0]['start_offset']+1500
        data=worker.literal_packet(supplied,files)
        for key in ('goal','task','work_obligation','criteria','refs','review_feedback'):
            self.assertEqual(data[key],supplied[key])
        self.assertEqual(data['files'],files)
        service,state,models=self.service(data['goal'])
        before=deepcopy(state)
        call=service._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Worker kodu',
            instruction=spans.LITERAL_SAAS_INSTRUCTION,data=data,max_tokens=4096)
        self.assertNotIn('admission_failure',call)
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        self.assertEqual(prompt_data(call['prompt'])['files'],files)
        self.assertEqual(state['budget'],before['budget']);self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')
        whole=worker.literal_packet(supplied,fixture['files'])
        refused=service._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Worker kodu',
            instruction=spans.LITERAL_SAAS_INSTRUCTION,data=whole,max_tokens=4096)
        self.assertEqual(refused['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(whole['files'],fixture['files']);self.assertEqual(models.calls,[])

    def test_explicit_context_and_current_critic_blockers_survive_automatic_metadata_indexing(self):
        blockers={'verdict':'REJECT','blocking_issues':['Exact blocker\n'*100],'unverified':['Exact gap']}
        supplied={'goal':'Literal full goal','task':'One task','criteria':[],'artifact_id':'code',
            'refs':{'/explicit':{'content':'selected literal'*500}},
            'review_feedback':deepcopy(blockers),'work_feedback':{'value':deepcopy(blockers)},
            'source_workspace':{'paths':[{'path':'sibling'}]*100,'original_delta':[]},
            'feedback':[{'capability':'source.check','status':'FAIL','read':'/observations/exact/result',
                'result':{'large_automatic_metadata':'x'*8000}}]}
        before=deepcopy(supplied);data=worker.literal_packet(supplied,[])
        self.assertEqual(data['refs'],before['refs'])
        self.assertEqual(data['review_feedback'],before['review_feedback'])
        self.assertEqual(data['work_feedback'],before['work_feedback'])
        self.assertEqual(data['feedback'][0]['status'],'FAIL')
        self.assertEqual(data['feedback'][0]['read'],'/observations/exact/result')
        self.assertEqual(supplied,before)

    def test_two_unsuccessful_attempts_yield_attention_but_not_acceptance_or_erasure(self):
        import test_problem_generation_r16_9_50 as f
        h=f.GenerationFrontierTests('runTest');self.addCleanup(h.doCleanups)
        _,state,_=h.state()
        # A's last two attempts fail; B has never had an implementation
        # attempt. One candidate cannot silently stand in for both duties.
        for index in range(2):
            op=h.operation(state,'a');op['id']='bounded-failure-'+str(index)
            kernel.observe(state,op,{'status':'FAILED','reason':'Exact input mismatch '+str(index)},
                observer='deterministic:worker_patch_binding')
        before=deepcopy(state);focus=gen.focus(state)
        self.assertEqual(focus['work']['id'],'b');self.assertEqual(state,before)
        self.assertFalse(agenda.closure(state)['ready'])
        kernel.observe(state,h.operation(state,'b'),{'status':'FAILED','reason':'B still incomplete'},
            observer='deterministic:worker_patch_binding')
        self.assertEqual(gen.focus(state)['work']['id'],'a')
        self.assertEqual(sum(o['result'].get('reason','').startswith('Exact input mismatch')
            for o in state['observations']),2)
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_intake_selected_read_bound_reserves_space_without_changing_legacy_port(self):
        import test_problem_generation_control_r16_9_50 as f
        from lion_studio.problem_intake import packet
        from lion_studio.problem_tools import action_response_schema
        h=f.GenerationControlTests('runTest');self.addCleanup(h.doCleanups)
        _,state=h.intake_state();before=deepcopy(state)
        data=packet(state,{},'LOCAL')
        schema=recon.constrain_read_grammar(action_response_schema(allowed_ids=['source.read']),data)
        port=schema['properties']['operation']['oneOf'][0]['properties']['arguments']
        self.assertEqual(port['properties']['limit']['maximum'],1500)
        self.assertEqual(state,before);self.assertFalse(agenda.closure(state)['ready'])
        narrow=packet(state,{},'SAAS')
        self.assertEqual(narrow['read_page_limit'],1500)
        self.assertEqual(narrow['interfaces']['source.read']['limit*'],'integer 1..1500')
        state.pop('coordination_policy');legacy=packet(state,{},'LOCAL')
        schema=recon.constrain_read_grammar(action_response_schema(allowed_ids=['source.read']),legacy)
        port=schema['properties']['operation']['oneOf'][0]['properties']['arguments']
        self.assertEqual(port['properties']['limit']['maximum'],4000)

    def data_state(self):
        service,state,models=self.service('Calculate the mean of 5, 9, 16 and check the saved mean field.')
        agenda.plan(state,{'obligations':[
            {'id':'value','kind':'IMPLEMENTATION','artifact_id':'result','description':'Retain calculated mean'},
            {'id':'check','kind':'EVIDENCE','artifact_id':'result','description':'Observe mean equals 10',
                'depends_on':['value']}]})
        op={'capability':'data.aggregate','arguments':{'operation':'mean','values':[5,9,16]}}
        kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:data.aggregate')
        service.tools.run(state,{'capability':'artifact.propose','arguments':{
            'id':'result','kind':'DATA_RESULT','value':{'mean':10}}})
        from lion_studio.problem_semantics import build
        state['semantic_cloud']=build(state)
        return service,state,models

    def test_proposed_data_is_checked_before_publication_and_old_pass_does_not_cover_changed_value(self):
        service,state,_=self.data_state();before=deepcopy(state['artifacts'])
        op={'capability':'evidence.check','arguments':{'checks':[
            {'path':'/result/value/mean','predicate':{'op':'equals','value':10}}]}}
        observed=service.tools.run(state,op)
        self.assertEqual(observed['status'],'PASS')
        self.assertEqual(observed['artifact_digests']['result'],digest(state['artifacts']['result']))
        kernel.observe(state,op,observed,observer='deterministic:evidence.check')
        self.assertEqual(state['artifacts'],before)
        service.tools.run(state,{'capability':'artifact.propose','arguments':{
            'id':'result','kind':'DATA_RESULT','value':{'mean':11}}})
        self.assertEqual(service.tools.run(state,op)['status'],'FAIL')
        self.assertNotEqual(observed['artifact_digests']['result'],digest(state['artifacts']['result']))
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_unresolved_data_check_uses_another_available_perspective_within_the_same_budget(self):
        service,state,models=self.data_state();before=deepcopy(state['budget'])
        first=service._data_verification_call(state)
        self.assertEqual(first['provider'],'LOCAL')
        # Controlled completion which read data but supplied no test, matching
        # the retained native counterexample. No live model is invoked here.
        first.update(status='COMPLETED',proposal_status='ACCEPTED_FOR_EXECUTION')
        state['active_call']=None
        models.synthesis_provider=Mock(return_value=('SAAS',{'status':'SCOPED_DISPATCH_READY'}))
        second=service._data_verification_call(state)
        self.assertEqual(second['provider'],'SAAS')
        models.synthesis_provider.assert_called_once_with('LOCAL')
        data=prompt_data(second['prompt'])
        self.assertEqual(data['previous_design_attempt']['remaining_gap'],
            'NO_DECLARED_CHECK_ON_THIS_EXACT_CURRENT_CANDIDATE')
        self.assertEqual(list(state['data_verification_design_attempts'].values()),[2])
        self.assertEqual(state['budget'],before);self.assertEqual(models.calls,[])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
