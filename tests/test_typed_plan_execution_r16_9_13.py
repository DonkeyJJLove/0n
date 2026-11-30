"""Observed 10:36 response through real owners and controlled HTTP providers."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import test_source_requirement_execution_r16_9_12 as prior
import test_fleet_r16_7 as fleet_fixture
from lion_studio.development_worker import intent_digest


class CapturedTypedPlanExecutionTests(unittest.TestCase):
    setUp=prior.CapturedSourceHashExecutionTests.setUp
    base_setup=prior.CapturedSourceHashExecutionTests.base_setup
    invoke=prior.CapturedSourceHashExecutionTests.invoke
    local=prior.CapturedSourceHashExecutionTests.local
    provider=prior.CapturedSourceHashExecutionTests.provider
    start=prior.CapturedSourceHashExecutionTests.start
    read_until=prior.CapturedSourceHashExecutionTests.read_until
    worker_plan=prior.CapturedSourceHashExecutionTests.worker_plan
    route_invocations=prior.CapturedSourceHashExecutionTests.route_invocations
    outline_until_stopped=prior.CapturedSourceHashExecutionTests.outline_until_stopped
    wait_for=prior.CapturedSourceHashExecutionTests.wait_for
    finish_jobs=prior.CapturedSourceHashExecutionTests.finish_jobs
    configure_incident=prior.CapturedSourceHashExecutionTests.configure_incident
    accept_outline=prior.CapturedSourceHashExecutionTests.accept_outline

    def configure(self,identifier):
        prepared=prior.CapturedSourceHashExecutionTests.configure(self,identifier)
        self.incident=json.loads((Path(__file__).parent/'fixtures/fleet_plan_incident_r16_9_13.json').read_text(encoding='utf-8'))
        self.raw_plan=deepcopy(self.incident['raw_plan'])
        self.raw_plan['worker_tasks'][0]['order'].update(request_id=prepared['id'],intent_digest=intent_digest(prepared))
        self.expected_plan=deepcopy(self.raw_plan)
        for step in self.expected_plan['steps']:
            step['target_refs']=['source:'+ref if ref=='run_studio.py' else ref for ref in step['target_refs']]
        return prepared

    def test_exact_current_plan_completes_worker_nine_cases_review_write_and_readback(self):
        prepared=self.configure('captured-typed-plan-16913');ready=self.accept_outline(prepared);self.start(ready)
        r=self.read_until(ready['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'))
        self.assertEqual(r['plan_proposal'],self.raw_plan);self.assertEqual(r['plan_effective_proposal'],self.expected_plan)
        self.assertEqual(json.loads(r['raw_response']),self.raw_plan)
        self.assertEqual([x['operation'] for x in r['plan_format']['changes']],['PINNED_SOURCE_PATH_TO_TARGET']*4)
        self.assertEqual(r['tasks']['t1']['spec']['source_requirements'][0]['kind'],'INPUT_FILE')
        bound=r['task_source_requirements']['t1'][0]
        self.assertEqual((bound['kind'],bound['start_line'],bound['end_line']),('READ_RANGE',1,11))
        self.assertEqual(bound['sha256'],self.incident['source_pins'][0]['sha256'])
        self.assertEqual(self.worker_inputs[0]['files'][0]['content'],self.before)
        self.assertEqual(self.worker_inputs[0]['whole_file_input_projection'][0]['original_sha256'],bound['sha256'])
        self.assertEqual(r['behavior_verification']['status'],'PASS');self.assertEqual(len(r['behavior_verification']['cases']),9)
        self.assertEqual(r['saas_review']['verdict'],'APPROVE')
        self.assertEqual(r['plan_requirements']['before_worker'],[])
        self.assertEqual(r['plan_requirements']['available_inputs'][0]['proof']['status'],'AVAILABLE_NOT_ADMITTED')
        self.assertEqual(r['review_package']['data']['plan_verification']['unresolved'],[])
        self.assertEqual(r['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual((len(self.http_model_calls),len(self.saas_plan_inputs),len(self.worker_inputs),len(self.review_inputs)),(2,1,1,1))
        self.assertEqual(r['deadline_unix'],ready['deadline_unix']);self.assertEqual(r['source_pins'],ready['source_pins'])
        for _ in range(3):self.service.observe(r['id'])
        self.assertEqual(len(self.http_model_calls),2)
        archived=self.registry.get(r['id']+':plan')['artifact']['payload']
        self.assertEqual(archived['raw_proposal'],self.raw_plan);self.assertEqual(archived['effective_proposal'],self.expected_plan)

    def test_wrong_original_whole_file_hash_rejects_before_worker_or_write(self):
        prepared=self.configure('captured-typed-sha-bad-16913')
        self.raw_plan['worker_tasks'][0]['source_requirements'][0]['sha256']='b'*64
        ready=self.accept_outline(prepared);self.start(ready)
        r=self.read_until(ready['id'],{'REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_SOURCE'})
        self.assertEqual(r['state'],'REJECTED',r.get('reason'))
        self.assertIn('SHA256_MISMATCH',r['reason']);self.assertEqual(r['plan_proposal'],self.raw_plan)
        self.assertEqual(self.worker_inputs,[]);self.assertEqual(self.review_inputs,[])
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
        self.assertEqual(len(self.http_model_calls),1)

    def test_unknown_kind_is_archived_with_actual_and_allowed_values_without_resend(self):
        prepared=self.configure('captured-typed-kind-bad-16913')
        self.raw_plan['worker_tasks'][0]['source_requirements'][0]['kind']='CAPABILITY'
        ready=self.accept_outline(prepared);self.start(ready)
        r=self.read_until(ready['id'],{'REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'REJECTED',r.get('reason'));self.assertEqual(r['plan_proposal'],self.raw_plan)
        d=r['plan_validation_failure'];self.assertEqual(d['received_value'],'CAPABILITY')
        self.assertEqual(d['allowed_values'],['INPUT_FILE','READ_RANGE'])
        self.assertEqual(d['field_path'],'fleet_plan.worker_tasks/0.source_requirements/0.kind')
        for _ in range(3):self.service.observe(r['id'])
        self.assertEqual(self.worker_inputs,[]);self.assertEqual(len(self.saas_plan_inputs),1)
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())

    def test_whole_file_candidate_repair_preserves_checks_and_reaches_verified_readback(self):
        prepared=self.configure_incident('captured-whole-file-revision-16913',revision=True)
        self.incident=json.loads((Path(__file__).parent/'fixtures/fleet_plan_incident_r16_9_13.json').read_text(encoding='utf-8'))
        self.raw_plan=deepcopy(self.incident['raw_plan'])
        self.raw_plan['worker_tasks'][0]['order'].update(request_id=prepared['id'],intent_digest=intent_digest(prepared))
        old_hook=self.model_response_hook
        def model(result,body):
            from lion_studio.cognitive_prompt import prompt_data
            data=prompt_data(body['messages'][-1]['content'])
            if 'files' not in data:return old_hook(result,body)
            self.worker_inputs.append(deepcopy(data));n=len(self.worker_inputs);self.assertLessEqual(n,2)
            self.assertEqual(data['files'][0]['content'],self.before if n==1 else self.bad)
            result['choices'][0]['message']['content']=json.dumps({'changes':[{'source_index':0,
                'old_text':data['files'][0]['content'],'new_text':self.bad if n==1 else self.after}],'more':False})
        self.model_response_hook=model
        ready=self.accept_outline(prepared);self.start(ready)
        r=self.read_until(ready['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'));self.assertEqual(r['candidate_round'],2)
        self.assertEqual(len(self.worker_inputs),2);self.assertEqual(len(self.review_inputs),2)
        self.assertEqual(r['behavior_verification']['status'],'PASS');self.assertEqual(len(r['behavior_verification']['cases']),9)
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual(r['plan_proposal'],self.raw_plan);self.assertEqual(r['source_pins'],ready['source_pins'])


class WholeFileDependencyExecutionTests(unittest.TestCase):
    setUp=fleet_fixture.FleetTests.setUp
    invoke=fleet_fixture.FleetTests.invoke
    wait_for=fleet_fixture.FleetTests.wait_for
    ready=fleet_fixture.FleetTests.ready
    start=fleet_fixture.FleetTests.start
    until=fleet_fixture.FleetTests.until

    def test_two_dependent_whole_file_tasks_see_verified_drafts_and_preserve_original_pin(self):
        run=self.ready(two=True);base=self.owner.plan_factory
        def plan(data):
            value=base(data)
            for task in value['worker_tasks']:
                task['source_requirements']=[{'kind':'INPUT_FILE','path':'core.py',
                    'sha256':run['source_pins'][0]['sha256'],'reason':'Entire current owned draft.'}]
            return value
        self.owner.plan_factory=plan;self.start(run)
        r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_CAPABILITY','NEEDS_SOURCE'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'))
        self.assertEqual(len(self.local_calls),2);self.assertTrue(self.local_calls[1]['files'][0]['content'].startswith('# test\n'))
        self.assertEqual((self.root/'core.py').read_text().count('# test'),2)
        proof=self.local_calls[1]['whole_file_input_projection'][0]
        self.assertEqual(proof['original_sha256'],run['source_pins'][0]['sha256'])
        self.assertNotEqual(proof['draft_sha256'],proof['original_sha256'])
        self.assertEqual(proof['draft_sha256'],sha256(self.local_calls[1]['files'][0]['content'].encode()).hexdigest())
        self.assertEqual(r['source_pins'],run['source_pins'])


class WholeFileFrameExecutionTests(unittest.TestCase):
    import test_worker_flow_r16_9_8 as frame_harness
    for method in ('setUp','base_setup','invoke','local','provider','start','read_until','worker_plan',
            'route_invocations','outline_until_stopped','wait_for','finish_jobs','launch'):
        locals()[method]=getattr(frame_harness.WorkerFlowR1698Tests,method)

    def configure(self,identifier,*,two=False):
        run=self.frame_harness.WorkerFlowR1698Tests.configure(self,identifier,actions=['MORE','FINAL'],two=two)
        pins={p['path']:p['sha256'] for p in run['source_pins']}
        for task in self.plan['worker_tasks']:
            task['source_requirements']=[{'kind':'INPUT_FILE','path':path,'sha256':pins[path],
                'reason':'Complete owned file.'} for path in task['order']['source_refs']]
        return run

    def test_two_complete_worker_frames_keep_full_file_input_and_one_final_owner_write(self):
        run=self.configure('whole-file-two-frames-16913');r=self.launch(run)
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'))
        self.assertEqual(len(r['tasks']['t1']['worker_output']['frames']),2)
        self.assertEqual(self.worker_requests[1][0]['files'][0]['content'],'# unit-more\n'+self.before['core.py'])
        self.assertEqual((self.root/'core.py').read_text(),'# unit-final\n# unit-more\n'+self.before['core.py'])
        self.assertEqual(r['source_pins'],run['source_pins'])

    def test_two_parallel_files_resolve_separate_pins_and_complete_without_scope_expansion(self):
        run=self.configure('whole-file-parallel-16913',two=True);r=self.launch(run)
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'))
        self.assertEqual(set(r['tasks']),{'t1','t2'})
        self.assertEqual(set(self.before),{'core.py','other.py'})
        for task in r['tasks'].values():self.assertEqual(task['state'],'PROPOSED')
        self.assertEqual(r['source_pins'],run['source_pins'])


if __name__=='__main__':unittest.main()
