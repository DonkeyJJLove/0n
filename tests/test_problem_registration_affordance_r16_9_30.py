"""Registration, phase admission and observed availability stay distinct.

Controlled model proposals traverse real mission, catalog, archive and kernel
owners. These tests do not claim live inference or provider availability.
"""
import json
import unittest

import test_problem_loop_r16_9_24 as fixtures
import test_problem_plan_review_r16_9_30 as review
from lion_studio import problem_kernel as kernel
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.problem_solving import saas_preflight


class RegistrationAffordanceTests(unittest.TestCase):
    start=review.ModelPlanReviewTests.start
    until=review.ModelPlanReviewTests.until
    inspect=review.ModelPlanReviewTests.inspect
    POLICY=review.ModelPlanReviewTests.POLICY

    def source_plan(self,run):
        return fixtures.brief('goal.plan',{'source':{
            'work':[{'description':'Create the requested double(value) implementation','paths':['utils/numbers.py']}],
            'evidence':[{'description':'Observe double(value) after the actual source has been constructed'}]},'data':[]})

    def worker(self,run):
        key=next(row['artifact_id'] for row in run['goal_agenda']['obligations'] if row['kind']=='IMPLEMENTATION')
        return fixtures.brief('source.worker',{'artifact_id':key,'provider':'LOCAL','completion':'CONTINUE',
            'task':'Implement double(value) in the requested new source file.',
            'sources':[{'path':'utils/numbers.py','selection':'CURRENT_FILE'}]})

    def test_false_absence_after_full_catalog_is_rejected_and_source_plan_can_continue(self):
        def read_registered_contract(run):
            discovery=next(row for row in run['observations'] if row['operation']['capability']=='capability.discover')
            index=next(index for index,row in enumerate(discovery['result']['capabilities']) if row['id']=='source.worker')
            return fixtures.brief('context.read',{'pointer':'/observations/'+discovery['id']+'/result/capabilities/'+str(index)})
        false_absence=fixtures.brief('problem.defer',{'reason':'The source worker capability is missing',
            'missing':{'capability':'source.worker'}})
        fixture,service,models,identifier=self.start([
            fixtures.brief('capability.discover',{}),read_registered_contract,false_absence,self.source_plan,self.inspect,self.worker])
        run=self.until(service,identifier,lambda row:bool(row.get('pending')) and row['pending']['capability']=='source.worker')
        discovered=next(row for row in run['observations'] if row['operation']['capability']=='capability.discover')
        self.assertGreater(len(json.dumps(discovered['result'])),16000)
        self.assertIn('source.worker',[row['id'] for row in discovered['result']['capabilities']])
        data=prompt_data(models.calls[1]['prompt'])
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['reference_frame']['criteria'],run['criteria'])
        self.assertNotIn('source.worker',data['allowed_action_ids'],'Initial role admission is not global tool absence')
        self.assertIn('goal.plan',data['interfaces'])
        self.assertIn('context.read',data['interfaces'])
        registration=data['capability_registration']
        self.assertEqual(set(registration['registered_ids']),{row['id'] for row in run['catalog']})
        self.assertIn('source.worker',registration['registered_ids'])
        self.assertEqual(registration['current_role_allowed_ids'],data['allowed_action_ids'])
        self.assertEqual(registration['phase'],'INITIAL_PLAN_REQUIRED')
        self.assertEqual(registration['construction']['capability'],'source.worker')
        self.assertEqual(registration['construction']['current_admission'],'PLAN_REQUIRED')
        self.assertTrue(registration['construction']['registered'])
        self.assertTrue(registration['construction']['source_enabled'],'No frozen DATA-only output contract excludes source construction')
        self.assertTrue(registration['construction']['requires'])
        self.assertEqual(registration['construction']['new_file_paths'],'SAFE_RELATIVE_DESTINATIONS_MAY_BE_DECLARED_BEFORE_EXISTING')
        self.assertEqual(registration['qualification'],'REGISTRATION_IS_NOT_ROLE_ADMISSION_OR_AUTHORITY')
        # The indexed large catalog remains complete under its original owner.
        exact='/observations/'+discovered['id']+'/result/capabilities'
        self.assertEqual(pointer(roots(run),exact),run['catalog'])
        actual_read=next(row for row in run['observations'] if row['operation']['capability']=='context.read')
        self.assertEqual(actual_read['result']['value'],next(row for row in run['catalog'] if row['id']=='source.worker'))
        rejected=[row for row in run['observations'] if row['result'].get('status')=='REJECTED_PROPOSAL']
        self.assertEqual(len(rejected),1)
        self.assertIn('PROBLEM_REGISTERED_CAPABILITY_REQUIRES_ADMISSION',rejected[0]['result']['reason'])
        self.assertEqual(run['state'],'OPERATING')
        self.assertTrue(run['goal_agenda']['obligations'])
        self.assertTrue(run['model_plan_reviews'])
        self.assertEqual(run['pending']['arguments']['sources'],[{'path':'utils/numbers.py','selection':'CURRENT_FILE'}])
        self.assertEqual(run['artifacts'],{});self.assertEqual(run['source_effect'],'NONE')
        self.assertFalse((fixture.root/'utils/numbers.py').exists())
        self.assertEqual(run['budget']['max_steps'],24)

    def test_genuine_unknown_catalog_id_can_be_named_as_a_missing_capability(self):
        unknown='unregistered.external.adapter'
        _,service,models,identifier=self.start([
            fixtures.brief('capability.discover',{'id':unknown}),
            fixtures.brief('problem.defer',{'reason':'The requested adapter is absent from the actual catalog',
                'missing':{'capability':unknown}})])
        run=self.until(service,identifier,lambda row:row['state']=='DEFERRED')
        discovery=next(row for row in run['observations'] if row['operation']['capability']=='capability.discover')
        self.assertEqual(discovery['result']['status'],'MISSING_CAPABILITY')
        self.assertEqual(discovery['result']['capabilities'],[])
        self.assertEqual(run['defer']['missing'],{'capability':unknown})
        self.assertEqual(run['artifacts'],{});self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual(len(models.calls),2)

    def test_actual_provider_refusal_is_not_relabelled_as_global_registration(self):
        def unavailable(run):
            return {'status':'REJECTED','reason':'CONTROLLED_LOCAL_PROVIDER_UNAVAILABLE',
                'receipt':{'qualification':'CONTROLLED_PROVIDER_REFUSAL;NOT_LIVE_OBSERVATION'}}
        def defer_observed(run):
            refusal=next(row for row in reversed(run['observations'])
                if row['operation']['capability']=='source.worker' and row['result'].get('status')=='REJECTED')
            return fixtures.brief('problem.defer',{'reason':'The registered worker cannot run against the observed unavailable provider',
                'missing':{'capability':'source.worker','observation_ref':refusal['id']}})
        _,service,models,identifier=self.start([self.source_plan,self.inspect,self.worker,unavailable,defer_observed])
        run=self.until(service,identifier,lambda row:row['state']=='DEFERRED')
        observed=next(row for row in run['observations'] if row['operation']['capability']=='source.worker')
        self.assertEqual(observed['result']['status'],'REJECTED')
        self.assertEqual(run['defer']['missing']['observation_ref'],observed['id'])
        self.assertEqual(run['defer']['missing']['capability'],'source.worker')
        self.assertEqual(run['artifacts'],{});self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual([row['purpose'] for row in models.calls].count('SOURCE_WORKER'),1)

    def test_legacy_api_mission_preserves_existing_defer_semantics(self):
        _,service,models,identifier=self.start([fixtures.brief('problem.defer',{
            'reason':'A legacy caller names a missing boundary','missing':{'capability':'source.worker'}})],review=False)
        run=self.until(service,identifier,lambda row:row['state']=='DEFERRED')
        self.assertEqual(run['defer']['missing'],{'capability':'source.worker'})
        self.assertEqual(len(models.calls),1)
        self.assertEqual(run['source_effect'],'NONE')

    def test_new_policy_saas_projection_is_measured_after_registration_metadata(self):
        criterion={'id':'double-result','description':'The requested source export exists after construction',
            'check':{'path':'/implementation/value/changes/0/content','predicate':{'op':'contains','value':'def double('}}}
        _,service,models,identifier=self.start([],body_overrides={'coordinator':'SAAS','criteria':[criterion]})
        run=service._load(identifier)['payload']
        goal=run['goal'];criteria=run['criteria']
        call=service._prepare_call(run)
        self.assertEqual(models.calls,[],'Preflight does not dispatch a model or network request')
        self.assertNotIn('admission_failure',call)
        self.assertEqual(call['provider'],'SAAS')
        exact=saas_preflight(run,call)
        self.assertLessEqual(exact['characters'],7000)
        self.assertEqual(exact['characters'],run['reasoning_input_projection']['compiled_characters'])
        self.assertEqual(exact['characters'],call['transport_preflight']['characters'])
        self.assertEqual(exact['compiled_sha256'],call['transport_preflight']['compiled_sha256'])
        data=prompt_data(call['prompt'])
        self.assertEqual(data['goal'],goal);self.assertEqual(data['reference_frame']['criteria'],criteria)
        registration=data['capability_registration']
        if 'registered_ids' in registration:
            self.assertIn('source.worker',registration['registered_ids'])
        else:
            self.assertEqual(registration['registered_catalog'],{'capability':'capability.discover','arguments':{}})
            self.assertTrue(registration['construction']['registered'])
            self.assertIn('source.worker',{entry['id'] for entry in run['catalog']})
        self.assertEqual(registration['phase'],'INITIAL_PLAN_REQUIRED')
        self.assertEqual(registration['construction']['current_admission'],'PLAN_REQUIRED')
        self.assertIn('goal.plan',data['interfaces'])
        self.assertEqual(run['source_effect'],'NONE')

    def test_owner_rechecks_registered_absence_on_an_already_reserved_defer(self):
        _,service,models,identifier=self.start([])
        run=service._load(identifier)['payload']
        self.assertIsNotNone(kernel.reserve(run,fixtures.brief('problem.defer',{
            'reason':'A raw caller asserted that an existing worker is absent','missing':{'capability':'source.worker'}})))
        observed=service._operate(run)['run']
        self.assertEqual(observed['state'],'REASONING')
        self.assertEqual(observed['observations'][-1]['result']['status'],'FAILED')
        self.assertIn('PROBLEM_REGISTERED_CAPABILITY_REQUIRES_ADMISSION',observed['observations'][-1]['result']['reason'])
        self.assertIsNone(observed['pending']);self.assertNotIn('defer',observed)
        self.assertEqual(models.calls,[])
        self.assertEqual(observed['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
