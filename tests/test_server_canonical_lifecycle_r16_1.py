"""Production server composition with existing-owner boundaries controlled."""
from pathlib import Path
import threading
import time
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.server import StudioHTTPServer


class CanonicalServerLifecycleTests(unittest.TestCase):
    def test_provider_block_reports_the_underlying_transport_contract_error(self):
        blocked={'status':'BLOCKED','reason':'CANONICAL_NODE_TRANSPORT_NOT_READY',
                 'cause_code':'BROWSER_BRIDGE_TURN_RESOLUTION_REVISION_MISMATCH'}
        with patch.object(self.server,'canonical_status',return_value=blocked), \
             patch.object(self.server,'start_canonical_connection',return_value=blocked):
            with self.assertRaisesRegex(ValueError,'CANONICAL_CONNECTION_BLOCKED: BROWSER_BRIDGE_TURN_RESOLUTION_REVISION_MISMATCH'):
                self.server.ensure_native_browser()

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='canonical-server-lifecycle-')
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        source = base / 'source'; source.mkdir()
        (source / 'run_studio.py').write_text('# isolated fixture; never executed\n', encoding='utf-8')
        self.server = StudioHTTPServer(('127.0.0.1', 0), base / 'workspace', source_root=source)
        self.addCleanup(self.server.server_close)
        self.calls = []
        calls = self.calls

        class Control:
            routing = None
            def dispatch(self, operation, arguments):
                calls.append((operation, arguments))
                return {'result': {'status': 'READY' if operation == 'services.ensure' else 'OPEN_REQUESTED'}}

        class Broker:
            fail_recovery = False
            def restore_pending_observations(self):
                calls.append(('restore', {}))
                if self.fail_recovery:
                    raise ValueError('READBACK_CAS_CHANGED')
            def close(self):
                pass

        class Development:
            def advance_pending(self, **arguments):
                calls.append(('advance', arguments))

        self.server._control = Control()
        self.server._holomosaic = Broker()
        self.server._development = Development()
        self.ready = {'schema': 'lion.canonical-runtime-observation/v1', 'status': 'READY',
            'transport': 'CHATGPT_SENTINELX_MCP', 'browser': {'status': 'SCOPED_DISPATCH_READY'},
            'session': {'session_observed': 'COMPOSER_OBSERVED'}, 'external_send_count': 0,
            'live_saas_roundtrip': 'NOT_VERIFIED'}

    def composition(self, preparation=None):
        def prepare(*args, **kwargs):
            self.calls.append(('prepare', kwargs))
            return preparation or {'status': 'ALREADY_PREPARED', 'ready_to_start': True}
        def observe(*args, **kwargs):
            self.calls.append(('observe', {}))
            return dict(self.ready)
        return patch('lion_studio.canonical_runtime.prepare_existing_stack', side_effect=prepare), \
            patch('lion_studio.canonical_runtime.observe_existing_stack', side_effect=observe)

    def test_already_prepared_runtime_starts_existing_owners_before_readback(self):
        preparation, observation = self.composition()
        with preparation, observation, patch('lion_studio.holomosaic.subprocess.Popen') as native:
            self.server._start_canonical_connection(False)
        self.assertEqual([name for name, _ in self.calls], ['prepare', 'services.ensure', 'observe', 'restore', 'advance'])
        self.assertEqual(self.calls[0][1], {'apply': True})
        self.assertEqual(self.calls[1][1], {'service_ids': ['mission_control', 'ingress', 'gateway', 'browser_bridge']})
        self.assertEqual(self.server._canonical_start_state['status'], 'READY')
        self.assertEqual(self.server._canonical_start_state['live_saas_roundtrip'], 'NOT_VERIFIED')
        native.assert_not_called()

    def test_preparation_refusal_never_starts_a_service(self):
        preparation, observation = self.composition({'status': 'BLOCKED', 'error': 'BROWSER_CONFIGURATION_CONFLICT'})
        with preparation, observation:
            self.server._start_canonical_connection(True)
        self.assertEqual([name for name, _ in self.calls], ['prepare'])
        self.assertEqual(self.server._canonical_start_state['reason'], 'BROWSER_CONFIGURATION_CONFLICT')
        self.assertEqual(self.server._canonical_start_state['status'], 'BLOCKED')

    def test_delayed_worker_after_close_does_not_migrate_or_start_anything(self):
        self.server.server_close()
        with patch('lion_studio.canonical_runtime.prepare_existing_stack') as prepare, \
                patch('lion_studio.canonical_runtime.observe_existing_stack') as observe:
            self.server._start_canonical_connection(True)
        prepare.assert_not_called(); observe.assert_not_called()
        self.assertEqual(self.calls, [])

    def test_close_during_preparation_prevents_later_service_start(self):
        def closing(*args, **kwargs):
            self.server._closing.set()
            return {'status': 'PREPARED'}
        with patch('lion_studio.canonical_runtime.prepare_existing_stack', side_effect=closing), \
                patch('lion_studio.canonical_runtime.observe_existing_stack') as observe:
            self.server._start_canonical_connection(False)
        self.assertEqual(self.calls, [])
        observe.assert_not_called()

    def test_local_recovery_failure_does_not_downgrade_observed_node_readiness(self):
        self.server._holomosaic.fail_recovery = True
        preparation, observation = self.composition()
        with preparation, observation:
            self.server._start_canonical_connection(False)
        state = self.server._canonical_start_state
        self.assertEqual(state['status'], 'READY', state)
        self.assertEqual(state['recovery'], {'status': 'BLOCKED', 'reason': 'READBACK_CAS_CHANGED'})
        self.assertEqual(self.server._development_observer_error, 'READBACK_CAS_CHANGED')
        self.assertEqual([name for name, _ in self.calls], ['prepare', 'services.ensure', 'observe', 'restore'])

    def test_legacy_show_does_not_turn_background_connection_into_navigation(self):
        preparation, observation = self.composition()
        with preparation, observation:
            self.server._start_canonical_connection(True)
        self.assertFalse(any(name == 'runtime.browser.session.open' for name, _ in self.calls))
        self.assertFalse(any(name in {'runtime.conversations.chat', 'runtime.conversations.dispatch'} for name, _ in self.calls))

    def test_ready_provider_does_not_start_again_or_claim_external_send(self):
        with patch.object(self.server, 'canonical_status', return_value=self.ready), \
                patch.object(self.server, 'start_canonical_connection') as start:
            result = self.server.ensure_native_browser()
        self.assertEqual(result, self.ready)
        start.assert_not_called()

    def test_original_provider_start_waits_until_observed_ready_without_second_click(self):
        with patch.object(self.server, 'canonical_status', side_effect=[{'status':'BLOCKED'}, {'status':'STARTING'}, self.ready]), \
                patch.object(self.server, 'start_canonical_connection', return_value={'status': 'STARTING'}) as start:
            result = self.server.ensure_native_browser()
        self.assertEqual(result, self.ready)
        start.assert_called_once_with(show=False)
        self.assertEqual(self.calls, [])

    def test_start_failure_reports_actual_reason_and_never_restarts_automatically(self):
        failed = {'status':'BLOCKED','reason':'RUNTIME_OWNER_MISMATCH'}
        with patch.object(self.server,'canonical_status',side_effect=[{'status':'BLOCKED'},failed]), \
                patch.object(self.server,'start_canonical_connection',return_value={'status':'STARTING'}) as start:
            with self.assertRaisesRegex(ValueError,'CANONICAL_CONNECTION_BLOCKED: RUNTIME_OWNER_MISMATCH'):
                self.server.ensure_native_browser()
        start.assert_called_once_with(show=False)

    def test_start_wait_is_bounded_and_shutdown_cancels_it(self):
        with patch.object(self.server,'canonical_status',return_value={'status':'STARTING'}), \
                patch.object(self.server,'start_canonical_connection'), \
                patch('lion_studio.server.CANONICAL_STARTUP_WAIT_SECONDS',.02):
            began=time.monotonic()
            with self.assertRaisesRegex(ValueError,'CANONICAL_CONNECTION_TIMEOUT'):
                self.server.ensure_native_browser()
            self.assertLess(time.monotonic()-began,1)
            self.server._closing.set()
            with self.assertRaisesRegex(ValueError,'CANONICAL_CONNECTION_CANCELLED'):
                self.server.ensure_native_browser()

    def test_readiness_is_visible_before_recovery_callbacks_acquire_mission_lock(self):
        lock=threading.RLock(); advanced=threading.Event()
        class Development:
            def advance_pending(self,**kwargs):
                with lock: advanced.set()
        self.server._development=Development()
        preparation,observation=self.composition()
        with preparation,observation,lock,patch('lion_studio.server.CANONICAL_STARTUP_WAIT_SECONDS',1):
            # The real startup worker reaches READY, then waits for this same
            # mission lock. Readiness must not wait for thread termination.
            self.server._canonical_start_state={'status':'STARTING'}
            self.server._canonical_start_thread=threading.Thread(target=self.server._start_canonical_connection,args=(False,),daemon=True)
            self.server._canonical_start_thread.start()
            deadline=time.monotonic()+2
            while self.server._canonical_start_state.get('status')!='READY' and time.monotonic()<deadline:time.sleep(.01)
            result=self.server.ensure_native_browser()
            self.assertEqual(result['status'],'READY')
            self.assertFalse(advanced.is_set())
        self.server._canonical_start_thread.join(timeout=3)
        self.assertTrue(advanced.is_set())


if __name__ == '__main__':
    unittest.main()
