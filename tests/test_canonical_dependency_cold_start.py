"""The production service owner must observe a slow prerequisite without restarting it."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from lion_studio import studio_runtime_owner as runtime
from lion_studio.service_supervisor import ServiceSupervisor
from lion_studio.workspace_db import connect_workspace


class CanonicalColdStartTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.owner = runtime.StudioServiceSupervisor(root, root)
        (root / runtime.pinned.PROFILE_NAME).touch()
        self.selected = ['mission_control', 'ingress', 'gateway', 'browser_bridge']
        dependencies = {'mission_control': [], 'ingress': ['mission_control'],
                        'gateway': ['ingress'], 'browser_bridge': ['gateway']}
        self.rows = [{'id': sid, 'dependencies': deps, 'startup_timeout': .2,
                      'start': {'script': sid}} for sid, deps in dependencies.items()]
        self.config = {'configuration_kind': 'OWNER_BOUND_RUNTIME_PROFILE',
                       'runtime_enabled': True, 'services': self.rows}
        self.t = 0
        self.launches = []
        self.ready_at = 180
        self.waits = []
        self.health_status = 'UNAVAILABLE'
        self.on_wait = None

    def health(self, row):
        sid = row['id']
        ready = sid in self.launches and (sid != 'mission_control' or self.t >= self.ready_at)
        return {'connected': ready, 'status': 'READY' if ready else self.health_status}

    def launch(self, start):
        self.launches.append(start['script'])
        child = Mock(pid=1000 + len(self.launches))
        child.poll.return_value = None
        return child

    def delay(self, seconds):
        self.t += seconds

    def wait(self, seconds):
        if not self.waits:
            # Fails if the extra wait is ever moved into the initial write lock.
            with connect_workspace(self.owner.workspace) as db:
                db.execute('BEGIN IMMEDIATE')
                db.rollback()
        self.waits.append(seconds)
        self.delay(seconds)
        if self.on_wait:
            self.on_wait()
        return self.owner._closing.is_set()

    def ensure(self, selected=None):
        with patch.object(runtime, 'load_services', return_value=self.config), \
             patch.object(ServiceSupervisor, '_health', side_effect=self.health), \
             patch.object(self.owner, '_launch', side_effect=self.launch), \
             patch.object(runtime.time, 'monotonic', side_effect=lambda: self.t), \
             patch.object(runtime.time, 'sleep', side_effect=self.delay), \
             patch.object(self.owner._closing, 'wait', side_effect=self.wait):
            result = self.owner.dispatch('ensure', {'service_ids': selected or self.selected})
        self.assertIsNone(runtime._startup_observation.get())
        return result

    def test_slow_owned_dependency_releases_entire_chain_once(self):
        result = self.ensure()
        self.assertEqual(result['status'], 'READY')
        self.assertGreaterEqual(self.t, 180)
        self.assertEqual(self.launches, self.selected)
        self.assertTrue(all(item['status'] == 'STARTED_READY' for item in result['items']))

    def test_reuses_already_owned_child_without_second_launch(self):
        self.owner.processes['mission_control'] = self.launch({'script': 'mission_control'})
        result = self.ensure()
        self.assertEqual(result['status'], 'READY')
        self.assertEqual(result['items'][0]['status'], 'ALREADY_READY')
        self.assertEqual(self.launches, self.selected)

    def test_deadline_is_bounded_and_blocks_all_dependents(self):
        self.ready_at = 9999
        result = self.ensure()
        self.assertLess(self.t, runtime.COLD_START_OBSERVATION_SECONDS + 1)
        self.assertEqual(result['status'], 'INCOMPLETE')
        self.assertEqual(result['items'][0]['health']['startup_observation'], 'DEPENDENCY_OBSERVATION_DEADLINE')
        self.assertEqual([row['status'] for row in result['items'][1:]], ['DEPENDENCY_NOT_READY'] * 3)
        self.assertEqual(self.launches, ['mission_control'])

    def test_auth_failure_does_not_consume_the_observation_budget(self):
        self.health_status = 'AUTH_REQUIRED'
        result = self.ensure()
        self.assertEqual(result['items'][0]['health']['status'], 'AUTH_REQUIRED')
        self.assertEqual(result['items'][0]['health']['startup_observation'], 'DEPENDENCY_HEALTH_REFUSED')
        self.assertEqual(self.waits, [])
        self.assertEqual(self.launches, ['mission_control'])

    def test_exit_and_shutdown_do_not_start_dependents(self):
        self.on_wait = lambda: setattr(self.owner.processes['mission_control'].poll, 'return_value', 1)
        result = self.ensure()
        self.assertEqual(result['items'][0]['status'], 'PROCESS_EXITED')
        self.assertEqual(self.launches, ['mission_control'])

    def test_cancellation_interrupts_the_readiness_wait(self):
        self.on_wait = self.owner._closing.set
        result = self.ensure()
        self.assertEqual(result['items'][0]['health']['startup_observation'], 'SUPERVISOR_CLOSED')
        self.assertEqual(self.launches, ['mission_control'])
        self.assertLess(self.t, 1)

    def test_other_selections_keep_their_configured_timeout(self):
        result = self.ensure(['mission_control'])
        self.assertEqual(result['items'][0]['status'], 'STARTED_NOT_READY')
        self.assertEqual(self.waits, [])
        self.assertLess(self.t, 1)
