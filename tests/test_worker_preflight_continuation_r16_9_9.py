"""A stopped legacy repair gets a new exact program, without planning replay.

The historical parent is reconstructed under isolated owner identities. Its
captured first candidate crosses a controlled HTTP provider and real journals;
no actual user mission, model or SaaS account is contacted or mutated.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import test_revision_handoff_execution_r16_9_9 as captured_chain
from lion_studio.development_worker import intent_digest
from lion_studio.development_worker_continuation import prepare, tasks_digest
from lion_studio.store import ConflictError, digest


class SavedRevisionPreflightContinuationTests(unittest.TestCase):
    setUp=captured_chain.CapturedRevisionHandoffTests.setUp
    base_setup=captured_chain.CapturedRevisionHandoffTests.base_setup
    invoke=captured_chain.CapturedRevisionHandoffTests.invoke
    local=captured_chain.CapturedRevisionHandoffTests.local
    provider=captured_chain.CapturedRevisionHandoffTests.provider
    start=captured_chain.CapturedRevisionHandoffTests.start
    read_until=captured_chain.CapturedRevisionHandoffTests.read_until
    worker_plan=captured_chain.CapturedRevisionHandoffTests.worker_plan
    route_invocations=captured_chain.CapturedRevisionHandoffTests.route_invocations
    wait_for=captured_chain.CapturedRevisionHandoffTests.wait_for
    finish_jobs=captured_chain.CapturedRevisionHandoffTests.finish_jobs
    configure_summary=captured_chain.CapturedRevisionHandoffTests.configure_summary
    configure_captured_revision=captured_chain.CapturedRevisionHandoffTests.configure_captured_revision

    def stopped_parent(self,identifier='controlled-saved-repair-preflight'):
        prepared,captured,bad,_=self.configure_captured_revision(identifier+'-scaffold')
        run=deepcopy(self.service._load(prepared['id'])['payload'])
        for key in list(run):
            if key.startswith('outline_') or key in {'program','task_outline','revision_source_policy',
                    'revision_source_contract','revision_source_context','plan_instruction_snapshot',
                    'plan_codec_policy','plan_codec_contract'}:
                run.pop(key)
        run.update(id=identifier,description=captured['description'],budget=deepcopy(captured['budget']))
        # This separately registered old-semantics fixture retains the legacy
        # output contract even when its fresh scaffold has a new repair policy.
        from lion_studio.development_worker_frames import contract
        run['worker_output_contract']=contract()
        run['planning_data']['worker_output_contract']=deepcopy(run['worker_output_contract'])
        run['planning_data'].update(request_id=identifier,description=run['description'],intent_digest=intent_digest(run))
        run['planning_data'].pop('revision_source_contract',None)
        run['planning_data'].pop('plan_codec_policy',None)
        run['planning_data'].pop('plan_codec_contract',None)
        run['planning_data']['limits']=deepcopy(run['budget'])
        from lion_studio.development_coordination import prepare_coordination
        run['coordination']=prepare_coordination(self.service,{'id':identifier,'description':run['description'],
            'ref':run['reference']},run['source_pins'],run['planning_data']['source_package'])
        run['planning_data']['coordination']=deepcopy(run['coordination'])
        self.independent_plan['worker_tasks'][0]['order'].update(request_id=identifier,intent_digest=intent_digest(run))
        # Register a separate inert legacy fixture with the complete owned
        # instruction. The canonical broker may reference its exact schema only
        # when every required port field is described in this instruction.
        # This is a separately reconstructed historical R16.9.9 program.
        # Pin its old schema as well as its old instruction and output policy;
        # never attach a fresh source-identity port to historical semantics.
        from lion_studio.development_fleet_routes import ensure_route,receipt
        from lion_studio.development_fleet import plan_schema
        from lion_studio.communication_devices import ref
        route=ensure_route(self.service.devices,run['coordination_profile'],plan_schema(run['coordination_profile']))
        run['route']={key:ref(row) for key,row in route.items()}
        run['route_contract']=receipt(route,run['coordination_profile'])
        instruction=self.service.fleet.plan_instruction(run['coordination_profile'])
        run['plan_instruction_snapshot']={'text':instruction,'sha256':sha256(instruction.encode()).hexdigest(),
            'qualification':'CONTROLLED_LEGACY_FIXTURE_PROGRAM;NOT_THE_INSTALLED_MISSION'}
        run['request_digest']=digest({'controlled_legacy_fixture':identifier,'description':run['description'],
            'source_pins':run['source_pins'],'plan':self.independent_plan})
        run['digest']=digest(run)
        run['program']=self.service.fleet.mission_for(run).register({'id':identifier,'mission_id':'mission-'+identifier,
            'epoch':1,'context_digest':digest(self.service.fleet.worker_context(run)),
            'criteria_digest':digest({'controlled_legacy_fixture':run['request_digest'],'budget':run['budget'],
                'plan_instruction':run['plan_instruction_snapshot']}),
            'reference':run['subject_ref'],'budget':run['budget'],
            'worker_output_policy':run['worker_output_policy'],'worker_output_contract':run['worker_output_contract']})
        self.service.registry.put({'id':identifier,'identity_ref':'branch-development:'+identifier,
            'kind':'BRANCH_DEVELOPMENT_REQUEST','name':'Controlled legacy preflight fixture',
            'scope':'CANDIDATE','payload':run},0)
        self.start(run)
        stopped=self.read_until(identifier,{'NEEDS_SOURCE','WORKER_FAILED','CHANGES_APPLIED','NEEDS_CAPABILITY','REJECTED','OUTCOME_UNKNOWN'})
        self.finish_jobs()
        self.assertEqual(stopped['state'],'NEEDS_SOURCE',stopped.get('reason'))
        self.assertEqual(stopped['candidate_round'],2)
        self.assertEqual(stopped['reason'],'FLEET_REQUIRED_SOURCE_RANGE_UNAVAILABLE')
        self.assertEqual(stopped['tasks']['t1']['state'],'WAITING_INPUT')
        self.assertEqual(stopped['tasks']['t1']['worker_output']['attempts'],[])
        self.assertEqual(stopped['tasks']['t1']['worker_output']['frames'],[])
        self.assertEqual(len(self.repair_model_inputs),1)
        self.assertEqual(len(self.saas_plan_inputs),1)
        self.assertEqual(len(self.review_inputs),1)
        self.assertEqual(stopped['candidate_history'][0]['candidate_changes'][0]['content'],bad)
        self.parent_record=deepcopy(self.service._load(identifier))
        self.captured=captured
        return stopped

    def body(self,parent,identifier='saved-preflight-child'):
        record=self.service._load(parent['id'])
        return {'id':identifier,'parent_id':parent['id'],'expected_parent_revision':record['revision'],
            'expected_parent_digest':record['digest'],'expected_tasks_digest':tasks_digest(record['payload'])}

    def test_exact_stopped_repair_prepares_without_effects_then_finishes_only_unfinished_work(self):
        parent=self.stopped_parent()
        view=parent['worker_control']
        self.assertTrue(view['can_prepare'],view['reason'])
        self.assertEqual(view['continuation_reason'],'VERIFIED_CANDIDATE_PREFLIGHT_HANDOFF')
        self.assertEqual(view['current_attempt_count'],0);self.assertEqual(view['prior_attempt_count'],1)
        self.assertFalse(view['can_readback']);self.assertEqual(view['reason'],parent['reason'])
        old_calls=len(self.http_model_calls);old_plans=len(self.saas_plan_inputs);old_reviews=len(self.review_inputs)
        child=prepare(self.service.fleet,self.body(parent))['run']
        self.assertEqual(len(self.http_model_calls),old_calls)
        self.assertEqual(len(self.saas_plan_inputs),old_plans);self.assertEqual(len(self.review_inputs),old_reviews)
        self.assertEqual(child['revision_source_policy'],'VERIFIED_CANDIDATE_RANGES_V1')
        for key in ('result','task_source_requirements','candidate_history','repair_feedback','source_pins','source_baseline','description'):
            self.assertEqual(child[key],parent[key])
        self.assertEqual(child['tasks']['t1']['state'],'QUEUED');self.assertNotIn('worker_output',child['tasks']['t1'])
        self.assertFalse(child['progress']['activated'])
        self.assertIn('VERIFIED_CANDIDATE_RANGE_CONTEXT',child['program']['canonical_source'])
        self.assertEqual(self.service._load(parent['id']),self.parent_record)
        for key in ('revision_source_policy','revision_source_contract','revision_source_context','worker_revision_preflight'):
            with self.subTest(changed_binding=key):
                changed=deepcopy(child);changed.pop(key)
                with self.assertRaises(ConflictError):self.service._current(changed)
        self.assertEqual(len(self.http_model_calls),old_calls)
        self.start(child)
        result=self.read_until(child['id'],{'CHANGES_APPLIED','NEEDS_SOURCE','WORKER_FAILED','NEEDS_CAPABILITY',
            'NEEDS_VERIFICATION','REJECTED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(self.http_model_calls),old_calls+1)
        self.assertEqual(len(self.saas_plan_inputs),old_plans)
        self.assertEqual(len(self.review_inputs),old_reviews+1)
        self.assertEqual(result['candidate_round'],2)
        self.assertEqual(result['behavior_verification']['status'],'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']),9)
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual(self.service._load(parent['id']),self.parent_record)

    def test_known_capacity_child_preserves_partial_revision_through_new_grandchild(self):
        parent=self.stopped_parent('controlled-grandchild-preflight')
        old_plan_count=len(self.saas_plan_inputs);old_review_count=len(self.review_inputs)
        previous_calls=len(self.http_model_calls)
        rejected=parent['candidate_history'][0]['candidate_changes'][0]['content']
        partial=rejected.replace('import sys','import sys  # bounded accepted repair frame',1)
        self.assertNotEqual(partial,rejected)
        action_inputs=[]
        actions=['MORE','TRUNCATED','TRUNCATED','FINAL']
        from lion_studio.cognitive_prompt import prompt_data
        def controlled_repair(result,body):
            data=prompt_data(body['messages'][-1]['content'])
            self.assertIn('files',data,'No outline inference during continuation')
            action=actions[len(action_inputs)];action_inputs.append(deepcopy(data))
            source=data['files'][0]['content']
            self.assertEqual(source,rejected if action=='MORE' else partial)
            self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
            if action=='TRUNCATED':
                result['choices'][0]['message']['content']=''
                result['choices'][0]['finish_reason']='length'
                result['usage'].update(completion_tokens=body['max_tokens'],total_tokens=1100+body['max_tokens'])
                return
            value={'changes':[{'source_index':0,'old_text':source,
                'new_text':partial if action=='MORE' else self.after}],'more':action=='MORE'}
            result['choices'][0]['message']['content']=json.dumps(value,ensure_ascii=False)
        self.model_response_hook=controlled_repair
        first=prepare(self.service.fleet,self.body(parent,'saved-preflight-capacity-child'))['run']
        self.start(first)
        stopped=self.read_until(first['id'],{'NEEDS_CAPABILITY','NEEDS_SOURCE','WORKER_FAILED','OUTCOME_UNKNOWN','REJECTED'})
        self.assertEqual(stopped['state'],'NEEDS_CAPABILITY',stopped.get('reason'))
        checkpoint=stopped['tasks']['t1']['worker_output']
        self.assertEqual(len(checkpoint['frames']),1);self.assertEqual(len(checkpoint['attempts']),3)
        self.assertEqual([a['outcome']['status'] for a in checkpoint['attempts']],['COMPLETED','TRUNCATED','TRUNCATED'])
        self.assertEqual(len(action_inputs),3)
        self.assertEqual(len(self.saas_plan_inputs),old_plan_count)
        self.assertEqual(len(self.review_inputs),old_review_count)
        first_record=deepcopy(self.service._load(first['id']))
        grandchild=prepare(self.service.fleet,self.body(stopped,'saved-preflight-capacity-grandchild'))['run']
        self.assertEqual(grandchild['revision_source_context'],first['revision_source_context'])
        self.assertEqual(grandchild['task_source_requirements'],parent['task_source_requirements'])
        self.assertEqual(grandchild['tasks']['t1']['worker_carry']['kind'],'PARTIAL')
        self.assertEqual(len(action_inputs),3,'Preparing a successor cannot replay an inference')
        self.start(grandchild)
        result=self.read_until(grandchild['id'],{'CHANGES_APPLIED','NEEDS_SOURCE','WORKER_FAILED','NEEDS_CAPABILITY',
            'NEEDS_VERIFICATION','REJECTED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(action_inputs),4);self.assertEqual(len(self.http_model_calls),previous_calls+4)
        self.assertEqual(len(self.saas_plan_inputs),old_plan_count)
        self.assertEqual(len(self.review_inputs),old_review_count+1)
        self.assertEqual(result['behavior_verification']['status'],'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']),9)
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual(self.service._load(parent['id']),self.parent_record)
        self.assertEqual(self.service._load(first['id']),first_record)

    def test_two_complete_anchor_rejections_are_known_and_new_continuation_is_only_a_preview(self):
        parent=self.stopped_parent('controlled-anchor-rejection-preflight')
        old_plans=len(self.saas_plan_inputs);old_reviews=len(self.review_inputs)
        old_calls=len(self.http_model_calls);worker_inputs=[]
        bad=parent['candidate_history'][0]['candidate_changes'][0]['content']
        missing_anchor='def invented_launcher_stub():\n    return None\n'+('# absent "\\literal"\n'*12)
        self.assertGreater(len(json.dumps(missing_anchor)),100)
        from lion_studio.cognitive_prompt import prompt_data
        def reject_then_correct(result,body):
            data=prompt_data(body['messages'][-1]['content']);worker_inputs.append(deepcopy(data))
            self.assertIn('files',data);self.assertEqual(data['files'][0]['content'],bad)
            self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())
            source=bad if len(worker_inputs)==3 else missing_anchor
            self.assertLessEqual(len(worker_inputs),3,'Only two admitted rejection attempts and one fresh correction')
            value={'changes':[{'source_index':0,'old_text':source,'new_text':self.after}],'more':False}
            result['choices'][0]['message']['content']=json.dumps(value,ensure_ascii=False)
        self.model_response_hook=reject_then_correct
        first=prepare(self.service.fleet,self.body(parent,'saved-anchor-rejection-child'))['run']
        self.assertEqual(first['worker_output_contract']['proposal_repair']['policy'],'KNOWN_ANCHOR_FEEDBACK_V1')
        self.assertIn('KNOWN_ANCHOR_FEEDBACK_CONTRACT',first['program']['canonical_source'])
        self.start(first)
        stopped=self.read_until(first['id'],{'WORKER_FAILED','NEEDS_CAPABILITY','NEEDS_SOURCE','OUTCOME_UNKNOWN','REJECTED'})
        self.finish_jobs()
        self.assertEqual(stopped['state'],'WORKER_FAILED',stopped.get('reason'))
        checkpoint=stopped['tasks']['t1']['worker_output']
        self.assertEqual(checkpoint['state'],'REJECTED');self.assertEqual(checkpoint['frames'],[])
        self.assertEqual(len(checkpoint['attempts']),2)
        for attempt in checkpoint['attempts']:
            self.assertEqual(attempt['state'],'KNOWN_REJECTED')
            self.assertEqual(attempt['outcome']['status'],'COMPLETED')
            self.assertEqual(attempt['outcome']['finish_reason'],'stop')
            self.assertEqual(attempt['failure']['anchor']['status'],'NOT_FOUND')
            rejected=json.loads(attempt['failure']['rejected_final_text'])
            self.assertEqual(rejected['changes'][0]['old_text'],missing_anchor)
        self.assertTrue(stopped['worker_control']['can_prepare'])
        self.assertFalse(stopped['worker_control']['can_readback'])
        self.assertEqual(stopped['worker_control']['tasks'][0]['outcome'],'KNOWN_REJECTED_PROPOSAL')
        self.assertEqual(len(worker_inputs),2);self.assertEqual(len(self.http_model_calls),old_calls+2)
        from lion_studio.development_worker import worker_input_contract
        retry_prompt=self.http_model_calls[old_calls+1]['messages'][-1]['content']
        self.assertLessEqual(len(retry_prompt),worker_input_contract()['revision_prompt_characters'])
        self.assertEqual(worker_inputs[1]['worker_frame']['proposal_feedback']['status'],'NOT_FOUND')
        feedback=worker_inputs[1]['worker_frame']['proposal_feedback']
        self.assertTrue(feedback['old_text_omitted']);self.assertNotIn('old_text',feedback)
        self.assertEqual(feedback['old_text_characters'],len(missing_anchor))
        self.assertEqual(feedback['old_text_sha256'],sha256(missing_anchor.encode()).hexdigest())
        frozen=deepcopy(self.service._load(first['id']))
        successor=prepare(self.service.fleet,self.body(stopped,'saved-known-anchor-successor'))['run']
        self.assertEqual(len(worker_inputs),2,'A known rejection permits a preview, never an automatic inference')
        self.assertFalse(successor['progress']['activated'])
        self.assertEqual(successor['worker_saved_evidence']['t1']['status'],'KNOWN_REJECTED_PROPOSAL')
        self.assertEqual(self.service._load(first['id']),frozen)
        self.start(successor)
        result=self.read_until(successor['id'],{'CHANGES_APPLIED','NEEDS_SOURCE','WORKER_FAILED','NEEDS_CAPABILITY',
            'NEEDS_VERIFICATION','REJECTED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(worker_inputs),3);self.assertEqual(len(self.saas_plan_inputs),old_plans)
        self.assertEqual(len(self.review_inputs),old_reviews+1)
        self.assertEqual(result['behavior_verification']['status'],'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']),9)
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual(self.service._load(first['id']),frozen)
        self.assertEqual(self.service._load(parent['id']),self.parent_record)

    def test_unrelated_source_gap_or_admitted_unknown_attempt_cannot_take_this_continuation(self):
        parent=self.stopped_parent('controlled-refusal-preflight')
        for mutation in ('reason','pending'):
            with self.subTest(mutation=mutation):
                changed=deepcopy(self.parent_record['payload'])
                if mutation=='reason':changed['needs'][0]['reason']='A genuinely absent source range'
                else:changed['tasks']['t1']['worker_output']['attempts']=[{'state':'OUTCOME_UNKNOWN'}]
                self.service.fleet.save(changed)
                view=self.service.get(parent['id'])['run']['worker_control']
                self.assertFalse(view['can_prepare']);self.assertFalse(view['can_readback'])
                with self.assertRaises(ConflictError):prepare(self.service.fleet,self.body(changed,'refused-'+mutation))
                self.service.fleet.save(deepcopy(self.parent_record['payload']))
        self.assertEqual(len(self.repair_model_inputs),1)


if __name__=='__main__':unittest.main()
