"""Unavailable owner scope returns to a model without inventing a verdict.

The actual bounded Python parser diagnoses the candidate. Controlled model
choices exercise repair/defer routing; no external execution is claimed.
"""
from copy import deepcopy
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_python_verification as python
from lion_studio import problem_verifiers as verifiers
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_workspace import record_original_delta
from lion_studio.store import digest


class CheckerRecoveryTests(unittest.TestCase):
    PATH='utils/numbers.py'
    ORIGINAL='def double(value):\n    return value + 1\n'
    CANDIDATE='def double(value):\n    return value * 2\n\n__all__ = ["double"]\n'

    def candidate(self):
        fixture=fixtures.ProblemLoopTests('runTest');fixture.setUp();self.addCleanup(fixture.doCleanups)
        path=fixture.root/self.PATH;path.parent.mkdir();path.write_bytes(self.ORIGINAL.encode('utf-8'))
        service=ProblemSolving(fixture.owner,models=fixtures.Models([]),background=False)
        run=service.prepare({'id':'unavailable-checker-recovery',
            'work_dispatch_policy':'COORDINATOR_WORK_V1',
            'description':'Make double(value) return twice its argument and publish the public export __all__ = ["double"]. Preserve that export.',
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','review_provider':'LOCAL','criteria':[]})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        self.assertIsNotNone(kernel.reserve(run,fixtures.brief('source.read',{'path':self.PATH})))
        run=service._operate(run)['run'];original=run['observations'][-1]
        agenda.plan(run,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','description':'Implement double and retain its public __all__ export',
                'artifact_id':'code','paths':[self.PATH]},
            {'id':'proof','kind':'EVIDENCE','description':'Observe the function and required public module export',
                'artifact_id':'code','depends_on':['build']}]})
        self.assertIsNotNone(kernel.reserve(run,fixtures.brief('goal.inspect',{
            'plan_digest':run['goal_agenda']['plan_digest'],'assessment':'Controlled plan assessment; acceptance remains unobserved'})))
        run=service._operate(run)['run']
        service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':self.PATH,
            'old_text':self.ORIGINAL,'new_text':self.CANDIDATE}})
        record_original_delta(run,service.tools.source);service._save(run)
        return fixture,service,run,original

    def test_unsupported_current_candidate_gets_exact_diagnostics_and_bounded_repair_port(self):
        fixture,service,run,original=self.candidate();before=deepcopy(run['artifacts'])
        registered=verifiers.discover(run,service.tools.source,artifact_id='code')
        self.assertFalse(any(row['available_for_current_pins'] for row in registered))
        exact=next(row for row in registered if row['id']==python.POLICY)
        self.assertEqual(exact['availability']['status'],'UNAVAILABLE')
        self.assertIn('PYTHON_FUNCTION_TOP_LEVEL_EFFECT:Assign',exact['availability']['reason'])
        proof=next(row for row in agenda.view(run)['obligations'] if row['id']=='proof')
        self.assertEqual(proof['status'],'UNKNOWN');self.assertNotIn('check',proof)
        call=service._verification_call(deepcopy(run));self.assertIsNotNone(call)
        self.assertEqual(call['role'],'Projektant sprawdzeń')
        self.assertNotIn('admission_failure',call);self.assertLessEqual(len(call['prompt']),30000)
        data=prompt_data(call['prompt'])
        unavailable=next(row for row in data['unavailable_checkers'] if row['id']==python.POLICY)
        self.assertEqual(unavailable['availability'],exact['availability'])
        self.assertEqual(unavailable['candidate_artifact_id'],'code')
        self.assertEqual(unavailable['candidate_changes_digest'],exact['candidate_changes_digest'])
        self.assertIn('source.worker',data['allowed_action_ids'])
        self.assertEqual(data['interfaces']['source.worker']['artifact_id*'],['code'])
        self.assertNotIn('source.check',data['allowed_action_ids']);self.assertNotIn('source.check',data['interfaces'])
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['frozen_criteria'],run['criteria'])
        self.assertEqual(data['candidate_digest'],digest(run['artifacts']['code']))
        self.assertIn('__all__',data['bound_source_assets'][0]['content'])
        self.assertEqual(data['source_workspace']['artifact_id'],'code')
        self.assertTrue(pointer(roots(run),data['source_workspace']['original_delta_read']))
        ref=data['original_source_refs'][0]
        self.assertEqual(pointer(roots(run),ref['read']),original['result'])
        self.assertEqual(pointer(roots(run),ref['worker_context_ref']),self.ORIGINAL)
        self.assertEqual(run['artifacts'],before);self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual(run['authority_effect'],'NONE')
        self.assertFalse(agenda.closure(run)['ready'])
        self.assertEqual((fixture.root/self.PATH).read_text(encoding='utf-8'),self.ORIGINAL)

    def test_model_explicitly_delegates_without_automatic_export_stripping(self):
        _,service,run,original=self.candidate();before=deepcopy(run['artifacts'])
        args={'artifact_id':'code','provider':'LOCAL','completion':'CONTINUE',
            'task':'Inspect an equivalent implementation within the full goal; retain __all__ public export and report any genuine checker boundary.',
            'sources':[{'path':self.PATH,'selection':'CURRENT_FILE'}],
            'context_refs':['/observations/'+original['id']+'/result/content']}
        service.models=fixtures.Models([fixtures.brief('source.worker',args)])
        run=service.advance(run['id'])['run']
        self.assertEqual(service.models.calls[-1]['role'],'Projektant sprawdzeń')
        self.assertEqual(run['pending']['capability'],'source.worker');self.assertEqual(run['pending']['arguments'],args)
        self.assertEqual(run['artifacts'],before)
        self.assertIn('__all__',run['artifacts']['code']['value']['changes'][0]['content'])
        self.assertEqual(run['source_effect'],'NONE');self.assertFalse(agenda.closure(run)['ready'])

    def test_explicit_observed_checker_boundary_can_defer_without_mutating_candidate(self):
        _,service,run,_=self.candidate();before=deepcopy(run['artifacts']);goal=run['goal']
        def defer_observed(state):
            discovery=next(row for row in reversed(state['observations']) if row['operation']['capability']=='verification.discover')
            index=next(index for index,row in enumerate(discovery['result']['providers']) if row['id']==python.POLICY)
            return fixtures.brief('problem.defer',{'reason':'The actual bounded checker cannot observe the required module-level public export',
                'missing':{'checker':python.POLICY,'required_feature':'__all__ public module export',
                    'diagnostic_read':'/observations/'+discovery['id']+'/result/providers/'+str(index)+'/availability'}})
        service.models=fixtures.Models([fixtures.brief('verification.discover',{}),defer_observed])
        for _ in range(4):run=service.advance(run['id'])['run']
        self.assertEqual(run['state'],'DEFERRED')
        diagnostic=pointer(roots(run),run['defer']['missing']['diagnostic_read'])
        self.assertEqual(diagnostic['status'],'UNAVAILABLE')
        self.assertIn('PYTHON_FUNCTION_TOP_LEVEL_EFFECT:Assign',diagnostic['reason'])
        discovery=next(row for row in run['observations'] if row['operation']['capability']=='verification.discover')
        provider=next(row for row in discovery['result']['providers'] if row['id']==python.POLICY)
        expected=next(row for row in verifiers.discover(run,service.tools.source,artifact_id='code') if row['id']==python.POLICY)
        self.assertEqual(provider['candidate_artifact_id'],'code')
        self.assertEqual(provider['candidate_changes_digest'],expected['candidate_changes_digest'])
        self.assertEqual(diagnostic,expected['availability'])
        self.assertEqual(run['artifacts'],before);self.assertEqual(run['goal'],goal)
        self.assertEqual(run['source_effect'],'NONE');self.assertFalse(run['goal_verified'])
        self.assertFalse(any(row['operation']['capability']=='source.check' for row in run['observations']))

    def test_discovery_never_guesses_between_unbound_source_candidates(self):
        _,service,run,_=self.candidate()
        other=deepcopy(run['artifacts']['code']);other['id']='other'
        run['artifacts']['other']=other
        run['candidate_source_bases']['other']=deepcopy(run['candidate_source_bases']['code'])
        run['source_workflow']['artifact_id']=None
        before=deepcopy(run)
        with self.assertRaisesRegex(ValueError,'PROBLEM_VERIFIER_CANDIDATE_AMBIGUOUS'):
            service.tools.run(run,{'capability':'verification.discover','arguments':{}})
        self.assertEqual(run,before)
        run['source_workflow']['artifact_id']='code'
        selected=service.tools.run(run,{'capability':'verification.discover','arguments':{}})
        self.assertEqual(selected['candidate_artifact_id'],'code')
        self.assertEqual(selected['basis'],'CURRENT_SOURCE_CANDIDATE')
        actual=next(row for row in selected['providers'] if row['id']==python.POLICY)
        self.assertEqual(actual['availability']['status'],'UNAVAILABLE')
        self.assertEqual(actual['candidate_artifact_id'],'code')
        run['artifacts']={};run['source_workflow']['artifact_id']=None
        baseline=service.tools.run(run,{'capability':'verification.discover','arguments':{}})
        self.assertIsNone(baseline['candidate_artifact_id'])
        self.assertEqual(baseline['basis'],'PINNED_ORIGINAL_BASELINE;NO_SOURCE_CANDIDATE_EXISTS')
        self.assertEqual(next(row for row in baseline['providers'] if row['id']==python.POLICY)['availability']['status'],'AVAILABLE')
        self.assertEqual(run['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
