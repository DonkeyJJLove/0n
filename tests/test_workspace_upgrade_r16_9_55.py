"""R55 outcome contracts, extended budgets and exact retained stage carriers."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from lion_studio import problem_kernel as kernel,problem_plan,problem_retention as retention
from lion_studio import problem_semantics,problem_delivery
from lion_studio.workspace_contracts import contract
from lion_studio.store import ConflictError,IntegrityError,digest
from lion_studio.development_history import DevelopmentHistory
import test_problem_loop_r16_9_24 as f


class WorkspaceUpgradeTests(unittest.TestCase):
    def fixture(self,**options):
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.service([])
        run=service.prepare({'id':'r55-workspace','description':'Build the requested result',**options})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        return h,service,deepcopy(service._load(run['id'])['payload'])

    def test_shared_profiles_use_actual_kernel_and_compiler_limits(self):
        packet=contract();self.assertEqual(packet['schema'],'lion.workspace-contracts/v1')
        self.assertEqual(kernel.BUDGET_BOUNDS['max_steps'],(2,4096))
        self.assertEqual(kernel.BUDGET_BOUNDS['max_model_calls'],(2,8192))
        self.assertEqual(kernel.BUDGET_BOUNDS['max_seconds'],(60,604800))
        h,service,run=self.fixture(budget={'max_steps':4096,'max_model_calls':8192,'max_seconds':604800,'max_artifact_bytes':2000000})
        self.assertEqual(run['program']['binding']['budget']['max_seconds'],604800)
        self.assertEqual(run['retention_policy'],retention.POLICY)
        for value in ({'max_steps':4097},{'max_model_calls':8193},{'max_seconds':604801},{'max_artifact_bytes':2000001}):
            with self.subTest(value=value),self.assertRaises(ValueError):kernel.budget(value)

    def test_budget_is_frozen_in_the_original_program(self):
        h,service,run=self.fixture(budget={'max_steps':256})
        run['budget']['max_steps']=512
        with self.assertRaisesRegex(ConflictError,'BOUND_INPUT_CHANGED'):service._current(run)

    def test_source_delivery_binding_does_not_offer_the_data_only_plan(self):
        h,service,run=self.fixture(delivery_mode='SOURCE_CHANGE',acceptance_policy='GOAL_OBLIGATIONS_V1')
        binding=problem_plan.bind(run);schema=problem_plan.schema(binding)
        self.assertEqual(schema['properties']['source']['type'],'object')
        with self.assertRaisesRegex(ValueError,'SOURCE_RESULT_REQUIRED'):
            problem_plan.compile(run,{'source':None,'data':[]},binding)

    def test_source_delivery_rejects_the_actual_wrong_plan_shape(self):
        h,service,run=self.fixture(delivery_mode='SOURCE_CHANGE')
        operation={'arguments':{'obligations':[{'id':'work','kind':'IMPLEMENTATION','artifact_id':'ui-standardization-plan',
            'description':'Create Scene3D.tsx and a full-width selector'}]}}
        with self.assertRaisesRegex(ValueError,'REQUIRES_SOURCE_WORK'):problem_delivery.check_plan(run,operation)
        operation['arguments']['obligations'][0]['paths']=['src/lion_studio/web/process-scene.js']
        problem_delivery.check_plan(run,operation)

    def test_a_plan_cannot_finish_a_source_change_request(self):
        h,service,run=self.fixture(delivery_mode='SOURCE_CHANGE')
        with self.assertRaisesRegex(ValueError,'REQUIRES_SOURCE_CHANGES'):
            problem_delivery.check_finish(run,{'kind':'PLAN','value':{'steps':['Implement later']}})
        problem_delivery.check_finish(run,{'kind':'SOURCE_CHANGES','value':{'changes':[]}})
        run.pop('delivery_mode');problem_delivery.check_finish(run,{'kind':'PLAN','value':{}})

    def test_source_mode_real_loop_repairs_plan_only_finish_and_writes_the_source_result(self):
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        (h.root/'a.py').write_text('value = 1\n')
        service=h.service([f.brief('source.read',{'path':'a.py'}),
            f.brief('artifact.propose',{'id':'paper','kind':'PLAN','value':{'steps':['Edit a.py later']}}),
            f.brief('problem.finish',{'artifact_id':'paper','summary':'Plan is not code'}),
            f.brief('source.edit',{'artifact_id':'code','path':'a.py','old_text':'value = 1','new_text':'value = 2'}),
            f.brief('problem.finish',{'artifact_id':'code','summary':'Materialized source result'})])
        run=service.prepare({'id':'source-repair-r55','description':'Set value to 2','delivery_mode':'SOURCE_CHANGE',
            'retention_policy':retention.POLICY})['run'];service.start({'id':run['id'],'expected_digest':run['digest']})
        for _ in range(40):
            run=service.advance(run['id'])['run']
            if run['state'] in kernel.TERMINAL|{'OUTCOME_UNKNOWN'}:break
        self.assertEqual(run['state'],'RESULT_READY',run.get('reason'))
        self.assertEqual((h.root/'a.py').read_text(),'value = 2\n')
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(run['result']['artifact_id'],'code')
        observations=service._load(run['id'])['payload']['observations']
        self.assertTrue(any('REQUIRES_SOURCE_CHANGES' in str(row['result']) for row in observations))

    def test_delivery_mode_is_bound_and_cannot_be_changed_after_launch(self):
        h,service,run=self.fixture(delivery_mode='SOURCE_CHANGE')
        run['delivery_mode']='DESIGN'
        with self.assertRaisesRegex(ConflictError,'BOUND_INPUT_CHANGED'):service._current(run)

    def test_lossless_archival_does_not_replace_history_with_a_summary(self):
        h,service,run=self.fixture(retention_policy=retention.POLICY)
        for index in range(150):
            kernel.observe(run,{'capability':'fixture.input','arguments':{'index':index}},
                {'value':'x'*1100,'index':index},observer='controlled:retention-fixture',epistemic_class='SIM')
        service._save(run);full=service._load(run['id'])['payload'];raw=h.owner.registry.get(run['id'])['artifact']['payload']
        self.assertIn('history_carriers',raw);self.assertEqual(len(raw['observations']),32)
        self.assertEqual(full['observations'],run['observations']);self.assertEqual(full['semantic_cloud'],problem_semantics.build(full))
        self.assertTrue(all(o['epistemic_class']=='SIM' for o in full['observations']))
        self.assertFalse(full['goal_verified']);self.assertEqual(full['source_effect'],'NONE')
        service._current(full)

    def test_current_large_candidate_and_context_are_exactly_recoverable(self):
        h,service,run=self.fixture(retention_policy=retention.POLICY)
        value=deepcopy(run);value['artifacts']={'large':{'kind':'DATA_RESULT','value':'x'*200000}}
        packed=retention.pack(h.owner.registry,value)
        self.assertNotIn('artifacts',packed);self.assertEqual(retention.hydrate(h.owner.registry,packed),value)
        again=retention.pack(h.owner.registry,value);self.assertEqual(packed,again)

    def test_changed_archived_carrier_is_not_silently_adopted(self):
        h,service,run=self.fixture(retention_policy=retention.POLICY)
        value=deepcopy(run);value['events']=[{'id':str(i),'value':i} for i in range(100)]
        packed=retention.pack(h.owner.registry,value);pin=packed['history_carriers']['fields']['events']['chunks'][0]
        record=h.owner.registry.get(pin['id'])['artifact'];record['payload']['value'][0]['value']='tampered'
        h.owner.registry.put(record,record['revision'])
        with self.assertRaisesRegex(IntegrityError,'PIN_CHANGED'):retention.hydrate(h.owner.registry,packed)

    def test_log_export_reads_the_complete_hydrated_journal(self):
        h,service,run=self.fixture(retention_policy=retention.POLICY)
        for index in range(210):service._event(run,'CONTROLLED_FIXTURE','event '+str(index))
        service._save(run);live=service.get(run['id'])['run'];full=service.export_log(run['id'])
        self.assertLessEqual(len(live['events']),160);self.assertLessEqual(len(live['journal']['events']),160)
        self.assertGreater(len(full['journal']['events']),200)
        self.assertEqual(full['journal']['events'][-1]['message'],'event 209')

    def test_timeline_snapshots_never_substitute_current_files_or_artifacts(self):
        h,service,run=self.fixture(retention_policy=retention.POLICY)
        source=h.root/'a.py';source.write_text('value=1\n')
        operation={'capability':'source.read','arguments':{'path':'a.py'}}
        observed=service.tools.run(run,operation);kernel.observe(run,operation,observed,observer='deterministic:source.read')
        run['artifacts']['result']={'kind':'DATA_RESULT','value':{'stage':1}}
        service._event(run,'OPERATION','first stage');one=service._save(run)
        run['artifacts']['result']['value']['stage']=2;service._event(run,'OPERATION','second stage');two=service._save(run)
        source.write_text('independent later edit\n');history=DevelopmentHistory(h.owner)
        with patch.object(h.owner.source,'read',side_effect=AssertionError('current source substituted')):
            old=history.snapshot(run['id'],one['revision']);new=history.snapshot(run['id'],two['revision']);timeline=history.timeline(run['id'])
        self.assertEqual(old['run']['artifacts']['result']['value']['stage'],1)
        self.assertEqual(new['run']['artifacts']['result']['value']['stage'],2)
        self.assertEqual(old['run']['source_pins']['a.py'],observed['sha256'])
        self.assertTrue({one['revision'],two['revision']}<={item['revision'] for item in timeline['items']})
        self.assertEqual(source.read_text(),'independent later edit\n')

    def test_real_reducer_continues_beyond_old_128_step_limit_and_keeps_full_state(self):
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        decisions=[f.brief('artifact.propose',{'id':'part-'+str(i),'kind':'DATA_RESULT','value':{'index':i}}) for i in range(130)]
        decisions.append(f.brief('problem.finish',{'artifact_id':'part-129','summary':'Controlled long reducer run'}))
        service=h.service(decisions)
        run=service.prepare({'id':'long-r55','description':'Controlled history and limit integration',
            'delivery_mode':'DATA','retention_policy':retention.POLICY,
            'budget':{'max_steps':256,'max_model_calls':512,'max_seconds':14400,'max_artifact_bytes':1000000}})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        for _ in range(700):
            run=service.advance(run['id'])['run']
            if run['state'] in kernel.TERMINAL|{'OUTCOME_UNKNOWN'}:break
        self.assertEqual(run['state'],'RESULT_READY',run.get('reason'))
        self.assertGreater(run['step'],128);self.assertEqual(run['model_calls'],131)
        full=service._load(run['id'])['payload'];self.assertEqual(len(full['artifacts']),130)
        self.assertEqual(len(full['calls']),131);self.assertEqual(len(full['briefs']),131)
        self.assertEqual(full['source_effect'],'NONE');self.assertFalse(full['goal_verified'])
        self.assertEqual(len(h.models.calls),131)
        self.assertLessEqual(len(h.owner.registry.get(run['id'])['artifact']['payload']['calls']),32)

    def test_history_snapshot_rejects_another_source_root(self):
        h,service,run=self.fixture();record=service._load(run['id']);h.owner.root=h.root.parent/'another'
        with self.assertRaisesRegex(ValueError,'HISTORY_SCOPE'):DevelopmentHistory(h.owner).snapshot(run['id'],record['revision'])


if __name__=='__main__':unittest.main()
