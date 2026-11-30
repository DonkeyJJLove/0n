"""Actual owner/controller acceptance with controlled cognitive proposals.

Native browser and live-model acceptance are separate reports. These tests
exercise the new default policy, exact source owner and zero-effect snapshots.
"""
from copy import deepcopy
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_tools import ProblemTools, catalog
from lion_studio import problem_kernel as k, problem_agenda as agenda
from lion_studio.store import digest, canonical
brief=fixtures.brief


def plan(key='answer', *, source=False):
    path='/'+key+'/value/'+('changes' if source else 'n')
    return brief('goal.plan',{'obligations':[
        {'id':'build','kind':'IMPLEMENTATION','description':'Produce the operator requested complete result',
         'artifact_id':key,**({'paths':['a.py']} if source else {})},
        {'id':'proof','kind':'EVIDENCE','description':'Observe the actual expected result on the current candidate',
         'depends_on':['build'],'artifact_id':key,
         'check':{'path':path,'predicate':{'op':'equals','value':[] if source else 6}}}]})


class AcceptanceTests(unittest.TestCase):
    setUp=fixtures.ProblemLoopTests.setUp

    def execute(self,proposals,goal='Compute the mean of 2,4,12',criteria=None):
        self.models=fixtures.Models(proposals)
        service=ProblemSolving(self.owner,models=self.models,background=False)
        prepared=service.prepare({'id':'acceptance-fixture','description':goal,'context':{'numbers':[2,4,12]},
            'criteria':criteria or [],'budget':{'max_steps':24}})['run']
        self.assertEqual(prepared['acceptance_policy'],agenda.POLICY)
        service.start({'id':prepared['id'],'expected_digest':prepared['digest']})
        for _ in range(120):
            result=service.advance(prepared['id'])['run']
            if result['state'] in k.TERMINAL|{'OUTCOME_UNKNOWN'}:return result
        self.fail('Finite controlled mission did not settle')

    def test_default_policy_requires_real_plan_and_matching_data_evidence(self):
        result=self.execute([plan(),brief('data.aggregate',{'values':[2,4,12],'operation':'mean'}),
            brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'n':6}}),
            brief('evidence.check',{'checks':[{'path':'/answer/value/n','predicate':{'op':'equals','value':6}}]}),
            brief('problem.finish',{'artifact_id':'answer','summary':'Observed mean is six'})])
        self.assertEqual(result['state'],'RESULT_READY')
        self.assertTrue(result['declared_outcome_verified'])
        self.assertFalse(result['goal_verified'],'No operator predicate was supplied')
        self.assertEqual(result['source_effect'],'NONE')
        self.assertTrue(result['goal_agenda_view']['evidence_complete'])

    def test_model_approval_without_proof_cannot_publish(self):
        result=self.execute([plan(),brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'n':5}}),
            brief('problem.finish',{'artifact_id':'answer','summary':'Trust the proposed answer'}),
            brief('problem.defer',{'reason':'Need actual evidence','missing':{'capability':'evidence.check'}})])
        self.assertEqual(result['state'],'DEFERRED');self.assertEqual(result['source_effect'],'NONE')
        self.assertFalse(result.get('declared_outcome_verified',False))
        self.assertTrue(any(o['result'].get('status')=='NEEDS_EVIDENCE' for o in result['observations']))

    def test_owner_executes_declared_data_check_without_another_model_decision(self):
        result=self.execute([plan(),brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'n':6}})])
        self.assertEqual(result['state'],'RESULT_READY')
        self.assertTrue(result['declared_outcome_verified'])
        self.assertEqual(result['model_calls'],2)
        rows=[o for o in result['observations'] if o['operation'].get('origin')=='BOUND_DECLARED_EVIDENCE_PROTOCOL']
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['operation']['capability'],'evidence.check')
        self.assertEqual(rows[0]['result']['status'],'PASS')
        self.assertEqual(result['step'],4,'Plan, candidate, actual check and result consume the same global step budget')

    def test_failed_declared_check_is_not_retried_without_a_changed_candidate(self):
        result=self.execute([plan(),brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'n':5}}),
            brief('problem.defer',{'reason':'Candidate violates the declared condition','missing':{'result':'n must be 6'}})])
        rows=[o for o in result['observations'] if o['operation'].get('origin')=='BOUND_DECLARED_EVIDENCE_PROTOCOL']
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['result']['status'],'FAIL')
        self.assertEqual(result['state'],'DEFERRED')
        self.assertFalse(result.get('declared_outcome_verified',False))

    def test_frozen_operator_predicate_is_not_replaced_by_a_weaker_derived_check(self):
        criterion={'id':'operator','description':'Exact operator number seven',
            'check':{'path':'/answer/value/n','predicate':{'op':'equals','value':7}}}
        result=self.execute([plan(),brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'n':6}}),
            brief('evidence.check',{'checks':[{'path':'/answer/value/n','predicate':{'op':'equals','value':6}}]}),
            brief('problem.finish',{'artifact_id':'answer','summary':'Derived condition passed'}),
            brief('problem.defer',{'reason':'Operator condition still unmet','missing':{'criterion':'operator'}})],criteria=[criterion])
        self.assertEqual(result['state'],'DEFERRED');self.assertFalse(result['goal_agenda_view']['declared_outcome_verified'])
        self.assertEqual(result['criteria'],[criterion])

    def test_owner_snapshot_noop_has_exact_readback_and_no_apply_receipts(self):
        (self.root/'a.py').write_text('value = 1\n',encoding='utf-8',newline='')
        result=self.execute([brief('source.read',{'path':'a.py'}),plan('code',source=True),
            brief('source.snapshot',{'artifact_id':'code','paths':['a.py']}),
            brief('evidence.check',{'checks':[{'path':'/code/value/changes','predicate':{'op':'equals','value':[]}}]}),
            brief('problem.finish',{'artifact_id':'code','summary':'Controlled no-op acceptance scope'})],
            goal='Retain the existing source without writes; validate the declared unchanged candidate')
        self.assertEqual(result['state'],'RESULT_READY');self.assertEqual(result['source_effect'],'NONE')
        self.assertTrue(result['declared_outcome_verified'])
        self.assertEqual(result['publication']['receipts'],[])
        self.assertEqual(result['publication']['readback'][0]['path'],'a.py')
        self.assertNotIn('source_publication_plans',result)
        self.assertEqual((self.root/'a.py').read_text(),'value = 1\n')

    def state(self):
        state=k.create('snapshot','Verify existing state',{},catalog());state['source_pins']={}
        return state

    def test_snapshot_requires_observed_inputs_and_cannot_hide_a_changed_candidate(self):
        (self.root/'a.py').write_text('value = 1\n',encoding='utf-8',newline='')
        state=self.state();tools=ProblemTools(self.owner.source)
        op={'capability':'source.snapshot','arguments':{'artifact_id':'code','paths':['a.py']}}
        with self.assertRaisesRegex(ValueError,'READ_AND_PINNED'):tools.run(state,op)
        tools.run(state,{'capability':'source.read','arguments':{'path':'a.py'}})
        tools.run(state,op)
        checked=tools.run(state,{'capability':'source.check','arguments':{'artifact_id':'code'}})
        self.assertEqual(checked['changes'],[]);self.assertIn('a.py',checked['baseline_pins'])
        tools.run(state,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'a.py','old_text':'1','new_text':'2'}})
        with self.assertRaisesRegex(ValueError,'MUST_NOT_REPLACE'):tools.run(state,op)
        self.assertEqual(tools.run(state,{'capability':'source.check','arguments':{'artifact_id':'code'}})['changes'][0]['content'],'value = 2\n')

    def test_snapshot_drift_and_refresh_never_revive_old_empty_candidate_evidence(self):
        (self.root/'a.py').write_text('value = 1\n',encoding='utf-8',newline='')
        state=self.state();tools=ProblemTools(self.owner.source)
        tools.run(state,{'capability':'source.read','arguments':{'path':'a.py'}})
        op={'capability':'source.snapshot','arguments':{'artifact_id':'code','paths':['a.py']}}
        tools.run(state,op);before=deepcopy(state['baseline_candidates'])
        (self.root/'a.py').write_text('value = 2\n',encoding='utf-8',newline='')
        with self.assertRaisesRegex(ValueError,'SNAPSHOT_STALE'):
            tools.run(state,{'capability':'source.check','arguments':{'artifact_id':'code'}})
        state['source_pins']['a.py']=self.owner.source.read('a.py')['sha256']
        with self.assertRaisesRegex(ValueError,'NEW_BASIS_REQUIRES_NEW_ARTIFACT'):tools.run(state,op)
        self.assertEqual(state['baseline_candidates'],before)

    def test_model_created_empty_source_artifact_is_not_an_owner_snapshot(self):
        state=self.state();state['artifacts']['fake']={'id':'fake','kind':'SOURCE_CHANGES','value':{'changes':[]}}
        with self.assertRaisesRegex(ValueError,'OWNER_SNAPSHOT'):
            ProblemTools(self.owner.source).run(state,{'capability':'source.check','arguments':{'artifact_id':'fake'}})

    def test_new_controller_refuses_support_only_plan_before_adopting_it(self):
        bad=brief('goal.plan',{'obligations':[
            {'id':'compute','description':'Compute the requested mean','kind':'SOURCE','target':'data.aggregate'},
            {'id':'verify','description':'Observe the requested result','kind':'CAPABILITY','target':'evidence.check'}]})
        result=self.execute([bad,plan(),brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'n':6}}),
            brief('evidence.check',{'checks':[{'path':'/answer/value/n','predicate':{'op':'equals','value':6}}]})])
        self.assertEqual(result['state'],'RESULT_READY');self.assertTrue(result['declared_outcome_verified'])
        self.assertEqual([r['id'] for r in result['goal_agenda']['obligations']],['build','proof'])
        self.assertTrue(any('OUTCOME_AND_EVIDENCE_REQUIRED' in str(o['result']) for o in result['observations']))

    def test_local_generation_closes_its_carrier_without_losing_public_semantic_extensions(self):
        from lion_studio.problem_tools import action_response_schema
        local=action_response_schema(strict_carrier=True,allowed_ids=['goal.plan','problem.defer'])
        self.assertFalse(local['additionalProperties']);self.assertNotIn('notes',local['properties'])
        self.assertFalse(local['properties']['core']['additionalProperties'])
        operation=local['properties']['operation']['oneOf'][0]
        kinds={row['properties']['kind']['enum'][0] for row in operation['properties']['arguments']['properties']['obligations']['items']['oneOf']}
        self.assertEqual(kinds,{'IMPLEMENTATION','EVIDENCE'})
        supplied=brief('data.aggregate',{'values':[2,4,12],'operation':'mean'},extra_semantics={'reason':'Retained model annotation'})
        self.assertEqual(k.decode(supplied)['extra_semantics'],supplied['extra_semantics'])

    def test_snapshot_and_repair_preserve_explicit_crlf_bytes(self):
        (self.root/'a.py').write_bytes(b'value = 1\r\n')
        state=self.state();tools=ProblemTools(self.owner.source)
        tools.run(state,{'capability':'source.read','arguments':{'path':'a.py'}})
        tools.run(state,{'capability':'source.snapshot','arguments':{'artifact_id':'code','paths':['a.py']}})
        tools.run(state,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'a.py','old_text':'1','new_text':'2'}})
        checked=tools.run(state,{'capability':'source.check','arguments':{'artifact_id':'code'}})
        self.assertEqual(checked['changes'][0]['content'],'value = 2\r\n')
        self.assertEqual((self.root/'a.py').read_bytes(),b'value = 1\r\n')

    def test_worker_indexes_large_plan_but_preserves_explicit_full_inputs(self):
        from lion_studio import problem_worker
        state=k.create('bounded-worker','The complete operator goal must survive unchanged',
            {'selected':'Explicit selected data '+('x'*1200)},catalog())
        state['acceptance_policy']=agenda.POLICY
        rows=[{'id':'part'+str(index),'kind':'IMPLEMENTATION' if index<16 else 'EVIDENCE',
            'description':('A complete requirement covering dependencies and limitations. '*30)[:1200],
            'artifact_id':'implementation',**({'paths':['settings.py']} if index<16 else {})} for index in range(32)]
        state['context']['source_index']=[{'path':'settings.py'}]
        agenda.plan(state,{'obligations':rows})
        operation={'arguments':{'artifact_id':'implementation','task':'Set the single current LIMIT from 1 to 5',
            'context_refs':['/problem/goal_agenda/obligations/31','/selected']}}
        binding={'files':[{'source_index':0,'path':'settings.py','content':'LIMIT = 1\n'}]}
        before=deepcopy(state)
        data=problem_worker.task_data(state,operation,binding)
        self.assertEqual(state,before,'A representation must not mutate the plan or evidence')
        self.assertEqual(data['goal'],state['goal']);self.assertEqual(data['task'],operation['arguments']['task'])
        self.assertEqual(data['files'],binding['files']);self.assertEqual(data['criteria'],state['criteria'])
        self.assertEqual(data['refs']['/problem/goal_agenda/obligations/31'],rows[31])
        self.assertEqual(data['refs']['/selected'],state['context']['selected'])
        indexed=data['goal_obligations']['obligations']
        self.assertEqual([row['id'] for row in indexed],[row['id'] for row in rows])
        for index,row in enumerate(indexed):
            self.assertEqual(row['read'],'/problem/goal_agenda/obligations/'+str(index))
            self.assertEqual(len(row['description']),160);self.assertFalse(row['description_complete'])
            self.assertEqual(row['description_length'],1200);self.assertNotIn('evidence',row)
            self.assertNotIn('check',row)
        self.assertLess(len(canonical(data)),20000)

    def test_worker_large_path_and_dependency_metadata_has_exact_bounded_reads(self):
        from lion_studio import problem_worker
        state=self.state();state['acceptance_policy']=agenda.POLICY
        rows=[{'id':'part'+str(index),'kind':'IMPLEMENTATION','description':'Current work',
            'artifact_id':'implementation','paths':['p'+str(n)+'/'+('x'*900)+'.js' for n in range(8)],
            **({'depends_on':['part'+str(n) for n in range(index)]} if index<13 else {})} for index in range(16)]
        state['context']['source_index']=[{'path':name} for name in rows[0]['paths']]
        agenda.plan(state,{'obligations':rows})
        operation={'arguments':{'artifact_id':'implementation','task':'One small edit'}}
        data=problem_worker.task_data(state,operation,{'files':[]})
        self.assertLess(len(canonical(data)),20000)
        for index,row in enumerate(data['goal_obligations']['obligations']):
            self.assertEqual(row['paths']['projection'],'WINDOW_OF_RETAINED_VALUE')
            self.assertEqual(row['paths']['read'],'/problem/goal_agenda/obligations/'+str(index)+'/paths')


if __name__=='__main__':unittest.main()
