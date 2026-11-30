"""Re-observing a durable state cannot turn it into a new incident."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest

from lion_studio.diagnostics import recorder
from lion_studio.holomosaic import HolomosaicBroker


class ExchangeTransitions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.broker = HolomosaicBroker(self.root, self.root)
        conversation = self.broker.conversation('qualification')
        self.plan = self.broker.plan({'conversation_id': conversation['id'], 'request_id': 'archived-request',
                                      'message': 'readback', 'route': 'SAAS'})
        self.rid = self.plan['id']

    def states(self):
        with self.broker.db() as db:
            journal = [json.loads(row[0])['state'] for row in db.execute(
                'SELECT body FROM hm_events WHERE exchange_id=? ORDER BY seq', (self.rid,))]
        events = recorder(self.root).events(component='transport', request_id=self.rid)['items']
        return journal, [row['details']['state'] for row in reversed(events)]

    def save(self, state, **fields):
        with self.broker.db() as db:
            db.execute('BEGIN IMMEDIATE')
            doc = json.loads(db.execute('SELECT body FROM hm_exchanges WHERE id=?', (self.rid,)).fetchone()[0])
            self.broker._save(db, {**doc, **fields, 'state':state})

    def test_concurrent_recovery_does_not_repeat_old_failure_but_persists_readback(self):
        self.save('FAILED', error='NO_SEND')
        self.broker = HolomosaicBroker(self.root, self.root)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.save('FAILED', observed_again=True), range(12)))
        self.assertTrue(self.broker.get(self.rid)['observed_again'])
        self.assertEqual(self.states(), (['PLANNED','FAILED'], ['PLANNED','FAILED']))
        self.save('QUEUED')
        self.save('FAILED', error='ANOTHER_FAILURE')
        expected = ['PLANNED','FAILED','QUEUED','FAILED']
        self.assertEqual(self.states(), (expected, expected))

    def test_rolled_back_transition_does_not_enter_either_log(self):
        with self.assertRaisesRegex(ValueError, 'abort fixture'):
            with self.broker.db() as db:
                self.broker._save(db, {**self.plan, 'state':'FAILED'})
                raise ValueError('abort fixture')
        self.assertEqual(self.broker.get(self.rid)['state'], 'PLANNED')
        self.assertEqual(self.states(), (['PLANNED'], ['PLANNED']))
