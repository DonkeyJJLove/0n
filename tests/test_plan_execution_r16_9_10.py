"""Captured plan dialect through real owners and inert HTTP provider answers.

The copied incident is data, never activation. Each test prepares and explicitly
starts a fresh isolated program, using production LOCAL journals, canonical SaaS
transport envelopes, verification runners and source owners. No live provider or
installed project is contacted.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import test_outline_execution_r16_9_6 as chain
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_plan_format import PLAN_CODEC_POLICY, plan_codec_contract
from lion_studio.development_worker import intent_digest
from lion_studio.store import digest


class CapturedPlanExecutionTests(unittest.TestCase):
    setUp = chain.CapturedOutlineExecutionTests.setUp
    base_setup = chain.CapturedOutlineExecutionTests.base_setup
    invoke = chain.CapturedOutlineExecutionTests.invoke
    local = chain.CapturedOutlineExecutionTests.local
    provider = chain.CapturedOutlineExecutionTests.provider
    start = chain.CapturedOutlineExecutionTests.start
    read_until = chain.CapturedOutlineExecutionTests.read_until
    worker_plan = chain.CapturedOutlineExecutionTests.worker_plan
    route_invocations = chain.CapturedOutlineExecutionTests.route_invocations
    outline_until_stopped = chain.CapturedOutlineExecutionTests.outline_until_stopped
    wait_for = chain.CapturedOutlineExecutionTests.wait_for
    finish_jobs = chain.CapturedOutlineExecutionTests.finish_jobs

    def configure_incident(self, identifier, *, revision=False):
        folder = Path(__file__).parent / 'fixtures'
        self.fixture = json.loads((folder / 'fleet_plan_incident_r16_9_10.json').read_text(encoding='utf-8'))
        captured = self.fixture['run']
        self.before = captured['source_baseline']['run_studio.py']
        self.assertEqual(sha256(self.before.encode()).hexdigest(),
            'a77c81b68101db20ec5c1bb89378967b8c322802932b53c85176efc39860169a')
        self.assertEqual(len(self.before.splitlines()), 11)
        self.assertTrue(self.before.endswith('\n'))
        self.outline = deepcopy(captured['task_outline']['proposal'])
        self.answer = json.dumps(self.outline, ensure_ascii=False)
        launcher = json.loads((folder / 'launcher_rejected_r16_7_9.json').read_text(encoding='utf-8'))
        self.assertEqual(launcher['before'], self.before)
        self.after = launcher['second'].replace('    try:', '    outcome = "SUCCESS"\n    try:', 1)
        old_gap = json.loads((folder / 'revision_source_gap_r16_9_9.json').read_text(encoding='utf-8'))
        self.bad = old_gap['run']['candidate_history'][0]['candidate_changes'][0]['content']
        self.guard_at = self.before.index('if __name__ == "__main__":')
        self.assertEqual(self.after[:self.guard_at], self.before[:self.guard_at])
        self.assertEqual(self.bad[:self.guard_at], self.before[:self.guard_at])
        (self.root / 'run_studio.py').write_bytes(self.before.encode())
        self.outline_finish = ['stop']
        self.worker_inputs = []
        self.saas_plan_inputs = []
        self.review_inputs = []
        plan_cache = {}
        review_cache = {}

        def model(result, body):
            data = prompt_data(body['messages'][-1]['content'])
            self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.before.encode(),
                'LOCAL proposal must not write the source')
            if 'files' not in data:
                self.assertEqual(data['description'], captured['description'])
                result['choices'][0]['message']['content'] = self.answer
                return
            self.worker_inputs.append(deepcopy(data))
            self.assertEqual(len(data['files']), 1)
            source = data['files'][0]
            count = len(self.worker_inputs)
            expected_before = self.bad if revision and count == 2 else self.before
            self.assertEqual(source['content'], expected_before[self.guard_at:])
            self.assertLessEqual(count, 2 if revision else 1, 'No extra inference for plan decoding')
            candidate = self.bad if revision and count == 1 else self.after
            # The selected guard is replaced exactly, so the original guard's
            # boundaries have a proven image for the separately declared R2.
            result['choices'][0]['message']['content'] = json.dumps({
                'changes': [{'source_index': 0,
                    'old_text': source['content'],
                    'new_text': candidate[self.guard_at:]}],
                'more': False}, ensure_ascii=False)

        self.model_response_hook = model
        prepared = self.service.prepare({'id': identifier, 'execution_mode': 'IMPLEMENT',
            'description': captured['description'],
            'ref': {'kind': 'SOURCE_FILE', 'id': 'run_studio.py'},
            'source_selection': [{'path': 'run_studio.py',
                'sha256': self.service.source.read('run_studio.py')['sha256']}]})['run']
        self.assertEqual(prepared['plan_codec_policy'], PLAN_CODEC_POLICY)
        self.assertEqual(prepared['plan_codec_contract'], plan_codec_contract())
        self.assertEqual(prepared['planning_data']['plan_codec_contract'], plan_codec_contract())
        self.assertEqual(prepared['program']['binding']['context_digest'],
            digest(self.service.fleet.worker_context(prepared)))
        self.assertIn('LPCL_VERSION=1.2', prepared['program']['canonical_source'])
        self.assertIn('criteria-sha256:' + prepared['program']['binding']['criteria_digest'],
            prepared['program']['canonical_source'])
        self.raw_plan = deepcopy(captured['plan_proposal'])
        self.raw_plan['worker_tasks'][0]['order'].update(
            request_id=prepared['id'], intent_digest=intent_digest(prepared))
        self.assertIn('source_requirements', self.raw_plan['worker_tasks'][0]['order'])
        self.assertNotIn('source_requirements', self.raw_plan['worker_tasks'][0])
        self.expected_plan = deepcopy(self.raw_plan)
        task = self.expected_plan['worker_tasks'][0]
        task['source_requirements'] = task['order'].pop('source_requirements')
        task['source_requirements'][0]['end_line'] = 11

        def plan(data):
            pin = digest(data)
            if plan_cache:
                self.assertIn(pin, plan_cache, 'Readback cannot alter the exact planning context')
            if pin not in plan_cache:
                self.saas_plan_inputs.append(deepcopy(data))
                plan_cache[pin] = deepcopy(self.raw_plan)
            return deepcopy(plan_cache[pin])

        def review(data, pin):
            if pin in review_cache:
                context, value = review_cache[pin]
                self.assertEqual(context, digest(data))
                return deepcopy(value)
            self.review_inputs.append(deepcopy(data))
            self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.before.encode(),
                'Source stays original until owner admission after review')
            rejection = revision and len(self.review_inputs) == 1
            value = {'schema': 'lion.source-worker-review/v1', 'request_id': data['request_id'],
                'review_digest': pin, 'verdict': 'REJECT' if rejection else 'APPROVE',
                'summary': 'Controlled review of independent nine-case launcher observations.',
                'findings': ['SystemExit(None/0) must remain SUCCESS; independent cases failed.'] if rejection else [],
                'unverified': []}
            review_cache[pin] = (digest(data), deepcopy(value))
            return value

        self.owner.plan_factory = plan
        self.owner.review_factory = review
        self.service.ensure_provider = lambda: self.provider_calls.append('EXPLICIT_SAAS_START') or {'state': 'CANONICAL_NODE_READY'}
        return prepared

    def accept_outline(self, prepared):
        self.start(prepared)
        ready = self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'], 'OUTLINE_READY', ready.get('reason'))
        self.assertEqual(len(self.http_model_calls), 1)
        observed = ready['task_outline']
        self.assertEqual(observed['proposal'], self.outline)
        self.assertEqual(observed['authority_effect'], 'NONE')
        self.assertEqual(observed['source_write_count'], 0)
        self.assertEqual(len(observed['semantic_findings']), 1)
        self.assertEqual(observed['semantic_findings'][0]['code'], 'COORDINATION_OUTPUT_DESTINATION_KIND')
        self.assertEqual(observed['semantic_findings'][0]['path'], 'needs/0')
        self.assertEqual(self.outline['needs'][1]['path'], 'studio_launch.log')
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)
        self.assertEqual(self.provider_calls, [])
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.before.encode())
        self.assertFalse((self.root / 'studio_launch.log').exists())
        routed = self.route_invocations()
        self.assertEqual(routed[0][1]['result']['answer'], self.answer)
        self.assertEqual(routed[0][1]['result']['finish_reason'], 'stop')
        return ready

    def finish_incident(self, ready, *, revision=False):
        self.start(ready)
        result = self.read_until(ready['id'], {'CHANGES_APPLIED', 'REJECTED', 'WORKER_FAILED', 'BLOCKED',
            'OUTCOME_UNKNOWN', 'NEEDS_SOURCE', 'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION', 'NEEDS_DECISION'})
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(result['plan_proposal'], self.raw_plan)
        self.assertEqual(result['plan_effective_proposal'], self.expected_plan)
        self.assertEqual(result['result'], self.expected_plan)
        self.assertEqual(json.loads(result['raw_response']), self.raw_plan)
        receipt = result['plan_format']
        self.assertEqual(receipt['policy'], PLAN_CODEC_POLICY)
        self.assertEqual(receipt['raw_plan_digest'], digest(self.raw_plan))
        self.assertEqual(receipt['effective_plan_digest'], digest(self.expected_plan))
        self.assertEqual(len(receipt['changes']), 2)
        self.assertEqual(receipt['changes'][0]['operation'], 'LIFT_ORDER_SOURCE_REQUIREMENTS_TO_TASK')
        # Only the notation changes; the exact selected guard bytes and all
        # actual source/capability/verification requirements remain intact.
        evidence = receipt['changes'][1]
        self.assertEqual(evidence['source_sha256'], sha256(self.before.encode()).hexdigest())
        self.assertEqual(evidence['operation'], 'ZERO_WIDTH_TERMINAL_EDITOR_LINE')
        self.assertEqual(evidence['requested_range'], [8, 12])
        self.assertEqual(evidence['effective_range'], [8, 11])
        self.assertEqual(evidence['original_selected_bytes_sha256'],
            evidence['effective_selected_bytes_sha256'])
        self.assertEqual(evidence['effective_selected_bytes_sha256'],
            sha256(self.before[self.guard_at:].encode()).hexdigest())
        self.assertEqual(evidence['selected_bytes'], len(self.before[self.guard_at:].encode()))
        self.assertEqual(result['task_source_requirements']['t1'][0]['start_line'], 8)
        self.assertEqual(result['task_source_requirements']['t1'][0]['end_line'], 11)
        self.assertEqual(result['task_source_requirements']['t1'][0]['sha256'], sha256(self.before.encode()).hexdigest())
        self.assertEqual(result['result']['needs'][1]['destination'], 'STDOUT')
        self.assertNotIn('path', result['result']['needs'][1])
        self.assertEqual(len(self.saas_plan_inputs), 1)
        sent = self.saas_plan_inputs[0]
        self.assertEqual(sent['description'], self.fixture['run']['description'])
        self.assertEqual(sent['local_task_outline']['proposal'], self.outline)
        self.assertEqual(sent['local_task_outline']['semantic_findings'], ready['task_outline']['semantic_findings'])
        self.assertIn('NOT_WRITE_AUTHORITY', sent['local_task_outline']['qualification'])
        self.assertFalse(sent['execution_capabilities']['create_file'])
        self.assertFalse(sent['execution_capabilities']['run_arbitrary_commands'])
        planning_posts = [i for i in range(len(self.owner.chats))
            if 'schema=lion.fleet-implementation-plan/' in self.owner.prompt(i)
            and 'fragment' not in prompt_data(self.owner.prompt(i))]
        self.assertEqual(len(planning_posts), 1, 'Codec cannot make a new SaaS request')
        self.assertEqual(self.provider_calls, ['EXPLICIT_SAAS_START'])
        self.assertEqual(result['deadline_unix'], ready['deadline_unix'])
        self.assertEqual(result['source_pins'], ready['source_pins'])
        self.assertEqual(result['behavior_verification']['status'], 'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']), 9)
        self.assertTrue(all(row['status'] == 'PASS' for row in result['behavior_verification']['cases']))
        self.assertEqual(result['review_package']['data']['plan_verification']['unresolved'], [])
        self.assertEqual(result['saas_review']['verdict'], 'APPROVE')
        self.assertEqual(result['completion_evidence']['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified'])
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.after.encode())
        self.assertFalse((self.root / 'studio_launch.log').exists())
        self.assertFalse((self.root / 'monitor_run_studio.py').exists())
        archive = self.registry.get(result['id'] + ':plan')['artifact']['payload']
        self.assertEqual(archive['raw_proposal'], self.raw_plan)
        self.assertEqual(archive['effective_proposal'], self.expected_plan)
        self.assertEqual(archive['proposal'], self.expected_plan)
        self.assertEqual(archive['format'], result['plan_format'])
        self.assertEqual(len(self.worker_inputs), 2 if revision else 1)
        self.assertEqual(len(self.http_model_calls), 3 if revision else 2)
        self.assertEqual(len(self.review_inputs), 2 if revision else 1)
        count = len(self.http_model_calls)
        for _ in range(3): self.service.observe(result['id'])
        self.assertEqual(len(self.http_model_calls), count, 'Readback cannot replay a completed worker')
        return result

    def test_captured_layout_and_terminal_editor_line_reach_checks_review_owner_write_and_readback(self):
        prepared = self.configure_incident('captured-plan-codec-16910')
        result = self.finish_incident(self.accept_outline(prepared))
        self.assertEqual(result['candidate_round'], 1)
        self.assertEqual(result['candidate_history'], [])

    def test_unrelated_order_field_is_preserved_and_rejected_before_worker_dispatch(self):
        prepared = self.configure_incident('captured-plan-codec-extra-16910')
        self.raw_plan['worker_tasks'][0]['order']['unexpected_executor'] = 'subprocess'
        ready = self.accept_outline(prepared)
        self.start(ready)
        result = self.read_until(ready['id'], {'CHANGES_APPLIED', 'REJECTED', 'WORKER_FAILED',
            'BLOCKED', 'OUTCOME_UNKNOWN', 'NEEDS_SOURCE', 'NEEDS_CAPABILITY'})
        self.assertEqual(result['state'], 'REJECTED', result.get('reason'))
        self.assertEqual(result['reason'], 'PORT_EXTRA: fleet_plan.worker_tasks/0.order; unexpected=unexpected_executor')
        self.assertEqual(result['plan_validation_failure']['unexpected_fields'], ['unexpected_executor'])
        self.assertEqual(result['plan_proposal'], self.raw_plan)
        self.assertEqual(json.loads(result['raw_response']), self.raw_plan)
        self.assertEqual(result['plan_effective_proposal']['worker_tasks'][0]['order']['unexpected_executor'],
            'subprocess', 'Codec must preserve unknown fields for strict port validation')
        self.assertEqual(len(self.saas_plan_inputs), 1)
        self.assertEqual(len(self.http_model_calls), 1, 'Only the LOCAL outline may have executed')
        self.assertEqual(self.worker_inputs, [])
        self.assertEqual(self.review_inputs, [])
        self.assertFalse(result.get('candidate_changes'))
        self.assertFalse(result.get('result'))
        self.assertEqual(result['source_effect'], 'NONE')
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.before.encode())
        self.assertFalse((self.root / 'studio_launch.log').exists())
        self.assertFalse((self.root / 'monitor_run_studio.py').exists())

    def test_decoded_original_guard_requirement_survives_rejected_candidate_and_revision_mapping(self):
        prepared = self.configure_incident('captured-plan-codec-revision-16910', revision=True)
        result = self.finish_incident(self.accept_outline(prepared), revision=True)
        self.assertEqual(result['candidate_round'], 2)
        self.assertEqual(len(result['candidate_history']), 1)
        archived = result['candidate_history'][0]
        self.assertEqual(archived['candidate_changes'][0]['content'], self.bad)
        self.assertEqual(archived['behavior_verification']['status'], 'FAIL')
        self.assertEqual(sum(row['status'] == 'FAIL' for row in archived['behavior_verification']['cases']), 2)
        self.assertEqual(archived['saas_review']['verdict'], 'REJECT')
        original = result['revision_source_context']['task_receipts']['t1'][0]['original']
        self.assertEqual((original['start_line'], original['end_line']), (8, 11))
        self.assertEqual(result['task_source_requirements']['t1'][0], original)
        self.assertEqual(self.worker_inputs[1]['files'][0]['content'], self.bad[self.guard_at:])
        self.assertNotEqual(archived['tasks']['t1']['worker_output']['attempts'][0]['identity']['invocation_id'],
            result['tasks']['t1']['worker_output']['attempts'][0]['identity']['invocation_id'])


if __name__ == '__main__': unittest.main()
