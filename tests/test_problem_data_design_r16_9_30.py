"""Data test-design proposals remain distinct from observed acceptance.

Controlled model choices run through the actual mission, pure tool, agenda,
archive and declared-check owners. This is not live model qualification.
"""
from copy import deepcopy
import json
import unittest

from lion_studio.cognitive_prompt import prompt_data
from lion_studio import problem_kernel as kernel
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as fixtures


class DataDesignTests(unittest.TestCase):
    setUp = fixtures.ProblemLoopTests.setUp
    GOAL = 'Oblicz średnią liczb 5, 9, 16 i zachowaj wynik danych z polem mean. Sprawdź poprawność obliczenia przed zakończeniem.'
    ROLE = 'Projektant sprawdzeń danych'

    def start(self, proposals, *, policy='GOAL_OBLIGATIONS_V1', identifier='data-design'):
        self.models = fixtures.Models(proposals)
        service = ProblemSolving(self.owner, models=self.models, background=False, acceptance_policy=policy)
        run = service.prepare({'id': identifier, 'description': self.GOAL,
            'context': {'instance_ref': 'ui-current', 'project_id': 'project-current',
                        'project_revision': 1, 'selection_semantics': 'POINTED_OBJECT', 'session_id': 'ui-session'},
            'criteria': [], 'budget': {'max_steps': 24}})['run']
        service.start({'id': run['id'], 'expected_digest': run['digest']})
        return service, run['id']

    def grouped_plan(self):
        return fixtures.brief('goal.plan', {'source': None, 'data': [{'artifact_id': 'result',
            'work': [{'description': 'Calculate the requested mean and retain the numeric result'}],
            'evidence': [{'description': 'Compare mean with an independently observed arithmetic result'}]}]})

    def mean(self):
        return fixtures.brief('data.aggregate', {'values': [5, 9, 16], 'operation': 'mean'})

    def result(self, mean=10):
        return fixtures.brief('artifact.propose', {'id': 'result', 'kind': 'DATA_RESULT', 'value': {'mean': mean}})

    def designed_revision(self, run, *, check_path='/result/value/mean', **changes):
        evidence = next(row for row in run['goal_agenda']['obligations'] if row['kind'] == 'EVIDENCE')
        row = {key: deepcopy(evidence[key]) for key in ('id', 'kind', 'artifact_id', 'description')}
        row.update(check={'path': check_path, 'predicate': {'op': 'equals', 'value': 10}}, **changes)
        return fixtures.brief('goal.revise', {'reason': 'Bind actual deterministic arithmetic to the current result',
                                             'obligations': [row]})

    def finish(self, service, identifier):
        for _ in range(80):
            run = service.advance(identifier)['run']
            if run['state'] in kernel.TERMINAL | {'OUTCOME_UNKNOWN'}:
                return run
        self.fail('Finite controlled data workflow did not settle')

    def test_designer_binds_exact_existing_evidence_then_owner_executes_actual_check(self):
        captured = {}

        def design(run):
            captured['candidate'] = deepcopy(run['artifacts']['result'])
            captured['before_observations'] = deepcopy(run['observations'])
            evidence = next(row for row in run['goal_agenda']['obligations'] if row['kind'] == 'EVIDENCE')
            captured['evidence_id'] = evidence['id']
            captured['original_evidence'] = deepcopy(evidence)
            captured['proposal'] = self.designed_revision(run)
            return captured['proposal']

        service, identifier = self.start([self.grouped_plan(), self.mean(), self.result(), design])
        for _ in range(7):
            run = service.advance(identifier)['run']
        self.assertEqual(run['pending']['capability'], 'goal.revise')
        self.assertEqual(self.models.calls[-1]['role'], self.ROLE)
        self.assertEqual(run['artifacts']['result'], captured['candidate'])
        self.assertFalse(run['goal_agenda_view']['declared_outcome_verified'])
        self.assertFalse(any(row['operation']['capability'] == 'evidence.check' for row in run['observations']))
        call = run['calls'][-1]
        archive = self.owner.registry.get(call['archive_ref'])['artifact']['payload']
        self.assertEqual(archive['role'], self.ROLE)
        self.assertEqual(archive['purpose'], 'REASON')
        self.assertEqual(json.loads(archive['result']['answer']), captured['proposal'])
        data = prompt_data(archive['prompt'])
        self.assertEqual(data['data_verification_focus'], {'artifact_id': 'result',
                         'obligation_ids': [captured['evidence_id']]})
        self.assertEqual(set(data['allowed_action_ids']), {'goal.revise', 'artifact.read', 'context.read', 'problem.defer'})
        arithmetic = next(row for row in data['deterministic_observations'] if row['capability'] == 'data.aggregate')
        self.assertEqual(arithmetic['epistemic_class'], 'OBS')
        self.assertEqual(arithmetic['result']['value'], 10)
        self.assertEqual(arithmetic['result']['input_digest'], digest([5, 9, 16]))
        self.assertNotIn('artifact.propose', data['allowed_action_ids'])
        self.assertNotIn('data.aggregate', data['allowed_action_ids'])

        run = self.finish(service, identifier)
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertEqual(run['source_effect'], 'NONE')
        self.assertTrue(run['declared_outcome_verified'])
        self.assertFalse(run['goal_verified'], 'No frozen operator predicate was supplied')
        self.assertEqual(run['artifacts']['result'], captured['candidate'])
        self.assertEqual(len(self.models.calls), 4)
        checks = [row for row in run['observations'] if row['operation']['capability'] == 'evidence.check']
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]['result']['status'], 'PASS')
        self.assertEqual(checks[0]['observer'], 'deterministic:evidence.check')
        self.assertEqual(checks[0]['operation']['origin'], 'BOUND_DECLARED_EVIDENCE_PROTOCOL')
        self.assertEqual(checks[0]['operation']['arguments']['checks'][0]['predicate'], {'op': 'equals', 'value': 10})
        self.assertEqual(checks[0]['epistemic_class'], 'OBS')
        self.assertTrue(run['goal_agenda']['revision_history'])
        self.assertEqual(run['artifact_versions'] if 'artifact_versions' in run else [], [])

    def test_contradicted_candidate_can_be_deferred_without_inventing_acceptance_or_mutating_value(self):
        captured = {}

        def contradict(run):
            captured['candidate'] = deepcopy(run['artifacts']['result'])
            return fixtures.brief('problem.defer', {'reason': 'The retained mean contradicts actual deterministic arithmetic',
                'missing': {'artifact_id': 'result', 'observed_mean': 10, 'candidate_mean': 10.666666666666666}})

        service, identifier = self.start([self.grouped_plan(), self.mean(), self.result(10.666666666666666), contradict])
        run = self.finish(service, identifier)
        self.assertEqual(run['state'], 'DEFERRED')
        self.assertEqual(run['source_effect'], 'NONE')
        self.assertEqual(run['artifacts']['result'], captured['candidate'])
        self.assertEqual(run['artifacts']['result']['value']['mean'], 10.666666666666666)
        self.assertFalse(run.get('declared_outcome_verified', False))
        self.assertFalse(any(row['operation']['capability'] == 'evidence.check' for row in run['observations']))
        self.assertEqual(self.models.calls[-1]['role'], self.ROLE)
        archive = self.owner.registry.get(run['calls'][-1]['archive_ref'])['artifact']['payload']
        data = prompt_data(archive['prompt'])
        self.assertEqual(data['deterministic_observations'][0]['result']['value'], 10)
        self.assertIn('contradicts', run['defer']['reason'])
        self.assertEqual(len(self.models.calls), 4)

    def test_existing_flat_bound_evidence_keeps_automatic_check_without_new_designer(self):
        plan = fixtures.brief('goal.plan', {'obligations': [
            {'id': 'build', 'kind': 'IMPLEMENTATION', 'artifact_id': 'result', 'description': 'Retain the mean'},
            {'id': 'proof', 'kind': 'EVIDENCE', 'artifact_id': 'result', 'description': 'Observe the exact mean',
             'depends_on': ['build'], 'check': {'path': '/result/value/mean', 'predicate': {'op': 'equals', 'value': 10}}}]})
        service, identifier = self.start([plan, self.mean(), self.result()])
        run = self.finish(service, identifier)
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertTrue(run['declared_outcome_verified'])
        self.assertEqual(len(self.models.calls), 3)
        self.assertFalse(any(call['role'] == self.ROLE for call in self.models.calls))
        self.assertNotIn('data_verification_design_attempts', run)

    def test_legacy_proposal_policy_does_not_activate_the_new_design_role(self):
        service, identifier = self.start([self.result(), fixtures.brief('problem.finish',
            {'artifact_id': 'result', 'summary': 'Retained controlled legacy proposal'})], policy='LEGACY_PROPOSAL_V1')
        run = self.finish(service, identifier)
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertFalse(run['goal_verified'])
        self.assertEqual(run['source_effect'], 'NONE')
        self.assertFalse(any(call['role'] == self.ROLE for call in self.models.calls))

    def test_raw_provider_cannot_mutate_data_from_designer_role_and_valid_revision_recovers(self):
        forbidden = self.result(999)
        service, identifier = self.start([self.grouped_plan(), self.mean(), self.result(),
                                          forbidden, self.designed_revision])
        for _ in range(7):
            run = service.advance(identifier)['run']
        self.assertEqual(run['state'], 'REASONING')
        self.assertEqual(run['step'], 4)
        self.assertEqual(run['stalls'], 1)
        self.assertIsNone(run['pending'])
        self.assertEqual(run['artifacts']['result']['value'], {'mean': 10})
        self.assertEqual(run.get('artifact_versions', []), [])
        rejection = run['observations'][-1]['result']
        self.assertEqual(rejection['status'], 'REJECTED_PROPOSAL')
        self.assertIn('PROBLEM_DATA_DESIGN_OPERATION_BLOCKED: artifact.propose', rejection['reason'])
        archived = self.owner.registry.get(run['calls'][-1]['archive_ref'])['artifact']['payload']
        self.assertEqual(archived['role'], self.ROLE)
        self.assertEqual(json.loads(archived['result']['answer']), forbidden)
        self.assertEqual(archived['data_design_contract']['authority_effect'], 'NONE')
        self.assertNotIn('artifact.propose', archived['data_design_contract']['allowed_capabilities'])
        self.assertEqual(archived['data_design_rejection']['reason'], rejection['reason'])
        run = self.finish(service, identifier)
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertTrue(run['declared_outcome_verified'])
        self.assertEqual(run['artifacts']['result']['value'], {'mean': 10})
        self.assertEqual(run['source_effect'], 'NONE')
        self.assertEqual(len(self.models.calls), 5)
        self.assertEqual(sum(call['role'] == self.ROLE for call in self.models.calls), 2)

    def test_raw_designer_revision_cannot_change_subject_kind_or_expand_obligation_scope(self):
        cases = [
            ('foreign-check', {'check_path': '/another-output/value/mean'}, 'PROBLEM_DATA_DESIGN_CHECK_SUBJECT'),
            ('foreign-artifact', {'artifact_id': 'another-output'}, 'PROBLEM_DATA_DESIGN_EVIDENCE_SCOPE'),
            ('new-implementation', {'id': 'new-build', 'kind': 'IMPLEMENTATION'}, 'PROBLEM_DATA_DESIGN_EVIDENCE_SCOPE'),
            ('new-proof', {'id': 'new-evidence'}, 'PROBLEM_DATA_DESIGN_EVIDENCE_SCOPE'),
            ('extra-field', {'criterion_ids': ['model-invented']}, 'PROBLEM_DATA_DESIGN_EVIDENCE_SCOPE')]
        for label, changes, expected in cases:
            with self.subTest(case=label):
                retained = {}

                def forbidden(run):
                    retained['agenda'] = deepcopy(run['goal_agenda'])
                    retained['proposal'] = self.designed_revision(run, **changes)
                    return retained['proposal']

                service, identifier = self.start([self.grouped_plan(), self.mean(), self.result(), forbidden,
                    fixtures.brief('problem.defer', {'reason': 'The requested design is outside the bound evidence scope',
                                                     'missing': {'scope': label}})], identifier='data-design-' + label)
                run = self.finish(service, identifier)
                self.assertEqual(run['state'], 'DEFERRED')
                self.assertEqual(run['goal_agenda'], retained['agenda'])
                self.assertEqual(run['artifacts']['result']['value'], {'mean': 10})
                self.assertEqual(run.get('artifact_versions', []), [])
                self.assertEqual(run['source_effect'], 'NONE')
                self.assertFalse(run.get('declared_outcome_verified', False))
                self.assertFalse(any(row['operation']['capability'] == 'evidence.check' for row in run['observations']))
                rejection = next(row['result'] for row in run['observations']
                                 if expected in str(row['result'].get('reason', '')))
                self.assertEqual(rejection['status'], 'REJECTED_PROPOSAL')
                archived = self.owner.registry.get(run['calls'][3]['archive_ref'])['artifact']['payload']
                self.assertEqual(json.loads(archived['result']['answer']), retained['proposal'])
                self.assertIn(expected, archived['data_design_rejection']['reason'])
                self.assertEqual(len(self.models.calls), 5)


if __name__ == '__main__':
    unittest.main()
