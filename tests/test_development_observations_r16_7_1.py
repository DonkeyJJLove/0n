from copy import deepcopy
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.development_observations import DevelopmentObservations
from lion_studio.development_plan_format import parse_plan
from lion_studio.development_fleet import plan_schema
from lion_studio.communication_contracts import validate
from lion_studio.store import digest

class PlanFormatTests(unittest.TestCase):
    def test_exact_failed_native_response_keeps_all_values_and_validates_after_narrow_conversion(self):
        raw=(Path(__file__).parent/'fixtures/native_plan_format_r16_7_1.json').read_text(encoding='utf-8')
        original=json.loads(raw)
        with self.assertRaisesRegex(ValueError,'PORT_TYPE'):validate(original,plan_schema())
        value,receipt=parse_plan(raw);validate(value,plan_schema())
        self.assertEqual(len(receipt['changes']),11)
        self.assertEqual(receipt['original_value_digest'],digest(original))
        for before,after in zip(original['steps'],value['steps']):self.assertEqual(after['verification'],[before['verification']])
        for before,after in zip(original['worker_tasks'],value['worker_tasks']):
            self.assertEqual(after['order']['verification'],[before['order']['verification']])
            self.assertEqual(after['depends_on'],before['depends_on'])
            self.assertEqual(after['order']['source_refs'],before['order']['source_refs'])
        self.assertIsInstance(original['steps'][0]['verification'],str)

    def test_objects_numbers_and_scope_are_not_inferred_or_coerced(self):
        value,receipt=parse_plan('{"worker_tasks":[{"order":{"verification":{"PASS":true},"source_refs":"core.py"}}]}')
        self.assertEqual(receipt['changes'],[])
        self.assertEqual(value['worker_tasks'][0]['order']['source_refs'],'core.py')
        with self.assertRaises(ValueError):validate(value,plan_schema())

    def test_duplicate_keys_and_nonfinite_values_are_rejected(self):
        for raw in ['{"schema":"a","schema":"b"}','{"number":NaN}']:
            with self.assertRaises(ValueError):parse_plan(raw)

class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.workspace=Path(self.temp.name);self.owner=DevelopmentObservations(self.workspace)
        self.run={'id':'run-next','state':'SUBMITTED','local_runtime_binding':{'binding_digest':'a'*64},'budget':{'max_seconds':600}}
    def sample(self,key,started,ended,status='DELIVERED',binding='a'*64):
        self.owner.begin('run-old',key,'SAAS_PLAN','SAAS',binding,started,600)
        self.owner.finish(key,status,completed=ended)
    def test_mean_percentile_and_conditional_remaining_use_completed_samples(self):
        self.sample('one',100,110);self.sample('two',130,160)
        self.owner.begin(self.run['id'],'active','SAAS_PLAN','SAAS','a'*64,200,600)
        with patch('lion_studio.development_observations.time.time',return_value=220):data=self.owner.view(self.run)
        reference=data['references'][0]
        self.assertEqual(reference['sample_count'],2);self.assertEqual(reference['mean_seconds'],20)
        self.assertEqual(reference['median_seconds'],20);self.assertEqual(reference['p90_seconds'],30)
        self.assertEqual(data['active'][0]['estimated_remaining_seconds'],10)
        with patch('lion_studio.development_observations.time.time',return_value=235):data=self.owner.view(self.run)
        self.assertIsNone(data['active'][0]['estimated_remaining_seconds']);self.assertTrue(data['active'][0]['past_observed_range'])
    def test_failures_timeouts_different_bindings_and_over_budget_results_do_not_bias_reference(self):
        self.sample('good',100,120);self.sample('fail',100,500,'FAILED');self.sample('timeout',100,700,'TIMED_OUT')
        self.sample('other',100,600,binding='b'*64);self.sample('late',100,1000)
        reference=next(x for x in self.owner.view(self.run)['references'] if x['stage']=='SAAS_PLAN')
        self.assertEqual(reference['mean_seconds'],20);self.assertEqual(reference['sample_count'],1)
        self.assertEqual(reference['failed_count'],2);self.assertEqual(reference['excluded_count'],3)
    def test_poll_and_restart_do_not_add_samples_or_change_bound_budget(self):
        self.sample('good',100,120);self.owner.snapshot(self.run)
        baseline=deepcopy(self.run);first=self.owner.view(self.run)
        for _ in range(4):self.owner.snapshot(self.run);self.owner.view(self.run)
        restarted=DevelopmentObservations(self.workspace).view(self.run)
        self.assertEqual(first['event_count'],restarted['event_count']);self.assertEqual(self.run,baseline)
        self.owner.finish('good','DELIVERED',completed=500)
        reference=next(x for x in restarted['references'] if x['stage']=='SAAS_PLAN')
        self.assertEqual(reference['sample_count'],1);self.assertEqual(reference['mean_seconds'],20)
    def test_cancellation_closes_active_timing_without_success_sample(self):
        self.owner.begin(self.run['id'],'active','SAAS_PLAN','SAAS','a'*64,100,600)
        self.run.update(state='CANCELLED',ended_unix=110);self.owner.snapshot(self.run)
        self.owner.finish('active','DELIVERED',completed=120)
        data=self.owner.view(self.run);self.assertEqual(data['counts']['failed'],1)
        self.assertEqual(data['references'][0]['sample_count'],0);self.assertEqual(data['active'],[])
    def test_archived_broker_timestamps_seed_history_without_submission_or_duplicate(self):
        folder=self.workspace/'holomosaic';folder.mkdir();file=folder/'broker.sqlite3'
        doc={'id':'request-history','state':'DELIVERED','created_at':'2026-10-20T15:16:26+00:00','completed_at':'2026-10-20T15:20:32+00:00',
            'canonical_plan_runtime_binding':{'binding_digest':'a'*64},'artifacts':[],
            'source':{'communication':{'fleet_ref':'old:fleet','stage':'plan'}}}
        with closing(sqlite3.connect(file)) as db, db:
            db.execute('CREATE TABLE hm_exchanges(body TEXT)');db.execute('INSERT INTO hm_exchanges VALUES(?)',(json.dumps(doc),))
        before=file.read_bytes();self.owner.import_broker_history();self.owner.import_broker_history()
        self.assertEqual(file.read_bytes(),before)
        reference=next(x for x in self.owner.view(self.run)['references'] if x['stage']=='SAAS_PLAN')
        self.assertEqual(reference['sample_count'],1);self.assertEqual(reference['mean_seconds'],246)
