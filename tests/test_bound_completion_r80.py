"""R80 bound-lineage facts reach construction checks, diagnosis and review.

Private source workspace, real literal source owner and bounded AST checker;
controlled cognitive packet capture only. No live model or publication.
"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import Mock

from lion_studio import problem_agenda as agenda,problem_kernel as kernel
from lion_studio import problem_generation as generation
from lion_studio import problem_python_verification as checker
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_tools import ProblemTools,catalog
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.store import digest,now
import test_problem_loop_r16_9_24 as loops
from test_problem_generation_r16_9_50 import approved_work_opinions

PATH='utils/numbers.py'
BEFORE='def double(value):\n    return value + 1\n'
AFTER='def double(value):\n    return value * 2\n'


class BoundCompletionTests(unittest.TestCase):
    def state(self,report=False):
        temp=TemporaryDirectory(prefix='bound-r80-');self.addCleanup(temp.cleanup)
        root=Path(temp.name)/'project';root.mkdir();workspace=Path(temp.name)/'workspace';workspace.mkdir()
        target=root/PATH;target.parent.mkdir();target.write_bytes(BEFORE.encode())
        source=SourceWorkspace(workspace,root);tools=ProblemTools(source)
        state=kernel.create('private-bound-r80','Create doubling behavior and retain its assessment',{},catalog())
        state.update(acceptance_policy=agenda.POLICY,selection_policy='BOUND_ARTIFACT_V1',
            bound_subject={'selection_digest':'a'*64},mission_id='private-bound-mission-r80',
            coordinator='LOCAL',review_provider='LOCAL',model_calls=0,calls=[],source_pins={},
            created_at=now(),source_root_binding=digest(str(root)),request_digest='b'*64,
            source_workflow={'artifact_id':None},coordination_policy=generation.POLICY)
        state['bound_subject'].update(artifact={'id':'controlled-A','name':'Controlled source artifact','revision':1},
            ref={'kind':'ARTIFACT','id':'controlled-A','revision':1},identity_ref='artifact:controlled-A',
            origin='SCENE',context_digest=state['context_digest'],projection_digest='c'*64,
            materialization_digest='d'*64,historical=False,relations=[],dependencies=[],source_pins=[])
        rows=[{'id':'build','kind':'IMPLEMENTATION','artifact_id':'code','paths':[PATH],
                'description':'Implement the pure double function using multiplication.'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'code','depends_on':['build'],
                'description':'Observe double(3)=6 using the registered bounded checker.'}]
        if report:rows.extend([
            {'id':'report','kind':'IMPLEMENTATION','artifact_id':'assessment','description':'Retain the observed checker result as a non-file assessment.'},
            {'id':'report-proof','kind':'EVIDENCE','artifact_id':'assessment','depends_on':['report'],
                'description':'Compare the assessment with the actual retained checker receipt.'}])
        agenda.plan(state,{'obligations':rows})
        read={'capability':'source.read','arguments':{'path':PATH}}
        original=kernel.observe(state,read,tools.run(state,read),observer='deterministic:source.read')
        tools.run(state,{'capability':'source.edit','arguments':{'artifact_id':'code','path':PATH,'old_text':BEFORE,'new_text':AFTER}})
        work=state['goal_agenda']['obligations'][0]
        worker=kernel.observe(state,{'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':'build'},
            'work_obligation_digest':digest(work)},
            {'status':'PROPOSED','needs':[],'changed_paths':[PATH]},observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        service=object.__new__(ProblemSolving);service.o=SimpleNamespace(source=source);service.tools=tools
        service._review_location=lambda state:'LOCAL';service._event=Mock();service._save=lambda state:state
        service.view=lambda state:state;service._load=lambda identifier:state
        service._new_call=lambda state,**kwargs:{'id':'private-packet','purpose':kwargs['purpose'],'data':deepcopy(kwargs['data'])}
        return service,state,root,original,worker

    def check(self,service,state,expected=6,bind=True):
        operation={'capability':'source.check','arguments':{'artifact_id':'code','behavior_provider':checker.POLICY,
            'configuration':{'path':PATH,'function':'double','cases':[{'id':'proof','args':[3],'predicate':{'op':'equals','value':expected}}]},
            'obligation_ids':['proof']},'goal_evidence_binding':agenda.behavior_binding(state,['proof'],'code')}
        result=service.tools.run(state,operation)
        row=kernel.observe(state,operation,result,observer='deterministic:source.check')
        if bind:agenda.record_behavior(state,['proof'],row['id'])
        return row

    def foreign(self,row):
        row['lineage']['mission_id']='other-mission'
        row['fact_digest']=kernel.observation_fact_digest(row)

    def test_actual_bound_candidate_worker_opinion_and_pass_close_only_the_declared_scope(self):
        service,state,root,original,worker=self.state();before=deepcopy(state['artifacts'])
        self.assertEqual(kernel.observation_fact_digest(original),original['fact_digest'])
        self.assertEqual(kernel.observation_fact_digest(worker),worker['fact_digest'])
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'PROPOSED')
        row=self.check(service,state);self.assertEqual(row['result']['status'],'PASS')
        self.assertTrue(kernel.observation_current(state,row));self.assertTrue(agenda.closure(state)['ready'])
        self.assertEqual(state['artifacts'],before);self.assertEqual((root/PATH).read_bytes(),BEFORE.encode())
        self.assertNotEqual(state['state'],'RESULT_READY');self.assertEqual(state['source_effect'],'NONE')
        self.assertNotIn('publication',state)

    def test_frontier_does_not_select_newer_foreign_or_tampered_worker_attempt(self):
        service,state,_,_,worker=self.state();work=state['goal_agenda']['obligations'][0]
        self.assertEqual(generation.attempt(state,work)['id'],worker['id'])
        for kind in ('foreign','tamper'):
            alias=deepcopy(worker);alias['id']='newer-'+kind
            if kind=='foreign':self.foreign(alias)
            else:alias['result']['needs']=['A substituted input claim']
            state['observations'].append(alias)
            self.assertEqual(generation.attempt(state,work)['id'],worker['id'])
        self.assertEqual(state['source_effect'],'NONE')

    def test_bound_failure_is_delivered_to_diagnosis_with_literal_original_reference(self):
        service,state,_,original,_=self.state();row=self.check(service,state,expected=7)
        call=service._verification_call(state,failure_review=True);self.assertIsNotNone(call)
        data=call['data'];self.assertEqual(data['current_check_attempts'][0]['fact_digest'],row['fact_digest'])
        self.assertEqual(data['verification_failure_focus']['observation_refs'],[row['id']])
        self.assertEqual(data['original_source_refs'][0]['worker_context_ref'],'/observations/'+original['id']+'/result/content')
        self.assertEqual(data['bound_source_assets'][0]['content'],AFTER)
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_diagnosis_response_on_unchanged_bound_failure_can_reserve_repair(self):
        service,state,_,_,_=self.state();self.check(service,state,expected=7)
        call=service._verification_call(state,failure_review=True)
        replacement=deepcopy(state['goal_agenda']['obligations'][-1]);replacement['description']+=' Use the exact requested expected value.'
        answer=json.dumps(loops.brief('goal.revise',{'reason':'Correct the model-derived test expectation.','obligations':[replacement]}))
        self.assertIsNotNone(service._reserve_reasoning(state,call,answer))
        self.assertEqual(state['pending']['capability'],'goal.revise');self.assertEqual(state['source_effect'],'NONE')

    def test_forged_or_cross_mission_failed_receipt_cannot_authorize_diagnosis(self):
        for kind in ('tamper','foreign','missing_lineage'):
            with self.subTest(kind=kind):
                service,state,_,_,_=self.state();row=self.check(service,state,expected=7)
                if kind=='tamper':row['result']['behavior']['cases'][0]['observed']=999
                elif kind=='foreign':self.foreign(row)
                else:row.pop('lineage');row['fact_digest']=kernel.observation_fact_digest(row)
                self.assertIsNone(service._verification_call(state,failure_review=True))
                with self.assertRaisesRegex(ValueError,'OWNER_OBSERVATION_REQUIRED'):
                    agenda.record_behavior(state,['proof'],row['id'])
                self.assertFalse(agenda.closure(state)['ready'])

    def test_inflight_diagnosis_rejects_even_self_consistent_foreign_lineage(self):
        service,state,_,_,_=self.state();row=self.check(service,state,expected=7)
        call=service._verification_call(state,failure_review=True)
        self.foreign(row)
        replacement=deepcopy(state['goal_agenda']['obligations'][-1]);replacement['description']+=' Updated expectation.'
        answer=json.dumps(loops.brief('goal.revise',{'reason':'Proposed correction.','obligations':[replacement]}))
        self.assertIsNone(service._reserve_reasoning(state,call,answer))
        self.assertIn('PROBLEM_VERIFICATION_FAILURE_BASIS_CHANGED',state['observations'][-1]['result']['reason'])
        self.assertIsNone(state['pending']);self.assertEqual(state['source_effect'],'NONE')

    def test_bound_check_is_available_to_non_file_assessment_builder(self):
        service,state,_,_,_=self.state(report=True);row=self.check(service,state)
        call=service._artifact_call(state);self.assertIsNotNone(call)
        self.assertEqual(call['data']['expected_artifact_ids'],['assessment'])
        self.assertEqual(call['data']['current_source_checks'][0]['observation_ref'],row['id'])
        self.assertEqual(call['data']['current_source_checks'][0]['existing_evidence_bindings'][0]['observation_id'],row['id'])
        self.assertNotIn('assessment',state['artifacts']);self.assertEqual(state['source_effect'],'NONE')

    def test_foreign_or_tampered_check_cannot_activate_assessment_builder(self):
        for kind in ('foreign','tamper'):
            with self.subTest(kind=kind):
                service,state,_,_,_=self.state(report=True);row=self.check(service,state)
                if kind=='foreign':self.foreign(row)
                else:row['result']['changes'][0]['content']='different code'
                self.assertIsNone(service._artifact_call(state));self.assertNotIn('assessment',state['artifacts'])

    def test_explicit_bound_test_revision_retains_historical_failure_resolution(self):
        service,state,_,_,_=self.state();old=self.check(service,state,expected=7)
        replacement=deepcopy(state['goal_agenda']['obligations'][-1])
        replacement['description']='Observe the goal-required double(3)=6; the earlier model expected seven in error.'
        agenda.revise(state,{'obligations':[replacement],'reason':'Correct the model-derived expected value while preserving the full goal.'})
        new=self.check(service,state,expected=6)
        resolved=agenda.historical_failure_resolutions(state,'code')
        self.assertEqual([row['observation_ref']for row in resolved],[old['id']])
        self.assertEqual(resolved[0]['replacement_evidence'][0]['observation_refs'],[new['id']])
        self.assertEqual(old['result']['status'],'FAIL');self.assertTrue(agenda.closure(state)['ready'])
        self.foreign(old)
        self.assertEqual(agenda.historical_failure_resolutions(state,'code'),[])
        self.assertEqual(state['source_effect'],'NONE')

    def test_bound_pass_reaches_final_review_but_foreign_and_tampered_receipts_are_excluded(self):
        service,state,_,original,_=self.state();row=self.check(service,state)
        foreign=deepcopy(row);foreign['id']='foreign-receipt';self.foreign(foreign);state['observations'].append(foreign)
        tampered=deepcopy(row);tampered['id']='tampered-receipt';tampered['result']['behavior']['cases'][0]['observed']=999
        state['observations'].append(tampered)
        foreign_source=deepcopy(original);foreign_source['id']='foreign-source';self.foreign(foreign_source);state['observations'].append(foreign_source)
        selected={}
        def capture(state,**kwargs):selected.update(kwargs['data']);return {'id':'private-final-review'}
        service._new_call=capture
        state['pending']={'id':'private-finish','capability':'problem.finish','arguments':{'artifact_id':'code','summary':'Controlled review'},'role':'Coordinator'}
        service._prepare_review(state,state['pending'])
        receipts=[r.get('full_receipt_read')for r in selected['behavior']]
        self.assertIn('/observations/'+row['id']+'/result',receipts)
        self.assertNotIn('/observations/foreign-receipt/result',receipts);self.assertNotIn('/observations/tampered-receipt/result',receipts)
        self.assertEqual([r['ref']for r in selected['source_context']],[original['id']])
        self.assertEqual(state['source_effect'],'NONE');self.assertNotEqual(state['state'],'RESULT_READY')


if __name__=='__main__':unittest.main()
