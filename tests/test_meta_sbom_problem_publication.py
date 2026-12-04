"""Exercise the real two-file publication path with deterministic in-memory model responses."""
import json
import unittest
from unittest.mock import Mock, patch

from lion_studio.meta_sbom import pending_project_requests
from lion_studio.development_history import DevelopmentHistory
from lion_studio.problem_solving import ProblemSolving

from lion_studio.source_workspace import SourceMandateRequired, SourceWorkspace, source_writer_lock
from lion_studio.store import ConflictError
import test_problem_loop_r16_9_24 as fixture


class MetaSbomProblemPublicationTests(unittest.TestCase):
    def test_existing_wait_exports_its_snapshot_without_backfilling_a_transition(self):
        plans = [{'plan_id': 'plan-a', 'path': 'alpha.py', 'allowed': False,
                  'reason': 'META_SBOM_APPROVAL_REQUIRED'}]
        wait = {'reason': 'META_SBOM_OPERATOR_REVIEW', 'plans': plans, 'candidate_digest': 'retained'}
        run = {'id': 'problem-old', 'goal': 'Update alpha.py', 'state': 'WAITING_META_SBOM',
               'events': [], 'publication_candidate': {'artifact_digest': 'retained'},
               'source_effect': 'NONE', 'source_publication_wait': wait}
        service = Mock(spec=ProblemSolving)
        service._load.return_value = {'payload': run}
        exported = ProblemSolving.export_log(service, run['id'])
        self.assertEqual(exported['source_publication_wait'], wait)
        self.assertEqual(exported['journal']['events'], [])
        self.assertEqual(ProblemSolving._wait_publication(service, run, plans)['state'], 'WAITING')
        service._event.assert_not_called()
        service._save.assert_not_called()

    def test_partial_operator_grant_waits_without_effect_and_resume_reuses_the_reviewed_batch(self):
        case = fixture.ProblemLoopTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        owner = case.owner.source
        def operator(action, digest=None):
            with source_writer_lock(case.workspace, case.root):
                return owner.meta_sbom.control(action, digest=digest,
                                               expected_generation=owner.meta_sbom.status()['generation'])
        operator('enroll')
        targets = ['alpha.py', 'beta.py']
        for name in targets:
            (case.root / name).write_bytes(b'value = 1\n')

        sources = [{'path': name, 'start_line': 1, 'end_line': 1} for name in targets]
        instructions = [fixture.brief('source.read', {'path': name}) for name in targets]
        instructions += [fixture.brief('source.worker', {'artifact_id': 'code', 'provider': 'LOCAL',
                          'task': 'Set value to 2 in both selected files.', 'sources': sources}),
                         fixture.brief('problem.finish', {'artifact_id': 'code', 'summary': 'Reviewed both files'})]
        service = case.service(instructions)
        respond = case.models.submit

        def controlled_response(run, call):
            if call['purpose'] != 'SOURCE_WORKER':
                return respond(run, call)
            case.models.calls.append(call.copy())
            return {'status': 'COMPLETED', 'answer': json.dumps({'changes': [
                {'source_index': i, 'old_text': 'value = 1', 'new_text': 'value = 2'} for i in range(2)]})}
        case.models.submit = controlled_response

        def contents():
            return [(case.root / name).read_bytes() for name in targets]

        def pending(project_id='project-alpha', root=case.root):
            return pending_project_requests(case.workspace, root, project_id)['requests']
        self.assertEqual(pending(), [])
        run = service.api('prepare', {'id': 'problem-publication', 'description': 'Set both fixture values to 2.',
                                     'context': {'project_id':'project-alpha'}, 'budget': {'max_steps': 24}})['run']
        service.api('start', {'id': run['id'], 'expected_digest': run['digest']})
        class CheckpointInterrupted(BaseException):
            pass

        persist = service.mission._finish
        def stop_before_journal(db, program, phase_id, attempt_id, outcome):
            if phase_id == 'PUBLISH_RESULT' and outcome['state'] == 'WAITING':
                raise CheckpointInterrupted()
            return persist(db, program, phase_id, attempt_id, outcome)

        with patch.object(service.mission, '_finish', side_effect=stop_before_journal):
            with self.assertRaises(CheckpointInterrupted):
                for _ in range(40):
                    service.advance(run['id'])
        # A new reducer recovers the durable plans. Its mission journal has no wait result yet.
        service = ProblemSolving(case.owner, models=case.models, background=False,
                                 acceptance_policy='LEGACY_PROPOSAL_V1')
        run = service.get(run['id'])['run']
        def phase_result():
            phases = service.mission.snapshot(run['id'])['phases']
            return next(p for p in phases if p['phase_id'] == 'PUBLISH_RESULT').get('result')
        self.assertIsNone(phase_result())
        self.assertEqual(run['state'], 'WAITING_META_SBOM')
        wait = run['source_publication_wait']
        self.assertEqual(wait['candidate_digest'], run['publication_candidate']['artifact_digest'])
        self.assertEqual([plan['allowed'] for plan in wait['plans']], [False, False])
        def wait_events(current):
            return [event for event in current['journal']['events'] if event.get('state') == 'WAITING_META_SBOM'
                    and event['kind'] == 'PUBLICATION']
        initial_events = wait_events(run)
        self.assertEqual(len(initial_events), 1)
        initial_event = initial_events[0]
        self.assertEqual(initial_event['phase_id'], 'PUBLISH_RESULT')
        self.assertEqual(initial_event['source_effect'], 'NONE')
        for field in ('reason', 'plans', 'candidate_digest'):
            self.assertEqual(initial_event[field], wait[field])
        exported = service.export_log(run['id'])
        self.assertEqual(wait_events(exported), initial_events)
        self.assertEqual(exported['source_publication_wait'], wait)
        timeline = DevelopmentHistory(case.owner).timeline(run['id'])['items']
        self.assertEqual(timeline[-1]['state'], 'WAITING_META_SBOM')
        self.assertEqual(timeline[-1]['event_kind'], 'PUBLICATION')
        self.assertEqual(timeline[-1]['message'], initial_event['message'])
        self.assertEqual(service.get(run['id'])['run']['digest'], run['digest'])
        independent = SourceWorkspace(case.workspace, case.root)
        requests = independent.meta_sbom.status()['requests']
        self.assertCountEqual([row['digest'] for row in pending()], [row['digest'] for row in requests])
        self.assertCountEqual([row['path'] for row in pending()], targets)
        self.assertTrue(all(row['mission_id'] == run['id'] for row in pending()))
        self.assertEqual(pending('project-beta'), [])  # same root, different project
        self.assertEqual(pending(root=case.root.parent), [])  # same project ID, different owner root
        self.assertEqual({r['path'] for r in requests}, set(targets))
        self.assertEqual({r['state'] for r in requests}, {'PENDING'})
        self.assertEqual(len(requests), 2)
        for request in requests:
            origin = request['manifest']['origin']
            self.assertEqual(origin['kind'], 'PROBLEM_PUBLICATION')
            self.assertEqual(origin['run_id'], run['id'])
            self.assertEqual(origin['mission_id'], run['program']['mission_id'])
            self.assertEqual(origin['binding_epoch'], run['program']['epoch'])
            self.assertEqual(origin['candidate_digest'], wait['candidate_digest'])
            self.assertEqual(origin['context_digest'], run['context_digest'])
        initial_plans = {r['plan_id'] for r in requests}
        self.assertEqual(contents(), [b'value = 1\n'] * 2)
        self.assertEqual(independent.receipts()['total'], 0)
        model_count = len(case.models.calls)
        def resume(current):
            return service.api('resume-publication', {'id': current['id'],
                                                      'expected_digest': current['digest']})['run']

        run = resume(run)
        self.assertEqual(phase_result()['state'], 'WAITING')
        self.assertEqual(wait_events(run), initial_events)
        self.assertEqual(run['state'], 'WAITING_META_SBOM')
        self.assertEqual([r['allowed'] for r in run['source_publication_wait']['plans']], [False, False])
        self.assertEqual({r['plan_id'] for r in independent.meta_sbom.status()['requests']}, initial_plans)
        self.assertEqual(contents(), [b'value = 1\n'] * 2)
        self.assertEqual(independent.receipts()['total'], 0)
        self.assertEqual(len(case.models.calls), model_count)
        operator('approve', requests[0]['digest'])
        self.assertEqual([row['digest'] for row in pending()], [requests[1]['digest']])
        waiting = resume(run)
        self.assertEqual(waiting['state'], 'WAITING_META_SBOM')
        self.assertCountEqual([r['allowed'] for r in waiting['source_publication_wait']['plans']], [False, True])
        self.assertEqual(len(wait_events(waiting)), 2)
        self.assertEqual(wait_events(waiting)[1]['plans'], waiting['source_publication_wait']['plans'])
        with self.assertRaises(ConflictError):
            resume(run)
        self.assertEqual(contents(), [b'value = 1\n'] * 2)
        self.assertEqual(independent.receipts()['total'], 0)
        self.assertEqual({r['plan_id'] for r in independent.meta_sbom.status()['requests']}, initial_plans)
        operator('approve', requests[1]['digest'])
        self.assertEqual(pending(), [])
        ref = waiting['source_publication_wait']['plans'][0]
        with patch('lion_studio.meta_sbom.time') as clock:
            clock.time.return_value = waiting['deadline_unix'] + 1
            with self.assertRaisesRegex(SourceMandateRequired, 'META_SBOM_ORIGIN_CHANGED'):
                independent.execute(ref['plan_id'], ref['plan_digest'])
        with self.assertRaisesRegex(SourceMandateRequired, 'META_SBOM_MISSION_NOT_FINISHING'):
            independent.execute(ref['plan_id'], ref['plan_digest'])
        self.assertEqual(contents(), [b'value = 1\n'] * 2)
        self.assertEqual(independent.receipts()['total'], 0)
        applied = resume(waiting)
        self.assertEqual(applied['state'], 'RESULT_READY')
        self.assertEqual(applied['source_effect'], 'APPLIED_AND_READBACK_RECONCILED')
        exported = service.export_log(run['id'])
        self.assertIsNone(exported['source_publication_wait'])
        self.assertEqual(wait_events(exported), wait_events(waiting))
        readback = next(row for row in exported['journal']['events'] if row.get('phase_id') == 'PUBLISH_RESULT'
                        and row['kind'] == 'READBACK' and row.get('state') == 'RESULT_READY')
        self.assertEqual(readback['source_effect'], applied['source_effect'])
        self.assertEqual(readback['candidate_digest'], wait['candidate_digest'])
        self.assertLess(wait_events(waiting)[-1]['seq'], readback['seq'])
        self.assertEqual(contents(), [b'value = 2\n'] * 2)
        receipts = independent.receipts()['items']
        self.assertEqual({r['plan_id'] for r in receipts}, initial_plans)
        self.assertEqual(len(receipts), 2)
        self.assertEqual({r['meta_sbom_digest'] for r in receipts}, {r['digest'] for r in requests})
        self.assertEqual({r['readback'] for r in independent.meta_sbom.status()['requests']}, {'CONFIRMED'})
        self.assertEqual(len(case.models.calls), model_count)


if __name__ == '__main__':
    unittest.main()
