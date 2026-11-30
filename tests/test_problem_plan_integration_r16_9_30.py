"""Initial plan carriers through real mission, archive and agenda owners.

Model outputs are controlled proposals. These tests qualify the UI input and
controller contracts, not autonomous model quality or a live SaaS roundtrip.
"""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest

from lion_studio.cognitive_prompt import prompt_data
from lion_studio import problem_agenda, problem_plan
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as f


class InitialPlanIntegrationTests(unittest.TestCase):
    GOAL = 'Chciałbym móc przemieszczać manipulator, zwijać go i rozwijać, chciałbym aby był dwa razy szerszy. '
    PATHS = ['src/lion_studio/web/scene-controls.js', 'src/lion_studio/web/renderer.js']
    UI_CONTEXT = {'instance_ref': 'instance:ui:scene.controls:current', 'project_id': 'current-project',
                  'project_revision': 7, 'selection_semantics': 'POINTED_OBJECT', 'session_id': 'ui-session'}

    def fixture(self):
        fixture = f.ProblemLoopTests('runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        for path in self.PATHS:
            target = fixture.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('export const fixtureControl = true;\n', encoding='utf-8')
        fixture.owner.model = SimpleNamespace(fresh_subject=lambda ref, context: {
            'ref': deepcopy(ref), 'core': {'id': 'ui:scene.controls'}, 'coverage': 'SOURCE_BOUND',
            'context_digest': digest(context), 'sources': [{'path': path} for path in self.PATHS]})
        return fixture

    def start(self, proposals, *, coordinator='LOCAL'):
        fixture = self.fixture()
        models = f.Models(proposals)
        service = ProblemSolving(fixture.owner, models=models, background=False)
        prepared = service.prepare({'id': 'problem-ui-shaped', 'description': self.GOAL,
            'ref': {'kind': 'UI_COMPONENT', 'id': 'ui:scene.controls'}, 'context': deepcopy(self.UI_CONTEXT),
            'criteria': [], 'coordinator': coordinator, 'budget': {'max_steps': 24}})['run']
        self.assertEqual(prepared['context']['operator_context'], self.UI_CONTEXT)
        self.assertNotIn('artifact_id', prepared['context']['operator_context'])
        self.assertNotIn('paths', prepared['context']['operator_context'])
        self.assertEqual(prepared['criteria'], [])
        self.assertEqual(models.calls, [])
        service.start({'id': prepared['id'], 'expected_digest': prepared['digest']})
        return fixture, models, service, prepared['id']

    def packet(self):
        return {'source': {'work': [
            {'description': 'Implement movement and folding of the selected manipulator', 'paths': self.PATHS},
            {'description': 'Make the original manipulator twice as wide', 'paths': [self.PATHS[0]]}],
            'evidence': [{'description': 'Observe moving, folding and unfolding on the candidate'},
                         {'description': 'Observe width relative to the pinned original'}]}, 'data': []}

    def archived_call(self, fixture, run, index=0):
        call = run['calls'][index]
        self.assertIn('archive_ref', call)
        return fixture.owner.registry.get(call['archive_ref'])['artifact']['payload']

    def assert_no_construction(self, fixture, run):
        self.assertEqual(run['artifacts'], {})
        self.assertEqual(run.get('artifact_versions', []), [])
        self.assertEqual(run['source_effect'], 'NONE')
        self.assertFalse(run['goal_verified'])
        self.assertIsNone(run['publication'])
        for path in self.PATHS:
            self.assertEqual((fixture.root / path).read_text(encoding='utf-8'),
                             'export const fixtureControl = true;\n')

    def test_actual_ui_without_output_ids_adopts_linked_plan_and_archives_raw_mapping(self):
        proposal = f.brief('goal.plan', self.packet())
        fixture, models, service, identifier = self.start([proposal])
        reserved = service.advance(identifier)['run']
        self.assertEqual(reserved['state'], 'OPERATING')
        self.assertEqual(reserved['pending']['capability'], 'goal.plan')
        self.assertEqual(reserved['step'], 1)
        self.assert_no_construction(fixture, reserved)

        archived = self.archived_call(fixture, reserved)
        self.assertEqual(json.loads(archived['result']['answer']), proposal)
        carrier = prompt_data(archived['prompt'])
        self.assertEqual(carrier['goal'], self.GOAL)
        self.assertEqual(carrier['initial_plan_binding'], archived['initial_plan_binding'])
        self.assertEqual(carrier['initial_plan_binding']['source_artifact_id'], 'implementation')
        initial_interface = carrier['interfaces']['goal.plan']['oneOf'][0]
        self.assertEqual(set(initial_interface), {'source*', 'data*'})
        self.assertEqual(set(initial_interface['source*']), {'work*', 'evidence*'})
        self.assertEqual(set(initial_interface['source*']['work*']['items']), {'description*', 'paths*'})
        self.assertEqual(set(initial_interface['source*']['evidence*']['items']), {'description*'})
        receipt = archived['plan_compilation']['receipt']
        self.assertEqual(receipt['raw_packet_digest'], digest(self.packet()))
        self.assertEqual(receipt['canonical_arguments_digest'], digest(reserved['pending']['arguments']))
        self.assertEqual(receipt['epistemic_class'], 'INFER')
        self.assertEqual(receipt['authority_effect'], 'NONE')
        self.assertEqual(receipt['execution_effect'], 'NONE')
        self.assertFalse(receipt['goal_verified'])
        canonical = archived['plan_compilation']['canonical_brief']
        self.assertEqual(canonical['operation']['arguments'], reserved['pending']['arguments'])
        self.assertEqual(canonical['core'], proposal['core'])

        run = service.advance(identifier)['run']
        self.assertEqual(run['state'], 'REASONING')
        self.assertEqual(run['observations'][-1]['result']['status'], 'PLAN_RETAINED')
        self.assertEqual(run['observations'][-1]['epistemic_class'], 'INFER')
        rows = run['goal_agenda']['obligations']
        work = [row for row in rows if row['kind'] == 'IMPLEMENTATION']
        evidence = [row for row in rows if row['kind'] == 'EVIDENCE']
        self.assertEqual(len(work), 2)
        self.assertEqual(len(evidence), 2)
        self.assertEqual({row['artifact_id'] for row in rows}, {'implementation'})
        self.assertEqual(len({row['id'] for row in rows}), 4)
        for row in evidence:
            self.assertEqual(row['depends_on'], [item['id'] for item in work])
        self.assertFalse(run['goal_agenda_view']['declared_outcome_verified'])
        self.assert_no_construction(fixture, run)
        self.assertEqual(len(models.calls), 1)

    def test_source_discovery_and_read_can_precede_initial_plan_without_output_effects(self):
        proposals = [f.brief('source.discover', {'path': 'src/lion_studio/web'}),
                     f.brief('source.read', {'path': self.PATHS[0]}),
                     f.brief('goal.plan', self.packet())]
        fixture, models, service, identifier = self.start(proposals)
        for expected in ['source.discover', 'source.read']:
            run = service.advance(identifier)['run']
            self.assertEqual(run['pending']['capability'], expected)
            call = models.calls[-1]
            data = prompt_data(call['prompt'])
            self.assertIn(expected, data['allowed_action_ids'])
            self.assertNotIn('source.worker', data['allowed_action_ids'])
            self.assertNotIn('artifact.propose', data['allowed_action_ids'])
            run = service.advance(identifier)['run']
            self.assertEqual(run['observations'][-1]['operation']['capability'], expected)
            self.assertEqual(run['observations'][-1]['result']['status'], 'OBSERVED')
            self.assertTrue(run['goal_agenda_view']['planning_required'])
            self.assert_no_construction(fixture, run)
        self.assertIn(self.PATHS[0], run['source_pins'])
        run = service.advance(identifier)['run']
        self.assertEqual(run['pending']['capability'], 'goal.plan')
        run = service.advance(identifier)['run']
        self.assertEqual(run['observations'][-1]['result']['status'], 'PLAN_RETAINED')
        self.assertEqual(run['step'], 3)
        self.assertEqual(len(models.calls), 3)
        self.assert_no_construction(fixture, run)

    def test_invalid_group_is_budgeted_rejection_and_next_valid_plan_can_continue(self):
        invalid = self.packet()
        invalid['source']['evidence'][0]['artifact_id'] = 'invented-proof-container'
        proposal = f.brief('goal.plan', invalid)
        fixture, models, service, identifier = self.start([proposal, f.brief('goal.plan', self.packet())])
        run = service.advance(identifier)['run']
        self.assertEqual(run['state'], 'REASONING')
        self.assertEqual(run['step'], 1)
        self.assertEqual(run['stalls'], 1)
        self.assertIsNone(run['pending'])
        self.assertNotIn('goal_agenda', run)
        self.assertEqual(run['observations'][-1]['result']['status'], 'REJECTED_PROPOSAL')
        self.assertIn('PROBLEM_PLAN_EXTRA_FIELDS', run['observations'][-1]['result']['reason'])
        archive = self.archived_call(fixture, run)
        self.assertEqual(json.loads(archive['result']['answer']), proposal)
        self.assertEqual(archive['plan_compilation']['status'], 'REJECTED_PROPOSAL')
        self.assert_no_construction(fixture, run)
        run = service.advance(identifier)['run']
        self.assertEqual(run['pending']['capability'], 'goal.plan')
        run = service.advance(identifier)['run']
        self.assertEqual(run['observations'][-1]['result']['status'], 'PLAN_RETAINED')
        self.assertEqual(run['step'], 2)
        self.assertEqual(len(models.calls), 2)
        self.assert_no_construction(fixture, run)

    def test_valid_flat_plan_keeps_original_identity_without_compilation(self):
        arguments = {'obligations': [
            {'id': 'operator-work', 'kind': 'IMPLEMENTATION', 'artifact_id': 'operator-output',
             'description': 'Implement the selected control', 'paths': self.PATHS},
            {'id': 'operator-proof', 'kind': 'EVIDENCE', 'artifact_id': 'operator-output',
             'description': 'Observe the requested behavior', 'depends_on': ['operator-work']}]}
        proposal = f.brief('goal.plan', arguments)
        fixture, models, service, identifier = self.start([proposal])
        run = service.advance(identifier)['run']
        self.assertEqual(run['pending']['arguments'], arguments)
        archive = self.archived_call(fixture, run)
        self.assertEqual(json.loads(archive['result']['answer']), proposal)
        self.assertNotIn('plan_compilation', archive)
        run = service.advance(identifier)['run']
        self.assertEqual(run['goal_agenda']['obligations'], arguments['obligations'])
        self.assert_no_construction(fixture, run)

    def test_original_separate_proof_container_flat_plan_is_not_silently_relabelled(self):
        arguments = {'obligations': [
            {'id': 'impl_move_fold_unfold', 'kind': 'IMPLEMENTATION', 'artifact_id': 'impl_move_fold_unfold',
             'description': 'Move, fold, unfold and widen the manipulator', 'paths': self.PATHS},
            {'id': 'evidence_move_fold_unfold', 'kind': 'EVIDENCE', 'artifact_id': 'evidence_move_fold_unfold',
             'description': 'Check the manipulator'}]}
        proposal = f.brief('goal.plan', arguments)
        fixture, models, service, identifier = self.start([proposal])
        run = service.advance(identifier)['run']
        self.assertEqual(run['pending']['arguments'], arguments)
        archive = self.archived_call(fixture, run)
        self.assertEqual(json.loads(archive['result']['answer']), proposal)
        self.assertNotIn('plan_compilation', archive)
        run = service.advance(identifier)['run']
        observation = run['observations'][-1]
        self.assertEqual(observation['result']['status'], 'FAILED')
        self.assertIn('PROBLEM_EVIDENCE_ARTIFACT_NOT_PLANNED', observation['result']['reason'])
        event = next(event for event in reversed(run['events']) if event['kind'] == 'OPERATION')
        self.assertEqual(event['reason'], observation['result']['reason'])
        self.assertEqual(event['error_type'], 'ValueError')
        self.assertTrue(run['goal_agenda_view']['planning_required'])
        self.assert_no_construction(fixture, run)

    def test_source_and_independent_data_outputs_keep_separate_evidence_owners(self):
        packet = self.packet()
        packet['data'] = [{'artifact_id': name, 'work': [{'description': 'Prepare ' + name}],
                           'evidence': [{'description': 'Observe ' + name + ' result'}]}
                          for name in ['change-report', 'compatibility-plan']]
        fixture, models, service, identifier = self.start([f.brief('goal.plan', packet)])
        service.advance(identifier)
        run = service.advance(identifier)['run']
        self.assertEqual(run['observations'][-1]['result']['status'], 'PLAN_RETAINED')
        rows = run['goal_agenda']['obligations']
        self.assertEqual({row['artifact_id'] for row in rows},
                         {'implementation', 'change-report', 'compatibility-plan'})
        for evidence in [row for row in rows if row['kind'] == 'EVIDENCE']:
            parents = [row for row in rows if row['id'] in evidence['depends_on']]
            self.assertTrue(parents)
            self.assertEqual({row['artifact_id'] for row in parents}, {evidence['artifact_id']})
        self.assertFalse(problem_agenda.closure(run)['ready'])
        self.assert_no_construction(fixture, run)


if __name__ == '__main__':
    unittest.main()
