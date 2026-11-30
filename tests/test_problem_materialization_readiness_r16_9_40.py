"""Actual R39 plan and generic candidate/observed-result separation."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import test_problem_final_prompt_budget_r16_9_32 as fixtures
import test_problem_mixed_outputs_r16_9_30 as mixed
from lion_studio import problem_agenda as agenda, problem_kernel as kernel, problem_prompt_view as views
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_tools import action_response_schema


class MaterializationReadinessTests(unittest.TestCase):
    def plan(self):
        helper=fixtures.FinalPromptBudgetTests('runTest');self.addCleanup(helper.doCleanups)
        fixture,service,models,run=helper.start()
        rows=json.loads((Path(__file__).parent/'fixtures/plan_semantics_r16_9_40.json').read_text())
        agenda.plan(run,{'obligations':rows})
        return fixture,service,models,run

    def reject(self,run):
        pin=run['goal_agenda']['plan_digest']
        run['model_plan_reviews']={pin:{'verdict':'REVISE',
            'assessment':'The extra DATA work describes acceptance of code, not a requested non-file result. Correct that classification.',
            'material_input_digest':views.plan_material_basis(run),'epistemic_class':'INFER','authority_effect':'NONE'}}

    def test_actual_r39_plan_keeps_selected_saas_assessment_and_all_meanings(self):
        _,service,models,run=self.plan();call=service._prepare_call(run);data=prompt_data(call['prompt'])
        self.assertEqual((call['provider'],call['purpose']),('SAAS','PLAN_REVIEW'))
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        table=data['derived_plan'];index=table['columns'].index('description')
        self.assertEqual([row[index] for row in table['rows']],[row['description'] for row in run['goal_agenda']['obligations']])
        self.assertEqual(models.calls,[]);self.assertEqual(run['source_effect'],'NONE')

    def test_snapshot_alone_does_not_preempt_coordinator_with_report_materialization(self):
        helper=mixed.MixedOutputsTests('runTest');self.addCleanup(helper.doCleanups)
        _,service,models,run=helper.fixture(candidate=False)
        operation={'capability':'source.snapshot','arguments':{'artifact_id':'implementation','paths':['a.py']}}
        kernel.observe(run,operation,service.tools.run(run,operation),observer='deterministic:source.snapshot')
        before=deepcopy(run);self.assertIsNone(service._artifact_call(run))
        self.assertEqual(run,before);self.assertEqual(models.calls,[])
        self.assertNotIn('report',run['artifacts']);self.assertFalse(run['goal_verified'])

    def test_current_checked_result_still_activates_a_requested_source_report(self):
        helper=mixed.MixedOutputsTests('runTest');self.addCleanup(helper.doCleanups)
        _,service,models,run=helper.fixture();helper.checked(service,run)
        call=service._artifact_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(call['role'],'Budowniczy wyniku')
        self.assertEqual(data['expected_artifact_ids'],['report'])
        self.assertEqual(len(data['current_source_checks']),1)
        self.assertEqual(models.calls,[]);self.assertEqual(run['source_effect'],'NONE')

    def test_repair_carries_exact_rows_and_can_correct_rejected_model_kind(self):
        _,service,models,run=self.plan();self.reject(run)
        call=service._prepare_call(run);data=prompt_data(call['prompt'])
        table=data['plan'];restored=[{**table.get('column_defaults',{}),**{key:value for key,value in zip(table['columns'],row) if value is not None}}
            for row in table['rows']]
        mapping=call['plan_revision_contract']['rows']
        for row in restored:
            row['id']=mapping[row.pop('row')]
            if 'depends_on' in row:row['depends_on']=[mapping[key] for key in row['depends_on']]
        if table.get('row_meanings_read'):
            # R49's final bounded SaaS view openly indexes older model-plan
            # meanings. Prove that each real owner read recovers the exact row;
            # an index is not counted as delivery of its missing description.
            from lion_studio.problem_context import read
            recovered=[]
            for index,item in enumerate(restored):
                self.assertNotIn('description',item)
                observed=read(run,{'pointer':table['row_meanings_read']+'/'+str(index)})
                self.assertEqual(observed['status'],'OBSERVED')
                full=observed['value']
                for key,value in item.items():self.assertEqual(value,full[key])
                recovered.append(full)
            self.assertIn('NOT_MODEL_KNOWLEDGE',table['qualification'])
            restored=recovered
        self.assertEqual(restored,run['goal_agenda']['obligations'])
        self.assertEqual(data['previous_assessment']['assessment'],
            run['model_plan_reviews'][run['goal_agenda']['plan_digest']]['assessment'])
        self.assertEqual(call['purpose'],'PLAN_REPAIR')
        from lion_studio.problem_plan_revision import schema,controls
        port=schema(controls(call['plan_revision_contract']))['oneOf'][0]
        edit=port['properties']['changes']['items']
        self.assertIn('EVIDENCE',edit['properties']['set']['properties']['kind']['enum'])
        work=next(row for row in restored if row['kind']=='IMPLEMENTATION' and not row.get('paths'))
        self.assertIn(work['id'],mapping.values())
        self.assertEqual(models.calls,[]);self.assertEqual(run['source_effect'],'NONE')

    def test_correcting_model_classification_requires_new_separate_plan_assessment(self):
        _,service,_,run=self.plan();self.reject(run);call=service._prepare_call(run)
        affected=[row for row in run['goal_agenda']['obligations'] if row.get('artifact_id')!='implementation']
        new=[{'id':row['id'],'kind':'EVIDENCE','artifact_id':'implementation','description':row['description']}
            for row in affected]
        import test_problem_loop_r16_9_24 as brief_fixture
        proposal=brief_fixture.brief('goal.revise',{'reason':'Acceptance belongs to the implementation evidence.','obligations':new})
        self.assertIsNotNone(service._reserve_reasoning(run,call,json.dumps(proposal)))
        result=service._operate(run)['run']
        self.assertEqual(len(result['goal_agenda']['obligations']),7)
        self.assertTrue(all(row['artifact_id']=='implementation' for row in result['goal_agenda']['obligations']))
        self.assertEqual(service._prepare_call(result)['role'],'Recenzent planu')
        self.assertEqual(result['artifacts'],{});self.assertEqual(result['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
