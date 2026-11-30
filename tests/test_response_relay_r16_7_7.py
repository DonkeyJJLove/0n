import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from lion_studio.development_fleet import FleetWorkflow


class RelayObservationTests(unittest.TestCase):
    def test_completed_saas_is_visible_without_extending_deadline_or_starting_work(self):
        fleet = object.__new__(FleetWorkflow)
        fleet.o = SimpleNamespace(observations=SimpleNamespace(begin=Mock()))
        active = {'call_kind': 'context', 'admitted_unix': 10, 'response_started_unix': 20,
                  'response_budget_seconds': 600, 'deadline_unix': 620, 'transport_phase': 'WAITING_RESPONSE'}
        run = {'id': 'r', 'deadline_unix': 1000, 'sequence': {'kind': 'plan', 'active': active}}
        relay = {'request_id': 'saas-exact', 'status': 'WAITING_EXISTING_CLAIM', 'turn_status': 'COMPLETED',
                 'claim_generation': 2, 'last_failure': {'code': 'EXACT_RELAY_CLAIM_LEASE_INVALID'}}
        exchange = {'id': 'q', 'canonical_request_id': 'saas-exact', 'state': 'QUEUED', 'send_count': 1,
                    'canonical_leg': {'response_relay': relay}}
        fleet.observe_transport_clock(run, exchange)
        self.assertEqual(active['response_relay']['turn_status'], 'COMPLETED')
        self.assertEqual(active['response_relay']['last_failure']['code'], 'EXACT_RELAY_CLAIM_LEASE_INVALID')
        self.assertEqual(active['deadline_unix'], 620)
        fleet.o.observations.begin.assert_not_called()

    def test_foreign_request_does_not_change_active_response_observation(self):
        fleet = object.__new__(FleetWorkflow)
        active = {'response_budget_seconds': 600, 'response_started_unix': 20}
        run = {'sequence': {'active': active}}
        fleet.observe_transport_clock(run, {'state': 'QUEUED', 'canonical_request_id': 'saas-own',
            'canonical_leg': {'response_relay': {'request_id': 'saas-other', 'turn_status': 'COMPLETED'}}})
        self.assertNotIn('response_relay', active)
