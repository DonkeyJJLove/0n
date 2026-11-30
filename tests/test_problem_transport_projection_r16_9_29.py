"""Exact canonical rendering of minimal, navigable cognitive representations.

Controlled fixtures measure transport inputs; they never dispatch SaaS calls.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_solving as solving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots


class TransportProjectionTests(unittest.TestCase):
    def fixture(self,*,source=False,coordinator='SAAS'):
        fixture=fixtures.ProblemLoopTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        service=fixture.service([])
        goal=('Set LIMIT in settings.py from 1 to 5 and preserve LABEL. Use a LOCAL worker; '
            'retain implementation and publish only after separate verification and review.') if source else 'Compute the mean of the supplied numbers and retain the observed result.'
        criteria=([{'id':'limit','description':'LIMIT is five',
            'check':{'path':'/implementation/value/changes/0/content','predicate':{'op':'contains','value':'LIMIT = 5'}}}]
            if source else [{'id':'mean','description':'Mean is ten',
                'check':{'path':'/result/value/mean','predicate':{'op':'equals','value':10}}}])
        context={'paths':['settings.py'],'artifact_id':'implementation'} if source else {'numbers':[5,9,16]}
        run=service.prepare({'id':'transport-controlled','description':goal,'coordinator':coordinator,
            'acceptance_policy':agenda.POLICY,'context':context,'criteria':criteria})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        return fixture,service,run

    def final_projection(self,service,run):
        # Force each earlier representation to be inspected, then use the
        # unchanged actual Hub renderer for final admission and _new_call.
        original=solving.saas_preflight;seen=[]
        def measure(state,call):
            seen.append(call)
            if len(seen)<=6:return {'characters':8001,'limit':7000}
            return original(state,call)
        # This fixture measures only coordinator representation. The separate
        # data-materialization tests cover the earlier pure-result builder.
        with patch.object(solving,'saas_preflight',side_effect=measure),patch.object(service,'_artifact_call',return_value=None):
            call=service._prepare_call(run)
        self.assertEqual(call['provider'],'SAAS')
        self.assertIn(run['reasoning_input_projection']['level'],{6,7})
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        return call,prompt_data(call['prompt'])

    def test_first_saas_plan_has_exact_registered_discovery_and_plan_interfaces(self):
        fixture,service,run=self.fixture(source=True)
        call=service._prepare_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(call['provider'],'SAAS');self.assertLessEqual(call['transport_preflight']['characters'],7000)
        source=data['interfaces']['goal.plan']['oneOf'][0]['source*']
        self.assertIn('work*',source);self.assertIn('evidence*',source)
        self.assertIn('paths*',source['work*']['items'])
        self.assertNotIn('artifact_id*',source['evidence*']['items'])
        self.assertEqual(data['initial_plan_binding_digest'],call['initial_plan_binding']['binding_digest'])
        self.assertEqual(call['transport_preflight']['characters'],run['reasoning_input_projection']['compiled_characters'])
        self.assertEqual(set(data['interfaces']['capability.discover']),{'id'})
        self.assertIn('pointer*',data['interfaces']['context.read'])
        self.assertEqual(data['input_context']['operator_context'],run['context']['operator_context'])
        self.assertFalse(fixture.models.calls)

    def test_minimal_saas_data_input_keeps_goal_frozen_predicate_and_literal_observation(self):
        fixture,service,run=self.fixture()
        agenda.plan(run,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','description':'Return the exact requested mean','artifact_id':'result'},
            {'id':'mean','kind':'EVIDENCE','description':'The observed arithmetic result is ten','depends_on':['build'],
                'criterion_ids':['mean'],'artifact_id':'result'}]})
        operation={'capability':'data.aggregate','arguments':{'values':[5,9,16],'operation':'mean'}}
        row=kernel.observe(run,operation,service.tools.run(run,operation),observer='deterministic:data.aggregate')
        run['semantic_cloud']=build(run);service._save(run)
        call,data=self.final_projection(service,run)
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['reference_frame']['criteria'],run['criteria'])
        self.assertEqual(data['criteria_status'],{row['id']:row['status'] for row in kernel.criteria_status(run)})
        self.assertEqual(data['capabilities']['visible'],list(data['interfaces']))
        self.assertEqual(data['capabilities']['catalog_lookup'],{'capability':'capability.discover','arguments':{}})
        self.assertEqual(data['input_context']['operator_context']['numbers'],[5,9,16])
        self.assertEqual(data['latest_observation']['result']['value'],10)
        self.assertEqual(data['latest_observation']['read'],'/observations/'+row['id']+'/result')
        self.assertEqual([r['id'] for r in data['goal_agenda']['obligation_index']],['build','mean'])
        for item in data['goal_agenda']['obligation_index']:
            self.assertEqual(pointer(roots(run),item['read'])['id'],item['id'])
        self.assertNotIn('operator_criteria_status',data['goal_agenda'])
        self.assertNotIn('source_workspace',data)
        self.assertFalse(fixture.models.calls)

    def test_minimal_source_input_keeps_all_source_paths_and_the_worker_contract(self):
        fixture,service,run=self.fixture(source=True)
        agenda.plan(run,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','description':'Implement the requested bounded change','artifact_id':'implementation'},
            {'id':'proof','kind':'EVIDENCE','description':'Observe the requested assignment and preserved value',
                'criterion_ids':['limit'],'artifact_id':'implementation'}]})
        for name,text in [('settings.py','LIMIT = 1\nLABEL = "keep"\n'),('extra.py','VALUE = 3\n')]:
            (fixture.root/name).write_text(text,encoding='utf-8')
            operation={'capability':'source.read','arguments':{'path':name}}
            kernel.observe(run,operation,service.tools.run(run,operation),observer='deterministic:source.read')
        run['semantic_cloud']=build(run);service._save(run)
        call,data=self.final_projection(service,run)
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['reference_frame']['criteria'],run['criteria'])
        self.assertEqual(data['input_context']['operator_context']['artifact_id'],'implementation')
        self.assertEqual({r['path'] for r in data['repair_frame']['source_inventory']},{'settings.py','extra.py'})
        self.assertIn('source.worker',data['interfaces'])
        self.assertIn('sources*',data['interfaces']['source.worker'])
        self.assertIn('extra.py',str(data['latest_observation']))
        self.assertFalse(fixture.models.calls)

    def test_local_source_direction_avoids_repeated_policy_and_duplicate_inventory(self):
        fixture,service,run=self.fixture(source=True,coordinator='LOCAL')
        names=['settings.py','layout.css','controls.js']
        agenda.plan(run,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','description':'Change the selected source interaction',
                'artifact_id':'implementation','paths':names},
            {'id':'proof','kind':'EVIDENCE','description':'Observe the resulting behavior',
                'criterion_ids':['limit'],'artifact_id':'implementation'}]})
        retained={}
        for index,name in enumerate(names):
            (fixture.root/name).write_text(('/* Owner-bound source '+str(index)+' */\n')*180,encoding='utf-8')
            operation={'capability':'source.read','arguments':{'path':name}}
            row=kernel.observe(run,operation,service.tools.run(run,operation),observer='deterministic:source.read')
            retained[row['id']]=deepcopy(row['result'])
        run['semantic_cloud']=build(run);service._save(run)
        call=service._prepare_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(call['provider'],'LOCAL');self.assertLess(len(call['prompt']),18000)
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['reference_frame']['criteria'],run['criteria'])
        self.assertNotIn('source_files',data['repair_frame'])
        self.assertEqual({row['path'] for row in data['repair_frame']['source_inventory']},set(names))
        for key,result in retained.items():self.assertEqual(pointer(roots(run),'/observations/'+key+'/result'),result)
        self.assertFalse(fixture.models.calls)


if __name__=='__main__':unittest.main()
