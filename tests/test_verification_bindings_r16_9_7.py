"""Exact named providers over immutable candidate bytes; no generated execution."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.development_behavior import CONTRACT, REPAIR_POLICY, verify_behavior
from lion_studio.development_capabilities import capability_registry
from lion_studio.development_coordination import normalize_needs
from lion_studio.development_plan_requirements import (POLICY as STAGED, bind_verifier,
    split_needs, verification_evidence, require_verification, waiting_verification)
from lion_studio.development_verification import POLICY, catalog, bind, evidence
from lion_studio.store import ConflictError, digest

DESCRIPTION = 'Dodaj do artefaktu, podsumowanie wykonania programu.'
BEFORE = '"""Run this file in PyCharm or: python run_studio.py"""\nfrom pathlib import Path\nimport sys\n\nsys.path.insert(0, str(Path(__file__).resolve().parent / "src"))\nfrom lion_studio.server import main\n\nif __name__ == "__main__":\n    # Keep Studio separate from LION services forwarded by WSL on 8765/8766.\n    # Explicit CLI/PyCharm parameters still override this launcher default.\n    main(["--port", "18765", *sys.argv[1:]])\n'
AFTER = '"""Run this file in PyCharm or: python run_studio.py"""\nfrom pathlib import Path\nimport sys\nimport time\n\nsys.path.insert(0, str(Path(__file__).resolve().parent / "src"))\nfrom lion_studio.server import main\n\nif __name__ == "__main__":\n    start = time.perf_counter()\n    try:\n        main(["--port", "18765", *sys.argv[1:]])\n    except KeyboardInterrupt:\n        elapsed = time.perf_counter() - start\n        print(f"duration_seconds={elapsed} outcome=INTERRUPTED")\n        raise\n    except SystemExit as e:\n        elapsed = time.perf_counter() - start\n        if e.code is None or e.code == 0:\n            print(f"duration_seconds={elapsed} outcome=SUCCESS")\n        else:\n            print(f"duration_seconds={elapsed} outcome=FAILED")\n        raise\n    except Exception:\n        elapsed = time.perf_counter() - start\n        print(f"duration_seconds={elapsed} outcome=FAILED")\n        raise\n    else:\n        elapsed = time.perf_counter() - start\n        print(f"duration_seconds={elapsed} outcome=SUCCESS")\n'
SAMPLE_PLAN = {
    'schema': 'lion.fleet-implementation-plan/v2', 'title': 'Launcher test fixture', 'summary': 'Check launcher output.',
    'changes': [], 'steps': [], 'unknowns': [],
    'needs': [
        {'kind': 'VERIFICATION', 'capability': 'LAUNCHER_STATS_STUB_CASES_V2',
         'predicate': 'Verify exit status and elapsed time.', 'reason': 'Exercise the launcher.'},
        {'kind': 'OUTPUT_ARTIFACT', 'destination': 'FILE', 'path': 'run_studio.py', 'reason': 'Launcher source.'},
        {'kind': 'OUTPUT_ARTIFACT', 'destination': 'STDOUT', 'reason': 'Launcher summary.'},
    ],
    'worker_tasks': [{
        'id': 'fixture-task', 'drone_id': 'fixture-worker', 'depends_on': [], 'source_requirements': [],
        'order': {'schema': 'lion.source-worker-order/v1', 'instruction': 'Validate the fixture launcher.', 'intent_digest': 'a' * 64,
                  'request_id': 'fixture-request', 'worker_ref': 'worker.source.local',
                  'source_refs': ['run_studio.py'], 'verification': ['PYTHON_AST_PARSE']},
    }],
}

def make_run(*, policy=True):
    pin = {'path': 'run_studio.py', 'sha256': sha256(BEFORE.encode()).hexdigest(), 'readonly': False}
    run = {'id': 'verification-test-1697', 'description': DESCRIPTION,
        'source_pins': [pin], 'source_baseline': {'run_studio.py': BEFORE},
        'result': deepcopy(SAMPLE_PLAN), 'plan_requirements_policy': STAGED,
        'repair_policy': REPAIR_POLICY,
        'planning_data': {'available_behavior_contracts': [deepcopy(CONTRACT)]},
        'candidate_changes': [{'path': pin['path'], 'expected_sha256': pin['sha256'], 'content': AFTER}],
        'change_bundle': {'artifact_digest': 'b' * 64}}
    if policy: run['verification_binding_policy'] = POLICY
    refresh(run)
    return run


def refresh(run):
    run['execution_capabilities'] = capability_registry(run['source_pins'], DESCRIPTION, run['source_baseline'])
    split_needs(run, run['result'], normalize_needs(run['result'].get('needs', []), run))
    bind_verifier(run, run['result'])


def add_source(run, path, before, after=None):
    pin = {'path': path, 'sha256': sha256(before.encode()).hexdigest(), 'readonly': False}
    run['source_pins'].append(pin); run['source_baseline'][path] = before
    run['result']['worker_tasks'][0]['order']['source_refs'].append(path)
    if after is not None: run['candidate_changes'].append({'path': path, 'expected_sha256': pin['sha256'], 'content': after})


class VerificationBindingsTests(unittest.TestCase):
    def test_typed_launcher_requirement_without_optional_profile_runs_all_nine_cases(self):
        self.assertNotIn('verification_profile', SAMPLE_PLAN)
        run = make_run(); self.assertEqual(run['selected_behavior_contract'], CONTRACT)
        actual = verify_behavior(run); proof = evidence(run, actual)
        self.assertEqual(actual['status'], 'PASS'); self.assertEqual(len(actual['cases']), 9)
        self.assertEqual(proof['unresolved'], [])
        self.assertEqual(len(proof['obligations']), 1)
        row = proof['obligations'][0]
        self.assertEqual(row['status'], 'PASS')
        self.assertEqual(row['proof']['provider'], CONTRACT['policy'])
        self.assertEqual(row['proof']['observed']['cases_count'], 9)
        self.assertEqual(row['proof']['observed']['owner_evidence_digest'], digest(actual))
        self.assertNotIn('cases', row['proof']['observed'])
        self.assertEqual(row['proof']['predicate_digest'], digest(row['requirement']['predicate']))
        self.assertEqual(row['proof']['candidate_digest'], digest(run['candidate_changes']))
        self.assertEqual(row['proof']['bundle_digest'], 'b' * 64)
        self.assertEqual(run['verification_bindings']['authority_effect'], 'NONE')

    def test_legacy_no_profile_stays_unbound_and_preserves_old_evidence_shape(self):
        run = make_run(policy=False)
        self.assertNotIn('selected_behavior_contract', run); self.assertNotIn('verification_bindings', run)
        actual = verify_behavior(run); self.assertEqual(actual['status'], 'NOT_RUN')
        rows = verification_evidence(run, actual)
        self.assertEqual(rows['obligations'][0]['status'], 'UNAVAILABLE')
        self.assertNotIn('proof', rows['obligations'][0]); self.assertNotIn('catalog_digest', rows)

    def test_multiple_distinct_static_and_behavior_providers_cover_only_named_paths(self):
        run = make_run(); add_source(run, 'settings.json', '{}', '{"enabled":true}')
        run['result']['needs'] += [
            {'kind': 'VERIFICATION', 'capability': 'JSON_PARSE', 'path': 'settings.json', 'reason': 'Parse complete JSON.'},
            {'kind': 'VERIFICATION', 'capability': 'PYTHON_AST_PARSE', 'path': 'run_studio.py', 'reason': 'Parse complete Python.'}]
        refresh(run); proof = evidence(run, verify_behavior(run))
        self.assertEqual(proof['unresolved'], [])
        self.assertEqual({r['proof']['provider'] for r in proof['obligations']},
            {'JSON_PARSE', 'PYTHON_AST_PARSE', CONTRACT['policy']})
        for row in proof['obligations']:
            if row['proof']['provider'] == 'JSON_PARSE': self.assertEqual(row['proof']['paths'], ['settings.json'])
        self.assertEqual(run['source_baseline']['settings.json'], '{}')

    def test_unknown_provider_is_unavailable_without_new_capability_or_executor(self):
        run = make_run(); run['result']['needs'].append({'kind': 'VERIFICATION',
            'capability': 'MODEL_INVENTED_EXECUTOR', 'reason': 'Model claims PASS.', 'predicate': 'Everything works.'})
        refresh(run)
        with patch('lion_studio.development_verification.subprocess.run') as execute:
            proof = evidence(run, verify_behavior(run)); execute.assert_not_called()
        row = next(r for r in proof['obligations'] if r['proof']['provider'] == 'MODEL_INVENTED_EXECUTOR')
        self.assertEqual(row['status'], 'UNAVAILABLE'); self.assertIsNone(row['evidence_digest'])
        self.assertEqual(row['proof']['paths'], []); self.assertIn(row['need_id'], proof['unresolved'])
        self.assertFalse(run['execution_capabilities']['run_arbitrary_commands'])

    def test_known_typed_provider_outside_task_scope_does_not_expand_source_selection(self):
        run = make_run(); run['result']['needs'][0]['path'] = 'unselected.py'; refresh(run)
        self.assertNotIn('selected_behavior_contract', run)
        row = evidence(run, verify_behavior(run))['obligations'][0]
        self.assertEqual(row['status'], 'UNAVAILABLE'); self.assertEqual(row['proof']['paths'], [])
        self.assertEqual([p['path'] for p in run['source_pins']], ['run_studio.py'])

    def test_explicit_unavailable_or_outside_scope_profile_refuses(self):
        run = make_run(); run['result']['verification_profile'] = 'OTHER_PROFILE'
        with self.assertRaisesRegex(ValueError, 'FLEET_VERIFICATION_PROFILE_UNAVAILABLE'): refresh(run)
        run = make_run(); add_source(run, 'settings.json', '{}'); run['result']['worker_tasks'][0]['order']['source_refs'] = ['settings.json']
        run['result']['verification_profile'] = CONTRACT['policy']
        with self.assertRaisesRegex(ValueError, 'FLEET_VERIFICATION_PROFILE_OUTSIDE_TASK_SCOPE'): refresh(run)

    def test_explicit_static_profile_without_typed_needs_is_still_a_required_proof(self):
        run = make_run(); run['result']['needs'] = []; run['result']['verification_profile'] = 'PYTHON_AST_PARSE'; refresh(run)
        proof = evidence(run, verify_behavior(run))
        self.assertEqual(len(proof['obligations']), 1); self.assertEqual(proof['unresolved'], [])
        self.assertEqual(proof['obligations'][0]['requirement']['kind'], 'VERIFICATION')
        self.assertEqual(proof['obligations'][0]['proof']['provider'], 'PYTHON_AST_PARSE')

    def test_explicit_profile_defaults_only_unspecified_capability_and_preserves_raw_need(self):
        run = make_run(); run['result']['verification_profile'] = CONTRACT['policy']
        run['result']['needs'][0].pop('capability'); refresh(run)
        original = deepcopy(run['result']['needs'][0])
        proof = evidence(run, verify_behavior(run))
        self.assertEqual(proof['unresolved'], [])
        self.assertNotIn('capability', original)
        self.assertEqual(run['result']['needs'][0], original)
        self.assertEqual(run['verification_bindings']['bindings'][0]['selection'], 'EXPLICIT_PROFILE')
        run['result']['needs'][0]['capability'] = 'UNKNOWN_EXPLICIT_CHECK'; refresh(run)
        proof = evidence(run, verify_behavior(run))
        row = next(item for item in proof['obligations'] if item['proof']['provider'] == 'UNKNOWN_EXPLICIT_CHECK')
        self.assertEqual(row['status'], 'UNAVAILABLE')

    def test_stale_catalog_or_stored_binding_or_plan_refuses_before_checks(self):
        for change in ('CATALOG', 'BINDING', 'PLAN'):
            with self.subTest(change=change):
                run = make_run()
                if change == 'CATALOG': run['execution_capabilities']['files'][0]['static_checker'] = 'TEXT_FORMAT_ONLY'
                elif change == 'BINDING': run['verification_bindings']['bindings'][0]['predicate_digest'] = 'x' * 64
                else: run['result']['needs'][0]['predicate'] = 'Different requirement'
                with self.assertRaisesRegex(ConflictError, 'FLEET_VERIFICATION_BINDINGS_CHANGED'):
                    evidence(run, verify_behavior(run))

    def test_tampered_requirement_or_baseline_or_candidate_scope_refuses(self):
        for change in ('REQUIREMENT', 'BASELINE', 'CANDIDATE'):
            with self.subTest(change=change):
                run = make_run()
                if change == 'REQUIREMENT': run['plan_requirements']['before_apply'][0]['predicate'] = 'Forged predicate'
                elif change == 'BASELINE': run['source_baseline']['run_studio.py'] += '# drift\n'
                else: run['candidate_changes'][0]['expected_sha256'] = 'a' * 64
                with self.assertRaises(ConflictError): evidence(run, verify_behavior(run))

    def test_forged_model_behavior_pass_cannot_replace_actual_failed_cases(self):
        run = make_run(); run['candidate_changes'][0]['content'] = '# comment\n' + BEFORE
        actual = verify_behavior(run); self.assertEqual(actual['status'], 'FAIL')
        forged = deepcopy(actual); forged.update(status='PASS', findings=[])
        with self.assertRaisesRegex(ConflictError, 'FLEET_VERIFICATION_BEHAVIOR_CHANGED'): evidence(run, forged)
        self.assertEqual(evidence(run, actual)['obligations'][0]['status'], 'FAIL')

    def test_static_parser_observes_bytes_and_never_executes_python(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / 'must-not-exist'
            run = make_run(); add_source(run, 'sample.py', 'pass\n', 'open(' + repr(str(marker)) + ', "w").write("executed")\n')
            run['result']['needs'] = [{'kind': 'VERIFICATION', 'capability': 'PYTHON_AST_PARSE', 'path': 'sample.py', 'reason': 'Parse Python.'}]
            refresh(run); proof = evidence(run, verify_behavior(run))
            self.assertEqual(proof['obligations'][0]['status'], 'PASS'); self.assertFalse(marker.exists())
            run['candidate_changes'][-1]['content'] = 'if :\n'
            self.assertEqual(evidence(run, verify_behavior(run))['obligations'][0]['status'], 'FAIL')
            self.assertFalse(marker.exists())

    def test_json_parse_failure_is_failed_proof_not_missing_evidence(self):
        run = make_run(); add_source(run, 'settings.json', '{}', '{bad json}')
        run['result']['needs'] = [{'kind': 'VERIFICATION', 'capability': 'JSON_PARSE', 'path': 'settings.json', 'reason': 'Parse JSON.'}]
        refresh(run); behavior = verify_behavior(run); proof = evidence(run, behavior)
        self.assertEqual(proof['obligations'][0]['status'], 'FAIL')
        self.assertEqual(waiting_verification(run, {'verdict': 'NEEDS_EVIDENCE'}, proof, behavior), {})

    def test_python_and_json_bom_normalization_preserves_exact_postimage_identity(self):
        run = make_run()
        add_source(run, 'windows.py', '\ufeffpass\n', '\ufeffx = 1\n')
        add_source(run, 'windows.json', '\ufeff{}', '\ufeff{"enabled":true}')
        run['result']['needs'] = [
            {'kind': 'VERIFICATION', 'capability': 'PYTHON_AST_PARSE', 'path': 'windows.py', 'reason': 'Parse Python.'},
            {'kind': 'VERIFICATION', 'capability': 'JSON_PARSE', 'path': 'windows.json', 'reason': 'Parse JSON.'}]
        refresh(run); proof = evidence(run, verify_behavior(run))
        self.assertEqual(proof['unresolved'], [])
        for row in proof['obligations']:
            case = row['proof']['observed']['cases'][0]
            content = next(c['content'] for c in run['candidate_changes'] if c['path'] == case['path'])
            self.assertEqual(row['status'], 'PASS')
            self.assertEqual(case['postimage_sha256'], sha256(content.encode()).hexdigest())
            self.assertNotEqual(case['postimage_sha256'], sha256(content.lstrip('\ufeff').encode()).hexdigest())
        self.assertEqual(proof['candidate_digest'], digest(run['candidate_changes']))

    def test_failed_trusted_behavior_without_typed_obligations_is_not_missing_evidence(self):
        run = make_run(); run['result']['needs'] = []
        run['planning_data']['trusted_behavior_contract'] = deepcopy(CONTRACT)
        run['candidate_changes'][0]['content'] = '# comment\n' + BEFORE
        refresh(run); behavior = verify_behavior(run); proof = evidence(run, behavior)
        self.assertEqual(behavior['status'], 'FAIL'); self.assertEqual(proof['obligations'], [])
        self.assertEqual(waiting_verification(run, {'verdict': 'NEEDS_EVIDENCE'}, proof, behavior), {})

    def test_node_disappearance_cannot_reuse_archived_capability_or_saved_pass(self):
        run = make_run(); add_source(run, 'sample.cjs', 'const x = 1;')
        run['result']['needs'] = [{'kind': 'VERIFICATION', 'capability': 'NODE_SYNTAX_CHECK',
            'path': 'sample.cjs', 'reason': 'Parse JavaScript.'}]
        with patch('lion_studio.development_capabilities.shutil.which', return_value='/test/node'):
            refresh(run)
        self.assertIn('NODE_SYNTAX_CHECK', {p['id'] for p in catalog(run)['providers']})
        behavior = verify_behavior(run)
        with patch('lion_studio.development_verification.shutil.which', return_value='/test/node'), patch(
                'lion_studio.development_verification.subprocess.run',
                return_value=subprocess.CompletedProcess(['/test/node', '--check'], 0, b'', b'')):
            previous = evidence(run, behavior)
        self.assertEqual(previous['obligations'][0]['status'], 'PASS')
        run['review_package'] = {'data': {'plan_verification': previous}}
        with patch('lion_studio.development_verification.shutil.which', return_value=None), patch(
                'lion_studio.development_verification.subprocess.run') as execute:
            unavailable = evidence(run, behavior)
            row = unavailable['obligations'][0]
            self.assertEqual(row['status'], 'UNAVAILABLE')
            self.assertEqual(row['proof']['observed']['cases'][0]['reason'], 'NODE_EXECUTABLE_UNAVAILABLE')
            self.assertIsNone(row['evidence_digest']); self.assertIn(row['need_id'], unavailable['unresolved'])
            self.assertEqual(waiting_verification(run, {'verdict': 'NEEDS_EVIDENCE'},
                unavailable, behavior)['state'], 'NEEDS_VERIFICATION')
            with self.assertRaisesRegex(ConflictError, 'VERIFICATION_REQUIRED'):
                require_verification(run, behavior)
            execute.assert_not_called()

    def test_node_syntax_checker_uses_fixed_no_execution_arguments_and_stdin(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / 'must-not-exist'
            run = make_run(); add_source(run, 'sample.cjs', 'const x = 1;',
                'require("fs").writeFileSync(' + json.dumps(str(marker)) + ', "executed");')
            run['result']['needs'] = [{'kind': 'VERIFICATION', 'capability': 'NODE_SYNTAX_CHECK', 'path': 'sample.cjs', 'reason': 'Parse JavaScript.'}]
            refresh(run)
            if shutil.which('node'):
                proof = evidence(run, verify_behavior(run)); self.assertEqual(proof['obligations'][0]['status'], 'PASS')
                self.assertFalse(marker.exists())
                run['candidate_changes'][-1]['content'] = 'const = ;'
                self.assertEqual(evidence(run, verify_behavior(run))['obligations'][0]['status'], 'FAIL')
            else:
                self.assertNotIn('NODE_SYNTAX_CHECK', {p['id'] for p in catalog(run)['providers']})
                self.assertEqual(evidence(run, verify_behavior(run))['obligations'][0]['status'], 'UNAVAILABLE')

    def test_saved_evidence_is_bound_to_exact_bundle_candidate_and_requirements(self):
        run = make_run(); actual = verify_behavior(run)
        run['review_package'] = {'data': {'plan_verification': evidence(run, actual)}}
        require_verification(run, actual)
        for change in ('BUNDLE', 'CANDIDATE', 'EVIDENCE'):
            modified = deepcopy(run)
            if change == 'BUNDLE': modified['change_bundle']['artifact_digest'] = 'c' * 64
            elif change == 'CANDIDATE': modified['candidate_changes'][0]['content'] += '\n'
            else: modified['review_package']['data']['plan_verification']['obligations'][0]['evidence_digest'] = 'f' * 64
            with self.assertRaisesRegex(ConflictError, 'VERIFICATION_REQUIRED'):
                require_verification(modified, verify_behavior(modified))

    def test_reviewed_candidate_proof_survives_owner_apply_and_readback_bundle_versions(self):
        run = make_run(); run['reviewed_bundle_digest'] = run['change_bundle']['artifact_digest']
        run['change_bundle'].update(id='bundle-reviewed', status='PLANNED')
        actual = verify_behavior(run); proposal_proof = evidence(run, actual)
        run['review_package'] = {'data': {'plan_verification': proposal_proof}}
        for status, current_digest in [('APPLIED', 'c' * 64), ('RECONCILED', 'd' * 64)]:
            with self.subTest(status=status):
                run['change_bundle'].update(status=status, artifact_digest=current_digest)
                self.assertEqual(evidence(run, verify_behavior(run)), proposal_proof)
                self.assertEqual(proposal_proof['bundle_digest'], 'b' * 64)
                require_verification(run, verify_behavior(run))

    def test_tampered_reviewed_bundle_digest_cannot_reuse_original_candidate_proof(self):
        run = make_run(); run['reviewed_bundle_digest'] = 'b' * 64
        run['review_package'] = {'data': {'plan_verification': evidence(run, verify_behavior(run))}}
        run['reviewed_bundle_digest'] = 'e' * 64
        with self.assertRaisesRegex(ConflictError, 'VERIFICATION_REQUIRED'):
            require_verification(run, verify_behavior(run))

    def test_broad_predicate_cannot_turn_static_parse_into_general_goal_or_review_approval(self):
        from lion_studio.development_capabilities import completion_evidence
        from lion_studio.development_fleet import FleetWorkflow
        run = make_run()
        run['result']['needs'] = [{'kind': 'VERIFICATION', 'capability': 'PYTHON_AST_PARSE',
            'path': 'run_studio.py', 'reason': 'A real browser end-to-end test is required.',
            'predicate': 'The whole application works with a real logged-in SaaS account.'}]
        refresh(run); behavior = verify_behavior(run); proof = evidence(run, behavior)
        row = proof['obligations'][0]
        self.assertEqual(row['status'], 'PASS')
        self.assertIn('STATIC_PARSE_ONLY', row['proof']['observed']['qualification'])
        self.assertIn('REVIEW_MUST_CHECK_PREDICATE_SCOPE', row['qualification'])
        data = {'plan_verification': proof, 'behavior_evidence': behavior}
        review = {'schema': 'lion.source-worker-review/v1', 'request_id': run['id'],
            'review_digest': digest(data), 'verdict': 'NEEDS_EVIDENCE',
            'summary': 'Static parsing does not prove the stated real browser predicate.',
            'findings': [], 'unverified': ['No real browser roundtrip was observed.']}
        run['review_package'] = {'data': data, 'digest': digest(data)}; run['saas_review'] = review
        waiting = waiting_verification(run, review, proof, behavior)
        self.assertEqual(waiting['state'], 'NEEDS_VERIFICATION')
        self.assertFalse(completion_evidence(run)['goal_verified'])
        with self.assertRaisesRegex(ConflictError, 'DEVELOPMENT_REVIEW_APPROVAL_REQUIRED'):
            FleetWorkflow.require_review(run)

    def test_absent_obligations_do_not_invent_behavior_checks_or_write_authority(self):
        run = make_run(); run['result']['needs'] = []; refresh(run)
        self.assertNotIn('selected_behavior_contract', run)
        proof = evidence(run, verify_behavior(run))
        self.assertEqual(proof['obligations'], []); self.assertEqual(proof['unresolved'], [])
        self.assertFalse(run['execution_capabilities']['run_generated_tests'])
        self.assertEqual(run['verification_bindings']['authority_effect'], 'NONE')


if __name__ == '__main__': unittest.main()
