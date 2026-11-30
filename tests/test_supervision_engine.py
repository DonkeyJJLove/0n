import json
import os
from pathlib import Path
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch

from lion_studio.supervision import CURRENT_RUN_ID, Supervisor


def passed():
    return dict(status='PASS', summary='Test zakończony.', evidence={'response': 200})


class SupervisionEngineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.workspace = Path(temp.name)
        self.addCleanup(temp.cleanup)

    def engine(self, probes, analyze=None, **options):
        engine = Supervisor(self.workspace, self.workspace, probes, analyze, **options)
        self.addCleanup(engine.close)
        return engine

    def completed(self, engine):
        stop = time.monotonic() + 2
        while time.monotonic() < stop:
            report = engine.snapshot()
            if report['state'] != 'TESTING':
                return report
            time.sleep(.005)
        self.fail('supervision run did not finish')

    def test_retains_entire_test_with_local_analysis_and_fresh_runs(self):
        def analyze(snapshot):
            self.assertEqual('TESTING', snapshot['state'])
            self.assertEqual(['PASS', 'PASS'], [c['status'] for c in snapshot['components']])
            return dict(status='PASS', summary='Zbadano komponenty.', evidence={'roles': ['local']})
        engine = self.engine({'db': passed, 'local': passed}, analyze)
        self.assertEqual('BLOCKED', engine.snapshot()['state'])
        initial = engine.start()
        report = self.completed(engine)
        self.assertEqual('READY', report['state'])
        records = engine.events(report['run_id'])
        self.assertEqual(['RUN_STARTED', 'COMPONENT_STARTED', 'COMPONENT_FINISHED',
                          'COMPONENT_STARTED', 'COMPONENT_FINISHED', 'ANALYSIS_STARTED',
                          'ANALYSIS_FINISHED', 'RUN_FINISHED'], [r['event'] for r in records])
        self.assertEqual(list(range(1,9)), [r['seq'] for r in records])
        self.assertEqual({'response': 200}, records[2]['component']['evidence'])
        self.assertEqual('READY', json.loads(Path(report['log_file']).read_text('utf-8').splitlines()[-1])['state'])
        self.assertEqual('PASS', report['analysis']['status'])
        self.assertEqual(initial['run_id'], report['run_id'])
        self.assertNotEqual(report['run_id'], engine.start()['run_id'])
        self.completed(engine)
        other = self.engine({'db': passed})
        self.assertEqual(['READY','READY'], [row['state'] for row in other.history()])
        self.assertEqual('BLOCKED', other.snapshot()['state'])

    def test_model_cannot_promote_failure_and_logs_do_not_capture_exception_message(self):
        def fails():
            raise ValueError('PRIVATE_ERROR_TEXT')
        engine = self.engine({'db': fails}, lambda _: passed())
        engine.start()
        report = self.completed(engine)
        self.assertEqual('BLOCKED', report['state'])
        self.assertEqual('UNKNOWN', report['components'][0]['status'])
        self.assertEqual('PASS', report['analysis']['status'])
        self.assertNotIn('PRIVATE_ERROR_TEXT', Path(report['log_file']).read_text('utf-8'))

    def test_malformed_and_empty_probes_do_not_open_gate(self):
        for probes in ({}, {'db': lambda: {'status': 'PASS', 'summary': ''}},
                       {'db': lambda: dict(status='PASS',summary='ok',evidence={'n': float('nan')})}):
            engine = self.engine(probes)
            engine.start()
            self.assertEqual('BLOCKED', self.completed(engine)['state'])

    def test_timeout_and_retry_do_not_duplicate_or_accept_late_result(self):
        entered, release = Event(), Event()
        started = []
        def slow():
            started.append(1)
            entered.set()
            release.wait(5)
            return passed()
        engine = self.engine({'local': slow, 'db': passed}, probe_timeout=.15)
        self.addCleanup(release.set)
        initial = engine.start()
        self.assertTrue(entered.wait(1))
        self.assertEqual(initial['run_id'], engine.start()['run_id'])
        report = self.completed(engine)
        self.assertEqual('SUPERVISION_TIMEOUT', report['components'][0]['evidence']['error_code'])
        self.assertEqual('PASS', report['components'][1]['status'])
        engine.start()
        self.assertEqual('SUPERVISION_PREVIOUS_CALL_RUNNING',
                         self.completed(engine)['components'][0]['evidence']['error_code'])
        release.set()
        self.assertEqual(1, len(started))
        self.assertEqual('BLOCKED', engine.snapshot()['state'])

    def test_challenge_consent_bound_to_one_accepted_run(self):
        entered, release = Event(), Event()
        armed, observed = [], []
        def check():
            observed.append(CURRENT_RUN_ID.get())
            entered.set()
            release.wait(5)
            return passed()
        engine = self.engine({'saas_e2e': check})
        self.addCleanup(release.set)
        initial = engine.start(armer=armed.append)
        self.assertTrue(entered.wait(1))
        self.assertEqual(initial['run_id'], engine.start(armer=armed.append)['run_id'])
        release.set()
        self.completed(engine)
        second = engine.start()
        self.completed(engine)
        self.assertEqual([initial['run_id']], armed)
        self.assertEqual([initial['run_id'], second['run_id']], observed)
        self.assertFalse(any(r['event'] == 'SAAS_CHALLENGE_CONSENT' for r in engine.events(second['run_id'])))

    def test_log_io_failure_keeps_studio_frozen(self):
        engine = self.engine({'db': passed})
        with patch('lion_studio.supervision.os.fsync', side_effect=OSError('disk full')):
            engine.start()
            report = self.completed(engine)
        self.assertEqual(('BLOCKED','SUPERVISION_LOG_UNAVAILABLE'), (report['state'],report['error_code']))
        other = self.engine({'db': passed})
        self.assertEqual('SUPERVISION_INTERRUPTED',other.history()[0]['error_code'])

    def test_terminal_fsync_failure_cannot_leave_ready_in_offline_history(self):
        engine = self.engine({'db': passed})
        sync = os.fsync
        calls = []
        def fail_terminal(fd):
            calls.append(1)
            if len(calls) == 4:
                raise OSError('terminal sync failed')
            sync(fd)
        with patch('lion_studio.supervision.os.fsync', side_effect=fail_terminal):
            engine.start()
            report = self.completed(engine)
        self.assertEqual('BLOCKED', report['state'])
        self.assertNotIn('RUN_FINISHED',[e['event'] for e in engine.events(report['run_id'])])
        self.assertEqual('BLOCKED',self.engine({}).history()[0]['state'])

    def test_shutdown_interrupts_qualification_and_leaves_a_terminal_record(self):
        entered, release = Event(), Event()
        called = []
        def slow():
            entered.set()
            release.wait(5)
            return passed()
        engine = self.engine({'slow': slow, 'later': lambda: called.append(1)})
        self.addCleanup(release.set)
        initial = engine.start()
        self.assertTrue(entered.wait(1))
        engine.close()
        self.assertEqual(([],'BLOCKED'),(called,engine.snapshot()['state']))
        self.assertEqual(initial['run_id'],engine.start()['run_id'])
        self.assertEqual('SUPERVISION_INTERRUPTED',engine.events(initial['run_id'])[-1]['error_code'])

    def test_invalid_or_partial_log_and_untrusted_run_ids(self):
        engine = self.engine({'db': passed})
        engine.start()
        report = self.completed(engine)
        path = Path(report['log_file'])
        data = path.read_bytes()
        path.write_bytes(data[:data.rindex(b'\n',0,-1)+1]+b'{')
        other = self.engine({'db': passed})
        self.assertEqual('SUPERVISION_INTERRUPTED', other.history()[0]['error_code'])
        for run in ('../etc/passwd','invalid',None):
            with self.assertRaises(ValueError):
                engine.events(run)
