"""Explicit native-checker programs through real local source/bundle owners."""
from copy import deepcopy
from pathlib import Path
import json
import time
import unittest
from unittest.mock import patch

import test_verification_continuation_r16_9_7 as harness
from test_cad_verification_r16_9_23 import fixture, selection, provider
from lion_studio import development_cad_verification as cad
from lion_studio.development_verification_continuation import prepare, current, control, _projection
from lion_studio.development_worker import intent_digest
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.functional_changes import FunctionalChanges
from lion_studio.store import digest, ConflictError


class CADContinuationTests(unittest.TestCase):
    setUp=harness.SavedCandidateContinuationTests.setUp
    base_setup=harness.SavedCandidateContinuationTests.base_setup
    invoke=harness.SavedCandidateContinuationTests.invoke
    local=harness.SavedCandidateContinuationTests.local
    provider=harness.SavedCandidateContinuationTests.provider
    wait_for=harness.SavedCandidateContinuationTests.wait_for
    finish_jobs=harness.SavedCandidateContinuationTests.finish_jobs
    worker_plan=harness.SavedCandidateContinuationTests.worker_plan
    route_invocations=harness.SavedCandidateContinuationTests.route_invocations
    read_until=harness.SavedCandidateContinuationTests.read_until
    body=harness.SavedCandidateContinuationTests.body
    explicit_start=harness.SavedCandidateContinuationTests.explicit_start

    def parent(self):
        data=fixture()
        for path,text in data['source_baseline'].items():
            target=self.root/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(text.encode())
        scaffold=self.service.prepare({'id':'cad-saved-scaffold','execution_mode':'IMPLEMENT',
            'description':data['description'],'ref':{'kind':'SOURCE_FILE','id':cad.CSS},
            'source_selection':data['source_pins']})['run']
        run=deepcopy(self.service._load(scaffold['id'])['payload']);run['id']='saved-cad-candidate'
        old=json.loads((Path(__file__).parent/'fixtures/verification_wait_r16_9_7.json').read_text())
        plan=deepcopy(old['result']);plan.pop('verification_profile',None)
        plan['worker_tasks'][0]['order']['source_refs']=[cad.CSS]
        plan['worker_tasks'][0].pop('source_requirements',None)
        plan['needs']=data['result']['needs']
        for key in ('plan_codec_policy','plan_codec_contract'):
            run.pop(key,None);run['planning_data'].pop(key,None)
        run.update({key:deepcopy(data[key]) for key in ['source_pins','source_baseline','candidate_changes','plan_requirements','capability_phase_contract']})
        run['result']=plan
        run['review_package']=deepcopy(old['review_package']);run['review_package']['data']['plan_verification']={'obligations':[]}
        run['review_package']['digest']=digest(run['review_package']['data'])
        run['saas_review']={'verdict':'NEEDS_EVIDENCE','summary':'Missing native UI observation','findings':[],'unverified':['Observe the candidate in a browser']}
        run['planning_data'].update(request_id=run['id'],intent_digest=intent_digest(run))
        run['verification_binding_policy']='EXPLICIT_VERIFICATION_BINDINGS_V1'
        run.pop('verification_bindings',None);run.pop('selected_behavior_contract',None)
        projected=_projection(run);run['plan_requirements']=projected['plan_requirements'];run['verification_bindings']=projected['verification_bindings']
        run['program']=self.service.fleet.mission_for(run).register({'id':run['id'],'mission_id':'mission-'+run['id'],'epoch':1,
            'context_digest':digest(self.service.fleet.worker_context(run)),
            'criteria_digest':digest({'captured_candidate':run['candidate_changes'],'plan':run['result']}),
            'reference':run['subject_ref'],'budget':run['budget']})
        run.update(state='NEEDS_VERIFICATION',worker_stage='VERIFICATION_WAIT',reason='FLEET_VERIFICATION_REQUIRED',
            deadline_unix=time.time()-100,tasks={},operator_activation={'program_digest':run['program']['canonical_source_digest']})
        spaces=OperationalSpaces(self.workspace,self.root)
        indexed=spaces.index_sources([cad.CSS])['items'];artifact=indexed[0]['id']
        definition=spaces.save({'kind':'FUNCTIONALITY','name':'Saved CAD candidate','purpose':run['description'],'intent':'CANDIDATE'})['definition']
        scope=spaces.save({'kind':'SCOPE','name':'Pinned CAD stylesheet','functionality_id':definition['id'],'seeds':[artifact],'profile':{'max_depth':0}})['definition']
        snapshot=spaces.capture(scope['id'],snapshot_role='BASELINE')['snapshot']
        bundle=FunctionalChanges(self.workspace,self.root).plan(snapshot['id'],[{'artifact_id':artifact,'content':run['candidate_changes'][0]['content']}],title='Saved CAD proposal')['bundle']
        run.update(change_bundle=bundle,reviewed_bundle_digest=bundle['artifact_digest'])
        self.service.registry.put({'id':run['id'],'identity_ref':'branch-development:'+run['id'],'kind':'BRANCH_DEVELOPMENT_REQUEST','name':'Saved CAD incident','scope':'CANDIDATE','payload':run},0)
        return self.service.get(run['id'])['run']

    def test_new_checker_preparation_is_inert_exact_and_idempotent_then_failure_sends_nothing(self):
        with patch.object(cad,'provider',side_effect=provider):
            parent=self.parent();saved=deepcopy(self.service._load(parent['id']))
            offered=parent['verification_control']['checker_preparation'];self.assertIsNotNone(offered)
            body={**self.body(parent,'verify-cad-once'),'checker_selection':selection(saved['payload'])}
            child=prepare(self.service.fleet,body)['run']
            self.assertEqual(child['state'],'PREPARED');self.assertEqual(child['call_count'],0)
            self.assertEqual(prepare(self.service.fleet,body)['run']['id'],child['id'])
            self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
            self.assertEqual(child['result'],parent['result']);self.assertEqual(child['candidate_changes'],parent['candidate_changes'])
            self.assertEqual(self.service._load(parent['id']),saved)
            observed={'policy':cad.POLICY,'required':True,'status':'FAIL','cases':[{'case':'narrow_layout','status':'FAIL','reason':'dock overflows scene'}],
                'candidate_digest':digest(child['candidate_changes']),'findings':['Dock overflow'],'qualification':'CONTROLLED_OBSERVATION;NOT_NATIVE_TEST'}
            with patch.object(cad,'verify',return_value=observed):result=self.explicit_start(child)
            self.assertEqual(result['state'],'REJECTED',result.get('reason'))
            self.assertEqual(self.owner.count('runtime.conversations.chat'),0);self.assertEqual(self.http_model_calls,[])
            self.assertEqual((self.root/cad.CSS).read_text(),parent['source_baseline'][cad.CSS])
            self.assertEqual(self.service._load(parent['id']),saved)
            repair=self.service.prepare({'id':'cad-repair-proposal','execution_mode':'IMPLEMENT',
                'description':result['description'],'ref':result['reference'],'context':result['context'],
                'source_selection':result['source_pins'],'predecessor_id':result['id'],
                'planning_strategy':'DECOMPOSE_REQUIRED_CONTEXT'})['run']
            failure=repair['planning_data']['predecessor_plan_handoff']['verification_observation']
            self.assertEqual(failure['failed_cases'][0]['case'],'narrow_layout')
            self.assertEqual(failure['candidate_digest'],digest(child['candidate_changes']))
            self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
            self.assertEqual(self.http_model_calls,[])
            self.assertEqual(repair['state'],'PREPARED')
            repeated=self.service.prepare({'id':'cad-repair-duplicate-evidence','execution_mode':'IMPLEMENT',
                'description':result['description'],'ref':result['reference'],'context':result['context'],
                'source_selection':result['source_pins'],'predecessor_id':result['id'],
                'planning_strategy':'DECOMPOSE_REQUIRED_CONTEXT'})['run']
            self.assertEqual(repeated['state'],'DEFERRED')
            self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_checker_selection_is_bound_into_new_program_and_old_child_can_offer_new_proof(self):
        with patch.object(cad,'provider',side_effect=provider):
            parent=self.parent();body={**self.body(parent,'verify-cad-currentness'),'checker_selection':selection(self.service._load(parent['id'])['payload'])}
            child=prepare(self.service.fleet,body)['run'];run=self.service._load(child['id'])['payload']
            current(self.service.fleet,run)
            run['verification_provider_extension']['specification']['width_ratio']=3
            with self.assertRaisesRegex(ConflictError,'PROGRAM_INPUT_CHANGED'):current(self.service.fleet,run)
