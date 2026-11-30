import json
from pathlib import Path
import tempfile
import time
import unittest

from lion_studio.diagnostics import FlightRecorder
from lion_studio.supervision import Supervisor
from lion_studio.supervision_activity import recent_activity
from lion_studio.supervision_report import read_report


class ActivityTests(unittest.TestCase):
    def test_scopes_and_groups_runtime_exceptions_and_semantic_failures(self):
        with tempfile.TemporaryDirectory() as work:
            old = FlightRecorder(work)
            old.record('worker', 'EXCEPTION', level='ERROR')
            active = FlightRecorder(work)
            active.record('studio', 'STARTUP')
            active.record('transport', 'BEGIN', trace_id='trace1', operation='deliver')
            active.record('transport', 'EXCEPTION', trace_id='trace1', level='ERROR', error_code='BRIDGE_DOWN')
            active.record('mission', 'STATE_TRANSITION', state='DEFERRED', trace_id='trace2')
            report = recent_activity(active)
            self.assertEqual('OBSERVED', report['status'])
            self.assertEqual(['missions', 'saas_e2e'], [i['component_id'] for i in report['incidents']])
            self.assertEqual(['BEGIN', 'EXCEPTION'], [e['event'] for e in report['incidents'][1]['events']])
            active.configure(False)
            self.assertEqual('PAUSED', recent_activity(active)['status'])

    def test_distinct_failed_requests_and_routes_share_a_trace(self):
        with tempfile.TemporaryDirectory() as work:
            active = FlightRecorder(work)
            active.record('studio', 'STARTUP')
            for request, route in [('mission-review', 'SAAS'), ('worker-step', 'WORKER'), ('local-call', 'LOCAL')]:
                active.record('transport', 'EXCHANGE_STATE', trace_id='shared', request_id=request,
                              provider_route=route, state='FAILED')
            items = recent_activity(active)['incidents']
            self.assertEqual([(i['request_id'], i['component_id'], i['provider_route']) for i in items],
                             [('local-call', 'local', 'LOCAL'), ('worker-step', 'missions', 'WORKER'),
                              ('mission-review', 'saas_e2e', 'SAAS')])

    def test_full_report_and_partial_read_do_not_start_runtime(self):
        with tempfile.TemporaryDirectory() as work:
            probe = lambda: dict(status='FAIL', summary='test', evidence={'test_code': 55})
            engine = Supervisor(None, work, {'studio': probe})
            run = engine.start()['run_id']
            deadline = time.monotonic() + 4
            while engine.snapshot()['state'] == 'TESTING' and time.monotonic() < deadline:
                time.sleep(.005)
            engine.close()
            report = read_report(work)
            self.assertEqual(report['state'], 'BLOCKED')
            self.assertEqual(report['components'][0]['evidence'], {'test_code': 55})
            path = Path(work) / 'logs' / 'supervision' / (run + '.jsonl')
            first = report['events'][0]
            path.write_text(json.dumps(first) + '\n', encoding='utf-8')
            partial = read_report(work, run)
            self.assertEqual('INCOMPLETE', partial['state'])
            self.assertEqual('PENDING', partial['components'][0]['status'])
