"""Actual mission owners and file carrier; controlled cognition, no SaaS send."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from hashlib import sha256
import json
import unittest

from lion_studio import resource_transport as resources
from lion_studio import problem_resource_input as inputs
from lion_studio.canonical_saas import CanonicalSaaSBroker
from lion_studio.communication_hub import compile_cognitive_message
from lion_studio.problem_solving import saas_preflight, saas_request, ProblemModels
from lion_studio.store import digest
from lion_studio.cognitive_prompt import prompt_data
import test_problem_saas_r75 as old_delivery
import test_cognitive_mission_r86 as actual_mission


class ResourceMissionTests(unittest.TestCase):
    def policy(self, workspace):
        return {'policy': resources.POLICY, 'host_id': resources.HOST_ID,
                'workspace': str(Path(workspace)), 'allowed_read_root': str(Path(workspace)),
                'configuration_sha256': 'a' * 64}

    def fixture(self):
        fixture = old_delivery.SaaSDeliveryTests('runTest')
        self.addCleanup(fixture.doCleanups)
        helper, service, run = fixture.state()
        temporary = TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        workspace = Path(temporary.name)
        service.o.registry = SimpleNamespace(workspace=workspace)
        run['context']['cognitive_resource_input'] = self.policy(workspace)
        return fixture, helper, service, run, workspace

    def test_large_required_source_reaches_same_canonical_owner_without_inline_ceiling(self):
        fixture, _, service, run, workspace = self.fixture()
        row = fixture.source(run)
        literal = row['result']['content']
        run['context']['operator_context']['required_long_text'] = 'Preserve operator literal. ' * 600
        call = fixture.call(service, run)
        self.assertNotIn('admission_failure', call)
        self.assertGreater(len(call['prompt']), 8000)
        self.assertEqual(call['provider'], 'SAAS')
        self.assertLess(call['transport_preflight']['characters'], 7000)
        self.assertEqual(call['transport_preflight']['api_envelope_validation'], 'PASS_PURE_OWNER_INPUT_VALIDATION')
        self.assertEqual(prompt_data(call['prompt'])['latest_tool_result']['result']['content'],literal)
        descriptor = call['cognitive_resource_input']
        self.assertEqual(resources.verify(descriptor, workspace=workspace)['model_delivery'], 'NOT_OBSERVED')
        request = saas_request(run, call)
        self.assertNotIn(literal, request['message'])
        adapter = CanonicalSaaSBroker.__new__(CanonicalSaaSBroker)
        adapter.workspace = workspace
        body = adapter._canonical_body(call['id'], {**request, 'binding_epoch': 1}, {}, run['conversation'])
        rendered = compile_cognitive_message(body['source'], body['context'], body['message'])
        self.assertEqual(rendered, request['message'])
        self.assertIn('sentinel_read', rendered)
        self.assertIn(resources.HOST_ID, rendered)
        self.assertEqual(saas_preflight(run, call)['compiled_sha256'], sha256(rendered.encode('utf-8')).hexdigest())
        self.assertNotIn('context_delivery', call, 'A materialized file is not an observed SaaS read')

    def test_missing_or_modified_resource_fails_before_real_broker_planning(self):
        fixture, _, service, run, workspace = self.fixture()
        call = fixture.call(service, run)
        descriptor = call['cognitive_resource_input']
        request = saas_request(run, call)
        path = Path(descriptor['directory']) / descriptor['chunks'][0]['name']
        path.write_bytes(b'{}')
        adapter = CanonicalSaaSBroker.__new__(CanonicalSaaSBroker); adapter.workspace = workspace
        with self.assertRaisesRegex(ValueError, 'COGNITIVE_RESOURCE_PART_CHANGED'):
            adapter._canonical_body(call['id'], {**request, 'binding_epoch': 1}, {}, run['conversation'])
        with self.assertRaises(ValueError):
            inputs.verify_call(run, call, workspace)

    def test_forged_input_or_mission_cannot_reuse_file_descriptor(self):
        fixture, _, service, run, _ = self.fixture(); call = fixture.call(service, run)
        for field in ('prompt', 'context_digest', 'provider'):
            forged = deepcopy(call)
            forged[field] = {'prompt': call['prompt'] + '\nchanged', 'context_digest': 'f' * 64, 'provider': 'LOCAL'}[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                saas_request(run, forged)
        changed = deepcopy(run); changed['id'] = 'another-mission'
        with self.assertRaises(ValueError): saas_request(changed, call)

    def test_resource_failure_is_zero_provider_invocation_not_unknown_or_retry(self):
        fixture, _, service, run, workspace = self.fixture()
        call = fixture.call(service, run)
        descriptor = call['cognitive_resource_input']
        (Path(descriptor['directory']) / descriptor['chunks'][0]['name']).unlink()
        invoked=[]
        owner=SimpleNamespace(registry=SimpleNamespace(workspace=workspace,
            get=lambda identifier:{'artifact':{'payload':run}}),
            invoke=lambda *args:invoked.append(args))
        result=ProblemModels(owner).submit(run,call)
        self.assertEqual(result['status'],'REJECTED')
        self.assertEqual(result['external_send_count'],0)
        self.assertEqual(result['inference_count'],0)
        self.assertEqual(invoked,[])

    def test_configuration_is_explicit_and_old_missions_are_not_rebound(self):
        with TemporaryDirectory() as directory:
            root = Path(directory); (root / 'configs').mkdir(); workspace = root / 'workspace'
            config = {'schema': inputs.CONFIG_SCHEMA, 'enabled': True,
                      'host_id': resources.HOST_ID, 'allowed_read_root': str(root)}
            (root / inputs.CONFIG).write_text(json.dumps(config), encoding='utf-8')
            self.assertIsNone(inputs.configuration(root, workspace, platform='posix'))
            policy = inputs.configuration(root, workspace, platform='nt')
            self.assertEqual(policy['workspace'], str(workspace))
            self.assertFalse(inputs.enabled({'context': {}}))
            with self.assertRaisesRegex(ValueError, 'NOT_READABLE'):
                inputs.configuration(root, root.parent / 'outside', platform='nt')

    def test_controlled_mission_reads_repairs_checks_and_publishes_with_shared_input_files(self):
        fixture = actual_mission.CognitiveMissionTests('runTest')
        self.addCleanup(fixture.doCleanups)
        with patch.object(inputs, 'configuration', side_effect=lambda root, workspace: self.policy(workspace)):
            helper, service, models, started = fixture.fixture(coordinator='SAAS')
        dispatched = []
        submit = models.submit
        def observed_submit(run, call):
            inputs.verify_call(run, call, helper.owner.registry.workspace)
            if call['provider'] == 'SAAS':
                self.assertLessEqual(saas_preflight(run, call)['characters'], 7000)
                self.assertIn('sentinel_read', saas_request(run, call)['message'])
            dispatched.append((call['provider'], call['purpose']))
            return submit(run, call)
        models.submit = observed_submit
        run, snapshots = fixture.drive(service, started)
        self.assertEqual(run['state'], 'RESULT_READY', str(run.get('defer')))
        self.assertEqual(run['source_effect'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertTrue(run['declared_outcome_verified'])
        self.assertFalse(run['goal_verified'])
        self.assertIn(('LOCAL', 'SOURCE_WORKER'), dispatched)
        self.assertIn(('SAAS', 'PLAN_REPAIR'), dispatched)
        for name in actual_mission.TARGETS:
            self.assertEqual((helper.root / name).read_text(), 'def appearance():\n    return "compass"\n')
        self.assertTrue(all(state['bound_subject'] == started['bound_subject'] for state in snapshots))
        self.assertTrue(all('cognitive_resource_input' in call for call in models.calls))


if __name__ == '__main__':
    unittest.main()
