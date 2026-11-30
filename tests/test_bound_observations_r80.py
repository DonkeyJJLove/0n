"""Controlled owner facts retain exact mission lineage across projections.

These tests exercise retained-observation integrity and isolation, not the
quality of a model answer or execution of the behavior described by a fixture.
"""
from copy import deepcopy
from hashlib import sha256
import unittest

from lion_studio import problem_kernel as kernel,problem_work_review as review
from lion_studio import problem_worker as worker
from lion_studio import problem_cognitive_material as material
from lion_studio import problem_verification_view as verification
from lion_studio.problem_generation import POLICY
from lion_studio.problem_tools import catalog
from lion_studio.store import digest


class BoundObservationTests(unittest.TestCase):
    def fixture(self, *, bound=True):
        state=kernel.create('mission-observation-target','Match the actual selected reference',{},catalog())
        state['mission_id']='mission-target'
        state['coordination_policy']=POLICY
        if bound:
            state.update(selection_policy='BOUND_ARTIFACT_V1',
                bound_subject={'selection_digest':'selection-target'})
        text='.panel { color: blue; }\n';pin=sha256(text.encode()).hexdigest()
        work={'id':'work','kind':'IMPLEMENTATION','artifact_id':'code','paths':['panel.css'],
            'description':'Match panel to a literal reference'}
        artifact={'id':'code','kind':'SOURCE_CHANGES','value':{'changes':[{'path':'panel.css','content':text}]}}
        state.update(artifacts={'code':artifact},source_pins={'panel.css':pin},
            goal_agenda={'obligations':[work]})
        source=kernel.observe(state,{'capability':'source.read','arguments':{'path':'panel.css'}},
            {'status':'OBSERVED','path':'panel.css','sha256':pin,'content':text,
             'start_line':1,'end_line':1,'start_offset':0,'end_offset':len(text),
             'file_complete':True,'selection':{'range_complete':True}},
            observer='deterministic:source.read')
        checked=kernel.observe(state,{'capability':'source.check','arguments':{'artifact_id':'code'}},
            {'status':'PASS','artifact_id':'code','artifact_digest':digest(artifact),
             'behavior':{'status':'PASS','cases':[{'id':'scoped-render','status':'PASS'}]}},
            observer='deterministic:source.check')
        discovered=kernel.observe(state,{'capability':'verification.discover','arguments':{'id':'checker-a'}},
            {'status':'OBSERVED','providers':[{'id':'checker-a'}]},
            observer='deterministic:verification.discover')
        return state,work,source,checked,discovered

    def empty_basis(self,state):
        clean=deepcopy(state);clean['observations']=[]
        return material.basis(clean)

    def assert_excluded(self,state,work):
        self.assertEqual(worker.source_context_windows(state),[])
        observed=review.material(state,work)
        self.assertEqual(observed['source_acquisitions'],[])
        self.assertEqual(observed['observed_checks'],[])
        self.assertIsNone(verification.selected_checker(state,['checker-a']))
        self.assertEqual(material.basis(state),self.empty_basis(state))

    def test_valid_bound_source_check_and_checker_keep_the_owner_fact_digest(self):
        state,work,source,checked,discovered=self.fixture()
        before=deepcopy(state)
        for row in (source,checked,discovered):
            self.assertEqual(row['lineage'],kernel.observation_lineage(state))
            self.assertEqual(row['fact_digest'],kernel.observation_fact_digest(row))
            self.assertTrue(kernel.observation_current(state,row))
        acquired=review.material(state,work)
        self.assertEqual(worker.source_context_windows(state)[0]['source_observation_id'],source['id'])
        self.assertEqual(len(acquired['source_acquisitions']),1)
        self.assertEqual(acquired['source_acquisitions'][0]['content'],'.panel { color: blue; }\n')
        self.assertEqual(len(acquired['observed_checks']),1)
        self.assertEqual(verification.selected_checker(state,['checker-a']),'checker-a')
        self.assertNotEqual(material.basis(state),self.empty_basis(state))
        without_check=deepcopy(state)
        without_check['observations']=[row for row in without_check['observations'] if row['id']!=checked['id']]
        self.assertNotEqual(material.basis(state),material.basis(without_check))
        self.assertEqual(state,before);self.assertFalse(state['goal_verified'])
        self.assertEqual(state['source_effect'],'NONE')

    def test_legacy_owner_observations_keep_their_original_digest_and_scope(self):
        state,work,source,checked,discovered=self.fixture(bound=False)
        for row in (source,checked,discovered):
            self.assertNotIn('lineage',row)
            self.assertEqual(row['fact_digest'],kernel.observation_fact_digest(row))
        self.assertEqual(len(review.material(state,work)['source_acquisitions']),1)
        self.assertEqual(len(review.material(state,work)['observed_checks']),1)
        self.assertEqual(verification.selected_checker(state,['checker-a']),'checker-a')
        self.assertNotEqual(material.basis(state),self.empty_basis(state))

    def test_same_bytes_from_another_mission_or_context_are_not_current(self):
        original,work,_,_,_=self.fixture()
        for field,value in (('id','another-problem'),('mission_id','another-mission'),
                ('context_digest','another-context')):
            with self.subTest(field=field):
                state=deepcopy(original);state[field]=value
                self.assert_excluded(state,work)
        state=deepcopy(original);state['bound_subject']['selection_digest']='another-subject'
        self.assert_excluded(state,work)

    def test_self_consistent_foreign_lineage_is_rejected_even_with_matching_hashes(self):
        original,work,_,_,_=self.fixture()
        for field,value in (('problem_id','another-problem'),('mission_id','another-mission'),
                ('context_digest','another-context'),('subject_digest','another-subject')):
            with self.subTest(field=field):
                state=deepcopy(original)
                for row in state['observations']:
                    row['lineage'][field]=value
                    row['fact_digest']=kernel.observation_fact_digest(row)
                self.assert_excluded(state,work)

    def test_missing_lineage_and_payload_or_ancestry_tampering_are_rejected(self):
        original,work,_,_,_=self.fixture()
        for mutation in ('missing-lineage','payload','ancestry'):
            with self.subTest(mutation=mutation):
                state=deepcopy(original)
                for row in state['observations']:
                    if mutation=='missing-lineage':
                        row.pop('lineage');row['fact_digest']=kernel.observation_fact_digest(row)
                    elif mutation=='payload':row['result']['unbound_added_value']='tampered'
                    else:row['ancestry'].append('foreign-call')
                self.assert_excluded(state,work)

    def test_legacy_payload_tampering_does_not_gain_acceptance_from_no_lineage_policy(self):
        state,work,_,_,_=self.fixture(bound=False)
        for row in state['observations']:row['result']['unbound_added_value']='tampered'
        self.assert_excluded(state,work)

    def test_bound_reference_capture_keeps_reference_read_only_and_rechecks_physical_pin(self):
        import test_problem_loop_r16_9_24 as fixtures
        host=fixtures.ProblemLoopTests('runTest');host.setUp();self.addCleanup(host.doCleanups)
        state,work,_,_,_=self.fixture()
        text=state['artifacts']['code']['value']['changes'][0]['content']
        (host.root/'panel.css').write_bytes(text.encode())
        state['candidate_source_bases']={'code':{'panel.css':state['source_pins']['panel.css']}}
        reference_text='.reference { color: blue; border-radius: 8px; }\n'
        (host.root/'reference.css').write_bytes(reference_text.encode())
        raw=host.owner.source.read('reference.css');state['source_pins']['reference.css']=raw['sha256']
        acquired=kernel.observe(state,{'capability':'source.read','arguments':{'path':'reference.css'}},
            {'status':'OBSERVED','path':'reference.css','sha256':raw['sha256'],'content':reference_text,
             'start_line':1,'end_line':1,'start_offset':0,'end_offset':len(reference_text),'file_complete':True},
            observer='deterministic:source.read')
        reference='/observations/'+acquired['id']+'/result/content'
        operation={'capability':'source.worker','arguments':{'provider':'LOCAL','artifact_id':'code',
            'obligation_id':work['id'],'task':'Match only the literal reference color',
            'sources':[{'path':'panel.css','selection':'CURRENT_FILE'}],'context_refs':[reference]}}
        before=deepcopy(state)
        captured=worker.capture(state,operation,host.owner.source)
        self.assertEqual([row['path'] for row in captured['files']],['panel.css'])
        self.assertEqual([row['path'] for row in captured['context_input_windows']],['reference.css'])
        self.assertTrue(captured['context_input_windows'][0]['read_only'])
        self.assertEqual(captured['context_input_windows'][0]['source_fact_digest'],acquired['fact_digest'])
        self.assertEqual(state,before);self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual((host.root/'reference.css').read_bytes(),reference_text.encode())
        foreign=deepcopy(operation)
        foreign['arguments']['sources'].append({'path':'reference.css','selection':'CURRENT_FILE'})
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_WORK_SCOPE'):
            worker.capture(state,foreign,host.owner.source)
        (host.root/'reference.css').write_bytes((reference_text+'/* concurrent edit */').encode())
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_CONTEXT_SOURCE_CHANGED'):
            worker.capture(state,operation,host.owner.source)


if __name__=='__main__':unittest.main()
