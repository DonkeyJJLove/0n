"""Exact 08:27 response through real owners with controlled HTTP providers."""
from copy import deepcopy
from pathlib import Path
import json
import unittest
import test_plan_execution_r16_9_10 as prior
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_worker import intent_digest
from lion_studio.store import digest


class CapturedProfileExecutionTests(unittest.TestCase):
    setUp=prior.CapturedPlanExecutionTests.setUp
    base_setup=prior.CapturedPlanExecutionTests.base_setup
    invoke=prior.CapturedPlanExecutionTests.invoke
    local=prior.CapturedPlanExecutionTests.local
    provider=prior.CapturedPlanExecutionTests.provider
    start=prior.CapturedPlanExecutionTests.start
    read_until=prior.CapturedPlanExecutionTests.read_until
    worker_plan=prior.CapturedPlanExecutionTests.worker_plan
    route_invocations=prior.CapturedPlanExecutionTests.route_invocations
    outline_until_stopped=prior.CapturedPlanExecutionTests.outline_until_stopped
    wait_for=prior.CapturedPlanExecutionTests.wait_for
    finish_jobs=prior.CapturedPlanExecutionTests.finish_jobs
    configure_incident=prior.CapturedPlanExecutionTests.configure_incident
    accept_outline=prior.CapturedPlanExecutionTests.accept_outline

    def configure(self,identifier):
        prepared=self.configure_incident(identifier)
        self.incident=json.loads((Path(__file__).parent/'fixtures/fleet_plan_incident_r16_9_11.json').read_text(encoding='utf-8'))
        self.assertEqual(self.incident['source_baseline']['run_studio.py'],self.before)
        self.raw_plan=deepcopy(self.incident['raw_plan'])
        self.raw_plan['worker_tasks'][0]['order'].update(request_id=prepared['id'],intent_digest=intent_digest(prepared))
        self.expected_plan=deepcopy(self.raw_plan)
        self.expected_plan['verification_profile']=self.expected_plan['worker_tasks'][0].pop('verification_profile')
        old_hook=self.model_response_hook
        def model(result,body):
            data=prompt_data(body['messages'][-1]['content'])
            if 'files' not in data:return old_hook(result,body)
            self.worker_inputs.append(deepcopy(data));self.assertEqual(len(self.worker_inputs),1)
            source=data['files'][0];self.assertEqual(source['content'],self.before)
            result['choices'][0]['message']['content']=json.dumps({'changes':[{'source_index':0,
                'old_text':source['content'],'new_text':self.after}],'more':False})
        self.model_response_hook=model
        return prepared

    def test_current_exact_plan_reaches_nine_checks_review_write_and_readback_without_replanning(self):
        prepared=self.configure('captured-profile-16911')
        ready=self.accept_outline(prepared);self.start(ready)
        result=self.read_until(ready['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(result['plan_proposal'],self.raw_plan)
        self.assertEqual(result['plan_effective_proposal'],self.expected_plan)
        self.assertEqual(result['result'],self.expected_plan)
        self.assertEqual(json.loads(result['raw_response']),self.raw_plan)
        receipt=result['plan_format'];self.assertEqual(len(receipt['changes']),1)
        self.assertEqual(receipt['changes'][0]['operation'],'LIFT_UNANIMOUS_TASK_PROFILE_TO_PLAN')
        self.assertEqual(receipt['raw_plan_digest'],digest(self.raw_plan));self.assertEqual(receipt['effective_plan_digest'],digest(self.expected_plan))
        self.assertEqual(result['selected_behavior_contract']['policy'],'LAUNCHER_STATS_STUB_CASES_V2')
        self.assertEqual(result['behavior_verification']['status'],'PASS');self.assertEqual(len(result['behavior_verification']['cases']),9)
        self.assertEqual(result['review_package']['data']['plan_verification']['unresolved'],[])
        self.assertEqual(result['saas_review']['verdict'],'APPROVE')
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual(len(self.worker_inputs),1);self.assertEqual(len(self.saas_plan_inputs),1);self.assertEqual(len(self.review_inputs),1)
        self.assertEqual(len(self.http_model_calls),2);self.assertEqual(result['deadline_unix'],ready['deadline_unix'])
        for _ in range(3):self.service.observe(result['id'])
        self.assertEqual(len(self.http_model_calls),2)
        archived=self.registry.get(result['id']+':plan')['artifact']['payload']
        self.assertEqual(archived['raw_proposal'],self.raw_plan);self.assertEqual(archived['format'],receipt)

    def test_unknown_task_field_rejects_with_exact_archived_diagnostic_and_no_worker(self):
        prepared=self.configure('captured-profile-extra-16911');self.raw_plan['worker_tasks'][0]['execute_shell']='not allowed'
        ready=self.accept_outline(prepared);self.start(ready)
        result=self.read_until(ready['id'],{'REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'REJECTED',result.get('reason'))
        self.assertEqual(result['plan_proposal'],self.raw_plan);self.assertEqual(self.worker_inputs,[])
        d=result['plan_validation_failure'];self.assertEqual(d['unexpected_fields'],['execute_shell'])
        self.assertEqual(d['field_path'],'fleet_plan.worker_tasks/0');self.assertIn('order',d['allowed_fields'])
        self.assertEqual(len(self.http_model_calls),1);self.assertEqual(self.review_inputs,[])
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
        self.service.observations.snapshot(result)
        snapshot=self.service.observations.view(result)
        text=json.dumps(snapshot,ensure_ascii=False);self.assertIn('execute_shell',text);self.assertIn('fleet_plan.worker_tasks/0',text)

if __name__=='__main__':unittest.main()
