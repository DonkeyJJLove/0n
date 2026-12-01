"""Real private Git graph and full controlled SaaS/LOCAL mission completion."""
from copy import deepcopy
from unittest.mock import patch
import unittest
from lion_studio.development_git import DevelopmentGit,finalization_view,LINEAR
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import ConflictError
from lion_studio import problem_context as context,problem_kernel as kernel
from lion_studio.cognitive_prompt import prompt_data
import test_development_upgrade_r16_9_53 as git_fixture
import test_cognitive_mission_r86 as cycle


class FinalizationTests(unittest.TestCase):
    def test_linear_checkpoint_reuses_the_committed_source_and_rejects_empty_candidate(self):
        h = git_fixture.GitWorkflowTests('runTest')
        h.setUp()
        self.addCleanup(h.doCleanups)
        h.run['git_history_policy'] = LINEAR
        initial = h.git.commit(None, {'a.py': b'a=1\n'}, 'Baseline')
        h.git.git('update-ref', 'HEAD', initial)
        identical = deepcopy(h.checked)
        identical['changes'][0].update(content='a=1\n', after_sha256=h.pin)
        with self.assertRaisesRegex(ValueError, 'NO_SOURCE_DIFFERENCE'):
            h.git.stage(h.run, identical)
        self.assertIsNone(h.git.ref(h.git.current_ref))
        review = h.git.stage(h.run, h.checked)
        self.assertEqual(review['base'], initial)
        self.assertEqual(h.git.git('rev-parse', review['head'] + '^').decode().strip(), initial)

    def test_linear_integration_resumes_exact_intent_before_ref_update(self):
        h=git_fixture.GitWorkflowTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        h.run['git_history_policy']=LINEAR
        review=h.git.approve(h.run,h.checked)
        plan=h.o.source.plan('replace_text','a.py',h.pin,content='a=2\n')
        receipt=h.o.source.execute(plan['plan_id'],plan['plan_digest'])
        with patch.object(h.git,'_update',side_effect=RuntimeError('interrupted')):
            with self.assertRaises(RuntimeError):h.git.integrate(review,{'receipts':[receipt]})
        self.assertEqual(h.git.ref(h.git.current_ref),review['base'])
        value=h.git.reconcile(review['id'])
        self.assertEqual(value['state'],'FAST_FORWARDED')
        self.assertEqual(value['integration_commit'],review['head'])
        self.assertEqual(h.git.ref(h.git.current_ref),review['head'])
        self.assertEqual(value['integration_graph']['parents'],[review['base']])
        self.assertEqual(h.git.reconcile(review['id']),value)
        h.unchanged_index()
        record=h.git.load(review['id'])
        self.assertEqual(h.git.rollback(review['id'],record['revision'])['payload']['state'],'REVERTED')
    def test_actual_merge_has_target_first_parent_and_exact_reviewed_tree(self):
        h=git_fixture.GitWorkflowTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        value,_=h.apply();graph=value['integration_graph']
        self.assertEqual(graph['policy'],'LOCAL_BRANCH_MERGE_V2')
        actual=h.git.git('rev-list','--parents','-n','1',value['integration_commit']).decode().split()
        self.assertEqual(actual[1:],[value['base'],value['head']])
        self.assertEqual(h.git.git('rev-parse',value['head']+'^{tree}'),
            h.git.git('rev-parse',value['integration_commit']+'^{tree}'))
        self.assertEqual(h.git.ref(value['integration_ref']),value['integration_commit'])
        h.unchanged_index()
        view=finalization_view({'version_control':'GIT_REVIEW_V1','git_review':value,
            'source_effect':'APPLIED_AND_READBACK_RECONCILED'})
        self.assertEqual(view['state'],'COMPLETE');self.assertFalse(view['automatic_push'])
        self.assertTrue(all(s['status']=='DONE'for s in view['stages'][1:]))
    def test_legacy_record_and_branch_only_never_claim_complete_merge(self):
        for review,effect in [({'state':'MERGED'},'APPLIED_AND_READBACK_RECONCILED'),
                ({'state':'APPROVED','branch':'local','head':'abc'},'BRANCH_RETAINED')]:
            view=finalization_view({'version_control':'GIT_REVIEW_V1','git_review':review,'source_effect':effect})
            self.assertNotEqual(view['state'],'COMPLETE')
        self.assertEqual(finalization_view({}),{'enabled':False})
    def test_wrong_parent_tree_or_target_ref_cannot_pass_graph_readback(self):
        h=git_fixture.GitWorkflowTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        value,_=h.apply();target=h.git.ref(value['integration_ref'])
        wrong_parent=h.git.commit(value['head'],{},'wrong direction',extra_parent=value['base'])
        wrong_tree=h.git.commit(value['base'],{'a.py':b'wrong=9\n'},'wrong content',extra_parent=value['head'])
        for commit in (wrong_parent,wrong_tree):
            with self.subTest(commit=commit),self.assertRaisesRegex(ConflictError,'GRAPH_MISMATCH'):
                h.git.graph_readback(value,commit)
        h.git._update(value['integration_ref'],value['head'],target)
        with self.assertRaisesRegex(ConflictError,'TARGET_CHANGED'):
            h.git.graph_readback(value,target,require_target=True)
        h.unchanged_index()
    def test_no_change_result_needs_no_empty_git_commit(self):
        view=finalization_view({'version_control':'GIT_REVIEW_V1','state':'RESULT_READY',
            'publication_candidate':{'checks':{'changes':[]}},'source_effect':'NONE'})
        self.assertEqual(view['state'],'NO_CHANGES_REQUIRED')
        self.assertTrue(all(s['status']=='NOT_REQUIRED'for s in view['stages']))
    def test_controlled_saas_coordinator_local_worker_checks_repair_readback_and_git(self):
        h=cycle.CognitiveMissionTests('runTest');self.addCleanup(h.doCleanups)
        original_prepare=ProblemSolving.prepare;original_reason=cycle.CognitiveBoundary.reason
        original_submit=cycle.CognitiveBoundary.submit;literal_workers=[]
        def prepare(service,body):return original_prepare(service,{**body,'version_control':'GIT_REVIEW_V1'})
        def reason(boundary,run,call):
            result=original_reason(boundary,run,call)
            op=result.get('operation',{})
            if op.get('capability')=='source.worker':
                source=next(row for row in run['observations']if row['operation']['capability']=='source.read'
                    and row['result'].get('path')=='compass.py')
                op['arguments']['context_refs']=[context.child('/observations',source['id'])+'/result/content']
            return result
        def submit(boundary,run,call):
            if call['purpose']=='SOURCE_WORKER':
                self.assertEqual(call['provider'],'LOCAL');data=prompt_data(call['prompt'])
                self.assertIn(cycle.ORIGINALS['compass.py'],list(data['refs'].values()))
                self.assertEqual({f['path']for f in call['worker_binding']['files']},set(cycle.TARGETS))
                literal_workers.append(call['id'])
            return original_submit(boundary,run,call)
        with patch.object(ProblemSolving,'prepare',prepare),patch.object(cycle.CognitiveBoundary,'reason',reason),\
                patch.object(cycle.CognitiveBoundary,'submit',submit):
            host,service,models,start=h.fixture(coordinator='SAAS');run,snapshots=h.drive(service,start)
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(len(literal_workers),2)
        self.assertEqual(run['git_finalization']['state'],'COMPLETE')
        self.assertTrue(all(s['status']=='DONE'for s in run['git_finalization']['stages']))
        review=run['git_review'];git=DevelopmentGit(host.owner)
        self.assertEqual(git.ref(review['integration_ref']),review['integration_commit'])
        self.assertTrue(git.private);self.assertFalse((host.root/'.git').exists())
        self.assertFalse(run['git_finalization']['automatic_deploy'])
        self.assertTrue(any(o['result'].get('status')=='FAIL'for o in run['observations']if o['operation']['capability']=='source.check'))
        self.assertTrue(any(o['result'].get('status')=='PASS'for o in run['observations']if o['operation']['capability']=='source.check'))
        for name in cycle.TARGETS:self.assertEqual((host.root/name).read_text(),'def appearance():\n    return "compass"\n')
