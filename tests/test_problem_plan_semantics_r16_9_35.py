"""Whole plan meanings and repair basis survive bounded role communication."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import test_problem_decision_carrier_r16_9_33 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_prompt_view as views
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest


class PlanSemanticsTests(unittest.TestCase):
    def start(self):
        helper=fixtures.DecisionCarrierTests('runTest');self.addCleanup(helper.doCleanups)
        fixture,service,models,run=helper.start()
        rows=json.loads((Path(__file__).parent/'fixtures'/'plan_semantics_r16_9_35.json').read_text(encoding='utf-8'))
        agenda.plan(run,{'obligations':rows})
        return fixture,service,models,run

    def negative(self,run):
        pin=run['goal_agenda']['plan_digest']
        row={'plan_digest':pin,'verdict':'REVISE','assessment':'A concrete inconsistency requires correction.',
            'input_evidence_digest':kernel.evidence_digest(run),'material_input_digest':views.plan_material_basis(run),
            'epistemic_class':'INFER','authority_effect':'NONE','execution_effect':'NONE'}
        run['model_plan_reviews']={pin:row}
        return row

    def test_real_eight_row_plan_fits_saas_with_all_meanings_and_edges(self):
        _,service,models,run=self.start();before=deepcopy(run['goal_agenda'])
        call=service._prepare_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(call['provider'],'SAAS');self.assertLessEqual(call['transport_preflight']['characters'],7000)
        table=data['derived_plan'];decoded=[dict(zip(table['columns'],row)) for row in table['rows']]
        original=before['obligations'];positions={row['id']:i for i,row in enumerate(original)}
        self.assertEqual([row['description'] for row in decoded],[row['description'] for row in original])
        self.assertEqual(table['dependencies'],{str(i):[positions[key] for key in row['depends_on']]
            for i,row in enumerate(original) if 'depends_on' in row})
        self.assertEqual(data['input_context']['operator_context'],run['context']['operator_context'])
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['frozen_criteria'],run['criteria'])
        self.assertEqual(call['plan_review_contract']['focus']['obligation_ids'],[row['id'] for row in original])
        self.assertEqual(run['goal_agenda'],before);self.assertEqual(models.calls,[])

    def test_long_meaning_is_not_an_unread_two_hundred_character_description(self):
        _,_,_,run=self.start();run['goal_agenda']['obligations'][0]['description']='Complete required meaning. '*35
        supplied={'goal':run['goal'],'plan_review_mode':'CRITIC','focus_ids':['root'],
            'allowed_action_ids':['goal.inspect','context.read'],
            'plan_review_focus':{'plan_digest':run['goal_agenda']['plan_digest']},
            'derived_plan':{'obligation_index':[{'id':row['id'],'description':{'read':'/placeholder'}}
                for row in run['goal_agenda']['obligations']]}}
        value=views.plan_review_packet(run,supplied);table=value['derived_plan']
        index=table['columns'].index('description')
        self.assertEqual(table['rows'][0][index],run['goal_agenda']['obligations'][0]['description'])

    def test_control_failure_does_not_turn_a_required_repair_into_another_critique(self):
        _,service,models,run=self.start();self.negative(run);before=views.plan_material_basis(run)
        kernel.observe(run,{'capability':'reasoning_result','arguments':{}},
            {'status':'TRUNCATED','reason':'Known completed provider outcome'},observer='deterministic:model_result_validation')
        self.assertEqual(views.plan_material_basis(run),before)
        service._save(run)
        call=service._prepare_call(run)
        self.assertEqual(call['role'],'Projektant korekty planu')
        self.assertNotIn('goal.inspect',call['plan_review_contract']['allowed_capabilities'])
        self.assertEqual(models.calls,[])

    def test_new_actual_input_can_change_the_review_basis(self):
        fixture,service,_,run=self.start();self.negative(run);before=views.plan_material_basis(run)
        (fixture.root/'observed.py').write_text('VALUE = 1\n',encoding='utf-8')
        op={'capability':'source.read','arguments':{'path':'observed.py'}}
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:source.read')
        self.assertNotEqual(views.plan_material_basis(run),before)
        service._save(run)
        self.assertEqual(service._prepare_call(run)['role'],'Recenzent planu')

    def test_repeated_literal_read_is_not_new_material_for_re_review(self):
        fixture,service,_,run=self.start();(fixture.root/'observed.py').write_text('VALUE = 1\n',encoding='utf-8')
        op={'capability':'source.read','arguments':{'path':'observed.py'}}
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:source.read')
        before=views.plan_material_basis(run)
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:another_read_label')
        self.assertEqual(views.plan_material_basis(run),before)

    def test_view_row_number_is_not_a_canonical_mutation_address(self):
        _,service,_,run=self.start();call=service._prepare_call(run)
        value={'focus':'root','core':{key:'unknown' for key in kernel.CORE_FIELDS},
            'hypothesis':'A correction may be needed','counter_hypothesis':'The current plan may be complete',
            'falsifier':'Inspect its exact obligations','operation':{'capability':'goal.revise','role':'MODEL',
            'arguments':{'reason':'A proposed correction','obligations':[
                {'id':'0','kind':'EVIDENCE','description':'A proposed observation','artifact_id':'implementation'}]}}}
        self.assertIsNone(service._reserve_reasoning(run,call,json.dumps(value)))
        self.assertIsNone(run['pending'])
        self.assertIn('REVISION_SCOPE',run['observations'][-1]['result']['reason'])
        self.assertEqual(run['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
