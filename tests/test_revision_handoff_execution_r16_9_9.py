"""Captured repair need through HTTP providers, checks and source owners.

Only provider answers are controlled fixtures. This test never contacts a real
model, sends a SaaS message or writes to the installed user project.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import test_outline_execution_r16_9_6 as chain
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_worker import intent_digest
from lion_studio.store import digest


class CapturedRevisionHandoffTests(unittest.TestCase):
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
    configure_summary = chain.CapturedOutlineExecutionTests.configure_summary
    accept_captured_outline = chain.CapturedOutlineExecutionTests.accept_captured_outline
    continue_to_stop = chain.CapturedOutlineExecutionTests.continue_to_stop

    def configure_captured_revision(self, identifier='captured-range-repair-1699'):
        fixture = json.loads((Path(__file__).parent / 'fixtures' /
            'revision_source_gap_r16_9_9.json').read_text(encoding='utf-8'))
        captured = fixture['run']
        self.assertEqual(captured['candidate_round'], 2)
        self.assertEqual(captured['state'], 'NEEDS_SOURCE')
        self.assertEqual(captured['tasks']['t1']['worker_output']['attempts'], [])
        first = captured['candidate_history'][0]
        bad = first['candidate_changes'][0]['content']
        self.assertEqual(sha256(bad.encode()).hexdigest(),
            '3fb00556f7ae2cff55649bbb7378b265b42b00fd62632ac979767c5904b4070e')

        prepared = self.configure_summary(identifier)
        self.assertEqual(self.before, captured['source_baseline']['run_studio.py'])
        self.independent_plan = deepcopy(captured['result'])
        order = self.independent_plan['worker_tasks'][0]['order']
        order.update(request_id=prepared['id'], intent_digest=intent_digest(prepared))
        expected_plan = deepcopy(self.independent_plan)
        self.repair_model_inputs = []
        self.review_inputs = []
        plan_cache = {}
        review_cache = {}

        def plan(data):
            pin = digest(data)
            if plan_cache:
                self.assertIn(pin, plan_cache, 'Readback cannot change the planning context')
            if pin not in plan_cache:
                self.saas_plan_inputs.append(deepcopy(data))
                plan_cache[pin] = deepcopy(self.independent_plan)
            return deepcopy(plan_cache[pin])

        def model(result, body):
            data = prompt_data(body['messages'][-1]['content'])
            if 'files' not in data:
                result['choices'][0]['message']['content'] = self.answer
                return
            self.repair_model_inputs.append(deepcopy(data))
            self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.before.encode())
            self.assertEqual(len(data['files']), 1)
            source = data['files'][0]
            if len(self.repair_model_inputs) == 1:
                self.assertEqual(source['content'], self.before)
                candidate = bad
            else:
                self.assertEqual(len(self.repair_model_inputs), 2, 'No extra repair inference')
                self.assertEqual(source['content'], bad, 'Repair must see the verified rejected candidate')
                candidate = self.after
            result['choices'][0]['message']['content'] = json.dumps({
                'changes': [{'source_index': 0, 'old_text': source['content'], 'new_text': candidate}],
                'more': False}, ensure_ascii=False)

        def review(data, pin):
            # The controlled transport may read the same stored event again.
            # Preserve its exact reply instead of treating readback as a new
            # review. Only distinct candidate packages count as new reviews.
            if pin in review_cache:
                context, reply = review_cache[pin]
                self.assertEqual(context, digest(data))
                return deepcopy(reply)
            self.review_inputs.append(deepcopy(data))
            self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.before.encode())
            if len(self.review_inputs) == 1:
                value = deepcopy(first['saas_review'])
                value.update(request_id=data['request_id'], review_digest=pin)
            else:
                self.assertEqual(len(self.review_inputs), 2, 'One review for each candidate')
                value = {'schema': 'lion.source-worker-review/v1', 'request_id': data['request_id'],
                    'review_digest': pin, 'verdict': 'APPROVE',
                    'summary': 'Controlled review after independent registered nine-case checks.',
                    'findings': [], 'unverified': []}
            review_cache[pin] = (digest(data), deepcopy(value))
            return value

        self.model_response_hook = model
        self.owner.plan_factory = plan
        self.owner.review_factory = review
        return prepared, captured, bad, expected_plan

    def test_captured_absolute_range_survives_review_repair_and_nine_case_acceptance(self):
        prepared, captured, bad, expected_plan = self.configure_captured_revision()
        ready = self.accept_captured_outline(prepared)
        result = self.continue_to_stop(ready)

        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(result['candidate_round'], 2)
        self.assertEqual(result['result'], expected_plan, 'Original model plan is immutable')
        self.assertEqual(result['task_source_requirements'], captured['task_source_requirements'])
        self.assertEqual(len(self.repair_model_inputs), 2)
        self.assertEqual(len(self.saas_plan_inputs), 1, 'No repeated SaaS planning')
        planning_posts = [i for i in range(len(self.owner.chats))
            if 'schema=lion.fleet-implementation-plan/' in self.owner.prompt(i)
            and 'fragment' not in prompt_data(self.owner.prompt(i))]
        self.assertEqual(len(planning_posts), 1, 'One actual planning transport request')
        self.assertEqual(len(self.review_inputs), 2)
        self.assertEqual(len(self.http_model_calls), 3)  # outline and two distinct worker rounds
        self.assertEqual(result['deadline_unix'], ready['deadline_unix'])
        archived = result['candidate_history'][0]
        self.assertEqual(archived['candidate_changes'][0]['content'], bad)
        failed = archived['behavior_verification']
        self.assertEqual(failed['status'], 'FAIL')
        self.assertEqual(sum(row['status'] == 'FAIL' for row in failed['cases']), 2)
        self.assertEqual(archived['saas_review']['verdict'], 'REJECT')
        self.assertEqual(result['behavior_verification']['status'], 'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']), 9)
        self.assertTrue(all(row['status'] == 'PASS' for row in result['behavior_verification']['cases']))
        self.assertEqual(result['saas_review']['verdict'], 'APPROVE')
        self.assertEqual(result['review_package']['data']['plan_verification']['unresolved'], [])
        self.assertEqual(result['completion_evidence']['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified'])
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.after.encode())
        previous = archived['tasks']['t1']['worker_output']['attempts'][0]['identity']['invocation_id']
        current = result['tasks']['t1']['worker_output']['attempts'][0]['identity']['invocation_id']
        self.assertNotEqual(previous, current)
        self.assertEqual(len(result['tasks']['t1']['worker_output']['attempts']), 1)
        self.assertEqual(result['review_package']['data']['plan_verification']['candidate_digest'],
            digest(result['candidate_changes']))


if __name__ == '__main__':
    unittest.main()
