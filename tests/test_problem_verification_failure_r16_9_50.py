"""Actual I44 wrong-target regression; controlled choices, real owner checks.

No live model quality claim. No source execution, test waiver or publication.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from lion_studio import problem_agenda as agenda,problem_kernel as kernel
from lion_studio import problem_python_verification as checker
from lion_studio import problem_generation as gen
from lion_studio import problem_work_review as review
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data
from lion_studio.problem_solving import (ProblemSolving,program_input_digest,semantic_projection,
    model_plan_review_required,saas_preflight)
from lion_studio.problem_verification_view import saas_packet,SAAS_INSTRUCTION
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as fixtures
from test_problem_generation_r16_9_50 import approved_work_opinions

FIXTURE=Path(__file__).with_name('fixtures')/'problem_verification_i44.json'


def captured():return json.loads(FIXTURE.read_text(encoding='utf-8'))

def postimages():
    x=captured()['state']
    key=next(k for k,v in x['artifacts'].items() if v['kind']=='SOURCE_CHANGES')
    return {row['path']:row['content'] for row in x['artifacts'][key]['value']['changes']}


def scenario(correct=False):
    cases=[{'id':'proof','args':[2],'predicate':{'op':'equals','value':6}},
        {'id':'proof','args':[2,4],'predicate':{'op':'equals','value':8}},
        {'id':'proof','args':[2],'predicate':{'op':'equals','value':'Scaled=8'}}]
    if correct:cases[-1].update(path='consumer.py',function='format_result')
    return {'path':'api.py','function':'scale','cases':cases}


class MultiTargetTests(unittest.TestCase):
    def run_input(self):
        files=postimages()
        return {'source_baseline':files,'source_pins':[{'path':p,'sha256':sha256(s.encode()).hexdigest()} for p,s in files.items()],
            'candidate_changes':[]}

    def test_actual_wrong_function_fails_and_explicit_consumer_target_observes_all_samples(self):
        run=self.run_input();before=deepcopy(run)
        old=checker.verify(run,scenario());new=checker.verify(run,scenario(True))
        self.assertEqual(old['status'],'FAIL');self.assertEqual([r['observed'] for r in old['cases']],[6,8,6])
        self.assertEqual(new['status'],'PASS');self.assertEqual([r['observed'] for r in new['cases']],[6,8,'Scaled=8'])
        self.assertEqual([r['sample_index'] for r in new['cases']],[0,1,2])
        self.assertEqual([r['case'] for r in new['cases']],['proof']*3)
        self.assertEqual(new['cases'][-1]['path'],'consumer.py')
        self.assertEqual(set(new['postimage_sha256_by_path']),{'api.py','consumer.py'})
        self.assertNotEqual(old['scenario_digest'],new['scenario_digest']);self.assertEqual(run,before)

    def test_secondary_target_requires_the_same_exact_source_basis(self):
        run=self.run_input();run['source_pins'][-1]['sha256']='0'*64
        result=checker.verify(run,scenario(True));self.assertEqual(result['status'],'UNAVAILABLE')
        self.assertIn('SOURCE_BASIS',result['findings'][0])
        run=self.run_input();del run['source_baseline']['consumer.py']
        self.assertEqual(checker.verify(run,scenario(True))['status'],'UNAVAILABLE')

    def test_all_targets_are_validated_before_source_mapping_access(self):
        from lion_studio.problem_python_modules import compile_module
        class Unreadable(dict):
            def __contains__(self,key):raise AssertionError('source map touched before path validation')
            def __getitem__(self,key):raise AssertionError('source map touched before path validation')
        for bad in ('../secret.py','TESTS/FIXTURES/AUTOMATIC_CONTEXT_R16_7_5.HTML','C:/secret.py'):
            with self.subTest(path=bad),self.assertRaisesRegex(ValueError,'SOURCE_PATH'):
                compile_module(Unreadable(),['api.py',bad])

    def test_multiple_targets_share_source_and_execution_budgets(self):
        run=self.run_input()
        with patch.object(checker,'MAX_CALLS',2):
            result=checker.verify(run,scenario(True))
        self.assertEqual(result['status'],'UNAVAILABLE');self.assertIn('BOUND',result['findings'][0])
        with patch.object(checker,'MAX_SOURCE_BYTES',120):
            result=checker.verify(run,scenario(True))
        self.assertEqual(result['status'],'UNAVAILABLE');self.assertIn('SOURCE_BOUND',result['findings'][0])


class VerificationFailureTests(unittest.TestCase):
    setUp=fixtures.ProblemLoopTests.setUp

    def candidate(self):
        old={'api.py':'PUBLIC_TAG = "keep-api-tag"\n\ndef scale(value):\n    return value * 2\n',
            'consumer.py':'from api import scale\n\ndef format_result(value):\n    return f"Scaled={scale(value)}"\n'}
        for name,text in old.items():(self.root/name).write_bytes(text.encode())
        service=ProblemSolving(self.owner,models=fixtures.Models([]),background=False)
        state=service.prepare({'id':'wrong-target-regression','description':captured()['state']['goal'],
            'review_provider':'LOCAL','criteria':[]})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        for name in old:
            op={'capability':'source.read','arguments':{'path':name}}
            kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
        agenda.plan(state,{'obligations':[
            {'id':'api','kind':'IMPLEMENTATION','artifact_id':'code','paths':['api.py'],'description':'Preserve tag; implement scale with factor default 3'},
            {'id':'consumer','kind':'IMPLEMENTATION','artifact_id':'code','paths':['consumer.py'],'description':'Use API with explicit factor 4 and preserve Scaled= prefix'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'code','depends_on':['api','consumer'],
                'description':'Observe scale(2)=6, scale(2,4)=8 and format_result(2)=Scaled=8; preserve tag and API use'}]})
        for name,text in postimages().items():
            service.tools.run(state,{'capability':'source.edit','arguments':{'artifact_id':'code','path':name,'old_text':old[name],'new_text':text}})
        state['coordination_policy']=gen.POLICY;state['planning_review_policy']='MODEL_PLAN_REVIEW_V1'
        state['program']['binding']['criteria_digest']=program_input_digest(state)
        plan=state['goal_agenda']['plan_digest']
        state['model_plan_reviews']={plan:{'plan_digest':plan,'epistemic_class':'INFER',
            'authority_effect':'NONE','execution_effect':'NONE','verdict':'ACCEPT'}}
        for work in state['goal_agenda']['obligations'][:2]:
            kernel.observe(state,{'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':work['id']},
                'work_obligation_digest':digest(work)},{'status':'PROPOSED','needs':[],'changed_paths':work['paths']},
                observer='deterministic:worker_patch_binding')
        approved_work_opinions(state);state['semantic_cloud']=semantic_projection(state);service._save(state)
        self.assertIsNotNone(kernel.reserve(state,fixtures.brief('source.check',{'artifact_id':'code',
            'behavior_provider':checker.POLICY,'configuration':scenario(),'obligation_ids':['proof']})))
        state=service._operate(state)['run']
        failed=next(r for r in reversed(state['observations']) if r['operation']['capability']=='source.check')
        self.assertEqual(failed['result']['status'],'FAIL');self.assertFalse(model_plan_review_required(state))
        return service,state,failed

    def test_current_bound_failure_gets_one_diagnosis_and_does_not_waive_a_result(self):
        service,state,failed=self.candidate();before=deepcopy(state)
        call=service._prepare_call(state);self.assertNotIn('admission_failure',call)
        self.assertEqual(call['role'],'Diagnosta nieudanego sprawdzenia')
        data=prompt_data(call['prompt']);self.assertIn('goal.revise',data['allowed_action_ids'])
        self.assertIn('source.worker',data['allowed_action_ids']);self.assertNotIn('source.check',data['allowed_action_ids'])
        self.assertEqual(data['verification_failure_focus']['observation_refs'],[failed['id']])
        self.assertEqual(data['goal'],before['goal']);self.assertEqual(data['frozen_criteria'],before['criteria'])
        self.assertEqual(state['artifacts'],before['artifacts']);self.assertEqual(state['observations'],before['observations'])
        self.assertEqual(state['source_effect'],'NONE');self.assertFalse(agenda.closure(state)['ready'])
        count=state['model_calls'];state['active_call']=None
        self.assertIsNone(service._verification_call(state,failure_review=True));self.assertEqual(state['model_calls'],count)
        kernel.observe(state,{'capability':'reasoning_result','arguments':{}},{'status':'REJECTED','reason':'A control error is not new input'},observer='deterministic:control')
        self.assertIsNone(service._verification_call(state,failure_review=True))

    def test_stale_tampered_unbound_and_model_failures_do_not_get_classification_authority(self):
        service,original,failed=self.candidate()
        def change_candidate(s):s['artifacts']['code']['value']['changes'][0]['content']+='\n'
        def tamper(s):s['observations'][-1]['result']['status']='PASS'
        def unbind(s):
            row=next(r for r in s['observations'] if r['id']==failed['id'])
            row['operation'].pop('goal_evidence_binding',None)
        for mutate in (change_candidate,tamper,unbind):
            state=deepcopy(original);mutate(state)
            self.assertIsNone(service._verification_call(state,failure_review=True))
        state=deepcopy(original);row=next(r for r in state['observations'] if r['id']==failed['id'])
        row['observer']='model:SAAS';row['epistemic_class']='INFER'
        self.assertIsNone(service._verification_call(state,failure_review=True))

    def test_inflight_diagnosis_refuses_changed_basis_before_reservation(self):
        service,state,_=self.candidate();call=service._verification_call(state,failure_review=True)
        state['artifacts']['code']['value']['changes'][0]['content']+='\n'
        row=deepcopy(state['goal_agenda']['obligations'][-1]);row['description']+=' Correct target.'
        result=service._reserve_reasoning(state,call,json.dumps(fixtures.brief('goal.revise',{
            'reason':'Correct wrong-target assumption','obligations':[row]})))
        self.assertIsNone(result);self.assertIsNone(state['pending'])
        self.assertIn('PROBLEM_VERIFICATION_FAILURE_BASIS_CHANGED',json.dumps(state['observations'][-1]))

    def test_explicit_revision_requires_fresh_critique_and_retains_failed_measurement(self):
        service,state,failed=self.candidate();call=service._verification_call(state,failure_review=True)
        goal=state['goal'];criteria=deepcopy(state['criteria']);row=deepcopy(state['goal_agenda']['obligations'][-1])
        row['description']+=' Each function must be called at its own module/function target; the old third sample called scale incorrectly.'
        answer=json.dumps(fixtures.brief('goal.revise',{'reason':'The third sample called scale rather than format_result; preserve every goal outcome','obligations':[row]}))
        self.assertIsNotNone(service._reserve_reasoning(state,call,answer));state=service._operate(state)['run']
        self.assertTrue(model_plan_review_required(state));self.assertEqual(service._prepare_call(state)['purpose'],'PLAN_REVIEW')
        self.assertEqual(next(r for r in state['observations'] if r['id']==failed['id']),failed)
        self.assertEqual(state['goal'],goal);self.assertEqual(state['criteria'],criteria)
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')
        # Explicit controlled critic verdict exercises the normal owner API.
        plan=state['goal_agenda']['plan_digest'];state['active_call']=None
        self.assertIsNotNone(kernel.reserve(state,fixtures.brief('goal.inspect',{'plan_digest':plan,
            'assessment':'The revised target preserves all original outcomes','verdict':'ACCEPT'})))
        state=service._operate(state)['run'];self.assertFalse(model_plan_review_required(state))
        self.assertIsNotNone(kernel.reserve(state,fixtures.brief('source.check',{'artifact_id':'code',
            'behavior_provider':checker.POLICY,'configuration':scenario(True),'obligation_ids':['proof']})))
        state=service._operate(state)['run']
        passed=next(r for r in reversed(state['observations']) if r['operation']['capability']=='source.check')
        self.assertEqual(passed['result']['status'],'PASS');self.assertEqual(passed['observer'],'deterministic:source.check')
        self.assertTrue(any(r['id']==failed['id'] for r in state['observations']));self.assertEqual(state['source_effect'],'NONE')


class VerificationWireTests(unittest.TestCase):
    def wire(self,packet):
        x=captured();state=x['state'];call=x['verification_calls'][0];value=saas_packet(state,packet)
        prompt,contract=cognitive_prompt(SAAS_INSTRUCTION,value,mission_id=state['program']['mission_id'],
            call_id=call['id'],provider='SAAS',recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(call['role'])[:24],operator_goal=state['goal'])
        return value,saas_preflight(state,{'id':call['id'],'purpose':'REASON','role':call['role'],'prompt':prompt,
            'context_digest':digest({'data':value,'contract':contract})})

    def test_actual_i44_full_verification_intent_fits_unchanged_saas_bound(self):
        old=captured()['verification_calls'][0]['packet'];before=deepcopy(old);new,wire=self.wire(old)
        self.assertLessEqual(wire['characters'],wire['limit']);self.assertEqual(wire['limit'],7000)
        self.assertEqual(wire['api_envelope_validation'],'PASS_PURE_OWNER_INPUT_VALIDATION')
        for key in ('goal','frozen_criteria','input_context','obligations','verification_focus'):
            self.assertEqual(new[key],old[key])
        self.assertEqual([(r['path'],r['content']) for r in new['bound_source_assets']],[(r['path'],r['content']) for r in old['bound_source_assets']])
        self.assertEqual(old,before)
        config=new['registered_checkers'][0]['configuration']['cases*']['items']
        self.assertIn('value*',config['predicate*']);self.assertIn('path',config);self.assertIn('function*',config)

    def test_oversized_explicit_literal_stays_complete_and_is_still_refused(self):
        packet=captured()['verification_calls'][0]['packet']
        packet['latest_tool_result']={'result':{'content':'Full indispensable selected bytes. '*400}}
        new,wire=self.wire(packet)
        self.assertEqual(new['latest_tool_result'],packet['latest_tool_result']);self.assertGreater(wire['characters'],7000)


if __name__=='__main__':unittest.main()
