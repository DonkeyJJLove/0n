"""Checked current-process resume and separately activated successor programs.

Real registry, source pins, selection owner and mission compiler; no live model.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

from lion_studio import problem_control as control,problem_logics as logics
from lion_studio.problem_tools import ProblemTools
from lion_studio.store import ConflictError
import test_problem_loop_r16_9_24 as fixtures
import test_artifact_identity_r16_9_56 as bound_fixture


class ProcessControlTests(unittest.TestCase):
    def fixture(self,*,candidate=False):
        h=fixtures.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.service([])
        run=service.prepare({'id':'process-control','description':'Improve the chosen artifact'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        current=deepcopy(service._load(run['id'])['payload'])
        if candidate:
            (h.root/'a.py').write_bytes(b'value = 1\n')
            reading=h.owner.source.read('a.py');current['source_pins']['a.py']=reading['sha256']
            ProblemTools(h.owner.source).run(current,{'capability':'artifact.propose','arguments':{
                'id':'implementation','kind':'SOURCE_CHANGES','value':{'changes':[{'path':'a.py','content':'value = 2\n'}]}}})
        current['state']='TIMED_OUT';current['deadline_unix']=1
        service._save(current)
        return h,service,current

    def request(self,service,identifier,**extra):
        view=control.inspect(service,identifier)
        return {'id':identifier,'expected_revision':view['revision'],'control_token':view['control_token'],**extra}

    def test_successor_preserves_bytes_resets_proof_and_needs_separate_start(self):
        h,service,old=self.fixture(candidate=True)
        before=deepcopy(service._load(old['id']))
        view=control.inspect(service,old['id']);self.assertTrue(view['actions']['continue'])
        self.assertEqual(service._load(old['id']),before,'Inspect must not mutate a program')
        request=self.request(service,old['id'],correction='Verify the actual mount before editing')
        result=control.prepare(service,request)['run']
        self.assertEqual(result['state'],'PREPARED');self.assertNotEqual(result['id'],old['id'])
        self.assertEqual(result['goal'],old['goal']);self.assertEqual(result['artifacts'],old['artifacts'])
        self.assertFalse(result['goal_verified']);self.assertEqual(result['source_effect'],'NONE')
        self.assertEqual(result['model_calls'],0);self.assertEqual(result['calls'],[])
        self.assertEqual(result['observations'],[]);self.assertIsNone(result.get('goal_agenda'))
        self.assertEqual(result['context']['operator_context']['process_continuation']['correction'],request['correction'])
        self.assertEqual(service._load(old['id']),before)
        self.assertEqual((h.root/'a.py').read_bytes(),b'value = 1\n')
        self.assertEqual(h.models.calls,[])
        repeated=control.prepare(service,request)['run'];self.assertEqual(repeated['digest'],result['digest'])
        activated=service.start({'id':result['id'],'expected_digest':result['digest']})['run']
        self.assertEqual(activated['state'],'REASONING')
        self.assertEqual(h.models.calls,[])
        from lion_studio.cognitive_prompt import prompt_data
        live=deepcopy(service._load(activated['id'])['payload'])
        call=service._new_call(live,purpose='REASON',provider='LOCAL',role='Coordinator',
            instruction='Read the complete goal',data={'allowed_action_ids':['context.read']})
        self.assertEqual(prompt_data(call['prompt'])['operator_process_correction']['text'],request['correction'])
        self.assertIn(old['goal'],call['prompt'])

    def test_changed_source_blocks_candidate_continuation(self):
        h,service,old=self.fixture(candidate=True);(h.root/'a.py').write_bytes(b'value = 8\n')
        view=control.inspect(service,old['id'])
        self.assertFalse(view['actions']['continue']);self.assertIn('SOURCE_PIN_CHANGED',[r['reason']for r in view['blockers']])
        with self.assertRaisesRegex(ConflictError,'NOT_CURRENTLY_ADMISSIBLE'):
            control.prepare(service,self.request(service,old['id']))

    def test_smaller_candidate_budget_refuses_before_registering_successor(self):
        _,service,old=self.fixture();current=deepcopy(service._load(old['id'])['payload'])
        current['artifacts']['report']={'id':'report','kind':'REPORT','value':{'text':'x'*2048}}
        service._save(current);request=self.request(service,old['id'],budget={'max_artifact_bytes':1024})
        with patch.object(service,'prepare',side_effect=AssertionError('Registered an invalid successor')):
            with self.assertRaisesRegex(ValueError,'CANDIDATE_BUDGET'):control.prepare(service,request)

    def test_historical_plan_declarations_are_readable_but_not_inherited_as_acceptance(self):
        from lion_studio import problem_agenda as agenda,problem_context
        from lion_studio.cognitive_prompt import prompt_data
        import json
        _,service,old=self.fixture(candidate=True)
        current=deepcopy(service._load(old['id'])['payload'])
        agenda.plan(current,{'obligations':[
            {'id':'code-work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['a.py'],
                'description':'Preserve the existing edit and repair its mechanism'},
            {'id':'code-proof','kind':'EVIDENCE','artifact_id':'implementation','depends_on':['code-work'],
                'description':'Verify the completed candidate against actual behavior'}]})
        current['goal_agenda']['obligations'][0].update(status='PASS',observation_ids=['old-observation'],
            evidence_binding={'old':'proof'})
        service._save(current)
        successor=control.prepare(service,self.request(service,old['id']))['run']
        self.assertIsNone(successor.get('goal_agenda'));self.assertFalse(successor['goal_verified'])
        self.assertEqual(successor['observations'],[])
        pointer='/input_context/operator_context/process_continuation/historical_plan'
        reading=problem_context.read(successor,{'pointer':pointer,'representation':'JSON_TEXT','limit':10000})
        historical=json.loads(reading['value'])
        self.assertEqual(historical['epistemic_class'],'INFER')
        self.assertIn('FRESH_REVIEW_REQUIRED',historical['qualification'])
        self.assertEqual(historical['source']['plan_digest'],current['goal_agenda']['plan_digest'])
        self.assertEqual(historical['obligations'][0]['paths'],['a.py'])
        self.assertEqual(historical['obligations'][1]['depends_on'],['code-work'])
        for row in historical['obligations']:
            self.assertFalse({'status','observation_ids','evidence_binding'}&set(row))
        activated=service.start({'id':successor['id'],'expected_digest':successor['digest']})['run']
        live=deepcopy(service._load(activated['id'])['payload'])
        call=service._new_call(live,purpose='REASON',provider='LOCAL',role='Coordinator',
            instruction='Read the complete goal',data={'allowed_action_ids':['context.read']})
        delivered=prompt_data(call['prompt'])
        self.assertEqual(delivered['continuation_inputs']['historical_plan']['read'],pointer)
        self.assertEqual(delivered['continuation_inputs']['historical_plan']['row_count'],2)
        self.assertEqual(delivered['continuation_inputs']['current_candidates']['read'],'/artifacts')
        self.assertEqual(delivered['continuation_inputs']['current_candidates']['count'],1)
        self.assertNotIn('operator_process_correction',delivered,'Indexes stay visible even without an added correction')

    def test_active_unknown_or_late_delivered_call_requires_explicit_exact_readback(self):
        for status in ('OUTCOME_UNKNOWN','COMPLETED'):
            h,service,old=self.fixture();old['calls']=[{'id':'exact-old','status':status,'provider':'SAAS'}];old['active_call']='exact-old'
            service._save(old);view=control.inspect(service,old['id'])
            self.assertTrue(view['actions']['readback']);self.assertFalse(view['actions']['continue'])
            self.assertFalse(view['actions']['resume']);self.assertEqual(view['status'],'READBACK_REQUIRED')
            with self.assertRaisesRegex(ConflictError,'NOT_CURRENTLY_ADMISSIBLE'):
                control.prepare(service,self.request(service,old['id']))
            self.assertEqual(h.models.calls,[])

    def test_exact_historical_answer_unlocks_preparation_without_replaying_it(self):
        import json
        h=fixtures.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.service([{'status':'IN_PROGRESS'}])
        run=service.prepare({'id':'late-answer-control','description':'Inspect the operator input'})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        run=service.advance(run['id'])['run'];call_id=run['active_call']
        old=deepcopy(service._load(run['id'])['payload']);old.update(state='TIMED_OUT',deadline_unix=1);service._save(old)
        self.assertFalse(control.inspect(service,run['id'])['actions']['continue'])
        h.models.results[call_id]={'status':'COMPLETED','answer':json.dumps(fixtures.brief('context.read',{'pointer':'/input_context'}))}
        observed=service.readback({'id':run['id']})['run']
        self.assertEqual(observed['state'],'TIMED_OUT');self.assertIsNone(observed['active_call'])
        self.assertIsNone(observed['pending']);self.assertTrue(control.inspect(service,run['id'])['actions']['continue'])
        successor=control.prepare(service,self.request(service,run['id']))['run']
        self.assertEqual(successor['state'],'PREPARED');self.assertEqual(successor['calls'],[])
        self.assertEqual(len(h.models.calls),1);self.assertEqual(h.models.reads,[call_id])

    def test_stale_control_token_refuses_concurrent_change(self):
        _,service,old=self.fixture();request=self.request(service,old['id'])
        current=deepcopy(service._load(old['id'])['payload']);current['reason']='operator changed state';service._save(current)
        with self.assertRaisesRegex(ConflictError,'CONTROL_CHANGED'):control.prepare(service,request)

    def test_pending_operation_is_explicitly_blocked_instead_of_replayed(self):
        _,service,old=self.fixture();current=deepcopy(service._load(old['id'])['payload'])
        current['pending']={'id':'operation-unknown','capability':'unregistered.external.effect','arguments':{}}
        service._save(current);view=control.inspect(service,old['id'])
        self.assertFalse(view['actions']['resume']);self.assertFalse(view['actions']['continue'])
        self.assertIn('PENDING_OPERATION_RECONCILIATION_REQUIRED',[r['reason']for r in view['blockers']])

    def test_reserved_current_operation_can_resume_but_unknown_effect_cannot(self):
        _,service,old=self.fixture();current=deepcopy(service._load(old['id'])['payload'])
        current.update(state='OPERATING',deadline_unix=10**12,
            pending={'id':'reserved-read','capability':'context.read','arguments':{'pointer':'/input_context'}})
        service._save(current);view=control.inspect(service,old['id'])
        self.assertTrue(view['actions']['resume'],view)
        with patch.object(service,'_launch') as launch:
            resumed=control.resume(service,self.request(service,old['id']))['run']
        launch.assert_called_once_with(old['id']);self.assertEqual(resumed['pending'],current['pending'])
        current['state']='OUTCOME_UNKNOWN';service._save(current)
        view=control.inspect(service,old['id']);self.assertFalse(view['actions']['resume'])
        self.assertFalse(view['actions']['continue'])

    def test_terminal_known_pending_is_historical_and_not_replayed_in_successor(self):
        h,service,old=self.fixture();current=deepcopy(service._load(old['id'])['payload'])
        current['pending']={'id':'reserved-read','capability':'context.read','arguments':{'pointer':'/input_context'}}
        service._save(current);view=control.inspect(service,old['id'])
        self.assertTrue(view['actions']['continue'],view)
        result=control.prepare(service,self.request(service,old['id']))['run']
        self.assertIsNone(result['pending']);self.assertEqual(result['state'],'PREPARED')
        self.assertEqual(result['observations'],[]);self.assertEqual(h.models.calls,[])
        self.assertIsNotNone(result['continuation']['historical_pending_digest'])

    def test_registered_pending_with_invalid_arguments_cannot_resume(self):
        _,service,old=self.fixture();current=deepcopy(service._load(old['id'])['payload'])
        current.update(state='OPERATING',deadline_unix=10**12,
            pending={'id':'bad-read','capability':'context.read','arguments':{}})
        service._save(current);view=control.inspect(service,old['id'])
        self.assertFalse(view['actions']['resume']);self.assertIn('PENDING_OPERATION_RECONCILIATION_REQUIRED',
            [r['reason']for r in view['blockers']])

    def test_same_program_resume_does_not_renew_budgets_or_create_a_new_program(self):
        _,service,old=self.fixture();current=deepcopy(service._load(old['id'])['payload'])
        current.update(state='REASONING',deadline_unix=10**12);service._save(current)
        view=control.inspect(service,old['id']);self.assertTrue(view['actions']['resume'])
        with patch.object(service,'_launch') as launch:
            after=control.resume(service,self.request(service,old['id']))['run']
        launch.assert_called_once_with(old['id']);self.assertEqual(after['budget'],old['budget'])
        self.assertEqual(after['deadline_unix'],10**12);self.assertEqual(after['id'],old['id'])

    def test_expired_or_published_process_cannot_resume_or_clone_effects(self):
        _,service,old=self.fixture()
        with self.assertRaisesRegex(ConflictError,'RESUME_NOT_CURRENTLY_ADMISSIBLE'):
            control.resume(service,self.request(service,old['id']))
        current=deepcopy(service._load(old['id'])['payload']);current['source_effect']='APPLIED_AND_READBACK_RECONCILED';service._save(current)
        view=control.inspect(service,old['id']);self.assertFalse(view['actions']['continue'])
        self.assertIn('PUBLICATION_RECONCILIATION_REQUIRED',[r['reason']for r in view['blockers']])

    def test_excluded_path_is_rejected_before_source_io(self):
        _,service,old=self.fixture();current=deepcopy(service._load(old['id'])['payload'])
        current['source_pins']={'tests\\fixtures\\automatic_context_r16_7_5.html':'a'*64};service._save(current)
        with patch.object(service.o.source,'read',side_effect=AssertionError('Excluded fixture accessed')):
            view=control.inspect(service,old['id'])
        self.assertFalse(view['actions']['continue']);self.assertEqual(view['blockers'][0]['reason'],'SOURCE_UNAVAILABLE')

    def test_semantic_logic_is_registered_and_bound_before_activation(self):
        self.assertEqual([v['id']for v in logics.catalog()['logics']],['TIGER'])
        h=fixtures.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups);service=h.service([])
        with self.assertRaisesRegex(ValueError,'SEMANTIC_LOGIC_UNAVAILABLE'):
            service.prepare({'id':'unsupported-logic','description':'Do work','semantic_logic':'invented'})
        run=service.prepare({'id':'known-logic','description':'Do work','semantic_logic':'TIGER'})['run']
        self.assertEqual(run['context']['semantic_process_logic'],logics.bind('TIGER'));self.assertEqual(run['state'],'PREPARED')

    def test_logic_host_binding_stays_readable_without_consuming_literal_input_view(self):
        from lion_studio import problem_context
        _,_,state=self.fixture()
        state['context']['operator_context']={'text':'Keep every literal operator byte'}
        original=deepcopy(state)
        shown=problem_context.input_view(state)
        self.assertEqual(shown,{'selection':None,'operator_context':{'text':'Keep every literal operator byte'}})
        from lion_studio.problem_solving import model_projection
        self.assertEqual(model_projection(state)['context_index'],list(shown))
        self.assertNotIn('semantic_process_logic',problem_context.input_keys(state))
        actual=problem_context.read(state,{'pointer':'/input_context/semantic_process_logic'})
        self.assertEqual(actual['value'],logics.bind('TIGER'))
        self.assertEqual(state,original)
        for field,value in [('id','UNREGISTERED'),('definition_digest','f'*64)]:
            changed=deepcopy(state);changed['context']['semantic_process_logic'][field]=value
            self.assertEqual(problem_context.input_view(changed)['semantic_process_logic'],
                changed['context']['semantic_process_logic'],'Unknown host metadata must not be silently hidden')
            self.assertIn('semantic_process_logic',problem_context.input_keys(changed))


class BoundSelectionContinuationTests(unittest.TestCase):
    def test_current_ui_object_gets_fresh_context_binding_without_being_retargeted(self):
        h=bound_fixture.ArtifactIdentityTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.h.service([])
        request={'ref':'ui:studio.scene','context':{},'origin':'CONFIGURATION'}
        prepared,packet,_=h.prepare(service,request,id='ui-control-current')
        run=service.start({'id':prepared['id'],'expected_digest':prepared['digest']})['run']
        old=deepcopy(service._load(run['id'])['payload']);old.update(state='TIMED_OUT',deadline_unix=1);service._save(old)
        view=control.inspect(service,old['id']);self.assertTrue(view['actions']['continue'],view)
        next_run=control.prepare(service,{'id':old['id'],'expected_revision':view['revision'],
            'control_token':view['control_token'],'correction':'Use the confirmed source owner'})['run']
        self.assertEqual(next_run['bound_subject']['artifact'],packet['artifact'])
        self.assertNotEqual(next_run['context_digest'],old['context_digest'])
        self.assertEqual(next_run['bound_subject']['ref'],packet['ref'])
        self.assertEqual(next_run['state'],'PREPARED')

    def test_ui_definition_revision_change_is_not_silently_rebound(self):
        h=bound_fixture.ArtifactIdentityTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.h.service([]);prepared,_,_=h.prepare(service,{'ref':'ui:studio.scene','context':{},'origin':'CONFIGURATION'},id='ui-control-changed')
        run=service.start({'id':prepared['id'],'expected_digest':prepared['digest']})['run']
        old=deepcopy(service._load(run['id'])['payload']);old.update(state='TIMED_OUT',deadline_unix=1);service._save(old)
        import json
        catalog=json.loads(h.catalog_path.read_text());catalog['items'][1]['definition_revision']+=1;h.catalog_path.write_text(json.dumps(catalog))
        view=control.inspect(service,old['id']);self.assertFalse(view['actions']['continue'])
        self.assertIn('SELECTED_ARTIFACT_CHANGED',[v['reason']for v in view['blockers']])


if __name__=='__main__':unittest.main()
