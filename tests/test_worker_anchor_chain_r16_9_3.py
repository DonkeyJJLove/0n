"""Production owners and controlled HTTP: captured worker output to write/readback.

SaaS replies are controlled fixtures. No live model, account or real project
is changed by this suite. Historical final text is used without its reasoning.
"""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import test_outline_full_chain_r16_9_2 as chain
import test_fleet_r16_7 as fleet
from test_worker_anchor_r16_9_3 import captured
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_worker import intent_digest


class CapturedWorkerChainTests(unittest.TestCase):
    setUp = chain.OutlineFullChainTests.setUp
    base_setup = chain.OutlineFullChainTests.base_setup
    invoke = chain.OutlineFullChainTests.invoke
    wait_for = chain.OutlineFullChainTests.wait_for
    finish_jobs = chain.OutlineFullChainTests.finish_jobs
    local = chain.OutlineFullChainTests.local
    provider = chain.OutlineFullChainTests.provider
    prepare = chain.OutlineFullChainTests.prepare
    start = chain.OutlineFullChainTests.start
    read_until = chain.OutlineFullChainTests.read_until
    worker_plan = chain.OutlineFullChainTests.worker_plan
    outline_until_stopped = chain.OutlineFullChainTests.outline_until_stopped
    route_invocations = chain.OutlineFullChainTests.route_invocations

    def test_captured_escaped_reply_crosses_http_validation_saas_review_apply_and_readback(self):
        f = captured(); (self.root/'core.py').write_bytes(f['source'].encode('utf-8'))
        self.outline_finish = ['stop']
        def reply(result, body):
            if 'files' in prompt_data(body['messages'][-1]['content']):
                result['choices'][0]['message']['content'] = f['answer']
        self.model_response_hook = reply
        self.service.ensure_provider = lambda: {'state':'CANONICAL_NODE_READY'}
        prepared = self.prepare('captured-anchor-chain', description='Dodaj na końcu uruchomienia print z czasem uruchomienia programu.')
        self.start(prepared); ready = self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'], 'OUTLINE_READY', ready.get('reason'))
        self.start(ready)
        result = self.read_until(prepared['id'], {'CHANGES_APPLIED','WORKER_FAILED','REJECTED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION'})
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(len(self.http_model_calls), 2)  # one outline, one worker
        self.assertEqual(len(result['tasks']), 1)
        task = next(iter(result['tasks'].values()))
        self.assertEqual(task['state'], 'PROPOSED')
        generated = task['result']['generated']
        self.assertEqual(generated['model_output'], json.loads(f['answer']))
        self.assertEqual(generated['anchor_resolution'][0]['representation'], 'JSON_ESCAPES_ONE_LAYER')
        self.assertEqual(result['saas_review']['verdict'], 'APPROVE')
        self.assertEqual(result['completion_evidence']['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified'])
        actual = (self.root/'core.py').read_bytes()
        from hashlib import sha256
        self.assertEqual(sha256(actual).hexdigest(), '34060fbcfea1bae9ee21ee3132dc14fe23c7948fa899a70ed907fb4d78e65498')
        before = len(self.http_model_calls)
        for _ in range(3): self.service.observe(result['id'])
        self.assertEqual(len(self.http_model_calls), before)


class WorkerFailureStateTests(unittest.TestCase):
    setUp = fleet.FleetTests.setUp
    start = fleet.FleetTests.start
    until = fleet.FleetTests.until
    invoke = fleet.FleetTests.invoke
    wait_for = fleet.FleetTests.wait_for

    def ready(self,*args,**kwargs):
        # These historical assertions cover the old immediate rejection
        # contract. Bind that exact variant before owned registration/compile;
        # new-contract retry and continuation have separate explicit tests.
        from lion_studio.development_worker_frames import contract
        prepare=self.service.prepare
        def legacy_prepare(body):
            with patch('lion_studio.development_worker_frames.contract',
                    side_effect=lambda **options:contract()):
                return prepare(body)
        self.service.prepare=legacy_prepare
        return fleet.FleetTests.ready(self,*args,**kwargs)

    def invalid_worker(self, only_path=None):
        original = self.service.invoke
        def invoke(operation, args):
            value = original(operation, args)
            if operation == 'runtime.model.invoke' and args.get('instruction_profile') != 'LOCAL_TASK_OUTLINE_V1':
                data = prompt_data(args['message'])
                if only_path is None or data['files'][0]['path'] == only_path:
                    output = json.loads(value['answer']); output['changes'][0]['old_text'] = 'anchor absent from source'
                    value['answer'] = json.dumps(output)
            return value
        self.service.invoke = invoke

    def test_failed_validation_keeps_proposal_stops_drone_and_skips_dependent_task(self):
        run = self.ready(two=True); self.invalid_worker(); self.start(run)
        result = self.until(run['id'], {'WORKER_FAILED','CHANGES_APPLIED','REJECTED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'], 'WORKER_FAILED', result.get('reason'))
        task = result['tasks']['t1']
        self.assertEqual(task['state'], 'FAILED')
        self.assertEqual(task['failure']['inference_outcome'], 'RETURNED')
        self.assertEqual(task['failure']['anchor']['status'], 'NOT_FOUND')
        self.assertEqual(task['failure']['anchor']['path'], 'core.py')
        self.assertEqual(task['failure']['anchor']['edit_index'], 0)
        self.assertFalse(task['failure']['automatic_retry'])
        self.assertTrue(task['rejected_proposal']['runtime_model_receipt'])
        self.assertEqual(result['tasks']['t2']['state'], 'SKIPPED')
        drones = {d['id']:d['state'] for d in result['logical_fleet']}
        self.assertEqual(drones['drone:builder-01'], 'FAILED')
        self.assertEqual(drones['drone:builder-02'], 'SKIPPED')
        saved = self.registry.get(run['id']+':fleet:drone:builder-01')['artifact']
        self.assertEqual(saved['payload']['state'], 'FAILED')
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)
        self.assertFalse(result.get('review_transport'))
        for _ in range(3): self.service.observe(run['id'])
        self.assertEqual(len(self.local_calls), 1)

    def test_parallel_completed_proposal_survives_peer_failure_without_any_write(self):
        self.ready(); (self.root/'other.py').write_text('other = 2\n', encoding='utf-8')
        selected = [self.service.source.read(path) for path in ('core.py','other.py')]
        run = self.service.prepare({'id':'parallel-anchor-failure','execution_mode':'IMPLEMENT',
            'description':'Dodaj komentarz: test','ref':{'kind':'SOURCE_FILE','id':'core.py'},
            'source_selection':[{'path':row['path'],'sha256':row['sha256']} for row in selected],
            'budget':{'max_parallel':2}})['run']
        original_plan = self.owner.plan_factory
        def plan(data):
            value = original_plan(data); task = value['worker_tasks'][0]
            task['order'].update(request_id=run['id'], intent_digest=intent_digest(run))
            second = deepcopy(task); second.update(id='t2', drone_id='drone:builder-02', depends_on=[])
            second['order']['source_refs'] = ['other.py']; value['worker_tasks'].append(second)
            return value
        self.owner.plan_factory = plan
        self.invalid_worker('core.py'); self.start(run)
        result = self.until(run['id'], {'WORKER_FAILED','CHANGES_APPLIED','REJECTED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'], 'WORKER_FAILED', result.get('reason'))
        self.assertEqual(result['tasks']['t1']['state'], 'FAILED')
        self.assertEqual(result['tasks']['t2']['state'], 'PROPOSED')
        self.assertTrue(result['tasks']['t2']['result']['generated']['anchor_resolution'])
        self.assertEqual(len(self.local_calls), 2)
        self.assertFalse(result.get('review_transport'))
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)
        self.assertEqual((self.root/'other.py').read_text(encoding='utf-8'), 'other = 2\n')


if __name__ == '__main__': unittest.main()
