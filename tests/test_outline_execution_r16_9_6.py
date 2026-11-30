"""Captured advisory outline through real HTTP, mission and source owners.

Provider replies are inert fixtures. The LOCAL HTTP boundary, durable journal,
independent SaaS planning envelope, checks, review and isolated source write use
production owners; no real provider or user project is contacted.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import time
import unittest

import test_outline_full_chain_r16_9_2 as full
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_behavior import CONTRACT
from lion_studio.development_outline import SEMANTICS_POLICY
from lion_studio.development_worker import intent_digest
from lion_studio.store import digest


class CapturedOutlineExecutionTests(unittest.TestCase):
    setUp=full.OutlineFullChainTests.setUp
    base_setup=full.OutlineFullChainTests.base_setup
    invoke=full.OutlineFullChainTests.invoke
    local=full.OutlineFullChainTests.local
    provider=full.OutlineFullChainTests.provider
    start=full.OutlineFullChainTests.start
    read_until=full.OutlineFullChainTests.read_until
    worker_plan=full.OutlineFullChainTests.worker_plan
    route_invocations=full.OutlineFullChainTests.route_invocations
    outline_until_stopped=full.OutlineFullChainTests.outline_until_stopped

    def wait_for(self,predicate):
        # This suite includes two complete reviews with nine-case evidence.
        # Its polling harness covers both cycles; production deadlines remain
        # unchanged and are asserted against the admitted mission below.
        deadline=time.monotonic()+35
        while time.monotonic()<deadline:
            value=predicate()
            if value:return value
            time.sleep(.01)
        self.fail('Controlled summary chain did not reach its bounded state')

    def finish_jobs(self):
        deadline=time.monotonic()+8
        while any(s.fleet.outline_jobs or s.fleet.jobs for s in self.services) and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertFalse(any(s.fleet.outline_jobs or s.fleet.jobs for s in self.services))

    def configure_summary(self,identifier,plan_mode='GOOD',worker_mode='GOOD'):
        fixtures=Path(__file__).parent/'fixtures'
        self.captured=json.loads((fixtures/'outline_semantics_r16_9_6.json').read_text(encoding='utf-8'))
        self.before=self.captured['source_baseline']['run_studio.py']
        self.answer=self.captured['attempts'][0]['answer']
        self.outline_value=json.loads(self.answer)
        self.assertEqual(sha256(self.answer.encode()).hexdigest(),self.captured['attempts'][0]['response_sha256'])
        launcher=json.loads((fixtures/'launcher_rejected_r16_7_9.json').read_text(encoding='utf-8'))
        self.assertEqual(launcher['before'],self.before)
        self.after=launcher['second'].replace('    try:', '    outcome = "SUCCESS"\n    try:',1)
        (self.root/'run_studio.py').write_bytes(self.before.encode())
        self.outline_finish=['stop']
        self.worker_inputs=[];self.saas_plan_inputs=[]
        def model_reply(result,body):
            data=prompt_data(body['messages'][-1]['content'])
            if 'files' in data:
                self.worker_inputs.append(deepcopy(data))
                if worker_mode=='COMMENT_ONLY':
                    # A distinct comment per round remains an actual proposal
                    # against that round's input, without implementing output.
                    candidate='# Comment only, round '+str(len(self.worker_inputs))+'\n'+self.before
                elif worker_mode=='GOOD':candidate=self.after
                else:raise AssertionError(worker_mode)
                value={'changes':[{'source_index':0,'old_text':data['files'][0]['content'],
                    'new_text':candidate}]}
                result['choices'][0]['message']['content']=json.dumps(value,ensure_ascii=False)
            else:
                # Keep the captured malformed kind/destination combination
                # byte-exact; the app may annotate it, never execute it.
                result['choices'][0]['message']['content']=self.answer
                result['usage'].update(completion_tokens=250,total_tokens=1350)
        self.model_response_hook=model_reply
        prepared=self.service.prepare({'id':identifier,'execution_mode':'IMPLEMENT',
            'description':self.captured['description'],
            'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'},
            'source_selection':[{'path':'run_studio.py',
                'sha256':self.service.source.read('run_studio.py')['sha256']}]})['run']
        self.assertEqual(prepared['outline_semantics_policy'],SEMANTICS_POLICY)
        source_plan=json.loads((fixtures/'plan_requirements_r16_9_4.json').read_text(encoding='utf-8'))['plan']
        self.independent_plan=deepcopy(source_plan)
        self.independent_plan['verification_profile']=CONTRACT['policy']
        self.independent_plan['needs'][0].update(capability=CONTRACT['policy'],predicate=CONTRACT['scope'])
        self.independent_plan['needs'][1]={'kind':'OUTPUT_ARTIFACT','destination':'STDOUT','reason':CONTRACT['format']}
        order=self.independent_plan['worker_tasks'][0]['order']
        order.update(request_id=prepared['id'],intent_digest=intent_digest(prepared),
            instruction='Dodaj raport po zakończeniu main według trusted_behavior_contract: czas trwania i wynik; zachowaj CLI i wyjątki.')
        if worker_mode=='COMMENT_ONLY':
            # The complete small file is supplied in both rounds. Avoid a
            # separate absolute-line-drift obligation masking the behavioral
            # failure being tested against the known in-memory postimage.
            self.independent_plan['worker_tasks'][0].pop('source_requirements',None)
        if plan_mode=='CAPABILITY':
            self.independent_plan['needs']=[{'kind':'CAPABILITY','capability':'run_arbitrary_commands',
                'reason':'Uruchom serwer i zbierz logi jako warunek wykonania.'}]
        elif plan_mode=='OUTSIDE_SCOPE':
            order['source_refs']=['README.md']
        elif plan_mode!='GOOD':
            raise AssertionError(plan_mode)
        def saas_plan(data):
            self.saas_plan_inputs.append(deepcopy(data))
            return deepcopy(self.independent_plan)
        self.owner.plan_factory=saas_plan
        self.service.ensure_provider=lambda:self.provider_calls.append('EXPLICIT_SAAS_START') or {'state':'CANONICAL_NODE_READY'}
        return prepared

    def accept_captured_outline(self,prepared):
        self.start(prepared)
        ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.assertEqual(len(self.http_model_calls),1)
        outline_input=prompt_data(self.http_model_calls[0]['messages'][-1]['content'])
        self.assertEqual(outline_input['description'],self.captured['description'])
        self.assertEqual(outline_input['execution_mode'],'IMPLEMENT')
        self.assertEqual(outline_input['operation_kind'],'PROPOSE_EXISTING_SOURCE_CHANGE')
        self.assertEqual(len(ready['outline_attempts']),1)
        self.assertEqual(ready['outline_attempts'][0]['outcome']['status'],'VALID')
        observed=ready['task_outline']
        self.assertEqual(observed['proposal'],self.outline_value)
        self.assertEqual(observed['response_sha256'],self.captured['attempts'][0]['response_sha256'])
        self.assertEqual(observed['authority_effect'],'NONE')
        self.assertEqual(observed['source_write_count'],0)
        self.assertEqual(len(observed['semantic_findings']),1)
        finding=observed['semantic_findings'][0]
        self.assertEqual(finding['code'],'COORDINATION_OUTPUT_DESTINATION_KIND')
        self.assertEqual(finding['path'],'needs/0')
        self.assertIn('NO_AUTHORITY',finding['qualification'])
        self.assertEqual([n['kind'] for n in observed['normalized_needs']],['UNCLASSIFIED'])
        routed=self.route_invocations()
        self.assertEqual(routed[0][1]['result']['answer'],self.answer)
        self.assertEqual(routed[0][1]['result']['finish_reason'],'stop')
        self.assertEqual(ready['source_pins'],prepared['source_pins'])
        self.assertEqual(ready['route'],prepared['route'])
        self.assertEqual(ready['route_contract'],prepared['route_contract'])
        self.assertFalse(ready['execution_capabilities']['create_file'])
        self.assertFalse(ready['execution_capabilities']['run_arbitrary_commands'])
        self.assertEqual(self.provider_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
        return ready

    def continue_to_stop(self,ready):
        self.start(ready)
        result=self.read_until(ready['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED',
            'OUTCOME_UNKNOWN','NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION','NEEDS_DECISION'})
        self.assertTrue(self.saas_plan_inputs)
        sent=self.saas_plan_inputs[-1]
        self.assertEqual(sent['description'],self.captured['description'])
        handoff=sent['local_task_outline']
        self.assertEqual(handoff['proposal'],self.outline_value)
        self.assertEqual(handoff['output_digest'],digest(self.outline_value))
        self.assertEqual(handoff['semantic_findings'],ready['task_outline']['semantic_findings'])
        self.assertIn('NOT_WRITE_AUTHORITY',handoff['qualification'])
        self.assertEqual([f['path'] for f in sent['source_package']],['run_studio.py'])
        self.assertFalse(sent['execution_capabilities']['create_file'])
        self.assertFalse(sent['execution_capabilities']['run_arbitrary_commands'])
        self.assertEqual(result['source_pins'],ready['source_pins'])
        self.assertEqual(result['route'],ready['route'])
        self.assertEqual(result['deadline_unix'],ready['deadline_unix'])
        self.assertEqual(self.provider_calls,['EXPLICIT_SAAS_START'])
        return result

    def test_captured_advisory_outline_reaches_independent_plan_nine_checks_review_write_and_readback(self):
        prepared=self.configure_summary('captured-outline-summary-chain')
        ready=self.accept_captured_outline(prepared)
        result=self.continue_to_stop(ready)
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(result['result'],self.independent_plan)
        self.assertEqual(len(self.http_model_calls),2)
        self.assertEqual(len(self.worker_inputs),1)
        self.assertEqual(self.worker_inputs[0]['trusted_behavior_contract'],CONTRACT)
        self.assertEqual([r['path'] for r in self.worker_inputs[0]['files']],['run_studio.py'])
        self.assertEqual(result['behavior_verification']['status'],'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']),9)
        self.assertTrue(all(row['status']=='PASS' for row in result['behavior_verification']['cases']))
        self.assertEqual(result['review_package']['data']['plan_verification']['unresolved'],[])
        self.assertEqual(result['saas_review']['verdict'],'APPROVE')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual([c['path'] for c in result['candidate_changes']],['run_studio.py'])
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified'])
        self.assertEqual(result['goal_status'],'NOT_VERIFIED')
        self.assertFalse((self.root/'README.md').exists())
        calls=len(self.http_model_calls)
        for _ in range(3):self.service.observe(result['id'])
        self.assertEqual(len(self.http_model_calls),calls)

    def test_saas_adopting_unavailable_outline_capability_cannot_launch_worker_or_write(self):
        prepared=self.configure_summary('captured-outline-capability-stop','CAPABILITY')
        ready=self.accept_captured_outline(prepared)
        result=self.continue_to_stop(ready)
        self.assertEqual(result['state'],'NEEDS_CAPABILITY',result.get('reason'))
        self.assertEqual(result['result'],self.independent_plan)
        self.assertEqual(result['needs'][0]['capability'],'run_arbitrary_commands')
        self.assertEqual(len(self.http_model_calls),1)
        self.assertEqual(self.worker_inputs,[])
        self.assertFalse(result.get('candidate_changes'))
        self.assertFalse(result.get('review_package'))
        self.assertEqual(result['source_effect'],'NONE')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
        self.assertFalse((self.root/'README.md').exists())

    def test_saas_scope_widening_cannot_use_selected_verifier_to_admit_unpinned_worker(self):
        prepared=self.configure_summary('captured-outline-scope-stop','OUTSIDE_SCOPE')
        ready=self.accept_captured_outline(prepared)
        result=self.continue_to_stop(ready)
        self.assertEqual(result['state'],'REJECTED',result.get('reason'))
        # R16.9.7 rejects an unpinned task path at the shared binding gate,
        # before selecting its explicit profile or admitting any worker.
        self.assertEqual(result['reason'],'FLEET_VERIFICATION_TASK_SCOPE')
        self.assertEqual(result['plan_proposal'],self.independent_plan)
        self.assertEqual(len(self.http_model_calls),1)
        self.assertEqual(self.worker_inputs,[])
        self.assertFalse(result.get('candidate_changes'))
        self.assertEqual(result['source_effect'],'NONE')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
        self.assertFalse((self.root/'README.md').exists())

    def test_comment_only_worker_cannot_complete_summary_goal_despite_saas_approvals(self):
        prepared=self.configure_summary('captured-outline-wrong-behavior',worker_mode='COMMENT_ONLY')
        ready=self.accept_captured_outline(prepared)
        result=self.continue_to_stop(ready)
        self.assertEqual(result['state'],'REJECTED',result.get('reason'))
        self.assertEqual(result['terminal_detail']['code'],'FLEET_BEHAVIOR_CHECK_FAILED')
        self.assertEqual(result['candidate_round'],2)
        self.assertEqual(len(result['candidate_history']),1)
        self.assertEqual(len(self.worker_inputs),2)
        self.assertEqual(len(self.http_model_calls),3)  # one outline, two bounded proposals
        for candidate in [result['candidate_history'][0],result]:
            evidence=candidate['behavior_verification']
            self.assertTrue(evidence['required'])
            self.assertEqual(evidence['status'],'FAIL')
            self.assertEqual(len(evidence['cases']),9)
            self.assertTrue(all(case['status']=='FAIL' for case in evidence['cases']))
            self.assertEqual(candidate['saas_review']['verdict'],'APPROVE')
            self.assertEqual(candidate['review_package']['checks']['syntax'],'PASS')
            self.assertTrue(candidate['review_package']['data']['plan_verification']['unresolved'])
        self.assertEqual(result['source_effect'],'NONE')
        self.assertFalse((result.get('completion_evidence') or {}).get('goal_verified',False))
        self.assertNotEqual(result.get('goal_status'),'VERIFIED')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
        self.assertFalse((self.root/'README.md').exists())
        calls=len(self.http_model_calls)
        for _ in range(3):self.service.observe(result['id'])
        self.assertEqual(len(self.http_model_calls),calls)


if __name__=='__main__':unittest.main()
