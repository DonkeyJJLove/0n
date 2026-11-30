"""An opted-in model plan review precedes construction without proving a goal.

Controlled model responses run through the real mission/agenda/archive owners.
No autonomous model quality or live SaaS availability is claimed by these tests.
"""
from copy import deepcopy
import json
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_tools import action_response_schema
from lion_studio.store import ConflictError


class ModelPlanReviewTests(unittest.TestCase):
    POLICY='MODEL_PLAN_REVIEW_V1'
    ROLE='Recenzent planu'

    def start(self, proposals, *, review=True, policy_value=None, acceptance_policy=None, body_overrides=None):
        fixture=fixtures.ProblemLoopTests('runTest');fixture.setUp();self.addCleanup(fixture.doCleanups)
        models=fixtures.Models(proposals)
        service=ProblemSolving(fixture.owner,models=models,background=False)
        body={'id':'model-plan-review','description':'Create utils/numbers.py with double(value) returning twice its argument.',
              'work_dispatch_policy':'COORDINATOR_WORK_V1',
              'criteria':[],'context':{'instance_ref':'ui-current','project_id':'project-current'},
              'budget':{'max_steps':24}}
        body.update(deepcopy(body_overrides or {}))
        if review:body['planning_review_policy']=self.POLICY if policy_value is None else policy_value
        if acceptance_policy is not None:body['acceptance_policy']=acceptance_policy
        state=service.prepare(body)['run']
        service.start({'id':state['id'],'expected_digest':state['digest']})
        return fixture,service,models,state['id']

    def data_plan(self):
        return fixtures.brief('goal.plan',{'source':None,'data':[{'artifact_id':'planned-file',
            'work':[{'description':'Create utils/numbers.py with double(value)'}],
            'evidence':[{'description':'Observe the requested public function after construction'}]}]})

    def inspect(self, run):
        return {'verdict':'ACCEPT',
            'assessment':'The plan matches the complete goal; execution and independent evidence are still required.'}

    def correct(self, run):
        changes=[]
        for index,row in enumerate(run['goal_agenda']['obligations']):
            fields=({'paths':['utils/numbers.py']} if row['kind']=='IMPLEMENTATION' else
                {'description':'Observe double(value) after the source candidate is constructed'})
            changes.append({'row':'r'+str(index),'set':fields})
        return {'reason':'A requested physical source file was misrepresented as a non-file DATA result',
            'changes':changes}

    def until(self, service, identifier, predicate, *, limit=30):
        for _ in range(limit):
            run=service.advance(identifier)['run']
            if predicate(run):return run
            if run['state'] in kernel.TERMINAL|{'OUTCOME_UNKNOWN'}:
                self.fail('Mission stopped before the expected observation: '+str(run.get('defer') or run.get('reason')))
        self.fail('Finite controlled mission did not reach the expected observation')

    def inspected(self, run):
        return any(row['operation']['capability']=='goal.inspect' and row['result'].get('status')=='MODEL_ASSESSMENT_RETAINED'
                   for row in run['observations'])

    def test_bad_data_representation_is_revised_by_model_before_any_worker_can_run(self):
        order=fixtures.brief('source.worker',{'artifact_id':'planned-file','provider':'LOCAL','completion':'CONTINUE',
            'task':'Create the requested double(value) function.',
            'sources':[{'path':'utils/numbers.py','selection':'CURRENT_FILE'}]})
        fixture,service,models,identifier=self.start([self.data_plan(),
            {'verdict':'REVISE','assessment':'The requested file is SOURCE, not a non-file DATA result.'},
            self.correct,self.inspect,order])
        run=self.until(service,identifier,lambda run:run.get('pending',{}).get('capability')=='source.worker' if run.get('pending') else False)
        self.assertEqual([call['role'] for call in models.calls][1:4],[self.ROLE,'Projektant korekty planu',self.ROLE])
        self.assertFalse(any(call['purpose']=='SOURCE_WORKER' for call in models.calls),'Worker construction must follow inspection, not merely a revised plan')
        self.assertTrue(self.inspected(run))
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(run['source_effect'],'NONE')
        self.assertFalse((fixture.root/'utils/numbers.py').exists())
        self.assertEqual(run['goal_agenda']['revision'],2)
        self.assertTrue(run['goal_agenda']['revision_history'])
        self.assertEqual(len(run['goal_agenda']['obligations']),2)
        self.assertEqual({row['artifact_id'] for row in run['goal_agenda']['obligations']},{'planned-file'})
        self.assertFalse(run['goal_agenda_view']['declared_outcome_verified'])
        review_call=models.calls[1]
        data=prompt_data(review_call['prompt'])
        self.assertEqual(review_call['purpose'],'PLAN_REVIEW')
        self.assertNotIn('decision_port',data)
        self.assertNotIn('interfaces',data)
        self.assertEqual(set(data),{'goal','frozen_criteria','derived_plan','input_context'})

    def test_consistent_inspection_is_infer_only_and_never_construction_or_acceptance(self):
        fixture,service,models,identifier=self.start([self.data_plan(),self.inspect])
        run=self.until(service,identifier,self.inspected)
        observation=next(row for row in run['observations'] if row['operation']['capability']=='goal.inspect')
        self.assertEqual(observation['epistemic_class'],'INFER')
        self.assertEqual(observation['result']['status'],'MODEL_ASSESSMENT_RETAINED')
        self.assertEqual(observation['result']['authority_effect'],'NONE')
        self.assertEqual(observation['result']['execution_effect'],'NONE')
        self.assertIn('PREREQUISITE_ONLY;NOT_EVIDENCE_OR_GOAL_PROGRESS',observation['result']['control_progress'])
        self.assertTrue(observation['result']['control_progress_applied'])
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(run['source_effect'],'NONE')
        self.assertFalse(run['goal_verified'])
        self.assertFalse(run['goal_agenda_view']['declared_outcome_verified'])
        self.assertEqual(run['state'],'REASONING')
        self.assertEqual(len(models.calls),2)
        self.assertEqual(run['step'],2,'Plan and inspection both consume normal global actions')
        self.assertEqual(run['model_calls'],2)
        self.assertEqual(run['model_plan_review_attempts'],1)
        self.assertEqual(run['budget']['max_steps'],24)
        self.assertFalse(any(row['epistemic_class'] in {'OBS','ANCH'} for row in run['observations']))
        self.assertEqual(models.calls[-1]['role'],self.ROLE)
        current=run['goal_agenda']['plan_digest']
        self.assertIn(current,run['model_plan_reviews'])
        archived=fixture.owner.registry.get(run['calls'][-1]['archive_ref'])['artifact']['payload']
        self.assertEqual(json.loads(archived['result']['answer'])['verdict'],'ACCEPT')
        self.assertEqual(archived['role'],self.ROLE)

    def test_raw_out_of_role_artifact_proposal_is_rejected_then_inspection_can_recover(self):
        forbidden=fixtures.brief('artifact.propose',{'id':'planned-file','kind':'REPORT','value':{'pretend':'done'}})
        fixture,service,models,identifier=self.start([self.data_plan(),forbidden,self.inspect])
        run=self.until(service,identifier,lambda run:any('PORT_' in str(row['result'].get('reason',''))
                                                        and row['result'].get('status')=='REJECTED_PROPOSAL' for row in run['observations']))
        rejected=next(row['result'] for row in run['observations'] if 'PORT_' in str(row['result'].get('reason','')))
        self.assertIn('plan_assessment',rejected['reason'])
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual(run['step'],2)
        self.assertIsNone(run['pending'])
        archive=fixture.owner.registry.get(run['calls'][-1]['archive_ref'])['artifact']['payload']
        self.assertEqual(json.loads(archive['result']['answer']),forbidden)
        run=self.until(service,identifier,self.inspected)
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(len(models.calls),3)
        self.assertEqual(run['budget']['max_steps'],24)

    def test_inspect_requires_the_exact_current_plan_digest(self):
        _,service,_,identifier=self.start([self.data_plan()])
        service.advance(identifier);run=service.advance(identifier)['run']
        before=deepcopy(run)
        with self.assertRaisesRegex(ValueError,'PLAN.*(DIGEST|CHANGED|STALE)'):
            service.tools.run(run,{'capability':'goal.inspect','arguments':{'plan_digest':'0'*64,'assessment':'Mistaken old plan'}})
        self.assertEqual(run,before)

    def test_changed_plan_while_review_is_in_flight_cannot_be_inspected_as_old_basis(self):
        holder={}
        def stale(run):
            old=run['goal_agenda']['plan_digest']
            service=holder['service']
            latest=deepcopy(service._load(run['id'])['payload'])
            changed=deepcopy(latest['goal_agenda']['obligations'][0]);changed['description']='A corrected model interpretation for the same frozen goal'
            agenda.revise(latest,{'reason':'Controlled concurrent plan revision','obligations':[changed]})
            service._save(latest)
            return fixtures.brief('goal.inspect',{'plan_digest':old,'assessment':'An assessment of the superseded plan'})
        _,service,models,identifier=self.start([self.data_plan(),stale]);holder['service']=service
        run=self.until(service,identifier,lambda run:any('PLAN_REVIEW' in str(row['result'].get('reason',''))
                                                        and row['result'].get('status')=='REJECTED_PROPOSAL' for row in run['observations']))
        self.assertEqual(run['goal_agenda']['revision'],2)
        self.assertFalse(self.inspected(run))
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual(len(models.calls),2)

    def test_default_api_policy_does_not_insert_a_plan_reviewer(self):
        proposal=fixtures.brief('artifact.propose',{'id':'planned-file','kind':'REPORT','value':{'description':'retained'}})
        _,service,models,identifier=self.start([self.data_plan(),proposal],review=False)
        run=self.until(service,identifier,lambda run:'planned-file' in run['artifacts'])
        self.assertFalse(any(call['role']==self.ROLE for call in models.calls))
        self.assertFalse(self.inspected(run))
        self.assertEqual(run['source_effect'],'NONE')

    def test_old_inspection_does_not_authorize_a_later_model_plan_revision(self):
        _,service,models,identifier=self.start([self.data_plan(),self.inspect,self.inspect])
        run=self.until(service,identifier,self.inspected)
        old_digest=run['goal_agenda']['plan_digest']
        latest=deepcopy(service._load(identifier)['payload'])
        changed=deepcopy(latest['goal_agenda']['obligations'][0]);changed['description']='A more precise interpretation of the same requested output'
        agenda.revise(latest,{'reason':'Controlled later model interpretation change','obligations':[changed]})
        service._save(latest)
        current=latest['goal_agenda']['plan_digest']
        self.assertNotEqual(old_digest,current)
        self.assertIn(old_digest,latest['model_plan_reviews'])
        self.assertNotIn(current,latest['model_plan_reviews'])
        run=self.until(service,identifier,lambda run:current in run.get('model_plan_reviews',{}))
        self.assertEqual(models.calls[-1]['role'],self.ROLE)
        self.assertEqual(len(models.calls),3)
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(run['source_effect'],'NONE')
        self.assertFalse(run['goal_agenda_view']['declared_outcome_verified'])

    def test_global_step_budget_stops_unfinished_review_without_falling_through_to_construction(self):
        reads=[{'read':{'pointer':'/operator_context/material_inputs','offset':index,'limit':1}}
               for index in range(3)]
        _,service,models,identifier=self.start([self.data_plan(),*reads],body_overrides={
            'context':{'material_inputs':['alpha','beta','gamma','delta']},'budget':{'max_steps':4}})
        run=self.until(service,identifier,lambda run:run['state']=='DEFERRED')
        self.assertIn('STEP_BUDGET_EXHAUSTED',str(run.get('defer')))
        self.assertNotIn('PLAN_REVIEW_BUDGET_EXHAUSTED',str(run.get('defer')))
        self.assertEqual(sum(call['role']==self.ROLE for call in models.calls),3)
        self.assertEqual(len(models.calls),4)
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(run['source_effect'],'NONE')
        self.assertIsNone(run['pending'])
        self.assertEqual(run['budget']['max_steps'],4)

    def test_four_useful_acquisitions_on_one_plan_can_precede_inspection(self):
        reads=[{'read':{'pointer':'/operator_context/material_inputs','offset':index,'limit':1}}
               for index in range(4)]
        _,service,models,identifier=self.start([self.data_plan(),*reads,self.inspect],body_overrides={
            'context':{'material_inputs':['alpha','beta','gamma','delta']}})
        run=self.until(service,identifier,self.inspected)
        current=run['goal_agenda']['plan_digest']
        self.assertEqual(len(models.calls),6)
        self.assertEqual(run['step'],6)
        self.assertEqual(run['model_plan_review_attempts'],5)
        self.assertEqual(run['model_plan_review_attempts_by_plan'],{current:5})
        self.assertEqual(run['budget']['max_steps'],24)
        acquisitions=[row for row in run['observations'] if row['operation']['capability']=='context.read']
        self.assertEqual(len(acquisitions),4)
        self.assertTrue(all(row['knowledge_acquisition']['new_units']>0 for row in acquisitions))
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(run['source_effect'],'NONE')

    def test_32_long_obligations_have_bounded_review_projection_with_exact_full_refs(self):
        description='Derived work or evidence meaning: '+'ż'*1100
        rows=[]
        for index in range(16):
            rows.extend([{'id':'work'+str(index),'kind':'IMPLEMENTATION','artifact_id':'output'+str(index),
                          'description':description},
                         {'id':'proof'+str(index),'kind':'EVIDENCE','artifact_id':'output'+str(index),
                          'description':description,'depends_on':['work'+str(index)]}])
        goal='Preserve all requested independent results and their required observations. '+('Full operator scope. '*170)
        criteria=[{'id':'frozen','description':'An unabridged frozen operator condition: '+'q'*900,
                   'check':{'path':'/output0/value/n','predicate':{'op':'equals','value':1}}}]
        # Seed the actual agenda owner directly: the case measures its review
        # projection, not whether a finite model reply can emit 32 long rows.
        _,service,models,identifier=self.start([self.inspect],body_overrides={'description':goal,'criteria':criteria})
        state=deepcopy(service._load(identifier)['payload'])
        agenda.plan(state,{'obligations':rows});service._save(state)
        run=self.until(service,identifier,lambda run:bool(models.calls) and models.calls[-1]['role']==self.ROLE)
        call=models.calls[-1];data=prompt_data(call['prompt'])
        self.assertLess(len(call['prompt']),30000)
        self.assertEqual(data['goal'],goal)
        self.assertEqual(data['frozen_criteria'],criteria)
        table=data['derived_plan'];index=[dict(zip(table['columns'],row)) for row in table['rows']]
        self.assertEqual(len(index),32)
        self.assertEqual(set(call['plan_review_contract']['focus']['obligation_ids']),{row['id'] for row in rows})
        for row in index:
            actual=pointer(roots(run),row['read'])
            self.assertEqual(actual['description'],description)
            self.assertEqual(pointer(roots(run),row['description']['read']),description)
        self.assertEqual(call['purpose'],'PLAN_REVIEW')
        self.assertNotIn('operation_subjects',data)
        self.assertNotIn('interfaces',data)
        self.assertEqual(run['artifacts'],{})
        self.assertFalse(run['goal_agenda_view']['declared_outcome_verified'])

    def test_four_legitimate_revisions_can_be_inspected_within_the_same_global_budget(self):
        def revise(label):
            def proposal(run):
                return {'reason':'Clarify the derived work description: '+label,'changes':[{'row':'r0','set':{
                    'description':'A corrected interpretation of the same requested source result: '+label}}]}
            return proposal
        proposals=[self.data_plan()]
        for label in ['A','B','C','D']:
            proposals.extend([{'verdict':'REVISE','assessment':'Clarify the derived work meaning '+label},revise(label)])
        proposals.append(self.inspect)
        _,service,models,identifier=self.start(proposals)
        run=self.until(service,identifier,lambda run:run.get('model_plan_reviews',{}).get(
            run.get('goal_agenda',{}).get('plan_digest'),{}).get('verdict')=='ACCEPT',limit=50)
        self.assertEqual(run['state'],'REASONING')
        self.assertEqual(len(models.calls),10)
        self.assertEqual(run['step'],10)
        self.assertEqual(run['model_calls'],10)
        self.assertEqual(run['budget']['max_steps'],24)
        self.assertEqual(run['model_plan_review_attempts'],9)
        self.assertEqual(len(run['model_plan_review_attempts_by_plan']),5)
        self.assertEqual(set(run['model_plan_review_attempts_by_plan'].values()),{1,2})
        self.assertEqual(len(run['model_plan_review_control_progress']),5)
        self.assertEqual(run['artifacts'],{})
        self.assertEqual(run['source_effect'],'NONE')
        self.assertFalse(run['goal_agenda_view']['declared_outcome_verified'])

    def test_repeating_an_inspection_on_the_same_plan_does_not_reset_stagnation_again(self):
        _,service,_,identifier=self.start([self.data_plan(),self.inspect])
        run=self.until(service,identifier,self.inspected)
        state=deepcopy(service._load(identifier)['payload'])
        plan_digest=state['goal_agenda']['plan_digest']
        progress=deepcopy(state['model_plan_review_control_progress'])
        self.assertEqual(progress,[plan_digest])
        state['stalls']=1
        # A differently worded assessment is a distinct proposal, but the
        # exact already-inspected plan is not a new control prerequisite.
        proposal=fixtures.brief('goal.inspect',{'plan_digest':plan_digest,
            'assessment':'A second assessment of the same exact plan; no new evidence or construction.'})
        self.assertIsNotNone(kernel.reserve(state,proposal))
        result=service._operate(state)['run']
        observed=result['observations'][-1]
        self.assertEqual(observed['operation']['capability'],'goal.inspect')
        self.assertEqual(observed['epistemic_class'],'INFER')
        self.assertFalse(observed['result']['control_progress_applied'])
        self.assertEqual(result['stalls'],2)
        self.assertEqual(result['model_plan_review_control_progress'],progress)
        self.assertEqual(result['artifacts'],{})
        self.assertEqual(result['source_effect'],'NONE')

    def test_reviewer_cannot_add_new_obligation_ids_outside_its_bound_revision_scope(self):
        forbidden=fixtures.brief('goal.revise',{'reason':'An out-of-scope added obligation',
            'obligations':[{'id':'model-added-work','kind':'IMPLEMENTATION','artifact_id':'planned-file',
                            'paths':['utils/numbers.py'],'description':'Invent additional unbound work'}]})
        _,service,models,identifier=self.start([self.data_plan(),forbidden,self.inspect])
        run=self.until(service,identifier,lambda run:any('PORT_' in str(row['result'].get('reason',''))
                                                        for row in run['observations']))
        self.assertEqual(run['goal_agenda']['revision'],1)
        self.assertNotIn('model-added-work',{row['id'] for row in run['goal_agenda']['obligations']})
        self.assertEqual(run['artifacts'],{})
        run=self.until(service,identifier,self.inspected)
        self.assertEqual(len(models.calls),3)
        self.assertEqual(run['source_effect'],'NONE')

    def test_unknown_review_policy_and_legacy_acceptance_combination_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'PROBLEM_PLANNING_REVIEW_POLICY'):
            self.start([],policy_value='MODEL_PLAN_REVIEW_UNKNOWN')
        with self.assertRaisesRegex(ValueError,'PROBLEM_PLANNING_REVIEW_REQUIRES_GOAL_AGENDA'):
            self.start([],acceptance_policy='LEGACY_PROPOSAL_V1')

    def test_review_policy_is_part_of_the_immutable_program_input_binding(self):
        _,service,_,identifier=self.start([])
        run=deepcopy(service._load(identifier)['payload'])
        run['planning_review_policy']='NONE'
        with self.assertRaisesRegex(ConflictError,'PROBLEM_BOUND_INPUT_CHANGED'):
            service._current(run)


if __name__=='__main__':unittest.main()
