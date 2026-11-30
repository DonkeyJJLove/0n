"""Current captured hash-bearing plan through owners and controlled HTTP models."""
from copy import deepcopy
from pathlib import Path
import json
import unittest
import test_plan_execution_r16_9_11 as prior
from lion_studio.development_worker import intent_digest


class CapturedSourceHashExecutionTests(unittest.TestCase):
    setUp=prior.CapturedProfileExecutionTests.setUp
    base_setup=prior.CapturedProfileExecutionTests.base_setup
    invoke=prior.CapturedProfileExecutionTests.invoke
    local=prior.CapturedProfileExecutionTests.local
    provider=prior.CapturedProfileExecutionTests.provider
    start=prior.CapturedProfileExecutionTests.start
    read_until=prior.CapturedProfileExecutionTests.read_until
    worker_plan=prior.CapturedProfileExecutionTests.worker_plan
    route_invocations=prior.CapturedProfileExecutionTests.route_invocations
    outline_until_stopped=prior.CapturedProfileExecutionTests.outline_until_stopped
    wait_for=prior.CapturedProfileExecutionTests.wait_for
    finish_jobs=prior.CapturedProfileExecutionTests.finish_jobs
    configure_incident=prior.CapturedProfileExecutionTests.configure_incident
    accept_outline=prior.CapturedProfileExecutionTests.accept_outline

    def configure(self,identifier):
        prepared=prior.CapturedProfileExecutionTests.configure(self,identifier)
        self.incident=json.loads((Path(__file__).parent/'fixtures/fleet_plan_incident_r16_9_12.json').read_text(encoding='utf-8'))
        self.raw_plan=deepcopy(self.incident['raw_plan']);self.raw_plan['worker_tasks'][0]['order'].update(request_id=prepared['id'],intent_digest=intent_digest(prepared))
        self.expected_plan=deepcopy(self.raw_plan)
        return prepared

    def test_exact_current_sha_plan_reaches_worker_nine_checks_review_and_owner_readback(self):
        prepared=self.configure('captured-source-hash-16912');ready=self.accept_outline(prepared);self.start(ready)
        r=self.read_until(ready['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'))
        self.assertEqual(r['plan_proposal'],self.raw_plan);self.assertEqual(r['plan_effective_proposal'],self.raw_plan)
        self.assertEqual(r['plan_format']['changes'],[]);self.assertEqual(json.loads(r['raw_response']),self.raw_plan)
        expected=self.incident['source_pins'][0]['sha256']
        self.assertEqual(r['tasks']['t1']['spec']['source_requirements'][0]['sha256'],expected)
        self.assertEqual(r['task_source_requirements']['t1'][0]['sha256'],expected)
        self.assertEqual(self.worker_inputs[0]['files'][0]['sha256'],expected)
        self.assertEqual(r['behavior_verification']['status'],'PASS');self.assertEqual(len(r['behavior_verification']['cases']),9)
        self.assertEqual(r['review_package']['data']['plan_verification']['unresolved'],[]);self.assertEqual(r['saas_review']['verdict'],'APPROVE')
        self.assertEqual(r['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual(len(self.http_model_calls),2);self.assertEqual(len(self.saas_plan_inputs),1);self.assertEqual(len(self.worker_inputs),1);self.assertEqual(len(self.review_inputs),1)
        for _ in range(3):self.service.observe(r['id'])
        self.assertEqual(len(self.http_model_calls),2)

    def test_wrong_sha_with_symbol_rejects_before_worker_and_is_not_rebound(self):
        prepared=self.configure('captured-source-hash-bad-16912');req=self.raw_plan['worker_tasks'][0]['source_requirements'][0];req.update(sha256='b'*64,symbol='main')
        ready=self.accept_outline(prepared);self.start(ready)
        r=self.read_until(ready['id'],{'REJECTED','BLOCKED','OUTCOME_UNKNOWN','WORKER_FAILED','NEEDS_SOURCE'})
        self.assertEqual(r['state'],'REJECTED',r.get('reason'))
        self.assertIn('FLEET_TASK_SOURCE_SHA256_MISMATCH',r['reason'])
        self.assertEqual(r['plan_proposal'],self.raw_plan);self.assertEqual(r['plan_effective_proposal'],self.raw_plan)
        self.assertEqual(r['plan_validation_failure']['received_sha256'],'b'*64)
        self.assertEqual(self.worker_inputs,[]);self.assertEqual(self.review_inputs,[]);self.assertEqual(len(self.http_model_calls),1)
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())

if __name__=='__main__':unittest.main()
