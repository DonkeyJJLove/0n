"""Failed checker proposals return to design with their actual owner receipts.

The registered UI verifier is controlled in these tests. Source ownership,
operation settlement and evidence binding are real; no native browser claim.
"""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import test_problem_loop_r16_9_24 as fixtures
import test_problem_verification_design_r16_9_29 as design
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_ui_verification as ui
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.problem_workspace import record_original_delta
from lion_studio.store import digest


class VerificationRepairTests(unittest.TestCase):
    setUp=fixtures.ProblemLoopTests.setUp
    candidate=design.VerificationDesignTests.candidate

    def configuration(self, *, corrected=False):
        assertion={'id':'counter-value','selector':'#n','property':'text' if corrected else 'style',
                   'op':'equals','value':{'text':'1'}}
        if not corrected:assertion['name']='CheckCounterValue'
        return {'surface':{'kind':'HTML','entry':'counter.html','assets':['counter.html'],'ready_selector':'#go'},
                'cases':[{'id':'click','actions':[{'action':'click','selector':'#go'}],
                          'assertions':[assertion]}]}

    def behavior(self, run, configuration, status):
        changes=[{**row,'expected_sha256':run['candidate_source_bases']['code'][row['path']]}
                 for row in run['artifacts']['code']['value']['changes']]
        pins=[{'path':path,'sha256':pin} for path,pin in run['source_pins'].items()]
        return {'policy':ui.POLICY,'status':status,'specification':deepcopy(configuration),
                'scenario_digest':digest(configuration),'candidate_digest':digest(changes),
                'source_pins_digest':digest(pins),
                'cases':[{'case':'click','status':status,'assertions':[{'id':'counter-value','status':status,
                    'observed':{'before':'0','after':'1' if status=='PASS' else ''},'expected':{'text':'1'},'op':'equals'}]}],
                'findings':[] if status=='PASS' else ['The requested CSS property has no observed counter value'],
                'qualification':'CONTROLLED_BEHAVIORAL_PROVIDER_FIXTURE;NOT_NATIVE_EXECUTION'}

    def check(self, service, run, configuration, status, *, findings=None):
        operation=fixtures.brief('source.check',{'artifact_id':'code','behavior_provider':ui.POLICY,
            'configuration':configuration,'obligation_ids':['click']})
        self.assertIsNotNone(kernel.reserve(run,operation))
        behavior=self.behavior(run,configuration,status)
        if findings is not None:behavior['findings']=findings
        with patch('lion_studio.problem_verifiers.verify',return_value=behavior):
            result=service._operate(run)['run']
        observed=next(row for row in reversed(result['observations']) if row['operation']['capability']=='source.check'
                      and row['operation']['arguments'].get('configuration')==configuration)
        return result,observed

    def damaged_candidate(self):
        service,run=self.candidate()
        self.assertIsNotNone(kernel.reserve(run,fixtures.brief('source.read',{'path':'counter.html'})))
        run=service._operate(run)['run']
        original=run['observations'][-1]
        damaged='<script>let n=0;</script>'
        service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'counter.html',
            'old_text':run['artifacts']['code']['value']['changes'][0]['content'],'new_text':damaged}})
        record_original_delta(run,service.tools.source)
        service._save(run)
        run,failed=self.check(service,run,self.configuration(corrected=True),'FAIL',
            findings=['The candidate has lost the original button and output; ready_selector #go is absent'])
        return service,run,original,failed,damaged

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_genuine_failure_exposes_same_candidate_worker_and_pinned_original_bytes(self,_provider):
        service,run,original,failed,damaged=self.damaged_candidate()
        before=deepcopy(run['artifacts']);goal=run['goal'];budget=deepcopy(run['budget'])
        call=service._verification_call(deepcopy(run))
        self.assertNotIn('admission_failure',call)
        self.assertLessEqual(len(call['prompt']),30000,'Actual LOCAL admission bound remains unchanged')
        data=prompt_data(call['prompt'])
        self.assertIn('source.worker',data['allowed_action_ids'])
        self.assertEqual(data['interfaces']['source.worker']['artifact_id*'],['code'])
        self.assertEqual(data['source_workspace']['artifact_id'],'code')
        self.assertEqual(data['source_workspace']['candidate_digest'],digest(run['artifacts']['code']))
        delta=pointer(roots(run),data['source_workspace']['original_delta_read'])
        self.assertTrue(delta);self.assertEqual(data['source_workspace']['original_delta'],delta)
        self.assertEqual(pointer(roots(run),delta[0]['current_read']),damaged)
        original_ref=data['original_source_refs'][0]
        self.assertEqual(original_ref['sha256'],run['source_pins']['counter.html'])
        self.assertEqual(pointer(roots(run),original_ref['read']),original['result'])
        self.assertEqual(pointer(roots(run),original_ref['worker_context_ref']),original['result']['content'])
        self.assertIn('id="go"',pointer(roots(run),original_ref['worker_context_ref']))
        self.assertEqual(data['original_source_reads'],[{'capability':'source.read','arguments':{'path':'counter.html'}}])
        self.assertEqual(data['current_check_attempts'][0]['observation_ref'],failed['id'])
        self.assertEqual(data['current_check_attempts'][0]['configuration'],self.configuration(corrected=True))
        self.assertIn('lost the original button',json.dumps(data['current_check_attempts']))
        self.assertEqual(data['goal'],goal);self.assertEqual(run['artifacts'],before)
        self.assertEqual(run['budget'],budget);self.assertEqual(run['source_effect'],'NONE')
        self.assertFalse(agenda.closure(run)['ready'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_designer_can_explicitly_delegate_repair_with_original_and_failure_context(self,_provider):
        service,run,original,failed,damaged=self.damaged_candidate()
        original_ref='/observations/'+original['id']+'/result/content'
        failure_ref='/observations/'+failed['id']+'/result'
        args={'artifact_id':'code','provider':'LOCAL','completion':'CONTINUE',
            'task':'Restore the original button/output and wire the visible increment; preserve the full goal and existing layout.',
            'sources':[{'path':'counter.html','selection':'CURRENT_FILE'}],
            'context_refs':[original_ref,failure_ref]}
        service.models=fixtures.Models([fixtures.brief('source.worker',args,role='Projektant sprawdzeń')])
        before=deepcopy(run['artifacts']);goal=run['goal'];criteria=deepcopy(run['criteria'])
        after=service.advance(run['id'])['run']
        self.assertEqual(service.models.calls[-1]['role'],'Projektant sprawdzeń')
        self.assertEqual(after['pending']['capability'],'source.worker')
        self.assertEqual(after['pending']['arguments'],args)
        self.assertEqual(after['artifacts'],before,'Delegation does not silently repair or publish a candidate')
        self.assertIsNone(after['active_call']);self.assertEqual(after['source_effect'],'NONE')
        self.assertEqual(after['goal'],goal);self.assertEqual(after['criteria'],criteria)
        self.assertEqual(after['artifacts']['code']['value']['changes'][0]['content'],damaged)
        self.assertFalse(agenda.closure(after)['ready'])
        self.assertEqual(pointer(roots(after),original_ref),original['result']['content'])
        self.assertEqual(pointer(roots(after),failure_ref),failed['result'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_unknown_evidence_keeps_the_design_only_interface(self,_provider):
        service,run=self.candidate()
        data=prompt_data(service._verification_call(deepcopy(run))['prompt'])
        self.assertNotIn('source.worker',data['allowed_action_ids'])
        self.assertNotIn('source.worker',data['interfaces'])
        self.assertNotIn('original_source_refs',data)
        self.assertEqual(data['verification_focus']['obligation_ids'],['click'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_later_pass_attempts_do_not_hide_the_current_failed_counterexample(self,_provider):
        service,run=self.candidate();run,failed=self.check(service,run,self.configuration(),'FAIL')
        run,_=self.check(service,run,self.configuration(corrected=True),'PASS')
        another=self.configuration(corrected=True)
        another['cases'][0]['actions'].append({'action':'click','selector':'#go'})
        another['cases'][0]['assertions'][0]['value']={'text':'2'}
        run,last=self.check(service,run,another,'PASS')
        data=prompt_data(service._verification_call(deepcopy(run))['prompt'])
        attempts=data['current_check_attempts']
        self.assertLessEqual(len(attempts),2)
        self.assertIn(failed['id'],[row['observation_ref'] for row in attempts])
        self.assertIn(last['id'],[row['observation_ref'] for row in attempts])
        retained=next(row for row in attempts if row['observation_ref']==failed['id'])
        self.assertEqual(retained['fact_digest'],failed['fact_digest'])
        self.assertEqual(retained['obligation_ids'],['click'])
        self.assertEqual(pointer(roots(run),retained['binding_read']),failed['operation']['goal_evidence_binding'])
        self.assertFalse(agenda.closure(run)['ready'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_failed_current_evidence_reenters_design_with_exact_attempt_and_failure(self,_provider):
        service,run=self.candidate();configuration=self.configuration()
        run,observation=self.check(service,run,configuration,'FAIL')
        self.assertEqual(next(row for row in agenda.view(run)['obligations'] if row['id']=='click')['status'],'FAIL')
        before=deepcopy(run['artifacts'])
        call=service._verification_call(deepcopy(run));self.assertIsNotNone(call)
        self.assertEqual(call['role'],'Projektant sprawdzeń')
        data=prompt_data(call['prompt'])
        attempts=data['current_check_attempts']
        self.assertEqual(len(attempts),1)
        self.assertEqual(attempts[0]['observation_ref'],observation['id'])
        self.assertEqual(attempts[0]['configuration'],configuration)
        self.assertEqual(attempts[0]['configuration_digest'],digest(configuration))
        self.assertEqual(pointer(roots(run),attempts[0]['configuration_read']),configuration)
        self.assertEqual(pointer(roots(run),attempts[0]['read']),observation['result'])
        self.assertEqual(attempts[0]['bound_source_pins_digest'],observation['result']['behavior']['source_pins_digest'])
        self.assertIn('FAIL',json.dumps(attempts[0],ensure_ascii=False))
        self.assertIn('CheckCounterValue',json.dumps(attempts[0],ensure_ascii=False))
        self.assertEqual(run['artifacts'],before)
        self.assertFalse(agenda.closure(run)['ready'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_tampered_configuration_is_not_retained_as_an_exact_current_attempt(self,_provider):
        service,run=self.candidate();run,observation=self.check(service,run,self.configuration(),'FAIL')
        observation['operation']['arguments']['configuration']['surface']['ready_selector']='#forged-after-execution'
        service._save(run)
        data=prompt_data(service._verification_call(deepcopy(run))['prompt'])
        self.assertEqual(data['current_check_attempts'],[])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_changed_bound_source_inventory_does_not_reuse_old_behavior_attempt(self,_provider):
        service,run=self.candidate();run,observation=self.check(service,run,self.configuration(),'FAIL')
        original_candidate=digest(run['artifacts']['code'])
        (self.root/'extra.py').write_text('VALUE = 1\n',encoding='utf-8')
        service.tools.run(run,{'capability':'source.read','arguments':{'path':'extra.py'}})
        service._save(run)
        data=prompt_data(service._verification_call(deepcopy(run))['prompt'])
        self.assertEqual(digest(run['artifacts']['code']),original_candidate)
        self.assertEqual(data['current_check_attempts'],[])
        self.assertEqual(run['source_effect'],'NONE')

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_old_candidate_attempt_is_not_offered_as_current_failure(self,_provider):
        service,run=self.candidate();run,observation=self.check(service,run,self.configuration(),'FAIL')
        run['artifacts']['code']['value']['changes'][0]['content']+='\n<!-- a different candidate -->\n'
        service._save(run)
        data=prompt_data(service._verification_call(deepcopy(run))['prompt'])
        self.assertEqual(data['current_check_attempts'],[])
        self.assertNotEqual(observation['result']['artifact_digest'],digest(run['artifacts']['code']))
        self.assertFalse(agenda.closure(run)['ready'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_corrected_actual_pass_cannot_silently_erase_a_bound_failed_check(self,_provider):
        service,run=self.candidate();run,_=self.check(service,run,self.configuration(),'FAIL')
        run,observed=self.check(service,run,self.configuration(corrected=True),'PASS')
        self.assertEqual(observed['result']['behavior']['status'],'PASS')
        self.assertFalse(agenda.closure(run)['ready'])
        self.assertTrue(kernel.blocking_evidence(run,'code'))
        self.assertEqual(run['source_effect'],'NONE')

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_model_revision_and_corrected_real_owner_check_restore_declared_closure_only(self,_provider):
        service,run=self.candidate();run,failed=self.check(service,run,self.configuration(),'FAIL')
        goal,criteria=run['goal'],deepcopy(run['criteria'])
        row=deepcopy(next(row for row in run['goal_agenda']['obligations'] if row['id']=='click'))
        row['description']='Observe visible counter text after the real Go event; the prior CSS-property test did not measure the goal'
        self.assertIsNotNone(kernel.reserve(run,fixtures.brief('goal.revise',{
            'reason':'The model test measured a nonexistent CSS property instead of the requested visible counter',
            'obligations':[row]})))
        run=service._operate(run)['run']
        self.assertEqual(run['observations'][-1]['result']['status'],'PLAN_REVISED')
        self.assertFalse(agenda.closure(run)['ready'])
        self.assertTrue(kernel.blocking_evidence(run,'code'),'A model revision alone cannot retire the observed failure')
        run,passed=self.check(service,run,self.configuration(corrected=True),'PASS')
        self.assertEqual(passed['observer'],'deterministic:source.check')
        self.assertEqual(passed['epistemic_class'],'OBS')
        self.assertEqual(passed['result']['behavior']['status'],'PASS')
        self.assertTrue(agenda.closure(run)['ready'])
        self.assertEqual(run['goal'],goal);self.assertEqual(run['criteria'],criteria)
        self.assertTrue(any(row['id']==failed['id'] for row in run['observations']))
        self.assertEqual(kernel.blocking_evidence(run,'code'),[])
        self.assertEqual(run['source_effect'],'NONE','Declared closure still requires independent publication review')
        self.assertEqual(run['pending']['capability'],'problem.finish')
        self.assertEqual(run['pending']['arguments']['artifact_id'],'code')
        reviewed=service._prepare_review(run,run['pending'])['run']
        call=next(item for item in reviewed['calls'] if item['id']==reviewed['active_call'])
        self.assertEqual(call['role'],'Krytyk kandydata');self.assertEqual(call['purpose'],'REVIEW')
        data=prompt_data(call['prompt'])
        resolution=data['historical_model_test_resolutions'][0]
        self.assertEqual(resolution['observation_ref'],failed['id'])
        self.assertEqual(resolution['authority_effect'],'NONE')
        self.assertEqual(pointer(roots(reviewed),resolution['old_configuration_read']),self.configuration())
        self.assertEqual(pointer(roots(reviewed),resolution['old_result_read']),failed['result'])
        revision=resolution['revision_records'][0]
        history=pointer(roots(reviewed),revision['history_read'])
        self.assertEqual(revision['reason'],history['reason'])
        self.assertEqual(history['prior_rows'][0]['id'],'click')
        self.assertEqual(history['replacement_rows'][0]['description'],row['description'])
        replacement=resolution['replacement_evidence'][0]
        self.assertEqual(replacement['observation_refs'],[passed['id']])
        self.assertEqual(pointer(roots(reviewed),replacement['evidence_reads'][0]),passed)
        statuses=[item['behavior']['status'] for item in data['behavior'] if 'behavior' in item]
        self.assertIn('FAIL',statuses);self.assertIn('PASS',statuses)
        self.assertEqual(data['goal'],goal);self.assertEqual(reviewed['criteria'],criteria)
        self.assertEqual(reviewed['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
