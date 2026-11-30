"""Mixed source/report construction uses current owner facts, never inferred proof.

Source candidates are explicitly seeded fixtures. Checks execute the existing
source owner; no live model or native behavior execution is claimed here.
"""
from copy import deepcopy
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel, problem_solving as solving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build
from lion_studio.store import digest


class MixedOutputsTests(unittest.TestCase):
    def fixture(self, *, candidate=True, checks=False, proposals=()):
        fixture=fixtures.ProblemLoopTests('runTest');fixture.setUp();self.addCleanup(fixture.doCleanups)
        (fixture.root/'a.py').write_text('VALUE = 1\n',encoding='utf-8')
        models=fixtures.Models(proposals)
        service=solving.ProblemSolving(fixture.owner,models=models,background=False)
        state=service.prepare({'id':'mixed-outputs','description':'Set VALUE to 2 and retain a separate report of the candidate.',
            'criteria':[],'context':{'instance_ref':'current-ui','project_id':'current-project'}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        rows=[{'id':'source-work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['a.py'],'description':'Set VALUE to 2'},
              {'id':'source-proof','kind':'EVIDENCE','artifact_id':'implementation','description':'Observe the requested source condition','depends_on':['source-work']},
              {'id':'report-work','kind':'IMPLEMENTATION','artifact_id':'report','description':'Retain a separate candidate report'},
              {'id':'report-proof','kind':'EVIDENCE','artifact_id':'report','description':'Observe report content','depends_on':['report-work']}]
        if checks:
            rows[1]['check']={'path':'/implementation/value/changes/0/content','predicate':{'op':'contains','value':'VALUE = 2'}}
            rows[3]['check']={'path':'/report/value/status','predicate':{'op':'equals','value':'prepared'}}
        agenda.plan(state,{'obligations':rows})
        operation={'capability':'source.read','arguments':{'path':'a.py'}}
        kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
        if candidate:
            operation={'capability':'artifact.propose','arguments':{'id':'implementation','kind':'SOURCE_CHANGES',
                'value':{'changes':[{'path':'a.py','content':'VALUE = 2\n'}]}}}
            kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:seeded-owner-candidate')
        self.persist(service,state)
        return fixture,service,models,state

    def persist(self, service, state):
        state['semantic_cloud']=build(state);service._save(state)

    def checked(self, service, state):
        operation={'capability':'source.check','arguments':{'artifact_id':'implementation'}}
        row=kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.check')
        self.persist(service,state)
        return row

    def test_current_source_candidate_and_actual_check_enable_missing_report_role(self):
        fixture,service,models,state=self.fixture()
        checked=self.checked(service,state);before=deepcopy(state['artifacts'])
        call=service._artifact_call(state);data=prompt_data(call['prompt'])
        self.assertEqual(call['role'],'Budowniczy wyniku')
        self.assertEqual(data['expected_artifact_ids'],['report'])
        self.assertEqual(data['source_candidates'][0]['candidate_digest'],digest(before['implementation']))
        self.assertEqual(data['source_candidates'][0]['source_pins'],state['candidate_source_bases']['implementation'])
        self.assertEqual(data['current_source_checks'][0]['observation_ref'],checked['id'])
        self.assertEqual(data['current_source_checks'][0]['configuration_digest'],digest({}))
        self.assertEqual(data['retained_tool_results'][0]['result']['behavior']['status'],'NOT_RUN')
        self.assertIn('artifact.propose',data['interfaces'])
        self.assertIn('goal.revise',data['interfaces'])
        self.assertNotIn('source.worker',data['allowed_action_ids'])
        self.assertNotIn('problem.finish',data['allowed_action_ids'])
        self.assertEqual(state['artifacts'],before)
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual((fixture.root/'a.py').read_text(),'VALUE = 1\n')
        self.assertEqual(models.calls,[])

    def test_stale_candidate_check_and_mutated_configuration_are_not_current_fact_inputs(self):
        _,service,_,state=self.fixture();checked=self.checked(service,state)
        state['artifacts']['implementation']['value']['changes'][0]['content']='VALUE = 3\n'
        self.persist(service,state)
        self.assertIsNone(service._artifact_call(state),'Stale check plus tentative candidate is not an observed report input')
        state['active_call']=None
        state['artifacts']['implementation']['value']['changes'][0]['content']='VALUE = 2\n'
        checked['operation']['arguments']['configuration']={'invented':'changed after observation'}
        self.persist(service,state)
        self.assertIsNone(service._artifact_call(state),'Mutated check binding cannot activate a materializer')
        self.assertFalse(agenda.closure(state)['ready'])

    def test_changed_original_pins_and_pending_effect_cannot_trigger_reconstruction_role(self):
        _,service,_,state=self.fixture();self.checked(service,state)
        state['pending']={'id':'existing-effect','capability':'source.worker','arguments':{'artifact_id':'implementation'}}
        pending=deepcopy(state['pending'])
        self.assertIsNone(service._artifact_call(state));self.assertEqual(state['pending'],pending)
        state['pending']=None;state['source_pins']['a.py']='f'*64
        self.persist(service,state)
        self.assertIsNone(service._artifact_call(state))

    def test_equal_empty_snapshot_digest_cannot_reuse_check_from_different_baseline_pins(self):
        fixture,service,_,state=self.fixture(candidate=False)
        operation={'capability':'source.snapshot','arguments':{'artifact_id':'implementation','paths':['a.py']}}
        kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.snapshot')
        checked=self.checked(service,state)
        original_digest=digest(state['artifacts']['implementation'])
        (fixture.root/'a.py').write_text('VALUE = 3\n',encoding='utf-8')
        current_pin=fixture.owner.source.read('a.py')['sha256']
        state['source_pins']['a.py']=current_pin
        state['baseline_candidates']['implementation']['pins']['a.py']=current_pin
        self.persist(service,state)
        self.assertIsNone(service._artifact_call(state))
        self.assertEqual(digest(state['artifacts']['implementation']),original_digest)
        self.assertNotEqual(checked['result']['baseline_pins'],state['baseline_candidates']['implementation']['pins'])

    def test_model_can_explicitly_correct_mirror_while_owner_keeps_all_obligations(self):
        _,service,_,state=self.fixture();before=deepcopy(state['artifacts'])
        self.assertIsNone(service._artifact_call(deepcopy(state)))
        call=service._new_call(deepcopy(state),purpose='REASON',provider='LOCAL',role='Coordinator',
            instruction='Choose the next registered operation.',data=solving.model_projection(state))
        data=prompt_data(call['prompt'])
        self.assertIn('goal.revise',data['allowed_action_ids'])
        self.assertEqual(len(state['goal_agenda']['obligations']),4)
        proposal=fixtures.brief('goal.revise',{'reason':'The derived report requirement duplicates the source file; retain it as source work and evidence',
            'obligations':[{'id':'report-work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['a.py'],'description':'Set VALUE to 2'},
                           {'id':'report-proof','kind':'EVIDENCE','artifact_id':'implementation','description':'Observe the source condition','depends_on':['report-work']}]})
        kernel.reserve(state,proposal);run=service._operate(state)['run']
        self.assertEqual(run['observations'][-1]['result']['status'],'PLAN_REVISED')
        self.assertEqual({row['id'] for row in run['goal_agenda']['obligations']},{'source-work','source-proof','report-work','report-proof'})
        self.assertEqual(run['artifacts'],before)
        self.assertFalse(run['goal_agenda_view']['declared_outcome_verified'])
        self.assertEqual(run['source_effect'],'NONE')

    def test_source_and_report_require_separate_actual_checks_before_common_closure(self):
        report=fixtures.brief('artifact.propose',{'id':'report','kind':'REPORT','value':{'status':'prepared'}})
        fixture,service,models,state=self.fixture(checks=True,proposals=[report])
        self.checked(service,state)
        stages=[]
        for _ in range(12):
            state=service.advance(state['id'])['run'];stages.append(deepcopy(state['goal_agenda_view']))
            if agenda.closure(state)['ready']:break
        self.assertTrue(agenda.closure(state)['ready'])
        self.assertEqual(models.calls[0]['role'],'Budowniczy wyniku')
        self.assertEqual(len(models.calls),1)
        checks=[row for row in state['observations'] if row['operation']['capability']=='evidence.check']
        self.assertEqual(len(checks),2)
        self.assertTrue(all(row['result']['status']=='PASS' for row in checks))
        self.assertTrue(any(any(row['id']=='source-proof' and row['status']=='PASS' for row in stage['obligations'])
                            and not stage['declared_outcome_verified'] for stage in stages))
        self.assertEqual(state['source_effect'],'NONE','Data construction/checks do not publish source code')
        self.assertEqual((fixture.root/'a.py').read_text(),'VALUE = 1\n')

    def test_snapshot_generation_follows_existing_changed_candidate_owner_gate(self):
        _,service,_,state=self.fixture()
        data=prompt_data(service._new_call(deepcopy(state),purpose='REASON',provider='LOCAL',role='Coordinator',
            instruction='Choose one operation.',data=solving.model_projection(state))['prompt'])
        self.assertNotIn('source.snapshot',data['allowed_action_ids'])
        self.assertTrue(any(row['id']=='source.snapshot' for row in state['catalog']))
        with self.assertRaisesRegex(ValueError,'SNAPSHOT_MUST_NOT_REPLACE_A_CHANGED_CANDIDATE'):
            service.tools.run(state,{'capability':'source.snapshot','arguments':{'artifact_id':'implementation','paths':['a.py']}})
        state['artifacts'].clear();state['source_workflow']['artifact_id']=None
        self.persist(service,state)
        data=prompt_data(service._new_call(deepcopy(state),purpose='REASON',provider='LOCAL',role='Coordinator',
            instruction='Choose one operation.',data=solving.model_projection(state))['prompt'])
        self.assertIn('source.snapshot',data['allowed_action_ids'])


if __name__=='__main__':unittest.main()
