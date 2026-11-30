"""Finite output frames through actual HTTP, mission, broker and source owners."""
from copy import deepcopy
import json
import unittest

import test_outline_execution_r16_9_6 as harness
from lion_studio.development_worker import intent_digest
from lion_studio.development_worker_continuation import prepare as prepare_continuation
from lion_studio.development_worker_frames import contract, revalidate_task
from lion_studio.store import ConflictError, digest


class FeedbackProjectionR1698Tests(unittest.TestCase):
    def test_shared_feedback_roundtrips_every_failed_case_and_actionable_finding(self):
        import test_fixture_feedback_r16_7_9 as fixture
        from lion_studio.development_behavior import verify_behavior
        from lion_studio.development_fleet import _frame_feedback_projection
        from lion_studio.development_revision import feedback,worker_feedback
        from lion_studio.store import canonical
        run=fixture.FixtureFeedbackTests().run_for('# Comment only\n'+fixture.INCIDENT['before'])
        behavior=verify_behavior(run)
        self.assertEqual(len(behavior['cases']),9)
        review=deepcopy(fixture.INCIDENT['first_review'])
        review['findings'].append('CRITICAL_LAST_ACTIONABLE_FINDING')
        value=feedback(review,behavior,'f'*64,policy=run['repair_policy'],candidate_changes=run['candidate_changes'])
        frozen=deepcopy(value);ordinary=worker_feedback(value)
        projected=_frame_feedback_projection(value)
        self.assertLess(len(canonical(projected)),len(canonical(ordinary)))
        restored=deepcopy(projected)
        self.assertTrue(restored.pop('projection').startswith('LOSSLESS_SHARED_FEEDBACK_V1;'))
        violations=restored.pop('shared_violations',{})
        observations=restored.pop('shared_observations',{})
        for case in restored['counterexamples']:
            case['violations']=[violations[item['shared_violation']] if isinstance(item,dict) else item for item in case['violations']]
            if 'shared_observation' in case['observed']:
                case['observed']=observations[case['observed']['shared_observation']]
        self.assertEqual(restored,ordinary)
        self.assertEqual(restored['findings'][-1],'CRITICAL_LAST_ACTIONABLE_FINDING')
        self.assertEqual(value,frozen)


class WorkerFlowR1698Tests(unittest.TestCase):
    setUp=harness.CapturedOutlineExecutionTests.setUp
    base_setup=harness.CapturedOutlineExecutionTests.base_setup
    invoke=harness.CapturedOutlineExecutionTests.invoke
    local=harness.CapturedOutlineExecutionTests.local
    provider=harness.CapturedOutlineExecutionTests.provider
    start=harness.CapturedOutlineExecutionTests.start
    read_until=harness.CapturedOutlineExecutionTests.read_until
    worker_plan=harness.CapturedOutlineExecutionTests.worker_plan
    route_invocations=harness.CapturedOutlineExecutionTests.route_invocations
    outline_until_stopped=harness.CapturedOutlineExecutionTests.outline_until_stopped
    wait_for=harness.CapturedOutlineExecutionTests.wait_for
    finish_jobs=harness.CapturedOutlineExecutionTests.finish_jobs

    def configure(self, identifier='worker-frames-chain', actions=None, two=False):
        self.outline_finish=['stop'];self.worker_requests=[];self.actions=list(actions or ['FINAL'])
        selected=['core.py']
        if two:
            (self.root/'other.py').write_text('def other():\n    return 2\n',encoding='utf-8')
            selected.append('other.py')
        self.before={path:(self.root/path).read_text(encoding='utf-8') for path in selected}
        self.prepared=self.service.prepare({'id':identifier,'execution_mode':'IMPLEMENT',
            'description':'Rozwiń wskazane istniejące funkcje, zachowując wynik i kompatybilność.',
            'ref':{'kind':'SOURCE_FILE','id':'core.py'},
            'source_selection':[{'path':path,'sha256':self.service.source.read(path)['sha256']} for path in selected]})['run']
        tasks=[]
        for index,path in enumerate(selected,1):
            tasks.append({'id':'t'+str(index),'drone_id':'drone:builder-%02d'%index,'depends_on':[],
                'order':{'schema':'lion.source-worker-order/v1','request_id':self.prepared['id'],
                    'intent_digest':intent_digest(self.prepared),'worker_ref':'worker.source.local',
                    'instruction':'Rozwiń istniejący kod w '+path+'. Zachowaj wynik funkcji.',
                    'source_refs':[path],'verification':['Kod daje się parsować; dotychczasowy wynik zachowany.']},
                'source_requirements':[]})
        self.plan={'schema':'lion.fleet-implementation-plan/v2','title':'Ograniczone zadania',
            'summary':'Niezależne propozycje kodu, kontrola i recenzja.',
            'steps':[{'id':'s1','title':'Implementacja','description':'Zrealizuj zadania i sprawdź kod.',
                'target_refs':[self.prepared['branch']['root_id']],'source_refs':selected,'depends_on':[],
                'verification':['Kontrola propozycji i odczyt zapisu.']}],
            'unknowns':[],'changes':[],'needs':[],'worker_tasks':tasks}
        self.owner.plan_factory=lambda data:deepcopy(self.plan)
        self.service.ensure_provider=lambda:self.provider_calls.append('EXPLICIT_SAAS') or {'state':'CONTROLLED_READY'}
        def model(result,body):
            from lion_studio.cognitive_prompt import prompt_data
            data=prompt_data(body['messages'][-1]['content'])
            if 'files' not in data:return
            self.worker_requests.append((deepcopy(data),deepcopy(body)))
            action=self.actions.pop(0) if self.actions else 'FINAL'
            if callable(action):action=action(data)
            source_index=action[1] if isinstance(action,tuple) else 0
            if isinstance(action,tuple):action=action[0]
            if action=='TRUNCATED':
                result['choices'][0]['message']['content']=''
                result['choices'][0]['finish_reason']='length'
                result['usage'].update(completion_tokens=4096,total_tokens=5196)
                return
            if action=='BAD_JSON':
                result['choices'][0]['message']['content']='{"changes":['
                return
            if action=='NOOP':value={'changes':[],'more':False}
            else:
                source=data['files'][source_index]
                value={'changes':[{'source_index':source_index,'old_text':source['content'],
                    'new_text':'# '+('unit-more' if action=='MORE' else 'unit-final')+'\n'+source['content']}],
                    'more':action=='MORE'}
            result['choices'][0]['message']['content']=json.dumps(value,ensure_ascii=False)
        self.model_response_hook=model
        return self.prepared

    def launch(self, prepared):
        self.start(prepared)
        ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.start(ready)
        return self.read_until(prepared['id'],{'CHANGES_APPLIED','NEEDS_CAPABILITY','WORKER_FAILED',
            'OUTCOME_UNKNOWN','REJECTED','NEEDS_SOURCE','NEEDS_VERIFICATION'})

    def test_known_empty_truncation_has_distinct_bounded_second_attempt_and_full_owner_write(self):
        result=self.launch(self.configure(actions=['TRUNCATED','FINAL']))
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        output=result['tasks']['t1']['worker_output']
        self.assertEqual(len(output['attempts']),2);self.assertEqual(len(output['frames']),1)
        identities=[a['identity']['invocation_id'] for a in output['attempts']]
        self.assertEqual(len(set(identities)),2)
        self.assertEqual(output['attempts'][0]['outcome']['status'],'TRUNCATED')
        self.assertEqual(output['attempts'][0]['outcome']['final_bytes'],0)
        self.assertEqual([body['reasoning_effort'] for _,body in self.worker_requests],['low','low'])
        self.assertTrue(all(body['max_tokens']==4096 for _,body in self.worker_requests))
        self.assertEqual((self.root/'core.py').read_text(),'# unit-final\n'+self.before['core.py'])
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified'])

    def test_complete_json_units_compose_in_memory_before_one_review_and_owner_write(self):
        result=self.launch(self.configure('worker-multiunit',actions=['MORE','FINAL']))
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        checkpoint=result['tasks']['t1']['worker_output']
        self.assertEqual(len(checkpoint['frames']),2)
        self.assertIn('# unit-more',self.worker_requests[1][0]['files'][0]['content'])
        self.assertEqual((self.root/'core.py').read_text(),'# unit-final\n# unit-more\n'+self.before['core.py'])
        self.assertEqual(len(self.http_model_calls),3)  # outline and two worker units
        self.assertEqual(result['saas_review']['verdict'],'APPROVE')

    def test_two_known_truncations_preserve_plan_and_output_evidence_as_capacity_need(self):
        result=self.launch(self.configure('worker-output-exhausted',actions=['TRUNCATED','TRUNCATED']))
        self.assertEqual(result['state'],'NEEDS_CAPABILITY',result.get('reason'))
        self.assertEqual(result['needs'][0]['capability'],'LOCAL_OUTPUT_CAPACITY')
        self.assertEqual(result['plan_proposal'],self.plan)
        expected=deepcopy(self.plan)
        for step in expected['steps']:
            step['target_refs']=['source:'+ref if ref in self.before else ref for ref in step['target_refs']]
        self.assertEqual(result['result'],expected)
        self.assertEqual([c['operation'] for c in result['plan_format']['changes']],['PINNED_SOURCE_PATH_TO_TARGET'])
        self.assertEqual(len(result['tasks']['t1']['worker_output']['attempts']),2)
        self.assertEqual((self.root/'core.py').read_text(),self.before['core.py'])
        self.assertFalse(result.get('review_package'))
        calls=len(self.http_model_calls)
        for _ in range(3):self.service.observe(result['id'])
        self.assertEqual(len(self.http_model_calls),calls)

    def test_four_valid_more_units_preserve_full_partial_draft_without_fifth_inference(self):
        result=self.launch(self.configure('worker-frame-exhausted',actions=['MORE']*4))
        self.assertEqual(result['state'],'NEEDS_CAPABILITY',result.get('reason'))
        checkpoint=result['tasks']['t1']['worker_output']
        self.assertEqual(len(checkpoint['frames']),4)
        partial=revalidate_task(self.service.fleet,result,'t1',dict(self.before),allow_partial=True)
        self.assertEqual(partial['files']['core.py'].count('# unit-more'),4)
        self.assertEqual(len(self.worker_requests),4)
        self.assertFalse(checkpoint['complete'])
        self.assertEqual((self.root/'core.py').read_text(),self.before['core.py'])

    def test_unknown_http_outcome_is_readback_only_and_never_reinferred_by_observe(self):
        prepared=self.configure('worker-unknown-result')
        self.start(prepared);ready=self.outline_until_stopped(prepared)
        self.disconnect_model=True
        self.start(ready)
        result=self.read_until(prepared['id'],{'OUTCOME_UNKNOWN','WORKER_FAILED','CHANGES_APPLIED'})
        self.assertEqual(result['state'],'OUTCOME_UNKNOWN',result.get('reason'))
        self.assertEqual(len(result['tasks']['t1']['worker_output']['attempts']),1)
        count=len(self.http_model_calls)
        for _ in range(3):self.service.observe(result['id'])
        self.assertEqual(len(self.http_model_calls),count)
        self.assertEqual((self.root/'core.py').read_text(),self.before['core.py'])

    def test_exact_compiled_worker_contract_rejects_tampered_or_removed_controls(self):
        prepared=self.configure('worker-contract-current')
        original=deepcopy(self.service._load(prepared['id'])['payload'])
        for field in ['worker_output_policy','worker_output_contract','local_inference_contract']:
            with self.subTest(field=field):
                changed=deepcopy(original);changed.pop(field)
                self.service.fleet.save(changed)
                with self.assertRaisesRegex(ConflictError,'WORKER_OUTPUT_CONTRACT_CHANGED'):
                    self.service._current(changed)
                self.service.fleet.save(deepcopy(original))
        self.assertEqual(prepared['worker_output_contract'],contract(proposal_repair=True))
        self.assertEqual(self.http_model_calls,[])

    def test_successful_parallel_sibling_is_revalidated_and_carried_without_new_inference(self):
        def bad_other(data):return 'TRUNCATED' if data['files'][0]['path']=='other.py' else 'FINAL'
        result=self.launch(self.configure('worker-parallel-carry',actions=[bad_other]*3,two=True))
        self.assertEqual(result['state'],'NEEDS_CAPABILITY',result.get('reason'))
        self.assertEqual(result['tasks']['t1']['state'],'PROPOSED')
        self.assertEqual(len(result['tasks']['t1']['worker_output']['frames']),1)
        record=self.service._load(result['id'])
        child=prepare_continuation(self.service.fleet,{'id':'worker-carried-child','parent_id':result['id'],
            'expected_parent_revision':record['revision'],'expected_parent_digest':record['digest'],
            'expected_tasks_digest':digest(record['payload']['tasks'])})['run']
        self.actions=['FINAL']
        self.start(child)
        completed=self.read_until(child['id'],{'CHANGES_APPLIED','WORKER_FAILED','OUTCOME_UNKNOWN','REJECTED','NEEDS_CAPABILITY'})
        self.assertEqual(completed['state'],'CHANGES_APPLIED',completed.get('reason'))
        paths=[data['files'][0]['path'] for data,_ in self.worker_requests]
        self.assertEqual(paths.count('core.py'),1)
        self.assertEqual(paths.count('other.py'),3)
        self.assertEqual(self.service._load(result['id']),record)
        self.assertTrue((self.root/'core.py').read_text().startswith('# unit-final'))
        self.assertTrue((self.root/'other.py').read_text().startswith('# unit-final'))

    def partial_two_file_parent(self,identifier):
        prepared=self.configure(identifier,actions=['MORE','TRUNCATED','TRUNCATED'],two=True)
        self.plan['worker_tasks']=self.plan['worker_tasks'][:1]
        self.plan['worker_tasks'][0]['order']['source_refs']=['core.py','other.py']
        parent=self.launch(prepared)
        self.assertEqual(parent['state'],'NEEDS_CAPABILITY',parent.get('reason'))
        self.assertEqual(len(parent['tasks']['t1']['worker_output']['frames']),1)
        self.assertEqual((self.root/'core.py').read_text(),self.before['core.py'])
        return parent

    def continue_parent(self,parent,identifier):
        record=self.service._load(parent['id'])
        child=prepare_continuation(self.service.fleet,{'id':identifier,'parent_id':parent['id'],
            'expected_parent_revision':record['revision'],'expected_parent_digest':record['digest'],
            'expected_tasks_digest':digest(record['payload']['tasks'])})['run']
        self.assertEqual(child['tasks']['t1']['worker_carry']['kind'],'PARTIAL')
        self.start(child)
        result=self.read_until(child['id'],{'CHANGES_APPLIED','WORKER_FAILED','OUTCOME_UNKNOWN',
            'REJECTED','NEEDS_CAPABILITY'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(self.service._load(parent['id']),record)
        return result

    def test_partial_first_file_and_new_second_file_are_both_composed_into_final_candidate(self):
        parent=self.partial_two_file_parent('worker-partial-two-files')
        self.actions=[('FINAL',1)]
        result=self.continue_parent(parent,'worker-partial-second-only-child')
        self.assertEqual((self.root/'core.py').read_text(),'# unit-more\n'+self.before['core.py'])
        self.assertEqual((self.root/'other.py').read_text(),'# unit-final\n'+self.before['other.py'])
        self.assertEqual({c['path'] for c in result['candidate_changes']},{'core.py','other.py'})
        self.assertIn('carried_draft',result['tasks']['t1']['result']['generated'])

    def test_partial_already_correct_draft_survives_final_noop_completion_frame(self):
        parent=self.partial_two_file_parent('worker-partial-noop')
        self.actions=['NOOP']
        result=self.continue_parent(parent,'worker-partial-noop-child')
        self.assertEqual((self.root/'core.py').read_text(),'# unit-more\n'+self.before['core.py'])
        self.assertEqual((self.root/'other.py').read_text(),self.before['other.py'])
        self.assertEqual([c['path'] for c in result['candidate_changes']],['core.py'])

    def test_completed_local_candidate_survives_provider_refusal_and_resumes_only_unsent_review(self):
        parent=self.launch(self.configure('worker-review-provider-parent',actions=['TRUNCATED','TRUNCATED']))
        self.assertEqual(parent['state'],'NEEDS_CAPABILITY',parent.get('reason'))
        self.finish_jobs()
        parent_record=self.service._load(parent['id'])
        child=prepare_continuation(self.service.fleet,{'id':'worker-review-provider-child','parent_id':parent['id'],
            'expected_parent_revision':parent_record['revision'],'expected_parent_digest':parent_record['digest'],
            'expected_tasks_digest':digest(parent_record['payload']['tasks'])})['run']
        self.actions=['FINAL']
        def unavailable():
            self.provider_calls.append('REVIEW_PROVIDER_UNAVAILABLE')
            raise ValueError('CONTROLLED_PROVIDER_UNAVAILABLE')
        self.service.ensure_provider=unavailable
        chats=self.owner.count('runtime.conversations.chat')
        dispatches=self.owner.count('runtime.conversations.dispatch')
        self.start(child)
        def review_blocked():
            observed=self.service.get(child['id'])['run']
            return observed if observed['state']=='ADMITTED' and observed.get('worker_stage')=='SAAS_REVIEW_READY' else None
        blocked=self.wait_for(review_blocked)
        self.finish_jobs()
        self.assertTrue(blocked['tasks']['t1']['worker_output']['complete'])
        self.assertTrue(blocked.get('review_package'))
        self.assertTrue(blocked['worker_review_intent']['instruction'])
        self.assertFalse(blocked.get('sequence'))
        self.assertEqual(self.owner.count('runtime.conversations.chat'),chats)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),dispatches)
        self.assertEqual((self.root/'core.py').read_text(),self.before['core.py'])
        worker_count=len(self.worker_requests)
        checkpoint=deepcopy(blocked['tasks']['t1']['worker_output'])
        deadline=blocked['deadline_unix'];intent=deepcopy(blocked['worker_review_intent'])
        self.service.ensure_provider=lambda:self.provider_calls.append('REVIEW_PROVIDER_READY') or {'state':'CONTROLLED_READY'}
        self.start(blocked)
        completed=self.read_until(child['id'],{'CHANGES_APPLIED','WORKER_FAILED','OUTCOME_UNKNOWN','REJECTED','NEEDS_CAPABILITY'})
        self.assertEqual(completed['state'],'CHANGES_APPLIED',completed.get('reason'))
        self.assertEqual(len(self.worker_requests),worker_count)
        self.assertEqual(completed['tasks']['t1']['worker_output'],checkpoint)
        self.assertEqual(completed['worker_review_intent'],intent)
        self.assertEqual(completed['deadline_unix'],deadline)
        self.assertEqual(self.service._load(parent['id']),parent_record)
        self.assertEqual((self.root/'core.py').read_text(),'# unit-final\n'+self.before['core.py'])


if __name__=='__main__':unittest.main()
