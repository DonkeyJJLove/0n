"""Exact saved process scrubbing; no replay of cognition or source effects."""
from copy import deepcopy
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from lion_studio import problem_agenda
from lion_studio.development_history import DevelopmentHistory
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import digest
from lion_studio.workspace_db import connect_workspace
import test_problem_loop_r16_9_24 as fixtures
from test_problem_acceptance_r16_9_29 import plan


class ProcessHistoryTests(TestCase):
    def setUp(self):
        self.h=fixtures.ProblemLoopTests('runTest');self.h.setUp();self.addCleanup(self.h.doCleanups)
        self.owner=self.h.owner;self.history=DevelopmentHistory(self.owner)

    def waiting(self):
        service=self.h.service([{'status':'IN_PROGRESS'}])
        prepared=service.prepare({'id':'replay-live','description':'Observe exact call lifecycle'})['run']
        service.start({'id':prepared['id'],'expected_digest':prepared['digest']})
        waiting=service.advance(prepared['id'])['run']
        self.assertIsNotNone(waiting['active_call'])
        return service,prepared,waiting

    def test_dispatch_readback_and_head_keep_distinct_exact_revisions(self):
        service,prepared,waiting=self.waiting()
        repeated=service.advance(waiting['id'])['run']
        call=waiting['active_call']
        self.h.models.results[call]={'status':'COMPLETED','answer':__import__('json').dumps(
            fixtures.brief('source.discover',{'path':'.'}))}
        completed=service.advance(waiting['id'])['run']
        page=self.history.timeline(waiting['id']);items=page['items']
        self.assertEqual(page['head_revision'],completed['revision'])
        self.assertEqual(items[-1]['revision'],completed['revision'])
        by_revision={item['revision']:item for item in items}
        for revision in (prepared['revision'],waiting['revision'],repeated['revision'],completed['revision']):
            self.assertIn(revision,by_revision)
        self.assertEqual(by_revision[waiting['revision']]['active_call'],call)
        self.assertEqual(by_revision[waiting['revision']]['call_status'],'IN_PROGRESS')
        self.assertIsNone(by_revision[completed['revision']]['active_call'])
        self.assertTrue(any(item['event_kind']=='COGNITION' for item in items))
        self.assertEqual([item['revision'] for item in items],sorted(by_revision))

    def test_waiting_snapshot_is_static_and_is_not_a_current_execution_claim(self):
        service,_,waiting=self.waiting();call=waiting['active_call']
        before=self.history.snapshot(waiting['id'],waiting['revision'])
        self.h.models.results[call]={'status':'FAILED','reason':'Controlled provider failure'}
        service.advance(waiting['id'])
        with patch('time.time',return_value=9_999_999_999):
            after=self.history.snapshot(waiting['id'],waiting['revision'])
        self.assertEqual(before,after)
        snapshot=after['run'];execution=snapshot['execution_status']
        self.assertTrue(after['basis']['historical']);self.assertEqual(snapshot['revision'],waiting['revision'])
        self.assertEqual(snapshot['digest'],after['digest']);self.assertEqual(snapshot['active_call'],call)
        self.assertFalse(execution['active']);self.assertFalse(execution['waiting_for_model'])
        self.assertTrue(execution['recorded_waiting_for_model'])
        self.assertEqual(execution['presentation_state'],'RECORDED_WAITING_RESPONSE')
        stamp=datetime.fromisoformat(after['basis']['recorded_at'].replace('Z','+00:00')).timestamp()
        self.assertEqual(execution['wait']['elapsed_seconds'],max(0,round(stamp-snapshot['calls'][0]['started_unix'],3)))
        self.assertNotIn('prompt',snapshot['calls'][0]);self.assertNotIn('result',snapshot['calls'][0])

    def test_terminal_snapshot_does_not_claim_unresolved_old_call_is_running(self):
        service,_,waiting=self.waiting()
        cancelled=service.cancel({'id':waiting['id'],'expected_revision':waiting['revision']})['run']
        value=self.history.snapshot(cancelled['id'],cancelled['revision'])['run']
        self.assertEqual(value['state'],'CANCELLED')
        self.assertFalse(value['execution_status']['recorded_waiting_for_model'])
        self.assertNotIn('wait',value['execution_status'])

    def test_agenda_is_derived_from_exact_past_candidates_not_current_ones(self):
        models=fixtures.Models([plan(),fixtures.brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'n':6}})])
        service=ProblemSolving(self.owner,models=models,background=False)
        run=service.prepare({'id':'replay-agenda','description':'Construct and verify six'})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']});before=None
        for _ in range(30):
            run=service.advance(run['id'])['run']
            if run.get('goal_agenda') and not run.get('artifacts') and before is None:before=deepcopy(run)
            if run['state']=='RESULT_READY':break
        self.assertIsNotNone(before);self.assertEqual(run['state'],'RESULT_READY')
        old=self.history.snapshot(run['id'],before['revision'])['run']
        new=self.history.snapshot(run['id'],run['revision'])['run']
        self.assertEqual(old['goal_agenda_view']['obligations'],before['goal_agenda_view']['obligations'])
        self.assertEqual(new['goal_agenda_view']['obligations'],run['goal_agenda_view']['obligations'])
        self.assertFalse(old['goal_agenda_view']['declared_outcome_verified'])
        self.assertTrue(new['goal_agenda_view']['declared_outcome_verified'])
        self.assertEqual(old['goal_agenda_view']['projection_basis'],'EXACT_HISTORICAL_OWNER_DATA_ONLY')
        self.assertEqual(old['budget'],before['budget']);self.assertEqual(old['mission_id'],run['mission_id'])

    def test_history_reads_do_not_invoke_execution_or_write_new_versions(self):
        service,_,waiting=self.waiting()
        with connect_workspace(self.owner.workspace) as db:
            before=tuple(db.execute('SELECT COUNT(*),SUM(revision) FROM artifact_registry_versions').fetchone())
        with patch.object(self.owner.registry,'put',side_effect=AssertionError('history wrote a version')), \
                patch.object(self.owner.source,'read',side_effect=AssertionError('history read current file')), \
                patch.object(self.h.models,'submit',side_effect=AssertionError('history resubmitted model')), \
                patch.object(self.h.models,'read',side_effect=AssertionError('history read back provider')), \
                patch.object(service.mission,'snapshot',side_effect=AssertionError('history read current mission')):
            self.history.timeline(waiting['id']);self.history.snapshot(waiting['id'],waiting['revision'])
        with connect_workspace(self.owner.workspace) as db:
            after=tuple(db.execute('SELECT COUNT(*),SUM(revision) FROM artifact_registry_versions').fetchone())
        self.assertEqual(before,after)

    def test_timeline_scopes_each_historical_revision_not_only_current_head(self):
        record=self.owner.registry.put({'id':'moved-history','name':'Moved history','kind':'PROBLEM_SOLVING_REQUEST',
            'payload':{'id':'moved-history','source_root_binding':digest('foreign-root'),'state':'PREPARED'}})['artifact']
        record=self.owner.registry.put({'id':record['id'],'payload':{'id':record['id'],
            'source_root_binding':digest(str(self.owner.root)),'state':'PREPARED'}},record['revision'])['artifact']
        page=self.history.timeline(record['id'])
        self.assertEqual([item['revision'] for item in page['items']],[2])
        with self.assertRaisesRegex(ValueError,'HISTORY_SCOPE'):self.history.snapshot(record['id'],1)
        self.owner.root=self.h.root.parent/'foreign-now'
        with self.assertRaisesRegex(ValueError,'HISTORY_SCOPE'):DevelopmentHistory(self.owner).timeline(record['id'])

    def test_long_paging_has_no_revision_loss_or_overlap_even_without_new_event(self):
        identifier='long-process-history';revision=0
        for index in range(2005):
            record=self.owner.registry.put({'id':identifier,'name':'Long process','kind':'PROBLEM_SOLVING_REQUEST',
                'payload':{'id':identifier,'source_root_binding':digest(str(self.owner.root)),
                    'state':'REASONING','step':8,'active_call':'same-call','sequence':index,
                    'events':[{'seq':1,'kind':'COGNITION','message':'Same waiting call'}],
                    'calls':[{'id':'same-call','status':'IN_PROGRESS'}]}},revision)['artifact']
            revision=record['revision']
        page=self.history.timeline(identifier)
        self.assertTrue(page['has_more']);self.assertEqual(len(page['items']),2000)
        self.assertEqual(page['items'][-1]['revision'],revision)
        older=self.history.timeline(identifier,page['next_before_revision'])
        self.assertFalse(older['has_more'])
        combined=[item['revision'] for item in older['items']+page['items']]
        self.assertEqual(combined,list(range(1,2006)))
        for invalid in (True,0,'2'):
            with self.subTest(cursor=invalid),self.assertRaisesRegex(ValueError,'HISTORY_CURSOR'):
                self.history.timeline(identifier,invalid)
