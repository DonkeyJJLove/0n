"""Real mission/source owners, controlled replies, isolated temporary files."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import test_fleet_r16_7 as fixture
from fleet_fixture_r16_7 import bound_worker_reply
from test_plan_requirements_r16_9_4 import captured
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_behavior import CONTRACT
from lion_studio.development_fleet import FleetWorkflow
from lion_studio.development_worker import intent_digest
from lion_studio.store import ConflictError


class PlanRequirementsChainTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for
    ready=fixture.FleetTests.ready
    start=fixture.FleetTests.start
    until=fixture.FleetTests.until

    def configure(self, *, named=False, bad=False):
        self.ready()
        f=captured(); self.before=f['source_baseline']['run_studio.py']
        (self.root/'run_studio.py').write_bytes(self.before.encode())
        self.run=self.service.prepare({'id':'summary-plan-1694','execution_mode':'IMPLEMENT',
            'description':f['description'],'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'}})['run']
        self.plan=deepcopy(f['plan'])
        self.plan['worker_tasks'][0]['order'].update(request_id=self.run['id'],intent_digest=intent_digest(self.run))
        if named:
            self.plan['verification_profile']=CONTRACT['policy']
            self.plan['needs'][0].update(capability=CONTRACT['policy'],predicate=CONTRACT['scope'])
            self.plan['needs'][1]={'kind':'OUTPUT_ARTIFACT','destination':'STDOUT','reason':CONTRACT['format']}
            self.plan['worker_tasks'][0]['order']['instruction']='Dodaj raport po zakończeniu main według trusted_behavior_contract: czas trwania i wynik, z zachowaniem CLI oraz wyjątków.'
        self.owner.plan_factory=lambda data:deepcopy(self.plan)
        b=json.loads((Path(__file__).parent/'fixtures/launcher_rejected_r16_7_9.json').read_text(encoding='utf-8'))
        self.after=b['second'].replace('    try:', '    outcome = "SUCCESS"\n    try:',1)
        original=self.service.invoke
        def local(operation,args):
            if operation!='runtime.model.invoke' or args.get('instruction_profile')=='LOCAL_TASK_OUTLINE_V1':return original(operation,args)
            data=prompt_data(args['message']);self.local_calls.append(data)
            source=data['files'][0]
            after=self.before if bad else self.after
            answer={'schema':'lion.source-worker-edits/v1','order_digest':data['order_digest'],
                'changes':[{'path':source['path'],'expected_sha256':source['sha256'],'old_text':source['content'],
                    'new_text':'# candidate\n'+after if bad else after}]}
            return bound_worker_reply(args,{'status':'COMPLETED','provider':'local_model','answer':json.dumps(answer),
                'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions',
                    'model_inference_observed':True,'request_payload_sha256':'b'*64}})
        self.service.invoke=local
        return self.run

    def result(self,run):
        self.start(run)
        return self.until(run['id'],{'CHANGES_APPLIED','NEEDS_VERIFICATION','NEEDS_SOURCE','NEEDS_DECISION',
            'NEEDS_CAPABILITY','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN','BLOCKED'})

    def test_captured_plan_reaches_worker_and_review_then_preserves_candidate_for_missing_verifier(self):
        run=self.configure();result=self.result(run)
        self.assertEqual(result['state'],'NEEDS_VERIFICATION',result.get('reason'))
        self.assertEqual(len(self.local_calls),1)
        self.assertEqual(result['candidate_round'],1)
        self.assertTrue(result['candidate_changes'])
        self.assertEqual(result['result'],self.plan)
        self.assertEqual(json.loads(result['raw_response']),self.plan)
        from hashlib import sha256
        self.assertEqual(sha256(result['raw_response'].encode()).hexdigest(),result['plan_format']['response_digest'])
        self.assertTrue(result['review_package']['data']['plan_requirements']['planned_outputs'])
        self.assertTrue(result['review_package']['data']['plan_verification']['unresolved'])
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
        count=self.owner.count('runtime.conversations.chat')
        for _ in range(3):self.service.observe(run['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),count)
        self.assertEqual(len(self.local_calls),1)
        with self.assertRaisesRegex(ConflictError,'VERIFICATION_REQUIRED'):FleetWorkflow.require_review(result)

    def test_selected_registered_profile_checks_nine_cases_and_applies_after_review(self):
        result=self.result(self.configure(named=True))
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(result['behavior_verification']['status'],'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']),9)
        self.assertEqual(result['review_package']['data']['plan_verification']['unresolved'],[])
        self.assertEqual(len(self.local_calls),1)
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertFalse(result['completion_evidence']['goal_verified'])
        self.assertIn('trusted_behavior_contract',self.local_calls[0])
        for row in result['sequence']['calls']:
            self.assertLess(len(row['text']),7000)

    def test_named_profile_failure_cannot_be_approved_by_model(self):
        result=self.result(self.configure(named=True,bad=True))
        self.assertNotEqual(result['state'],'CHANGES_APPLIED')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
        self.assertLessEqual(len(self.local_calls),2)

    def test_malformed_need_preserves_exact_proposal_without_inference_or_source_guess(self):
        run=self.configure();self.plan['needs']=[{'kind':'INPUT_FILE','reason':'Missing source'}]
        result=self.result(run)
        self.assertEqual(result['state'],'NEEDS_DECISION',result.get('reason'))
        self.assertEqual(result['plan_proposal'],self.plan)
        self.assertEqual(result['result'],self.plan)
        self.assertEqual(self.local_calls,[])
        self.assertIn('needs/0',result['plan_requirement_error']['code'])

    def test_requires_evidence_review_does_not_waste_worker_repair(self):
        run=self.configure(named=True)
        self.owner.review_factory=lambda data,pin:{'schema':'lion.source-worker-review/v1',
            'request_id':data['request_id'],'review_digest':pin,'verdict':'NEEDS_EVIDENCE',
            'summary':'Wymagany test całego procesu','findings':[],'unverified':['Pełny proces nie był uruchomiony.']}
        result=self.result(run)
        self.assertEqual(result['state'],'NEEDS_VERIFICATION',result.get('reason'))
        self.assertEqual(result['candidate_round'],1)
        self.assertEqual(len(self.local_calls),1)
        self.assertEqual(result['behavior_verification']['status'],'PASS')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())


if __name__=='__main__':unittest.main()
