"""Versioned lossless plan decoding; no provider invocation or owner writes."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from lion_studio.communication_contracts import validate
from lion_studio.development_fleet import COORDINATION_PROFILE, plan_schema
from lion_studio.development_plan_format import (
    PLAN_CODEC_POLICY, PlanCodecError, decode_plan, parse_plan,
    plan_codec_contract, validate_plan_codec,
)
from lion_studio.development_sources import _source_lines, projected_file
from lion_studio.development_worker import intent_digest, worker_prompt_preflight
from lion_studio.store import digest


LAUNCHER = '''"""Run this file in PyCharm or: python run_studio.py"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from lion_studio.server import main

if __name__ == "__main__":
    # Keep Studio separate from LION services forwarded by WSL on 8765/8766.
    # Explicit CLI/PyCharm parameters still override this launcher default.
    main(["--port", "18765", *sys.argv[1:]])
'''


def pinned_run(text=LAUNCHER):
    pin = {'path': 'run_studio.py', 'sha256': sha256(text.encode()).hexdigest(),
           'bytes': len(text.encode()), 'readonly': False}
    row = {'text': text, 'sha256': pin['sha256'], 'bytes': pin['bytes']}
    return {'id': 'development-codec', 'description': 'Monitor launch duration',
            'source_pins': [pin], 'source_baseline': {pin['path']: text},
            'planning_data': {'source_package': [projected_file(pin['path'], row, '', len(text) + 1)]},
            'plan_codec_policy': PLAN_CODEC_POLICY, 'plan_codec_contract': plan_codec_contract(),
            'source_writable': True, 'coordination_profile': COORDINATION_PROFILE,
            'context_policy': 'PINNED_SOURCE_WINDOWS_V1', 'prompt_language': 'LPCL/1.2'}


def plan(run, start=8, end=12, *, nested=True):
    task = {'id': 't1', 'drone_id': 'drone:builder-01', 'depends_on': [],
            'order': {'schema': 'lion.source-worker-order/v1', 'request_id': run['id'],
                      'intent_digest': intent_digest(run), 'worker_ref': 'worker.source.local',
                      'instruction': 'Preserve argv and exceptions; report duration on stdout.',
                      'source_refs': ['run_studio.py'], 'verification': ['Preserve launch behavior.']}}
    target = task['order'] if nested else task
    target['source_requirements'] = [{'kind': 'READ_RANGE', 'path': 'run_studio.py',
                                      'start_line': start, 'end_line': end,
                                      'reason': 'Read the complete existing main branch.'}]
    return {'schema': 'lion.fleet-implementation-plan/v2', 'title': 'Launch monitoring',
            'summary': 'Measure the existing launcher; stdout only.', 'unknowns': [], 'changes': [],
            'needs': [{'kind': 'OUTPUT_ARTIFACT', 'destination': 'STDOUT', 'reason': 'Duration result.'}],
            'steps': [{'id': 's1', 'title': 'Update launcher', 'description': 'Patch, verify, rollback.',
                       'target_refs': ['source:run_studio.py'], 'source_refs': ['run_studio.py'],
                       'depends_on': [], 'verification': ['Preserve launch behavior.']}],
            'worker_tasks': [task]}


class PlanCodecTests(unittest.TestCase):
    def decode(self, value, run):
        return decode_plan(json.dumps(value, ensure_ascii=False), run)

    def test_reported_layout_and_zero_width_eof_reach_real_worker_preflight(self):
        run = pinned_run()
        value = plan(run)
        before = deepcopy(value)
        raw, effective, receipt = self.decode(value, run)
        self.assertEqual(raw, before)
        self.assertEqual(value, before)
        self.assertEqual(raw['worker_tasks'][0]['order']['source_requirements'][0]['end_line'], 12)
        task = effective['worker_tasks'][0]
        self.assertNotIn('source_requirements', task['order'])
        self.assertEqual(task['source_requirements'][0]['end_line'], 11)
        validate(effective, plan_schema(COORDINATION_PROFILE), 'fleet_plan')
        self.assertEqual([x['operation'] for x in receipt['changes']],
                         ['LIFT_ORDER_SOURCE_REQUIREMENTS_TO_TASK', 'ZERO_WIDTH_TERMINAL_EDITOR_LINE'])
        proof = receipt['changes'][1]
        self.assertEqual(proof['original_selected_bytes_sha256'], proof['effective_selected_bytes_sha256'])
        self.assertEqual(proof['source_sha256'], run['source_pins'][0]['sha256'])
        run['source_requirements'] = task['source_requirements']

        class Source:
            def read(self, path):
                return {'text': LAUNCHER, 'sha256': run['source_pins'][0]['sha256'], 'readonly': False}

        preflight = worker_prompt_preflight(Source(), run, task['order'])
        self.assertEqual(preflight['status'], 'READY', preflight)
        self.assertFalse(preflight['needs'])
        self.assertEqual(preflight['source_coverage'][0]['ranges'][0]['end_line'], 11)
        self.assertEqual(receipt['raw_plan_digest'], digest(raw))
        self.assertEqual(receipt['effective_plan_digest'], digest(effective))

    def test_cr_lf_and_unicode_content_use_owner_physical_coordinates(self):
        for newline in ('\n', '\r\n', '\r'):
            with self.subTest(newline=repr(newline)):
                text = newline.join(('a = "żółć\u2028in string"', 'b = 2', ''))
                run = pinned_run(text)
                raw, effective, receipt = self.decode(plan(run, 1, 3), run)
                self.assertEqual(len(_source_lines(text)), 2)
                self.assertEqual(effective['worker_tasks'][0]['source_requirements'][0]['end_line'], 2)
                proof = receipt['changes'][-1]
                self.assertEqual(proof['selected_bytes'], len(text.encode()))
                self.assertEqual(proof['effective_selected_bytes_sha256'], sha256(text.encode()).hexdigest())

    def test_identical_duplicate_is_preserved_once_and_conflict_is_not_merged(self):
        run = pinned_run()
        value = plan(run, end=11)
        value['worker_tasks'][0]['source_requirements'] = deepcopy(
            value['worker_tasks'][0]['order']['source_requirements'])
        raw, effective, receipt = self.decode(value, run)
        self.assertEqual(raw, value)
        self.assertEqual(effective['worker_tasks'][0]['source_requirements'],
                         value['worker_tasks'][0]['source_requirements'])
        self.assertEqual(receipt['changes'][0]['operation'], 'REMOVE_IDENTICAL_NESTED_SOURCE_REQUIREMENTS')
        value['worker_tasks'][0]['source_requirements'][0]['reason'] = 'Different obligation.'
        with self.assertRaises(PlanCodecError) as error:
            self.decode(value, run)
        self.assertEqual(error.exception.diagnostic['code'], 'FLEET_PLAN_SOURCE_REQUIREMENTS_CONFLICT')
        self.assertEqual(error.exception.raw_plan, value)

    def test_no_other_extra_fields_or_invalid_requirement_shapes_are_removed(self):
        run = pinned_run()
        for extra in ('commands', 'worker_ref_override', 'approved'):
            with self.subTest(extra=extra):
                value = plan(run, end=11)
                value['worker_tasks'][0]['order'][extra] = True
                _, effective, _ = self.decode(value, run)
                self.assertTrue(effective['worker_tasks'][0]['order'][extra])
                with self.assertRaisesRegex(ValueError, 'PORT_EXTRA'):
                    validate(effective, plan_schema(COORDINATION_PROFILE), 'fleet_plan')
        value = plan(run, end=11)
        value['worker_tasks'][0]['order']['source_requirements'] = {'unexpected': 'not an array'}
        _, effective, _ = self.decode(value, run)
        with self.assertRaisesRegex(ValueError, 'PORT_TYPE'):
            validate(effective, plan_schema(COORDINATION_PROFILE), 'fleet_plan')

    def test_invalid_ranges_are_precise_failures_and_never_clamped(self):
        for text, start, end in ((LAUNCHER, 8, 13), (LAUNCHER, 12, 12),
                                 (LAUNCHER.rstrip('\n'), 8, 12), (LAUNCHER, 0, 12)):
            with self.subTest(start=start, end=end, newline=text.endswith('\n')):
                run = pinned_run(text)
                value = plan(run, start, end)
                with self.assertRaises(PlanCodecError) as error:
                    self.decode(value, run)
                info = error.exception.diagnostic
                self.assertEqual(info['code'], 'FLEET_PLAN_SOURCE_RANGE_INVALID')
                self.assertEqual(info['requested_range'], [start, end])
                self.assertEqual(info['physical_range'], [1, 11])
                self.assertEqual(error.exception.raw_plan, value)
                self.assertFalse(info['automatic_retry'])

    def test_wrong_pin_missing_full_baseline_and_partial_projection_cannot_prove_eof(self):
        run = pinned_run()
        mutations = [
            lambda r: r['source_pins'][0].update(sha256='0' * 64),
            lambda r: r['source_pins'][0].update(bytes=1),
            lambda r: r.update(source_baseline={}),
            lambda r: r['planning_data']['source_package'][0].update(content='partial'),
            lambda r: r['planning_data']['source_package'][0]['context_window'].update(complete=False),
            lambda r: r['planning_data']['source_package'][0]['context_windows'][0].update(end_line=10),
            lambda r: r['planning_data']['source_package'][0].update(sha256='f' * 64),
            lambda r: r['planning_data']['source_package'][0]['context_window'].update(start_line=True),
        ]
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                changed = deepcopy(run)
                mutate(changed)
                with self.assertRaises(PlanCodecError) as error:
                    self.decode(plan(changed), changed)
                self.assertIn(error.exception.diagnostic['code'],
                              {'FLEET_PLAN_SOURCE_PROOF_INVALID', 'FLEET_PLAN_SOURCE_RANGE_PROOF_REQUIRED'})

    def test_receipt_recomputation_detects_plan_proof_or_source_tampering(self):
        run = pinned_run()
        text = json.dumps(plan(run))
        raw, effective, receipt = decode_plan(text, run)
        stored = {**receipt, 'response_digest': sha256(text.encode()).hexdigest(), 'exchange_id': 'exact-exchange'}
        self.assertEqual(validate_plan_codec(text, run, effective, stored, raw_plan=raw), receipt)
        for field in ('changes', 'effective_plan_digest', 'contract_digest', 'response_digest'):
            with self.subTest(field=field):
                bad = deepcopy(stored)
                bad[field] = [] if field == 'changes' else '0' * 64
                with self.assertRaisesRegex(PlanCodecError, 'FLEET_PLAN_CODEC_RECEIPT_CHANGED'):
                    validate_plan_codec(text, run, effective, bad, raw_plan=raw)
        changed = deepcopy(effective)
        changed['worker_tasks'][0]['source_requirements'][0]['reason'] = 'Changed criterion'
        with self.assertRaisesRegex(PlanCodecError, 'FLEET_PLAN_CODEC_RECEIPT_CHANGED'):
            validate_plan_codec(text, run, changed, receipt)
        changed = deepcopy(receipt)
        changed['external_send_count'] = False
        with self.assertRaisesRegex(PlanCodecError, 'FLEET_PLAN_CODEC_RECEIPT_CHANGED'):
            validate_plan_codec(text, run, effective, changed)

    def test_fresh_policy_is_required_and_legacy_parser_retains_strict_layout(self):
        run = pinned_run()
        text = json.dumps(plan(run))
        value, receipt = parse_plan(text)
        self.assertEqual(value, json.loads(text))
        self.assertEqual(receipt['schema'], 'lion.fleet-plan-format/v1')
        self.assertEqual(receipt['changes'], [])
        with self.assertRaisesRegex(ValueError, 'PORT_EXTRA'):
            validate(value, plan_schema(COORDINATION_PROFILE), 'fleet_plan')
        for field in ('plan_codec_policy', 'plan_codec_contract'):
            changed = deepcopy(run)
            changed.pop(field)
            with self.assertRaisesRegex(PlanCodecError, 'FLEET_PLAN_CODEC_CONTRACT_CHANGED'):
                decode_plan(text, changed)
        changed = deepcopy(run)
        changed['plan_codec_contract']['external_send_count'] = False
        with self.assertRaisesRegex(PlanCodecError, 'FLEET_PLAN_CODEC_CONTRACT_CHANGED'):
            decode_plan(text, changed)

    def test_oversized_arrays_are_retained_for_port_rejection_without_expanding_receipts(self):
        run = pinned_run()
        value = plan(run)
        value['worker_tasks'] *= 9
        raw, effective, receipt = self.decode(value, run)
        self.assertEqual(raw, effective)
        self.assertFalse(receipt['changes'])
        with self.assertRaises(ValueError):
            validate(effective, plan_schema(COORDINATION_PROFILE), 'fleet_plan')
        value = plan(run)
        value['worker_tasks'][0]['order']['source_requirements'] *= 25
        _, effective, receipt = self.decode(value, run)
        self.assertEqual(len(receipt['changes']), 1)
        self.assertEqual(len(effective['worker_tasks'][0]['source_requirements']), 25)
        with self.assertRaises(ValueError):
            validate(effective, plan_schema(COORDINATION_PROFILE), 'fleet_plan')

    def test_legacy_verification_wrapping_survives_without_altering_raw_criteria(self):
        run = pinned_run()
        value = plan(run, end=11, nested=False)
        value['steps'][0]['verification'] = 'Existing condition'
        value['worker_tasks'][0]['order']['verification'] = 'Worker condition'
        raw, effective, receipt = self.decode(value, run)
        self.assertEqual(raw, value)
        self.assertEqual(effective['steps'][0]['verification'], ['Existing condition'])
        self.assertEqual(effective['worker_tasks'][0]['order']['verification'], ['Worker condition'])
        self.assertEqual([x['operation'] for x in receipt['changes']],
                         ['TEXT_AS_SINGLE_ARRAY_ITEM', 'TEXT_AS_SINGLE_ARRAY_ITEM'])
        validate(effective, plan_schema(COORDINATION_PROFILE), 'fleet_plan')

    def test_duplicate_keys_and_nonfinite_json_remain_rejected(self):
        run = pinned_run()
        for text in ('{"worker_tasks":[],"worker_tasks":[]}', '{"worker_tasks":[],"x":NaN}'):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    decode_plan(text, run)


if __name__ == '__main__':
    unittest.main()
