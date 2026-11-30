"""Real Git/source owners and discriminating R53 acquisition counterexamples.

No model dispatch or replay of a historical mission. Native UI is separately
qualified against the actual HTTP application.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.repositories import _git
from lion_studio.development_git import DevelopmentGit, path_name
from lion_studio.development_history import DevelopmentHistory
from lion_studio import problem_perception as perception, problem_ranges as ranges
from lion_studio.store import digest, ConflictError


class GitWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='r53-git-')
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name); self.root = self.folder/'source'; self.root.mkdir()
        _git(None, ['init', str(self.root)])
        (self.root/'a.py').write_bytes(b'a=1\n')
        _git(self.root, ['add', 'a.py'])
        self.index = (self.root/'.git/index').read_bytes()
        self.o = SimpleNamespace(root=self.root,workspace=self.folder/'workspace',lock=RLock())
        self.o.registry=ArtifactRegistry(self.o.workspace); self.o.source=SourceWorkspace(self.o.workspace,self.root)
        self.git=DevelopmentGit(self.o)
        self.pin=sha256(b'a=1\n').hexdigest(); after='a=2\n'
        self.checked={'status':'PASS','changes':[{'path':'a.py','content':after,'expected_sha256':self.pin,'after_sha256':sha256(after.encode()).hexdigest()}]}
        self.run={'id':'mission-one','goal':'change a','source_pins':{'a.py':self.pin},
            'publication_candidate':{'artifact_digest':'candidate'},'reference':{'kind':'SOURCE_FILE','id':'a.py'},
            'observations':[], 'last_review':{'candidate_digest':'candidate','value':{'verdict':'APPROVE'}}}

    def unchanged_index(self):
        self.assertEqual((self.root/'.git/index').read_bytes(),self.index)

    def apply(self):
        r=self.git.approve(self.run,self.checked)
        plan=self.o.source.plan('replace_text','a.py',self.pin,content='a=2\n')
        receipt=self.o.source.execute(plan['plan_id'],plan['plan_digest'])
        value=self.git.integrate(r,{'receipts':[receipt]})
        return value,receipt

    def test_unborn_branch_review_integrate_diff_and_revert_preserve_index(self):
        value,_=self.apply();self.assertEqual(value['state'],'MERGED');self.assertIsNone(self.git.head())
        self.assertIn('+a=2',self.git.compare(value['id'])['items'][0]['diff'])
        parents=self.git.git('rev-list','--parents','-n','1',value['integration_commit']).decode().split()
        # First-parent history follows the integration target; the proposal
        # is the second parent of the explicit local no-ff merge.
        self.assertEqual(parents[1:],[value['base'],value['head']])
        record=self.git.load(value['id']);result=self.git.rollback(value['id'],record['revision'])
        self.assertEqual(result['payload']['state'],'REVERTED');self.assertEqual((self.root/'a.py').read_bytes(),b'a=1\n')
        self.assertEqual(self.git.ref(self.git.current_ref),result['payload']['rollback_commit']);self.unchanged_index()

    def test_stage_is_idempotent_without_source_effect(self):
        one=self.git.stage(self.run,self.checked);two=self.git.stage(self.run,self.checked)
        self.assertEqual(one,two);self.assertEqual((self.root/'a.py').read_bytes(),b'a=1\n');self.unchanged_index()

    def test_existing_head_and_staged_independent_file_are_preserved(self):
        head=self.git.commit(None,{'a.py':b'a=1\n','unrelated.txt':b'owned\n'},'initial')
        self.git.git('update-ref','HEAD',head)
        (self.root/'independent.txt').write_text('staged user change');_git(self.root,['add','independent.txt'])
        index=(self.root/'.git/index').read_bytes();value,_=self.apply()
        self.assertEqual(self.git.head(),head);self.assertEqual((self.root/'.git/index').read_bytes(),index)
        self.assertEqual(self.git.git('show',value['head']+':unrelated.txt'),b'owned\n')

    def test_stale_source_refuses_before_ref_creation(self):
        (self.root/'a.py').write_text('independent edit')
        with self.assertRaisesRegex(ConflictError,'SOURCE_CHANGED'):self.git.stage(self.run,self.checked)
        self.assertIsNone(self.git.ref(self.git.current_ref));self.unchanged_index()

    def test_stale_candidate_checks_or_review_never_approve(self):
        self.git.stage(self.run,self.checked)
        self.run['last_review']['value']['verdict']='REJECT'
        with self.assertRaisesRegex(ConflictError,'NOT_APPROVED'):self.git.approve(self.run,self.checked)
        self.run['last_review']['value']['verdict']='APPROVE'
        altered=deepcopy(self.checked);altered['extra']='different checks'
        with self.assertRaisesRegex(ConflictError,'NOT_APPROVED'):self.git.approve(self.run,altered)

    def test_ref_drift_refuses_without_touching_sources(self):
        value=self.git.stage(self.run,self.checked)
        other=self.git.commit(value['base'],{},'independent owned-ref change')
        self.git._update(self.git.current_ref,other,value['base'])
        with self.assertRaisesRegex(ConflictError,'REF_CHANGED'):self.git.approve(self.run,self.checked)
        self.assertEqual((self.root/'a.py').read_bytes(),b'a=1\n');self.unchanged_index()

    def test_rollback_refuses_foreign_changes_without_restore(self):
        value,_=self.apply();(self.root/'a.py').write_bytes(b'operator edit\n')
        record=self.git.load(value['id'])
        with self.assertRaisesRegex(ConflictError,'SOURCE_CHANGED'):self.git.rollback(value['id'],record['revision'])
        self.assertEqual((self.root/'a.py').read_bytes(),b'operator edit\n');self.unchanged_index()

    def test_rollback_refuses_stale_revision_and_nonlatest_integration(self):
        value,_=self.apply();record=self.git.load(value['id'])
        with self.assertRaisesRegex(ConflictError,'REVIEW_CHANGED'):self.git.rollback(value['id'],record['revision']-1)
        other=self.git.commit(value['integration_commit'],{},'later integration')
        self.git._update(self.git.current_ref,other,value['integration_commit'])
        with self.assertRaisesRegex(ConflictError,'NOT_CURRENT'):self.git.rollback(value['id'],record['revision'])

    def test_new_file_integration_and_rollback_remove_only_exact_created_file(self):
        c={'path':'new.py','expected_sha256':None,'content':'new=1\n','after_sha256':sha256(b'new=1\n').hexdigest()}
        self.checked['changes'].append(c);review=self.git.approve(self.run,self.checked)
        plans=[self.o.source.plan('replace_text','a.py',self.pin,content='a=2\n')]
        plans+=self.o.source.plan_create_texts([{'path':'new.py','content':'new=1\n'}])
        receipts=[self.o.source.execute(p['plan_id'],p['plan_digest']) for p in plans]
        value=self.git.integrate(review,{'receipts':receipts});record=self.git.load(value['id'])
        self.git.rollback(value['id'],record['revision']);self.assertFalse((self.root/'new.py').exists());self.unchanged_index()

    def test_quarantine_and_git_paths_rejected_before_any_access(self):
        for path in ['TESTS/fixtures/automatic_context_r16_7_5.HTML','.git/config','../x','/tmp/x','a\\b','x\ny']:
            with self.subTest(path=path),self.assertRaises(ValueError):path_name(path)

    def test_private_bare_history_for_non_git_artifact(self):
        root=self.folder/'plain';root.mkdir();(root/'a.py').write_bytes(b'a=1\n')
        self.o.root=root;self.o.source=SourceWorkspace(self.o.workspace,root);git=DevelopmentGit(self.o)
        review=git.stage(self.run,self.checked)
        self.assertEqual(review['state'],'PROPOSED');self.assertFalse((root/'.git').exists());self.assertTrue(git.private)

    def test_architecture_revision_is_a_currentness_pin_not_a_proof(self):
        profile=self.o.registry.put({'id':'profile','kind':'functional_profile','name':'target','payload':{'future':'blank header'}})['artifact']
        self.run['context']={'architecture_model':{'pin':{k:profile[k] for k in ('id','revision','digest')}}}
        self.git.stage(self.run,self.checked)
        profile['payload']['future']='different target';self.o.registry.put(profile,profile['revision'])
        with self.assertRaisesRegex(ConflictError,'ARCHITECTURE_CHANGED'):self.git.approve(self.run,self.checked)

    def test_history_is_root_scoped_filtered_and_read_only(self):
        value=self.git.stage(self.run,self.checked);history=DevelopmentHistory(self.o)
        page=history.list(self.run['reference']);self.assertEqual([r['id'] for r in page['items']],[value['id']])
        before=self.git.ref(self.git.current_ref);detail=history.detail(value['id'])
        self.assertEqual(detail['review']['state'],'PROPOSED');self.assertEqual(self.git.ref(self.git.current_ref),before)
        self.assertEqual(history.list({'kind':'SOURCE_FILE','id':'other'})['total'],0)
        self.o.root=self.folder/'different';self.assertEqual(DevelopmentHistory(self.o).list()['total'],0)

    def test_integrating_ref_exact_readback_reconciles_without_source_replay(self):
        value,_=self.apply();record=self.git.load(value['id']);value['state']='INTEGRATING'
        self.git.save(value,record['revision'])
        with patch.object(self.o.source,'execute',side_effect=AssertionError('replayed')):
            self.assertEqual(self.git.reconcile(value['id'])['state'],'MERGED')


class MissionGitTests(unittest.TestCase):
    def execute(self,publish):
        import test_problem_loop_r16_9_24 as f
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        (h.root/'a.py').write_text('value = 1\n')
        service=h.service([f.brief('source.read',{'path':'a.py'}),
            f.brief('source.edit',{'artifact_id':'code','path':'a.py','old_text':'value = 1','new_text':'value = 2'}),
            f.brief('problem.finish',{'artifact_id':'code','summary':'Updated value'})])
        run=service.prepare({'id':'r53-git-mission','description':'Set value to 2',
            'version_control':'GIT_REVIEW_V1','publish_sources':publish})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        for _ in range(100):
            run=service.advance(run['id'])['run']
            if run['state'] in {'RESULT_READY','DEFERRED','OUTCOME_UNKNOWN','TIMED_OUT'}:break
        self.assertEqual(run['state'],'RESULT_READY',run.get('reason'))
        return h,run

    def test_actual_mission_review_and_publication_link_the_git_commit(self):
        h,run=self.execute(True)
        self.assertEqual((h.root/'a.py').read_text(),'value = 2\n')
        self.assertEqual(run['publication']['git_review']['state'],'FAST_FORWARDED')
        record=DevelopmentGit(h.owner).load(run['publication']['git_review']['id'])['payload']
        self.assertEqual(record['state'],'FAST_FORWARDED')
        self.assertEqual(record['integration_commit'],record['head'])
        self.assertEqual(record['integration_graph']['parents'],[record['base']])

    def test_branch_only_mission_retains_review_without_source_writes(self):
        h,run=self.execute(False)
        self.assertEqual((h.root/'a.py').read_text(),'value = 1\n')
        self.assertEqual(run['publication']['source_effect'],'BRANCH_RETAINED')
        self.assertEqual(run['publication']['git_review']['state'],'APPROVED')



class PerceptionTests(unittest.TestCase):
    def test_late_minified_heading_cursor_reads_exact_constructor(self):
        text='const context="unrelated header";\n'+'x'*15000+";el('h1',{id:'cm-title'},'Panel Główny');button('Close');\n"
        row=perception.anchors(text,'panel.js')[0];page=ranges.select(text,row['read'])
        self.assertEqual(row['name'],'cm-title');self.assertEqual(row['line'],2)
        self.assertIn("el('h1',{id:'cm-title'},'Panel Główny')",page['content'])
        self.assertNotIn('unrelated header',page['content'])

    def test_observed_selector_maps_only_to_unique_actual_source_id(self):
        text="el('h1',{id:'cm-title'},'Panel Główny')"
        result={'status':'OBSERVED','source_basis':{'panel.js':'pin'},'source_anchors':{'panel.js':perception.anchors(text,'panel.js')},
            'surface_observation':{'items':[{'selector':'#cm-title','tag':'h1','label':'Panel Główny','visible':True}]}}
        state={'source_pins':{'panel.js':'pin'},'observations':[{'id':'observation','operation':{'capability':'source.perception'},'result':result}]}
        view=perception.view(state);self.assertEqual(view['components'][0]['source_read']['path'],'panel.js')
        self.assertIn('NOT_CURRENT_DRAFT_OR_GOAL_PROOF',view['basis'])
        state['source_pins']['panel.js']='different';self.assertIsNone(perception.view(state))

    def test_unavailable_perception_never_mints_an_observed_component(self):
        state={'source_pins':{'panel.js':'pin'},'observations':[{'id':'o','operation':{'capability':'source.perception'},
            'result':{'status':'UNAVAILABLE','source_basis':{'panel.js':'pin'},'surface_observation':None}}]}
        self.assertEqual(perception.view(state)['components'],[])
        self.assertNotIn('evidence',state)

    def test_absent_or_duplicate_selector_is_not_rebound_by_similar_words(self):
        text="el('h1',{id:'cm-title'},'Header');el('h1',{id:'cm-title'},'Header')"
        result={'status':'OBSERVED','source_basis':{'p.js':'pin'},'source_anchors':{'p.js':perception.anchors(text,'p.js')},
            'surface_observation':{'items':[{'selector':'#cm-title','tag':'h1','label':'Header'}]}}
        state={'source_pins':{'p.js':'pin'},'observations':[{'id':'o','operation':{'capability':'source.perception'},'result':result}]}
        self.assertNotIn('source_read',perception.view(state)['components'][0])


if __name__=='__main__':unittest.main()
