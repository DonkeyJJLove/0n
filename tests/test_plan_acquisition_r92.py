"""Bounded acquisition of admitted plan input, never execution or proof."""
from copy import deepcopy
from unittest.mock import patch
import unittest
from lion_studio import problem_kernel as kernel,problem_context as context,problem_agenda as agenda,problem_generation as generation
from lion_studio.problem_tools import catalog
from lion_studio.store import canonical,digest


class PlanAcquisitionTests(unittest.TestCase):
    def state(self,count=8):
        state=kernel.create('plan-input','Create and verify a numerical transform',{},catalog(),limits={'max_steps':64})
        state.update(state='REASONING',acceptance_policy=agenda.POLICY,coordination_policy=generation.POLICY)
        rows=[{'id':'part-'+str(i),'kind':'IMPLEMENTATION','artifact_id':'result',
            'description':('Distinct retained work '+str(i)+'. ')*20,'paths':['work_'+str(i)+'.py']}for i in range(count)]
        agenda._adopt(state,None,rows);return state

    def read(self,state,pointer,**arguments):
        from test_problem_knowledge_r16_9_29 import brief
        op=kernel.reserve(state,brief('context.read',{'pointer':pointer,**arguments}))
        self.assertIsNotNone(op)
        result=context.read(state,op['arguments'])
        return kernel.settle(state,op['id'],result,observer='deterministic:context.read')

    def observe(self,state,pointer,**arguments):
        op={'capability':'context.read','arguments':{'pointer':pointer,**arguments}}
        return kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')

    def units(self,row):return row['knowledge_acquisition']['new_units']

    def test_indexed_parent_does_not_consume_unread_child_contents(self):
        state=self.state();parent=self.read(state,'/problem/goal_agenda/obligations',offset=4,limit=4,keys=False)
        self.assertEqual(parent['result']['status'],'INDEXED')
        self.assertTrue(all('read'in item for item in parent['result']['value']['items']))
        child=self.read(state,'/problem/goal_agenda/obligations/4',offset=0,limit=10000,keys=False)
        self.assertGreater(self.units(child),100);self.assertEqual(state['stalls'],0)
        self.assertEqual(child['result']['value'],state['goal_agenda']['obligations'][4])

    def test_more_than_three_distinct_children_do_not_trigger_stagnation(self):
        state=self.state()
        for index in range(8):
            row=self.read(state,'/problem/goal_agenda/obligations/'+str(index))
            self.assertGreater(self.units(row),0);self.assertEqual(state['state'],'REASONING')
            self.assertEqual(state['stalls'],0)
        self.assertEqual(kernel.evidence_digest(state),digest([]))
        self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')

    def test_full_literal_parent_then_its_children_and_aliases_have_no_new_values(self):
        state=self.state(1);row=self.observe(state,'/problem/goal_agenda/obligations/0')
        for ref in ('/problem/goal_agenda/obligations/0/description','/observations/'+row['id']+'/result/value',
                '/problem/goal_agenda/obligations/0'):
            self.assertEqual(self.units(self.observe(state,ref)),0)

    def test_overlapping_text_windows_union_exact_unicode_coordinates(self):
        state=self.state(1);ref='/problem/goal_agenda/obligations/0/description'
        first=self.observe(state,ref,offset=0,limit=100);second=self.observe(state,ref,offset=50,limit=100)
        third=self.observe(state,ref,offset=25,limit=50)
        self.assertGreaterEqual(self.units(first),100);self.assertEqual(self.units(second),50);self.assertEqual(self.units(third),0)
        row=state['goal_agenda']['obligations'][0];row['description']='żółć😀'*40
        agenda._adopt(state,state['goal_agenda'],[row])
        a=self.observe(state,ref,offset=0,limit=10);b=self.observe(state,ref,offset=10,limit=10)
        self.assertGreaterEqual(self.units(a),10);self.assertEqual(self.units(b),10)

    def test_field_names_are_not_field_values(self):
        state=self.state(1);ref='/problem/goal_agenda/obligations/0'
        names=self.observe(state,ref,keys=True);body=self.observe(state,ref+'/description')
        self.assertGreater(self.units(names),0);self.assertGreater(self.units(body),100)
        self.assertEqual(self.units(self.observe(state,ref,keys=True)),0)

    def test_root_metadata_does_not_reserve_the_entire_plan(self):
        state=self.state();self.observe(state,'/problem/goal_agenda',offset=0,limit=10000,keys=False)
        row=self.observe(state,'/problem/goal_agenda/obligations/6/description')
        self.assertGreater(self.units(row),100)

    def test_persistent_ledger_prevents_alias_and_restart_inflation(self):
        state=self.state(1);row=self.observe(state,'/problem/goal_agenda/obligations/0')
        state=kernel.strict_json(state)
        for _ in range(8):
            row=self.observe(state,'/observations/'+row['id']+'/result/value')
            self.assertEqual(self.units(row),0)

    def test_reordered_rows_and_replaced_generated_handles_are_not_new_meaning(self):
        state=self.state(2)
        for index in range(2):self.observe(state,'/problem/goal_agenda/obligations/'+str(index))
        rows=deepcopy(state['goal_agenda']['obligations'][::-1])
        for index,row in enumerate(rows):row['id']='new-handle-'+str(index)
        agenda._adopt(state,state['goal_agenda'],rows)
        for index in range(2):self.assertEqual(self.units(self.observe(state,'/problem/goal_agenda/obligations/'+str(index))),0)

    def test_changed_literal_meaning_can_be_read_once_without_becoming_evidence(self):
        state=self.state(1);ref='/problem/goal_agenda/obligations/0'
        self.observe(state,ref);rows=deepcopy(state['goal_agenda']['obligations']);rows[0]['description']='A different precise future transformation'
        agenda._adopt(state,state['goal_agenda'],rows)
        self.assertGreater(self.units(self.observe(state,ref)),0)
        self.assertEqual(self.units(self.observe(state,ref)),0);self.assertEqual(kernel.evidence_digest(state),digest([]))

    def test_literal_json_resembling_a_transport_window_is_not_interpreted_as_a_view(self):
        state=self.state(1);rows=deepcopy(state['goal_agenda']['obligations']);rows[0]['kind']='EVIDENCE';rows[0].pop('paths')
        rows[0]['check']={'path':'/result/value','predicate':{'op':'equals','value':{'projection':'WINDOW_OF_RETAINED_VALUE','text':'literal'}}}
        agenda._adopt(state,state['goal_agenda'],rows)
        row=self.observe(state,'/problem/goal_agenda/obligations/0/check')
        self.assertGreater(self.units(row),0);self.assertEqual(self.units(self.observe(state,'/problem/goal_agenda/obligations/0/check/predicate/value/text')),0)

    def test_legacy_or_unbound_plan_preserves_the_original_metadata_only_rule(self):
        state=self.state(1);state['goal_agenda']={'revision':1,'obligations':[{'description':'future intent'}]}
        first=self.observe(state,'/problem/goal_agenda');child=self.observe(state,'/problem/goal_agenda/obligations/0/description')
        self.assertEqual(self.units(first),1);self.assertEqual(self.units(child),0)

    def test_stable_metadata_and_repeated_reads_still_exhaust_the_existing_stall_budget(self):
        from test_problem_knowledge_r16_9_29 import brief
        state=self.state(1);ref='/problem/goal_agenda/obligations/0';self.read(state,ref)
        for _ in range(state['budget']['max_stalls']):
            kernel.reserve(state,brief('context.read',{'pointer':ref}))
        self.assertEqual(state['state'],'DEFERRED');self.assertEqual(state['defer']['reason'],'NO_ADMISSIBLE_PROGRESS')
        self.assertEqual(state['budget']['max_stalls'],3)

    def test_capacity_and_forged_or_inference_results_cannot_create_unbounded_progress(self):
        state=self.state(8);self.observe(state,'/problem/goal_agenda')
        op={'capability':'context.read','arguments':{'pointer':'/problem/goal_agenda/obligations/0/description'}}
        result=context.read(state,op['arguments']);fake=deepcopy(result);fake['value']='foreign'
        row=kernel.observe(state,op,fake,observer='deterministic:context.read');self.assertEqual(self.units(row),0)
        row=kernel.observe(state,op,result,observer='model:SAAS',epistemic_class='INFER');self.assertNotIn('knowledge_acquisition',row)
        with patch('lion_studio.problem_knowledge.MAX_ROOTS',len(state['knowledge_ledger']['roots'])):
            row=kernel.observe(state,op,result,observer='deterministic:context.read')
            self.assertEqual(self.units(row),0);self.assertEqual(row['knowledge_acquisition']['reason'],'ACQUISITION_LEDGER_CAPACITY')


class PlanMissionTests(unittest.TestCase):
    def test_eight_plan_text_windows_precede_real_failed_code_repair_and_publication(self):
        import test_role_context_r89 as numeric
        import test_problem_loop_r16_9_24 as loop
        from lion_studio.cognitive_prompt import prompt_data
        from lion_studio.problem_solving import ProblemSolving
        import json
        observed=[];create=ProblemSolving
        def service(owner,*,models,background):
            original=models.submit;reads=0
            def submit(run,call):
                nonlocal reads
                if call['purpose']=='REASON'and run.get('goal_agenda')and reads<8:
                    start=reads*80;reads+=1;models.calls.append(deepcopy(call))
                    answer=loop.brief('context.read',{'pointer':'/problem/goal_agenda/obligations/0/description',
                        'offset':start,'limit':80,'keys':False})
                    result={'status':'COMPLETED','answer':json.dumps(answer),'receipt':{'id':call['id'],'qualification':'CONTROLLED_MODEL_BOUNDARY'}}
                    models.results[call['id']]=deepcopy(result);return result
                result=original(run,call)
                if call['purpose']=='REASON'and result.get('answer'):
                    answer=json.loads(result['answer']);operation=answer.get('operation')or{}
                    if operation.get('capability')=='goal.plan':
                        operation['arguments']['source']['work'][0]['description']+=' Preserve the numerical interface and documentation while implementing the declared mapping.'*8
                        result['answer']=json.dumps(answer);models.results[call['id']]=deepcopy(result)
                if call['purpose']=='REASON':
                    data=prompt_data(call['prompt']);delivery=data.get('latest_tool_result')or{}
                    if delivery.get('capability')=='context.read':observed.append(deepcopy(delivery))
                return result
            models.submit=submit;return create(owner,models=models,background=background)
        helper=numeric.MathematicalMissionTests('test_numerical_goal_with_registry_artifact_local_worker_real_counterexample_and_publication')
        try:
            with patch.object(numeric,'ProblemSolving',side_effect=service):
                helper.test_numerical_goal_with_registry_artifact_local_worker_real_counterexample_and_publication()
        finally:helper.doCleanups()
        self.assertTrue(observed)
