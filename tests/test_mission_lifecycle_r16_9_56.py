"""Real reducer/background ownership and adversarial bound-evidence lineage.

Cognitive answers are controlled. No network model or Main instance is used.
Behavioral proof below comes from the registered bounded Python owner.
"""
from copy import deepcopy
import json
from threading import Event
import time
import unittest

from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_tools import ProblemTools, catalog
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as fixtures
from test_problem_acceptance_r16_9_29 import plan


def bind(state, identifier, revision=1):
    state.update(id=identifier,mission_id='mission-'+identifier,selection_policy='BOUND_ARTIFACT_V1',
        bound_subject={'selection_digest':digest({'id':'artifact-a','revision':revision})})
    return state


class MissionLifecycleTests(unittest.TestCase):
    def fixture(self):
        h=fixtures.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        return h

    def wait(self,predicate,timeout=8):
        end=time.monotonic()+timeout
        while not predicate():
            if time.monotonic()>end:self.fail('Controlled background worker did not settle')
            Event().wait(.015)

    def test_background_worker_executes_and_closes_without_poll_driving_it(self):
        h=self.fixture();models=fixtures.Models([plan(),fixtures.brief('artifact.propose',{
            'id':'answer','kind':'DATA_RESULT','value':{'n':6}})])
        service=ProblemSolving(h.owner,models=models,background=True)
        run=service.prepare({'id':'background-r56','description':'Construct and check number six'})['run']
        self.assertEqual(run['state'],'PREPARED');self.assertEqual(models.calls,[])
        service.start({'id':run['id'],'expected_digest':run['digest']})
        self.wait(lambda: not service.jobs)
        result=service.get(run['id'])['run']
        self.assertEqual(result['state'],'RESULT_READY');self.assertTrue(result['declared_outcome_verified'])
        self.assertFalse(result['goal_verified'],'No frozen operator predicate was supplied')
        self.assertEqual(result['source_effect'],'NONE');self.assertEqual(len(models.calls),2)
        self.assertTrue(all(call['id'].startswith('tiger-') for call in models.calls))
        self.assertTrue(any(row['operation']['capability']=='evidence.check' for row in result['observations']))

    def test_cancel_during_inflight_submit_preserves_late_answer_without_executing_it(self):
        h=self.fixture();entered=Event();release=Event()
        def delayed(_run):
            entered.set()
            if not release.wait(8):raise AssertionError('test did not release controlled provider')
            return fixtures.brief('artifact.propose',{'id':'late','kind':'DATA_RESULT','value':{'n':9}})
        models=fixtures.Models([delayed]);service=ProblemSolving(h.owner,models=models,
            background=True,acceptance_policy=agenda.LEGACY)
        run=service.prepare({'id':'cancel-inflight-r56','description':'Controlled cancellation race'})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        try:
            self.assertTrue(entered.wait(5));active=service.get(run['id'])['run'];call_id=active['active_call']
            self.assertEqual(active['execution_status']['presentation_state'],'WAITING_EXTERNAL_RESPONSE')
            self.assertEqual(active['execution_status']['wait']['call_id'],call_id)
            self.assertEqual(active['execution_status']['wait']['provider'],'LOCAL')
            self.assertGreaterEqual(active['execution_status']['wait']['elapsed_seconds'],0)
            self.assertIn('NOT_PROCESS_HEARTBEAT_OR_PROGRESS_PROOF',active['execution_status']['wait']['qualification'])
            cancelled=service.cancel({'id':run['id'],'expected_revision':active['revision']})['run']
            self.assertEqual(cancelled['state'],'CANCELLED');self.assertEqual(cancelled['artifacts'],{})
            self.assertNotIn('presentation_state',cancelled['execution_status'])
        finally:release.set()
        self.wait(lambda:not service.jobs)
        result=service.readback({'id':run['id']})['run']
        self.assertEqual(result['state'],'CANCELLED');self.assertEqual(result['artifacts'],{})
        self.assertEqual(result['source_effect'],'NONE');self.assertIsNone(result['active_call'])
        self.assertEqual([call['id'] for call in models.calls],[call_id])
        archived=h.owner.registry.get(result['calls'][0]['archive_ref'])['artifact']['payload']
        self.assertIn('HISTORICAL_ONLY',archived['late_result_disposition'])
        self.assertEqual(archived['result']['status'],'COMPLETED')

    def test_durable_publication_pass_does_not_reactivate_a_cancelled_or_expired_projection(self):
        from unittest.mock import patch
        for projection,terminal in (('CANCELLED','CANCELLED'),('TIMED_OUT','TIMED_OUT'),('FINISHING','TIMED_OUT')):
            with self.subTest(projection=projection,terminal=terminal):
                h=self.fixture();(h.root/'a.py').write_text('value = 1\n')
                service=h.service([fixtures.brief('source.read',{'path':'a.py'}),
                    fixtures.brief('source.edit',{'artifact_id':'code','path':'a.py',
                        'old_text':'value = 1','new_text':'value = 2'}),
                    fixtures.brief('problem.finish',{'artifact_id':'code','summary':'Publish controlled source result'})])
                result=h.execute(service,goal='Set value to 2')
                self.assertEqual(result['state'],'RESULT_READY');self.assertTrue(result['source_publication_plans'])
                # The durable owner phase is complete. Simulate a projection
                # retained as terminal after interruption/cancellation before
                # the final controller save, without undoing the real effect.
                saved=deepcopy(service._load(result['id'])['payload']);saved['state']=projection
                if terminal=='TIMED_OUT':saved['deadline_unix']=1
                service._save(saved)
                with patch.object(h.owner.source,'execute',side_effect=AssertionError('source effect replayed')):
                    observed=service.readback({'id':result['id']})['run']
                self.assertEqual(observed['state'],terminal)
                self.assertIn('TERMINAL_PROGRAM_NOT_REACTIVATED',observed['publication']['terminal_reconciliation']['qualification'])
                self.assertEqual(observed['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
                self.assertEqual((h.root/'a.py').read_text(),'value = 2\n')
                self.assertEqual(len(h.models.calls),4)

    def test_background_transport_exception_stops_as_unknown_and_reads_same_call(self):
        h=self.fixture()
        def broken(_run):raise OSError('controlled acknowledgement loss')
        models=fixtures.Models([broken]);service=ProblemSolving(h.owner,models=models,
            background=True,acceptance_policy=agenda.LEGACY)
        run=service.prepare({'id':'unknown-inflight-r56','description':'Controlled ambiguous acknowledgement'})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']});self.wait(lambda:not service.jobs)
        unknown=service.get(run['id'])['run'];call_id=unknown['active_call']
        self.assertEqual(unknown['state'],'OUTCOME_UNKNOWN');self.assertEqual(len(models.calls),1)
        self.assertFalse(unknown['execution_status']['active']);self.assertEqual(unknown['source_effect'],'NONE')
        service.background=False
        models.results[call_id]={'status':'COMPLETED','answer':json.dumps(fixtures.brief('artifact.propose',{
            'id':'recovered','kind':'DATA_RESULT','value':{'n':1}}))}
        read=service.readback({'id':run['id']})['run']
        self.assertEqual(read['state'],'OPERATING');self.assertEqual(read['pending']['capability'],'artifact.propose')
        self.assertEqual(read['artifacts'],{});self.assertEqual(len(models.calls),1)
        self.assertEqual(models.reads,[call_id])


class BoundEvidenceLineageTests(unittest.TestCase):
    def state(self,identifier='mission-a',revision=1):
        check={'path':'/answer/value/n','predicate':{'op':'equals','value':6}}
        state=kernel.create(identifier,'Construct exactly six',{},catalog(),criteria=[{
            'id':'six','description':'The result must be exactly six','check':check}])
        bind(state,identifier,revision);state['acceptance_policy']=agenda.POLICY
        agenda.plan(state,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','artifact_id':'answer','description':'Construct the result'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'answer','description':'Observe exact six',
                'depends_on':['build'],'check':check}]})
        ProblemTools().run(state,{'capability':'artifact.propose','arguments':{
            'id':'answer','kind':'DATA_RESULT','value':{'n':6}}})
        return state

    def observe(self,state,epistemic='OBS',observer='deterministic:evidence.check'):
        operation={'capability':'evidence.check','arguments':{'checks':[{
            'path':'/answer/value/n','predicate':{'op':'equals','value':6}}]}}
        result=ProblemTools().run(state,operation)
        return kernel.observe(state,operation,result,observer=observer,epistemic_class=epistemic)

    def test_same_goal_criteria_and_candidate_cannot_import_another_missions_proof(self):
        one=self.state();observed=self.observe(one)
        self.assertTrue(agenda.closure(one)['ready']);self.assertEqual(kernel.criteria_status(one)[0]['status'],'PASS')
        two=self.state('mission-b');before=kernel.evidence_digest(two)
        two['observations'].append(deepcopy(observed))
        self.assertFalse(agenda.closure(two)['ready']);self.assertEqual(kernel.criteria_status(two)[0]['status'],'UNKNOWN')
        self.assertEqual(kernel.evidence_digest(two),before)
        fresh=self.observe(two)
        self.assertNotEqual(fresh['lineage']['mission_id'],observed['lineage']['mission_id'])
        self.assertTrue(agenda.closure(two)['ready']);self.assertEqual(kernel.criteria_status(two)[0]['status'],'PASS')

    def test_same_mission_id_and_candidate_cannot_import_a_different_subject_revision(self):
        previous=self.state(revision=1);observed=self.observe(previous)
        current=self.state(revision=2);current['observations'].append(deepcopy(observed))
        self.assertFalse(agenda.closure(current)['ready']);self.assertEqual(kernel.criteria_status(current)[0]['status'],'UNKNOWN')
        self.observe(current);self.assertTrue(agenda.closure(current)['ready'])

    def test_copied_goal_agenda_is_rejected_before_its_foreign_evidence_can_be_used(self):
        one=self.state();self.observe(one);two=self.state('mission-b')
        two['goal_agenda']=deepcopy(one['goal_agenda']);two['observations']=deepcopy(one['observations'])
        with self.assertRaisesRegex(ValueError,'GOAL_AGENDA_BINDING_CHANGED'):agenda.closure(two)

    def test_lineage_does_not_promote_a_model_claim_to_observed_evidence(self):
        state=self.state();observed=self.observe(state,epistemic='INFER',observer='model:LOCAL')
        self.assertTrue(kernel.observation_current(state,observed))
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(kernel.criteria_status(state)[0]['status'],'UNKNOWN')

    def test_real_bounded_checker_receipt_is_bound_to_the_original_mission(self):
        import test_problem_python_verification_r16_9_30 as python
        h=python.BoundedPythonOwnerTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        one=h.candidate();rows=deepcopy(one.pop('goal_agenda')['obligations']);bind(one,'python-mission-a')
        agenda.plan(one,{'obligations':rows});operation=h.operation(one);result=h.tools.run(one,operation)
        self.assertEqual(result['behavior']['status'],'PASS')
        observed=kernel.observe(one,operation,result,observer='deterministic:source.check')
        agenda.record_behavior(one,['proof'],observed['id']);self.assertTrue(agenda.closure(one)['ready'])
        two=deepcopy(one);two.pop('goal_agenda');two['observations']=[];bind(two,'python-mission-b')
        agenda.plan(two,{'obligations':rows});two['observations'].append(deepcopy(observed))
        with self.assertRaisesRegex(ValueError,'OWNER_OBSERVATION_REQUIRED'):
            agenda.record_behavior(two,['proof'],observed['id'])
        self.assertFalse(agenda.closure(two)['ready'])
        own_operation=h.operation(two);own_result=h.tools.run(two,own_operation)
        own=kernel.observe(two,own_operation,own_result,observer='deterministic:source.check')
        agenda.record_behavior(two,['proof'],own['id']);self.assertTrue(agenda.closure(two)['ready'])
        self.assertFalse((h.root/python.PATH).exists());self.assertEqual(two['source_effect'],'NONE')

    def test_legacy_observation_keeps_its_original_unscoped_encoding(self):
        state=kernel.create('legacy','Exact six',{},catalog(),criteria=[{'id':'six','description':'Exact six',
            'check':{'path':'/answer/value/n','predicate':{'op':'equals','value':6}}}])
        ProblemTools().run(state,{'capability':'artifact.propose','arguments':{'id':'answer','kind':'DATA_RESULT','value':{'n':6}}})
        observed=self.observe(state)
        self.assertNotIn('lineage',observed);self.assertEqual(kernel.criteria_status(state)[0]['status'],'PASS')


if __name__=='__main__':unittest.main()
