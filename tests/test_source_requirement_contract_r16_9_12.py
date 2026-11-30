"""Versioned READ_RANGE port, whole-file SHA semantics and complete layout."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from lion_studio.communication_contracts import validate,PortValidationError
from lion_studio.development_fleet import plan_schema,COORDINATION_PROFILE
from lion_studio.development_fleet_routes import supported_schemas
from lion_studio.development_source_requirements import schema,normalize,field_layouts,SourceRequirementError
from lion_studio.store import digest
from test_plan_codec_r16_9_10 import pinned_run,plan
from test_fleet_route_upgrade_r16_9_5 import R16_9_4_SCHEMA


class SourceRequirementContractTests(unittest.TestCase):
    def sample(self):
        run=pinned_run();value=plan(run,end=11,nested=False)
        task=value['worker_tasks'][0];task['source_requirements'][0]['sha256']=run['source_pins'][0]['sha256']
        return run,task

    def test_new_schema_is_frozen_registered_and_contains_source_hash(self):
        port=plan_schema(COORDINATION_PROFILE,source_identities=True)
        self.assertEqual(port['properties']['worker_tasks']['items']['properties']['source_requirements'],schema())
        self.assertEqual(digest(port),'75b8fc39a45c334d47e4db2232940041378f412ddc10587ac252ff452cdfb045')
        self.assertIn(port,supported_schemas(COORDINATION_PROFILE))
        self.assertEqual(len(supported_schemas(COORDINATION_PROFILE)),4)

    def test_old_schema_is_unchanged_and_still_rejects_future_field(self):
        old=plan_schema(COORDINATION_PROFILE);self.assertEqual(old,R16_9_4_SCHEMA)
        self.assertEqual(digest(old),'064644bb0f4198ed855fd6d030b18e657dd87f9431109aec22da60a447a05558')
        run,task=self.sample()
        with self.assertRaises(PortValidationError):validate([task['source_requirements'][0]],old['properties']['worker_tasks']['items']['properties']['source_requirements'])

    def test_correct_hash_survives_normalization_without_modifying_proposal(self):
        run,task=self.sample();before=deepcopy(task);rows=normalize(run,task,0)
        self.assertEqual(task,before);self.assertEqual(rows[0]['sha256'],task['source_requirements'][0]['sha256'])
        self.assertEqual(rows[0]['start_line'],8);self.assertEqual(rows[0]['end_line'],11)

    def test_omitted_hash_is_bound_by_source_owner_without_model_inference(self):
        run,task=self.sample();task['source_requirements'][0].pop('sha256');rows=normalize(run,task,0)
        self.assertEqual(rows[0]['sha256'],run['source_pins'][0]['sha256']);self.assertNotIn('sha256',task['source_requirements'][0])

    def test_mismatched_absolute_hash_is_explicit_identity_error(self):
        run,task=self.sample();task['source_requirements'][0]['sha256']='b'*64
        with self.assertRaises(SourceRequirementError) as c:normalize(run,task,2)
        d=c.exception.diagnostic;self.assertEqual(d['code'],'FLEET_TASK_SOURCE_SHA256_MISMATCH')
        self.assertEqual(d['field_path'],'fleet_plan.worker_tasks/2.source_requirements/0.sha256')
        self.assertEqual(d['expected_sha256'],run['source_pins'][0]['sha256']);self.assertEqual(d['received_sha256'],'b'*64)

    def test_symbol_does_not_erase_explicit_mismatched_hash_or_range(self):
        run,task=self.sample();req=task['source_requirements'][0];req.update(sha256='b'*64,symbol='main')
        original=deepcopy(task)
        with self.assertRaisesRegex(SourceRequirementError,'FLEET_TASK_SOURCE_SHA256_MISMATCH'):normalize(run,task,0)
        self.assertEqual(task,original)

    def test_nonhex_hash_is_not_a_source_pin(self):
        run,task=self.sample();task['source_requirements'][0]['sha256']='z'*64
        with self.assertRaisesRegex(SourceRequirementError,'FLEET_TASK_SOURCE_SHA256_INVALID'):normalize(run,task,0)

    def test_uppercase_hash_is_not_silently_rewritten(self):
        run,task=self.sample();task['source_requirements'][0]['sha256']=run['source_pins'][0]['sha256'].upper()
        with self.assertRaisesRegex(SourceRequirementError,'FLEET_TASK_SOURCE_SHA256_INVALID'):normalize(run,task,0)

    def test_fragment_digest_does_not_replace_whole_file_identity(self):
        from hashlib import sha256
        run,task=self.sample();task['source_requirements'][0]['sha256']=sha256(run['source_baseline']['run_studio.py'].splitlines()[0].encode()).hexdigest()
        with self.assertRaisesRegex(SourceRequirementError,'FLEET_TASK_SOURCE_SHA256_MISMATCH'):normalize(run,task,0)

    def test_extra_executor_field_is_still_rejected_and_preserved(self):
        run,task=self.sample();task['source_requirements'][0]['execute']='shell'
        with self.assertRaises(PortValidationError) as c:normalize(run,task,0)
        self.assertEqual(c.exception.diagnostic['unexpected_fields'],['execute']);self.assertIn('execute',task['source_requirements'][0])

    def test_unpinned_path_never_selects_a_new_file(self):
        run,task=self.sample();task['source_requirements'][0]['path']='unselected.py'
        with self.assertRaisesRegex(SourceRequirementError,'OUTSIDE_SCOPE'):normalize(run,task,0)

    def test_layout_covers_every_object_including_step_and_requirement_fields(self):
        port=plan_schema(COORDINATION_PROFILE,source_identities=True);rows=field_layouts(port)
        self.assertEqual(len(rows),7)
        self.assertIn('$.worker_tasks[].source_requirements[]={end_line,kind,path,reason,sha256,start_line,symbol}',rows)
        self.assertTrue(any(row.startswith('$.steps[]=') for row in rows))
        reordered=deepcopy(port);reordered['properties']=dict(reversed(list(reordered['properties'].items())))
        self.assertEqual(field_layouts(reordered),rows)

if __name__=='__main__':unittest.main()
