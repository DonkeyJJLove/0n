"""R80: exact phase completion is finite control work, never goal evidence.

The incident's valid plan correction inherited two representation failures.
These tests use real agenda/tool/settlement code with controlled plan opinions;
no network, source mutation or behavioral result is fabricated.
"""
from copy import deepcopy
import time
import unittest
from unittest.mock import Mock,patch

from lion_studio import problem_agenda as agenda,problem_kernel as kernel
from lion_studio import problem_generation as generation
from lion_studio import problem_control_progress as control
from lion_studio.problem_solving import ProblemSolving,PLAN_REVIEW_POLICY
from lion_studio.problem_tools import ProblemTools,catalog
from lion_studio.store import digest


class ControlProgressTests(unittest.TestCase):
    def state(self):
        state=kernel.create('private-r80-control','Change the requested panel style',{},catalog())
        state.update(state='REASONING',acceptance_policy=agenda.POLICY,
            planning_review_policy=PLAN_REVIEW_POLICY,coordination_policy=generation.POLICY,
            coordinator='SAAS',reasoning_provider='SAAS',calls=[],model_calls=11,
            source_pins={},deadline_unix=time.time()+300,active_call=None,
            source_workflow={'artifact_id':None},step=17)
        agenda.plan(state,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['panel.css'],
                'description':'Apply the reference style while preserving interactions.'},
            {'id':'check','kind':'EVIDENCE','artifact_id':'implementation','depends_on':['build'],
                'description':'Observe the requested appearance and preserved behavior after the candidate.'}]})
        return state

    def opinion(self,state,verdict='REVISE'):
        pin=state['goal_agenda']['plan_digest']
        state.setdefault('model_plan_reviews',{})[pin]={'plan_digest':pin,'verdict':verdict,
            'assessment':'The reference input must be obtained before constructing the candidate.',
            'epistemic_class':'INFER','authority_effect':'NONE','execution_effect':'NONE'}
        return pin

    def correction(self,state):
        row=deepcopy(state['goal_agenda']['obligations'][0])
        row['description']='Use the actual reference input, then apply its style while preserving interactions.'
        return {'obligations':[row],'reason':'Correct the identified missing-input construction assumption.'}

    def service(self,*,real_handoff=False):
        service=object.__new__(ProblemSolving);service.tools=ProblemTools()
        service._save=lambda state:state;service.view=lambda state:state
        service._event=Mock();service._submit_ready_results=Mock()
        if not real_handoff:service._known_stall_handoff=Mock()
        return service

    def pending(self,state,capability,arguments):
        state['pending']={'id':'private-operation-'+str(state['step']),
            'capability':capability,'arguments':deepcopy(arguments),'role':'Controlled role','focus':'root'}
        state['state']='OPERATING'

    def immutable_goal(self,state):
        return {key:deepcopy(state[key])for key in
            ('goal','criteria','budget','deadline_unix','model_calls','artifacts','source_pins','source_effect','goal_verified','coordinator')}

    def test_initial_assessment_gets_only_one_credit_for_that_plan(self):
        state=self.state();pin=state['goal_agenda']['plan_digest'];before=self.immutable_goal(state)
        self.assertTrue(control.assessment(state,pin,[]))
        self.assertFalse(control.assessment(state,pin,[]))
        state.setdefault('model_plan_reviews',{})[pin]={'assessment':'Different wording'}
        self.assertFalse(control.assessment(state,pin,[]));self.assertEqual(self.immutable_goal(state),before)

    def test_new_exact_work_candidate_obstacle_gets_one_additional_credit(self):
        state=self.state();pin=state['goal_agenda']['plan_digest']
        self.assertTrue(control.assessment(state,pin,[]))
        obstacle={'work_id':'build','work_digest':digest(state['goal_agenda']['obligations'][0]),
            'candidate_digest':digest(None),'worker_attempt':{'status':'NO_CHANGES_PROPOSED','needs':['reference style']}}
        self.assertTrue(control.assessment(state,pin,[obstacle]))
        alias={**obstacle,'call_id':'fresh-receipt','assessment':'Another explanation',
            'worker_attempt':{'status':'NO_CHANGES_PROPOSED','needs':['Same dependency, reworded']},
            'read_coverage':[0,1500]}
        self.assertFalse(control.assessment(state,pin,[alias,deepcopy(alias)]))
        changed={**obstacle,'candidate_digest':digest({'kind':'SOURCE_CHANGES','value':{'changes':[]}})}
        self.assertTrue(control.assessment(state,pin,[changed]))
        self.assertFalse(control.assessment(state,pin,[changed]))
        self.assertEqual(len(state['model_plan_obstacle_control_progress']),2)

    def test_legacy_does_not_receive_new_obstacle_credits(self):
        state=self.state();state.pop('coordination_policy');pin=state['goal_agenda']['plan_digest']
        self.assertTrue(control.assessment(state,pin,[]))
        self.assertFalse(control.assessment(state,pin,[{'work_id':'build','work_digest':'one','candidate_digest':'two'}]))

    def revised(self):
        state=self.state();prior=self.opinion(state)
        result=agenda.revise(state,self.correction(state))
        return state,prior,result

    def test_successful_current_correction_of_exact_negative_opinion_gets_one_credit(self):
        state,prior,result=self.revised();before=self.immutable_goal(state)
        self.assertTrue(control.revision(state,result));self.assertFalse(control.revision(state,result))
        self.assertEqual(state['model_plan_repair_control_progress'],[prior])
        self.assertEqual(self.immutable_goal(state),before)
        self.assertEqual(state['model_plan_reviews'][prior]['verdict'],'REVISE')

    def test_unrelated_stale_rejected_or_unchanged_revision_cannot_buy_credit(self):
        for change in ('status','digest','revision','no_history','same_prior','legacy'):
            with self.subTest(change=change):
                state,prior,result=self.revised()
                if change=='status':result['status']='PLAN_UNCHANGED'
                elif change=='digest':result['plan_digest']='stale'
                elif change=='revision':result['revision']-=1
                elif change=='no_history':state['goal_agenda']['revision_history']=[]
                elif change=='same_prior':state['goal_agenda']['revision_history'][-1]['prior_plan_digest']=state['goal_agenda']['plan_digest']
                else:state.pop('coordination_policy')
                self.assertFalse(control.revision(state,result));self.assertFalse(state.get('model_plan_repair_control_progress'))

    def test_missing_or_nonnegative_or_effect_claiming_opinion_cannot_buy_revision_credit(self):
        for change in ('missing','ACCEPT','wrong_plan','OBS','authority','effect'):
            with self.subTest(change=change):
                state,prior,result=self.revised();opinion=state['model_plan_reviews'][prior]
                if change=='missing':state['model_plan_reviews'].clear()
                elif change=='ACCEPT':opinion['verdict']='ACCEPT'
                elif change=='wrong_plan':opinion['plan_digest']='other'
                elif change=='OBS':opinion['epistemic_class']='OBS'
                elif change=='authority':opinion['authority_effect']='WRITE'
                else:opinion['execution_effect']='WRITE'
                self.assertFalse(control.revision(state,result));self.assertFalse(state.get('model_plan_repair_control_progress'))

    def test_actual_valid_repair_after_two_failures_does_not_handoff_saas_or_claim_evidence(self):
        state=self.state();prior=self.opinion(state);state['stalls']=2
        before=self.immutable_goal(state);evidence=kernel.evidence_digest(state)
        self.pending(state,'goal.revise',self.correction(state));self.service(real_handoff=True)._operate(state)
        self.assertEqual(state['state'],'REASONING');self.assertEqual(state['stalls'],1)
        self.assertEqual(state['reasoning_provider'],'SAAS');self.assertFalse(state.get('cognitive_handoffs'))
        result=state['observations'][-1]['result'];self.assertEqual(result['status'],'PLAN_REVISED')
        self.assertTrue(result['control_progress_applied']);self.assertEqual(state['model_plan_repair_control_progress'],[prior])
        self.assertEqual(state['observations'][-1]['epistemic_class'],'INFER')
        self.assertEqual(kernel.evidence_digest(state),evidence);self.assertEqual(self.immutable_goal(state),before)
        self.assertFalse(agenda.closure(state)['ready'])

    def test_actual_unchanged_or_invalid_repair_does_not_reset_inherited_stalls(self):
        for invalid in (False,True):
            with self.subTest(invalid=invalid):
                state=self.state();self.opinion(state);state['stalls']=2;pin=state['goal_agenda']['plan_digest']
                args={'obligations':[deepcopy(state['goal_agenda']['obligations'][0])],'reason':'Keep identical record.'}
                if invalid:args['obligations'][0]['id']='missing-work'
                self.pending(state,'goal.revise',args);self.service()._operate(state)
                result=state['observations'][-1]['result']
                self.assertFalse(result['control_progress_applied']);self.assertEqual(state['goal_agenda']['plan_digest'],pin)
                self.assertEqual(state['stalls'],3);self.assertEqual(state['state'],'DEFERRED')
                self.assertFalse(state.get('model_plan_repair_control_progress'));self.assertEqual(state['artifacts'],{})

    def test_actual_changed_plan_without_negative_opinion_receives_no_repair_credit(self):
        state=self.state();self.opinion(state,'ACCEPT');state['stalls']=2
        self.pending(state,'goal.revise',self.correction(state));self.service()._operate(state)
        result=state['observations'][-1]['result'];self.assertEqual(result['status'],'PLAN_REVISED')
        self.assertFalse(result['control_progress_applied']);self.assertEqual(state['stalls'],3)
        self.assertEqual(state['state'],'DEFERRED');self.assertEqual(state['source_effect'],'NONE')

    def test_actual_assessment_of_new_obstacle_basis_is_control_only_and_not_repeatable(self):
        state=self.state();pin=state['goal_agenda']['plan_digest'];control.assessment(state,pin,[])
        obstacle={'work_id':'build','work_digest':digest(state['goal_agenda']['obligations'][0]),'candidate_digest':digest(None)}
        evidence=kernel.evidence_digest(state);before=self.immutable_goal(state)
        for expected,wording in ((True,'Input obstacle now assessed.'),(False,'Same obstacle, new wording.')):
            state.update(stalls=2,state='REASONING');state.pop('defer',None);state['step']+=1
            self.pending(state,'goal.inspect',{'plan_digest':pin,'verdict':'REVISE','assessment':wording})
            with patch('lion_studio.problem_plan_review.execution_obstacles',return_value=[{**obstacle,'assessment':wording}]):
                self.service()._operate(state)
            result=state['observations'][-1]['result'];self.assertEqual(result['status'],'MODEL_ASSESSMENT_RETAINED')
            self.assertEqual(result['control_progress_applied'],expected)
            self.assertEqual(state['stalls'],1 if expected else 3)
            self.assertEqual(kernel.evidence_digest(state),evidence);self.assertEqual(self.immutable_goal(state),before)
        self.assertEqual(state['state'],'DEFERRED');self.assertFalse(agenda.closure(state)['ready'])


if __name__=='__main__':unittest.main()
